"""Fluxo controlado de revisão de calibrações de trenas.

Este fluxo cria um certificado interno de teste, sem publicação pública. A
publicação/QR continua delegada ao serviço de certificados existente e só pode
ocorrer após a validação metrológica e assinatura previstas naquele fluxo.
"""
from io import BytesIO

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from calibracao.models import garantir_numero_certificado
from calibracao.services.trena_pendencias import pendencias_rascunho
from calibracao.trena_models import CalibracaoTrena, TrenaEvento
from calibracao.services.trena_calculation import MODELO_TRENA_VERSAO


def _usuario_ok(usuario, permissao):
    return bool(getattr(usuario, "is_authenticated", False) and (usuario.is_superuser or usuario.has_perm(permissao)))


def _evento(calibracao, acao, anterior, novo, usuario=None, justificativa=""):
    return TrenaEvento.objects.create(
        calibracao=calibracao,
        acao=acao,
        de_status=anterior,
        para_status=novo,
        usuario=usuario if getattr(usuario, "is_authenticated", False) else None,
        justificativa=justificativa.strip(),
    )


@transaction.atomic
def solicitar_revisao(calibracao, *, usuario):
    if not _usuario_ok(usuario, "calibracao.change_calibracaotrena"):
        raise PermissionDenied("Você não possui permissão para solicitar revisão.")
    calibracao = CalibracaoTrena.objects.select_for_update().get(pk=calibracao.pk)
    if calibracao.status not in {CalibracaoTrena.Status.RASCUNHO, CalibracaoTrena.Status.REJEITADA}:
        raise ValidationError("Somente rascunhos ou calibrações rejeitadas podem ser enviados para revisão.")
    anterior = calibracao.status
    calibracao.status = CalibracaoTrena.Status.EM_REVISAO
    calibracao.revisor = None
    calibracao.revisado_em = None
    calibracao.motivo_rejeicao = ""
    calibracao.save(update_fields=("status", "revisor", "revisado_em", "motivo_rejeicao", "atualizado_em"))
    _evento(calibracao, "solicitacao_revisao", anterior, calibracao.status, usuario)
    return calibracao


def _pdf_aprovacao(calibracao):
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    largura, altura = A4
    y = altura - 42
    pdf.setTitle(f"Certificado de calibração de trena - {calibracao.certificado_numero}")
    pdf.setFont("Helvetica-Bold", 15)
    pdf.drawString(42, y, "DS CIENTÍFICA — CERTIFICADO DE CALIBRAÇÃO")
    y -= 30
    pdf.setFont("Helvetica", 9)
    linhas = [
        f"Número: {calibracao.certificado_numero}",
        f"Cliente: {calibracao.instrumento.cliente}",
        f"Instrumento: {calibracao.instrumento}",
        f"Tipo: {calibracao.get_tipo_display()} | Unidade: {calibracao.unidade}",
        f"Faixa: {calibracao.faixa_inicial} a {calibracao.faixa_final} | Data: {calibracao.data_calibracao:%d/%m/%Y}",
        "Status: APROVADO EM AMBIENTE DE TESTE — NÃO PUBLICADO",
    ]
    for linha in linhas:
        pdf.drawString(42, y, linha[:150])
        y -= 16
    y -= 8
    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawString(42, y, "Resultados")
    y -= 16
    pdf.setFont("Helvetica", 8)
    for ponto in calibracao.pontos.order_by("ordem"):
        valores = [leitura.valor for leitura in ponto.leituras.order_by("ordem")]
        media = sum(valores) / len(valores) if valores else "—"
        erro = (media - ponto.referencia) if valores and ponto.referencia is not None else "—"
        linha = f"Ponto {ponto.ordem}: nominal {ponto.nominal} {calibracao.unidade}; referência {ponto.referencia}; média {media}; erro {erro}"
        pdf.drawString(42, y, linha[:150])
        y -= 13
        if y < 55:
            pdf.showPage()
            y = altura - 42
            pdf.setFont("Helvetica", 8)
    pdf.setFont("Helvetica-Oblique", 8)
    pdf.drawString(42, 35, "Documento interno de teste. Não constitui certificado público nem declaração de conformidade.")
    pdf.save()
    buffer.seek(0)
    return buffer.getvalue()


