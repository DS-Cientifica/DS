from decimal import Decimal
from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import override_settings
from django.urls import reverse
from pypdf import PdfReader

from calibracao.models import ResponsavelCertificado
from calibracao.test_trena_fluxo import TrenaFluxoTests
from calibracao.services.trena_fluxo import solicitar_revisao, aprovar_em_teste, assinar_a1, publicar_assinado
from calibracao.services.trena_emissao import aprovar_oficial, preparar_emissao_oficial, pdf_oficial_integro, pendencias_emissao
from calibracao.services.trena_pdf import gerar_pdf_oficial, numero_pdf
from certificados.services import certificado_publico_da_calibracao
from documentos.tests import criar_certificado_a1_teste
from documentos.services.assinaturas import abrir_pdf_assinado


@override_settings(ROOT_URLCONF="calibracao.trena_test_urls")
class TrenaEmissaoOficialTests(TrenaFluxoTests):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        config = override_settings(MEDIA_ROOT=self.tmp.name, DOCUMENT_LOCAL_ROOT=self.tmp.name + "/docs", DOCUMENT_STORAGE_MODE="local", DOCUMENT_R2_ENABLED=False)
        config.enable()
        self.addCleanup(config.disable)

    def completa(self):
        c = self.criar_calibracao_completa()
        pessoa = ResponsavelCertificado.objects.create(nome="Responsável da emissão", ativo=True)
        c.responsavel_tecnico_ref = c.tecnico_executante_ref = pessoa
        c.local_calibracao = "Laboratório dimensional"
        c.resolucao = Decimal("0.001")
        c.condicoes_ambientais = {"temperatura_inicial": "20.1", "temperatura_final": "20.2"}
        c.modelo_calculo = "comparacao_leituras_padrao"
        c.save()
        uso = c.padroes_utilizados.get()
        uso.identificacao_historica.update(laboratorio_emitente="Laboratório de referência", data_calibracao="2025-01-01", vencimento="2027-01-01", certificado_arquivo="certificado.pdf", descricao="Padrão dimensional")
        uso.save()
        c.pontos.get().fontes_incerteza.update(status_validacao="validada")
        solicitar_revisao(c, usuario=self.user)
        c.refresh_from_db()
        return c

    def aprovar(self, c):
        return aprovar_oficial(c, usuario=self.user, confirmado=True, justificativa="Método, pontos, sinal do erro e orçamento revisados.", probabilidade="aproximadamente 95%", justificativa_incerteza="Orçamento validado e fator k justificado por distribuição normal.")

    def test_pdf_oficial_contem_resultados_corrigidos_e_nao_texto_de_teste(self):
        c = self.completa()
        ponto = c.pontos.get()
        ponto.correcao_padrao = Decimal("0.001")
        ponto.save()
        c = self.aprovar(c)
        pdf = pdf_oficial_integro(c)
        texto = "\n".join(p.extract_text() for p in PdfReader(BytesIO(pdf)).pages)
        for esperado in ("CERTIFICADO DE CALIBRAÇÃO", "Laboratório dimensional", "CERT-FLUXO", "-0,0030", "Probabilidade", "Página 1 de", "Responsável da emissão"):
            self.assertIn(esperado, texto)
        for proibido in ("INTERNO DE TESTE", "RASCUNHO EXPERIMENTAL", "Não constitui certificado"):
            self.assertNotIn(proibido, texto)
        cert = certificado_publico_da_calibracao(c)
        self.assertFalse(cert.publicado)
        self.assertEqual(cert.data_emissao, c.data_emissao)

    def test_fluxo_real_de_assinatura_publicacao_e_repeticao(self):
        c = self.aprovar(self.completa())
        with self.assertRaises(ValidationError):
            publicar_assinado(c, usuario=self.user)
        assinatura = assinar_a1(c, certificado_a1=criar_certificado_a1_teste(), senha="senha-teste", usuario=self.user)
        self.assertTrue(assinatura.integridade_verificada)
        cert = publicar_assinado(c, usuario=self.user)
        self.assertTrue(cert.publicado)
        self.assertTrue(cert.permitir_download_publico)
        self.assertEqual(cert.documento_id, assinatura.documento_assinado_id)
        self.assertEqual(cert.data_emissao, c.data_emissao)
        self.assertEqual(publicar_assinado(c, usuario=self.user).pk, cert.pk)
        with abrir_pdf_assinado(assinatura) as arquivo:
            esperado = arquivo.read()
        resposta = self.client.get(reverse("certificados:download", args=[cert.uuid_publico]))
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(b"".join(resposta.streaming_content), esperado)
        self.assertEqual(c.eventos.filter(acao="publicacao_oficial").count(), 1)
        with self.assertRaises(ValidationError):
            assinar_a1(c, certificado_a1=b"invalid", senha="", usuario=self.user)

    def test_alteracao_de_leitura_bloqueia_assinatura(self):
        c = self.aprovar(self.completa())
        c.pontos.get().leituras.filter(ordem=1).update(valor=9)
        with self.assertRaisesMessage(ValidationError, "dados foram alterados"):
            assinar_a1(c, certificado_a1=b"invalid", senha="", usuario=self.user)

    def test_alteracao_de_pdf_bloqueia_publicacao(self):
        c = self.aprovar(self.completa())
        with c.certificado_pdf.open("wb") as arquivo:
            arquivo.write(b"%PDF adulterado")
        with self.assertRaisesMessage(ValidationError, "PDF foi alterado"):
            publicar_assinado(c, usuario=self.user)

    def test_alteracao_de_fonte_bloqueia_publicacao_apos_assinatura(self):
        c = self.aprovar(self.completa())
        assinar_a1(c, certificado_a1=criar_certificado_a1_teste(), senha="senha-teste", usuario=self.user)
        c.pontos.get().fontes_incerteza.update(justificativa="Alteração posterior")
        with self.assertRaisesMessage(ValidationError, "dados foram alterados"):
            publicar_assinado(c, usuario=self.user)

    def test_erro_de_senha_nao_publica(self):
        c = self.aprovar(self.completa())
        with self.assertRaises(ValidationError):
            assinar_a1(c, certificado_a1=criar_certificado_a1_teste(), senha="errada", usuario=self.user)
        self.assertFalse(certificado_publico_da_calibracao(c).publicado)

    def test_bloqueia_pdf_legado_mesmo_com_booleano_metrologico(self):
        c = self.completa()
        c = aprovar_em_teste(c, usuario=self.user)
        c.validacao_metrologica_aprovada = True
        c.save()
        with self.assertRaisesMessage(ValidationError, "PDF de teste"):
            assinar_a1(c, certificado_a1=b"invalid", senha="", usuario=self.user)

    def test_conversao_preserva_numero_pdf_antigo_e_documento(self):
        c = aprovar_em_teste(self.completa(), usuario=self.user)
        numero, nome = c.certificado_numero, c.certificado_pdf.name
        documento_anterior = certificado_publico_da_calibracao(c).documento
        c = preparar_emissao_oficial(c, usuario=self.user, justificativa="Migrar a emissão legada para o fluxo oficial.")
        self.assertEqual(c.status, "rascunho")
        self.assertTrue(c.certificado_pdf.storage.exists(nome))
        solicitar_revisao(c, usuario=self.user)
        c = self.aprovar(c)
        self.assertEqual(c.certificado_numero, numero)
        self.assertNotEqual(certificado_publico_da_calibracao(c).documento_id, documento_anterior.pk)
        documento_anterior.refresh_from_db()

    def test_exige_permissao_tecnica_e_confirmacao(self):
        c = self.completa()
        usuario = get_user_model().objects.create_user(username="sem_aprovacao", is_staff=True)
        with self.assertRaises(PermissionDenied):
            aprovar_oficial(c, usuario=usuario, justificativa="revisado")
        with self.assertRaises(ValidationError):
            aprovar_oficial(c, usuario=self.user, justificativa="revisado")

    def test_bloqueia_orcamento_incompleto_e_responsavel_ausente(self):
        c = self.completa()
        c.responsavel_tecnico_ref = None
        c.save()
        c.pontos.get().fontes_incerteza.update(status_validacao="pendente")
        pendencias = " ".join(pendencias_emissao(c))
        self.assertIn("responsável técnico", pendencias)
        self.assertIn("valide tecnicamente", pendencias)
        with self.assertRaises(ValidationError):
            self.aprovar(c)

    def test_http_mostra_etapas_e_pdf_identico_antes_e_depois_da_assinatura(self):
        c = self.aprovar(self.completa())
        self.client.force_login(self.user)
        base = f"/admin/calibracao/calibracaotrena/{c.pk}/"
        self.assertContains(self.client.get(base + "emissao-oficial/"), "Assinar certificado oficial com A1")
        exibido = b"".join(self.client.get(base + "pdf-oficial/").streaming_content)
        baixado = b"".join(self.client.get(base + "pdf-oficial/?download=1").streaming_content)
        self.assertEqual(exibido, baixado)
        self.assertEqual(b"".join(self.client.get(base + "previa/").streaming_content), baixado)
        assinatura = assinar_a1(c, certificado_a1=criar_certificado_a1_teste(), senha="senha-teste", usuario=self.user)
        with abrir_pdf_assinado(assinatura) as arquivo:
            assinado = arquivo.read()
        self.assertEqual(b"".join(self.client.get(base + "pdf-oficial/").streaming_content), assinado)
        self.assertContains(self.client.get(base + "emissao-oficial/"), "Publicar certificado assinado")
        self.assertEqual(self.client.post(base + "change/", {}).status_code, 403)

    def test_precisao_grandes_incertezas(self):
        self.assertEqual(numero_pdf(Decimal("1234"), -2), "1200")
