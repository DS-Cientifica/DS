"""Cálculos básicos para medições lineares; modelo indicado pelo procedimento."""
from decimal import Decimal, InvalidOperation, localcontext
from math import sqrt


MODELO_TRENA_VERSAO = "1.1"

FATORES_METROS = {"mm": Decimal("0.001"), "cm": Decimal("0.01"), "m": Decimal("1"), "in": Decimal("0.0254")}


def numero(valor):
    if valor is None or valor == "":
        return None
    try:
        resultado = Decimal(str(valor).replace(",", "."))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Valor numérico inválido") from exc
    if not resultado.is_finite():
        raise ValueError("Valor deve ser finito")
    return resultado


def converter(valor, origem, destino):
    if origem not in FATORES_METROS or destino not in FATORES_METROS:
        raise ValueError("Unidade de comprimento não suportada")
    valor = numero(valor)
    return None if valor is None else valor * FATORES_METROS[origem] / FATORES_METROS[destino]


def resumo_indicacao(referencia, leituras, correcao_referencia=None):
    """Calcula média, erro e correção aplicando Cpadrão a cada leitura.

    A correção do padrão é uma correção da indicação observada pelo padrão:
    ``Lcorr_i = Li + Cpadrão``. O erro é então ``E = média(Lcorr_i) - Vref``.
    """
    ref = numero(referencia)
    correcao = numero(correcao_referencia) or Decimal(0)
    valores = [numero(item) for item in leituras]
    if ref is None or not valores or any(item is None for item in valores):
        return None
    leituras_corrigidas = [valor + correcao for valor in valores]
    referencia_corrigida = ref + correcao
    n = Decimal(len(valores))
    media = sum(leituras_corrigidas, Decimal(0)) / n
    erro = media - ref
    desvio = None
    incerteza_media = None
    if len(valores) >= 2:
        with localcontext() as ctx:
            ctx.prec = 28
            desvio = (sum((v - media) ** 2 for v in leituras_corrigidas) / (n - 1)).sqrt()
            incerteza_media = desvio / n.sqrt()
    return {"media": media, "erro": erro, "correcao": -erro,
            "referencia_corrigida": referencia_corrigida,
            "correcao_padrao": correcao,
            "leituras_corrigidas": leituras_corrigidas,
            "desvio_padrao": desvio, "incerteza_media": incerteza_media,
            "repeticoes": len(valores)}


def corrigir_referencia(valor_nominal, correcao=None, *, valor_ja_corrigido=False):
    """Aplica a correção do padrão uma única vez.

    A convenção é ``Lref = Lnominal + Cpadrão``.  Quando o valor de entrada já
    é corrigido, a função devolve-o sem somar a correção novamente.
    """
    nominal = numero(valor_nominal)
    if nominal is None:
        return None
    if valor_ja_corrigido:
        return nominal
    cp = numero(correcao)
    return nominal if cp is None else nominal + cp


def compensacao_termica(comprimento, coeficiente, temperatura, temperatura_referencia):
    """Retorna ΔL = α·L·ΔT, sem arredondamento intermediário."""
    valores = [numero(v) for v in (comprimento, coeficiente, temperatura, temperatura_referencia)]
    if any(v is None for v in valores):
        return None
    comprimento, coeficiente, temperatura, temperatura_referencia = valores
    return coeficiente * comprimento * (temperatura - temperatura_referencia)


def compensacao_tracao(forca, forca_referencia, comprimento, area, modulo_elasticidade):
    """Retorna ΔL = ((F-F0)·L)/(A·Em), quando todos os parâmetros existem."""
    valores = [numero(v) for v in (forca, forca_referencia, comprimento, area, modulo_elasticidade)]
    if any(v is None for v in valores):
        return None
    forca, forca_referencia, comprimento, area, modulo_elasticidade = valores
    if area <= 0 or modulo_elasticidade <= 0:
        raise ValueError("Área e módulo de elasticidade devem ser positivos")
    return (forca - forca_referencia) * comprimento / (area * modulo_elasticidade)