def _snapshot_modelo(calibracao):
    """Congela a configuração metrológica usada no rascunho aprovado."""
    return {
        "versao": MODELO_TRENA_VERSAO,
        "tipo": calibracao.tipo,
        "modelo_calculo": calibracao.modelo_calculo,
        "unidade": calibracao.unidade,
        "capacidade": str(calibracao.capacidade),
        "faixa_inicial": str(calibracao.faixa_inicial),
        "faixa_final": str(calibracao.faixa_final),
        "regra_decisao": calibracao.regra_decisao,
        "limite_inferior": str(calibracao.limite_inferior) if calibracao.limite_inferior is not None else None,
        "limite_superior": str(calibracao.limite_superior) if calibracao.limite_superior is not None else None,
        "banda_guarda": str(calibracao.banda_guarda) if calibracao.banda_guarda is not None else None,
        "criterio_origem": calibracao.criterio_origem,
        "criterio_revisao": calibracao.criterio_revisao,
        "padroes": [
            {
                "codigo": (uso.identificacao_historica or {}).get("codigo") or uso.padrao.codigo,
                "funcao": uso.funcao,
                "snapshot": uso.identificacao_historica or {},
            }
            for uso in calibracao.padroes_utilizados.select_related("padrao").order_by("pk")
        ],
    }


def _registrar_certificado_oficial_rascunho(calibracao, pdf, usuario):
    """Cria somente o registro oficial em rascunho, sem publicar nem gerar QR."""
    from certificados.models import CertificadoCalibracao, PadraoUtilizado, RevisaoCertificado
    from documentos.services.documentos import registrar_documento
    from certificados.services import situacao_padrao_na_data

    content_type = ContentType.objects.get_for_model(calibracao, for_concrete_model=False)
    certificado = (
        CertificadoCalibracao.objects.select_for_update()
        .filter(calibracao_content_type=content_type, calibracao_object_id=str(calibracao.pk))
        .order_by("-revisao", "-criado_em")
        .first()
    )
    if certificado:
        return certificado
    nome = f"{calibracao.certificado_numero}-trena.pdf"
    documento = registrar_documento(
        ContentFile(pdf, name=nome),
        tipo_documento="Certificado de calibração de trena (rascunho)",
        objeto=calibracao,
        usuario=usuario,
        imutavel=True,
    )
    certificado = CertificadoCalibracao.objects.create(
        numero=calibracao.certificado_numero,
        calibracao_content_type=content_type,
        calibracao_object_id=str(calibracao.pk),
        instrumento=calibracao.instrumento,
        cliente=calibracao.instrumento.cliente,
        documento=documento,
        data_calibracao=calibracao.data_calibracao,
        status=CertificadoCalibracao.Status.RASCUNHO,
        publicado=False,
        permitir_download_publico=False,
    )
    for uso in calibracao.padroes_utilizados.select_related("padrao"):
        historico = uso.identificacao_historica if isinstance(uso.identificacao_historica, dict) else {}
        PadraoUtilizado.objects.create(
            certificado=certificado,
            padrao=uso.padrao,
            documento=None,
            data_utilizacao=calibracao.data_calibracao,
            codigo=historico.get("codigo") or uso.padrao.codigo,
            descricao=historico.get("descricao") or uso.padrao.descricao,
            numero_certificado=historico.get("numero_certificado", ""),
            laboratorio_emitente=historico.get("laboratorio_emitente", ""),
            data_calibracao=historico.get("data_calibracao") or uso.padrao.data_calibracao,
            validade=historico.get("vencimento") or uso.padrao.vencimento,
            situacao_na_data=situacao_padrao_na_data(uso.padrao, calibracao.data_calibracao),
        )
    RevisaoCertificado.objects.create(
        certificado=certificado,
        acao="rascunho_trena",
        justificativa="Registro oficial criado em rascunho; publicação e QR bloqueados até validação e assinatura.",
        usuario=usuario,
    )
    return certificado


