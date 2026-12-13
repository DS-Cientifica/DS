"""Operações de rascunho para rastreabilidade de padrões de trena."""
from datetime import date

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from calibracao.models import Padrao
from calibracao.trena_models import CalibracaoTrena, TrenaPadrao, TrenaIncertezaFonte, TrenaEvento
from calibracao.services.trena_calculation import converter, numero


def _texto(valor):
    return None if valor is None else str(valor)


@transaction.atomic
def revisar_rastreabilidade(calibracao_id, uso_id, *, usuario, justificativa, confirmado=False):
    """Registra a revisão humana do certificado histórico, sem aprovar a calibração."""
    if not getattr(usuario, "is_authenticated", False) or not usuario.has_perm("calibracao.change_calibracaotrena"):
        raise PermissionDenied("Você não possui permissão para revisar esta calibração.")
    if not confirmado or not justificativa or not justificativa.strip():
        raise ValidationError("Confirme a conferência do certificado e registre a justificativa técnica.")
    calibracao = CalibracaoTrena.objects.select_for_update().get(pk=calibracao_id)
    if calibracao.status not in {CalibracaoTrena.Status.RASCUNHO, CalibracaoTrena.Status.EM_REVISAO, CalibracaoTrena.Status.REJEITADA}:
        raise ValidationError("A revisão dos padrões deve ocorrer antes da aprovação da calibração.")
    uso = TrenaPadrao.objects.select_for_update().get(pk=uso_id, calibracao=calibracao)
    historico = dict(uso.identificacao_historica or {})
    if historico.get("validacao_tecnica") == "validada":
        return uso
    obrigatorios = ("numero_certificado", "laboratorio_emitente", "certificado_arquivo")
    if any(not str(historico.get(campo) or "").strip() for campo in obrigatorios):
        raise ValidationError("O registro histórico precisa identificar o certificado, o laboratório emitente e o arquivo do certificado.")
    try:
        data_certificado = date.fromisoformat(historico.get("data_calibracao") or "")
        vencimento = date.fromisoformat(historico.get("vencimento") or "")
    except (TypeError, ValueError):
        raise ValidationError("Revise as datas de calibração e validade no registro histórico do padrão.")
    if not data_certificado <= calibracao.data_calibracao <= vencimento:
        raise ValidationError("O certificado histórico do padrão não abrange a data desta calibração.")
    if uso.padrao.status == "suspenso":
        raise ValidationError("O padrão está suspenso; resolva a suspensão antes da revisão.")
    historico.update({
        "validacao_tecnica": "validada",
        "revisado_por_id": str(usuario.pk),
        "revisado_por": usuario.get_username(),
        "revisado_em": timezone.now().isoformat(),
        "justificativa_revisao": justificativa.strip(),
    })
    uso.identificacao_historica = historico
    uso.save(update_fields=("identificacao_historica",))
    TrenaEvento.objects.create(
        calibracao=calibracao, acao="revisao_rastreabilidade", usuario=usuario,
        de_status=calibracao.status, para_status=calibracao.status,
        justificativa=f"Padrão {historico.get('codigo') or uso.padrao.codigo}; uso {uso.pk}; certificado {historico['numero_certificado']}: {justificativa.strip()}",
    )
    return uso


@transaction.atomic
def registrar_padrao(calibracao_id, padrao_id, funcao):
    """Copia os dados atuais do cadastro em uma nova associação de rascunho.

    O snapshot não prova a rastreabilidade, a adequação ao ponto nem a validade
    histórica de certificado substituído. A revisão técnica é obrigatória.
    """
    if not funcao or not funcao.strip():
        raise ValidationError("Informe a função do padrão.")
    calibracao = CalibracaoTrena.objects.select_for_update().get(pk=calibracao_id)
    padrao = Padrao.objects.select_for_update().get(pk=padrao_id)
    padrao.validar_utilizacao_em(calibracao.data_calibracao)
    if padrao.data_calibracao and padrao.data_calibracao > calibracao.data_calibracao:
        raise ValidationError("O certificado atual do padrão é posterior à calibração. Informe o certificado histórico aplicável.")
    registro = TrenaPadrao(calibracao=calibracao, padrao=padrao, funcao=funcao.strip(), identificacao_historica={
        "codigo": padrao.codigo,
        "descricao": padrao.descricao,
        "numero_certificado": padrao.numero_certificado,
        "laboratorio_emitente": padrao.laboratorio_emitente,
        "data_calibracao": _texto(padrao.data_calibracao),
        "vencimento": _texto(padrao.vencimento),
        "unidade": padrao.unidade,
        "incerteza": _texto(padrao.incerteza),
        "fator_k": _texto(padrao.fator_k),
        "resolucao": _texto(padrao.resolucao),
        "graus_liberdade": _texto(padrao.graus_liberdade),
        "certificado_arquivo": padrao.certificado.name or None,
        "validacao_tecnica": "pendente",
        "faixas_incerteza": [
            {
                "faixa_inicial": _texto(faixa.faixa_inicial),
                "faixa_final": _texto(faixa.faixa_final),
                "incerteza_expandida": _texto(faixa.incerteza_expandida),
                "fator_k": _texto(faixa.fator_k),
                "unidade": faixa.unidade,
            }
            for faixa in padrao.faixas_incerteza.order_by("faixa_inicial", "faixa_final", "pk")
        ],
    })
    registro.full_clean()
    registro.save()
    return registro