def modelo_trena(tipo, referencia, leituras, *, correcao_padrao=None,
                 referencia_ja_corrigida=False, temperatura=None,
                 temperatura_referencia=None, coeficiente_fita=None,
                 coeficiente_padrao=None, forca=None, forca_referencia=None,
                 area_fita=None, modulo_elasticidade=None):
    """Calcula um ponto por modelo explícito de trena.

    Fitas aplicam somente as compensações fornecidas. Medidores a laser não
    recebem automaticamente efeitos de tração ou dilatação da fita.
    """
    tipos = {"fita_analogica", "fita_digital", "laser", "outro"}
    if tipo not in tipos:
        raise ValueError("Tipo de trena não suportado")
    referencia_corrigida = corrigir_referencia(
        referencia, correcao_padrao, valor_ja_corrigido=referencia_ja_corrigida
    )
    if tipo == "laser":
        termica = None
        tracao = None
    else:
        termica = compensacao_termica(referencia_corrigida, coeficiente_fita, temperatura, temperatura_referencia)
        if coeficiente_padrao is not None:
            termica_padrao = compensacao_termica(referencia_corrigida, coeficiente_padrao, temperatura, temperatura_referencia)
            if termica is not None and termica_padrao is not None:
                termica = termica - termica_padrao
        tracao = compensacao_tracao(forca, forca_referencia, referencia_corrigida, area_fita, modulo_elasticidade)
    referencia_modelo = referencia_corrigida
    if referencia_modelo is not None:
        referencia_modelo += termica or Decimal(0)
        referencia_modelo += tracao or Decimal(0)
    resumo = resumo_indicacao(referencia_modelo, leituras)
    if resumo is None:
        return None
    resumo.update({"tipo": tipo, "referencia_corrigida": referencia_corrigida,
                   "compensacao_termica": termica, "compensacao_tracao": tracao,
                   "modelo_versao": MODELO_TRENA_VERSAO})
    return resumo


def incerteza_combinada(contribuicoes, correlacoes=None):
    """Propaga contribuições já padronizadas: cᵢuᵢ, com correlações explícitas.

    Uma matriz de correlação válida deve ser simétrica e semidefinida positiva.
    Os coeficientes ausentes são aceitos apenas quando explicitamente fornecidos
    como zero. O resultado não implica que o orçamento esteja validado.
    """
    valores = [numero(v) for v in contribuicoes]
    if not valores or any(v is None for v in valores):
        return None
    n = len(valores)
    if correlacoes is None:
        raise ValueError("Informe a matriz de correlação, incluindo zeros justificados")
    if len(correlacoes) != n or any(len(linha) != n for linha in correlacoes):
        raise ValueError("Dimensão inválida da matriz de correlação")
    matriz = [[numero(v) for v in linha] for linha in correlacoes]
    for i in range(n):
        for j in range(n):
            x = matriz[i][j]
            if x is None or abs(x) > 1 or x != matriz[j][i] or (i == j and x != 1):
                raise ValueError("Matriz de correlação inválida")
    # Decomposição LDLᵀ tolera pivôs nulos sem assumir independência.
    l = [[Decimal(0)] * n for _ in range(n)]
    d = [Decimal(0)] * n
    with localcontext() as ctx:
        ctx.prec = 40
        tolerancia = Decimal("1e-30")
        for i in range(n):
            l[i][i] = Decimal(1)
            d[i] = matriz[i][i] - sum(l[i][k] ** 2 * d[k] for k in range(i))
            if d[i] < -tolerancia:
                raise ValueError("Matriz de correlação não é semidefinida positiva")
            if abs(d[i]) <= tolerancia:
                d[i] = Decimal(0)
            for j in range(i + 1, n):
                residual = matriz[j][i] - sum(l[j][k] * l[i][k] * d[k] for k in range(i))
                if d[i] == 0:
                    if abs(residual) > tolerancia:
                        raise ValueError("Matriz de correlação não é semidefinida positiva")
                else:
                    l[j][i] = residual / d[i]
        variancia = sum(valores[i] * valores[j] * matriz[i][j] for i in range(n) for j in range(n))
        if variancia < -tolerancia:
            raise ValueError("Variância combinada negativa")
        return max(variancia, Decimal(0)).sqrt()


