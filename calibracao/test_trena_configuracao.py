from datetime import date
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase

from clientes.models import Cliente
from qualidade.models import Documento
from calibracao.models import Instrumento, Padrao
from calibracao.trena_models import CalibracaoTrena, TrenaConfiguracaoPadrao
from calibracao.services.trena_configuracao import aprovar_configuracao, criar_nova_versao, vincular_configuracao


class TrenaConfiguracaoPadraoTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(username="config_trena", password="teste")
        cliente = Cliente.objects.create(razao_social="Cliente configuração", nome_empresa="Cliente configuração", cnpj="00000000000000", cnpj_provisorio=True)
        self.instrumento = Instrumento.objects.create(codigo="TRENA-CONFIG", descricao="Trena", cliente=cliente)
        self.metodo = Documento.objects.create(titulo="MDS-0013", codigo="MDS-0013", tipo="metodo", status="vigente", arquivo=ContentFile(b"pdf", name="mds.pdf"))
        self.padrao = Padrao.objects.create(codigo="DSP-CONFIG", descricao="Padrão de trena", data_calibracao=date(2025, 1, 1), vencimento=date(2027, 1, 1), status="valido")
        self.config = TrenaConfiguracaoPadrao.objects.create(
            tipo="fita_analogica", unidade="mm", faixa_inicial=0, faixa_final=10000,
            procedimento=self.metodo, padrao=self.padrao, status="em_revisao",
            incertezas={"faixas": [{"inicial": 0, "final": 3000, "u": "0.18", "k": "2"}]},
            regra_calculo="indicação média menos referência", probabilidade_abrangencia="conforme orçamento validado",
        )

    def test_aprovacao_e_nova_versao_preservam_historico(self):
        aprovar_configuracao(self.config, usuario=self.user)
        self.assertEqual(self.config.status, "aprovada")
        nova = criar_nova_versao(self.config, usuario=self.user)
        self.assertEqual(nova.status, "rascunho")
        self.assertEqual(nova.versao, 2)
        self.assertEqual(nova.versao_anterior_id, self.config.pk)
        self.assertEqual(TrenaConfiguracaoPadrao.objects.get(pk=self.config.pk).status, "aprovada")

    def test_nova_calibracao_carrega_configuracao_e_vincula_padrao(self):
        aprovar_configuracao(self.config, usuario=self.user)
        calibracao = CalibracaoTrena.objects.create(
            instrumento=self.instrumento, data_calibracao=date(2026, 1, 1), tipo="fita_analogica",
            unidade="mm", capacidade=10000, faixa_inicial=0, faixa_final=10000,
        )
        vincular_configuracao(calibracao)
        calibracao.refresh_from_db()
        self.assertEqual(calibracao.configuracao_padrao_id, self.config.pk)
        self.assertEqual(calibracao.procedimento_id, self.metodo.pk)
        self.assertTrue(calibracao.padroes_utilizados.filter(padrao=self.padrao).exists())
