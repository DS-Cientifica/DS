from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import DatabaseError, transaction, connection
from django.test import TestCase, Client, RequestFactory
from django.urls import reverse

from clientes.models import Cliente
from comercial.models import Proposta, ItemProposta
from comercial.admin import PropostaAdmin
from financeiro.models import ContaPagar, ContaReceber
from gestao.models import Colaborador
from .models import (
    OperacaoEconomica, Lancamento, CentroCusto, TarifaRecurso, OrcamentoAprovado,
    EventoCusto, PoliticaPreco, SimulacaoPreco, Rateio, DestinoRateio, VinculoFinanceiro,
)
from .services import (
    confirmar, estornar, integrar_proposta, aprovar_orcamento, resumo_operacao,
    calcular_preco, sincronizar_financeiro, aplicar_rateio, mudar_situacao, pendencias_financeiras,
)


class CustosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_superuser("custos_teste", "custos@example.com", "teste")
        cls.restrito = get_user_model().objects.create_user("custos_restrito", is_staff=True)
        cls.cliente = Cliente.objects.create(nome_empresa="Empresa teste", razao_social="Empresa teste", cnpj="01.234.567/0001-99")
        cls.op = OperacaoEconomica.objects.create(titulo="Operação teste", cliente=cls.cliente)
        cls.politica = PoliticaPreco.objects.create(nome="Somente teste", tributos=D("10"), comissao=D("5"),
            taxas=D("5"), margem=D("30"), justificativa="Dados demonstrativos exclusivos do banco de testes.")

    def lancar(self, valor="100", **kwargs):
        item = Lancamento.objects.create(operacao=kwargs.pop("operacao", self.op),
            descricao="Apontamento teste", valor_unitario=D(valor), criado_por=self.user, **kwargs)
        return confirmar(item.pk, self.user)

    def test_preco_margem_markup_desconto_e_equilibrio(self):
        r = calcular_preco(D("100"), self.politica, D("10"))
        self.assertEqual(r["preco_liquido"], "200.00")
        self.assertEqual(r["preco_lista"], "222.22")
        self.assertEqual(r["preco_equilibrio"], "125.00")
        self.assertEqual(r["margem_efetiva"], "30.00")
        self.assertEqual(r["markup_percentual"], "100.00")
        self.assertEqual(r["resultado"], "60.00")

    def test_preco_rejeita_denominador_invalido_e_custo_zero(self):
        with self.assertRaises(ValidationError):
            calcular_preco(0, self.politica)
        self.politica.margem = D("80")
        with self.assertRaises(ValidationError):
            self.politica.save()

    def test_simulacao_preserva_parametros_apos_mudar_politica(self):
        s = SimulacaoPreco.objects.create(politica=self.politica, descricao="Teste", custo_base=D("100"))
        self.politica.tributos = D("15")
        self.politica.save()
        s.refresh_from_db()
        self.assertEqual(D(s.resultado["tributos"]), D("10.00"))
        with self.assertRaises(ValidationError):
            s.save()

    def test_rascunho_nao_afeta_resultado_confirmacao_idempotente(self):
        x = Lancamento.objects.create(operacao=self.op, descricao="Custo", valor_unitario=D("100"))
        self.assertEqual(resumo_operacao(self.op)["custo"], 0)
        confirmar(x.pk, self.user)
        confirmar(x.pk, self.user)
        self.assertEqual(resumo_operacao(self.op)["custo"], D("100"))
        self.assertEqual(EventoCusto.objects.filter(acao="confirmacao").count(), 1)

    def test_imutabilidade_estorno_preserva_original(self):
        x = self.lancar()
        x.valor_unitario = D("500")
        with self.assertRaises(ValidationError):
            x.save()
        e = estornar(x.pk, self.user, "Erro de classificação")
        self.assertEqual(e.valor, D("100"))
        self.assertEqual(estornar(x.pk, self.user, "Repetição").pk, e.pk)
        self.assertEqual(resumo_operacao(self.op)["custo"], 0)
        x.refresh_from_db()
        self.assertEqual(x.valor, D("100"))
        with self.assertRaises(ValidationError):
            estornar(e.pk, self.user, "Estorno de estorno")

    def test_postgresql_bloqueia_update_e_delete_direto_confirmado(self):
        if connection.vendor != "postgresql":
            self.skipTest("Garantia adicional PostgreSQL")
        x = self.lancar()
        for acao in ("update", "delete"):
            with self.assertRaises(DatabaseError), transaction.atomic():
                qs = Lancamento.objects.filter(pk=x.pk)
                qs.update(valor=1000) if acao == "update" else qs.delete()

    def test_postgresql_preserva_orcamento_e_evento(self):
        if connection.vendor != "postgresql":
            self.skipTest("Garantia adicional PostgreSQL")
        self.lancar(cenario="previsto")
        o = aprovar_orcamento(self.op.pk, self.user, "Teste", D("200"))
        with self.assertRaises(DatabaseError), transaction.atomic():
            OrcamentoAprovado.objects.filter(pk=o.pk).update(receita=500)
        with self.assertRaises(DatabaseError), transaction.atomic():
            EventoCusto.objects.filter(operacao=self.op).delete()

    def test_sem_receita_nao_inventa_margem_e_caixa_separado(self):
        self.lancar("100")
        self.assertIsNone(resumo_operacao(self.op)["margem"])
        self.lancar("300", natureza="receita")
        self.lancar("120", natureza="recebimento")
        self.lancar("40", natureza="pagamento")
        self.lancar("999", cenario="previsto")
        r = resumo_operacao(self.op)
        self.assertEqual(r["resultado"], D("200"))
        self.assertEqual(r["caixa"], D("80"))
        self.assertEqual(r["margem"], D("66.67"))

    def test_tarifa_snapshot_e_arredondamento(self):
        colaborador = Colaborador.objects.create(nome="Teste", codigo="TESTE-CUSTO")
        tarifa = TarifaRecurso.objects.create(nome="Hora teste", colaborador=colaborador, unidade="hora",
            custo_periodo=D("1000"), capacidade=D("160"), inicio=date(2020, 1, 1), memoria="1000 / 160")
        x = self.lancar("0", tarifa=tarifa, quantidade=D("1.5"), adicional=D("2"))
        self.assertEqual(x.valor, D("11.38"))
        tarifa.custo_periodo = D("2000")
        tarifa.save()
        x.refresh_from_db()
        self.assertEqual(x.valor, D("11.38"))
        self.assertEqual(D(x.memoria_snapshot["valor_unitario"]), D("6.25"))
        with self.assertRaises(ValidationError):
            self.lancar(tarifa=tarifa, competencia=date(2019, 1, 1))

    def test_vinculos_de_outro_cliente_rejeitados(self):
        outro = Cliente.objects.create(nome_empresa="Outro", razao_social="Outro", cnpj="99.999.999/0001-99")
        p = Proposta.objects.create(cliente=outro)
        with self.assertRaises(ValidationError):
            OperacaoEconomica.objects.create(titulo="Inválida", cliente=self.cliente, proposta=p)

    def proposta(self):
        p = Proposta.objects.create(cliente=self.cliente)
        ItemProposta.objects.create(proposta=p, descricao="Item teste", quantidade=2, valor_unitario=D("150"))
        p.refresh_from_db()
        return p

    def test_aprovacao_reusa_operacao_custos_comerciais_sem_duplicar(self):
        p = self.proposta()
        self.op.proposta = p
        self.op.save()
        self.lancar("20", etapa="prospeccao")
        self.lancar("80", cenario="previsto")
        p.status = "aprovado"
        p.save()
        op = integrar_proposta(p)
        self.assertEqual(op.pk, self.op.pk)
        self.assertEqual(op.lancamentos.count(), 2)
        self.assertEqual(op.orcamentos.count(), 1)
        o = op.orcamentos.get()
        self.assertEqual(o.receita, D("300"))
        self.assertEqual(o.custo, D("100"))
        self.lancar("10", categoria="garantia")
        self.assertEqual(o.custo, D("100"))

    def test_revisao_preserva_margem_inicial(self):
        self.lancar("100", cenario="previsto")
        aprovar_orcamento(self.op.pk, self.user, "Original", D("200"))
        self.lancar("20", cenario="previsto")
        aprovar_orcamento(self.op.pk, self.user, "Escopo ampliado", D("250"))
        r = resumo_operacao(self.op)
        self.assertEqual(r["margem_inicial"], D("50"))
        self.assertEqual(r["margem_prevista"], D("52"))
        self.assertEqual(self.op.orcamentos.count(), 2)

    def test_recusa_preserva_custos_e_informa_perda(self):
        p = self.proposta()
        self.op.proposta = p
        self.op.save()
        self.lancar("40", etapa="negociacao")
        p.status = "recusado"
        p.save()
        self.op.refresh_from_db()
        self.assertEqual(self.op.situacao, "perdida")
        self.assertEqual(resumo_operacao(self.op)["custo"], D("40"))

    def test_save_related_admin_orca_somente_apos_inlines(self):
        p = self.proposta()
        p.status = "aprovado"
        p._custos_adiar_snapshot = True
        p.save()
        self.assertFalse(OperacaoEconomica.objects.filter(proposta=p).exists())
        ItemProposta.objects.create(proposta=p, descricao="Segundo item", valor_unitario=D("75"))
        form = SimpleNamespace(instance=p, save_m2m=lambda: None)
        request = RequestFactory().post("/")
        request.user = self.user
        PropostaAdmin(Proposta, admin.site).save_related(request, form, [], True)
        op = OperacaoEconomica.objects.get(proposta=p)
        self.assertEqual(op.orcamentos.get().receita, D("375"))

    def test_fechamento_bloqueia_rascunho_e_reabertura_exige_permissao(self):
        Lancamento.objects.create(operacao=self.op, descricao="Rascunho")
        with self.assertRaises(ValidationError):
            mudar_situacao(self.op.pk, self.user, "encerrada", "Teste")
        self.op.lancamentos.all().delete()
        mudar_situacao(self.op.pk, self.user, "encerrada", "Sem movimento")
        with self.assertRaises(ValidationError):
            self.lancar()
        with self.assertRaises(PermissionDenied):
            mudar_situacao(self.op.pk, self.restrito, "aberta", "Teste")
        mudar_situacao(self.op.pk, self.user, "aberta", "Garantia")
        self.lancar("5", categoria="garantia")

    def test_rateio_conserva_centavos_e_nao_duplica(self):
        centro = CentroCusto.objects.create(codigo="ADM", nome="Administrativo")
        rateio = Rateio.objects.create(descricao="Mensal", centro=centro, competencia=date.today(),
            valor=D("100"), criterio="igual", memoria="Teste")
        for i in range(3):
            op = OperacaoEconomica.objects.create(titulo=f"Rateio {i}")
            DestinoRateio.objects.create(rateio=rateio, operacao=op)
        aplicar_rateio(rateio.pk, self.user)
        aplicar_rateio(rateio.pk, self.user)
        valores = sorted(Lancamento.objects.filter(origem="rateio").values_list("valor", flat=True))
        self.assertEqual(valores, [D("33.33"), D("33.33"), D("33.34")])
        rateio.refresh_from_db()
        with self.assertRaises(ValidationError):
            rateio.save()
        with self.assertRaises(ValidationError):
            DestinoRateio.objects.create(rateio=rateio, operacao=self.op)

    def test_rateio_sem_base_nao_grava_nada(self):
        centro = CentroCusto.objects.create(codigo="LAB", nome="Laboratório")
        rateio = Rateio.objects.create(descricao="Horas", centro=centro, competencia=date.today(),
            valor=D("100"), criterio="horas", memoria="Teste")
        DestinoRateio.objects.create(rateio=rateio, operacao=self.op)
        with self.assertRaises(ValidationError):
            aplicar_rateio(rateio.pk, self.user)
        self.assertFalse(Lancamento.objects.exists())

    def test_integracao_financeira_parcial_integral_cancelamento_idempotencia(self):
        conta = ContaReceber.objects.create(cliente=self.cliente, descricao="Receita teste",
            valor=D("300"), vencimento=date.today())
        v = VinculoFinanceiro.objects.create(operacao=self.op, conta_receber=conta,
            competencia=date.today(), valor_liquidado_parcial=D("100"),
            data_liquidacao_parcial=date.today(), justificativa="Reconhecimento de receita e comprovante parcial.")
        self.assertEqual(len(sincronizar_financeiro(v.pk, self.user)), 2)
        self.assertEqual(sincronizar_financeiro(v.pk, self.user), [])
        r = resumo_operacao(self.op)
        self.assertEqual(r["receita"], D("300"))
        self.assertEqual(r["recebimentos"], D("100"))
        conta.status = "recebido"
        conta.data_recebimento = date.today()
        conta.save()
        self.assertEqual(len(sincronizar_financeiro(v.pk, self.user)), 1)
        self.assertEqual(resumo_operacao(self.op)["recebimentos"], D("300"))
        conta.status = "cancelado"
        conta.save()
        sincronizar_financeiro(v.pk, self.user)
        self.assertEqual(resumo_operacao(self.op)["receita"], 0)
        self.assertEqual(resumo_operacao(self.op)["recebimentos"], 0)
        self.assertEqual(sincronizar_financeiro(v.pk, self.user), [])
        self.assertEqual(Lancamento.objects.filter(vinculo_financeiro=v).count(), 5)

    def test_conta_pagar_integra_custo_sem_confundir_pagamento(self):
        conta = ContaPagar.objects.create(descricao="Peça", fornecedor="Teste", valor=D("25"), vencimento=date.today())
        v = VinculoFinanceiro.objects.create(operacao=self.op, conta_pagar=conta,
            competencia=date.today(), justificativa="Material aplicado.")
        sincronizar_financeiro(v.pk, self.user)
        self.assertEqual(resumo_operacao(self.op)["custo"], D("25"))
        self.assertEqual(resumo_operacao(self.op)["pagamentos"], 0)
        conta.status = "pago"
        conta.data_pagamento = date.today()
        conta.save()
        sincronizar_financeiro(v.pk, self.user)
        self.assertEqual(resumo_operacao(self.op)["pagamentos"], D("25"))

    def test_fechamento_detecta_financeiro_desatualizado(self):
        conta = ContaPagar.objects.create(descricao="Peça", fornecedor="Teste", valor=D("25"), vencimento=date.today())
        v = VinculoFinanceiro.objects.create(operacao=self.op, conta_pagar=conta,
            competencia=date.today(), justificativa="Material")
        sincronizar_financeiro(v.pk, self.user)
        conta.valor = D("30")
        conta.save()
        with self.assertRaises(ValidationError):
            mudar_situacao(self.op.pk, self.user, "encerrada", "Teste")

    def test_permissoes_admin_dashboard_csv_e_servicos(self):
        self.client.force_login(self.restrito)
        for url in ("/custos/", "/custos/relatorios/?formato=csv",
                    reverse("custos:operacao", args=[self.op.pk]), "/admin/custos/lancamento/"):
            self.assertEqual(self.client.get(url).status_code, 403)
        x = Lancamento.objects.create(operacao=self.op, descricao="Teste")
        with self.assertRaises(PermissionDenied):
            confirmar(x.pk, self.restrito)
        self.restrito.user_permissions.add(Permission.objects.get(codename="view_operacaoeconomica"))
        self.assertEqual(self.client.get("/custos/").status_code, 200)
        self.assertEqual(self.client.post(reverse("custos:operacao", args=[self.op.pk]),
            {"acao": "situacao", "situacao": "encerrada", "motivo": "Não autorizado"}).status_code, 403)

    def test_admin_forms_dashboard_relatorios_e_csv(self):
        self.client.force_login(self.user)
        self.lancar("100")
        for path in ("/custos/", reverse("custos:operacao", args=[self.op.pk]), "/custos/relatorios/",
            "/admin/custos/", "/admin/custos/operacaoeconomica/add/", "/admin/custos/lancamento/add/",
            "/admin/custos/tarifarecurso/add/", "/admin/custos/simulacaopreco/add/",
            "/admin/custos/rateio/add/", "/admin/custos/vinculofinanceiro/add/"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
        for dimensao in ("cliente", "proposta", "oportunidade", "os", "visita", "equipamento", "venda", "centro", "categoria"):
            self.assertEqual(self.client.get("/custos/relatorios/", {"dimensao": dimensao}).status_code, 200)
        csv = self.client.get("/custos/relatorios/?formato=csv")
        self.assertIn(b"100", csv.content)
        self.assertEqual(csv["Content-Type"], "text/csv; charset=utf-8")

    def test_csrf_post_e_dados_invalidos_relatorio(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(reverse("custos:operacao", args=[self.op.pk]),
            {"acao": "situacao", "situacao": "encerrada", "motivo": "Teste"}).status_code, 403)
        self.client.force_login(self.user)
        r = self.client.get("/custos/relatorios/?inicio=2026-02-31&formato=csv")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Informe datas")

    def test_csv_protege_formula_em_nome(self):
        self.cliente.nome_empresa = "=HYPERLINK(1)"
        self.cliente.save()
        self.lancar()
        self.client.force_login(self.user)
        r = self.client.get("/custos/relatorios/?formato=csv")
        self.assertIn("'=HYPERLINK", r.content.decode("utf-8"))

