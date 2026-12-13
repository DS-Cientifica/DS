from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def gerar_pdf_calibracao(calibracao):
    buffer = BytesIO()
    p = canvas.Canvas(buffer, pagesize=A4)

    largura, altura = A4
    y = altura - 50

    p.setFont("Helvetica-Bold", 14)
    p.drawString(50, y, "CERTIFICADO DE CALIBRAÇÃO")

    y -= 40
    p.setFont("Helvetica", 10)

    p.drawString(50, y, f"Instrumento: {calibracao.instrumento.descricao}")
    y -= 20
    p.drawString(50, y, f"Código: {calibracao.instrumento.codigo}")
    y -= 20
    p.drawString(50, y, f"Cliente: {calibracao.instrumento.cliente.razao_social}")
    y -= 20
    p.drawString(50, y, f"Data da Calibração: {calibracao.data_calibracao}")
    y -= 20
    p.drawString(50, y, f"Validade: {calibracao.validade}")
    y -= 20
    p.drawString(50, y, f"Status: {calibracao.get_status_display()}")

    # Assinatura identificada no cadastro; não representa publicação digital.
    y -= 70
    nome_responsavel = (
        getattr(getattr(calibracao, "responsavel_tecnico_ref", None), "nome", None)
        or "Responsável técnico não informado"
    )
    funcao = getattr(calibracao, "funcao_signatario", None) or "RESPONSÁVEL / SIGNATÁRIO AUTORIZADO"
    p.line(220, y, 390, y)
    p.setFont("Helvetica-Bold", 10)
    p.drawCentredString(305, y - 15, nome_responsavel)
    p.setFont("Helvetica", 9)
    p.drawCentredString(305, y - 30, funcao)

    p.showPage()
    p.save()

    buffer.seek(0)
    return buffer

