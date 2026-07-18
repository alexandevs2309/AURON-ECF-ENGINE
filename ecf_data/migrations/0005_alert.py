from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("ecf_data", "0004_add_observado_anulado")]

    operations = [
        migrations.CreateModel(
            name="Alert",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("alert_type", models.CharField(choices=[("cert_expiring", "Certificado por vencer"), ("cert_expired", "Certificado vencido"), ("cert_revoked", "Certificado revocado"), ("dgii_down", "DGII fuera de servicio"), ("retry_exhausted", "Reintentos agotados"), ("invalid_signature", "Firma inválida"), ("repetitive_errors", "Errores repetitivos")], max_length=30)),
                ("severity", models.CharField(choices=[("critical", "Crítico"), ("warning", "Advertencia"), ("info", "Información")], default="warning", max_length=10)),
                ("title", models.CharField(max_length=200)),
                ("message", models.TextField()),
                ("resource_type", models.CharField(blank=True, default="", max_length=50)),
                ("resource_id", models.PositiveIntegerField(blank=True, null=True)),
                ("acknowledged", models.BooleanField(default=False)),
                ("acknowledged_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("tenant", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="alertas", to="ecf_data.tenant")),
            ],
            options={
                "verbose_name": "Alerta",
                "verbose_name_plural": "Alertas",
                "ordering": ["-created_at"],
            },
        ),
    ]
