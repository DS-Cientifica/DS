from django.db import migrations

TABLES = ("custos_orcamentoaprovado", "custos_eventocusto", "custos_simulacaopreco")


def proteger(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute("""
        CREATE FUNCTION custos_preservar_historico() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'Registro historico de custos imutavel; utilize revisao ou estorno';
        END; $$ LANGUAGE plpgsql;
        CREATE FUNCTION custos_preservar_confirmado() RETURNS trigger AS $$
        BEGIN
            IF OLD.estado = 'confirmado' THEN
                RAISE EXCEPTION 'Lancamento confirmado imutavel; utilize estorno';
            END IF;
            IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END; $$ LANGUAGE plpgsql;
        CREATE TRIGGER custos_lancamento_imutavel BEFORE UPDATE OR DELETE ON custos_lancamento
        FOR EACH ROW EXECUTE FUNCTION custos_preservar_confirmado();
    """)
    for table in TABLES:
        schema_editor.execute(f"""CREATE TRIGGER {table}_imutavel BEFORE UPDATE OR DELETE ON {table}
                                 FOR EACH ROW EXECUTE FUNCTION custos_preservar_historico()""")


def remover(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    for table in TABLES:
        schema_editor.execute(f"DROP TRIGGER {table}_imutavel ON {table}")
    schema_editor.execute("""
        DROP TRIGGER custos_lancamento_imutavel ON custos_lancamento;
        DROP FUNCTION custos_preservar_confirmado();
        DROP FUNCTION custos_preservar_historico();
    """)


class Migration(migrations.Migration):
    dependencies = [("custos", "0001_initial")]
    operations = [migrations.RunPython(proteger, remover)]

