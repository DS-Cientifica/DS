import csv
from decimal import Decimal
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Sum, F, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.utils.dateparse import parse_date
from .models import OperacaoEconomica, Lancamento, ZERO
from .forms import RevisaoForm, SituacaoForm
from .services import resumo_operacao, aprovar_orcamento, mudar_situacao, percentual
from .analytics import alertas_operacao, evolucao_mensal, estatisticas

# A permissão de operação concede a visão gerencial completa dos seus valores.
def acesso(request):
    if not request.user.has_perm("custos.view_operacaoeconomica"):
        raise PermissionDenied


def contexto(request, title, **extra):
    return {**admin.site.each_context(request), "title": title, **extra}


def operacao(request, pk):
    acesso(request)
    op = get_object_or_404(OperacaoEconomica.objects.select_related("cliente", "proposta"), pk=pk)
    revisao = RevisaoForm()
    situacao = SituacaoForm()
    if request.method == "POST":
        acao = request.POST.get("acao")
        try:
            if acao == "orcamento":
                revisao = RevisaoForm(request.POST)
                if revisao.is_valid():
                    aprovar_orcamento(op.pk, request.user, **revisao.cleaned_data)
                    messages.success(request, "Revisão do orçamento preservada.")
                    return redirect("custos:operacao", pk=pk)
            elif acao == "situacao":
                situacao = SituacaoForm(request.POST)
                if situacao.is_valid():
                    mudar_situacao(op.pk, request.user, **situacao.cleaned_data)
                    messages.success(request, "Situação atualizada com histórico.")
                    return redirect("custos:operacao", pk=pk)
            else:
                raise ValidationError("Ação inválida.")
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
    resumo = resumo_operacao(op)
    divergencia = bool(op.proposta_id and resumo["orcamento"] and (
        Decimal(resumo["orcamento"].snapshot.get("receita_comercial_referencia") or resumo["orcamento"].receita) != op.proposta.total or
        resumo["orcamento"].revisao_proposta != op.proposta.revisao))
    return TemplateResponse(request, "custos/operacao.html", contexto(request, str(op),
        op=op, resumo=resumo, alertas=alertas_operacao(op, resumo), divergencia=divergencia, revisao_form=revisao, situacao_form=situacao,
        lancamentos=op.lancamentos.select_related("tarifa")[:100],
        historico=op.eventos.select_related("usuario")[:30],
        orcamentos=op.orcamentos.order_by("-revisao"),
        ordens=[x.ordem_servico for x in op.ordens_vinculadas.select_related("ordem_servico")] or (op.proposta.ordens_servico.all() if op.proposta_id else []),
        visitas=op.proposta.planejamentos_servico.all() if op.proposta_id else []))


def dashboard(request):
    acesso(request)
    ops = OperacaoEconomica.objects.select_related("cliente", "proposta")
    situacao = request.GET.get("situacao", "")
    if situacao in ("aberta", "perdida", "encerrada"):
        ops = ops.filter(situacao=situacao)
    busca = request.GET.get("q", "").strip()
    if busca:
        ops = ops.filter(Q(titulo__icontains=busca) | Q(cliente__nome_empresa__icontains=busca))
    totais = Lancamento.objects.filter(operacao__in=ops, estado="confirmado", cenario="realizado").aggregate(
        custo=Sum(F("valor") * F("sentido"), filter=Q(natureza="custo")),
        receita=Sum(F("valor") * F("sentido"), filter=Q(natureza="receita")),
        recebimentos=Sum(F("valor") * F("sentido"), filter=Q(natureza="recebimento")),
        pagamentos=Sum(F("valor") * F("sentido"), filter=Q(natureza="pagamento")),
        perdas=Sum(F("valor") * F("sentido"), filter=Q(natureza="custo", operacao__situacao="perdida")))
    totais = {k: v or ZERO for k, v in totais.items()}
    totais["resultado"] = totais["receita"] - totais["custo"]
    totais["margem"] = percentual(totais["resultado"], totais["receita"])
    totais["caixa"] = totais["recebimentos"] - totais["pagamentos"]
    from django.core.paginator import Paginator
    page = Paginator(ops, 25).get_page(request.GET.get("page"))
    linhas = [(op, resumo_operacao(op)) for op in page]
    return TemplateResponse(request, "custos/dashboard.html", contexto(request, "Gestão de Custos",
        totais=totais, linhas=linhas, page=page, busca=busca, situacao=situacao,
        mensal=evolucao_mensal(Lancamento.objects.filter(operacao__in=ops, estado="confirmado", cenario="realizado"))))


DIMENSOES = {
    "cliente": ("operacao__cliente_id", "operacao__cliente__nome_empresa", "Cliente"),
    "oportunidade": ("operacao__oportunidade_id", "operacao__oportunidade__titulo", "Oportunidade"),
    "proposta": ("operacao__proposta_id", "operacao__proposta__codigo", "Proposta"),
    "os": ("ordem_servico_id", "ordem_servico__numero", "Ordem de serviço"),
    "equipamento": ("equipamento_id", "equipamento__codigo", "Equipamento"),
    "visita": ("visita_id", "visita__codigo", "Visita"),
    "venda": ("produto_id", "produto__nome", "Produto / serviço vendido"),
    "centro": ("centro_id", "centro__nome", "Centro de custos"),
    "categoria": ("categoria", "categoria", "Categoria"),
    "tecnico": ("colaborador_id", "colaborador__nome", "Colaborador"),
    "modalidade": ("operacao__modalidade", "operacao__modalidade", "Modalidade"),
    "etapa": ("etapa", "etapa", "Etapa do ciclo"),
    "situacao": ("operacao__situacao", "operacao__situacao", "Situação da operação"),
}


