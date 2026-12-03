from datetime import timedelta
from decimal import Decimal
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum, Q
from django.utils import timezone
from gestao.models import Colaborador
from .models import (
    ZERO, dinheiro, Atividade, ParticipanteAtividade, IntervaloAtividade,
    TarifaRecurso, OperacaoEconomica, Lancamento, Deslocamento, Rateio, DestinoRateio,
    ConsumoMaterial, EventoEconomico, VinculoFinanceiro,
)
from .services import autorizar, registrar, _aberta, aplicar_rateio


def permitir_atividade(atividade, usuario):
    if not usuario or not usuario.is_active or not usuario.is_staff:
        raise PermissionDenied
    if usuario.has_perm("custos.gerenciar_custos"):
        return
    if not usuario.has_perm("custos.registrar_atividade") or atividade.criado_por_id != usuario.pk:
        raise PermissionDenied


def _tarifa_colaborador(colaborador, data):
    qs = TarifaRecurso.objects.filter(ativo=True, inicio__lte=data, unidade="hora", apropriacao="direta").filter(
        Q(fim__isnull=True) | Q(fim__gte=data))
    individual = list(qs.filter(colaborador=colaborador).order_by("-inicio", "-pk")[:2])
    if len(individual) > 1:
        raise ValidationError("Tarifas horárias sobrepostas. Corrija a vigência antes de iniciar.")
    if individual:
        return individual[0]
    funcao = list(qs.filter(funcao_id=colaborador.cargo_id).exclude(funcao__isnull=True)[:2])
    if len(funcao) == 1:
        return funcao[0]
    return None


@transaction.atomic
def controlar_atividade(atividade_id, usuario, acao, agora=None):
    atividade = Atividade.objects.select_for_update().get(pk=atividade_id)
    permitir_atividade(atividade, usuario)
    op = OperacaoEconomica.objects.select_for_update().get(pk=atividade.operacao_id)
    _aberta(op)
    agora = agora or timezone.now()
    participantes = list(atividade.participantes.select_related("colaborador").order_by("colaborador_id"))
    if not participantes:
        raise ValidationError("Inclua pelo menos um colaborador.")
    if not usuario.has_perm("custos.gerenciar_custos"):
        from .models import PerfilApontamento
        autorizado = PerfilApontamento.objects.filter(usuario=usuario).values_list("colaborador_id", flat=True).first()
        if not autorizado or any(p.colaborador_id != autorizado for p in participantes):
            raise PermissionDenied
    # Mesma ordem de locks para todos os timers que compartilham colaboradores.
    list(Colaborador.objects.select_for_update().filter(pk__in=[p.colaborador_id for p in participantes]).order_by("pk"))
    if acao in ("iniciar", "retomar"):
        if atividade.estado not in ("nova", "pausada"):
            raise ValidationError("Atividade não pode ser iniciada neste estado.")
        if ParticipanteAtividade.objects.filter(colaborador_id__in=[p.colaborador_id for p in participantes],
            ativo=True).exclude(atividade=atividade).exists():
            raise ValidationError("Colaborador já participa de outro cronômetro em andamento.")
        if atividade.intervalos.filter(fim__gt=agora).exists():
            raise ValidationError("Início anterior ao término do intervalo anterior.")
        for p in participantes:
            if not p.tarifa_snapshot:
                tarifa = _tarifa_colaborador(p.colaborador, timezone.localtime(agora).date())
                if tarifa:
                    p.custo_hora_snapshot = tarifa.valor_unitario
                    p.tarifa_snapshot = {"tarifa": str(tarifa.pk), "valor_hora": str(tarifa.valor_unitario),
                        "unidade": "hora", "nome": tarifa.nome}
                else:
                    p.tarifa_snapshot = {"pendencia": "Tarifa horária não configurada no início da atividade"}
            p.ativo = True
            p.save()
        IntervaloAtividade.objects.create(atividade=atividade, inicio=agora)
        Atividade.objects.filter(pk=atividade.pk).update(estado="andamento")
    elif acao in ("pausar", "finalizar"):
        if atividade.estado not in ("andamento", "pausada") or (acao == "pausar" and atividade.estado == "pausada"):
            raise ValidationError("Atividade não pode ser pausada/finalizada neste estado.")
        if atividade.estado == "andamento":
            intervalo = atividade.intervalos.get(fim__isnull=True)
            if agora <= intervalo.inicio:
                raise ValidationError("Duração deve ser positiva.")
            IntervaloAtividade.objects.filter(pk=intervalo.pk).update(fim=agora)
        ParticipanteAtividade.objects.filter(atividade=atividade).update(ativo=False)
        if acao == "pausar":
            Atividade.objects.filter(pk=atividade.pk).update(estado="pausada")
        else:
            segundos = sum(int((i.fim - i.inicio).total_seconds()) for i in atividade.intervalos.all())
            if segundos <= 0:
                raise ValidationError("Duração nula.")
            horas = Decimal(segundos) / Decimal(3600)
            for p in participantes:
                valor_hora = p.custo_hora_snapshot or ZERO
                Lancamento.objects.create(operacao=op, descricao=atividade.descricao,
                    competencia=timezone.localtime(agora).date(), categoria="mao_obra",
                    etapa="garantia" if atividade.tipo == "garantia" else "execucao",
                    colaborador=p.colaborador, ordem_servico=atividade.ordem_servico,
                    equipamento=atividade.equipamento, visita=atividade.visita,
                    quantidade=horas.quantize(Decimal("0.0001")), valor_unitario=valor_hora,
                    origem="atividade", chave_origem=f"atividade:{atividade.pk}:{p.pk}",
                    memoria_snapshot={**p.tarifa_snapshot, "segundos": segundos, "quantidade": str(horas)},
                    memoria=atividade.observacoes or atividade.descricao, criado_por=usuario)
            Atividade.objects.filter(pk=atividade.pk).update(estado="finalizada", finalizado_em=agora, segundos=segundos)
    else:
        raise ValidationError("Ação desconhecida.")
    registrar(op, f"atividade_{acao}", atividade.descricao, usuario, {"atividade": atividade.pk})
    atividade.refresh_from_db()
    return atividade


