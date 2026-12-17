"""Transferência pontual de rascunhos. Acesso exclusivo do administrador."""
import base64
import binascii
import gzip
import json
from hashlib import sha256
from itertools import chain

from django.core import serializers
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction, connection, IntegrityError
from django.http import HttpResponse
from django.template import RequestContext, Template
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from qualidade.models import Documento
from calibracao.models import (Cliente, Instrumento, InstrumentoTecnico, OrdemServico,
                     Padrao, Periodicidade, ResponsavelCertificado)
from calibracao.trena_models import (CalibracaoTrena, TrenaCorrelacao, TrenaEvento,
                           TrenaIncertezaFonte, TrenaLeitura, TrenaPadrao, TrenaPonto)


# Somente o pacote previamente conferido pode ser decodificado.
LOTE = "924c00f75b5c7f84730e3c58de8f05f077ddc95da21087f5060b8515e8b04a99"
CHAVE = "trenas_backup_" + LOTE
PAGINA = """<!doctype html><html lang="pt-BR"><meta charset="utf-8">
<title>Transferência de rascunhos de trenas</title>
<style>body{font:17px/1.5 system-ui;color:#142f49;max-width:850px;margin:5vh auto}
button,input{font:inherit;padding:10px}button{background:#104983;color:white;
border:0;border-radius:6px;cursor:pointer}li{color:#824207}</style>
<a href="{% url 'admin:calibracao_calibracaotrena_changelist' %}">Calibrações de trenas</a>
<h1>Transferência de rascunhos</h1>
<p>{{ mensagem }}</p>
<ul>{% for aviso in avisos %}<li>{{ aviso }}</li>{% endfor %}</ul>
{% if not fim %}
<form method="post" enctype="multipart/form-data">{% csrf_token %}
{% if pacote %}
<input type="hidden" name="pacote" value="{{ pacote }}">
<button name="acao" value="backup">Baixar backup dos registros atuais</button>
<button name="acao" value="importar">Importar {{ qtd }} rascunhos</button>
<p>Confira a cópia de segurança antes de importar. Os registros existentes serão mantidos.
Os novos ficarão sem aprovação, número de certificado ou etiqueta.</p>
{% else %}
<input name="arquivo" type="file" required>
<button name="acao" value="conferir">Conferir sem gravar</button>
{% endif %}</form>{% endif %}</html>"""


def copia(codigos):
    instrumentos = Instrumento.objects.filter(codigo__in=codigos)
    base = {"instrumento__in": instrumentos}
    filhos = {"calibracao__instrumento__in": instrumentos}
    netos = {"ponto__calibracao__instrumento__in": instrumentos}
    consultas = [
        instrumentos.prefetch_related("padroes"),
        InstrumentoTecnico.objects.filter(**base), Periodicidade.objects.filter(**base),
        CalibracaoTrena.objects.filter(**base), TrenaEvento.objects.filter(**filhos),
        TrenaPadrao.objects.filter(**filhos), TrenaPonto.objects.filter(**filhos),
        TrenaLeitura.objects.filter(**netos), TrenaIncertezaFonte.objects.filter(**netos),
        TrenaCorrelacao.objects.filter(**netos),
    ]
    linhas = chain.from_iterable(q.order_by("pk") for q in consultas)
    objetos = json.loads(serializers.serialize("json", linhas))
    for obj in objetos:
        obj["fields"].get("padroes", []).sort()
    return json.dumps(objetos, ensure_ascii=False, sort_keys=True).encode()


def conferir(condicao, erro):
    if not condicao:
        raise ValidationError(erro)


