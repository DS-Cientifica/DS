"""Serviços transacionais; a autorização também é verificada fora das views."""
from decimal import Decimal, ROUND_DOWN
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum, F, DecimalField
from django.utils import timezone
from .models import (
    ZERO, CENT, dinheiro, OperacaoEconomica, Lancamento, OrcamentoAprovado,
    EventoCusto, Rateio, VinculoFinanceiro,
)


def autorizar(usuario, permissao="gerenciar_custos"):
    if not usuario or not usuario.is_active or not usuario.is_staff or not usuario.has_perm(f"custos.{permissao}"):
        raise PermissionDenied


def registrar(op, acao, descricao, usuario=None, dados=None):
    return EventoCusto.objects.create(operacao=op, acao=acao, descricao=descricao,
                                     usuario=usuario, dados=dados or {})


def soma(qs):
    return qs.aggregate(total=Sum(F("valor") * F("sentido"),
        output_field=DecimalField(max_digits=20, decimal_places=2)))["total"] or ZERO


def percentual(resultado, receita):
    return dinheiro(resultado / receita * 100) if receita > 0 else None


def resumo_operacao(op):
    qs = op.lancamentos.filter(estado="confirmado")
    atual = qs.filter(cenario="realizado")
    from django.db.models import Q
    total = F("valor") * F("sentido")
    valores = atual.aggregate(
        custo=Sum(total, filter=Q(natureza="custo")),
        variavel=Sum(total, filter=Q(natureza="custo", comportamento="variavel") & ~Q(categoria__in=["tributo", "desconto"])),
        receita=Sum(total, filter=Q(natureza="receita")),
        recebimento=Sum(total, filter=Q(natureza="recebimento")),
        pagamento=Sum(total, filter=Q(natureza="pagamento")),
        tributos=Sum(total, filter=Q(natureza="custo", categoria="tributo")),
        deducoes=Sum(total, filter=Q(natureza="custo", categoria="desconto")),
        financeiros=Sum(total, filter=Q(natureza="custo", categoria="financeiro")),
        garantia=Sum(total, filter=Q(natureza="custo", categoria__in=["garantia", "retrabalho"])),
    )
    valores = {k: v or ZERO for k, v in valores.items()}
    custo, variavel, receita = valores["custo"], valores["variavel"], valores["receita"]
    recebimento, pagamento = valores["recebimento"], valores["pagamento"]
    liquida = receita - valores["tributos"] - valores["deducoes"]
    operacionais = custo - valores["tributos"] - valores["deducoes"] - valores["financeiros"]
    comprometido = soma(qs.filter(natureza="custo", cenario="comprometido"))
    restante = soma(qs.filter(natureza="custo", cenario="previsto"))
    provisionado = soma(qs.filter(natureza="custo", cenario="provisionado"))
    orcamento = op.orcamentos.order_by("-revisao").first()
    inicial = op.orcamentos.order_by("revisao").first()
    previsto = orcamento.custo if orcamento else soma(qs.filter(natureza="custo", cenario="previsto"))
    contratada = orcamento.receita if orcamento else ZERO
    resultado = receita - custo
    return {
        "custo": custo, "custo_variavel": variavel, "receita": receita,
        "recebimentos": recebimento, "pagamentos": pagamento, "caixa": recebimento - pagamento,
        "custo_previsto": previsto, "contratada": contratada,
        "resultado": resultado, "margem": percentual(resultado, receita),
        "receita_liquida": liquida, "tributos": valores["tributos"], "deducoes": valores["deducoes"],
        "custo_operacional": operacionais, "resultado_operacional": liquida - operacionais,
        "margem_operacional": percentual(liquida - operacionais, liquida),
        "margem_liquida": percentual(resultado, liquida),
        "contribuicao": liquida - variavel,
        "margem_contribuicao": percentual(liquida - variavel, liquida),
        "comprometido": comprometido, "restante": restante, "provisionado": provisionado,
        "projecao_custo": custo + comprometido + restante + provisionado,
        "resultado_projetado": contratada - custo - comprometido - restante - provisionado,
        "desvio_percentual": percentual(custo - previsto, previsto),
        "resultado_previsto": contratada - previsto,
        "margem_prevista": percentual(contratada - previsto, contratada),
        "desvio_custo": custo - previsto,
        "roi_operacional": percentual(resultado, custo),
        "margem_inicial": percentual(inicial.receita - inicial.custo, inicial.receita) if inicial else None,
        "custo_garantia": valores["garantia"],
        "orcamento": orcamento,
        "rascunhos": op.lancamentos.filter(estado="rascunho").count(),
    }