def incerteza_expandida(incerteza_padrao, fator):
    u, k = numero(incerteza_padrao), numero(fator)
    if u is None or k is None:
        return None
    if u < 0 or k <= 0:
        raise ValueError("Incerteza deve ser não negativa e fator deve ser positivo")
    return u * k


def graus_liberdade_welch_satterthwaite(contribuicoes, graus_liberdade):
    """Calcula νeff = u_c⁴ / Σ((cᵢuᵢ)⁴/νᵢ), ignorando ν infinito."""
    valores = [numero(v) for v in contribuicoes]
    graus = [None if v in (None, "") else numero(v) for v in graus_liberdade]
    if not valores or len(valores) != len(graus) or any(v is None for v in valores):
        return None
    uc = incerteza_combinada(valores, [[1 if i == j else 0 for j in range(len(valores))] for i in range(len(valores))])
    if uc is None or uc == 0:
        return None
    parcelas = []
    for contribuicao, grau in zip(valores, graus):
        if grau is None:
            continue
        if grau <= 0:
            raise ValueError("Graus de liberdade devem ser positivos")
        parcelas.append(contribuicao ** 4 / grau)
    if not parcelas:
        return None
    return uc ** 4 / sum(parcelas, Decimal(0))


def fator_abrangencia_aproximado(graus_liberdade, probabilidade="0.95"):
    """Retorna k t-Student para 95% (ou 99%) usando tabela documentada."""
    nu = numero(graus_liberdade)
    p = str(probabilidade)
    if nu is None:
        raise ValueError("Informe os graus de liberdade")
    if nu <= 0:
        raise ValueError("Graus de liberdade devem ser positivos")
    tabelas = {
        "0.95": ((1, 12.706), (2, 4.303), (3, 3.182), (4, 2.776), (5, 2.571), (6, 2.447), (8, 2.306), (10, 2.228), (15, 2.131), (20, 2.086), (30, 2.042), (40, 2.021), (60, 2.000), (120, 1.980), (1_000_000, 1.960)),
        "0.99": ((1, 63.657), (2, 9.925), (3, 5.841), (4, 4.604), (5, 4.032), (6, 3.707), (8, 3.355), (10, 3.169), (15, 2.947), (20, 2.845), (30, 2.750), (40, 2.704), (60, 2.660), (120, 2.617), (1_000_000, 2.576)),
    }
    if p not in tabelas:
        raise ValueError("Probabilidade deve ser 0.95 ou 0.99")
    tabela = tabelas[p]
    for limite, fator in tabela:
        if nu <= limite:
            return Decimal(str(fator))


def avaliar_conformidade_limites(erro, limite_inferior, limite_superior, regra,
                                 *, incerteza=None, banda=None, regra_aprovada=False):
    """Avalia limites assimétricos, mantendo o estado inconclusivo explícito."""
    if not regra_aprovada or regra in (None, "", "sem_avaliacao"):
        return "nao_avaliado"
    e = numero(erro)
    inferior, superior = numero(limite_inferior), numero(limite_superior)
    if e is None or inferior is None or superior is None:
        return "nao_avaliado"
    if inferior > superior:
        raise ValueError("Limite inferior não pode ser maior que o superior")
    if regra == "erro":
        return "conforme" if inferior <= e <= superior else "nao_conforme"
    u = numero(incerteza)
    if u is None or u < 0:
        return "nao_avaliado"
    if regra == "intervalo":
        if inferior <= e - u and e + u <= superior:
            return "conforme"
        if e + u < inferior or e - u > superior:
            return "nao_conforme"
        return "inconclusivo"
    if regra == "banda":
        b = numero(banda)
        if b is None or b < 0:
            return "nao_avaliado"
        if inferior + b <= e <= superior - b:
            return "conforme"
        return "inconclusivo"
    raise ValueError("Regra de decisão desconhecida")


PONTOS_SUGERIDOS_METROS = {
    Decimal("3"): ("0.5", "1", "1.5", "2", "2.5", "3"),
    Decimal("5"): ("1", "2", "3", "4", "5"),
    Decimal("7.5"): ("1", "2", "3", "5", "7.5"),
    Decimal("10"): ("1", "2", "4", "6", "8", "10"),
    Decimal("20"): ("1", "5", "10", "15", "20"),
    Decimal("30"): ("1", "5", "10", "15", "20", "25", "30"),
    Decimal("50"): ("1", "5", "10", "20", "30", "40", "50"),
    Decimal("100"): ("1", "10", "20", "40", "60", "80", "100"),
}


