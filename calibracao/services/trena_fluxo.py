"""Transições, assinatura e publicação de trenas, preservando o legado de teste."""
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


def _registrar_certificado_oficial_rascunho(calibracao, pdf, usuario, *, oficial=False):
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
    if certificado and not oficial:
        return certificado
    if certificado and certificado.publicado:
        raise ValidationError("Certificado já publicado; utilize uma nova revisão controlada.")
    nome = f"{calibracao.certificado_numero}-trena.pdf"
    documento = registrar_documento(
        ContentFile(pdf, name=nome),
        tipo_documento="Certificado de calibração de trena (aprovado)" if oficial else "Certificado de calibração de trena (rascunho)",
        objeto=calibracao,
        usuario=usuario,
        imutavel=True,
    )
    valores = dict(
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
    if oficial:
        valores.update(data_emissao=calibracao.data_emissao, status=CertificadoCalibracao.Status.APROVADO,
            aprovado_por=usuario, aprovado_em=calibracao.aprovado_em, revisao=int(calibracao.revisao or "0"))
    if certificado:
        documento_anterior = certificado.documento_id
        for campo, valor in valores.items():
            setattr(certificado, campo, valor)
        certificado.save()
        RevisaoCertificado.objects.create(certificado=certificado, acao="preparacao_oficial", usuario=usuario,
            justificativa=f"PDF de teste preservado no documento {documento_anterior}; substituído por PDF aprovado para emissão oficial.")
    else:
        certificado = CertificadoCalibracao.objects.create(**valores)
    for uso in calibracao.padroes_utilizados.select_related("padrao"):
        historico = uso.identificacao_historica if isinstance(uso.identificacao_historica, dict) else {}
        registro_padrao = dict(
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
        existente = certificado.padroes_utilizados.filter(padrao=uso.padrao).first()
        if existente:
            for campo, valor in registro_padrao.items():
                setattr(existente, campo, valor)
            existente.save()
        else:
            PadraoUtilizado.objects.create(**registro_padrao)
    RevisaoCertificado.objects.create(
        certificado=certificado,
        acao="aprovacao_oficial" if oficial else "rascunho_trena",
        justificativa="PDF oficial aprovado; publicação bloqueada até assinatura A1." if oficial else "Registro de teste criado em rascunho; publicação bloqueada.",
        usuario=usuario,
    )
    return certificado


@transaction.atomic
def aprovar_em_teste(calibracao, *, usuario):
    """Compatibilidade com o legado; indisponível nas ações do admin oficial."""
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
    """Assina o PDF oficial congelado usando o serviço PAdES do AXION.

    O arquivo e a senha são usados apenas em memória; a publicação continua
    sendo uma operação separada e explicitamente autorizada.
    """
    if not _usuario_ok(usuario, "calibracao.change_calibracaotrena"):
        raise PermissionDenied("Você não possui permissão para assinar.")
    from documentos.services.assinaturas import registrar_assinatura_pdf_a1
    from certificados.services import certificado_publico_da_calibracao
    from .trena_emissao import pdf_oficial_integro
    calibracao = CalibracaoTrena.objects.select_for_update().get(pk=calibracao.pk)
    certificado = certificado_publico_da_calibracao(calibracao)
    if certificado and certificado.publicado:
        raise ValidationError("O certificado já foi publicado; não substitua sua assinatura.")
    pdf = pdf_oficial_integro(calibracao)
    assinatura = registrar_assinatura_pdf_a1(
        objeto=calibracao,
        pdf=pdf,
        certificado_a1=certificado_a1,
        senha=senha,
        usuario=usuario,
        nome_arquivo=f"{calibracao.certificado_numero}-trena",
        revisao_referencia=calibracao.revisao or "00",
        motivo=f"Assinatura digital do certificado de calibração de trena {calibracao.certificado_numero}",
    )
    _evento(calibracao, "assinatura_oficial", calibracao.status, calibracao.status, usuario,
        f"Assinatura PAdES {assinatura.pk}; signatário {assinatura.signatario_nome}.")
    return assinatura


@transaction.atomic
def publicar_assinado(calibracao, *, usuario):
    """Publica somente após assinatura PAdES íntegra e permissão oficial."""
    if not _usuario_ok(usuario, "certificados.add_certificadocalibracao"):
        raise PermissionDenied("Você não possui permissão para publicar certificados.")
    from certificados.models import CertificadoCalibracao, EtiquetaCalibracaoQR, RevisaoCertificado
    from documentos.services.assinaturas import assinatura_atual_para_pdf
    from documentos.services.documentos import verificar_integridade
    from certificados.services import certificado_publico_da_calibracao
    from certificados.services import _vincular_etiqueta_reservada
    from .trena_emissao import pdf_oficial_integro

    calibracao = CalibracaoTrena.objects.select_for_update().get(pk=calibracao.pk)
    pdf = pdf_oficial_integro(calibracao)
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
    # A data já consta do PDF aprovado e assinado: não alterá-la na publicação.
    data_emissao = calibracao.data_emissao
    certificado.documento = assinatura.documento_assinado
    certificado.status = CertificadoCalibracao.Status.VALIDO
    certificado.publicado = True
    certificado.permitir_download_publico = True
    certificado.aprovado_por = calibracao.aprovado_por
    certificado.aprovado_em = calibracao.aprovado_em
    certificado.data_emissao = data_emissao
    certificado.save(update_fields=("documento", "status", "publicado", "permitir_download_publico", "aprovado_por", "aprovado_em", "data_emissao", "atualizado_em"))
    _vincular_etiqueta_reservada(certificado, calibracao, usuario=usuario)
    RevisaoCertificado.objects.create(certificado=certificado, acao="publicado", justificativa="Publicação controlada do certificado de trena após assinatura PAdES.", usuario=usuario)
    _evento(calibracao, "publicacao_oficial", calibracao.status, calibracao.status, usuario, f"Certificado {certificado.numero} publicado após assinatura PAdES.")
    return certificado