def _aberta(op):
    if op.situacao == "encerrada":
        raise ValidationError("Operação encerrada. Reabra com justificativa antes de lançar valores.")


@transaction.atomic
def confirmar(lancamento_id, usuario):
    autorizar(usuario)
    item = Lancamento.objects.get(pk=lancamento_id)
    op = OperacaoEconomica.objects.select_for_update().get(pk=item.operacao_id)
    _aberta(op)
    item = Lancamento.objects.select_for_update().get(pk=lancamento_id)
    if item.estado == "confirmado":
        return item
    if item.memoria_snapshot.get("pendencia"):
        raise ValidationError("Apontamento sem tarifa histórica: informe o valor autorizado e a justificativa antes de confirmar.")
    # Recalcula e valida tarifa vigente no momento da confirmação.
    item.estado = "confirmado"
    item.confirmado_em = timezone.now()
    item.confirmado_por = usuario
    item.save()
    registrar(op, "confirmacao", item.descricao, usuario,
              {"lancamento": str(item.pk), "valor": str(item.valor)})
    return item


@transaction.atomic
def estornar(lancamento_id, usuario, motivo):
    autorizar(usuario)
    if not motivo.strip():
        raise ValidationError("Informe a justificativa do estorno.")
    original = Lancamento.objects.get(pk=lancamento_id)
    op = OperacaoEconomica.objects.select_for_update().get(pk=original.operacao_id)
    _aberta(op)
    original = Lancamento.objects.select_for_update().get(pk=lancamento_id)
    if original.estado != "confirmado" or original.estorno_de_id:
        raise ValidationError("Somente um lançamento confirmado original pode ser estornado.")
    if original.vinculo_financeiro_id:
        raise ValidationError("Corrija a conta de origem e sincronize o vínculo financeiro.")
    existente = Lancamento.objects.filter(estorno_de=original).first()
    if existente:
        return existente
    campos = ("operacao_id", "etapa", "natureza", "cenario", "categoria", "comportamento",
              "centro_id", "ordem_servico_id", "equipamento_id", "visita_id", "produto_id", "manutencao_id",
              "colaborador_id", "evento_economico_id", "categoria_detalhe_id", "apropriacao", "area",
              "recorrente", "terceirizado")
    obj = Lancamento.objects.create(
        **{f: getattr(original, f) for f in campos},
        descricao=f"Estorno: {original.descricao}"[:250], competencia=timezone.localdate(),
        valor_unitario=original.valor, sentido=-original.sentido, estorno_de=original,
        memoria=motivo, memoria_snapshot=original.memoria_snapshot,
        referencia_documental=original.referencia_documental, origem="estorno",
        estado="confirmado", confirmado_em=timezone.now(), criado_por=usuario, confirmado_por=usuario)
    registrar(op, "estorno", motivo, usuario, {"original": str(original.pk), "estorno": str(obj.pk)})
    return obj


