"""Operações explícitas de edição para rascunhos de trena."""
from django.core.exceptions import ValidationError
from django.db import transaction
from calibracao.trena_models import CalibracaoTrena, TrenaPonto, TrenaLeitura
from calibracao.services.trena_calculation import sugerir_pontos, resumo_indicacao, modelo_trena


@transaction.atomic
def adicionar_pontos_sugeridos(calibracao_id):
    """Adiciona pontos sugeridos sem modificar pontos ou leituras existentes."""
    calibracao = CalibracaoTrena.objects.select_for_update().get(pk=calibracao_id)
    existentes = list(calibracao.pontos.all().order_by("ordem"))
    nominais = {p.nominal for p in existentes}
    ordem = max((p.ordem for p in existentes), default=0)
    candidatos = sugerir_pontos(calibracao.capacidade, calibracao.unidade, calibracao.faixa_inicial, calibracao.faixa_final)
    criados = []
    for valor in candidatos:
        if valor in nominais:
            continue
        ordem += 1
        ponto = TrenaPonto(calibracao=calibracao, ordem=ordem, nominal=valor)
        ponto.full_clean()
        ponto.save()
        criados.append(ponto)
        nominais.add(valor)
    return criados


@transaction.atomic
def adicionar_leitura(ponto_id, valor):
    """Acrescenta leitura sem interpretar campo vazio como zero."""
    if valor is None or valor == "":
        raise ValidationError("Informe o valor medido.")
    ponto = TrenaPonto.objects.select_for_update().get(pk=ponto_id)
    ordem = max(ponto.leituras.values_list("ordem", flat=True), default=0) + 1
    leitura = TrenaLeitura(ponto=ponto, ordem=ordem, valor=valor)
    leitura.full_clean()
    leitura.save()
    return leitura


def calcular_ponto_indicacao(ponto):
    """Calcula um ponto usando o modelo explícito selecionado na calibração."""
    modelo = ponto.calibracao.modelo_calculo
    if not modelo:
        raise ValidationError("Selecione o modelo de cálculo antes de calcular.")
    leituras = list(ponto.leituras.order_by("ordem").values_list("valor", flat=True))
    if modelo == "comparacao_leituras_padrao":
        # I é o traço/indicação da trena sob calibração; as leituras são do padrão.
        resumo = resumo_indicacao(ponto.referencia, leituras, ponto.correcao_padrao)
        if resumo is not None:
            resumo["erro"] = -resumo["erro"]
            resumo["correcao"] = -resumo["erro"]
        return resumo
    if modelo == "indicacao_referencia":
        return resumo_indicacao(ponto.referencia, leituras, ponto.correcao_padrao)
    tipos = {"fita_analogica_v1": "fita_analogica", "fita_digital_v1": "fita_digital", "laser_v1": "laser"}
    tipo = tipos.get(modelo)
    if not tipo:
        raise ValidationError("Modelo de cálculo de trena não reconhecido.")
    ambiente = ponto.calibracao.condicoes_ambientais if isinstance(ponto.calibracao.condicoes_ambientais, dict) else {}
    return modelo_trena(
        tipo,
        ponto.referencia,
        leituras,
        correcao_padrao=(ponto.correcao_padrao if ponto.correcao_padrao is not None else ambiente.get("correcao_padrao")),
        referencia_ja_corrigida=ambiente.get("referencia_ja_corrigida", False),
        temperatura=ambiente.get("temperatura_instrumento"),
        temperatura_referencia=ambiente.get("temperatura_referencia"),
        coeficiente_fita=ambiente.get("coeficiente_expansao_fita"),
        coeficiente_padrao=ambiente.get("coeficiente_expansao_padrao"),
        forca=ambiente.get("forca_tracao"),
        forca_referencia=ambiente.get("forca_referencia"),
        area_fita=ambiente.get("area_fita"),
        modulo_elasticidade=ambiente.get("modulo_elasticidade"),
    )
