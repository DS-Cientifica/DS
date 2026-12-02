"""Operações de rascunho para rastreabilidade de padrões de trena."""
from django.core.exceptions import ValidationError
from django.db import transaction

from calibracao.models import Padrao
from calibracao.trena_models import CalibracaoTrena, TrenaPadrao


def _texto(valor):
    return None if valor is None else str(valor)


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
    })
    registro.full_clean()
    registro.save()
    return registro
