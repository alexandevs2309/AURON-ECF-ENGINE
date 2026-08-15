"""
Management command — genera el reporte fiscal 606 (compras) en TXT DGII.

Uso:
    python manage.py generar_reporte_606 --rnc 130123456 --periodo 202601 \
        --salida /tmp/606_202601.txt

Opciones:
    --rnc <RNC>             RNC del tenant que remite el reporte (obligatorio).
    --periodo <AAAAMM>      Período a reportar (obligatorio).
    --salida <ruta>         Ruta del archivo de salida. Si se omite, se
                            imprime el contenido en stdout.
    --sin-autogenerados     Excluye los e-CF tipo 41 autogenerados.
"""
from django.core.management.base import BaseCommand, CommandError

from ecf_data.models import Tenant


class Command(BaseCommand):
    help = "Genera el Formato 606 (Compras de Bienes y Servicios) en TXT DGII."

    def add_arguments(self, parser):
        parser.add_argument("--rnc", required=True, help="RNC del tenant remitente.")
        parser.add_argument("--periodo", required=True, help="Período a reportar, formato AAAAMM.")
        parser.add_argument("--salida", help="Ruta del archivo de salida (por defecto: stdout).")
        parser.add_argument("--sin-autogenerados", action="store_true",
                            help="Excluir e-CF tipo 41 autogenerados del reporte.")

    def handle(self, *args, **opts):
        from ecf_api.reportes_fiscales import PeriodoInvalido, generar_reporte_606_txt

        try:
            tenant = Tenant.objects.get(rnc=opts["rnc"])
        except Tenant.DoesNotExist:
            raise CommandError(f"No existe tenant con RNC '{opts['rnc']}'.")

        try:
            contenido = generar_reporte_606_txt(
                tenant, opts["periodo"],
                incluir_autogenerados=not opts["sin_autogenerados"],
            )
        except PeriodoInvalido as e:
            raise CommandError(str(e))

        if opts["salida"]:
            with open(opts["salida"], "w", encoding="utf-8") as archivo:
                archivo.write(contenido)
            self.stdout.write(self.style.SUCCESS(
                f"Reporte 606 de {opts['periodo']} generado en {opts['salida']}."
            ))
        else:
            self.stdout.write(contenido)
