from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("ecf_data", "0003_auditlog_userprofile")]

    operations = [
        migrations.AlterField(
            model_name="documentoecf",
            name="estado",
            field=models.CharField(
                choices=[
                    ("borrador", "Borrador"),
                    ("firmado", "Firmado"),
                    ("enviado", "Enviado a DGII"),
                    ("aceptado", "Aceptado"),
                    ("rechazado", "Rechazado"),
                    ("en_contingencia", "En Contingencia"),
                    ("observado", "Observado"),
                    ("anulado", "Anulado"),
                ],
                db_index=True,
                default="borrador",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="documentoecf",
            name="observado_en",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="documentoecf",
            name="anulado_en",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
