from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection
from django.test import TransactionTestCase
from .models import OperacaoEconomica, Lancamento, EventoCusto
from .services import confirmar


class ConcorrenciaCustosTests(TransactionTestCase):
    def test_duas_confirmacoes_concorrentes_geram_um_evento(self):
        if connection.vendor != "postgresql":
            self.skipTest("Teste de bloqueios PostgreSQL")
        user = get_user_model().objects.create_superuser("concorrencia_custos", password="teste")
        op = OperacaoEconomica.objects.create(titulo="Concorrência")
        item = Lancamento.objects.create(operacao=op, descricao="Custo único", valor_unitario=Decimal("100"))
        barreira = Barrier(2)

        def executar():
            close_old_connections()
            try:
                usuario = get_user_model().objects.get(pk=user.pk)
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '10s'")
                barreira.wait(timeout=10)
                return confirmar(item.pk, usuario).pk
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futuros = [pool.submit(executar) for _ in range(2)]
            resultados = [f.result(timeout=30) for f in futuros]
        self.assertEqual(resultados, [item.pk, item.pk])
        self.assertEqual(EventoCusto.objects.filter(operacao=op, acao="confirmacao").count(), 1)
        self.assertEqual(Lancamento.objects.filter(operacao=op, estado="confirmado").count(), 1)

