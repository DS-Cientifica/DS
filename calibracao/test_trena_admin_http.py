from django.contrib.auth import get_user_model
from decimal import Decimal
from datetime import date
from django.test import TestCase, override_settings
from clientes.models import Cliente
from calibracao.models import Instrumento
from calibracao.trena_models import CalibracaoTrena


@override_settings(ROOT_URLCONF="calibracao.trena_test_urls")
class TrenaAdminHttpTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_user = get_user_model().objects.create_superuser(username="admin_trena_teste", password="temporary-test-password")
        cls.staff_user = get_user_model().objects.create_user(username="sem_permissao_trena", password="temporary-test-password", is_staff=True)
        cliente = Cliente.objects.create(razao_social="Cliente de teste", nome_empresa="Teste", cnpj="00000000000000", cnpj_provisorio=True)
        cls.instrumento = Instrumento.objects.create(codigo="TRENA-HTTP", descricao="Trena fictícia", cliente=cliente)

    def test_admin_mostra_formulario_e_salva_ponto(self):
        self.client.force_login(self.admin_user)
        url = "/admin/calibracao/calibracaotrena/add/"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Capacidade")
        data = {"instrumento": str(self.instrumento.pk), "data_calibracao": "2026-01-01", "tipo": "fita_analogica", "unidade": "m", "capacidade": "5", "faixa_inicial": "0", "faixa_final": "5", "condicoes_ambientais": "{}", "inspecao": "{}", "padroes_utilizados-TOTAL_FORMS": "0", "padroes_utilizados-INITIAL_FORMS": "0", "pontos-TOTAL_FORMS": "1", "pontos-INITIAL_FORMS": "0", "pontos-MIN_NUM_FORMS": "0", "pontos-MAX_NUM_FORMS": "1000", "pontos-0-ordem": "1", "pontos-0-nominal": "1", "pontos-0-referencia": "1", "_save": "Salvar"}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, getattr(response, "context_data", None))
        obj = CalibracaoTrena.objects.get(instrumento=self.instrumento)
        self.assertEqual(obj.criado_por, self.admin_user)
        self.assertEqual(obj.pontos.count(), 1)

    def test_planilha_do_ponto_salva_leituras_repetidas(self):
        from calibracao.trena_models import TrenaLeitura
        self.client.force_login(self.admin_user)
        url = "/admin/calibracao/calibracaotrena/add/"
        data = {"instrumento": str(self.instrumento.pk), "data_calibracao": "2026-01-01", "tipo": "fita_analogica", "unidade": "m", "capacidade": "5", "faixa_inicial": "0", "faixa_final": "5", "padroes_utilizados-TOTAL_FORMS": "0", "padroes_utilizados-INITIAL_FORMS": "0", "pontos-TOTAL_FORMS": "1", "pontos-INITIAL_FORMS": "0", "pontos-MIN_NUM_FORMS": "0", "pontos-MAX_NUM_FORMS": "1000", "pontos-0-ordem": "1", "pontos-0-nominal": "1", "pontos-0-referencia": "1", "pontos-0-fator_abrangencia": "2", "pontos-0-leituras_medidas": "1,000; 1,001; 0,999", "_save": "Salvar"}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, getattr(response, "context_data", None))
        ponto = CalibracaoTrena.objects.get(instrumento=self.instrumento).pontos.get()
        self.assertEqual(list(TrenaLeitura.objects.filter(ponto=ponto).values_list("valor", flat=True)), [Decimal("1.000"), Decimal("1.001"), Decimal("0.999")])

    def test_planilha_do_ponto_salva_tres_campos_com_virgula_decimal(self):
        from calibracao.trena_models import TrenaLeitura
        self.client.force_login(self.admin_user)
        url = "/admin/calibracao/calibracaotrena/add/"
        data = {"instrumento": str(self.instrumento.pk), "data_calibracao": "2026-01-01", "tipo": "fita_analogica", "unidade": "m", "capacidade": "5", "faixa_inicial": "0", "faixa_final": "5", "padroes_utilizados-TOTAL_FORMS": "0", "padroes_utilizados-INITIAL_FORMS": "0", "pontos-TOTAL_FORMS": "1", "pontos-INITIAL_FORMS": "0", "pontos-MIN_NUM_FORMS": "0", "pontos-MAX_NUM_FORMS": "1000", "pontos-0-ordem": "1", "pontos-0-nominal": "1", "pontos-0-referencia": "1", "pontos-0-fator_abrangencia": "2", "pontos-0-leitura_1": "1,000", "pontos-0-leitura_2": "1,001", "pontos-0-leitura_3": "0,999", "_save": "Salvar"}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, getattr(response, "context_data", None))
        ponto = CalibracaoTrena.objects.filter(instrumento=self.instrumento).latest("pk").pontos.get()
        self.assertEqual(list(TrenaLeitura.objects.filter(ponto=ponto).values_list("valor", flat=True)), [Decimal("1.000"), Decimal("1.001"), Decimal("0.999")])

    def test_planilha_associa_padrao_com_snapshot(self):
        from datetime import date
        from calibracao.models import Padrao
        from calibracao.trena_models import TrenaPadrao
        self.client.force_login(self.admin_user)
        padrao = Padrao.objects.create(codigo="DSP-INLINE", descricao="Padrão inline", numero_certificado="CERT-INLINE", data_calibracao=date(2025, 1, 1), vencimento=date(2027, 1, 1))
        url = "/admin/calibracao/calibracaotrena/add/"
        data = {"instrumento": str(self.instrumento.pk), "data_calibracao": "2026-01-01", "tipo": "laser", "unidade": "m", "capacidade": "5", "faixa_inicial": "0", "faixa_final": "5", "padroes_utilizados-TOTAL_FORMS": "1", "padroes_utilizados-INITIAL_FORMS": "0", "padroes_utilizados-0-padrao": str(padrao.pk), "padroes_utilizados-0-funcao": "referência", "pontos-TOTAL_FORMS": "0", "pontos-INITIAL_FORMS": "0", "_save": "Salvar"}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, getattr(response, "context_data", None))
        registro = TrenaPadrao.objects.get(padrao=padrao)
        self.assertEqual(registro.identificacao_historica["numero_certificado"], "CERT-INLINE")

    def test_planilha_cria_fonte_tipo_b_do_padrao_com_u_e_k(self):
        from calibracao.models import Padrao
        from calibracao.trena_models import TrenaIncertezaFonte

        self.client.force_login(self.admin_user)
        padrao = Padrao.objects.create(
            codigo="DSP-U-K",
            descricao="Padrão com incerteza",
            numero_certificado="CERT-U-K",
            data_calibracao=date(2025, 1, 1),
            vencimento=date(2027, 1, 1),
            unidade="m",
            incerteza="0.004",
            fator_k="2",
        )
        url = "/admin/calibracao/calibracaotrena/add/"
        data = {
            "instrumento": str(self.instrumento.pk), "data_calibracao": "2026-01-01",
            "tipo": "fita_analogica", "unidade": "m", "capacidade": "5",
            "faixa_inicial": "0", "faixa_final": "5",
            "padroes_utilizados-TOTAL_FORMS": "1", "padroes_utilizados-INITIAL_FORMS": "0",
            "padroes_utilizados-0-padrao": str(padrao.pk), "padroes_utilizados-0-funcao": "referência",
            "pontos-TOTAL_FORMS": "1", "pontos-INITIAL_FORMS": "0",
            "pontos-0-ordem": "1", "pontos-0-nominal": "1", "pontos-0-referencia": "1",
            "pontos-0-incerteza_padrao_expandida": "0,004", "pontos-0-fator_k_padrao": "2",
            "pontos-0-leitura_1": "1", "pontos-0-leitura_2": "1", "pontos-0-leitura_3": "1",
            "_save": "Salvar",
        }
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, getattr(response, "context_data", None))
        fonte = TrenaIncertezaFonte.objects.get(fonte="Padrão de referência (automático)")
        self.assertEqual(fonte.valor_entrada, Decimal("0.004"))
        self.assertEqual(fonte.divisor, Decimal("2"))
        self.assertEqual(fonte.tipo, "B")

    def test_faixa_do_padrao_preenche_u_automaticamente_e_usa_pior_caso_na_lacuna(self):
        from calibracao.models import Padrao, PadraoFaixaIncerteza
        from calibracao.trena_models import TrenaPonto

        calibracao = CalibracaoTrena.objects.create(
            instrumento=self.instrumento, data_calibracao=date(2026, 1, 1),
            tipo="fita_analogica", unidade="mm", capacidade=60000,
            faixa_inicial=0, faixa_final=60000,
        )
        padrao = Padrao.objects.create(
            codigo="DSP-FAIXAS", descricao="Padrão por faixas",
            numero_certificado="CERT-FAIXAS", data_calibracao=date(2025, 1, 1),
            vencimento=date(2027, 1, 1), unidade="mm",
        )
        PadraoFaixaIncerteza.objects.create(padrao=padrao, faixa_inicial=0, faixa_final=3000, incerteza_expandida="0.18", fator_k=2, unidade="mm")
        PadraoFaixaIncerteza.objects.create(padrao=padrao, faixa_inicial=3500, faixa_final=60000, incerteza_expandida="0.30", fator_k=2, unidade="mm")
        from calibracao.services.trena_padroes import registrar_padrao, selecionar_incerteza_padrao
        registrar_padrao(calibracao.pk, padrao.pk, "referência")
        ponto = TrenaPonto.objects.create(calibracao=calibracao, ordem=1, nominal=3200, referencia=3200)
        selecao = selecionar_incerteza_padrao(ponto)
        self.assertEqual(selecao["incerteza"], Decimal("0.30"))
        self.assertEqual(selecao["criterio"], "pior_caso_conservador")
        ponto.nominal = 70000
        self.assertEqual(selecionar_incerteza_padrao(ponto)["criterio"], "fora_faixa")

    def test_rascunho_antigo_usa_u_e_k_do_snapshot_sem_faixas(self):
        from calibracao.models import Padrao
        from calibracao.trena_models import TrenaPonto, TrenaPadrao
        from calibracao.services.trena_padroes import selecionar_incerteza_padrao

        calibracao = CalibracaoTrena.objects.create(
            instrumento=self.instrumento, data_calibracao=date(2026, 1, 1),
            tipo="fita_analogica", unidade="mm", capacidade=60000,
            faixa_inicial=0, faixa_final=60000,
        )
        padrao = Padrao.objects.create(
            codigo="DSP-SNAPSHOT", descricao="Padrão histórico",
            vencimento=date(2027, 1, 1),
        )
        TrenaPadrao.objects.create(
            calibracao=calibracao, padrao=padrao, funcao="referência",
            identificacao_historica={"incerteza": "0.015", "fator_k": "2.000"},
        )
        ponto = TrenaPonto.objects.create(calibracao=calibracao, ordem=1, nominal=3200, referencia=3200)
        selecao = selecionar_incerteza_padrao(ponto)
        self.assertEqual(selecao["incerteza"], Decimal("0.015"))
        self.assertEqual(selecao["fator_k"], Decimal("2.000"))
        self.assertEqual(selecao["criterio"], "snapshot_certificado")

    def test_identificacao_historica_do_padrao_e_exibida_em_cartao(self):
        from calibracao.models import Padrao
        from calibracao.trena_models import TrenaPadrao

        self.client.force_login(self.admin_user)
        calibracao = CalibracaoTrena.objects.create(
            instrumento=self.instrumento,
            data_calibracao=date(2026, 1, 1),
            tipo="laser",
            unidade="m",
            capacidade=5,
            faixa_inicial=0,
            faixa_final=5,
        )
        padrao = Padrao.objects.create(
            codigo="DSP-VISUAL",
            descricao="Padrão visual",
            numero_certificado="CERT-VISUAL",
            data_calibracao=date(2025, 1, 1),
            vencimento=date(2027, 1, 1),
        )
        TrenaPadrao.objects.create(
            calibracao=calibracao,
            padrao=padrao,
            funcao="referência",
            identificacao_historica={
                "codigo": "DSP-VISUAL",
                "descricao": "Padrão visual",
                "numero_certificado": "CERT-VISUAL",
                "validacao_tecnica": "pendente",
            },
        )

        response = self.client.get(f"/admin/calibracao/calibracaotrena/{calibracao.pk}/change/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Identificação histórica")
        self.assertContains(response, "Nº do certificado")
        self.assertContains(response, "CERT-VISUAL")
        self.assertContains(response, "trena-historico-card")
        self.assertNotContains(response, '"numero_certificado"')

    def test_planilha_exibe_previa_do_resultado_por_ponto(self):
        self.client.force_login(self.admin_user)
        calibracao = CalibracaoTrena.objects.create(instrumento=self.instrumento, data_calibracao="2026-01-01", tipo="fita_analogica", unidade="m", capacidade=5, faixa_inicial=0, faixa_final=5, resolucao="0.001", modelo_calculo="indicacao_referencia")
        from calibracao.trena_models import TrenaPonto, TrenaLeitura
        ponto = TrenaPonto.objects.create(calibracao=calibracao, ordem=1, nominal=1, referencia=1)
        TrenaLeitura.objects.create(ponto=ponto, ordem=1, valor="1.1")
        response = self.client.get(f"/admin/calibracao/calibracaotrena/{calibracao.pk}/change/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Média calculada")
        self.assertContains(response, "Erro calculado")
        self.assertContains(response, "Correção calculada")
        self.assertContains(response, "1,100")
        self.assertContains(response, "0,100")
        self.assertContains(response, "-0,100")

    def test_previa_usa_zero_casas_quando_resolucao_e_unidade(self):
        self.client.force_login(self.admin_user)
        calibracao = CalibracaoTrena.objects.create(instrumento=self.instrumento, data_calibracao="2026-01-01", tipo="fita_analogica", unidade="mm", capacidade=100, faixa_inicial=0, faixa_final=100, resolucao="1", modelo_calculo="indicacao_referencia")
        from calibracao.trena_models import TrenaPonto, TrenaLeitura
        ponto = TrenaPonto.objects.create(calibracao=calibracao, ordem=1, nominal=10, referencia=10)
        TrenaLeitura.objects.create(ponto=ponto, ordem=1, valor="10.4")
        response = self.client.get(f"/admin/calibracao/calibracaotrena/{calibracao.pk}/change/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Média calculada")
        self.assertContains(response, "Erro calculado")
        self.assertContains(response, "Correção calculada")
        self.assertContains(response, "10")

    def test_usuario_sem_permissao_nao_acessa(self):
        self.client.force_login(self.staff_user)
        response = self.client.get("/admin/calibracao/calibracaotrena/add/")
        self.assertEqual(response.status_code, 403)

    def test_admin_associa_padrao_e_guarda_dados(self):
        from datetime import date
        from calibracao.models import Padrao
        from calibracao.trena_models import TrenaPadrao
        self.client.force_login(self.admin_user)
        calibracao = CalibracaoTrena.objects.create(instrumento=self.instrumento, data_calibracao=date(2026, 1, 1), tipo="fita_analogica", unidade="m", capacidade=5, faixa_inicial=0, faixa_final=5)
        padrao = Padrao.objects.create(codigo="DSP-HTTP", descricao="Padrão fictício", numero_certificado="CERT-TESTE", data_calibracao=date(2025, 1, 1), vencimento=date(2027, 1, 1))
        response = self.client.post("/admin/calibracao/trenapadrao/add/", {"calibracao": calibracao.pk, "padrao": padrao.pk, "funcao": "referência", "_save": "Salvar"})
        self.assertEqual(response.status_code, 302, getattr(response, "context_data", None))
        registro = TrenaPadrao.objects.get(calibracao=calibracao, padrao=padrao)
        self.assertEqual(registro.identificacao_historica["numero_certificado"], "CERT-TESTE")
        self.assertEqual(registro.identificacao_historica["validacao_tecnica"], "pendente")

    def test_admin_bloqueia_padrao_vencido(self):
        from datetime import date
        from calibracao.models import Padrao
        from calibracao.trena_models import TrenaPadrao
        self.client.force_login(self.admin_user)
        calibracao = CalibracaoTrena.objects.create(instrumento=self.instrumento, data_calibracao=date(2026, 1, 1), tipo="laser", unidade="m", capacidade=5, faixa_inicial=0, faixa_final=5)
        padrao = Padrao.objects.create(codigo="DSP-VENC", descricao="Padrão vencido", vencimento=date(2025, 1, 1))
        response = self.client.post("/admin/calibracao/trenapadrao/add/", {"calibracao": calibracao.pk, "padrao": padrao.pk, "funcao": "referência", "_save": "Salvar"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(TrenaPadrao.objects.filter(calibracao=calibracao).exists())

    def test_admin_ponto_salva_fonte_incerteza(self):
        from datetime import date
        from calibracao.trena_models import TrenaPonto, TrenaIncertezaFonte
        self.client.force_login(self.admin_user)
        calibracao = CalibracaoTrena.objects.create(instrumento=self.instrumento, data_calibracao=date(2026, 1, 1), tipo="laser", unidade="m", capacidade=5, faixa_inicial=0, faixa_final=5)
        ponto = TrenaPonto.objects.create(calibracao=calibracao, ordem=1, nominal=1)
        url = f"/admin/calibracao/trenaponto/{ponto.pk}/change/"
        data = {"calibracao": str(calibracao.pk), "ordem": "1", "nominal": "1", "leituras-TOTAL_FORMS": "0", "leituras-INITIAL_FORMS": "0", "fontes_incerteza-TOTAL_FORMS": "1", "fontes_incerteza-INITIAL_FORMS": "0", "fontes_incerteza-0-fonte": "Padrão", "fontes_incerteza-0-tipo": "B", "fontes_incerteza-0-unidade_entrada": "mm", "fontes_incerteza-0-distribuicao": "normal", "fontes_incerteza-0-valor_entrada": "2", "fontes_incerteza-0-divisor": "2", "fontes_incerteza-0-sensibilidade": "1", "fontes_incerteza-0-justificativa": "Dados fictícios", "correlacoes-TOTAL_FORMS": "0", "correlacoes-INITIAL_FORMS": "0", "_save": "Salvar"}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, getattr(response, "context_data", None))
        self.assertEqual(TrenaIncertezaFonte.objects.filter(ponto=ponto).count(), 1)

    def test_admin_correlacao_aceita_fontes_do_ponto_e_rejeita_outro(self):
        from datetime import date
        from calibracao.trena_models import TrenaPonto, TrenaIncertezaFonte, TrenaCorrelacao
        self.client.force_login(self.admin_user)
        calibracao = CalibracaoTrena.objects.create(instrumento=self.instrumento, data_calibracao=date(2026, 1, 1), tipo="laser", unidade="m", capacidade=5, faixa_inicial=0, faixa_final=5)
        ponto = TrenaPonto.objects.create(calibracao=calibracao, ordem=1, nominal=1)
        outro = TrenaPonto.objects.create(calibracao=calibracao, ordem=2, nominal=2)
        def criar_fonte(p, nome):
            return TrenaIncertezaFonte.objects.create(ponto=p, fonte=nome, tipo="B", unidade_entrada="mm", distribuicao="normal", valor_entrada=1, divisor=1, sensibilidade=1, justificativa="teste")
        a, b, externa = criar_fonte(ponto, "A"), criar_fonte(ponto, "B"), criar_fonte(outro, "C")
        url = f"/admin/calibracao/trenaponto/{ponto.pk}/change/"
        data = {"calibracao": str(calibracao.pk), "ordem": "1", "nominal": "1", "leituras-TOTAL_FORMS": "0", "leituras-INITIAL_FORMS": "0", "fontes_incerteza-TOTAL_FORMS": "2", "fontes_incerteza-INITIAL_FORMS": "2", "correlacoes-TOTAL_FORMS": "1", "correlacoes-INITIAL_FORMS": "0", "correlacoes-0-fonte_a": str(a.pk), "correlacoes-0-fonte_b": str(externa.pk), "correlacoes-0-coeficiente": "0", "correlacoes-0-justificativa": "teste", "_save": "Salvar"}
        for i, fonte in enumerate((a, b)):
            prefix = f"fontes_incerteza-{i}-"
            data.update({prefix+"id": str(fonte.pk), prefix+"fonte": fonte.fonte, prefix+"tipo": "B", prefix+"unidade_entrada": "mm", prefix+"distribuicao": "normal", prefix+"valor_entrada": "1", prefix+"divisor": "1", prefix+"sensibilidade": "1", prefix+"justificativa": "teste"})
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(TrenaCorrelacao.objects.filter(ponto=ponto).exists())
        data["correlacoes-0-fonte_b"] = str(b.pk)
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, getattr(response, "context_data", None))
        self.assertEqual(TrenaCorrelacao.objects.filter(ponto=ponto, fonte_a=a, fonte_b=b).count(), 1)

    def test_previa_incerteza_na_tela_de_ponto(self):
        from datetime import date
        from calibracao.trena_models import TrenaPonto, TrenaIncertezaFonte
        self.client.force_login(self.admin_user)
        calibracao = CalibracaoTrena.objects.create(instrumento=self.instrumento, data_calibracao=date(2026, 1, 1), tipo="laser", unidade="m", capacidade=5, faixa_inicial=0, faixa_final=5)
        ponto = TrenaPonto.objects.create(calibracao=calibracao, ordem=1, nominal=1, fator_abrangencia=2)
        TrenaIncertezaFonte.objects.create(ponto=ponto, fonte="Padrão", tipo="B", unidade_entrada="mm", distribuicao="normal", valor_entrada=2, divisor=2, sensibilidade=1, justificativa="teste")
        response = self.client.get(f"/admin/calibracao/trenaponto/{ponto.pk}/change/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "u combinada =")
        self.assertContains(response, "Confirme unidades e adequação técnica")

    def test_ambiente_salva_campos_e_preserva_outros_dados(self):
        from datetime import date
        self.client.force_login(self.admin_user)
        calibracao = CalibracaoTrena.objects.create(instrumento=self.instrumento, data_calibracao=date(2026, 1, 1), tipo="laser", unidade="m", capacidade=5, faixa_inicial=0, faixa_final=5, condicoes_ambientais={"legado": "preservado", "temperatura_inicial": "20.00"})
        url = f"/admin/calibracao/calibracaotrena/{calibracao.pk}/change/"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Temperatura inicial")
        data = {"instrumento": str(self.instrumento.pk), "data_calibracao": "2026-01-01", "tipo": "laser", "unidade": "m", "capacidade": "5", "faixa_inicial": "0", "faixa_final": "5", "temperatura_inicial": "23.50", "umidade_inicial": "45.00", "inspecao": "{}", "padroes_utilizados-TOTAL_FORMS": "0", "padroes_utilizados-INITIAL_FORMS": "0", "pontos-TOTAL_FORMS": "0", "pontos-INITIAL_FORMS": "0", "_save": "Salvar"}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, getattr(response, "context_data", None))
        calibracao.refresh_from_db()
        self.assertEqual(calibracao.condicoes_ambientais["legado"], "preservado")
        self.assertEqual(calibracao.condicoes_ambientais["temperatura_inicial"], "23.50")
        self.assertEqual(calibracao.condicoes_ambientais["umidade_inicial"], "45.00")
        data["umidade_inicial"] = "101"
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        calibracao.refresh_from_db()
        self.assertEqual(calibracao.condicoes_ambientais["umidade_inicial"], "45.00")

    def test_ajuste_previo_e_resultados_ficam_registrados_na_inspecao(self):
        from datetime import date
        self.client.force_login(self.admin_user)
        calibracao = CalibracaoTrena.objects.create(
            instrumento=self.instrumento,
            data_calibracao=date(2026, 1, 1),
            tipo="fita_analogica",
            unidade="m",
            capacidade=5,
            faixa_inicial=0,
            faixa_final=5,
        )
        url = f"/admin/calibracao/calibracaotrena/{calibracao.pk}/change/"
        data = {
            "instrumento": str(self.instrumento.pk), "data_calibracao": "01/01/2026",
            "tipo": "fita_analogica", "unidade": "m", "capacidade": "5",
            "faixa_inicial": "0", "faixa_final": "5", "ajuste_previo": "nao",
            "ajuste_descricao": "Sem ajuste; instrumento recebido para calibração.",
            "resultado_ajuste_antes": "Dentro da inspeção inicial",
            "resultado_ajuste_depois": "Não aplicável", "padroes_utilizados-TOTAL_FORMS": "0",
            "padroes_utilizados-INITIAL_FORMS": "0", "pontos-TOTAL_FORMS": "0",
            "pontos-INITIAL_FORMS": "0", "_save": "Salvar",
        }
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, getattr(response, "context_data", None))
        calibracao.refresh_from_db()
        self.assertEqual(calibracao.inspecao["ajuste_previo"], "nao")
        self.assertEqual(calibracao.inspecao["resultado_ajuste_antes"], "Dentro da inspeção inicial")

    def test_formulario_exibe_secao_de_ajuste_previo(self):
        self.client.force_login(self.admin_user)
        calibracao = CalibracaoTrena.objects.create(
            instrumento=self.instrumento,
            data_calibracao=date(2026, 1, 2),
            tipo="fita_analogica",
            unidade="m",
            capacidade=5,
            faixa_inicial=0,
            faixa_final=5,
        )
        response = self.client.get(f"/admin/calibracao/calibracaotrena/{calibracao.pk}/change/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Verificação e ajuste prévio")
        self.assertContains(response, "Ajuste prévio realizado")

    def test_formulario_usa_abas_padronizadas_de_calibracao(self):
        self.client.force_login(self.admin_user)
        calibracao = CalibracaoTrena.objects.create(
            instrumento=self.instrumento,
            data_calibracao=date(2026, 1, 2),
            tipo="fita_analogica",
            unidade="m",
            capacidade=5,
            faixa_inicial=0,
            faixa_final=5,
        )
        response = self.client.get(f"/admin/calibracao/calibracaotrena/{calibracao.pk}/change/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-tab-target="planilha"')
        self.assertContains(response, 'data-tab-target="padroes"')
        self.assertContains(response, 'data-tab-target="calibracao"')
        self.assertContains(response, 'data-tab-target="certificado"')

    def test_inspecao_estruturada_preserva_outros_registros(self):
        from datetime import date
        self.client.force_login(self.admin_user)
        c = CalibracaoTrena.objects.create(instrumento=self.instrumento, data_calibracao=date(2026, 1, 1), tipo="fita_analogica", unidade="m", capacidade=5, faixa_inicial=0, faixa_final=5, inspecao={"legado": "preservado"})
        url = f"/admin/calibracao/calibracaotrena/{c.pk}/change/"
        self.assertContains(self.client.get(url), "Integridade da fita")
        data = {"instrumento": str(self.instrumento.pk), "data_calibracao": "2026-01-01", "tipo": "fita_analogica", "unidade": "m", "capacidade": "5", "faixa_inicial": "0", "faixa_final": "5", "inspecao_fita": "inadequado", "inspecao_display": "nao_aplicavel", "padroes_utilizados-TOTAL_FORMS": "0", "padroes_utilizados-INITIAL_FORMS": "0", "pontos-TOTAL_FORMS": "0", "pontos-INITIAL_FORMS": "0", "_save": "Salvar"}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, getattr(response, "context_data", None))
        c.refresh_from_db()
        self.assertEqual(c.inspecao["legado"], "preservado")
        self.assertEqual(c.inspecao["inspecao_fita"], "inadequado")
        self.assertEqual(c.inspecao["inspecao_display"], "nao_aplicavel")
        data["inspecao_fita"] = "aprovado_inventado"
        self.assertEqual(self.client.post(url, data).status_code, 200)
        c.refresh_from_db()
        self.assertEqual(c.inspecao["inspecao_fita"], "inadequado")

    def test_previa_restrita_e_identificada_como_rascunho(self):
        from datetime import date
        c = CalibracaoTrena.objects.create(instrumento=self.instrumento, data_calibracao=date(2026, 1, 1), tipo="laser", unidade="m", capacidade=5, faixa_inicial=0, faixa_final=5, resolucao="0.001", modelo_calculo="indicacao_referencia")
        from calibracao.trena_models import TrenaPonto, TrenaLeitura
        ponto = TrenaPonto.objects.create(calibracao=c, ordem=1, nominal=1, referencia=1)
        TrenaLeitura.objects.create(ponto=ponto, ordem=1, valor="1.1")
        url = f"/admin/calibracao/calibracaotrena/{c.pk}/memoria/"
        self.client.force_login(self.staff_user)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.admin_user)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "NÃO É CERTIFICADO")
        self.assertContains(response, "TRENA-HTTP")
        self.assertContains(response, "1,100")
        self.assertContains(response, "0,100")
        self.assertContains(response, "Faixa de indicação")
        self.assertContains(response, "Valor de uma divisão")
        self.assertContains(response, "Média das indicações")
        self.assertContains(response, "Veff")
        self.assertContains(response, "Verificação e ajuste prévio")
        self.assertContains(response, "Padrões utilizados e rastreabilidade")

    def test_previa_reflete_quantidade_real_de_leituras_e_local_de_execucao(self):
        from datetime import date
        from calibracao.trena_models import TrenaPonto, TrenaLeitura

        self.client.force_login(self.admin_user)
        self.instrumento.local_instalacao = "Endereço de faturamento"
        self.instrumento.save(update_fields=("local_instalacao",))
        calibracao = CalibracaoTrena.objects.create(
            instrumento=self.instrumento,
            data_calibracao=date(2026, 1, 1),
            tipo="fita_digital",
            unidade="mm",
            capacidade=10000,
            faixa_inicial=0,
            faixa_final=10000,
            resolucao="0.01",
            local_calibracao="Cliente — Rua da Execução, 10",
            modelo_calculo="fita_digital_v1",
        )
        ponto = TrenaPonto.objects.create(calibracao=calibracao, ordem=1, nominal=5000, referencia=5000)
        TrenaLeitura.objects.create(ponto=ponto, ordem=1, valor="5000.10")
        TrenaLeitura.objects.create(ponto=ponto, ordem=2, valor="5000.12")
        response = self.client.get(f"/admin/calibracao/calibracaotrena/{calibracao.pk}/memoria/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Cliente — Rua da Execução, 10")
        self.assertContains(response, "Endereço de faturamento")
        self.assertContains(response, "2 leituras em cada ponto")
        self.assertNotContains(response, "A calibração foi realizada mediante três leituras em cada ponto")
        self.assertNotContains(response, "fator de abrangência <i>k</i> = 2,00")
