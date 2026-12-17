"""Aprovação oficial e integridade do conteúdo de certificados de trena."""
import hashlib
import json
from datetime import date

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Q
from django.forms.models import model_to_dict
from django.utils import timezone

from calibracao.trena_models import (
    CalibracaoTrena, TrenaPonto, TrenaLeitura, TrenaIncertezaFonte,
    TrenaCorrelacao, TrenaPadrao, TrenaEvento,
)
from .trena_pendencias import pendencias_rascunho
from .trena_rascunho import calcular_ponto_indicacao
from .trena_calculation import calcular_orcamento_ponto, MODELO_TRENA_VERSAO
from .trena_calculation import avaliar_conformidade_limites


def resumo_pontos_aprovacao(calibracao):
    """Resumo somente de dados já registrados, para eliminar redigitação."""
    itens = []
    for ponto in calibracao.pontos.order_by("ordem"):
        try:
            medicao = calcular_ponto_indicacao(ponto)
        except ValidationError:
            medicao = None
        try:
            orcamento = calcular_orcamento_ponto(ponto, ponto.fator_abrangencia) if ponto.fator_abrangencia is not None else None
        except (ValidationError, ValueError, ArithmeticError):
            orcamento = None
        erro = medicao.get("erro") if medicao else None
        incerteza = orcamento.get("expandida") if orcamento else ponto.incerteza_expandida
        conformidade = avaliar_conformidade_limites(
            erro, calibracao.limite_inferior, calibracao.limite_superior,
            calibracao.regra_decisao, incerteza=incerteza,
            banda=calibracao.banda_guarda,
            regra_aprovada=calibracao.regra_decisao_aprovada,
        ) if erro is not None else "nao_avaliado"
        itens.append({
            "ponto": ponto,
            "referencia": ponto.referencia,
            "resultado": erro,
            "incerteza": incerteza,
            "fator": orcamento.get("fator") if orcamento else ponto.fator_abrangencia,
            "veff": ponto.graus_liberdade_efetivos,
            "tolerancia": (calibracao.limite_inferior, calibracao.limite_superior) if calibracao.regra_decisao != "sem_avaliacao" else None,
            "conformidade": conformidade,
            "orcamento": orcamento,
        })
    return itens


def pendencias_agrupadas(pendencias):
    """Agrupa mensagens por causa, sem esconder a pendência por ponto."""
    grupos = []
    por_chave = {}
    for texto in pendencias:
        if texto.startswith("Ponto ") and ":" in texto:
            prefixo, detalhe = texto.split(":", 1)
            chave = detalhe.strip()
            item = por_chave.get(chave)
            if item is None:
                item = {"texto": chave, "pontos": []}
                por_chave[chave] = item
                grupos.append(item)
            item["pontos"].append(prefixo.replace("Ponto ", ""))
        else:
            grupos.append({"texto": texto, "pontos": []})
    return grupos


def analise_tecnica_automatica(calibracao, itens):
    pontos = len(itens)
    modelo = calibracao.get_modelo_calculo_display() or "modelo registrado"
    return f"Método/modelo: {modelo}. Foram registrados {pontos} ponto(s); os resultados e o sinal do erro foram calculados a partir das leituras preservadas."


def justificativa_incerteza_automatica(calibracao, itens):
    if not itens or any(not item["orcamento"] for item in itens):
        return ""
    fatores = sorted({str(item["fator"]) for item in itens if item["fator"] is not None})
    fontes = sum(item["ponto"].fontes_incerteza.count() for item in itens)
    config = getattr(calibracao, "configuracao_padrao", None)
    prob = getattr(config, "probabilidade_abrangencia", "") if config else ""
    texto = f"Orçamento composto com {fontes} fonte(s) registrada(s) nos pontos; fator(es) k: {', '.join(fatores)}."
    if prob:
        texto += f" Probabilidade declarada na configuração aprovada: {prob}."
    return texto


