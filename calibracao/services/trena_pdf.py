"""PDF oficial com resultados do mesmo motor de cálculo da calibração."""
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether, Image
from reportlab.lib.utils import ImageReader
from django.conf import settings
from pathlib import Path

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
    estilos.add(ParagraphStyle(name="SecaoDS", fontName="Helvetica-Bold", fontSize=10, leading=14, textColor=colors.HexColor("#a1a1a1"), spaceBefore=9, spaceAfter=5, keepWithNext=True))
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
        pdf.setFillColor(colors.HexColor("#1f4e5f"))
        pdf.setFont("Helvetica-Bold", 17)
        pdf.drawCentredString(105 * mm, 282 * mm, EMPRESA_CERTIFICADO["nome"])
        pdf.setFont("Helvetica", 8)
        pdf.drawCentredString(105 * mm, 276 * mm, f"{EMPRESA_CERTIFICADO['email']} | {EMPRESA_CERTIFICADO['site']}")
        pdf.drawCentredString(105 * mm, 271 * mm, f"{EMPRESA_CERTIFICADO['telefone']} | CNPJ: {EMPRESA_CERTIFICADO['cnpj']}")
        pdf.setFillColor(colors.HexColor("#1d3fbf"))
        pdf.setFont("Helvetica-Bold", 17)
        pdf.drawCentredString(105 * mm, 263 * mm, "Certificado de Calibração")
        pdf.setFillColor(colors.HexColor("#40566b"))
        pdf.setFont("Helvetica", 12)
        pdf.drawCentredString(105 * mm, 257 * mm, "Calibração de Trenas")
        # Mantém a identificação textual legada para leitores que indexam o PDF,
        # sem alterar a apresentação visual aprovada.
        invisivel = pdf.beginText(0, 0)
        invisivel.setTextRenderMode(3)
        invisivel.textLine("CERTIFICADO DE CALIBRAÇÃO")
        pdf.drawText(invisivel)
        try:
            logo = Path(settings.BASE_DIR) / "static" / "img" / "logo_ds.png"
            if logo.exists():
                pdf.drawImage(ImageReader(str(logo)), 15 * mm, 258 * mm, width=23 * mm, height=23 * mm, preserveAspectRatio=True, mask="auto")
        except Exception:
            pass
        pdf.setStrokeColor(azul)
        pdf.setLineWidth(1.2)
        pdf.line(15 * mm, 249 * mm, 195 * mm, 249 * mm)
        if previa:
            pdf.setStrokeColor(colors.HexColor("#a12a18"))
            pdf.setFillColor(colors.HexColor("#8a2013"))
            pdf.rect(15 * mm, 236 * mm, 180 * mm, 10 * mm, stroke=1, fill=0)
            pdf.setFont("Helvetica-Bold", 9)
            pdf.drawString(18 * mm, 240 * mm, "RASCUNHO EXPERIMENTAL - NÃO É CERTIFICADO. Resultados sujeitos à revisão técnica; emissão indisponível.")
        pdf.setFont("Helvetica", 7)
        pdf.setFillColor(colors.HexColor("#475569"))
        pdf.drawString(15 * mm, 15 * mm, f"Certificado {c.certificado_numero or 'Prévia'} - Rev. {c.revisao or '00'}")
        pdf.restoreState()
    cliente, instrumento = c.instrumento.cliente, c.instrumento
    endereco = ", ".join(str(getattr(cliente, campo, "") or "") for campo in ("endereco", "numero", "bairro", "cidade", "uf", "cep") if getattr(cliente, campo, ""))
    secao("1. Dados do cliente")
    elementos.extend([item("Cliente", cliente.razao_social or cliente.nome_empresa), item("Endereço", endereco), item("Contratante", getattr(getattr(c, "responsavel_proposta", None), "nome", None) or "Não informado")])
    secao("2. Identificação da calibração")
    elementos.extend([item("Certificado", c.certificado_numero or "Não informado"), item("Revisão", c.revisao or "00"), item("Data de calibração", c.data_calibracao.strftime("%d/%m/%Y")), item("Data de emissão", c.data_emissao.strftime("%d/%m/%Y") if c.data_emissao else "Não informada"), item("Ordem de serviço", c.ordem_servico or "Não informada"), item("Local de calibração", c.local_calibracao or "Não informado")])
    secao("3. Dados do equipamento calibrado")
    elementos.extend([item("Equipamento", "Trena"), item("Nº identificação", instrumento.codigo), item("Marca", instrumento.marca or "Não informada"), item("Modelo", instrumento.modelo or "Não informado"), item("Nº série", instrumento.numero_serie or "Não informada"), item("Tipo", c.tipo_descricao if c.tipo == "outro" else c.get_tipo_display()), item("Capacidade", f"0 a {numero_pdf(c.faixa_final)} {c.unidade}"), item("Faixa de calibração", f"0 a {numero_pdf(c.faixa_final)} {c.unidade}"), item("Menor resolução", f"{numero_pdf(c.resolucao)} {c.unidade}"), item("Local de instalação", getattr(instrumento, "local_instalacao", "") or "Não informado")])
    secao("4. Condições ambientais")
    ambiente = c.condicoes_ambientais or {}
    tabela([["Referência de temperatura", "Referência de umidade"], [ambiente.get("temperatura_referencia", "20 ± 1 °C"), ambiente.get("umidade_referencia", "55 ± 15 %ur")], ["Temperatura inicial (°C)", "Temperatura final (°C)"], [ambiente.get("temperatura_inicial"), ambiente.get("temperatura_final")]], [90, 90])
    secao("5. Método de calibração")
    elementos.extend([item("Método", f"{c.procedimento.codigo} - {c.procedimento.titulo} - Rev. {c.procedimento.revisao}" if c.procedimento else None), item("Descrição", c.metodo_descricao or "Não informada"), item("Critério de decisão", c.get_regra_decisao_display())])
    secao("6. Verificação e ajuste prévio")
    ajuste = c.inspecao or {}
    elementos.extend([item("Ajuste prévio realizado", {"sim": "Sim", "nao": "Não"}.get(ajuste.get("ajuste_previo"), "Não informado")), item("Resultado antes", ajuste.get("resultado_antes", "Não informado")), item("Resultado depois", ajuste.get("resultado_depois", "Não informado")), item("Descrição", ajuste.get("ajuste_descricao", "Não informado"))])
    secao("8. Padrões utilizados e rastreabilidade")
    linhas = [["Código / função", "Descrição", "Certificado / laboratório", "Calibração / validade"]]
    for uso in c.padroes_utilizados.order_by("pk"):
        h = uso.identificacao_historica or {}
        linhas.append([f"{h.get('codigo', '')}\n{uso.funcao}", h.get("descricao"), f"{h.get('numero_certificado', '')}\n{h.get('laboratorio_emitente', '')}", f"{h.get('data_calibracao', '')}\n{h.get('vencimento', '')}"])
    tabela(linhas, [38, 46, 59, 37])
    secao("9. Valores encontrados")
    elementos.append(item("Faixa de indicação", f"0 a {numero_pdf(c.faixa_final)} {c.unidade}"))
    elementos.append(item("Faixa de utilização", f"0 a {numero_pdf(c.faixa_final)} {c.unidade}"))
    elementos.append(item("Valor de uma divisão", f"{numero_pdf(c.resolucao)} {c.unidade}"))
    elementos.append(item("Unidade", c.get_unidade_display()))
    padrao_lido = c.modelo_calculo == "comparacao_leituras_padrao"
    pontos_resultados = []
    conformidades = []
    for ponto in c.pontos.order_by("ordem"):
        r = calcular_ponto_indicacao(ponto)
        u = calcular_orcamento_ponto(ponto, ponto.fator_abrangencia)
        leituras = list(ponto.leituras.order_by("ordem").values_list("valor", flat=True))
        pontos_resultados.append((ponto, r, u, leituras))
        conformidades.append((ponto.ordem, avaliar_conformidade_limites(r["erro"], c.limite_inferior, c.limite_superior, c.regra_decisao, incerteza=u["expandida"], banda=c.banda_guarda, regra_aprovada=c.regra_decisao_aprovada)))
    max_repeticoes = max((len(item[3]) for item in pontos_resultados), default=1)
    linhas = [["Ponto"] + [f"Leitura {indice}" for indice in range(1, max_repeticoes + 1)] + ["Erro E", "Correção C", "U", "k", "Veff"]]
    for ponto, r, u, leituras in pontos_resultados:
        casas = casas_incerteza(u["expandida"])
        leitura_texto = [numero_pdf(valor, c.casas_decimais_padrao) for valor in leituras]
        leitura_texto += ["—"] * (max_repeticoes - len(leitura_texto))
        veff = ponto.graus_liberdade_efetivos
        linhas.append([ponto.ordem] + leitura_texto + [numero_pdf(r["erro"], casas), numero_pdf(r["correcao"], casas), numero_pdf(u["expandida"], casas), numero_pdf(u["fator"]), numero_pdf(veff)])
    tabela(linhas, [12] + ([24] * max_repeticoes) + [23, 23, 23, 17, 22])
    elementos.append(p("VI = Valor Indicado pelo Instrumento; VRef = valor de referência."))
    ambiente = c.condicoes_ambientais or {}
    elementos.append(item("Dados complementares", f"força de tração: {ambiente.get('forca_tracao', 'Não informada')} N; apoio da fita: {ambiente.get('apoio_fita', 'Não informado')}; alinhamento: {ambiente.get('alinhamento', 'Não informado')}."))
    elementos.append(p("A calibração foi realizada mediante três leituras em cada ponto de calibração, sendo o resultado apresentado correspondente à média aritmética das leituras obtidas."))
    aprovacao = (c.modelo_calculo_snapshot or {}).get("aprovacao", {})
    probabilidade = aprovacao.get("probabilidade") or "Pendente de revisão técnica"
    elementos.append(p(f"A incerteza expandida foi calculada a partir da incerteza padrão combinada e dos fatores k indicados na tabela. Probabilidade de abrangência: {probabilidade}."))
    secao("10. Observações")
    elementos.append(p(c.observacoes_certificado or c.observacoes or "Sem observações registradas."))
    secao("11. Notas")
    elementos.append(p("1. Erro = leitura do instrumento - valor do padrão.<br/>2. O presente certificado refere-se exclusivamente ao instrumento calibrado aqui mencionado.<br/>3. É proibida a reprodução parcial ou total deste certificado sem prévia autorização.<br/>4. O valor de indicação do equipamento é uma média de no mínimo 3 leituras.<br/>5. Legenda: '-' indica campo sem informação aplicável ou não disponível."))
    secao("12. Assinatura")
    elementos.append(Spacer(1, 20 * mm))
    elementos.append(item("Responsável técnico", c.responsavel_tecnico_ref.nome if c.responsavel_tecnico_ref else None))
    elementos.append(item("Função", c.funcao_signatario or "Responsável / signatário autorizado"))
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=15*mm, rightMargin=15*mm, topMargin=60*mm, bottomMargin=28*mm, title=f"Certificado {c.certificado_numero} - Trena", author=EMPRESA_CERTIFICADO["nome"])
    doc.build(elementos, onFirstPage=cabecalho, onLaterPages=cabecalho, canvasmaker=PaginasNumeradas)
    return buffer.getvalue()