def celula_csv(value):
    value = str(value)
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else value


def relatorio(request):
    acesso(request)
    if request.GET.get("formato") in ("csv", "xlsx", "pdf") and not request.user.has_perm("custos.exportar_custos"):
        raise PermissionDenied
    dimensao = request.GET.get("dimensao", "cliente")
    if dimensao not in DIMENSOES:
        dimensao = "cliente"
    campo_id, campo_nome, rotulo = DIMENSOES[dimensao]
    qs = Lancamento.objects.filter(estado="confirmado", cenario="realizado")
    referencia = request.GET.get("referencia")
    if referencia:
        try:
            qs = qs.filter(**{campo_id: referencia})
        except (ValueError, ValidationError):
            qs = qs.none()
    erros = []
    datas = {}
    for param, filtro in (("inicio", "competencia__gte"), ("fim", "competencia__lte")):
        raw = request.GET.get(param, "")
        if raw:
            try:
                data = parse_date(raw)
            except ValueError:
                data = None
            if data is None:
                erros.append("Informe datas válidas no formato AAAA-MM-DD.")
            else:
                datas[param] = data
                qs = qs.filter(**{filtro: data})
    if datas.get("inicio") and datas.get("fim") and datas["inicio"] > datas["fim"]:
        erros.append("Data inicial posterior à final.")
    if erros:
        qs = qs.none()
    campos = list(dict.fromkeys([campo_id, campo_nome]))
    rows = qs.values(*campos).annotate(
        custo=Sum(F("valor") * F("sentido"), filter=Q(natureza="custo")),
        receita=Sum(F("valor") * F("sentido"), filter=Q(natureza="receita")),
        recebimentos=Sum(F("valor") * F("sentido"), filter=Q(natureza="recebimento")),
        pagamentos=Sum(F("valor") * F("sentido"), filter=Q(natureza="pagamento")),
    ).order_by(campo_nome)
    linhas = []
    for row in rows:
        receita, custo = row["receita"] or ZERO, row["custo"] or ZERO
        linhas.append({"nome": row[campo_nome] or "Sem atribuição", "receita": receita, "custo": custo,
            "resultado": receita-custo, "margem": percentual(receita-custo, receita),
            "recebimentos": row["recebimentos"] or ZERO, "pagamentos": row["pagamentos"] or ZERO})
    if request.GET.get("formato") in ("xlsx", "pdf") and not erros:
        from .exports import exportar
        return exportar(linhas, rotulo, request.GET["formato"], request.GET.get("inicio", ""), request.GET.get("fim", ""))
    if request.GET.get("formato") == "csv" and not erros:
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="custos_rentabilidade.csv"'
        response.write("\ufeff")
        writer = csv.writer(response, delimiter=";")
        writer.writerow([rotulo, "Receita por competência", "Custo", "Resultado", "Margem %", "Recebimentos", "Pagamentos"])
        for row in linhas:
            writer.writerow([celula_csv(row[k]) if k == "nome" else row[k] if row[k] is not None else ""
                             for k in ("nome", "receita", "custo", "resultado", "margem", "recebimentos", "pagamentos")])
        return response
    return TemplateResponse(request, "custos/relatorio.html", contexto(request, "Relatórios de custos e rentabilidade",
        linhas=linhas, dimensoes=[(k, v[2]) for k, v in DIMENSOES.items()], dimensao=dimensao, erros=erros))


def historico(request):
    acesso(request)
    qs = Lancamento.objects.filter(estado="confirmado", cenario="realizado")
    if request.GET.get("incluir_atipicas") != "1":
        qs = qs.filter(operacao__atipica=False)
    inicio, fim = request.GET.get("inicio", ""), request.GET.get("fim", "")
    erro = ""
    for raw, filtro in ((inicio, "competencia__gte"), (fim, "competencia__lte")):
        if raw:
            try:
                data = parse_date(raw)
            except ValueError:
                data = None
            if data:
                qs = qs.filter(**{filtro: data})
            else:
                erro = "Período inválido."
                qs = qs.none()
    modalidade = request.GET.get("modalidade", "")
    if modalidade:
        qs = qs.filter(operacao__modalidade=modalidade)
    from .models import MODALIDADES
    return TemplateResponse(request, "custos/historico.html", contexto(request, "Base histórica de custos",
        estatisticas=estatisticas(qs), erro=erro, modalidades=MODALIDADES))


def conciliacao(request):
    acesso(request)
    from .models import VinculoFinanceiro, Rateio
    from .services import pendencias_financeiras
    from django.core.paginator import Paginator
    page = Paginator(VinculoFinanceiro.objects.select_related("operacao", "conta_pagar", "conta_receber").order_by("pk"), 50).get_page(request.GET.get("page"))
    linhas = []
    for v in page:
        try:
            delta = pendencias_financeiras(v)
            pendencia = "; ".join(f"{k[0]} em {k[1]:%d/%m/%Y}: R$ {d}" for k, d in delta) or "Saldos conciliados"
        except ValidationError as exc:
            pendencia = "; ".join(exc.messages)
        linhas.append((v, pendencia))
    return TemplateResponse(request, "custos/conciliacao.html", contexto(request, "Conciliação financeira e rateios",
        linhas=linhas, page=page, rateios=Rateio.objects.select_related("centro").order_by("-competencia")[:50]))