def conferir_sequencias(avisos, reservar=False):
    """Detecta IDs preexistentes acima da sequência, sem renumerar registros."""
    if connection.vendor != "postgresql":
        return
    modelos = (InstrumentoTecnico, Periodicidade, Instrumento.padroes.through,
               CalibracaoTrena, TrenaPadrao, TrenaPonto, TrenaLeitura,
               TrenaIncertezaFonte, TrenaEvento)
    tabelas = [modelo._meta.db_table for modelo in modelos]
    consultas = [
        f"SELECT {indice}, pg_sequence_last_value(pg_get_serial_sequence(%s, 'id')::regclass), "
        f"COALESCE(MAX(id), 0) FROM {connection.ops.quote_name(tabela)}"
        for indice, tabela in enumerate(tabelas)
    ]
    with connection.cursor() as cursor:
        cursor.execute(" UNION ALL ".join(consultas), tabelas)
        for indice, ultimo, maior in cursor.fetchall():
            tabela = tabelas[indice]
            falta = maior - (ultimo or 0)
            if falta <= 0:
                continue
            avisos.add(f"{tabela} tem sequência atrasada em {falta} posições.")
            conferir(falta <= 10000, "Intervalo de IDs inesperado. Importação interrompida.")
            if reservar:
                # Avança apenas com nextval, sem reduzir a sequência ou reutilizar IDs.
                cursor.execute(
                    "SELECT max(nextval(pg_get_serial_sequence(%s, 'id')::regclass)) "
                    "FROM generate_series(1, %s)", [tabela, falta])
                conferir((cursor.fetchone()[0] or 0) >= maior, "Falha na reserva de IDs.")


def preparar(dados, avisos):
    itens = dados["itens"]
    inst = {i["instrumento"]["codigo"]: i for i in itens}
    cliente = Cliente.objects.filter(cnpj=dados["cnpj"]).first()
    conferir(cliente, "O CNPJ do cliente não foi localizado.")
    existentes = Instrumento.objects.in_bulk(inst, field_name="codigo")
    for codigo, atual in existentes.items():
        conferir(atual.cliente_id == cliente.pk, f"{codigo} está vinculado a outro cliente.")
        origem = inst[codigo]["instrumento"]
        for campo in ("marca", "modelo", "numero_serie"):
            local = (origem[campo] or "").strip().casefold()
            remoto = (getattr(atual, campo) or "").strip().casefold()
            if local != remoto:
                avisos.add(f"{codigo} tem {campo} diferente. O cadastro online será preservado.")
    eventos = CalibracaoTrena.objects.filter(instrumento__codigo__in=inst).values_list(
        "instrumento__codigo", "data_calibracao", "status")
    for codigo, data, estado in eventos:
        conferir(str(data) != inst[codigo]["calibracao"]["data_calibracao"],
                 f"Já existe uma calibração de {codigo} nessa data. Lote interrompido.")
        avisos.add(f"Preservar {codigo} de {data:%d/%m/%Y} ({estado}).")
    metodo = Documento.objects.filter(**dados["metodo"])
    conferir(metodo.count() <= 1, "Há mais de um método com a mesma revisão.")
    metodo = metodo.first()
    if not metodo:
        avisos.add("Revisão do método ausente. Selecionar procedimento antes da revisão.")
    pessoa = ResponsavelCertificado.objects.filter(nome=dados["responsavel"], ativo=True).first()
    if not pessoa:
        avisos.add("Responsável ativo ausente. Selecionar executante e responsável.")
    numeros = {i["calibracao"]["ordem_servico"] for i in itens}
    ordens = list(OrdemServico.objects.filter(numero__in=numeros))
    conferir(all(o.cliente_id == cliente.pk for o in ordens), "A OS pertence a outro cliente.")
    if len(ordens) < len(numeros):
        avisos.add("OS ausente no cadastro. Número mantido para conferência.")
    codigos = {c for i in itens for c in i["padroes"]}
    padroes = Padrao.objects.in_bulk(codigos, field_name="codigo")
    for codigo in codigos - padroes.keys():
        avisos.add(f"Vínculo cadastral indisponível para {codigo}.")
    for i in itens:
        for uso in i["usos"]:
            h = uso["historico"]
            codigo = h["codigo"]
            conferir(codigo in padroes, f"Padrão utilizado ausente no destino: {codigo}.")
            p = padroes[codigo]
            arquivo = None
            if (p.numero_certificado == h["numero_certificado"]
                    and str(p.data_calibracao) == h["data_calibracao"]
                    and str(p.vencimento) == h["vencimento"]):
                arquivo = p.certificado.name or None
            if not arquivo:
                avisos.add(f"Conferir certificado e anexo de {codigo} no destino.")
            h.update(validacao_tecnica="pendente", certificado_arquivo=arquivo)
    return cliente, existentes, metodo, pessoa, padroes

