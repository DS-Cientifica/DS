"""Verificações preliminares para rascunhos de trena, sem aprovação metrológica."""
from django.core.exceptions import ValidationError
from calibracao.services.trena_calculation import calcular_orcamento_ponto


def pendencias_rascunho(calibracao):
    if not calibracao.pk:
        return ["Salve o rascunho para verificar os dados."]
    pendencias = []
    if not calibracao.modelo_calculo:
        pendencias.append("Selecione um modelo de cálculo aplicável ao procedimento.")
    if not calibracao.procedimento_id:
        pendencias.append("Informe o procedimento controlado aplicável.")
    elif calibracao.procedimento.status != "vigente":
        pendencias.append("Revise a situação do procedimento selecionado.")
    padroes = list(calibracao.padroes_utilizados.all())
    if not padroes:
        pendencias.append("Registre os padrões utilizados e revise sua rastreabilidade.")
    for padrao in padroes:
        historico = padrao.identificacao_historica if isinstance(padrao.identificacao_historica, dict) else {}
        if historico.get("validacao_tecnica") != "validada":
            pendencias.append(f"Padrão {historico.get('codigo') or padrao.padrao.codigo}: revisão de rastreabilidade pendente.")
        if not historico.get("numero_certificado"):
            pendencias.append(f"Padrão {historico.get('codigo') or padrao.padrao.codigo}: número de certificado não informado.")
    pontos = list(calibracao.pontos.order_by("ordem"))
    if not pontos:
        pendencias.append("Registre os pontos de calibração.")
    for ponto in pontos:
        nome = f"Ponto {ponto.ordem}"
        leituras = list(ponto.leituras.values_list("valor", flat=True))
        if ponto.referencia is None:
            pendencias.append(f"{nome}: informe a referência.")
        if ponto.criterio_incerteza_padrao == "fora_faixa":
            pendencias.append(f"{nome}: ponto fora da faixa total do padrão; utilize outro padrão ou obtenha aprovação técnica formal.")
        elif ponto.criterio_incerteza_padrao == "pior_caso_conservador":
            pendencias.append(f"{nome}: U do padrão definida pelo pior caso conservador; valide o critério técnico.")
        if (ponto.incerteza_padrao_expandida is None) != (ponto.fator_k_padrao is None):
            pendencias.append(f"{nome}: informe simultaneamente U expandida e k do certificado do padrão, ou deixe ambos em branco.")
        if not leituras or any(valor is None for valor in leituras):
            pendencias.append(f"{nome}: registre as leituras completas.")
        elif len(leituras) < 3:
            pendencias.append(f"{nome}: registre no mínimo três leituras repetidas.")
        if ponto.fator_abrangencia is None:
            pendencias.append(f"{nome}: informe o fator de abrangência justificado.")
        else:
            try:
                calcular_orcamento_ponto(ponto, ponto.fator_abrangencia)
            except (ValidationError, ValueError):
                pendencias.append(f"{nome}: revise as fontes e correlações de incerteza.")
    return pendencias
