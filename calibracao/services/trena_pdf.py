"""PDF oficial com resultados do mesmo motor de cálculo da calibração."""
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether

from calibracao.company import EMPRESA_CERTIFICADO
from .trena_rascunho import calcular_ponto_indicacao
from .trena_calculation import calcular_orcamento_ponto, avaliar_conformidade_limites


def numero_pdf(valor, casas=None):
    if valor is None or valor == "":
        return "Não informado"
    valor = Decimal(str(valor))
    if casas is not None:
        valor = valor.quantize(Decimal(1).scaleb(-casas), rounding=ROUND_HALF_UP)
        texto = format(abs(valor) if valor == 0 else valor, f".{max(casas, 0)}f")
    else:
        texto = format(valor, "f")
        if "." in texto:
            texto = texto.rstrip("0").rstrip(".")
    return texto.replace(".", ",")


def casas_incerteza(valor):
    valor = Decimal(valor)
    return 1 - valor.adjusted() if valor else 2


class PaginasNumeradas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        kwargs["invariant"] = 1
        super().__init__(*args, **kwargs)
        self.paginas = []

    def showPage(self):
        self.paginas.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self.paginas)
        for estado in self.paginas:
            self.__dict__.update(estado)
            self.setFont("Helvetica", 8)
            self.setFillColor(colors.HexColor("#475569"))
            self.drawRightString(195 * mm, 15 * mm, f"Página {self._pageNumber} de {total}")
            super().showPage()
        super().save()


