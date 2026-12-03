"""Análise gerencial sobre agregações; nunca grava estimativas como custo real."""
from decimal import Decimal
from django.db.models import F, Sum, Q, Max
from django.db.models.functions import TruncMonth
from django.utils import timezone
from .models import Lancamento, Rateio, ZERO
from .services import dinheiro, percentual


def alertas_operacao(op, resumo):
    alertas = []
    def add(codigo, texto, acao):
        alertas.append({"chave": f"{op.pk}:{codigo}", "texto": texto, "acao": acao,
                        "responsavel": str(op.responsavel) if op.responsavel_id else "Responsável não definido"})
    if not resumo["orcamento"] or resumo["orcamento"].snapshot.get("cobertura") == "sem_estimativa":
        add("orcamento", "Estimativa de custos não aprovada.", "Cadastrar o custo restante e aprovar orçamento.")
    if resumo["rascunhos"]:
        add("rascunhos", f'{resumo["rascunhos"]} lançamento(s) não confirmado(s).', "Revisar origem, valor e confirmar.")
    if resumo["resultado"] < 0:
        add("deficit", f'Resultado realizado: R$ {resumo["resultado"]}.', "Verificar custos, receitas e desvios.")
    if resumo["margem"] is not None and resumo["margem"] < op.margem_minima:
        add("margem", f'Margem bruta {resumo["margem"]}% abaixo de {op.margem_minima}%.', "Analisar escopo e preço.")
    if op.limite_desvio and resumo["desvio_percentual"] is not None and resumo["desvio_percentual"] > op.limite_desvio:
        add("desvio", f'Desvio de custo {resumo["desvio_percentual"]}% excede {op.limite_desvio}%.', "Revisar projeção de custo final.")
    if resumo["comprometido"]:
        add("comprometido", f'R$ {resumo["comprometido"]} em compromissos abertos.', "Realizar ou estornar os compromissos.")
    if resumo["custo_garantia"]:
        add("garantia", f'R$ {resumo["custo_garantia"]} em retrabalho/garantia.', "Revisar causas e ações corretivas.")
    return alertas


def evolucao_mensal(qs):
    rows = list(qs.annotate(mes=TruncMonth("competencia")).values("mes").annotate(
        custo=Sum(F("valor")*F("sentido"), filter=Q(natureza="custo")),
        receita=Sum(F("valor")*F("sentido"), filter=Q(natureza="receita")),
    ).order_by("-mes")[:12])
    rows.reverse()
    maior = max([max(x["custo"] or ZERO, x["receita"] or ZERO) for x in rows] or [Decimal("1")])
    for row in rows:
        row["custo"] = row["custo"] or ZERO
        row["receita"] = row["receita"] or ZERO
        row["escala"] = max(maior, Decimal("1"))
    return rows


def estatisticas(qs):
    # Até 1000 operações mais recentes; agregado por operação, nunca por todas as linhas.
    agrupado = qs.filter(natureza="custo").values("operacao_id").annotate(
        total=Sum(F("valor")*F("sentido")), ultima=Max("competencia"),
    ).order_by("-ultima")[:1001]
    dados = list(agrupado)
    truncado = len(dados) > 1000
    valores = sorted(x["total"] for x in dados[:1000])
    n = len(valores)
    if not n:
        return {"n": 0, "truncado": False}
    media = sum(valores, ZERO)/n
    mediana = valores[n//2] if n % 2 else (valores[n//2-1]+valores[n//2])/2
    dispersao = (sum((v-media)**2 for v in valores)/n).sqrt()
    return {"n": n, "media": dinheiro(media), "mediana": dinheiro(mediana),
            "minimo": valores[0], "maximo": valores[-1], "desvio_padrao": dinheiro(dispersao),
            "insuficiente": n < 5, "truncado": truncado, "atualizado_em": timezone.now()}