def sugerir_pontos(capacidade, unidade, minimo, maximo):
    """Sugestões operacionais em metros, filtradas à faixa informada em unidade.

    Capacidade sem tabela retorna lista vazia e exige pontos definidos pelo técnico.
    O procedimento e a adequação dos pontos devem ser validados separadamente.
    """
    capacidade_m = converter(capacidade, unidade, "m")
    minimo_m = converter(minimo, unidade, "m")
    maximo_m = converter(maximo, unidade, "m")
    if capacidade_m is None or minimo_m is None or maximo_m is None:
        raise ValueError("Informe capacidade e limites da faixa calibrada")
    if capacidade_m <= 0 or minimo_m < 0 or maximo_m < minimo_m or maximo_m > capacidade_m:
        raise ValueError("Faixa calibrada incompatível com a capacidade")
    return [converter(Decimal(p), "m", unidade) for p in PONTOS_SUGERIDOS_METROS.get(capacidade_m, ())
            if minimo_m <= Decimal(p) <= maximo_m]


def calcular_orcamento_ponto(ponto, fator):
    """Calcula apenas com todas as correlações explicitamente registradas.

    As fontes devem expressar contribuições em unidade de saída consistente;
    a adequação dos valores e das unidades exige revisão técnica independente.
    """
    fontes = list(ponto.fontes_incerteza.order_by("pk"))
    if not fontes:
        raise ValueError("Informe as fontes de incerteza")
    for fonte in fontes:
        fonte.full_clean()
    correlacoes = list(ponto.correlacoes.select_related("fonte_a", "fonte_b"))
    mapa = {}
    for item in correlacoes:
        item.full_clean()
        mapa[(item.fonte_a_id, item.fonte_b_id)] = item.coeficiente
    matriz = []
    for a in fontes:
        linha = []
        for b in fontes:
            if a.pk == b.pk:
                linha.append(Decimal(1))
            else:
                chave = tuple(sorted((a.pk, b.pk)))
                if chave not in mapa:
                    raise ValueError("Informe a correlação de cada par de fontes, inclusive zeros")
                linha.append(mapa[chave])
        matriz.append(linha)
    combinada = incerteza_combinada([f.contribuicao for f in fontes], matriz)
    expandida = incerteza_expandida(combinada, fator)
    if expandida is None:
        raise ValueError("Informe o fator de abrangência")
    return {"combinada": combinada, "expandida": expandida, "fator": numero(fator)}


def avaliar_conformidade(erro, limite, regra, *, incerteza=None, banda=None, regra_aprovada=False):
    """Avaliação simétrica com limites documentados; valores na mesma unidade.

    erro: |E| <= limite; intervalo: |E| + U <= limite, não conforme
    somente se |E| - U > limite; zona intermediária inconclusiva.
    banda: |E| <= limite - banda é conforme; demais são inconclusivos.
    Uma regra deve ser aprovada e acordada antes de uso; esta função não a aprova.
    """
    if not regra_aprovada or regra in (None, "", "sem_avaliacao"):
        return "nao_avaliado"
    e, l = numero(erro), numero(limite)
    if e is None or l is None:
        return "nao_avaliado"
    if l < 0:
        raise ValueError("O limite deve ser não negativo")
    e = abs(e)
    if regra == "erro":
        return "conforme" if e <= l else "nao_conforme"
    if regra == "intervalo":
        u = numero(incerteza)
        if u is None:
            return "nao_avaliado"
        if u < 0:
            raise ValueError("A incerteza deve ser não negativa")
        if e + u <= l:
            return "conforme"
        if e - u > l:
            return "nao_conforme"
        return "inconclusivo"
    if regra == "banda":
        b = numero(banda)
        if b is None:
            return "nao_avaliado"
        if b < 0 or b > l:
            raise ValueError("Banda deve estar entre zero e o limite")
        return "conforme" if e <= l - b else "inconclusivo"
    raise ValueError("Regra de decisão desconhecida")