def gerar_pdf_oficial(c, *, previa=False):
    buffer = BytesIO()
    azul = colors.HexColor("#164863")
    estilos = getSampleStyleSheet()
    estilos.add(ParagraphStyle(name="TextoDS", fontName="Helvetica", fontSize=8.5, leading=12, spaceAfter=4))
    estilos.add(ParagraphStyle(name="CelulaDS", fontName="Helvetica", fontSize=7.5, leading=10))
    estilos.add(ParagraphStyle(name="SecaoDS", fontName="Helvetica-Bold", fontSize=10, leading=14, textColor=azul, spaceBefore=9, spaceAfter=5, keepWithNext=True))
    def texto(valor):
        return escape(str(valor if valor not in (None, "") else "Não informado")).replace("\n", "<br/>")
    def p(valor, estilo="TextoDS"):
        return Paragraph(texto(valor), estilos[estilo])
    def item(rotulo, valor):
        return Paragraph(f"<b>{texto(rotulo)}:</b> {texto(valor)}", estilos["TextoDS"])
    elementos = []
    def secao(titulo):
        elementos.append(p(titulo, "SecaoDS"))
    def tabela(linhas, larguras):
        t = Table([[p(v, "CelulaDS") for v in linha] for linha in linhas], colWidths=[v * mm for v in larguras], repeatRows=1, hAlign="LEFT")
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8f0f4")), ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#b9c9d3")), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
        elementos.append(t)
    def cabecalho(pdf, documento):
        pdf.saveState()
        pdf.setFillColor(azul)
        pdf.setFont("Helvetica-Bold", 17)
        pdf.drawString(15 * mm, 282 * mm, EMPRESA_CERTIFICADO["nome"])
        pdf.setFont("Helvetica-Bold", 12)
        pdf.drawRightString(195 * mm, 282 * mm, "CERTIFICADO DE CALIBRAÇÃO")
        pdf.setFont("Helvetica", 8)
        pdf.drawString(15 * mm, 276 * mm, f"CNPJ {EMPRESA_CERTIFICADO['cnpj']} | {EMPRESA_CERTIFICADO['cidade']}")
        pdf.drawString(15 * mm, 271 * mm, f"{EMPRESA_CERTIFICADO['email']} | {EMPRESA_CERTIFICADO['site']} | {EMPRESA_CERTIFICADO['telefone']}")
        pdf.setFont("Helvetica-Bold", 9)
        pdf.drawString(15 * mm, 264 * mm, f"Nº {c.certificado_numero or 'A atribuir'} | Revisão {c.revisao or '00'} | Calibração de trena")
        pdf.line(15 * mm, 261 * mm, 195 * mm, 261 * mm)
        pdf.setFont("Helvetica", 7)
        pdf.drawString(15 * mm, 15 * mm, f"Certificado {c.certificado_numero or 'Prévia'} - Rev. {c.revisao or '00'} - Fim do documento na última página")
        if previa:
            pdf.setFillColor(colors.HexColor("#9f1239"))
            pdf.drawString(15 * mm, 10 * mm, "PRÉVIA PARA REVISÃO - SEM APROVAÇÃO OU ASSINATURA")
        pdf.restoreState()
    cliente, instrumento = c.instrumento.cliente, c.instrumento
    secao("1. Cliente e identificação do instrumento")
    elementos.extend([item("Cliente", cliente.razao_social or cliente.nome_empresa),
        item("Endereço do cliente", ", ".join(str(getattr(cliente, campo, "") or "") for campo in ("endereco", "numero", "bairro", "cidade", "uf", "cep") if getattr(cliente, campo, ""))),
        item("Instrumento / identificação", f"{instrumento.descricao} / {instrumento.codigo}"),
        item("Marca / modelo / série", f"{instrumento.marca or 'Não informada'} / {instrumento.modelo or 'Não informado'} / {instrumento.numero_serie or 'Não informada'}"),
        item("Tipo", c.tipo_descricao if c.tipo == "outro" else c.get_tipo_display()),
        item("Capacidade / faixa calibrada / resolução", f"{numero_pdf(c.capacidade)} {c.unidade} / {numero_pdf(c.faixa_inicial)} a {numero_pdf(c.faixa_final)} {c.unidade} / {numero_pdf(c.resolucao)} {c.unidade}")])
    secao("2. Execução e método")
    elementos.extend([item("Data da calibração", c.data_calibracao.strftime("%d/%m/%Y")), item("Data de emissão", c.data_emissao.strftime("%d/%m/%Y") if c.data_emissao else "A definir na aprovação"),
        item("Local da calibração", c.local_calibracao), item("Ordem de serviço", c.ordem_servico),
        item("Método", f"{c.procedimento.codigo} - {c.procedimento.titulo} - {c.procedimento.revisao}" if c.procedimento else None),
        item("Descrição da execução", c.metodo_descricao or "Comparação com os padrões identificados neste certificado.")])
    secao("3. Condições ambientais e de medição")
    ambiente = c.condicoes_ambientais or {}
    tabela([["Condição", "Inicial", "Final"], ["Temperatura (°C)", ambiente.get("temperatura_inicial"), ambiente.get("temperatura_final")], ["Umidade relativa (%ur)", ambiente.get("umidade_inicial"), ambiente.get("umidade_final")]], [80, 50, 50])
    elementos.append(item("Tração / apoio / alinhamento", f"{ambiente.get('forca_tracao', 'Não informada')} N / {ambiente.get('apoio_fita', 'Não informado')} / {ambiente.get('alinhamento', 'Não informado')}"))
    secao("4. Padrões utilizados e rastreabilidade")
    linhas = [["Código / função", "Descrição", "Certificado / laboratório", "Calibração / validade"]]
    for uso in c.padroes_utilizados.order_by("pk"):
        h = uso.identificacao_historica or {}
        linhas.append([f"{h.get('codigo', '')}\n{uso.funcao}", h.get("descricao"), f"{h.get('numero_certificado', '')}\n{h.get('laboratorio_emitente', '')}", f"{h.get('data_calibracao', '')}\n{h.get('vencimento', '')}"])
    tabela(linhas, [38, 46, 59, 37])
    secao("5. Resultados da calibração")
    elementos.append(p(f"Valores de comprimento, erro, correção e incerteza em {c.unidade}."))
    padrao_lido = c.modelo_calculo == "comparacao_leituras_padrao"
    linhas = [["Ponto", "Indicação I" if padrao_lido else "Referência", "Média padrão corrigida" if padrao_lido else "Média corrigida", "Erro E", "Correção C", "U", "k"]]
    conformidades = []
    for ponto in c.pontos.order_by("ordem"):
        r = calcular_ponto_indicacao(ponto)
        u = calcular_orcamento_ponto(ponto, ponto.fator_abrangencia)
        casas = casas_incerteza(u["expandida"])
        linhas.append([ponto.ordem, numero_pdf(ponto.referencia, max(casas, 0)), numero_pdf(r["media"], max(casas, 0)), numero_pdf(r["erro"], casas), numero_pdf(r["correcao"], casas), numero_pdf(u["expandida"], casas), numero_pdf(u["fator"])])
        conformidades.append((ponto.ordem, avaliar_conformidade_limites(r["erro"], c.limite_inferior, c.limite_superior, c.regra_decisao, incerteza=u["expandida"], banda=c.banda_guarda, regra_aprovada=c.regra_decisao_aprovada)))
    tabela(linhas, [12, 31, 41, 26, 26, 27, 17])
    elementos.append(p("E = I - média das leituras corrigidas do padrão; C = -E." if padrao_lido else "E = média das indicações corrigidas - referência; C = -E. As compensações seguem o modelo de cálculo aprovado."))
    aprovacao = (c.modelo_calculo_snapshot or {}).get("aprovacao", {})
    elementos.append(p(f"A incerteza expandida é U = k × uc, com os fatores k indicados na tabela. Probabilidade de abrangência: {aprovacao.get('probabilidade') or 'Pendente de revisão técnica'}."))
    elementos.append(item("Base da avaliação de incerteza", aprovacao.get("justificativa_incerteza")))
    secao("6. Declaração de conformidade")
    if c.regra_decisao == "sem_avaliacao":
        elementos.append(p("Não foi solicitada/registrada avaliação de conformidade. Este certificado apresenta os resultados da calibração, sem declaração de aprovação ou reprovação do instrumento."))
    else:
        elementos.append(item("Critério e regra de decisão", f"{c.criterio_origem} ({c.criterio_revisao}); {c.get_regra_decisao_display()}; limites {numero_pdf(c.limite_inferior)} a {numero_pdf(c.limite_superior)} {c.unidade}; banda de guarda {numero_pdf(c.banda_guarda)} {c.unidade}."))
        rotulos = {"conforme": "Conforme", "nao_conforme": "Não conforme", "inconclusivo": "Inconclusivo", "nao_avaliado": "Não avaliado"}
        elementos.append(p("; ".join(f"Ponto {ordem}: {rotulos[resultado]}" for ordem, resultado in conformidades)))
    secao("7. Observações e responsáveis")
    ajuste = c.inspecao or {}
    elementos.append(item("Ajuste prévio", {"sim": "Sim", "nao": "Não"}.get(ajuste.get("ajuste_previo"), "Não informado")))
    if ajuste.get("ajuste_descricao"):
        elementos.append(item("Descrição do ajuste", ajuste["ajuste_descricao"]))
    for campo in (c.resultado_final, c.observacoes_certificado):
        if campo:
            elementos.append(p(campo))
    elementos.append(p("Os resultados se referem exclusivamente ao instrumento identificado e às condições e pontos calibrados. A reprodução parcial depende de autorização do laboratório. A autenticidade deve ser verificada pela assinatura digital do arquivo disponibilizado na consulta pública."))
    elementos.append(KeepTogether([item("Técnico executante", c.tecnico_executante_ref.nome if c.tecnico_executante_ref else None), item("Responsável técnico", c.responsavel_tecnico_ref.nome if c.responsavel_tecnico_ref else None), item("Função do signatário", c.funcao_signatario), p("Assinatura digital incorporada ao PDF na etapa de assinatura A1.")]))
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=15*mm, rightMargin=15*mm, topMargin=40*mm, bottomMargin=28*mm, title=f"Certificado {c.certificado_numero} - Trena", author=EMPRESA_CERTIFICADO["nome"])
    doc.build(elementos, onFirstPage=cabecalho, onLaterPages=cabecalho, canvasmaker=PaginasNumeradas)
    return buffer.getvalue()
