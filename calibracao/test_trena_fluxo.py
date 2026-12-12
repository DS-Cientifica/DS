from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.exceptions import ValidationError
from django.test import TestCase

from clientes.models import Cliente
from calibracao.models import Instrumento, Padrao
from calibracao.trena_models import CalibracaoTrena, TrenaPonto, TrenaLeitura, TrenaPadrao, TrenaIncertezaFonte, TrenaCorrelacao, TrenaEvento
from qualidade.models import Documento


class TrenaFluxoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_superuser(username="fluxo_trena", password="test-password")
        cliente = Cliente.objects.create(razao_social="Cliente fluxo", nome_empresa="Teste", cnpj="00000000000000", cnpj_provisorio=True)
        cls.instrumento = Instrumento.objects.create(codigo="TRENA-FLUXO", descricao="Trena de fluxo", cliente=cliente)

    def criar_calibracao_completa(self):
        procedimento = Documento.objects.create(titulo="Método de trena de teste", tipo="metodo", status="vigente", arquivo=ContentFile(b"pdf", name="metodo.pdf"))
        calibracao = CalibracaoTrena.objects.create(instrumento=self.instrumento, data_calibracao=date(2026, 1, 1), tipo="fita_analogica", unidade="m", capacidade=5, faixa_inicial=0, faixa_final=5, procedimento=procedimento, modelo_calculo="indicacao_referencia")
        padrao = Padrao.objects.create(codigo="PAD-FLUXO", descricao="Padrão de teste", numero_certificado="CERT-FLUXO", data_calibracao=date(2025, 1, 1), vencimento=date(2027, 1, 1))
        uso = TrenaPadrao.objects.create(calibracao=calibracao, padrao=padrao, funcao="referência", identificacao_historica={"codigo": "PAD-FLUXO", "numero_certificado": "CERT-FLUXO", "validacao_tecnica": "validada"})
        ponto = TrenaPonto.objects.create(calibracao=calibracao, ordem=1, nominal=1, referencia=Decimal("1.000"), fator_abrangencia=Decimal("2"))
        TrenaLeitura.objects.create(ponto=ponto, ordem=1, valor=Decimal("1.001"))
        TrenaLeitura.objects.create(ponto=ponto, ordem=2, valor=Decimal("1.002"))
        TrenaLeitura.objects.create(ponto=ponto, ordem=3, valor=Decimal("1.003"))
        a = TrenaIncertezaFonte.objects.create(ponto=ponto, fonte="repetitividade", tipo="A", unidade_entrada="m", distribuicao="normal", valor_entrada=Decimal("0.001"), divisor=1, sensibilidade=1, graus_liberdade=10, justificativa="Série de leituras")
        b = TrenaIncertezaFonte.objects.create(ponto=ponto, fonte="padrão", tipo="B", unidade_entrada="m", distribuicao="normal", valor_entrada=Decimal("0.001"), divisor=1, sensibilidade=1, justificativa="Certificado do padrão")
        TrenaCorrelacao.objects.create(ponto=ponto, fonte_a=a, fonte_b=b, coeficiente=0, justificativa="Fontes independentes")
        return calibracao

    def test_transicao_revisao_registra_evento(self):
        from calibracao.services.trena_fluxo import solicitar_revisao
        calibracao = CalibracaoTrena.objects.create(instrumento=self.instrumento, data_calibracao=date(2026, 1, 1), tipo="laser", unidade="m", capacidade=5, faixa_inicial=0, faixa_final=5)
        solicitar_revisao(calibracao, usuario=self.user)
        calibracao.refresh_from_db()
        self.assertEqual(calibracao.status, CalibracaoTrena.Status.EM_REVISAO)
        self.assertEqual(TrenaEvento.objects.get(calibracao=calibracao).acao, "solicitacao_revisao")

    def test_aprovacao_gera_numero_pdf_e_historico_sem_publicar(self):
        from calibracao.services.trena_fluxo import solicitar_revisao, aprovar_em_teste
        calibracao = self.criar_calibracao_completa()
        solicitar_revisao(calibracao, usuario=self.user)
        aprovar_em_teste(calibracao, usuario=self.user)
        calibracao.refresh_from_db()
        self.assertEqual(calibracao.status, CalibracaoTrena.Status.APROVADA)
        self.assertRegex(calibracao.certificado_numero, r"^[A-Z0-9]{6}$")
        self.assertTrue(calibracao.certificado_pdf.name)
        with calibracao.certificado_pdf.open("rb") as arquivo:
            self.assertTrue(arquivo.read(4) == b"%PDF")
        self.assertEqual(calibracao.eventos.filter(acao="aprovacao_teste").count(), 1)
        from certificados.models import CertificadoCalibracao
        certificado = CertificadoCalibracao.objects.get(calibracao_object_id=str(calibracao.pk))
        self.assertFalse(certificado.publicado)
        self.assertEqual(certificado.status, CertificadoCalibracao.Status.RASCUNHO)
        self.assertEqual(certificado.padroes_utilizados.count(), 1)

    def test_aprovacao_bloqueia_pendencias(self):
        from calibracao.services.trena_fluxo import solicitar_revisao, aprovar_em_teste
        calibracao = CalibracaoTrena.objects.create(instrumento=self.instrumento, data_calibracao=date(2026, 1, 1), tipo="laser", unidade="m", capacidade=5, faixa_inicial=0, faixa_final=5)
        solicitar_revisao(calibracao, usuario=self.user)
        with self.assertRaises(ValidationError):
            aprovar_em_teste(calibracao, usuario=self.user)

    def test_publicacao_bloqueia_sem_assinatura(self):
        from calibracao.services.trena_fluxo import solicitar_revisao, aprovar_em_teste, publicar_assinado
        calibracao = self.criar_calibracao_completa()
        solicitar_revisao(calibracao, usuario=self.user)
        aprovar_em_teste(calibracao, usuario=self.user)
        with self.assertRaises(ValidationError):
            publicar_assinado(calibracao, usuario=self.user)