@transaction.atomic
def aprovar_em_teste(calibracao, *, usuario):
    if not _usuario_ok(usuario, "calibracao.change_calibracaotrena"):
        raise PermissionDenied("Você não possui permissão para aprovar.")
    calibracao = CalibracaoTrena.objects.select_for_update().get(pk=calibracao.pk)
    if calibracao.status != CalibracaoTrena.Status.EM_REVISAO:
        raise ValidationError("A calibração precisa estar em revisão antes da aprovação.")
    pendencias = pendencias_rascunho(calibracao)
    if pendencias:
        raise ValidationError("Aprovação bloqueada: " + " ".join(pendencias))
    # O serviço comum de numeração reserva a etiqueta escolhida sob lock.
    calibracao._etiqueta_qr_selecionada_id = calibracao.etiqueta_qr_id
    calibracao.certificado_numero = garantir_numero_certificado(calibracao, field_name="certificado_numero")
    calibracao.modelo_calculo_versao = MODELO_TRENA_VERSAO
    calibracao.modelo_calculo_snapshot = _snapshot_modelo(calibracao)
    pdf = _pdf_aprovacao(calibracao)
    nome = f"{calibracao.certificado_numero}-trena-teste.pdf"
    calibracao.certificado_pdf.save(nome, ContentFile(pdf), save=False)
    anterior = calibracao.status
    calibracao.status = CalibracaoTrena.Status.APROVADA
    calibracao.aprovado_por = usuario
    calibracao.aprovado_em = timezone.now()
    calibracao.revisor = usuario
    calibracao.revisado_em = timezone.now()
    calibracao.save(update_fields=("certificado_numero", "certificado_pdf", "modelo_calculo_versao", "modelo_calculo_snapshot", "status", "aprovado_por", "aprovado_em", "revisor", "revisado_em", "atualizado_em"))
    _registrar_certificado_oficial_rascunho(calibracao, pdf, usuario)
    _evento(calibracao, "aprovacao_teste", anterior, calibracao.status, usuario)
    return calibracao


@transaction.atomic
def rejeitar(calibracao, *, usuario, justificativa):
    if not _usuario_ok(usuario, "calibracao.change_calibracaotrena"):
        raise PermissionDenied("Você não possui permissão para rejeitar.")
    if not justificativa or not justificativa.strip():
        raise ValidationError("Informe a justificativa da rejeição.")
    calibracao = CalibracaoTrena.objects.select_for_update().get(pk=calibracao.pk)
    if calibracao.status != CalibracaoTrena.Status.EM_REVISAO:
        raise ValidationError("Somente uma calibração em revisão pode ser rejeitada.")
    anterior = calibracao.status
    calibracao.status = CalibracaoTrena.Status.REJEITADA
    calibracao.motivo_rejeicao = justificativa.strip()
    calibracao.revisor = usuario
    calibracao.revisado_em = timezone.now()
    calibracao.save(update_fields=("status", "motivo_rejeicao", "revisor", "revisado_em", "atualizado_em"))
    _evento(calibracao, "rejeicao", anterior, calibracao.status, usuario, justificativa)
    return calibracao


@transaction.atomic
def assinar_a1(calibracao, *, certificado_a1, senha, usuario):
    """Assina o PDF interno usando o mesmo serviço PAdES do AXION.

    O arquivo e a senha são usados apenas em memória; a publicação continua
    sendo uma operação separada e explicitamente autorizada.
    """
    if not _usuario_ok(usuario, "calibracao.change_calibracaotrena"):
        raise PermissionDenied("Você não possui permissão para assinar.")
    from documentos.services.assinaturas import registrar_assinatura_pdf_a1
    calibracao = CalibracaoTrena.objects.select_for_update().get(pk=calibracao.pk)
    if calibracao.status != CalibracaoTrena.Status.APROVADA or not calibracao.certificado_pdf:
        raise ValidationError("Somente uma calibração aprovada em teste com PDF pode ser assinada.")
    with calibracao.certificado_pdf.open("rb") as arquivo:
        pdf = arquivo.read()
    return registrar_assinatura_pdf_a1(
        objeto=calibracao,
        pdf=pdf,
        certificado_a1=certificado_a1,
        senha=senha,
        usuario=usuario,
        nome_arquivo=f"{calibracao.certificado_numero}-trena",
        revisao_referencia="00",
        motivo=f"Assinatura digital do certificado de calibração de trena {calibracao.certificado_numero}",
    )


