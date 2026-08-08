"""Admin de Django para inspección de datos durante desarrollo."""
from django.contrib import admin
from .models import Tenant, CertificadoDigital, SecuenciaNCF, DocumentoECF, RegistroContingencia


@admin.register(Tenant)
class TenantAdmin(admin.ModelAdmin):
    list_display = ["rnc", "razon_social", "nombre_comercial", "ambiente", "activo"]
    list_filter = ["ambiente", "activo"]
    search_fields = ["rnc", "razon_social"]
    readonly_fields = ["created_at", "updated_at"]


@admin.register(CertificadoDigital)
class CertificadoDigitalAdmin(admin.ModelAdmin):
    list_display = ["tenant", "emisor_cn", "numero_serie", "estado", "fecha_vencimiento"]
    list_filter = ["estado", "tenant"]
    readonly_fields = [
        "certificado_cifrado", "password_cifrado",
        "emisor_cn", "numero_serie",
        "fecha_activacion", "fecha_vencimiento", "created_at",
    ]

    def has_add_permission(self, request):
        return False  # Los certificados se crean via código, no admin


@admin.register(SecuenciaNCF)
class SecuenciaNCFAdmin(admin.ModelAdmin):
    list_display = [
        "tenant", "tipo_documento", "rango_inicio", "rango_fin",
        "proximo_numero", "fecha_vencimiento", "activa",
    ]
    list_filter = ["tipo_documento", "activa", "tenant"]
    readonly_fields = ["proximo_numero"]


@admin.register(DocumentoECF)
class DocumentoECFAdmin(admin.ModelAdmin):
    list_display = [
        "tenant", "tipo_documento", "encf", "estado",
        "track_id", "creado_en",
    ]
    list_filter = ["estado", "tipo_documento", "tenant"]
    search_fields = ["encf", "track_id"]
    readonly_fields = [
        "xml_unsigned", "xml_signed",
        "track_id", "dgii_response",
        "creado_en", "firmado_en", "enviado_en",
        "aceptado_en", "rechazado_en", "contingencia_en",
    ]


@admin.register(RegistroContingencia)
class RegistroContingenciaAdmin(admin.ModelAdmin):
    list_display = ["tenant", "modalidad", "motivo", "entrada_en", "salida_en"]
    list_filter = ["modalidad", "motivo", "tenant"]
    search_fields = ["tenant__razon_social", "descripcion"]
    readonly_fields = ["created_at"]
