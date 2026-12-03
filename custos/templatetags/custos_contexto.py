from django import template
from django.urls import reverse
from django.db.models import Sum, F, Q
from custos.models import Lancamento, OperacaoEconomica
register = template.Library()


@register.inclusion_tag("custos/contexto.html", takes_context=True)
def painel_custos(context, original):
    request = context.get("request")
    if not original or not request or not request.user.has_perm("custos.view_operacaoeconomica"):
        return {}
    mapa = {
        "comercial.proposta": ("proposta", "operacao__proposta_id"),
        "clientes.cliente": ("cliente", "operacao__cliente_id"),
        "calibracao.ordemservico": ("os", "ordem_servico_id"),
        "calibracao.instrumento": ("equipamento", "equipamento_id"),
        "planejamento.planejamentoservico": ("visita", "visita_id"),
    }
    config = mapa.get(original._meta.label_lower)
    if not config:
        return {}
    dimensao, campo = config
    qs = Lancamento.objects.filter(estado="confirmado", cenario="realizado", **{campo: original.pk})
    r = qs.aggregate(custo=Sum(F("valor")*F("sentido"), filter=Q(natureza="custo")),
                     receita=Sum(F("valor")*F("sentido"), filter=Q(natureza="receita")))
    result = {"visivel": True, "custo": r["custo"] or 0, "receita": r["receita"] or 0,
              "url": reverse("custos:relatorio") + f"?dimensao={dimensao}&referencia={original.pk}"}
    if dimensao == "proposta":
        op = OperacaoEconomica.objects.filter(proposta=original).first()
        if op:
            result["operacao_url"] = reverse("custos:operacao", args=[op.pk])
        elif request.user.has_perm("custos.add_operacaoeconomica"):
            result["nova_url"] = reverse("admin:custos_operacaoeconomica_add") + f"?proposta={original.pk}&cliente={original.cliente_id}"
    return result

