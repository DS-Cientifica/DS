from datetime import date
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from clientes.models import Cliente
from calibracao.models import Instrumento, Padrao
from calibracao.trena_models import CalibracaoTrena, TrenaPonto, TrenaLeitura, TrenaPadrao


class TrenaPersistenciaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cliente = Cliente.objects.create(razao_social="Cliente fictício", nome_empresa="Teste", cnpj="00000000000000", cnpj_provisorio=True)
        cls.instrumento = Instrumento.objects.create(codigo="TRENA-TESTE", descricao="Trena fictícia", cliente=cliente)
        cls.calibracao = CalibracaoTrena.objects.create(instrumento=cls.instrumento, data_calibracao=date(2026, 1, 1), tipo="fita_analogica", unidade="m", capacidade=5, faixa_inicial=0, faixa_final=5)

    def test_persistencia_de_pontos_e_leituras(self):
        ponto = TrenaPonto.objects.create(calibracao=self.calibracao, ordem=1, nominal=Decimal("1"), referencia=Decimal("1.001"))
        TrenaLeitura.objects.create(ponto=ponto, ordem=1, valor=Decimal("1.002"))
        self.assertEqual(TrenaPonto.objects.get(pk=ponto.pk).leituras.get().valor, Decimal("1.002"))

    def test_limites_e_duplicidade(self):
        ponto = TrenaPonto(calibracao=self.calibracao, ordem=1, nominal=6)
        with self.assertRaises(ValidationError):
            ponto.full_clean()
        TrenaPonto.objects.create(calibracao=self.calibracao, ordem=1, nominal=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            TrenaPonto.objects.create(calibracao=self.calibracao, ordem=1, nominal=2)

    def test_padrao_vencido(self):
        padrao = Padrao.objects.create(codigo="DSP-TESTE", descricao="Padrão fictício", vencimento=date(2025, 1, 1))
        with self.assertRaises(ValidationError):
            TrenaPadrao(calibracao=self.calibracao, padrao=padrao, funcao="referência").full_clean()

    def test_orcamento_e_correlacoes(self):
        from calibracao.trena_models import TrenaIncertezaFonte, TrenaCorrelacao
        ponto = TrenaPonto.objects.create(calibracao=self.calibracao, ordem=1, nominal=1)
        outro = TrenaPonto.objects.create(calibracao=self.calibracao, ordem=2, nominal=2)
        def fonte(p, nome):
            return TrenaIncertezaFonte.objects.create(ponto=p, fonte=nome, tipo="B", unidade_entrada="mm", distribuicao="normal", valor_entrada=2, divisor=2, sensibilidade=3, justificativa="teste")
        a, b, c = fonte(ponto, "A"), fonte(ponto, "B"), fonte(outro, "C")
        self.assertEqual(a.contribuicao, Decimal("3"))
        TrenaCorrelacao(ponto=ponto, fonte_a=a, fonte_b=b, coeficiente=Decimal("0.5"), justificativa="teste").full_clean()
        with self.assertRaises(ValidationError):
            TrenaCorrelacao(ponto=ponto, fonte_a=a, fonte_b=c, coeficiente=0, justificativa="teste").full_clean()
        a.divisor = 0
        with self.assertRaises(ValidationError):
            a.full_clean()

    def test_calculo_orcamento_requer_todos_os_pares(self):
        from calibracao.trena_models import TrenaIncertezaFonte, TrenaCorrelacao
        from calibracao.services.trena_calculation import calcular_orcamento_ponto
        ponto = TrenaPonto.objects.create(calibracao=self.calibracao, ordem=1, nominal=1)
        def fonte(nome, valor):
            return TrenaIncertezaFonte.objects.create(ponto=ponto, fonte=nome, tipo="B", unidade_entrada="mm", distribuicao="normal", valor_entrada=valor, divisor=1, sensibilidade=1, justificativa="teste")
        a, b = fonte("A", 3), fonte("B", 4)
        with self.assertRaises(ValueError):
            calcular_orcamento_ponto(ponto, 2)
        TrenaCorrelacao.objects.create(ponto=ponto, fonte_a=a, fonte_b=b, coeficiente=0, justificativa="independência avaliada")
        resultado = calcular_orcamento_ponto(ponto, 2)
        self.assertEqual(resultado["combinada"], Decimal(5))
        self.assertEqual(resultado["expandida"], Decimal(10))

    def test_snapshot_de_padrao_preserva_dados_do_cadastro(self):
        from calibracao.services.trena_padroes import registrar_padrao
        p = Padrao.objects.create(codigo="DSP-SNAP", descricao="Padrão original", vencimento=date(2027, 1, 1), data_calibracao=date(2025, 1, 1), numero_certificado="CERT-TESTE")
        uso = registrar_padrao(self.calibracao.pk, p.pk, "referência")
        p.descricao = "Alteração posterior"
        p.numero_certificado = "CERT-NOVO"
        p.save()
        uso.refresh_from_db()
        self.assertEqual(uso.identificacao_historica["descricao"], "Padrão original")
        self.assertEqual(uso.identificacao_historica["numero_certificado"], "CERT-TESTE")
        self.assertEqual(uso.identificacao_historica["validacao_tecnica"], "pendente")

    def test_snapshot_rejeita_certificado_posterior(self):
        from calibracao.services.trena_padroes import registrar_padrao
        p = Padrao.objects.create(codigo="DSP-POST", descricao="Padrão", vencimento=date(2028, 1, 1), data_calibracao=date(2027, 1, 1))
        with self.assertRaises(ValidationError):
            registrar_padrao(self.calibracao.pk, p.pk, "referência")
        self.assertFalse(TrenaPadrao.objects.filter(padrao=p).exists())

    def test_rascunho_pontos_idempotentes_e_leituras(self):
        from calibracao.services.trena_rascunho import adicionar_pontos_sugeridos, adicionar_leitura, calcular_ponto_indicacao
        pontos = adicionar_pontos_sugeridos(self.calibracao.pk)
        self.assertEqual(len(pontos), 5)
        self.assertEqual(adicionar_pontos_sugeridos(self.calibracao.pk), [])
        ponto = pontos[0]
        ponto.referencia = Decimal("1")
        ponto.save()
        with self.assertRaises(ValidationError):
            adicionar_leitura(ponto.pk, "")
        adicionar_leitura(ponto.pk, Decimal("1.01"))
        adicionar_leitura(ponto.pk, Decimal("1.03"))
        with self.assertRaises(ValidationError):
            calcular_ponto_indicacao(ponto)
        self.calibracao.modelo_calculo = "indicacao_referencia"
        self.calibracao.save(update_fields=["modelo_calculo"])
        ponto.calibracao = self.calibracao
        resumo = calcular_ponto_indicacao(ponto)
        self.assertEqual(resumo["media"], Decimal("1.02"))
        self.assertEqual(resumo["erro"], Decimal("0.02"))
        self.assertEqual(ponto.leituras.count(), 2)

    def test_formulario_pontos_rejeita_fora_da_faixa_e_duplicados(self):
        from django.forms import inlineformset_factory
        from calibracao.trena_admin import PontosFormSet
        formset_class = inlineformset_factory(CalibracaoTrena, TrenaPonto, formset=PontosFormSet, fields=("ordem", "nominal", "referencia", "observacoes"), extra=0, can_delete=False)
        data = {"pontos-TOTAL_FORMS": "2", "pontos-INITIAL_FORMS": "0", "pontos-MIN_NUM_FORMS": "0", "pontos-MAX_NUM_FORMS": "1000", "pontos-0-ordem": "1", "pontos-0-nominal": "6", "pontos-1-ordem": "2", "pontos-1-nominal": "6"}
        formset = formset_class(data=data, instance=self.calibracao, prefix="pontos")
        self.assertFalse(formset.is_valid())
        self.assertIn("nominal", formset.forms[0].errors)

    def test_admin_experimental_sem_exclusao(self):
        from django.contrib.admin import AdminSite
        from django.test import RequestFactory
        from calibracao.trena_admin import TrenaAdmin
        admin = TrenaAdmin(CalibracaoTrena, AdminSite())
        self.assertFalse(admin.has_delete_permission(RequestFactory().get("/"), self.calibracao))

    def test_acao_admin_respeita_permissao_de_incluir_ponto(self):
        from unittest.mock import Mock
        from django.contrib.admin import AdminSite
        from django.test import RequestFactory
        from calibracao.trena_admin import TrenaAdmin
        request = RequestFactory().post("/")
        request.user = Mock()
        request.user.has_perm.return_value = False
        admin = TrenaAdmin(CalibracaoTrena, AdminSite())
        admin.message_user = Mock()
        admin.gerar_pontos_sugeridos(request, CalibracaoTrena.objects.filter(pk=self.calibracao.pk))
        self.assertEqual(self.calibracao.pontos.count(), 0)
        request.user.has_perm.return_value = True
        admin.gerar_pontos_sugeridos(request, CalibracaoTrena.objects.filter(pk=self.calibracao.pk))
        self.assertEqual(self.calibracao.pontos.count(), 5)
        admin.gerar_pontos_sugeridos(request, CalibracaoTrena.objects.filter(pk=self.calibracao.pk))
        self.assertEqual(self.calibracao.pontos.count(), 5)

    def test_mudanca_de_unidade_e_faixa_com_pontos_rejeitada_apos_revisao(self):
        TrenaPonto.objects.create(calibracao=self.calibracao, ordem=1, nominal=4)
        self.calibracao.status = CalibracaoTrena.Status.EM_REVISAO
        self.calibracao.unidade = "cm"
        with self.assertRaises(ValidationError) as ctx:
            self.calibracao.full_clean()
        self.assertIn("unidade", ctx.exception.message_dict)
        self.calibracao.unidade = "m"
        self.calibracao.faixa_final = Decimal("3")
        with self.assertRaises(ValidationError) as ctx:
            self.calibracao.full_clean()
        self.assertIn("faixa_final", ctx.exception.message_dict)

    def test_rascunho_permite_corrigir_unidade_tipo_e_modelo_com_pontos(self):
        TrenaPonto.objects.create(calibracao=self.calibracao, ordem=1, nominal=4)
        self.calibracao.unidade = "mm"
        self.calibracao.tipo = "fita_digital"
        self.calibracao.modelo_calculo = "indicacao_referencia"
        self.calibracao.full_clean()

    def test_modelo_pode_ser_definido_no_rascunho_apos_criar_pontos(self):
        TrenaPonto.objects.create(calibracao=self.calibracao, ordem=1, nominal=1)
        self.calibracao.modelo_calculo = "indicacao_referencia"
        self.calibracao.full_clean()

    def test_ponto_com_leitura_nao_pode_ser_redefinido(self):
        ponto = TrenaPonto.objects.create(calibracao=self.calibracao, ordem=1, nominal=1, referencia=Decimal("1.001"))
        TrenaLeitura.objects.create(ponto=ponto, ordem=1, valor=Decimal("1.002"))
        ponto.nominal = 2
        ponto.referencia = Decimal("2.001")
        with self.assertRaises(ValidationError) as ctx:
            ponto.full_clean()
        self.assertIn("nominal", ctx.exception.message_dict)
        self.assertIn("referencia", ctx.exception.message_dict)
        ponto.refresh_from_db()
        self.assertEqual(ponto.nominal, Decimal("1"))

    def test_pendencias_identificam_dados_faltantes_sem_aprovar(self):
        from calibracao.services.trena_pendencias import pendencias_rascunho
        itens = pendencias_rascunho(self.calibracao)
        self.assertTrue(any("procedimento" in item.lower() for item in itens))
        self.assertTrue(any("padrões" in item.lower() for item in itens))
        self.assertTrue(any("pontos" in item.lower() for item in itens))
        ponto = TrenaPonto.objects.create(calibracao=self.calibracao, ordem=1, nominal=1)
        itens = pendencias_rascunho(self.calibracao)
        self.assertTrue(any("referência" in item.lower() for item in itens))
        self.assertTrue(any("leituras" in item.lower() for item in itens))
        self.assertTrue(any("abrangência" in item.lower() for item in itens))

    def test_pendencias_exigem_tres_leituras_repetidas(self):
        from calibracao.services.trena_pendencias import pendencias_rascunho
        ponto = TrenaPonto.objects.create(
            calibracao=self.calibracao,
            ordem=1,
            nominal=Decimal("1"),
            referencia=Decimal("1"),
            fator_abrangencia=Decimal("2"),
        )
        TrenaLeitura.objects.create(ponto=ponto, ordem=1, valor=Decimal("1"))
        TrenaLeitura.objects.create(ponto=ponto, ordem=2, valor=Decimal("1"))
        itens = pendencias_rascunho(self.calibracao)
        self.assertTrue(any("três leituras" in item for item in itens))

    def test_padrao_registrado_exige_revisao_de_rastreabilidade(self):
        from calibracao.services.trena_padroes import registrar_padrao
        from calibracao.services.trena_pendencias import pendencias_rascunho
        p = Padrao.objects.create(codigo="DSP-REVISAO", descricao="Padrão", vencimento=date(2027, 1, 1), data_calibracao=date(2025, 1, 1), numero_certificado="C-TESTE")
        registrar_padrao(self.calibracao.pk, p.pk, "referência")
        self.assertTrue(any("revisão de rastreabilidade pendente" in item for item in pendencias_rascunho(self.calibracao)))
