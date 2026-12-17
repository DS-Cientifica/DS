from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("calibracao", "0075_trenaconfiguracaopadrao_and_more")]

    operations = [
        migrations.AddField(
            model_name="calibracaotrena", name="motivo_revisao",
            field=models.TextField(blank=True, help_text="Descreva a alteração e seu impacto. Obrigatório para criar uma nova revisão.", verbose_name="Motivo da revisão"),
        ),
        migrations.AddField(
            model_name="calibracaotrena", name="revisao_de",
            field=models.ForeignKey(blank=True, editable=False, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="revisoes", to="calibracao.calibracaotrena", verbose_name="Revisão do certificado"),
        ),
    ]