def _snapshot_orcamento(op, receita, motivo, usuario=None, revisao_proposta=""):
    _aberta(op)
    # Previsto representa custo ainda a incorrer. O já realizado entra uma única vez.
    itens = list(op.lancamentos.filter(estado="confirmado", natureza="custo").order_by("criado_em"))
    custo = sum((x.valor * x.sentido for x in itens), ZERO)
    if custo < 0 or receita < 0:
        raise ValidationError("O orçamento não admite receita ou custo líquido negativos.")
    ultima = op.orcamentos.order_by("-revisao").first()
    dados = {
        "regra": "Custo já realizado + custo previsto ainda a incorrer; BRL",
        "cobertura": "informada" if any(x.cenario == "previsto" for x in itens) else "sem_estimativa",
        "receita_comercial_referencia": str(op.proposta.total) if op.proposta_id else None,
        "aprovacao_parcial": bool(op.proposta_id and receita < op.proposta.total),
        "itens": [{"id": str(x.pk), "descricao": x.descricao, "cenario": x.cenario,
                   "valor": str(x.valor * x.sentido), "memoria": x.memoria_snapshot} for x in itens],
    }
    orc = OrcamentoAprovado.objects.create(operacao=op, revisao=(ultima.revisao + 1 if ultima else 1),
        revisao_proposta=revisao_proposta, receita=dinheiro(receita), custo=dinheiro(custo),
        snapshot=dados, motivo=motivo, criado_por=usuario)
    registrar(op, "orcamento", motivo, usuario, {"revisao": orc.revisao, "receita": str(orc.receita), "custo": str(orc.custo)})
    return orc


@transaction.atomic
def aprovar_orcamento(operacao_id, usuario, motivo, receita=None):
    autorizar(usuario)
    if not motivo.strip():
        raise ValidationError("Informe o motivo da aprovação/revisão.")
    op = OperacaoEconomica.objects.select_for_update().get(pk=operacao_id)
    revisao = ""
    if op.proposta_id:
        proposta = op.proposta
        if proposta.status != "aprovado" or proposta.resultado_fechamento != "positivo":
            raise ValidationError("A proposta ainda não está aprovada.")
        if receita is not None and Decimal(receita) > proposta.total:
            raise ValidationError("Receita parcial maior que o valor da proposta.")
        receita = proposta.total if receita is None else Decimal(receita)
        revisao = proposta.revisao
    if receita is None:
        raise ValidationError("Informe a receita contratada para operação sem proposta.")
    return _snapshot_orcamento(op, Decimal(receita), motivo, usuario, revisao)


@transaction.atomic
def integrar_proposta(proposta):
    """Chamado no fluxo comercial; não muda proposta, itens ou contas financeiras."""
    from comercial.models import Proposta
    proposta = Proposta.objects.select_for_update().get(pk=proposta.pk)
    aprovada = proposta.status == "aprovado" and proposta.resultado_fechamento == "positivo"
    if not aprovada:
        if proposta.status == "recusado" or proposta.resultado_fechamento == "negativo":
            existente = OperacaoEconomica.objects.select_for_update().filter(proposta=proposta, situacao="aberta").first()
            if existente:
                OperacaoEconomica.objects.filter(pk=existente.pk).update(situacao="perdida")
                registrar(existente, "perdida", "Proposta recusada; custos comerciais preservados.")
        return None
    op = OperacaoEconomica.objects.select_for_update().filter(proposta=proposta).first()
    if not op:
        # Aproveita operação anterior à aprovação quando a oportunidade é inequívoca.
        candidatas = OperacaoEconomica.objects.select_for_update().filter(
            oportunidade_id=proposta.crm_registro_id, proposta__isnull=True
        ) if proposta.crm_registro_id else OperacaoEconomica.objects.none()
        if candidatas.count() == 1:
            op = candidatas.first()
            op.proposta = proposta
            op.cliente = proposta.cliente
            op.save()
        else:
            op = OperacaoEconomica.objects.create(
                titulo=f"Operação — {proposta.codigo}", cliente=proposta.cliente,
                proposta=proposta, oportunidade=proposta.crm_registro, etapa="aprovacao")
        registrar(op, "integracao_proposta", "Referência econômica vinculada à proposta aprovada.")
    if not op.orcamentos.exists():
        _snapshot_orcamento(op, proposta.total,
            "Primeira aprovação comercial. Conferir cobertura do orçamento de custos.",
            revisao_proposta=proposta.revisao)
    return op