@transaction.atomic
def apontamento_manual(atividade_id, usuario, inicio, fim, motivo):
    atividade = Atividade.objects.select_for_update().get(pk=atividade_id)
    permitir_atividade(atividade, usuario)
    if atividade.estado != "nova" or fim <= inicio or fim > timezone.now() or not motivo.strip():
        raise ValidationError("Informe início/fim válidos, justificativa e atividade nova.")
    participantes = list(atividade.participantes.all())
    list(Colaborador.objects.select_for_update().filter(pk__in=[p.colaborador_id for p in participantes]).order_by("pk"))
    outros = Atividade.objects.filter(participantes__colaborador_id__in=[p.colaborador_id for p in participantes]).exclude(pk=atividade.pk)
    if IntervaloAtividade.objects.filter(atividade__in=outros, inicio__lt=fim).filter(Q(fim__isnull=True) | Q(fim__gt=inicio)).exists():
        raise ValidationError("Apontamento sobreposto a outro intervalo do colaborador.")
    controlar_atividade(atividade.pk, usuario, "iniciar", inicio)
    resultado = controlar_atividade(atividade.pk, usuario, "finalizar", fim)
    registrar(atividade.operacao, "apontamento_manual", motivo, usuario, {"atividade": atividade.pk})
    return resultado


def custo_deslocamento(d):
    d.full_clean()
    if d.modalidade == "simplificada":
        veiculo = d.distancia * d.custo_km
        combustivel = ZERO
    else:
        combustivel = d.distancia / d.consumo_km_l * d.preco_combustivel
        veiculo = combustivel + d.distancia * (d.depreciacao_km + d.manutencao_km + d.pneus_km + d.seguro_tributos_km)
    adicionais = d.pedagio + d.estacionamento + d.alimentacao + d.hospedagem
    return {"combustivel": dinheiro(combustivel), "veiculo": dinheiro(veiculo),
            "adicionais": dinheiro(adicionais), "mao_obra": d.mao_obra,
            "total": dinheiro(veiculo + adicionais + d.mao_obra)}