def exigir_aprovador(usuario):
    if not getattr(usuario, "is_authenticated", False) or not usuario.has_perm("calibracao.aprovar_calibracaotrena"):
        raise PermissionDenied("É necessária permissão de aprovação técnica de certificados de trena.")


@transaction.atomic
def criar_revisao(calibracao, *, usuario, motivo):
    """Cria uma nova revisão sem alterar o certificado aprovado de origem."""
    exigir_aprovador(usuario)
    if calibracao.status != CalibracaoTrena.Status.APROVADA:
        raise ValidationError("Somente uma calibração oficialmente aprovada pode originar uma revisão.")
    if not motivo or not motivo.strip():
        raise ValidationError("Informe o motivo da revisão e seu impacto.")
    if (calibracao.modelo_calculo_snapshot or {}).get("emissao") != "oficial":
        raise ValidationError("A revisão só pode ser criada a partir de uma emissão oficial.")

    revisoes = list(CalibracaoTrena.objects.filter(
        Q(pk=calibracao.pk) | Q(revisao_de=calibracao)
    ).values_list("revisao", flat=True))
    if not all((valor or "").isdigit() for valor in revisoes):
        raise ValidationError("Não foi possível determinar a próxima revisão numérica.")
    largura = max(2, len(calibracao.revisao or "00"))
    proxima = max(int(valor or 0) for valor in revisoes) + 1

    campos = {}
    for field in calibracao._meta.concrete_fields:
        if field.primary_key or field.auto_created or field.name in {
            "status", "revisor", "revisado_em", "aprovado_por", "aprovado_em",
            "motivo_rejeicao", "certificado_numero", "certificado_pdf", "data_emissao",
            "validacao_metrologica_aprovada", "modelo_calculo_snapshot", "revisao",
            "revisao_de", "motivo_revisao", "criado_em", "atualizado_em", "etiqueta_qr",
        }:
            continue
        campos[field.attname] = getattr(calibracao, field.attname)
    nova = CalibracaoTrena.objects.create(
        **campos,
        revisao=f"{proxima:0{largura}d}", revisao_de=calibracao,
        motivo_revisao=motivo.strip(), status=CalibracaoTrena.Status.RASCUNHO,
        # A revisão é do mesmo certificado: conserva o número e altera apenas
        # o campo de revisão. O PDF, a aprovação e a assinatura continuam novos.
        certificado_numero=calibracao.certificado_numero, certificado_pdf=None, data_emissao=None,
        modelo_calculo_snapshot={}, validacao_metrologica_aprovada=False,
        etiqueta_qr=None, revisor=None, revisado_em=None, aprovado_por=None,
        aprovado_em=None, motivo_rejeicao="", criado_por=usuario,
    )

    pontos, fontes = {}, {}
    for ponto in calibracao.pontos.order_by("ordem", "pk"):
        novo_ponto = TrenaPonto.objects.create(
            calibracao=nova,
            **{field.name: getattr(ponto, field.attname) for field in TrenaPonto._meta.concrete_fields
               if not field.primary_key and field.name != "calibracao"},
        )
        pontos[ponto.pk] = novo_ponto
        for leitura in ponto.leituras.order_by("ordem", "pk"):
            TrenaLeitura.objects.create(ponto=novo_ponto, ordem=leitura.ordem, valor=leitura.valor)
        for fonte in ponto.fontes_incerteza.order_by("pk"):
            nova_fonte = TrenaIncertezaFonte.objects.create(
                ponto=novo_ponto,
                **{field.name: getattr(fonte, field.attname) for field in TrenaIncertezaFonte._meta.concrete_fields
                   if not field.primary_key and field.name != "ponto"},
            )
            fontes[fonte.pk] = nova_fonte
    for ponto in calibracao.pontos.order_by("ordem", "pk"):
        for correlacao in ponto.correlacoes.select_related("fonte_a", "fonte_b").order_by("pk"):
            TrenaCorrelacao.objects.create(
                ponto=pontos[ponto.pk], fonte_a=fontes[correlacao.fonte_a_id],
                fonte_b=fontes[correlacao.fonte_b_id], coeficiente=correlacao.coeficiente,
                justificativa=correlacao.justificativa,
            )
    for uso in calibracao.padroes_utilizados.order_by("pk"):
        TrenaPadrao.objects.create(
            calibracao=nova, padrao=uso.padrao, funcao=uso.funcao,
            identificacao_historica=uso.identificacao_historica,
        )
    TrenaEvento.objects.create(
        calibracao=nova, acao="criacao_revisao", para_status=nova.status,
        justificativa=motivo.strip(), usuario=usuario,
    )
    TrenaEvento.objects.create(
        calibracao=calibracao, acao="origem_revisao", de_status=calibracao.status,
        para_status=calibracao.status, justificativa=f"Nova revisão {nova.revisao} criada.", usuario=usuario,
    )
    return nova