@transaction.atomic
def mudar_situacao(operacao_id, usuario, situacao, motivo, permitir_pendencias=False):
    autorizar(usuario, "encerrar_operacao")
    if situacao not in ("aberta", "perdida", "encerrada") or not motivo.strip():
        raise ValidationError("Situação e justificativa são obrigatórias.")
    op = OperacaoEconomica.objects.select_for_update().get(pk=operacao_id)
    if situacao == "encerrada":
        from .models import FechamentoEconomico, Rateio
        pendencias = []
        if op.atividades.exclude(estado="finalizada").exists():
            pendencias.append("Atividades ou cronômetros pendentes.")
        if soma(op.lancamentos.filter(estado="confirmado", cenario="comprometido")):
            pendencias.append("Custos comprometidos ainda não realizados.")
        if Rateio.objects.filter(destinos__operacao=op, aplicado_em__isnull=True).exists():
            pendencias.append("Rateios pendentes.")
        if op.lancamentos.filter(estado="rascunho").exists():
            raise ValidationError("Existem lançamentos em rascunho.")
        if op.vinculos_financeiros.filter(sincronizado_em__isnull=True).exists():
            raise ValidationError("Existem vínculos financeiros ainda não sincronizados.")
        for vinculo in op.vinculos_financeiros.all():
            if pendencias_financeiras(vinculo):
                raise ValidationError("Financeiro alterado desde a última integração. Sincronize os vínculos.")
        resumo = resumo_operacao(op)
        if resumo["receita"] != resumo["recebimentos"] or resumo["custo"] != resumo["pagamentos"]:
            # Resultado por competência pode ter depreciação e provisões sem caixa.
            # O usuário precisa explicar as diferenças; não se presume quitação.
            pendencias.append("Diferenças entre competência e caixa.")
        if op.proposta_id and op.proposta.status == "aprovado":
            if not resumo["orcamento"] or resumo["orcamento"].snapshot.get("cobertura") == "sem_estimativa":
                raise ValidationError("Revise o orçamento: faltam estimativas de custos.")
        if pendencias:
            if not permitir_pendencias:
                raise ValidationError(pendencias)
            autorizar(usuario, "fechar_com_excecao")
        FechamentoEconomico.objects.create(operacao=op, usuario=usuario, justificativa=motivo,
            pendencias=pendencias, snapshot={k: str(v) for k, v in resumo.items() if k != "orcamento"})
    OperacaoEconomica.objects.filter(pk=op.pk).update(
        situacao=situacao, encerrado_em=timezone.now() if situacao == "encerrada" else None)
    registrar(op, situacao, motivo, usuario)


@transaction.atomic
def realizar_custo(lancamento_id, usuario, motivo):
    autorizar(usuario)
    original = Lancamento.objects.get(pk=lancamento_id)
    op = OperacaoEconomica.objects.select_for_update().get(pk=original.operacao_id)
    _aberta(op)
    if original.cenario == "realizado" or original.natureza != "custo":
        raise ValidationError("Selecione um custo previsto, comprometido ou provisionado.")
    existente = Lancamento.objects.filter(chave_origem=f"realizacao:{original.pk}").first()
    if existente:
        return existente
    estornar(original.pk, usuario, motivo)
    campos = ("etapa", "categoria", "comportamento", "centro_id", "ordem_servico_id",
              "equipamento_id", "visita_id", "produto_id", "colaborador_id")
    novo = Lancamento.objects.create(operacao=op, descricao=original.descricao, competencia=timezone.localdate(),
        **{f: getattr(original, f) for f in campos}, valor_unitario=original.valor,
        chave_origem=f"realizacao:{original.pk}", origem="realizacao", memoria=motivo,
        memoria_snapshot=original.memoria_snapshot, criado_por=usuario)
    return confirmar(novo.pk, usuario)