def montar(modelo, valores, **refs):
    # O arquivo validado só contém os campos de entrada dos rascunhos.
    attrs = {k: modelo._meta.get_field(k).to_python(v) for k, v in valores.items()}
    return modelo(**attrs, **refs)


def inserir(itens, usuario, cliente, existentes, metodo, pessoa, padroes):
    novos = [i for i in itens if i["instrumento"]["codigo"] not in existentes]
    criados = Instrumento.objects.bulk_create([
        montar(Instrumento, i["instrumento"], cliente=cliente) for i in novos
    ])
    InstrumentoTecnico.objects.bulk_create([
        montar(InstrumentoTecnico, i["tecnico"], instrumento=obj)
        for i, obj in zip(novos, criados)
    ])
    Periodicidade.objects.bulk_create([
        montar(Periodicidade, p, instrumento=obj)
        for i, obj in zip(novos, criados) for p in i["periodos"]
    ])
    vinculo = Instrumento.padroes.through
    vinculo.objects.bulk_create([
        vinculo(instrumento=obj, padrao=padroes[c])
        for i, obj in zip(novos, criados) for c in i["padroes"] if c in padroes
    ])
    instrumentos = {**existentes, **{obj.codigo: obj for obj in criados}}
    trenas = []
    for item in itens:
        trena = montar(CalibracaoTrena, item["calibracao"],
                       instrumento=instrumentos[item["instrumento"]["codigo"]],
                       procedimento=metodo, responsavel_tecnico_ref=pessoa,
                       tecnico_executante_ref=pessoa, criado_por=usuario,
                       status=CalibracaoTrena.Status.RASCUNHO)
        trena.clean()
        trenas.append(trena)
    CalibracaoTrena.objects.bulk_create(trenas)
    usos, pontos, detalhes, eventos = [], [], [], []
    for item, trena in zip(itens, trenas):
        for u in item["usos"]:
            h = u["historico"]
            usos.append(TrenaPadrao(calibracao=trena, padrao=padroes[h["codigo"]],
                                    funcao=u["funcao"], identificacao_historica=h))
        for p in item["pontos"]:
            ponto = montar(TrenaPonto, p["dados"], calibracao=trena)
            ponto.clean()
            pontos.append(ponto)
            detalhes.append(p)
        eventos.append(TrenaEvento(
            calibracao=trena, usuario=usuario, acao="importacao_rascunho",
            para_status=trena.status,
            justificativa=f"Importação local {LOTE}. Conferir funções dos padrões de comprimento "
                          "e de ambiente e rever as fontes de incerteza antes da aprovação.",
        ))
    TrenaPadrao.objects.bulk_create(usos)
    TrenaPonto.objects.bulk_create(pontos)
    TrenaLeitura.objects.bulk_create([
        montar(TrenaLeitura, l, ponto=p) for p, d in zip(pontos, detalhes) for l in d["leituras"]
    ])
    TrenaIncertezaFonte.objects.bulk_create([
        montar(TrenaIncertezaFonte, f, ponto=p, status_validacao="pendente")
        for p, d in zip(pontos, detalhes) for f in d["fontes"]
    ])
    TrenaEvento.objects.bulk_create(eventos)
    ids = [c.pk for c in trenas]
    filhos = {"calibracao_id__in": ids}
    netos = {"ponto__calibracao_id__in": ids}
    contagens = (
        CalibracaoTrena.objects.filter(pk__in=ids, status="rascunho", certificado_numero="",
                                      aprovado_por=None, etiqueta_qr=None).count(),
        TrenaPonto.objects.filter(**filhos).count(), TrenaLeitura.objects.filter(**netos).count(),
        TrenaIncertezaFonte.objects.filter(**netos, status_validacao="pendente").count(),
        TrenaPadrao.objects.filter(**filhos, identificacao_historica__validacao_tecnica="pendente").count(),
    )
    conferir(contagens == (58, 445, 18, 6, 116), "Contagens divergentes. Operação desfeita.")
    return ("Importação concluída. %s rascunhos, %s pontos, %s leituras, %s fontes pendentes "
            "e %s vínculos de padrões pendentes." % contagens)