@transaction.atomic
def publicar_assinado(calibracao, *, usuario):
    """Publica somente após assinatura PAdES íntegra e permissão oficial."""
    if not _usuario_ok(usuario, "certificados.add_certificadocalibracao"):
        raise PermissionDenied("Você não possui permissão para publicar certificados.")
    from certificados.models import CertificadoCalibracao, EtiquetaCalibracaoQR, RevisaoCertificado
    from documentos.services.assinaturas import assinatura_atual_para_pdf
    from documentos.services.documentos import verificar_integridade
    from certificados.services import certificado_publico_da_calibracao

    calibracao = CalibracaoTrena.objects.select_for_update().get(pk=calibracao.pk)
    if calibracao.status != CalibracaoTrena.Status.APROVADA:
        raise ValidationError("Somente uma calibração aprovada pode ser publicada.")
    if not calibracao.validacao_metrologica_aprovada:
        raise ValidationError("Publicação bloqueada: falta aprovação metrológica formal do método, orçamento e regra de decisão.")
    with calibracao.certificado_pdf.open("rb") as arquivo:
        pdf = arquivo.read()
    assinatura = assinatura_atual_para_pdf(calibracao, pdf)
    if not assinatura or not assinatura.integridade_verificada:
        raise ValidationError("Assine o PDF com A1 e confirme a integridade antes da publicação.")
    integro, _ = verificar_integridade(assinatura.documento_assinado)
    if not integro:
        raise ValidationError("O documento assinado não passou na verificação de integridade.")
    certificado = certificado_publico_da_calibracao(calibracao)
    if not certificado:
        raise ValidationError("O rascunho oficial do certificado não foi encontrado.")
    if certificado.publicado:
        return certificado
    # A emissão ocorre na conclusão/publicação, após assinatura e validação;
    # a assinatura isolada não deve antecipar a data oficial do certificado.
    data_emissao = calibracao.data_emissao or timezone.localdate()
    if calibracao.data_emissao is None:
        calibracao.data_emissao = data_emissao
        calibracao.save(update_fields=("data_emissao", "atualizado_em"))
    certificado.documento = assinatura.documento_assinado
    certificado.status = CertificadoCalibracao.Status.VALIDO
    certificado.publicado = True
    certificado.permitir_download_publico = True
    certificado.aprovado_por = usuario
    certificado.aprovado_em = timezone.now()
    certificado.data_emissao = data_emissao
    certificado.save(update_fields=("documento", "status", "publicado", "permitir_download_publico", "aprovado_por", "aprovado_em", "data_emissao", "atualizado_em"))
    etiqueta = EtiquetaCalibracaoQR.objects.select_for_update().filter(pk=calibracao.etiqueta_qr_id).first()
    if etiqueta:
        if etiqueta.status != EtiquetaCalibracaoQR.Status.RESERVADA or etiqueta.certificado_id:
            raise ValidationError("A etiqueta reservada não está disponível para vinculação.")
        etiqueta.certificado = certificado
        etiqueta.status = EtiquetaCalibracaoQR.Status.VINCULADA
        etiqueta.vinculada_por = usuario
        etiqueta.vinculada_em = timezone.now()
        etiqueta.full_clean()
        etiqueta.save(update_fields=("certificado", "status", "vinculada_por", "vinculada_em", "atualizado_em"))
    RevisaoCertificado.objects.create(certificado=certificado, acao="publicado", justificativa="Publicação controlada do certificado de trena após assinatura PAdES.", usuario=usuario)
    return certificado