def dados_emissao(calibracao):
    """Inclui dependências do PDF e do cálculo para detectar alterações posteriores."""
    ignorados = ("status", "revisor", "revisado_em", "aprovado_por", "aprovado_em", "motivo_rejeicao", "validacao_metrologica_aprovada", "criado_por")
    dados = model_to_dict(calibracao, exclude=ignorados)
    dados.update(numero=calibracao.certificado_numero, versao=calibracao.modelo_calculo_versao,
        instrumento=model_to_dict(calibracao.instrumento), cliente=model_to_dict(calibracao.instrumento.cliente),
        procedimento=model_to_dict(calibracao.procedimento) if calibracao.procedimento_id else None,
        responsavel=model_to_dict(calibracao.responsavel_tecnico_ref) if calibracao.responsavel_tecnico_ref_id else None,
        executante=model_to_dict(calibracao.tecnico_executante_ref) if calibracao.tecnico_executante_ref_id else None,
        padroes=list(calibracao.padroes_utilizados.order_by("pk").values()),
        pontos=[{"ponto": model_to_dict(p), "leituras": list(p.leituras.order_by("ordem").values()),
                 "fontes": list(p.fontes_incerteza.order_by("pk").values()),
                 "correlacoes": list(p.correlacoes.order_by("pk").values())}
                for p in calibracao.pontos.order_by("ordem")])
    # FileFields e objetos relacionados não JSON são representados pelo nome/PK.
    def normalizar(valor):
        if isinstance(valor, dict):
            return {chave: normalizar(item) for chave, item in valor.items()}
        if isinstance(valor, (list, tuple)):
            return [normalizar(item) for item in valor]
        if hasattr(valor, "name") and hasattr(valor, "storage"):
            return valor.name
        if hasattr(valor, "pk"):
            return str(valor.pk)
        return valor
    return json.loads(json.dumps(normalizar(dados), cls=DjangoJSONEncoder, sort_keys=True))


