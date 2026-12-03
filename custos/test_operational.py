from datetime import date, timedelta
from decimal import Decimal as D
from io import BytesIO
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import DatabaseError, transaction, connection
from django.test import TestCase
from django.utils import timezone
from django.urls import reverse
from openpyxl import load_workbook

from comercial.models import ProdutoServico
from financeiro.models import ContaPagar, NotaFiscal
from gestao.models import Colaborador
from calibracao.models import OrdemServico
from .tests import CustosTests
from .models import *
from .services import *
from .operational_services import *


class OperacionaisTests(TestCase):
    setUpTestData = classmethod(CustosTests.setUpTestData.__func__)
    lancar = CustosTests.lancar
    proposta = CustosTests.proposta

    def colaborador_tarifa(self):
        c = Colaborador.objects.create(nome="Técnico teste", codigo="TEC-CUSTOS")
        t = TarifaRecurso.objects.create(nome="Tarifa de teste", colaborador=c, unidade="hora",
            custo_periodo=D("16000"), capacidade=D("160"), inicio=date(2020, 1, 1), memoria="Somente teste")
        return c, t

    def atividade(self):
        c, tarifa = self.colaborador_tarifa()
        a = Atividade.objects.create(operacao=self.op, descricao="Atividade teste", criado_por=self.user)
        ParticipanteAtividade.objects.create(atividade=a, colaborador=c)
        return a, c, tarifa

    def test_cronometro_persistente_pausa_retomada_custo_45_minutos(self):
        a, c, t = self.atividade()
        now = timezone.now() - timedelta(hours=2)
        controlar_atividade(a.pk, self.user, "iniciar", now)
        controlar_atividade(a.pk, self.user, "pausar", now+timedelta(minutes=30))
        a.refresh_from_db()
        self.assertEqual(a.estado, "pausada")
        controlar_atividade(a.pk, self.user, "retomar", now+timedelta(minutes=45))
        controlar_atividade(a.pk, self.user, "finalizar", now+timedelta(minutes=60))
        a.refresh_from_db()
        self.assertEqual(a.segundos, 2700)
        item = Lancamento.objects.get(origem="atividade")
        self.assertEqual(item.valor, D("75"))
        self.assertEqual(item.estado, "rascunho")
        confirmar(item.pk, self.user)
        self.assertEqual(resumo_operacao(self.op)["custo"], D("75"))

    def test_timer_preserva_valor_no_inicio_e_impede_simultaneo(self):
        a, c, t = self.atividade()
        now = timezone.now() - timedelta(hours=1)
        controlar_atividade(a.pk, self.user, "iniciar", now)
        outra = Atividade.objects.create(operacao=self.op, descricao="Outra", criado_por=self.user)
        ParticipanteAtividade.objects.create(atividade=outra, colaborador=c)
        with self.assertRaises(ValidationError):
            controlar_atividade(outra.pk, self.user, "iniciar", now)
        t.custo_periodo = D("32000")
        t.save()
        controlar_atividade(a.pk, self.user, "finalizar", now+timedelta(minutes=30))
        self.assertEqual(Lancamento.objects.get(origem="atividade").valor, D("50"))
        with self.assertRaises(ValidationError):
            controlar_atividade(a.pk, self.user, "finalizar")

    def test_manual_rejeita_sobreposicao_e_duracao_negativa(self):
        a, c, t = self.atividade()
        now = timezone.now() - timedelta(hours=3)
        apontamento_manual(a.pk, self.user, now, now+timedelta(hours=1), "Registro retroativo")
        b = Atividade.objects.create(operacao=self.op, descricao="Sobreposição", criado_por=self.user)
        ParticipanteAtividade.objects.create(atividade=b, colaborador=c)
        with self.assertRaises(ValidationError):
            apontamento_manual(b.pk, self.user, now, now+timedelta(minutes=20), "Teste")
        with self.assertRaises(ValidationError):
            apontamento_manual(b.pk, self.user, now, now-timedelta(minutes=20), "Teste")

    def test_tecnico_aponta_sem_ver_valores_ou_atividade_de_terceiro(self):
        a, c, t = self.atividade()
        self.restrito.user_permissions.add(Permission.objects.get(codename="registrar_atividade"))
        PerfilApontamento.objects.create(usuario=self.restrito, colaborador=c)
        self.client.force_login(self.restrito)
        url = reverse("admin:custos_atividade_controle", args=[a.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        a.criado_por = self.restrito
        a.save()
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "16000")
        self.assertNotContains(r, "custo_hora_snapshot")
        self.assertEqual(self.client.get("/custos/").status_code, 403)
        self.assertEqual(self.client.get("/admin/custos/tarifarecurso/").status_code, 403)
        self.assertEqual(self.client.post(url, {"acao": "iniciar"}).status_code, 302)

    def test_sem_tarifa_fica_pendente_e_nao_afirma_custo_zero(self):
        a, c, t = self.atividade()
        t.ativo = False
        t.save()
        now = timezone.now()-timedelta(hours=1)
        apontamento_manual(a.pk, self.user, now, now+timedelta(minutes=15), "Teste")
        item = Lancamento.objects.get(origem="atividade")
        self.assertIn("pendencia", item.memoria_snapshot)
        with self.assertRaises(ValidationError):
            confirmar(item.pk, self.user)

    def viagem(self, **kwargs):
        centro = CentroCusto.objects.create(codigo="LOG-TESTE", nome="Logística")
        v = Veiculo.objects.create(identificacao="TESTE-001", descricao="Somente testes")
        return Deslocamento.objects.create(descricao="Viagem teste", veiculo=v, centro=centro,
            origem="Base", destino="Cliente", distancia=D("100"), **kwargs)

    def test_combustivel_e_modalidades_exclusivas(self):
        d = self.viagem(modalidade="detalhada", consumo_km_l=D("10"), preco_combustivel=D("6"),
                        manutencao_km=D(".2"), pedagio=D("10"), mao_obra=D("50"))
        r = custo_deslocamento(d)
        self.assertEqual(r["combustivel"], D("60"))
        self.assertEqual(r["total"], D("140"))
        d.custo_km = D("1")
        with self.assertRaises(ValidationError):
            custo_deslocamento(d)

    def test_viagem_compartilhada_tres_clientes_uma_origem(self):
        d = self.viagem(modalidade="simplificada", custo_km=D("1"), pedagio=D("1"))
        for i in range(3):
            op = OperacaoEconomica.objects.create(titulo=f"Atendimento {i}")
            DestinoDeslocamento.objects.create(deslocamento=d, operacao=op, peso=1)
        apropriar_deslocamento(d.pk, self.user)
        apropriar_deslocamento(d.pk, self.user)
        itens = Lancamento.objects.filter(origem="rateio")
        self.assertEqual(itens.count(), 3)
        self.assertEqual(sum(x.valor for x in itens), D("101"))
        self.assertEqual(EventoEconomico.objects.count(), 1)

    def test_rateio_proporcional_capacidade_nao_apropria_ociosidade(self):
        centro = CentroCusto.objects.create(codigo="CAP", nome="Capacidade")
        r = Rateio.objects.create(descricao="Mensal", centro=centro, competencia=date.today(),
            valor=D("1000"), capacidade_planejada=D("100"), memoria="Teste")
        DestinoRateio.objects.create(rateio=r, operacao=self.op, peso=D("20"))
        outra = OperacaoEconomica.objects.create(titulo="Outra")
        DestinoRateio.objects.create(rateio=r, operacao=outra, peso=D("30"))
        aplicar_rateio(r.pk, self.user)
        r.refresh_from_db()
        self.assertEqual(r.snapshot["nao_apropriado"], "500.00")
        self.assertEqual(soma(Lancamento.objects.all()), D("500"))
        self.assertEqual(resumo_operacao(self.op)["custo"], D("200"))

    def material(self):
        produto = ProdutoServico.objects.create(nome="Peça teste", codigo="PECA-TESTE", tipo="produto", preco_venda=D("200"))
        conta = ContaPagar.objects.create(descricao="Aquisição de peças", fornecedor="Teste", valor=D("100"), vencimento=date.today())
        evento = EventoEconomico.objects.create(chave="compra-teste", descricao="Lote adquirido", metodo="consumo", conta_pagar=conta)
        c = ConsumoMaterial.objects.create(operacao=self.op, evento_economico=evento, produto=produto,
            unidade="un", quantidade=D("2"), custo_unitario=D("25"), criterio="especifico", justificativa="Documento de compra teste")
        return c, conta, evento

    def test_compra_e_consumo_sem_custo_duplicado_com_estorno(self):
        c, conta, evento = self.material()
        item = apropriar_material(c.pk, self.user)
        self.assertEqual(apropriar_material(c.pk, self.user).pk, item.pk)
        vinculo = VinculoFinanceiro.objects.create(operacao=self.op, conta_pagar=conta,
            evento_economico=evento, competencia=date.today(), reconhecer_competencia=True, justificativa="Teste")
        with self.assertRaises(ValidationError):
            sincronizar_financeiro(vinculo.pk, self.user)
        vinculo.reconhecer_competencia = False
        vinculo.save()
        conta.status = "pago"
        conta.data_pagamento = date.today()
        conta.save()
        sincronizar_financeiro(vinculo.pk, self.user)
        self.assertEqual(resumo_operacao(self.op)["custo"], D("50"))
        self.assertEqual(resumo_operacao(self.op)["pagamentos"], D("100"))
        estornar(item.pk, self.user, "Devolução do material")
        self.assertEqual(resumo_operacao(self.op)["custo"], 0)

    def test_projecao_e_realizacao_sem_somar_compromisso_duas_vezes(self):
        self.lancar("10")
        compromisso = self.lancar("50", cenario="comprometido")
        self.lancar("40", cenario="previsto")
        self.assertEqual(resumo_operacao(self.op)["projecao_custo"], D("100"))
        realizar_custo(compromisso.pk, self.user, "Executado")
        self.assertEqual(resumo_operacao(self.op)["projecao_custo"], D("100"))
        self.assertEqual(resumo_operacao(self.op)["custo"], D("60"))
        realizar_custo(compromisso.pk, self.user, "Repetição")
        self.assertEqual(resumo_operacao(self.op)["custo"], D("60"))

    def test_fechamento_preservado_e_retrabalho_apos_reabrir(self):
        self.lancar("50")
        with self.assertRaises(ValidationError):
            mudar_situacao(self.op.pk, self.user, "encerrada", "Sem caixa conciliado")
        mudar_situacao(self.op.pk, self.user, "encerrada", "Depreciação sem pagamento no período", True)
        fechamento = self.op.fechamentos.get()
        self.assertEqual(fechamento.snapshot["custo"], "50.00")
        mudar_situacao(self.op.pk, self.user, "aberta", "Garantia")
        self.lancar("20", categoria="garantia")
        fechamento.refresh_from_db()
        self.assertEqual(fechamento.snapshot["custo"], "50.00")
        self.assertEqual(resumo_operacao(self.op)["custo"], D("70"))

    def test_aprovacao_parcial_nao_modifica_proposta(self):
        p = self.proposta()
        self.op.proposta = p
        self.op.save()
        p.status = "aprovado"
        p.save()
        o = aprovar_orcamento(self.op.pk, self.user, "Somente parte do escopo aprovada", D("150"))
        self.assertTrue(o.snapshot["aprovacao_parcial"])
        self.assertEqual(o.receita, D("150"))
        p.refresh_from_db()
        self.assertEqual(p.total, D("300"))

    def test_multiplas_os_economicas_sem_mudar_restricao_legada(self):
        p = self.proposta()
        self.op.proposta = p
        self.op.save()
        for i in range(2):
            os = OrdemServico.objects.create(cliente=self.cliente, status="aberta")
            VinculoOrdemServico.objects.create(operacao=self.op, ordem_servico=os)
            self.lancar("10", ordem_servico=os)
        self.assertEqual(self.op.ordens_vinculadas.count(), 2)
        self.assertEqual(resumo_operacao(self.op)["custo"], D("20"))

    def test_aceitacao_2500_sem_duplicidade(self):
        # Valores hipotéticos fornecidos na especificação; exclusivos de testes.
        for valor in ("35", "35", "75"):
            self.lancar(valor, etapa="prospeccao", categoria="comercial")
        self.lancar("285", categoria="logistica")
        self.lancar("520", categoria="mao_obra")
        self.lancar("110", categoria="material")
        self.lancar("150", categoria="administrativo")
        self.lancar("190", categoria="indireto", comportamento="fixo")
        self.lancar("150", categoria="tributo")
        self.lancar("2500", natureza="receita")
        r = resumo_operacao(self.op)
        self.assertEqual(r["receita"], D("2500"))
        self.assertEqual(r["receita_liquida"], D("2350"))
        self.assertEqual(r["custo"], D("1550"))
        self.assertEqual(r["custo"]-r["tributos"], D("1400"))
        self.assertEqual(r["resultado"], D("950"))
        self.assertEqual(r["margem"], D("38"))
        self.assertEqual(r["margem_liquida"], D("40.43"))

    def test_preco_minimo_desconto_maximo_base_liquida(self):
        self.politica.margem_minima = D("10")
        self.politica.base_comissao = "liquida"
        self.politica.save()
        r = calcular_preco(D("100"), self.politica)
        self.assertEqual(r["preco_minimo"], "141.84")
        self.assertGreater(D(r["desconto_maximo"]), 0)
        self.assertEqual(r["base_comissao"], "liquida")

    def test_exportacoes_xlsx_pdf_e_privilegio_separado(self):
        self.lancar()
        self.client.force_login(self.user)
        xlsx = self.client.get("/custos/relatorios/?formato=xlsx")
        wb = load_workbook(BytesIO(xlsx.content), read_only=True)
        self.assertEqual(wb.active.cell(3, 3).value, 100)
        pdf = self.client.get("/custos/relatorios/?formato=pdf")
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.restrito.user_permissions.add(Permission.objects.get(codename="view_operacaoeconomica"))
        self.client.force_login(self.restrito)
        self.assertEqual(self.client.get("/custos/relatorios/?formato=xlsx").status_code, 403)

    def test_formularios_operacionais(self):
        self.client.force_login(self.user)
        for path in ("/admin/custos/atividade/add/", "/admin/custos/deslocamento/add/",
            "/admin/custos/consumomaterial/add/", "/admin/custos/categoriacusto/add/",
            "/admin/custos/eventoeconomico/add/", "/admin/custos/perfilapontamento/add/"):
            self.assertEqual(self.client.get(path).status_code, 200, path)

