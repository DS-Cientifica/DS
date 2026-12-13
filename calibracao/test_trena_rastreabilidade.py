from datetime import date
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.test import Client, TestCase, override_settings

from clientes.models import Cliente
from calibracao.models import Instrumento, Padrao
from calibracao.trena_models import CalibracaoTrena
from calibracao.services.trena_padroes import registrar_padrao, revisar_rastreabilidade
from calibracao.services.trena_pendencias import pendencias_rascunho


@override_settings(ROOT_URLCONF="calibracao.trena_test_urls")
class TrenaRastreabilidadeTests(TestCase):
    def setUp(self):
        self.media = TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        self.override = override_settings(MEDIA_ROOT=self.media.name)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.user = get_user_model().objects.create_superuser(username="revisor", password="test")
        self.staff = get_user_model().objects.create_user(username="restrito", is_staff=True)
        cliente = Cliente.objects.create(razao_social="Teste", nome_empresa="Teste", cnpj="00000000000000", cnpj_provisorio=True)
        instrumento = Instrumento.objects.create(codigo="TR-REV", descricao="Trena", cliente=cliente)
        self.cal = CalibracaoTrena.objects.create(instrumento=instrumento, data_calibracao=date(2026, 12, 11), tipo="fita_analogica", unidade="mm", capacidade=10000, faixa_inicial=0, faixa_final=10000, status="em_revisao")
        self.padrao = Padrao.objects.create(codigo="DSP-REV", descricao="Referência", numero_certificado="CERT-REV", laboratorio_emitente="Laboratório", data_calibracao=date(2026, 1, 1), vencimento=date(2027, 1, 1))
        self.padrao.certificado.save("certificado.pdf", ContentFile(b"%PDF-test"))
        self.uso = registrar_padrao(self.cal.pk, self.padrao.pk, "referência")
        self.url = f"/admin/calibracao/calibracaotrena/{self.cal.pk}/revisar-padroes/"
        self.data = {"padrao_utilizado": self.uso.pk, "justificativa": "Certificado CERT-REV conferido; faixa e incerteza adequadas à função.", "confirmado": "on"}

    def revisar(self, **kwargs):
        dados = {"usuario": self.user, "justificativa": self.data["justificativa"], "confirmado": True}
        dados.update(kwargs)
        return revisar_rastreabilidade(self.cal.pk, self.uso.pk, **dados)

    def test_revisao_preserva_snapshot_registra_auditoria_e_remove_apenas_pendencia_do_padrao(self):
        anterior = dict(self.uso.identificacao_historica)
        self.revisar()
        self.uso.refresh_from_db()
        for chave, valor in anterior.items():
            if chave != "validacao_tecnica":
                self.assertEqual(self.uso.identificacao_historica[chave], valor)
        self.assertEqual(self.uso.identificacao_historica["revisado_por"], "revisor")
        self.assertEqual(self.uso.identificacao_historica["validacao_tecnica"], "validada")
        self.assertFalse(any("rastreabilidade pendente" in p for p in pendencias_rascunho(self.cal)))
        self.assertTrue(pendencias_rascunho(self.cal))
        evento = self.cal.eventos.get(acao="revisao_rastreabilidade")
        self.assertEqual(evento.usuario, self.user)
        self.assertIn("CERT-REV", evento.justificativa)
        self.cal.refresh_from_db()
        self.assertEqual(self.cal.status, "em_revisao")
        self.assertFalse(self.cal.certificado_pdf)

    def test_repeticao_nao_sobrescreve_revisao(self):
        self.revisar()
        self.revisar(justificativa="Outra justificativa")
        self.assertEqual(self.cal.eventos.count(), 1)
        self.uso.refresh_from_db()
        self.assertEqual(self.uso.identificacao_historica["justificativa_revisao"], self.data["justificativa"])

    def test_exige_permissao(self):
        with self.assertRaises(PermissionDenied):
            self.revisar(usuario=self.staff)

    def test_exige_confirmacao_e_justificativa(self):
        for dados in ({"confirmado": False}, {"justificativa": "  "}):
            with self.subTest(dados=dados), self.assertRaises(ValidationError):
                self.revisar(**dados)
        self.assertFalse(self.cal.eventos.exists())

    def test_bloqueia_snapshot_incompleto_ou_fora_da_data(self):
        original = dict(self.uso.identificacao_historica)
        for chave, valor in (("numero_certificado", ""), ("laboratorio_emitente", ""), ("certificado_arquivo", ""), ("data_calibracao", "2026-12-12"), ("vencimento", "2026-12-10"), ("data_calibracao", "invalida")):
            self.uso.identificacao_historica = {**original, chave: valor}
            self.uso.save()
            with self.subTest(chave=chave, valor=valor), self.assertRaises(ValidationError):
                self.revisar()
        self.assertFalse(self.cal.eventos.exists())

    def test_bloqueia_padrao_suspenso(self):
        self.padrao.status = "suspenso"
        self.padrao.save()
        with self.assertRaises(ValidationError):
            self.revisar()

    def test_bloqueia_revisao_apos_aprovacao(self):
        self.cal.status = "aprovada"
        self.cal.save()
        with self.assertRaises(ValidationError):
            self.revisar()

    def test_get_mostra_certificado_sem_alterar_dados_e_post_registra(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertContains(response, "CERT-REV")
        self.assertContains(response, "Registrar revisão do padrão")
        self.assertFalse(self.cal.eventos.exists())
        self.assertEqual(self.client.post(self.url, self.data).status_code, 302)
        self.assertEqual(self.cal.eventos.count(), 1)

    def test_post_incompleto_mantem_pendencia(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {"padrao_utilizado": self.uso.pk})
        self.assertEqual(response.status_code, 200)
        self.uso.refresh_from_db()
        self.assertEqual(self.uso.identificacao_historica["validacao_tecnica"], "pendente")

    def test_http_exige_permissao_e_csrf(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, self.data).status_code, 403)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        self.assertEqual(csrf_client.post(self.url, self.data).status_code, 403)

    def test_certificado_historico_exige_permissao_e_vinculo(self):
        url = f"/admin/calibracao/calibracaotrena/{self.cal.pk}/padrao/{self.uso.pk}/certificado/"
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.user)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-test")
        self.assertEqual(self.client.get(url.replace(f"/padrao/{self.uso.pk}/", "/padrao/999999/")).status_code, 404)

    def test_recusa_padrao_de_outra_calibracao(self):
        outra = CalibracaoTrena.objects.create(instrumento=self.cal.instrumento, data_calibracao=self.cal.data_calibracao, tipo="fita_analogica", unidade="mm", capacidade=10000, faixa_inicial=0, faixa_final=10000)
        uso = registrar_padrao(outra.pk, self.padrao.pk, "referência")
        self.client.force_login(self.user)
        response = self.client.post(self.url, {**self.data, "padrao_utilizado": uso.pk})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.cal.eventos.exists())