def calcular_preco(custo, politica, desconto=ZERO):
    custo, desconto = Decimal(custo), Decimal(desconto)
    politica.full_clean()
    if custo <= 0 or not ZERO <= desconto < 100:
        raise ValidationError("Informe custo positivo e desconto entre 0 e menos de 100%.")
    base_liquida = 1 - politica.tributos / 100
    comissao = politica.comissao * (base_liquida if politica.base_comissao == "liquida" else 1)
    taxas = politica.taxas * (base_liquida if politica.base_taxas == "liquida" else 1)
    taxa = (politica.tributos + comissao + taxas) / 100
    margem = politica.margem / 100
    preco = dinheiro(custo / (1 - taxa - margem))
    lista = dinheiro(preco / (1 - desconto / 100))
    minimo = dinheiro(custo / (1 - taxa))
    autorizado = dinheiro(custo / (1 - taxa - politica.margem_minima / 100))
    return {
        "formula": "Preço líquido = C / (1 - (tributos + comissão + taxas + margem)/100)",
        "formula_lista": "Preço de lista = preço líquido / (1 - desconto/100)",
        "custo": str(custo), "tributos": str(politica.tributos), "comissao": str(politica.comissao),
        "taxas": str(politica.taxas), "margem_alvo": str(politica.margem), "desconto": str(desconto),
        "politica": politica.nome, "premissas": politica.justificativa,
        "preco_liquido": str(preco), "preco_lista": str(lista), "preco_equilibrio": str(minimo),
        "preco_minimo": str(autorizado), "margem_minima": str(politica.margem_minima),
        "desconto_maximo": str(dinheiro(lista-autorizado)),
        "desconto_maximo_percentual": str(percentual(lista-autorizado, lista)),
        "base_comissao": politica.base_comissao, "base_taxas": politica.base_taxas,
        "markup_fator": str((preco / custo).quantize(Decimal("0.0001"))),
        "markup_percentual": str(dinheiro((preco / custo - 1) * 100)),
        "resultado": str(dinheiro(preco * (1 - taxa) - custo)),
        "margem_efetiva": str(percentual(preco * (1 - taxa) - custo, preco)),
    }


def alvos_financeiros(vinculo):
    conta = vinculo.conta_pagar if vinculo.conta_pagar_id else vinculo.conta_receber
    pagar = bool(vinculo.conta_pagar_id)
    cancelada = conta.status == "cancelado"
    quitada = conta.status == ("pago" if pagar else "recebido")
    valor = ZERO if cancelada else conta.valor
    liquidado = ZERO if cancelada else conta.valor if quitada else vinculo.valor_liquidado_parcial
    data_caixa = getattr(conta, "data_pagamento" if pagar else "data_recebimento")
    if liquidado:
        data_caixa = data_caixa if quitada else vinculo.data_liquidacao_parcial
        if not data_caixa:
            raise ValidationError("Informe a data de pagamento/recebimento antes da integração.")
    return {
        ("custo" if pagar else "receita", vinculo.competencia): valor if vinculo.reconhecer_competencia else ZERO,
        ("pagamento" if pagar else "recebimento", data_caixa or vinculo.competencia): liquidado,
    }


def pendencias_financeiras(vinculo):
    alvos = alvos_financeiros(vinculo)
    atuais = {(x["natureza"], x["competencia"]): x["total"] for x in Lancamento.objects.filter(
        vinculo_financeiro=vinculo, estado="confirmado").values("natureza", "competencia").annotate(
            total=Sum(F("valor") * F("sentido")))}
    return [(key, alvos.get(key, ZERO) - atuais.get(key, ZERO))
            for key in alvos.keys() | atuais.keys() if alvos.get(key, ZERO) != atuais.get(key, ZERO)]