def _uso_padrao_referencia(ponto):
    return (
        ponto.calibracao.padroes_utilizados.select_related("padrao")
        .filter(funcao__icontains="refer")
        .order_by("pk")
        .first()
        or ponto.calibracao.padroes_utilizados.select_related("padrao").order_by("pk").first()
    )


def selecionar_incerteza_padrao(ponto):
    """Seleciona U/k por faixa; usa o pior caso apenas em lacuna interna."""
    uso = _uso_padrao_referencia(ponto)
    if uso is None or ponto.nominal is None:
        return None
    historico = uso.identificacao_historica if isinstance(uso.identificacao_historica, dict) else {}
    faixas = historico.get("faixas_incerteza") or []
    if not faixas:
        # Rascunhos antigos podem conter somente U e k no snapshot histórico.
        # Usamos esses valores sem consultar/substituir o cadastro atual do padrão.
        u = numero(historico.get("incerteza"))
        k = numero(historico.get("fator_k"))
        if u is not None and k is not None and k > 0:
            return {"incerteza": u, "fator_k": k, "criterio": "snapshot_certificado"}
        return None
    unidade_ponto = ponto.calibracao.unidade
    normalizadas = []
    for item in faixas:
        try:
            unidade_faixa = item.get("unidade") or unidade_ponto
            inicio = converter(item.get("faixa_inicial"), unidade_faixa, unidade_ponto)
            fim = converter(item.get("faixa_final"), unidade_faixa, unidade_ponto)
            u = numero(item.get("incerteza_expandida"))
            k = numero(item.get("fator_k"))
        except (ValueError, TypeError):
            continue
        if inicio is None or fim is None or u is None or k is None or fim < inicio:
            continue
        normalizadas.append({"inicio": inicio, "fim": fim, "u": u, "k": k})
    if not normalizadas:
        return None
    ponto_valor = numero(ponto.nominal)
    dentro = [item for item in normalizadas if item["inicio"] <= ponto_valor <= item["fim"]]
    if dentro:
        item = dentro[0]
        return {"incerteza": item["u"], "fator_k": item["k"], "criterio": "faixa_certificado"}
    minimo = min(item["inicio"] for item in normalizadas)
    maximo = max(item["fim"] for item in normalizadas)
    if minimo <= ponto_valor <= maximo:
        item = max(normalizadas, key=lambda faixa: faixa["u"])
        return {"incerteza": item["u"], "fator_k": item["k"], "criterio": "pior_caso_conservador"}
    return {"incerteza": None, "fator_k": None, "criterio": "fora_faixa"}


@transaction.atomic
def sincronizar_fonte_padrao(ponto):
    """Registra a contribuição Tipo B do padrão quando U e k foram informados.

    A fonte é marcada como automática, permanece editável para revisão técnica
    e nunca substitui fontes manuais já existentes.
    """
    if ponto.incerteza_padrao_expandida is None or ponto.fator_k_padrao is None:
        return None
    uso = (
        ponto.calibracao.padroes_utilizados.select_related("padrao")
        .filter(funcao__icontains="refer")
        .order_by("pk")
        .first()
        or ponto.calibracao.padroes_utilizados.select_related("padrao").order_by("pk").first()
    )
    if uso is None:
        return None
    historico = uso.identificacao_historica if isinstance(uso.identificacao_historica, dict) else {}
    certificado = historico.get("numero_certificado") or uso.padrao.numero_certificado or "não informado"
    fonte, _ = TrenaIncertezaFonte.objects.get_or_create(
        ponto=ponto,
        fonte="Padrão de referência (automático)",
        defaults={
            "tipo": "B",
            "unidade_entrada": ponto.calibracao.unidade,
            "distribuicao": "normal",
            "valor_entrada": ponto.incerteza_padrao_expandida,
            "divisor": ponto.fator_k_padrao,
            "sensibilidade": 1,
            "justificativa": f"U/k extraído do certificado do padrão {certificado}.",
            "fonte_documental": historico.get("certificado_arquivo") or "",
            "aplicabilidade": "Contribuição do padrão de referência; validar unidade e independência.",
            "status_validacao": "pendente",
        },
    )
    if fonte.valor_entrada != ponto.incerteza_padrao_expandida or fonte.divisor != ponto.fator_k_padrao:
        fonte.valor_entrada = ponto.incerteza_padrao_expandida
        fonte.divisor = ponto.fator_k_padrao
        fonte.unidade_entrada = ponto.calibracao.unidade
        fonte.justificativa = f"U/k extraído do certificado do padrão {certificado}."
        fonte.save(update_fields=("valor_entrada", "divisor", "unidade_entrada", "justificativa"))
    return fonte
