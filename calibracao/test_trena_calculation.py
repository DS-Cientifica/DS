from decimal import Decimal
from django.test import SimpleTestCase
from calibracao.services.trena_calculation import converter, resumo_indicacao


class CalculosTrenaTests(SimpleTestCase):
    def test_conversao_polegadas_e_milimetros(self):
        self.assertEqual(converter("1", "in", "mm"), Decimal("25.4"))
        self.assertEqual(converter("750", "cm", "m"), Decimal("7.50"))

    def test_incompleto_nao_e_zero(self):
        self.assertIsNone(resumo_indicacao("1", ["1", ""]))
        self.assertIsNone(resumo_indicacao(None, ["1"]))

    def test_sinais_e_repeticoes(self):
        r = resumo_indicacao("10", ["10.1", "10.2", "10.3"])
        self.assertEqual(r["erro"], Decimal("0.2"))
        self.assertEqual(r["correcao"], Decimal("-0.2"))
        self.assertEqual(r["desvio_padrao"], Decimal("0.1"))
        self.assertEqual(resumo_indicacao("10", ["9"])["erro"], Decimal("-1"))
        self.assertIsNone(resumo_indicacao("10", ["9"])["desvio_padrao"])

    def test_erro_usa_referencia_corrigida_pelo_padrao(self):
        r = resumo_indicacao("1,000", ["1,000", "1,000", "1,000"], "0,002")
        self.assertEqual(r["referencia_corrigida"], Decimal("1.002"))
        self.assertEqual(r["erro"], Decimal("0.002"))
        self.assertEqual(r["leituras_corrigidas"], [Decimal("1.002")] * 3)
        self.assertEqual(r["correcao"], Decimal("-0.002"))

    def test_valores_invalidos(self):
        with self.assertRaises(ValueError):
            converter("NaN", "m", "mm")
        with self.assertRaises(ValueError):
            converter("1", "kg", "m")

    def test_incerteza_exige_correlacoes_explicitas(self):
        from calibracao.services.trena_calculation import incerteza_combinada, incerteza_expandida
        with self.assertRaises(ValueError):
            incerteza_combinada([3, 4])
        self.assertEqual(incerteza_combinada([3, 4], [[1, 0], [0, 1]]), Decimal(5))
        self.assertEqual(incerteza_combinada([3, 4], [[1, 1], [1, 1]]), Decimal(7))
        self.assertEqual(incerteza_expandida(Decimal('0.5'), Decimal('2.3')), Decimal('1.15'))
        with self.assertRaises(ValueError):
            incerteza_expandida(1, 0)
        with self.assertRaises(ValueError):
            incerteza_combinada([1, 1, 1], [[1, 1, 1], [1, 1, -1], [1, -1, 1]])

    def test_pontos_sugeridos_respeitam_faixa_e_unidade(self):
        from calibracao.services.trena_calculation import sugerir_pontos
        self.assertEqual(sugerir_pontos(500, "cm", 200, 400), [Decimal("200"), Decimal("300"), Decimal("400")])
        self.assertEqual(sugerir_pontos(8, "m", 0, 8), [])
        with self.assertRaises(ValueError):
            sugerir_pontos(5, "m", 0, 6)
        with self.assertRaises(ValueError):
            sugerir_pontos(5, "m", None, 5)

    def test_decisao_exige_regra_aprovada(self):
        from calibracao.services.trena_calculation import avaliar_conformidade as avaliar
        self.assertEqual(avaliar(1, 2, "erro"), "nao_avaliado")
        self.assertEqual(avaliar(None, 2, "erro", regra_aprovada=True), "nao_avaliado")
        self.assertEqual(avaliar(-2, 2, "erro", regra_aprovada=True), "conforme")
        self.assertEqual(avaliar(-3, 2, "erro", regra_aprovada=True), "nao_conforme")
        self.assertEqual(avaliar(1, 2, "intervalo", incerteza=1, regra_aprovada=True), "conforme")
        self.assertEqual(avaliar(2, 2, "intervalo", incerteza=1, regra_aprovada=True), "inconclusivo")
        self.assertEqual(avaliar(4, 2, "intervalo", incerteza=1, regra_aprovada=True), "nao_conforme")
        self.assertEqual(avaliar(2, 2, "banda", banda=1, regra_aprovada=True), "inconclusivo")
        with self.assertRaises(ValueError):
            avaliar(1, 2, "banda", banda=3, regra_aprovada=True)

    def test_correcoes_termica_tracao_e_referencia_nao_somam_duas_vezes(self):
        from calibracao.services.trena_calculation import (
            corrigir_referencia, compensacao_termica, compensacao_tracao,
        )
        self.assertEqual(corrigir_referencia("10", "0.002"), Decimal("10.002"))
        self.assertEqual(corrigir_referencia("10.002", "0.002", valor_ja_corrigido=True), Decimal("10.002"))
        self.assertEqual(compensacao_termica("10", "0.00001", "25", "20"), Decimal("0.00050"))
        self.assertEqual(compensacao_tracao("12", "10", "100", "2", "200"), Decimal("0.5"))

    def test_caso_aceitacao_referencia_5000_30_mm(self):
        """A referência corrigida produz erro +0,70 e correção -0,70 mm."""
        from calibracao.services.trena_calculation import modelo_trena

        nominal = modelo_trena(
            "fita_analogica", "5000.00", ["5001.00"], correcao_padrao="0.30"
        )
        ja_corrigida = modelo_trena(
            "fita_analogica", "5000.30", ["5001.00"], correcao_padrao="0.30",
            referencia_ja_corrigida=True,
        )
        for resultado in (nominal, ja_corrigida):
            self.assertEqual(resultado["referencia_corrigida"], Decimal("5000.30"))
            self.assertEqual(resultado["erro"], Decimal("0.70"))
            self.assertEqual(resultado["correcao"], Decimal("-0.70"))

    def test_modelos_nao_aplicam_tracao_ou_dilatacao_automaticamente_ao_laser(self):
        from calibracao.services.trena_calculation import modelo_trena
        resultado = modelo_trena(
            "laser", "10", ["10.1"], correcao_padrao="0.1",
            temperatura="40", temperatura_referencia="20",
            coeficiente_fita="0.00001", forca="100", forca_referencia="10",
            area_fita="2", modulo_elasticidade="200",
        )
        self.assertEqual(resultado["referencia_corrigida"], Decimal("10.1"))
        self.assertIsNone(resultado["compensacao_termica"])
        self.assertIsNone(resultado["compensacao_tracao"])
        self.assertEqual(resultado["erro"], Decimal("0.0"))

    def test_welch_satterthwaite_e_limites_assimetricos(self):
        from calibracao.services.trena_calculation import (
            graus_liberdade_welch_satterthwaite, avaliar_conformidade_limites,
        )
        self.assertAlmostEqual(graus_liberdade_welch_satterthwaite([3, 4], [10, 10]), Decimal("18.545994065281899"), places=9)
        self.assertEqual(avaliar_conformidade_limites(Decimal("0.5"), Decimal("-1"), Decimal("1"), "erro", regra_aprovada=True), "conforme")
        self.assertEqual(avaliar_conformidade_limites(Decimal("1.2"), Decimal("-1"), Decimal("1"), "intervalo", incerteza="0.1", regra_aprovada=True), "nao_conforme")