def hash_dados(dados):
    return hashlib.sha256(json.dumps(dados, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def pendencias_emissao(calibracao):
    pendencias = pendencias_rascunho(calibracao)
    if not (calibracao.revisao or "00").isdigit():
        pendencias.append("A revisão do certificado deve ser numérica, por exemplo 00.")
    if calibracao.origem_certificado != "emitido_ds":
        pendencias.append("A emissão oficial exige origem Emitido pela DS Científica.")
    for campo, rotulo in (("local_calibracao", "local de calibração"), ("responsavel_tecnico_ref_id", "responsável técnico"), ("tecnico_executante_ref_id", "técnico executante"), ("resolucao", "resolução")):
        if not getattr(calibracao, campo):
            pendencias.append(f"Informe {rotulo}.")
    for pessoa in (calibracao.responsavel_tecnico_ref, calibracao.tecnico_executante_ref):
        if pessoa and not pessoa.ativo:
            pendencias.append(f"O responsável {pessoa.nome} está inativo.")
    if calibracao.data_calibracao > timezone.localdate():
        pendencias.append("A data da calibração não pode estar no futuro.")
    ambiente = calibracao.condicoes_ambientais or {}
    for chave in ("temperatura_inicial", "temperatura_final"):
        if ambiente.get(chave) in (None, ""):
            pendencias.append(f"Registre {chave.replace('_', ' ')}.")
    if calibracao.regra_decisao != "sem_avaliacao":
        if not (calibracao.regra_decisao_aprovada and calibracao.criterio_aceite_cliente and calibracao.criterio_origem):
            pendencias.append("Documente o critério e a regra de decisão aprovada e acordada com o cliente.")
    elif calibracao.resultado_final_status:
        pendencias.append("Remova o status de conformidade ou selecione e aprove uma regra de decisão.")
    for uso in calibracao.padroes_utilizados.select_related("padrao"):
        h = uso.identificacao_historica or {}
        if not h.get("laboratorio_emitente") or not h.get("certificado_arquivo"):
            pendencias.append(f"Padrão {uso.padrao.codigo}: complete a identificação do certificado histórico.")
        try:
            if not date.fromisoformat(h.get("data_calibracao") or "") <= calibracao.data_calibracao <= date.fromisoformat(h.get("vencimento") or ""):
                pendencias.append(f"Padrão {uso.padrao.codigo}: certificado fora da data de uso.")
        except (TypeError, ValueError):
            pendencias.append(f"Padrão {uso.padrao.codigo}: datas históricas incompletas.")
        if uso.padrao.status == "suspenso":
            pendencias.append(f"Padrão {uso.padrao.codigo}: suspenso.")
    for ponto in calibracao.pontos.order_by("ordem"):
        fontes = list(ponto.fontes_incerteza.all())
        if len(fontes) < 2 or not any(f.tipo == "A" for f in fontes):
            pendencias.append(f"Ponto {ponto.ordem}: orçamento incompleto; avalie repetitividade, resolução e demais influências além do padrão.")
        if any(f.status_validacao != "validada" for f in fontes):
            pendencias.append(f"Ponto {ponto.ordem}: valide tecnicamente todas as fontes de incerteza.")
        try:
            if calcular_ponto_indicacao(ponto) is None:
                raise ValueError("leituras incompletas")
            calcular_orcamento_ponto(ponto, ponto.fator_abrangencia)
        except (ValidationError, ValueError, ArithmeticError) as exc:
            pendencias.append(f"Ponto {ponto.ordem}: cálculo inválido ({exc}).")
    return list(dict.fromkeys(pendencias))


@transaction.atomic
def preparar_emissao_oficial(calibracao, *, usuario, justificativa):
    """Reabre aprovação legada de teste preservando PDF, número e auditoria."""
    from .trena_fluxo import _evento
    from certificados.services import certificado_publico_da_calibracao
    from documentos.services.assinaturas import substituir_assinaturas_do_objeto
    exigir_aprovador(usuario)
    c = CalibracaoTrena.objects.select_for_update().get(pk=calibracao.pk)
    certificado = certificado_publico_da_calibracao(c)
    if c.status != c.Status.APROVADA or (c.modelo_calculo_snapshot or {}).get("emissao") == "oficial" or (certificado and certificado.publicado):
        raise ValidationError("Somente a aprovação antiga de teste, ainda não publicada, pode ser preparada para emissão oficial.")
    if not justificativa or not justificativa.strip():
        raise ValidationError("Informe a justificativa da preparação.")
    arquivo_anterior = c.certificado_pdf.name
    substituir_assinaturas_do_objeto(c)
    c.status = c.Status.RASCUNHO
    c.validacao_metrologica_aprovada = False
    c.motivo_rejeicao = justificativa.strip()
    c.save(update_fields=("status", "validacao_metrologica_aprovada", "motivo_rejeicao", "atualizado_em"))
    _evento(c, "preparacao_emissao_oficial", c.Status.APROVADA, c.status, usuario,
        f"{justificativa.strip()} PDF anterior preservado: {arquivo_anterior}")
    return c


@transaction.atomic
def aprovar_oficial(calibracao, *, usuario, justificativa, confirmado=False, probabilidade="", justificativa_incerteza=""):
    from calibracao.models import garantir_numero_certificado
    from .trena_fluxo import _evento, _registrar_certificado_oficial_rascunho
    from .trena_pdf import gerar_pdf_oficial
    exigir_aprovador(usuario)
    if not confirmado or not justificativa.strip() or not probabilidade.strip() or not justificativa_incerteza.strip():
        raise ValidationError("Confirme a aprovação técnica e registre método, orçamento, probabilidade de abrangência e justificativa de k.")
    c = CalibracaoTrena.objects.select_for_update().get(pk=calibracao.pk)
    if c.status != c.Status.EM_REVISAO:
        raise ValidationError("Envie a calibração para revisão antes da aprovação oficial.")
    pendencias = pendencias_emissao(c)
    if pendencias:
        raise ValidationError(pendencias)
    c.full_clean()
    c._etiqueta_qr_selecionada_id = c.etiqueta_qr_id
    c.certificado_numero = garantir_numero_certificado(c, field_name="certificado_numero")
    c.data_emissao = timezone.localdate()
    c.modelo_calculo_versao = MODELO_TRENA_VERSAO
    dados = dados_emissao(c)
    c.modelo_calculo_snapshot = {"emissao": "oficial", "versao": MODELO_TRENA_VERSAO, "dados": dados, "dados_sha256": hash_dados(dados),
        "aprovacao": {"usuario": usuario.get_username(), "usuario_id": str(usuario.pk), "justificativa": justificativa.strip(),
            "probabilidade": probabilidade.strip(), "justificativa_incerteza": justificativa_incerteza.strip()}}
    pdf = gerar_pdf_oficial(c)
    c.modelo_calculo_snapshot["pdf_sha256"] = hashlib.sha256(pdf).hexdigest()
    c.certificado_pdf.save(f"{c.certificado_numero} - rev{c.revisao}.pdf", ContentFile(pdf), save=False)
    c.status = c.Status.APROVADA
    c.validacao_metrologica_aprovada = True
    c.aprovado_por = c.revisor = usuario
    c.aprovado_em = c.revisado_em = timezone.now()
    c.save(update_fields=("certificado_numero", "certificado_pdf", "data_emissao", "modelo_calculo_versao", "modelo_calculo_snapshot", "status", "validacao_metrologica_aprovada", "aprovado_por", "aprovado_em", "revisor", "revisado_em", "atualizado_em"))
    _registrar_certificado_oficial_rascunho(c, pdf, usuario, oficial=True)
    _evento(c, "aprovacao_oficial", c.Status.EM_REVISAO, c.status, usuario, justificativa)
    return c


def pdf_oficial_integro(c):
    snapshot = c.modelo_calculo_snapshot or {}
    if c.status != c.Status.APROVADA or not c.validacao_metrologica_aprovada or snapshot.get("emissao") != "oficial":
        raise ValidationError("É necessária aprovação oficial. Um PDF de teste não pode ser assinado ou publicado como certificado oficial.")
    if hash_dados(dados_emissao(c)) != snapshot.get("dados_sha256"):
        raise ValidationError("Os dados foram alterados após a aprovação oficial. A emissão precisa de nova revisão técnica.")
    if not c.certificado_pdf:
        raise ValidationError("O PDF oficial aprovado não foi encontrado.")
    with c.certificado_pdf.open("rb") as arquivo:
        pdf = arquivo.read()
    if hashlib.sha256(pdf).hexdigest() != snapshot.get("pdf_sha256"):
        raise ValidationError("O PDF foi alterado após a aprovação oficial.")
    return pdf