@transaction.atomic
def apropriar_deslocamento(pk, usuario):
    autorizar(usuario)
    d = Deslocamento.objects.select_for_update().get(pk=pk)
    if d.aplicado_em:
        return d
    custos = custo_deslocamento(d)
    destinos = list(d.destinos.all())
    if not destinos:
        raise ValidationError("Informe as operações atendidas pela viagem.")
    evento, _ = EventoEconomico.objects.get_or_create(chave=f"viagem:{d.pk}",
        defaults={"descricao": d.descricao, "metodo": "rateio"})
    rateio = Rateio.objects.create(descricao=d.descricao, centro=d.centro, competencia=d.data,
        valor=custos["total"], criterio="manual", memoria=d.referencia_comprovantes or d.descricao,
        evento_economico=evento)
    for dest in destinos:
        DestinoRateio.objects.create(rateio=rateio, operacao=dest.operacao, peso=dest.peso,
                                    ordem_servico=dest.ordem_servico, visita=dest.visita)
    aplicar_rateio(rateio.pk, usuario, categoria="logistica", comportamento="variavel")
    snapshot = {k: str(v) for k, v in custos.items()}
    snapshot.update({"modalidade": d.modalidade, "km": str(d.distancia), "custo_km": str(d.custo_km),
                     "consumo_km_l": str(d.consumo_km_l), "preco_combustivel": str(d.preco_combustivel)})
    Deslocamento.objects.filter(pk=d.pk).update(aplicado_em=timezone.now(), rateio=rateio, snapshot=snapshot)
    d.refresh_from_db()
    return d


@transaction.atomic
def apropriar_material(pk, usuario):
    autorizar(usuario)
    c = ConsumoMaterial.objects.select_for_update().get(pk=pk)
    if c.lancamento_id:
        return c.lancamento
    op = OperacaoEconomica.objects.select_for_update().get(pk=c.operacao_id)
    _aberta(op)
    c.full_clean()
    evento = EventoEconomico.objects.select_for_update().get(pk=c.evento_economico_id)
    if VinculoFinanceiro.objects.filter(evento_economico=c.evento_economico, reconhecer_competencia=True).exists():
        raise ValidationError("A compra já está configurada como custo financeiro; utilize integração apenas de caixa.")
    if evento.conta_pagar_id:
        from .services import soma
        apropriado = soma(Lancamento.objects.filter(evento_economico=evento, natureza="custo", estado="confirmado"))
        if apropriado + dinheiro(c.quantidade * c.custo_unitario) > evento.conta_pagar.valor:
            raise ValidationError("Consumo acumulado excede o custo de aquisição documentado.")
    item = Lancamento.objects.create(operacao=op, descricao=f"Material: {c.produto}",
        competencia=c.data, categoria="garantia" if c.finalidade == "garantia" else "material",
        quantidade=c.quantidade, valor_unitario=c.custo_unitario,
        produto=c.produto, ordem_servico=c.ordem_servico, equipamento=c.equipamento,
        origem="consumo", evento_economico=c.evento_economico, chave_origem=f"consumo:{c.pk}",
        memoria=c.justificativa, memoria_snapshot={"lote": c.lote, "criterio": c.criterio,
            "fornecedor": str(c.fornecedor_id or ""), "unidade": c.unidade, "custo_unitario": str(c.custo_unitario)},
        estado="confirmado", confirmado_em=timezone.now(), confirmado_por=usuario, criado_por=usuario)
    ConsumoMaterial.objects.filter(pk=c.pk).update(lancamento=item)
    registrar(op, "consumo", c.justificativa, usuario, {"consumo": c.pk, "valor": str(item.valor)})
    return item