@transaction.atomic
def sincronizar_financeiro(vinculo_id, usuario):
    autorizar(usuario)
    v = VinculoFinanceiro.objects.get(pk=vinculo_id)
    op = OperacaoEconomica.objects.select_for_update().get(pk=v.operacao_id)
    _aberta(op)
    v = VinculoFinanceiro.objects.select_for_update().get(pk=vinculo_id)
    conta = v.conta_pagar if v.conta_pagar_id else v.conta_receber
    conta = type(conta).objects.select_for_update().get(pk=conta.pk)
    if v.conta_pagar_id:
        v.conta_pagar = conta
    else:
        v.conta_receber = conta
    v.full_clean()
    from .models import EventoEconomico
    if v.conta_pagar_id:
        evento = EventoEconomico.objects.select_for_update().filter(conta_pagar=conta).first()
        if not evento:
            evento = EventoEconomico.objects.create(chave=f"conta_pagar:{conta.pk}",
                descricao=conta.descricao, metodo="financeiro", conta_pagar=conta)
        if v.evento_economico_id and v.evento_economico_id != evento.pk:
            raise ValidationError("A conta já possui outra origem econômica.")
        if v.reconhecer_competencia and evento.metodo != "financeiro":
            raise ValidationError("Custo apropriado por outro método; desmarque apropriação por competência para integrar somente caixa.")
        VinculoFinanceiro.objects.filter(pk=v.pk).update(evento_economico=evento)
        v.evento_economico = evento
    criados = []
    for (natureza, data), delta in sorted(pendencias_financeiras(v)):
        item = Lancamento.objects.create(
            operacao=op, descricao=f"Integração: {conta.descricao}"[:250], competencia=data,
            natureza=natureza, categoria=v.categoria, comportamento=v.comportamento,
            valor_unitario=abs(delta), sentido=1 if delta > 0 else -1,
            origem="financeiro", vinculo_financeiro=v, evento_economico=v.evento_economico, estado="confirmado",
            confirmado_em=timezone.now(), confirmado_por=usuario, criado_por=usuario,
            memoria=v.justificativa, referencia_documental=str(conta.pk),
            memoria_snapshot={"conta": str(conta.pk), "status": conta.status, "valor": str(conta.valor),
                              "parcial": str(v.valor_liquidado_parcial)})
        criados.append(item)
    VinculoFinanceiro.objects.filter(pk=v.pk).update(sincronizado_em=timezone.now())
    if criados:
        registrar(op, "financeiro", v.justificativa, usuario, {"lancamentos": [str(x.pk) for x in criados]})
    return criados


