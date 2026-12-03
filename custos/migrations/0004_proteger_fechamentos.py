from django.db import migrations


def proteger(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("""CREATE TRIGGER custos_fechamento_imutavel
            BEFORE UPDATE OR DELETE ON custos_fechamentoeconomico
            FOR EACH ROW EXECUTE FUNCTION custos_preservar_historico()""")


def remover(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("DROP TRIGGER custos_fechamento_imutavel ON custos_fechamentoeconomico")


class Migration(migrations.Migration):
    dependencies = [("custos", "0003_atividade_categoriacusto_componentetarifa_and_more")]
    operations = [migrations.RunPython(proteger, remover)]

