"""Seleção e versionamento de configurações aprovadas de padrões de trena."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from calibracao.trena_models import CalibracaoTrena, TrenaConfiguracaoPadrao
from .trena_padroes import registrar_padrao


def configuracoes_validas(calibracao):
    qs = TrenaConfiguracaoPadrao.objects.filter(
        status="aprovada", tipo=calibracao.tipo, unidade=calibracao.unidade,
        faixa_inicial__lte=calibracao.faixa_inicial,
        faixa_final__gte=calibracao.faixa_final,
    ).select_related("padrao", "procedimento")
    return [item for item in qs.order_by("-versao") if item.valida_em(calibracao.data_calibracao)]


def selecionar_configuracao(calibracao):
    """Retorna uma única configuração aplicável; ambiguidade fica pendente."""
    validas = configuracoes_validas(calibracao)
    if len(validas) == 1:
        return validas[0]
    return None


@transaction.atomic
def vincular_configuracao(calibracao, *, sobrescrever_vazio=True):
    config = selecionar_configuracao(calibracao)
    if not config:
        return None
    campos = {"configuracao_padrao": config}
    if sobrescrever_vazio:
        if not calibracao.procedimento_id:
            campos["procedimento"] = config.procedimento
        if calibracao.regra_decisao == "sem_avaliacao" and config.regra_decisao != "sem_avaliacao":
            campos.update(
                regra_decisao=config.regra_decisao,
                limite_inferior=config.limite_inferior,
                limite_superior=config.limite_superior,
                banda_guarda=config.banda_guarda,
                criterio_origem=config.criterio_origem,
            )
    for nome, valor in campos.items():
        setattr(calibracao, nome, valor)
    calibracao.save(update_fields=tuple(campos) + ("atualizado_em",))
    if not calibracao.padroes_utilizados.filter(padrao_id=config.padrao_id).exists():
        registrar_padrao(calibracao.pk, config.padrao_id, "referência")
    return config


@transaction.atomic
def aprovar_configuracao(configuracao, *, usuario):
    if not getattr(usuario, "is_authenticated", False) or not usuario.has_perm("calibracao.aprovar_calibracaotrena"):
        raise PermissionDenied("É necessária permissão de aprovação técnica para ativar a configuração.")
    if configuracao.status not in ("rascunho", "em_revisao"):
        raise ValidationError("Somente uma configuração em rascunho ou revisão pode ser aprovada.")
    configuracao.status = "aprovada"
    configuracao.aprovado_por = usuario
    configuracao.aprovado_em = timezone.now()
    configuracao.full_clean()
    configuracao.save(update_fields=("status", "aprovado_por", "aprovado_em", "atualizado_em"))
    return configuracao


@transaction.atomic
def criar_nova_versao(configuracao, *, usuario=None):
    if usuario is not None and (not getattr(usuario, "is_authenticated", False) or not usuario.has_perm("calibracao.aprovar_calibracaotrena")):
        raise PermissionDenied("Somente usuário autorizado pode criar nova versão do padrão.")
    ultima = TrenaConfiguracaoPadrao.objects.filter(
        tipo=configuracao.tipo, unidade=configuracao.unidade,
        faixa_inicial=configuracao.faixa_inicial, faixa_final=configuracao.faixa_final,
    ).order_by("-versao").first()
    return TrenaConfiguracaoPadrao.objects.create(
        tipo=configuracao.tipo, unidade=configuracao.unidade,
        faixa_inicial=configuracao.faixa_inicial, faixa_final=configuracao.faixa_final,
        procedimento=configuracao.procedimento, padrao=configuracao.padrao,
        versao=(ultima.versao + 1 if ultima else configuracao.versao + 1),
        correcoes=configuracao.correcoes, incertezas=configuracao.incertezas,
        regra_calculo=configuracao.regra_calculo,
        probabilidade_abrangencia=configuracao.probabilidade_abrangencia,
        regra_decisao=configuracao.regra_decisao,
        limite_inferior=configuracao.limite_inferior,
        limite_superior=configuracao.limite_superior,
        banda_guarda=configuracao.banda_guarda,
        criterio_origem=configuracao.criterio_origem,
        versao_anterior=configuracao,
    )