@transaction.atomic
def aplicar_rateio(rateio_id, usuario, categoria="indireto", comportamento="fixo"):
    autorizar(usuario)
    rateio = Rateio.objects.select_for_update().get(pk=rateio_id)
    if rateio.aplicado_em:
        return rateio
    if rateio.evento_economico_id and rateio.evento_economico.metodo != "rateio":
        raise ValidationError("Origem econômica configurada para outro método de apropriação.")
    destinos = list(rateio.destinos.select_related("operacao").order_by("operacao_id"))
    if not destinos or rateio.valor <= 0:
        raise ValidationError("Informe valor positivo e pelo menos um destino.")
    pesos = []
    for d in destinos:
        op = OperacaoEconomica.objects.select_for_update().get(pk=d.operacao_id)
        _aberta(op)
        if rateio.criterio == "igual":
            peso = Decimal("1")
        elif rateio.criterio == "receita":
            peso = resumo_operacao(op)["contratada"]
        elif rateio.criterio == "horas":
            # Horas realizadas do mês da competência; estornos usam a memória da tarifa.
            entradas = op.lancamentos.filter(estado="confirmado", cenario="realizado", natureza="custo",
                competencia__year=rateio.competencia.year, competencia__month=rateio.competencia.month)
            peso = sum((Decimal(x.memoria_snapshot.get("quantidade", str(x.quantidade))) * x.sentido
                        for x in entradas if x.memoria_snapshot.get("unidade") == "hora"), ZERO)
        else:
            peso = d.peso
        if peso < 0:
            raise ValidationError("Base de rateio negativa.")
        pesos.append(peso)
    total = sum(pesos, ZERO)
    if total <= 0:
        raise ValidationError("A soma das bases de rateio deve ser positiva.")
    # Maiores restos: centavos conservados, distribuição determinística.
    base = max(total, rateio.capacidade_planejada or total)
    apropriavel = dinheiro(rateio.valor * total / base)
    brutos = [apropriavel * peso / total for peso in pesos]
    valores = [x.quantize(CENT, rounding=ROUND_DOWN) for x in brutos]
    restantes = int((apropriavel - sum(valores, ZERO)) / CENT)
    ordem = sorted(range(len(valores)), key=lambda i: (brutos[i] - valores[i], -i), reverse=True)
    for i in ordem[:restantes]:
        valores[i] += CENT
    linhas = []
    for d, peso, valor in zip(destinos, pesos, valores):
        if valor:
            item = Lancamento.objects.create(
                operacao=d.operacao, descricao=f"Rateio: {rateio.descricao}"[:250],
                competencia=rateio.competencia, categoria=categoria, comportamento=comportamento,
                apropriacao="indireto", evento_economico=rateio.evento_economico,
                ordem_servico=d.ordem_servico, equipamento=d.equipamento, visita=d.visita, produto=d.produto,
                centro=rateio.centro, valor_unitario=valor, origem="rateio",
                chave_origem=f"rateio:{rateio.pk}:{d.pk}",
                estado="confirmado", confirmado_em=timezone.now(), confirmado_por=usuario,
                criado_por=usuario, memoria=rateio.memoria)
            registrar(d.operacao, "rateio", rateio.descricao, usuario, {"valor": str(valor), "lancamento": str(item.pk)})
        linhas.append({"operacao": str(d.operacao_id), "peso": str(peso), "valor": str(valor)})
    Rateio.objects.filter(pk=rateio.pk).update(aplicado_em=timezone.now(),
        snapshot={"criterio": rateio.criterio, "base_total": str(total), "base_planejada": str(base),
                  "apropriado": str(apropriavel), "nao_apropriado": str(rateio.valor-apropriavel), "linhas": linhas})
    rateio.refresh_from_db()
    return rateio

@transaction.atomic
def autorizar_valor_historico(lancamento_id, usuario, motivo):
    autorizar(usuario)
    item = Lancamento.objects.select_for_update().get(pk=lancamento_id)
    if item.estado != "rascunho" or not item.memoria_snapshot.get("pendencia"):
        raise ValidationError("Selecione um apontamento em rascunho sem tarifa histórica.")
    if item.valor_unitario <= 0 or not motivo.strip():
        raise ValidationError("Informe valor/hora positivo no rascunho e justificativa da autorização.")
    snapshot = dict(item.memoria_snapshot)
    snapshot.pop("pendencia")
    snapshot.update({"valor_hora": str(item.valor_unitario), "autorizado_por": usuario.pk,
                     "justificativa": motivo, "autorizado_em": timezone.now().isoformat()})
    item.memoria_snapshot = snapshot
    item.save()
    registrar(item.operacao, "tarifa_historica_autorizada", motivo, usuario, {"lancamento": str(item.pk)})
    return item


@transaction.atomic
def estornar_rateio(rateio_id, usuario, motivo):
    autorizar(usuario)
    rateio = Rateio.objects.select_for_update().get(pk=rateio_id)
    if not rateio.aplicado_em:
        raise ValidationError("Rateio ainda não aplicado.")
    for item in Lancamento.objects.filter(chave_origem__startswith=f"rateio:{rateio.pk}:").order_by("operacao_id"):
        estornar(item.pk, usuario, motivo)


