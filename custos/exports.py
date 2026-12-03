from io import BytesIO
from django.http import HttpResponse
from django.utils import timezone

COLUNAS = ("nome", "receita", "custo", "resultado", "margem", "recebimentos", "pagamentos")


def exportar(linhas, rotulo, formato, inicio="", fim=""):
    headers = [rotulo, "Receita por competência", "Custo", "Resultado", "Margem %", "Recebimentos", "Pagamentos"]
    out = BytesIO()
    if formato == "xlsx":
        from openpyxl import Workbook
        from openpyxl.cell import WriteOnlyCell
        wb = Workbook(write_only=True)
        ws = wb.create_sheet("Rentabilidade")
        ws.append(["AXION - Relatório gerencial", f"Período: {inicio or 'início'} a {fim or 'atual'}"])
        ws.append(headers)
        for row in linhas:
            cells = []
            for key in COLUNAS:
                cell = WriteOnlyCell(ws, value=row[key])
                if key == "nome":
                    # Forçar texto; valores externos nunca são fórmulas.
                    cell.data_type = "s"
                else:
                    cell.number_format = '#,##0.00'
                cells.append(cell)
            ws.append(cells)
        wb.save(out)
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Spacer
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib import colors
        from xml.sax.saxutils import escape
        styles = getSampleStyleSheet()
        doc = SimpleDocTemplate(out, pagesize=landscape(A4), leftMargin=24, rightMargin=24,
                                topMargin=30, bottomMargin=30)
        def valor(v):
            return "—" if v is None else f"{v:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
        data = [[Paragraph(escape(h), styles["BodyText"]) for h in headers]]
        for row in linhas:
            data.append([Paragraph(escape(str(row["nome"])), styles["BodyText"])] +
                        [valor(row[k]) for k in COLUNAS[1:]])
        table = Table(data, colWidths=[220, 105, 88, 88, 70, 105, 105], repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#146e78")),
            ("TEXTCOLOR", (0,0), (-1,0), colors.white),
            ("GRID", (0,0), (-1,-1), .25, colors.lightgrey),
            ("VALIGN", (0,0), (-1,-1), "TOP"), ("FONTSIZE", (0,1), (-1,-1), 8),
        ]))
        # Header Paragraphs define their own text colour.
        for cell in data[0]:
            cell.style = styles["BodyText"].clone("header", textColor=colors.white)
        def rodape(canvas, doc):
            canvas.setFont("Helvetica", 8)
            canvas.drawString(24, 15, f"AXION • Gerencial • {timezone.localdate():%d/%m/%Y} • Página {doc.page}")
        doc.build([Paragraph("Custos e rentabilidade — R$", styles["Title"]),
            Paragraph(escape(f"Período: {inicio or 'início'} a {fim or 'atual'}"), styles["Normal"]),
            Spacer(1,12), table], onFirstPage=rodape, onLaterPages=rodape)
        mime = "application/pdf"
    response = HttpResponse(out.getvalue(), content_type=mime)
    response["Content-Disposition"] = f'attachment; filename="custos_rentabilidade.{formato}"'
    return response