@require_http_methods(["GET", "POST"])
def transferir(request):
    if not request.user.is_superuser:
        raise PermissionDenied
    avisos = set()

    def pagina(mensagem, **extra):
        ctx = RequestContext(request, dict(mensagem=mensagem, avisos=sorted(avisos), **extra))
        return HttpResponse(Template(PAGINA).render(ctx))

    if request.method == "GET":
        return pagina("Selecione o pacote conferido localmente.")
    acao = request.POST.get("acao")
    try:
        if acao == "conferir":
            raw = request.FILES["arquivo"].read(16385)
        elif acao in {"backup", "importar"}:
            raw = base64.b64decode(request.POST["pacote"], validate=True)
        else:
            return HttpResponse(status=400)
        if sha256(raw).hexdigest() != LOTE:
            return HttpResponse("Pacote não reconhecido.", status=400)
    except (KeyError, binascii.Error, ValueError):
        return HttpResponse("Envio inválido.", status=400)
    dados = json.loads(gzip.decompress(raw))
    itens = dados["itens"]
    try:
        with transaction.atomic():
            if acao == "importar" and connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL lock_timeout = '4s'")
                    cursor.execute("LOCK TABLE calibracao_calibracaotrena IN SHARE ROW EXCLUSIVE MODE")
            if TrenaEvento.objects.filter(acao="importacao_rascunho", justificativa__contains=LOTE).exists():
                return pagina("Lote já importado. Nenhuma alteração.", fim=True)
            refs = preparar(dados, avisos)
            if acao == "conferir":
                conferir_sequencias(avisos)
                return pagina(f"{len(itens)} rascunhos. {len(refs[1])} instrumentos existentes e "
                              f"{len(itens) - len(refs[1])} novos. Revisar funções dos padrões e incertezas.",
                              pacote=base64.b64encode(raw).decode("ascii"), qtd=len(itens))
            anterior = copia([i["instrumento"]["codigo"] for i in itens])
            resumo = sha256(anterior).hexdigest()
            if acao == "backup":
                request.session[CHAVE] = resumo
                nome = timezone.localtime().strftime("backup-trenas-%Y%m%d-%H%M%S.json")
                r = HttpResponse(anterior, content_type="application/json")
                r["Content-Disposition"] = f'attachment; filename="{nome}"'
                return r
            conferir(request.session.get(CHAVE) == resumo, "Baixe um backup atualizado antes de importar.")
            conferir_sequencias(avisos, reservar=True)
            mensagem = inserir(itens, request.user, *refs)
        request.session.pop(CHAVE, None)
        return pagina(mensagem, fim=True)
    except ValidationError as erro:
        return pagina(" ".join(erro.messages))
    except IntegrityError as erro:
        diag = getattr(erro.__cause__, "diag", None)
        if diag:
            avisos.add(f"Conferir {diag.table_name} / {diag.constraint_name or diag.column_name}.")
        return pagina("Conflito de integridade. Nenhum registro importado.")
