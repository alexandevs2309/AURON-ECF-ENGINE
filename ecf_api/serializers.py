"""
Serializers para la API REST de e-CF.

Seguridad de certificados:
- El serializer de CertificadoDigital acepta certificado_p12 (base64)
  y password en texto plano. Se cifran inmediatamente con Fernet.
- NUNCA se devuelve el certificado descifrado ni la contraseña en
  las respuestas de la API.
"""
from django.contrib.auth.models import User
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from ecf_data.models import (
    CertificadoDigital,
    DocumentoECF,
    ModalidadContingencia,
    MotivoContingencia,
    SecuenciaNCF,
    Tenant,
    WebhookSubscription,
)


# ── Auth ─────────────────────────────────────────────────────────────

class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True)


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "email", "first_name", "last_name"]
        read_only_fields = ["id"]


# ── Tenant ───────────────────────────────────────────────────────────

class TenantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tenant
        fields = [
            "id", "rnc", "razon_social", "nombre_comercial",
            "direccion", "municipio", "provincia", "telefono", "correo",
            "ambiente", "activo", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


# ── CertificadoDigital ──────────────────────────────────────────────

class CertificadoDigitalSerializer(serializers.ModelSerializer):
    certificado_p12_b64 = serializers.CharField(
        write_only=True,
        help_text="Contenido del .p12 en base64.",
    )
    password = serializers.CharField(
        write_only=True,
        help_text="Contraseña del .p12 (se cifra con Fernet antes de guardar).",
    )

    class Meta:
        model = CertificadoDigital
        fields = [
            "id", "tenant", "certificado_p12_b64", "password",
            "emisor_cn", "numero_serie",
            "fecha_activacion", "fecha_vencimiento", "estado",
            "created_at",
        ]
        read_only_fields = [
            "id", "tenant", "emisor_cn", "numero_serie", "created_at",
        ]

    def validate_certificado_p12_b64(self, value):
        import base64
        try:
            decoded = base64.b64decode(value)
        except Exception:
            raise serializers.ValidationError("base64 inválido.")
        if len(decoded) < 100:
            raise serializers.ValidationError("El archivo parece demasiado pequeño para ser un .p12 válido.")
        return decoded

    def create(self, validated_data):
        p12_bytes = validated_data.pop("certificado_p12_b64")
        password = validated_data.pop("password")

        from ecf_data.models import encrypt_bytes, encrypt_text
        validated_data["certificado_cifrado"] = encrypt_bytes(p12_bytes)
        validated_data["password_cifrado"] = encrypt_text(password)

        # Intentar extraer metadatos del certificado
        try:
            from cryptography.hazmat.primitives.serialization import pkcs12
            from cryptography.x509 import ExtensionNotFound
            key, cert, chain = pkcs12.load_key_and_certificates(p12_bytes, password.encode())
            if cert:
                validated_data.setdefault("emisor_cn", cert.subject.rfc4514_string().split(",")[0].split("CN=")[-1].strip())
                validated_data.setdefault("numero_serie", str(cert.serial_number))
                validated_data.setdefault("fecha_activacion", cert.not_valid_before_utc)
                validated_data.setdefault("fecha_vencimiento", cert.not_valid_after_utc)
        except Exception:
            pass

        return super().create(validated_data)


class CertificadoDigitalReadSerializer(serializers.ModelSerializer):
    """Read-only serializer — nunca devuelve el certificado ni la contraseña."""

    class Meta:
        model = CertificadoDigital
        fields = [
            "id", "tenant",
            "emisor_cn", "numero_serie",
            "fecha_activacion", "fecha_vencimiento", "estado",
            "created_at",
        ]
        read_only_fields = fields


# ── SecuenciaNCF ────────────────────────────────────────────────────

class SecuenciaNCFSerializer(serializers.ModelSerializer):
    class Meta:
        model = SecuenciaNCF
        fields = [
            "id", "tenant", "tipo_documento",
            "rango_inicio", "rango_fin", "proximo_numero",
            "fecha_vencimiento", "activa",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "tenant", "created_at", "updated_at"]


class ReservarNumeroSerializer(serializers.Serializer):
    """Respuesta de la acción reservar_siguiente_numero."""
    numero_reservado = serializers.IntegerField()
    proximo_numero = serializers.IntegerField()
    agotada = serializers.BooleanField()


# ── DocumentoECF ────────────────────────────────────────────────────

class DocumentoECFSerializer(serializers.ModelSerializer):
    class Meta:
        model = DocumentoECF
        fields = [
            "id", "tenant", "tipo_documento", "encf", "estado",
            "track_id", "dgii_response",
            "fecha_emision", "creado_en", "firmado_en", "enviado_en",
            "aceptado_en", "rechazado_en", "contingencia_en",
            "observado_en", "anulado_en",
            "certificado",
        ]
        read_only_fields = [
            "id", "tenant", "estado", "track_id", "dgii_response",
            "creado_en", "firmado_en", "enviado_en",
            "aceptado_en", "rechazado_en", "contingencia_en",
            "observado_en", "anulado_en",
        ]


class DocumentoECFDetailSerializer(DocumentoECFSerializer):
    """Detalle — incluye xml_unsigned pero nunca xml_signed."""
    xml_unsigned_hex = serializers.SerializerMethodField()

    class Meta(DocumentoECFSerializer.Meta):
        fields = DocumentoECFSerializer.Meta.fields + [
            "xml_unsigned_hex",
        ]

    @extend_schema_field(serializers.CharField(help_text="XML unsigned en formato hexadecimal"))
    def get_xml_unsigned_hex(self, obj):
        if obj.xml_unsigned:
            return obj.xml_unsigned.hex()
        return None


class FirmarDocumentoSerializer(serializers.Serializer):
    """Input para la acción firmar."""
    certificado_id = serializers.IntegerField(
        help_text="ID del certificado a usar para firmar.",
    )


class EnviarDocumentoSerializer(serializers.Serializer):
    """Input para la acción enviar_a_dgii."""
    token = serializers.CharField(
        required=False, allow_blank=True, default="",
        help_text="Token de autenticación de la DGII (bearer). Si se omite, "
                  "el motor lo obtiene con el certificado del tenant.",
    )


class ConsultarEstadoSerializer(serializers.Serializer):
    """Input para consultar estado en DGII."""
    token = serializers.CharField(
        required=False, allow_blank=True, default="",
        help_text="Token de autenticación DGII (opcional, se auto-obtiene).",
    )


class AnularDocumentoSerializer(serializers.Serializer):
    """Input para anular un e-CF aceptado."""
    token = serializers.CharField(
        required=False, allow_blank=True, default="",
        help_text="Token de autenticación DGII (opcional, se auto-obtiene).",
    )
    motivo = serializers.CharField(
        max_length=200,
        help_text="Motivo de la anulación (obligatorio).",
    )


# ── Builder serializers (para construir XML vía API) ────────────────

def _validate_rnc(value, field_name: str) -> None:
    """Valida RNC/cédula si viene un valor no vacío. Lanza ValidationError."""
    from ecf_builder.validators import validar_rnc
    if value is None or str(value).strip() == "":
        return
    if not validar_rnc(str(value)):
        raise serializers.ValidationError(
            f"{field_name} no es un RNC o cédula dominicana válido."
        )


class ItemSerializer(serializers.Serializer):
    numero_linea = serializers.IntegerField()
    indicador_facturacion = serializers.IntegerField()
    nombre_item = serializers.CharField(max_length=200)
    indicador_bien_o_servicio = serializers.IntegerField()
    cantidad_item = serializers.CharField(max_length=30)
    precio_unitario_item = serializers.CharField(max_length=30)
    monto_item = serializers.CharField(max_length=30)
    descripcion_item = serializers.CharField(max_length=200, required=False, default=None)
    unidad_medida = serializers.IntegerField(required=False, default=None)
    descuento_monto = serializers.CharField(max_length=30, required=False, default=None)
    recargo_monto = serializers.CharField(max_length=30, required=False, default=None)


class FormaDePagoSerializer(serializers.Serializer):
    """Forma de pago dentro de TablaFormasPago (IdDoc 31/32/33)."""
    forma_pago = serializers.IntegerField(help_text="1-8 según catálogo DGII.")
    monto_pago = serializers.CharField(max_length=30, help_text="Decimal18 (ej. 100.00).")

    def validate_forma_pago(self, value):
        if not (1 <= value <= 8):
            raise serializers.ValidationError(
                "forma_pago debe estar entre 1 y 8 (catálogo DGII)."
            )
        return value

    def validate_monto_pago(self, value):
        from decimal import Decimal, InvalidOperation
        try:
            Decimal(str(value))
        except InvalidOperation:
            raise serializers.ValidationError("monto_pago debe ser un decimal válido.")
        return value


class ImpuestoAdicionalSerializer(serializers.Serializer):
    """Impuesto adicional distinto de ITBIS (ej. Propina Legal 001)."""
    tipo_impuesto = serializers.CharField(max_length=3)
    tasa_impuesto_adicional = serializers.CharField(max_length=30)
    monto_impuesto_selectivo_consumo_especifico = serializers.CharField(max_length=30, required=False, default=None)
    monto_impuesto_selectivo_consumo_advalorem = serializers.CharField(max_length=30, required=False, default=None)
    otros_impuestos_adicionales = serializers.CharField(max_length=30, required=False, default=None)


class TotalesSerializer(serializers.Serializer):
    monto_total = serializers.CharField(max_length=30)
    monto_gravado_total = serializers.CharField(max_length=30, required=False, default=None)
    monto_exento = serializers.CharField(max_length=30, required=False, default=None)
    total_itbis = serializers.CharField(max_length=30, required=False, default=None)
    monto_impuesto_adicional = serializers.CharField(max_length=30, required=False, default=None)
    impuestos_adicionales = ImpuestoAdicionalSerializer(many=True, required=False, default=None)
    valor_pagar = serializers.CharField(max_length=30, required=False, default=None)


class EmisorSerializer(serializers.Serializer):
    rnc_emisor = serializers.CharField(max_length=11)
    razon_social_emisor = serializers.CharField(max_length=150)
    direccion_emisor = serializers.CharField(max_length=200)
    fecha_emision = serializers.CharField(
        max_length=10,
        help_text="DD-MM-YYYY",
    )
    nombre_comercial = serializers.CharField(max_length=150, required=False, default=None)
    municipio = serializers.CharField(max_length=100, required=False, default=None)
    provincia = serializers.CharField(max_length=100, required=False, default=None)
    correo_emisor = serializers.EmailField(required=False, default=None)

    def validate_rnc_emisor(self, value):
        _validate_rnc(value, "rnc_emisor")
        return value

    def validate_municipio(self, value):
        from ecf_builder.validators import validar_codigo_dms
        if not validar_codigo_dms(value):
            raise serializers.ValidationError(
                "municipio debe ser un código DMS de 6 dígitos de la DGII "
                "(ej. 010101 para Santo Domingo de Guzmán)."
            )
        return value

    def validate_provincia(self, value):
        from ecf_builder.validators import validar_codigo_dms
        if not validar_codigo_dms(value):
            raise serializers.ValidationError(
                "provincia debe ser un código DMS de 6 dígitos de la DGII "
                "(ej. 010000 para Distrito Nacional)."
            )
        return value

    def validate_fecha_emision(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_emision debe ser DD-MM-YYYY.")
        return value


class CompradorSerializer(serializers.Serializer):
    rnc_comprador = serializers.CharField(max_length=11, required=False, default=None)
    razon_social_comprador = serializers.CharField(max_length=150, required=False, default=None)
    direccion_comprador = serializers.CharField(max_length=200, required=False, default=None)

    def validate_rnc_comprador(self, value):
        _validate_rnc(value, "rnc_comprador")
        return value


class InformacionReferenciaSerializer(serializers.Serializer):
    ncf_modificado = serializers.CharField(max_length=19)
    fecha_ncf_modificado = serializers.CharField(
        max_length=10,
        help_text="DD-MM-YYYY",
    )
    codigo_modificacion = serializers.IntegerField(
        help_text="1=Anula, 2=Corrige texto, 3=Corrige montos, 4=Reemplazo, 5=Ref. Consumo",
    )
    rnc_otro_contribuyente = serializers.CharField(max_length=11, required=False, default=None)
    razon_modificacion = serializers.CharField(max_length=90, required=False, default=None)

    def validate_rnc_otro_contribuyente(self, value):
        _validate_rnc(value, "rnc_otro_contribuyente")
        return value

    def validate_ncf_modificado(self, value):
        from ecf_builder.validators import validar_encf
        if not validar_encf(value):
            raise serializers.ValidationError(
                "ncf_modificado no tiene formato de e-NCF válido (E + 12 dígitos)."
            )
        return value

    def validate_fecha_ncf_modificado(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_ncf_modificado debe ser DD-MM-YYYY.")
        return value


class BuildECF31Serializer(serializers.Serializer):
    """Construye un e-CF tipo 31 (Factura de Crédito Fiscal)."""
    encf = serializers.CharField(max_length=13)
    tipo_ingresos = serializers.CharField(max_length=2)
    tipo_pago = serializers.IntegerField()
    fecha_vencimiento_secuencia = serializers.CharField(
        max_length=10,
        help_text="DD-MM-YYYY",
    )
    fecha_emision = serializers.CharField(max_length=10, help_text="DD-MM-YYYY")
    indicador_monto_gravado = serializers.IntegerField(
        required=False, default=1,
        help_text="1=montos incluyen ITBIS (todo-incluido), 0=no lo incluyen.",
    )
    emisor = EmisorSerializer()
    comprador = CompradorSerializer()
    totales = TotalesSerializer()
    items = ItemSerializer(many=True)
    formas_pago = FormaDePagoSerializer(many=True, required=False)

    def validate_encf(self, value):
        from ecf_builder.validators import validar_encf
        if not validar_encf(value, 31):
            raise serializers.ValidationError(
                "encf debe tener formato E+31+10 dígitos (E310000000001)."
            )
        return value

    def validate_tipo_pago(self, value):
        if value not in (1, 2, 3):
            raise serializers.ValidationError(
                "tipo_pago solo admite 1=Contado, 2=Crédito, 3=Gratuito. "
                "Para tarjetas/cheques use formas_pago (FormaPago 1-8)."
            )
        return value

    def validate_formas_pago(self, value):
        if value is not None and len(value) > 7:
            raise serializers.ValidationError(
                "TablaFormasPago admite máximo 7 formas de pago (XSD DGII)."
            )
        return value

    def validate_fecha_vencimiento_secuencia(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_vencimiento_secuencia debe ser DD-MM-YYYY.")
        return value


class BuildECF32Serializer(serializers.Serializer):
    """Construye un e-CF tipo 32 (Factura de Consumo)."""
    encf = serializers.CharField(max_length=13)
    tipo_ingresos = serializers.CharField(max_length=2)
    tipo_pago = serializers.IntegerField()
    fecha_emision = serializers.CharField(max_length=10, help_text="DD-MM-YYYY")
    indicador_monto_gravado = serializers.IntegerField(
        required=False, default=1,
        help_text="1=montos incluyen ITBIS (todo-incluido), 0=no lo incluyen.",
    )
    emisor = EmisorSerializer()
    comprador = CompradorSerializer()
    totales = TotalesSerializer()
    items = ItemSerializer(many=True)
    formas_pago = FormaDePagoSerializer(many=True, required=False)

    def validate_encf(self, value):
        from ecf_builder.validators import validar_encf
        if not validar_encf(value, 32):
            raise serializers.ValidationError(
                "encf debe tener formato E+32+10 dígitos (E320000000001)."
            )
        return value

    def validate_tipo_pago(self, value):
        if value not in (1, 2, 3):
            raise serializers.ValidationError(
                "tipo_pago solo admite 1=Contado, 2=Crédito, 3=Gratuito. "
                "Para tarjetas/cheques use formas_pago (FormaPago 1-8)."
            )
        return value

    def validate_formas_pago(self, value):
        if value is not None and len(value) > 7:
            raise serializers.ValidationError(
                "TablaFormasPago admite máximo 7 formas de pago (XSD DGII)."
            )
        return value


class BuildECF33Serializer(serializers.Serializer):
    """Construye un e-CF tipo 33 (Nota de Débito)."""
    encf = serializers.CharField(max_length=13)
    fecha_vencimiento_secuencia = serializers.CharField(max_length=10)
    fecha_emision = serializers.CharField(max_length=10, help_text="DD-MM-YYYY")
    indicador_monto_gravado = serializers.IntegerField(
        required=False, default=1,
        help_text="1=montos incluyen ITBIS (todo-incluido), 0=no lo incluyen.",
    )
    emisor = EmisorSerializer()
    totales = TotalesSerializer()
    items = ItemSerializer(many=True)
    informacion_referencia = InformacionReferenciaSerializer()
    formas_pago = FormaDePagoSerializer(many=True, required=False)

    def validate_encf(self, value):
        from ecf_builder.validators import validar_encf
        if not validar_encf(value, 33):
            raise serializers.ValidationError(
                "encf debe tener formato E+33+10 dígitos (E330000000001)."
            )
        return value

    def validate_formas_pago(self, value):
        if value is not None and len(value) > 7:
            raise serializers.ValidationError(
                "TablaFormasPago admite máximo 7 formas de pago (XSD DGII)."
            )
        return value


class BuildECF34Serializer(serializers.Serializer):
    """Construye un e-CF tipo 34 (Nota de Crédito)."""
    encf = serializers.CharField(max_length=13)
    indicador_nota_credito = serializers.IntegerField()
    fecha_emision = serializers.CharField(max_length=10, help_text="DD-MM-YYYY")
    indicador_monto_gravado = serializers.IntegerField(
        required=False, default=1,
        help_text="1=montos incluyen ITBIS (todo-incluido), 0=no lo incluyen.",
    )
    emisor = EmisorSerializer()
    totales = TotalesSerializer()
    items = ItemSerializer(many=True)
    informacion_referencia = InformacionReferenciaSerializer()

    def validate_encf(self, value):
        from ecf_builder.validators import validar_encf
        if not validar_encf(value, 34):
            raise serializers.ValidationError(
                "encf debe tener formato E+34+10 dígitos (E340000000001)."
            )
        return value


# ── Builder e-CF tipo 41 (Comprobante de Compras Electrónico) ─────────
#
# El e-CF 41 lo emite el contribuyente cuando ADQUIERE bienes o servicios
# de proveedores NO registrados (informales). El Emisor es el comprador
# real y la sección Comprador lleva los datos del proveedor.
# Estructura según XSD e-CF 41 v.1.0.xsd.

class Retencion41Serializer(serializers.Serializer):
    """Retención por ítem — OBLIGATORIA en e-CF 41.

    IndicadorAgenteRetencionoPercepcion (1|2) es obligatorio en el XSD.
    MontoISRRetenido aplica solo cuando IndicadorBienoServicio == 2.
    """
    indicador_agente_retencion_o_percepcion = serializers.IntegerField()
    monto_itbis_retenido = serializers.CharField(max_length=30, required=False, default=None)
    monto_isr_retenido = serializers.CharField(max_length=30, required=False, default=None)

    def validate_indicador_agente_retencion_o_percepcion(self, value):
        if value not in (1, 2):
            raise serializers.ValidationError(
                "indicador_agente_retencion_o_percepcion solo admite 1=Agente de "
                "retención, 2=Agente de percepción."
            )
        return value


class CodigosItemSerializer(serializers.Serializer):
    """Código de producto dentro de TablaCodigosItem (máx. 5 por ítem)."""
    tipo_codigo = serializers.CharField(max_length=14)
    codigo_item = serializers.CharField(max_length=35)


class SubDescuentoSerializer(serializers.Serializer):
    """Sub-descuento por ítem (TablaSubDescuento, máx. 12)."""
    tipo_sub_descuento = serializers.ChoiceField(choices=["$", "%"])
    sub_descuento_porcentaje = serializers.CharField(max_length=30, required=False, default=None)
    monto_sub_descuento = serializers.CharField(max_length=30, required=False, default=None)


class SubRecargoSerializer(serializers.Serializer):
    """Sub-recargo por ítem (TablaSubRecargo, máx. 12)."""
    tipo_sub_recargo = serializers.ChoiceField(choices=["$", "%"])
    sub_recargo_porcentaje = serializers.CharField(max_length=30, required=False, default=None)
    monto_sub_recargo = serializers.CharField(max_length=30, required=False, default=None)


class OtraMonedaDetalleSerializer(serializers.Serializer):
    """Montos en otra moneda a nivel de ítem (opcional)."""
    precio_otra_moneda = serializers.CharField(max_length=30, required=False, default=None)
    descuento_otra_moneda = serializers.CharField(max_length=30, required=False, default=None)
    recargo_otra_moneda = serializers.CharField(max_length=30, required=False, default=None)
    monto_item_otra_moneda = serializers.CharField(max_length=30, required=False, default=None)


class Item41Serializer(serializers.Serializer):
    """Ítem del DetallesItems en e-CF 41.

    A diferencia de 31/32, la Retencion es obligatoria por ítem (XSD
    minOccurs='1') y NO existe PrecioUnitarioReferencia.
    """
    numero_linea = serializers.IntegerField()
    indicador_facturacion = serializers.IntegerField()
    retencion = Retencion41Serializer()
    nombre_item = serializers.CharField(max_length=200)
    indicador_bien_o_servicio = serializers.IntegerField()
    cantidad_item = serializers.CharField(max_length=30)
    precio_unitario_item = serializers.CharField(max_length=30)
    monto_item = serializers.CharField(max_length=30)
    descripcion_item = serializers.CharField(max_length=200, required=False, default=None)
    unidad_medida = serializers.IntegerField(required=False, default=None)
    fecha_elaboracion = serializers.CharField(max_length=10, required=False, default=None)
    fecha_vencimiento_item = serializers.CharField(max_length=10, required=False, default=None)
    descuento_monto = serializers.CharField(max_length=30, required=False, default=None)
    recargo_monto = serializers.CharField(max_length=30, required=False, default=None)
    codigos_item = CodigosItemSerializer(many=True, required=False, default=None)
    sub_descuentos = SubDescuentoSerializer(many=True, required=False, default=None)
    sub_recargos = SubRecargoSerializer(many=True, required=False, default=None)
    otra_moneda_detalle = OtraMonedaDetalleSerializer(required=False, default=None)

    def validate_indicador_facturacion(self, value):
        if not (0 <= value <= 4):
            raise serializers.ValidationError("indicador_facturacion debe estar entre 0 y 4.")
        return value

    def validate_indicador_bien_o_servicio(self, value):
        if value not in (1, 2):
            raise serializers.ValidationError(
                "indicador_bien_o_servicio solo admite 1=Bien o 2=Servicio."
            )
        return value

    def validate_fecha_elaboracion(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_elaboracion debe ser DD-MM-YYYY.")
        return value

    def validate_fecha_vencimiento_item(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_vencimiento_item debe ser DD-MM-YYYY.")
        return value


class Comprador41Serializer(serializers.Serializer):
    """Comprador de e-CF 41 — datos del PROVEEDOR informal.

    RNCComprador y RazonSocialComprador son obligatorios (XSD minOccurs='1').
    """
    rnc_comprador = serializers.CharField(max_length=11)
    razon_social_comprador = serializers.CharField(max_length=150)
    contacto_comprador = serializers.CharField(max_length=200, required=False, default=None)
    correo_comprador = serializers.EmailField(required=False, default=None)
    direccion_comprador = serializers.CharField(max_length=200, required=False, default=None)
    municipio_comprador = serializers.CharField(max_length=100, required=False, default=None)
    provincia_comprador = serializers.CharField(max_length=100, required=False, default=None)
    codigo_interno_comprador = serializers.CharField(max_length=20, required=False, default=None)
    responsable_pago = serializers.CharField(max_length=100, required=False, default=None)
    informacion_adicional_comprador = serializers.CharField(max_length=200, required=False, default=None)

    def validate_rnc_comprador(self, value):
        _validate_rnc(value, "rnc_comprador")
        return value


class Totales41Serializer(serializers.Serializer):
    """Totales para e-CF 41 — sin MontoImpuestoAdicional/ImpuestosAdicionales
    (no existen en el XSD de tipo 41)."""
    monto_total = serializers.CharField(max_length=30)
    monto_gravado_total = serializers.CharField(max_length=30, required=False, default=None)
    monto_gravado_i1 = serializers.CharField(max_length=30, required=False, default=None)
    monto_gravado_i2 = serializers.CharField(max_length=30, required=False, default=None)
    monto_gravado_i3 = serializers.CharField(max_length=30, required=False, default=None)
    monto_exento = serializers.CharField(max_length=30, required=False, default=None)
    itbis1 = serializers.CharField(max_length=30, required=False, default=None)
    itbis2 = serializers.CharField(max_length=30, required=False, default=None)
    itbis3 = serializers.CharField(max_length=30, required=False, default=None)
    total_itbis = serializers.CharField(max_length=30, required=False, default=None)
    total_itbis1 = serializers.CharField(max_length=30, required=False, default=None)
    total_itbis2 = serializers.CharField(max_length=30, required=False, default=None)
    total_itbis3 = serializers.CharField(max_length=30, required=False, default=None)
    monto_periodo = serializers.CharField(max_length=30, required=False, default=None)
    saldo_anterior = serializers.CharField(max_length=30, required=False, default=None)
    monto_avance_pago = serializers.CharField(max_length=30, required=False, default=None)
    valor_pagar = serializers.CharField(max_length=30, required=False, default=None)
    total_itbis_retenido = serializers.CharField(max_length=30, required=False, default=None)
    total_isr_retencion = serializers.CharField(max_length=30, required=False, default=None)
    total_itbis_percepcion = serializers.CharField(max_length=30, required=False, default=None)
    total_isr_percepcion = serializers.CharField(max_length=30, required=False, default=None)


class OtraMonedaSerializer(serializers.Serializer):
    """OtraMoneda a nivel de Encabezado (tipo 41). Bloque completo opcional."""
    tipo_moneda = serializers.ChoiceField(
        choices=[
            "BRL", "CAD", "CHF", "CHY", "XDR", "DKK", "EUR", "GBP", "JPY",
            "NOK", "SCP", "SEK", "USD", "VEF", "HTG", "MXN", "COP",
        ],
        required=False,
    )
    tipo_cambio = serializers.CharField(max_length=30, required=False, default=None)
    monto_gravado_total_otra_moneda = serializers.CharField(max_length=30, required=False, default=None)
    monto_gravado1_otra_moneda = serializers.CharField(max_length=30, required=False, default=None)
    monto_gravado2_otra_moneda = serializers.CharField(max_length=30, required=False, default=None)
    monto_gravado3_otra_moneda = serializers.CharField(max_length=30, required=False, default=None)
    monto_exento_otra_moneda = serializers.CharField(max_length=30, required=False, default=None)
    total_itbis_otra_moneda = serializers.CharField(max_length=30, required=False, default=None)
    total_itbis1_otra_moneda = serializers.CharField(max_length=30, required=False, default=None)
    total_itbis2_otra_moneda = serializers.CharField(max_length=30, required=False, default=None)
    total_itbis3_otra_moneda = serializers.CharField(max_length=30, required=False, default=None)
    monto_total_otra_moneda = serializers.CharField(max_length=30, required=False, default=None)


class Subtotal41Serializer(serializers.Serializer):
    """Subtotal dentro de la sección Subtotales (tipo 41)."""
    numero_subtotal = serializers.IntegerField(required=False, default=None)
    descripcion_subtotal = serializers.CharField(max_length=150, required=False, allow_blank=True, default=None)
    orden = serializers.IntegerField(required=False, default=None)
    sub_total_monto_gravado_total = serializers.CharField(max_length=30, required=False, default=None)
    sub_total_monto_gravado_i1 = serializers.CharField(max_length=30, required=False, default=None)
    sub_total_monto_gravado_i2 = serializers.CharField(max_length=30, required=False, default=None)
    sub_total_monto_gravado_i3 = serializers.CharField(max_length=30, required=False, default=None)
    sub_tota_itbis = serializers.CharField(max_length=30, required=False, default=None)
    sub_tota_itbis1 = serializers.CharField(max_length=30, required=False, default=None)
    sub_tota_itbis2 = serializers.CharField(max_length=30, required=False, default=None)
    sub_tota_itbis3 = serializers.CharField(max_length=30, required=False, default=None)
    sub_total_impuesto_adicional = serializers.CharField(max_length=30, required=False, default=None)
    sub_total_exento = serializers.CharField(max_length=30, required=False, default=None)
    monto_sub_total = serializers.CharField(max_length=30, required=False, default=None)
    lineas = serializers.IntegerField(required=False, default=None)


class DescuentoRecargo41Serializer(serializers.Serializer):
    """Descuento o recargo a nivel de documento (tipo 41).

    IndicadorNorma1007 se acepta por compatibilidad pero NO se emite en el
    XML de tipo 41 (no existe en su XSD).
    """
    numero_linea = serializers.IntegerField()
    tipo_ajuste = serializers.ChoiceField(choices=["D", "R"])
    indicador_norma_1007 = serializers.IntegerField(required=False, default=None)
    descripcion_descuentoo_recargo = serializers.CharField(max_length=150, required=False, allow_blank=True, default=None)
    tipo_valor = serializers.ChoiceField(choices=["$", "%"])
    valor_descuentoo_recargo = serializers.CharField(max_length=30)
    monto_descuentoo_recargo = serializers.CharField(max_length=30, required=False, default=None)
    monto_descuentoo_recargo_otra_moneda = serializers.CharField(max_length=30, required=False, default=None)
    indicador_facturacion_descuentoo_recargo = serializers.ChoiceField(
        choices=[(1, 1), (2, 2), (3, 3), (4, 4)], required=False, default=None,
    )


class PaginaSerializer(serializers.Serializer):
    """Una página de la sección Paginacion (tipo 41)."""
    pagina_no = serializers.IntegerField(required=False, default=None)
    no_linea_desde = serializers.IntegerField(required=False, default=None)
    no_linea_hasta = serializers.IntegerField(required=False, default=None)
    subtotal_monto_gravado_pagina = serializers.CharField(max_length=30, required=False, default=None)
    subtotal_monto_gravado1_pagina = serializers.CharField(max_length=30, required=False, default=None)
    subtotal_monto_gravado2_pagina = serializers.CharField(max_length=30, required=False, default=None)
    subtotal_monto_gravado3_pagina = serializers.CharField(max_length=30, required=False, default=None)
    subtotal_exento_pagina = serializers.CharField(max_length=30, required=False, default=None)
    subtotal_itbis_pagina = serializers.CharField(max_length=30, required=False, default=None)
    subtotal_itbis1_pagina = serializers.CharField(max_length=30, required=False, default=None)
    subtotal_itbis2_pagina = serializers.CharField(max_length=30, required=False, default=None)
    subtotal_itbis3_pagina = serializers.CharField(max_length=30, required=False, default=None)
    monto_subtotal_pagina = serializers.CharField(max_length=30, required=False, default=None)


class BuildECF41Serializer(serializers.Serializer):
    """Construye un e-CF tipo 41 (Comprobante de Compras Electrónico).

    El Emisor es el comprador real; 'comprador' (obligatorio) lleva los
    datos del proveedor informal. La Retencion es obligatoria en cada ítem.
    """
    encf = serializers.CharField(max_length=13)
    fecha_vencimiento_secuencia = serializers.CharField(
        max_length=10,
        help_text="DD-MM-YYYY",
    )
    fecha_emision = serializers.CharField(max_length=10, help_text="DD-MM-YYYY")
    indicador_monto_gravado = serializers.IntegerField(
        required=False, default=1,
        help_text="1=montos incluyen ITBIS (todo-incluido), 0=no lo incluyen.",
    )
    tipo_pago = serializers.IntegerField(required=False, default=None)
    fecha_limite_pago = serializers.CharField(max_length=10, required=False, default=None)
    termino_pago = serializers.CharField(max_length=30, required=False, allow_blank=True, default=None)
    tipo_cuenta_pago = serializers.ChoiceField(
        choices=["CT", "AH", "OT"], required=False, default=None,
        help_text="CT=Cuenta corriente, AH=Ahorro, OT=Otro.",
    )
    numero_cuenta_pago = serializers.CharField(max_length=30, required=False, default=None)
    banco_pago = serializers.CharField(max_length=30, required=False, default=None)
    total_paginas = serializers.IntegerField(
        required=False, default=None,
        help_text="Solo si es mayor que 1 (XSD minExclusive='1').",
    )
    emisor = EmisorSerializer()
    comprador = Comprador41Serializer()
    totales = Totales41Serializer()
    items = Item41Serializer(many=True)
    otra_moneda = OtraMonedaSerializer(required=False, default=None)
    subtotales = Subtotal41Serializer(many=True, required=False, default=None)
    descuentos_o_recargos = DescuentoRecargo41Serializer(many=True, required=False, default=None)
    paginas = PaginaSerializer(many=True, required=False, default=None)
    informacion_referencia = InformacionReferenciaSerializer(required=False, default=None)
    formas_pago = FormaDePagoSerializer(many=True, required=False, default=None)

    def validate_encf(self, value):
        from ecf_builder.validators import validar_encf
        if not validar_encf(value, 41):
            raise serializers.ValidationError(
                "encf debe tener formato E+41+10 dígitos (E410000000001)."
            )
        return value

    def validate_tipo_pago(self, value):
        if value is not None and value not in (1, 2, 3):
            raise serializers.ValidationError(
                "tipo_pago solo admite 1=Contado, 2=Crédito, 3=Gratuito. "
                "Para tarjetas/cheques use formas_pago (FormaPago 1-8)."
            )
        return value

    def validate_formas_pago(self, value):
        if value is not None and len(value) > 7:
            raise serializers.ValidationError(
                "TablaFormasPago admite máximo 7 formas de pago (XSD DGII)."
            )
        return value

    def validate_total_paginas(self, value):
        if value is not None and value < 2:
            raise serializers.ValidationError(
                "total_paginas debe ser mayor que 1 (el XSD exige minExclusive='1'). "
                "Omítalo para documentos de una página."
            )
        return value

    def validate_fecha_vencimiento_secuencia(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_vencimiento_secuencia debe ser DD-MM-YYYY.")
        return value


class Item43Serializer(serializers.Serializer):
    """Ítem del DetallesItems en e-CF 43 (Gastos Menores).

    Regla DGII (nota 50): indicador_facturacion DEBE ser 4 (Exento). A
    diferencia de 41, NO tiene retencion ni descuento_monto/recargo_monto.
    """
    numero_linea = serializers.IntegerField()
    indicador_facturacion = serializers.IntegerField()
    nombre_item = serializers.CharField(max_length=200)
    indicador_bien_o_servicio = serializers.IntegerField()
    cantidad_item = serializers.CharField(max_length=30)
    precio_unitario_item = serializers.CharField(max_length=30)
    monto_item = serializers.CharField(max_length=30)
    descripcion_item = serializers.CharField(max_length=200, required=False, default=None)
    unidad_medida = serializers.IntegerField(required=False, default=None)
    codigos_item = CodigosItemSerializer(many=True, required=False, default=None)
    otra_moneda_detalle = OtraMonedaDetalleSerializer(required=False, default=None)

    def validate_indicador_facturacion(self, value):
        if value != 4:
            raise serializers.ValidationError(
                "indicador_facturacion debe ser 4 (Exento) en un e-CF 43 "
                "(nota DGII para tipos 43/44/47)."
            )
        return value

    def validate_indicador_bien_o_servicio(self, value):
        if value not in (1, 2):
            raise serializers.ValidationError(
                "indicador_bien_o_servicio solo admite 1=Bien o 2=Servicio."
            )
        return value


class Totales43Serializer(serializers.Serializer):
    """Totales para e-CF 43 — sin gravado/ITBIS/retenciones/percepciones.

    Solo los campos que existen en el XSD 43: MontoExento, MontoTotal (único
    obligatorio), MontoPeriodo, SaldoAnterior, MontoAvancePago, ValorPagar.
    """
    monto_total = serializers.CharField(max_length=30)
    monto_exento = serializers.CharField(max_length=30, required=False, default=None)
    monto_periodo = serializers.CharField(max_length=30, required=False, default=None)
    saldo_anterior = serializers.CharField(max_length=30, required=False, default=None)
    monto_avance_pago = serializers.CharField(max_length=30, required=False, default=None)
    valor_pagar = serializers.CharField(max_length=30, required=False, default=None)


class Subtotal43Serializer(serializers.Serializer):
    """Subtotal para e-CF 43 — solo los 6 campos del XSD 43."""
    numero_subtotal = serializers.IntegerField(required=False, default=None)
    descripcion_subtotal = serializers.CharField(max_length=150, required=False, allow_blank=True, default=None)
    orden = serializers.IntegerField(required=False, default=None)
    sub_total_exento = serializers.CharField(max_length=30, required=False, default=None)
    monto_sub_total = serializers.CharField(max_length=30, required=False, default=None)
    lineas = serializers.IntegerField(required=False, default=None)


class BuildECF43Serializer(serializers.Serializer):
    """Construye un e-CF tipo 43 (Gastos Menores Electrónico).

    NO tiene sección comprador (no existe en el XSD 43). Todos los ítems son
    exentos (IF=4). Solo aplica tipo_pago/total_paginas en IdDoc.
    """
    encf = serializers.CharField(max_length=13)
    fecha_vencimiento_secuencia = serializers.CharField(
        max_length=10,
        help_text="DD-MM-YYYY",
    )
    fecha_emision = serializers.CharField(max_length=10, help_text="DD-MM-YYYY")
    tipo_pago = serializers.IntegerField(required=False, default=None)
    total_paginas = serializers.IntegerField(
        required=False, default=None,
        help_text="Solo si es mayor que 1 (XSD minExclusive='1').",
    )
    emisor = EmisorSerializer()
    totales = Totales43Serializer()
    items = Item43Serializer(many=True)
    otra_moneda = OtraMonedaSerializer(required=False, default=None)
    subtotales = Subtotal43Serializer(many=True, required=False, default=None)
    paginas = PaginaSerializer(many=True, required=False, default=None)
    informacion_referencia = InformacionReferenciaSerializer(required=False, default=None)

    def validate_encf(self, value):
        from ecf_builder.validators import validar_encf
        if not validar_encf(value, 43):
            raise serializers.ValidationError(
                "encf debe tener formato E+43+10 dígitos (E430000000001)."
            )
        return value

    def validate_tipo_pago(self, value):
        if value is not None and value not in (1, 2, 3):
            raise serializers.ValidationError(
                "tipo_pago solo admite 1=Contado, 2=Crédito, 3=Gratuito."
            )
        return value

    def validate_total_paginas(self, value):
        if value is not None and value < 2:
            raise serializers.ValidationError(
                "total_paginas debe ser mayor que 1 (el XSD exige minExclusive='1'). "
                "Omítalo para documentos de una página."
            )
        return value

    def validate_fecha_vencimiento_secuencia(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_vencimiento_secuencia debe ser DD-MM-YYYY.")
        return value


class Comprador44Serializer(serializers.Serializer):
    """Comprador para e-CF 44 (Regímenes Especiales).

    RNCComprador es opcional. Si no tiene RNC, se usa IdentificadorExtranjero.
    RazonSocialComprador es obligatorio.
    """
    rnc_comprador = serializers.CharField(max_length=11, required=False, default=None)
    identificador_extranjero = serializers.CharField(max_length=20, required=False, default=None)
    razon_social_comprador = serializers.CharField(max_length=150)
    contacto_comprador = serializers.CharField(max_length=80, required=False, default=None)
    correo_comprador = serializers.EmailField(required=False, default=None)
    direccion_comprador = serializers.CharField(max_length=100, required=False, default=None)
    municipio_comprador = serializers.CharField(max_length=100, required=False, default=None)
    provincia_comprador = serializers.CharField(max_length=100, required=False, default=None)
    codigo_interno_comprador = serializers.CharField(max_length=20, required=False, default=None)
    informacion_adicional_comprador = serializers.CharField(max_length=150, required=False, default=None)

    def validate(self, attrs):
        if not attrs.get("rnc_comprador") and not attrs.get("identificador_extranjero"):
            raise serializers.ValidationError(
                "Debe proporcionar rnc_comprador o identificador_extranjero."
            )
        return attrs


class TransporteSerializer(serializers.Serializer):
    """Sección Transporte (opcional) para e-CF 44."""
    conductor = serializers.CharField(max_length=20, required=False, default=None)
    documento_transporte = serializers.CharField(max_length=20, required=False, default=None)
    ficha = serializers.CharField(max_length=10, required=False, default=None)
    placa = serializers.CharField(max_length=7, required=False, default=None)
    ruta_transporte = serializers.CharField(max_length=20, required=False, default=None)
    zona_transporte = serializers.CharField(max_length=20, required=False, default=None)
    numero_albaran = serializers.CharField(max_length=20, required=False, default=None)


class ImpuestoAdicionalItemSerializer(serializers.Serializer):
    """Impuesto adicional en TablaImpuestoAdicional por ítem (máx 2)."""
    tipo_impuesto = serializers.CharField(max_length=14)
    tasa_impuesto_adicional = serializers.CharField(max_length=30)
    otros_impuestos_adicionales = serializers.CharField(max_length=30)


class Item44Serializer(serializers.Serializer):
    """Ítem del DetallesItems en e-CF 44.

    NO tiene Retencion. SÍ tiene TablaImpuestoAdicional (máx 2).
    Incluye DescuentoMonto, TablaSubDescuento, RecargoMonto, TablaSubRecargo.
    IndicadorFacturacion debe ser 4 (Exento) — nota DGII 43/44/47.
    """
    numero_linea = serializers.IntegerField()
    indicador_facturacion = serializers.IntegerField()
    nombre_item = serializers.CharField(max_length=80)
    indicador_bien_o_servicio = serializers.IntegerField()
    cantidad_item = serializers.CharField(max_length=30)
    precio_unitario_item = serializers.CharField(max_length=30)
    monto_item = serializers.CharField(max_length=30)
    descripcion_item = serializers.CharField(max_length=1000, required=False, default=None)
    unidad_medida = serializers.IntegerField(required=False, default=None)
    fecha_elaboracion = serializers.CharField(max_length=10, required=False, default=None)
    fecha_vencimiento_item = serializers.CharField(max_length=10, required=False, default=None)
    descuento_monto = serializers.CharField(max_length=30, required=False, default=None)
    sub_descuentos = SubDescuentoSerializer(many=True, required=False, default=None)
    recargo_monto = serializers.CharField(max_length=30, required=False, default=None)
    sub_recargos = SubRecargoSerializer(many=True, required=False, default=None)
    impuestos_adicionales = ImpuestoAdicionalItemSerializer(many=True, required=False, default=None)
    codigos_item = CodigosItemSerializer(many=True, required=False, default=None)
    otra_moneda_detalle = OtraMonedaDetalleSerializer(required=False, default=None)

    def validate_indicador_facturacion(self, value):
        if value != 4:
            raise serializers.ValidationError(
                "indicador_facturacion debe ser 4 (Exento) en un e-CF 44 "
                "(nota DGII para tipos 43/44/47)."
            )
        return value

    def validate_indicador_bien_o_servicio(self, value):
        if value not in (1, 2):
            raise serializers.ValidationError(
                "indicador_bien_o_servicio solo admite 1=Bien o 2=Servicio."
            )
        return value

    def validate_fecha_elaboracion(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_elaboracion debe ser DD-MM-YYYY.")
        return value

    def validate_fecha_vencimiento_item(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_vencimiento_item debe ser DD-MM-YYYY.")
        return value


class Totales44Serializer(serializers.Serializer):
    """Totales para e-CF 44 — incluye ImpuestoAdicional."""
    monto_total = serializers.CharField(max_length=30)
    monto_gravado_total = serializers.CharField(max_length=30, required=False, default=None)
    monto_gravado_i1 = serializers.CharField(max_length=30, required=False, default=None)
    monto_gravado_i2 = serializers.CharField(max_length=30, required=False, default=None)
    monto_gravado_i3 = serializers.CharField(max_length=30, required=False, default=None)
    monto_exento = serializers.CharField(max_length=30, required=False, default=None)
    itbis1 = serializers.IntegerField(required=False, default=None)
    itbis2 = serializers.IntegerField(required=False, default=None)
    itbis3 = serializers.IntegerField(required=False, default=None)
    total_itbis = serializers.CharField(max_length=30, required=False, default=None)
    total_itbis1 = serializers.CharField(max_length=30, required=False, default=None)
    total_itbis2 = serializers.CharField(max_length=30, required=False, default=None)
    total_itbis3 = serializers.CharField(max_length=30, required=False, default=None)
    monto_no_facturable = serializers.CharField(max_length=30, required=False, default=None)
    monto_periodo = serializers.CharField(max_length=30, required=False, default=None)
    saldo_anterior = serializers.CharField(max_length=30, required=False, default=None)
    monto_avance_pago = serializers.CharField(max_length=30, required=False, default=None)
    valor_pagar = serializers.CharField(max_length=30, required=False, default=None)
    total_itbis_retenido = serializers.CharField(max_length=30, required=False, default=None)
    total_isr_retencion = serializers.CharField(max_length=30, required=False, default=None)
    total_itbis_percepcion = serializers.CharField(max_length=30, required=False, default=None)
    total_isr_percepcion = serializers.CharField(max_length=30, required=False, default=None)
    monto_impuesto_adicional = serializers.CharField(max_length=30, required=False, default=None)
    impuestos_adicionales = serializers.ListField(
        child=serializers.DictField(), required=False, default=None
    )


class Subtotal44Serializer(serializers.Serializer):
    """Subtotal para e-CF 44 — incluye SubTotalImpuestoAdicional."""
    numero_subtotal = serializers.IntegerField(required=False, default=None)
    descripcion_subtotal = serializers.CharField(max_length=40, required=False, allow_blank=True, default=None)
    orden = serializers.IntegerField(required=False, default=None)
    sub_total_impuesto_adicional = serializers.CharField(max_length=30, required=False, default=None)
    sub_total_exento = serializers.CharField(max_length=30, required=False, default=None)
    monto_sub_total = serializers.CharField(max_length=30, required=False, default=None)
    lineas = serializers.IntegerField(required=False, default=None)


class Pagina44Serializer(serializers.Serializer):
    """Página para e-CF 44 — incluye SubtotalImpuestoAdicionalPagina."""
    pagina_no = serializers.IntegerField(required=False, default=None)
    no_linea_desde = serializers.IntegerField(required=False, default=None)
    no_linea_hasta = serializers.IntegerField(required=False, default=None)
    subtotal_exento_pagina = serializers.CharField(max_length=30, required=False, default=None)
    subtotal_impuesto_adicional_pagina = serializers.CharField(max_length=30, required=False, default=None)
    monto_subtotal_pagina = serializers.CharField(max_length=30, required=False, default=None)
    subtotal_monto_no_facturable_pagina = serializers.CharField(max_length=30, required=False, default=None)


class BuildECF44Serializer(serializers.Serializer):
    """Construye un e-CF tipo 44 (Regímenes Especiales).

    Tiene Comprador obligatorio (RNC opcional + IdentificadorExtranjero).
    Transporte opcional. Ítems 100% exentos (IF=4).
    Totales con ImpuestoAdicional.
    """
    encf = serializers.CharField(max_length=13)
    fecha_vencimiento_secuencia = serializers.CharField(max_length=10, help_text="DD-MM-YYYY")
    fecha_emision = serializers.CharField(max_length=10, help_text="DD-MM-YYYY")
    indicador_envio_diferido = serializers.IntegerField(required=False, default=None)
    indicador_servicio_todo_incluido = serializers.IntegerField(required=False, default=None)
    tipo_ingresos = serializers.CharField(max_length=14, required=False, default=None)
    tipo_pago = serializers.IntegerField(required=False, default=1)
    fecha_limite_pago = serializers.CharField(max_length=10, required=False, default=None)
    termino_pago = serializers.CharField(max_length=30, required=False, allow_blank=True, default=None)
    formas_pago = serializers.ListField(
        child=serializers.DictField(), required=False, default=None
    )
    tipo_cuenta_pago = serializers.ChoiceField(choices=["CT", "AH", "OT"], required=False, default=None)
    numero_cuenta_pago = serializers.CharField(max_length=30, required=False, default=None)
    banco_pago = serializers.CharField(max_length=30, required=False, default=None)
    fecha_desde = serializers.CharField(max_length=10, required=False, default=None)
    fecha_hasta = serializers.CharField(max_length=10, required=False, default=None)
    total_paginas = serializers.IntegerField(required=False, default=None)
    emisor = EmisorSerializer()
    comprador = Comprador44Serializer()
    transporte = TransporteSerializer(required=False, default=None)
    totales = Totales44Serializer()
    items = Item44Serializer(many=True)
    otra_moneda = serializers.DictField(required=False, default=None)
    subtotales = Subtotal44Serializer(many=True, required=False, default=None)
    descuentos_o_recargos = DescuentoRecargo41Serializer(many=True, required=False, default=None)
    paginas = Pagina44Serializer(many=True, required=False, default=None)
    informacion_referencia = InformacionReferenciaSerializer(required=False, default=None)

    def validate_encf(self, value):
        from ecf_builder.validators import validar_encf
        if not validar_encf(value, 44):
            raise serializers.ValidationError(
                "encf debe tener formato E+44+10 dígitos (E440000000001)."
            )
        return value

    def validate_tipo_pago(self, value):
        if value is not None and value not in (1, 2, 3):
            raise serializers.ValidationError(
                "tipo_pago solo admite 1=Contado, 2=Crédito, 3=Gratuito."
            )
        return value

    def validate_tipo_cuenta_pago(self, value):
        if value is not None and value not in ("CT", "AH", "OT"):
            raise serializers.ValidationError(
                "tipo_cuenta_pago solo admite CT=Cuenta corriente, AH=Ahorro, OT=Otro."
            )
        return value

    def validate_total_paginas(self, value):
        if value is not None and value < 2:
            raise serializers.ValidationError(
                "total_paginas debe ser mayor que 1 (el XSD exige minExclusive='1'). "
                "Omítalo para documentos de una página."
            )
        return value

    def validate_fecha_vencimiento_secuencia(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_vencimiento_secuencia debe ser DD-MM-YYYY.")
        return value

    def validate_fecha_limite_pago(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_limite_pago debe ser DD-MM-YYYY.")
        return value

    def validate_fecha_desde(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_desde debe ser DD-MM-YYYY.")
        return value

    def validate_fecha_hasta(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_hasta debe ser DD-MM-YYYY.")
        return value


class Comprador45Serializer(serializers.Serializer):
    """Comprador para e-CF 45 (Gubernamental).

    RNCComprador y RazonSocialComprador son obligatorios.
    Incluye campos de entrega.
    """
    rnc_comprador = serializers.CharField(max_length=11)
    razon_social_comprador = serializers.CharField(max_length=150)
    contacto_comprador = serializers.CharField(max_length=80, required=False, default=None)
    correo_comprador = serializers.EmailField(required=False, default=None)
    direccion_comprador = serializers.CharField(max_length=100, required=False, default=None)
    municipio_comprador = serializers.CharField(max_length=100, required=False, default=None)
    provincia_comprador = serializers.CharField(max_length=100, required=False, default=None)
    fecha_entrega = serializers.CharField(max_length=10, required=False, default=None)
    contacto_entrega = serializers.CharField(max_length=100, required=False, default=None)
    direccion_entrega = serializers.CharField(max_length=100, required=False, default=None)
    telefono_adicional = serializers.CharField(max_length=20, required=False, default=None)
    fecha_orden_compra = serializers.CharField(max_length=10, required=False, default=None)
    numero_orden_compra = serializers.CharField(max_length=20, required=False, default=None)
    codigo_interno_comprador = serializers.CharField(max_length=20, required=False, default=None)
    responsable_pago = serializers.CharField(max_length=20, required=False, default=None)
    informacion_adicional_comprador = serializers.CharField(max_length=150, required=False, default=None)

    def validate_fecha_entrega(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_entrega debe ser DD-MM-YYYY.")
        return value

    def validate_fecha_orden_compra(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_orden_compra debe ser DD-MM-YYYY.")
        return value


class Item45Serializer(serializers.Serializer):
    """Ítem del DetallesItems en e-CF 45.

    Retencion OBLIGATORIA (como 41).
    """
    numero_linea = serializers.IntegerField()
    indicador_facturacion = serializers.IntegerField()
    retencion = Retencion41Serializer()
    nombre_item = serializers.CharField(max_length=80)
    indicador_bien_o_servicio = serializers.IntegerField()
    cantidad_item = serializers.CharField(max_length=30)
    precio_unitario_item = serializers.CharField(max_length=30)
    monto_item = serializers.CharField(max_length=30)
    descripcion_item = serializers.CharField(max_length=1000, required=False, default=None)
    unidad_medida = serializers.IntegerField(required=False, default=None)
    fecha_elaboracion = serializers.CharField(max_length=10, required=False, default=None)
    fecha_vencimiento_item = serializers.CharField(max_length=10, required=False, default=None)
    descuento_monto = serializers.CharField(max_length=30, required=False, default=None)
    sub_descuentos = SubDescuentoSerializer(many=True, required=False, default=None)
    recargo_monto = serializers.CharField(max_length=30, required=False, default=None)
    sub_recargos = SubRecargoSerializer(many=True, required=False, default=None)
    codigos_item = CodigosItemSerializer(many=True, required=False, default=None)
    otra_moneda_detalle = OtraMonedaDetalleSerializer(required=False, default=None)

    def validate_indicador_facturacion(self, value):
        if not (0 <= value <= 4):
            raise serializers.ValidationError("indicador_facturacion debe estar entre 0 y 4.")
        return value

    def validate_indicador_bien_o_servicio(self, value):
        if value not in (1, 2):
            raise serializers.ValidationError(
                "indicador_bien_o_servicio solo admite 1=Bien o 2=Servicio."
            )
        return value

    def validate_fecha_elaboracion(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_elaboracion debe ser DD-MM-YYYY.")
        return value

    def validate_fecha_vencimiento_item(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_vencimiento_item debe ser DD-MM-YYYY.")
        return value


class BuildECF45Serializer(serializers.Serializer):
    """Construye un e-CF tipo 45 (Gubernamental).

    Comprador obligatorio con RNC. Ítems con Retencion obligatoria.
    Subtotales/Paginación con gravado/ITBIS/ImpuestoAdicional.
    DescuentosORecargos con IndicadorNorma1007.
    """
    encf = serializers.CharField(max_length=13)
    fecha_vencimiento_secuencia = serializers.CharField(max_length=10, help_text="DD-MM-YYYY")
    fecha_emision = serializers.CharField(max_length=10, help_text="DD-MM-YYYY")
    indicador_envio_diferido = serializers.IntegerField(required=False, default=None)
    indicador_monto_gravado = serializers.IntegerField(required=False, default=None)
    indicador_servicio_todo_incluido = serializers.IntegerField(required=False, default=None)
    tipo_ingresos = serializers.CharField(max_length=14, required=False, default=None)
    tipo_pago = serializers.IntegerField(required=False, default=1)
    fecha_limite_pago = serializers.CharField(max_length=10, required=False, default=None)
    termino_pago = serializers.CharField(max_length=30, required=False, allow_blank=True, default=None)
    formas_pago = serializers.ListField(
        child=serializers.DictField(), required=False, default=None
    )
    tipo_cuenta_pago = serializers.ChoiceField(choices=["CT", "AH", "OT"], required=False, default=None)
    numero_cuenta_pago = serializers.CharField(max_length=30, required=False, default=None)
    banco_pago = serializers.CharField(max_length=30, required=False, default=None)
    fecha_desde = serializers.CharField(max_length=10, required=False, default=None)
    fecha_hasta = serializers.CharField(max_length=10, required=False, default=None)
    total_paginas = serializers.IntegerField(required=False, default=None)
    emisor = EmisorSerializer()
    comprador = Comprador45Serializer()
    totales = Totales41Serializer()  # Reutilizar 41 (completo con gravado/ITBIS/impuesto adicional)
    items = Item45Serializer(many=True)
    otra_moneda = serializers.DictField(required=False, default=None)
    subtotales = Subtotal41Serializer(many=True, required=False, default=None)
    descuentos_o_recargos = DescuentoRecargo41Serializer(many=True, required=False, default=None)
    paginas = PaginaSerializer(many=True, required=False, default=None)
    informacion_referencia = InformacionReferenciaSerializer(required=False, default=None)

    def validate_encf(self, value):
        from ecf_builder.validators import validar_encf
        if not validar_encf(value, 45):
            raise serializers.ValidationError(
                "encf debe tener formato E+45+10 dígitos (E450000000001)."
            )
        return value

    def validate_tipo_pago(self, value):
        if value is not None and value not in (1, 2, 3):
            raise serializers.ValidationError(
                "tipo_pago solo admite 1=Contado, 2=Crédito, 3=Gratuito."
            )
        return value

    def validate_tipo_cuenta_pago(self, value):
        if value is not None and value not in ("CT", "AH", "OT"):
            raise serializers.ValidationError(
                "tipo_cuenta_pago solo admite CT=Cuenta corriente, AH=Ahorro, OT=Otro."
            )
        return value

    def validate_total_paginas(self, value):
        if value is not None and value < 2:
            raise serializers.ValidationError(
                "total_paginas debe ser mayor que 1 (el XSD exige minExclusive='1'). "
                "Omítalo para documentos de una página."
            )
        return value

    def validate_fecha_vencimiento_secuencia(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_vencimiento_secuencia debe ser DD-MM-YYYY.")
        return value

    def validate_fecha_limite_pago(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_limite_pago debe ser DD-MM-YYYY.")
        return value

    def validate_fecha_desde(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_desde debe ser DD-MM-YYYY.")
        return value

    def validate_fecha_hasta(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_hasta debe ser DD-MM-YYYY.")
        return value


class Comprador46Serializer(serializers.Serializer):
    """Comprador para e-CF 46 (Exportaciones).

    RNCComprador opcional; si no tiene RNC se usa IdentificadorExtranjero.
    Incluye PaisComprador y campos de entrega.
    """
    rnc_comprador = serializers.CharField(max_length=11, required=False, default=None)
    identificador_extranjero = serializers.CharField(max_length=20, required=False, default=None)
    razon_social_comprador = serializers.CharField(max_length=150)
    contacto_comprador = serializers.CharField(max_length=80, required=False, default=None)
    correo_comprador = serializers.EmailField(required=False, default=None)
    direccion_comprador = serializers.CharField(max_length=100, required=False, default=None)
    municipio_comprador = serializers.CharField(max_length=100, required=False, default=None)
    provincia_comprador = serializers.CharField(max_length=100, required=False, default=None)
    pais_comprador = serializers.CharField(max_length=100, required=False, default=None)
    fecha_entrega = serializers.CharField(max_length=10, required=False, default=None)
    contacto_entrega = serializers.CharField(max_length=100, required=False, default=None)
    direccion_entrega = serializers.CharField(max_length=100, required=False, default=None)
    telefono_adicional = serializers.CharField(max_length=20, required=False, default=None)
    fecha_orden_compra = serializers.CharField(max_length=10, required=False, default=None)
    numero_orden_compra = serializers.CharField(max_length=20, required=False, default=None)
    codigo_interno_comprador = serializers.CharField(max_length=20, required=False, default=None)
    responsable_pago = serializers.CharField(max_length=20, required=False, default=None)
    informacion_adicional_comprador = serializers.CharField(max_length=150, required=False, default=None)

    def validate_fecha_entrega(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_entrega debe ser DD-MM-YYYY.")
        return value

    def validate_fecha_orden_compra(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_orden_compra debe ser DD-MM-YYYY.")
        return value

    def validate(self, attrs):
        if not attrs.get("rnc_comprador") and not attrs.get("identificador_extranjero"):
            raise serializers.ValidationError(
                "Debe proporcionar rnc_comprador o identificador_extranjero."
            )
        return attrs


class InformacionesAdicionalesSerializer(serializers.Serializer):
    """InformacionesAdicionales para e-CF 46 (Exportaciones)."""
    fecha_embarque = serializers.CharField(max_length=10, required=False, default=None)
    numero_embarque = serializers.CharField(max_length=20, required=False, default=None)
    numero_contenedor = serializers.CharField(max_length=20, required=False, default=None)
    numero_referencia = serializers.CharField(max_length=20, required=False, default=None)
    nombre_puerto_embarque = serializers.CharField(max_length=100, required=False, default=None)
    condiciones_entrega = serializers.CharField(max_length=30, required=False, default=None)
    total_fob = serializers.CharField(max_length=30, required=False, default=None)
    seguro = serializers.CharField(max_length=30, required=False, default=None)
    flete = serializers.CharField(max_length=30, required=False, default=None)
    otros_gastos = serializers.CharField(max_length=30, required=False, default=None)
    total_cif = serializers.CharField(max_length=30, required=False, default=None)
    regimen_aduanero = serializers.CharField(max_length=100, required=False, default=None)
    nombre_puerto_salida = serializers.CharField(max_length=100, required=False, default=None)
    nombre_puerto_desembarque = serializers.CharField(max_length=100, required=False, default=None)
    peso_bruto = serializers.CharField(max_length=30, required=False, default=None)
    peso_neto = serializers.CharField(max_length=30, required=False, default=None)
    unidad_peso_bruto = serializers.IntegerField(required=False, default=None)
    unidad_peso_neto = serializers.IntegerField(required=False, default=None)
    cantidad_bulto = serializers.CharField(max_length=30, required=False, default=None)
    unidad_bulto = serializers.IntegerField(required=False, default=None)
    volumen_bulto = serializers.CharField(max_length=30, required=False, default=None)
    unidad_volumen = serializers.IntegerField(required=False, default=None)

    def validate_fecha_embarque(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_embarque debe ser DD-MM-YYYY.")
        return value


class Transporte46Serializer(serializers.Serializer):
    """Sección Transporte para e-CF 46 (Exportaciones)."""
    via_transporte = serializers.ChoiceField(
        choices=["01", "02", "03"], required=False, default=None,
        help_text="01=Terrestre, 02=Marítimo, 03=Aérea.",
    )
    pais_origen = serializers.CharField(max_length=100, required=False, default=None)
    direccion_destino = serializers.CharField(max_length=100, required=False, default=None)
    pais_destino = serializers.CharField(max_length=100, required=False, default=None)
    rnc_identificacion_compania_transportista = serializers.CharField(max_length=20, required=False, default=None)
    nombre_compania_transportista = serializers.CharField(max_length=100, required=False, default=None)
    numero_viaje = serializers.CharField(max_length=30, required=False, default=None)
    conductor = serializers.CharField(max_length=20, required=False, default=None)
    documento_transporte = serializers.CharField(max_length=20, required=False, default=None)
    ficha = serializers.CharField(max_length=10, required=False, default=None)
    placa = serializers.CharField(max_length=7, required=False, default=None)
    ruta_transporte = serializers.CharField(max_length=20, required=False, default=None)
    zona_transporte = serializers.CharField(max_length=20, required=False, default=None)
    numero_albaran = serializers.CharField(max_length=20, required=False, default=None)


class MineriaSerializer(serializers.Serializer):
    """Sección Mineria (opcional) por ítem en e-CF 46."""
    peso_neto_kilogramo = serializers.CharField(max_length=30, required=False, default=None)
    peso_neto_mineria = serializers.CharField(max_length=30, required=False, default=None)
    tipo_afiliacion = serializers.ChoiceField(
        choices=[(1, "Afiliada"), (2, "No afiliada")], required=False, default=None,
    )
    liquidacion = serializers.ChoiceField(
        choices=[(1, "Provisional"), (2, "Final")], required=False, default=None,
    )


class Item46Serializer(serializers.Serializer):
    """Ítem del DetallesItems en e-CF 46.

    SIN Retencion y SIN TablaImpuestoAdicional (no existen en el XSD 46).
    CON sección Mineria (opcional).
    """
    numero_linea = serializers.IntegerField()
    indicador_facturacion = serializers.IntegerField()
    nombre_item = serializers.CharField(max_length=80)
    indicador_bien_o_servicio = serializers.IntegerField()
    cantidad_item = serializers.CharField(max_length=30)
    precio_unitario_item = serializers.CharField(max_length=30)
    monto_item = serializers.CharField(max_length=30)
    descripcion_item = serializers.CharField(max_length=1000, required=False, default=None)
    unidad_medida = serializers.IntegerField(required=False, default=None)
    fecha_elaboracion = serializers.CharField(max_length=10, required=False, default=None)
    fecha_vencimiento_item = serializers.CharField(max_length=10, required=False, default=None)
    descuento_monto = serializers.CharField(max_length=30, required=False, default=None)
    sub_descuentos = SubDescuentoSerializer(many=True, required=False, default=None)
    recargo_monto = serializers.CharField(max_length=30, required=False, default=None)
    sub_recargos = SubRecargoSerializer(many=True, required=False, default=None)
    codigos_item = CodigosItemSerializer(many=True, required=False, default=None)
    mineria = MineriaSerializer(required=False, default=None)
    otra_moneda_detalle = OtraMonedaDetalleSerializer(required=False, default=None)

    def validate_indicador_facturacion(self, value):
        if not (0 <= value <= 4):
            raise serializers.ValidationError("indicador_facturacion debe estar entre 0 y 4.")
        return value

    def validate_indicador_bien_o_servicio(self, value):
        if value not in (1, 2):
            raise serializers.ValidationError(
                "indicador_bien_o_servicio solo admite 1=Bien o 2=Servicio."
            )
        return value

    def validate_fecha_elaboracion(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_elaboracion debe ser DD-MM-YYYY.")
        return value

    def validate_fecha_vencimiento_item(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_vencimiento_item debe ser DD-MM-YYYY.")
        return value


class Totales46Serializer(serializers.Serializer):
    """Totales para e-CF 46 — con MontoGravadoI3/ITBIS3 (sin ITBIS1/2)."""
    monto_total = serializers.CharField(max_length=30)
    monto_gravado_total = serializers.CharField(max_length=30, required=False, default=None)
    monto_gravado_i3 = serializers.CharField(max_length=30, required=False, default=None)
    itbis3 = serializers.CharField(max_length=30, required=False, default=None)
    total_itbis = serializers.CharField(max_length=30, required=False, default=None)
    total_itbis3 = serializers.CharField(max_length=30, required=False, default=None)
    monto_exento = serializers.CharField(max_length=30, required=False, default=None)
    monto_no_facturable = serializers.CharField(max_length=30, required=False, default=None)
    monto_periodo = serializers.CharField(max_length=30, required=False, default=None)
    saldo_anterior = serializers.CharField(max_length=30, required=False, default=None)
    monto_avance_pago = serializers.CharField(max_length=30, required=False, default=None)
    valor_pagar = serializers.CharField(max_length=30, required=False, default=None)


class Subtotal46Serializer(serializers.Serializer):
    """Subtotal para e-CF 46 — con gravado/ITBIS3 (sin ITBIS1/2)."""
    numero_subtotal = serializers.IntegerField(required=False, default=None)
    descripcion_subtotal = serializers.CharField(max_length=150, required=False, allow_blank=True, default=None)
    orden = serializers.IntegerField(required=False, default=None)
    sub_total_monto_gravado_total = serializers.CharField(max_length=30, required=False, default=None)
    sub_total_monto_gravado_i3 = serializers.CharField(max_length=30, required=False, default=None)
    sub_tota_itbis = serializers.CharField(max_length=30, required=False, default=None)
    sub_tota_itbis3 = serializers.CharField(max_length=30, required=False, default=None)
    monto_sub_total = serializers.CharField(max_length=30, required=False, default=None)
    lineas = serializers.IntegerField(required=False, default=None)


class Pagina46Serializer(serializers.Serializer):
    """Página para e-CF 46 — con gravado/ITBIS3 (sin ITBIS1/2)."""
    pagina_no = serializers.IntegerField(required=False, default=None)
    no_linea_desde = serializers.IntegerField(required=False, default=None)
    no_linea_hasta = serializers.IntegerField(required=False, default=None)
    subtotal_monto_gravado_pagina = serializers.CharField(max_length=30, required=False, default=None)
    subtotal_monto_gravado3_pagina = serializers.CharField(max_length=30, required=False, default=None)
    subtotal_itbis_pagina = serializers.CharField(max_length=30, required=False, default=None)
    subtotal_itbis3_pagina = serializers.CharField(max_length=30, required=False, default=None)
    monto_subtotal_pagina = serializers.CharField(max_length=30, required=False, default=None)
    subtotal_monto_no_facturable_pagina = serializers.CharField(max_length=30, required=False, default=None)


class BuildECF46Serializer(serializers.Serializer):
    """Construye un e-CF tipo 46 (Exportaciones).

    Comprador con RNC opcional o IdentificadorExtranjero (obligatorio).
    InformacionesAdicionales y Transporte opcionales. Ítems SIN Retencion,
    CON Mineria opcional. Totales con ITBIS3 (MontoGravadoI3/ITBIS3).
    DescuentosORecargos sin IndicadorNorma1007.
    """
    encf = serializers.CharField(max_length=13)
    fecha_vencimiento_secuencia = serializers.CharField(max_length=10, help_text="DD-MM-YYYY")
    fecha_emision = serializers.CharField(max_length=10, help_text="DD-MM-YYYY")
    indicador_envio_diferido = serializers.IntegerField(required=False, default=None)
    tipo_ingresos = serializers.CharField(max_length=14)
    tipo_pago = serializers.IntegerField(required=False, default=1)
    fecha_limite_pago = serializers.CharField(max_length=10, required=False, default=None)
    termino_pago = serializers.CharField(max_length=30, required=False, allow_blank=True, default=None)
    formas_pago = serializers.ListField(
        child=serializers.DictField(), required=False, default=None
    )
    tipo_cuenta_pago = serializers.ChoiceField(choices=["CT", "AH", "OT"], required=False, default=None)
    numero_cuenta_pago = serializers.CharField(max_length=30, required=False, default=None)
    banco_pago = serializers.CharField(max_length=30, required=False, default=None)
    fecha_desde = serializers.CharField(max_length=10, required=False, default=None)
    fecha_hasta = serializers.CharField(max_length=10, required=False, default=None)
    total_paginas = serializers.IntegerField(required=False, default=None)
    emisor = EmisorSerializer()
    comprador = Comprador46Serializer()
    informaciones_adicionales = InformacionesAdicionalesSerializer(required=False, default=None)
    transporte = Transporte46Serializer(required=False, default=None)
    totales = Totales46Serializer()
    items = Item46Serializer(many=True)
    otra_moneda = serializers.DictField(required=False, default=None)
    subtotales = Subtotal46Serializer(many=True, required=False, default=None)
    descuentos_o_recargos = DescuentoRecargo41Serializer(many=True, required=False, default=None)
    paginas = Pagina46Serializer(many=True, required=False, default=None)
    informacion_referencia = InformacionReferenciaSerializer(required=False, default=None)

    def validate_encf(self, value):
        from ecf_builder.validators import validar_encf
        if not validar_encf(value, 46):
            raise serializers.ValidationError(
                "encf debe tener formato E+46+10 dígitos (E460000000001)."
            )
        return value

    def validate_tipo_pago(self, value):
        if value is not None and value not in (1, 2, 3):
            raise serializers.ValidationError(
                "tipo_pago solo admite 1=Contado, 2=Crédito, 3=Gratuito."
            )
        return value

    def validate_tipo_cuenta_pago(self, value):
        if value is not None and value not in ("CT", "AH", "OT"):
            raise serializers.ValidationError(
                "tipo_cuenta_pago solo admite CT=Cuenta corriente, AH=Ahorro, OT=Otro."
            )
        return value

    def validate_total_paginas(self, value):
        if value is not None and value < 2:
            raise serializers.ValidationError(
                "total_paginas debe ser mayor que 1 (el XSD exige minExclusive='1'). "
                "Omítalo para documentos de una página."
            )
        return value

    def validate_fecha_vencimiento_secuencia(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_vencimiento_secuencia debe ser DD-MM-YYYY.")
        return value

    def validate_fecha_limite_pago(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_limite_pago debe ser DD-MM-YYYY.")
        return value

    def validate_fecha_desde(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_desde debe ser DD-MM-YYYY.")
        return value

    def validate_fecha_hasta(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_hasta debe ser DD-MM-YYYY.")
        return value


class Comprador47Serializer(serializers.Serializer):
    """Comprador para e-CF 47 (Pagos al Exterior) — opcional.

    Solo IdentificadorExtranjero y RazonSocialComprador existen en el XSD 47.
    """
    identificador_extranjero = serializers.CharField(max_length=20, required=False, default=None)
    razon_social_comprador = serializers.CharField(max_length=150, required=False, default=None)


class Transporte47Serializer(serializers.Serializer):
    """Sección Transporte para e-CF 47 — solo PaisDestino."""
    pais_destino = serializers.CharField(max_length=100, required=False, default=None)


class Item47Serializer(serializers.Serializer):
    """Ítem del DetallesItems en e-CF 47.

    Retencion OBLIGATORIA (IndicadorAgenteRetencionoPercepcion +
    MontoISRRetenido). IndicadorFacturacion debe ser 4 (Exento) — nota DGII
    para tipos 43/44/47. Solo admite servicios (IndicadorBienoServicio=2).
    """
    numero_linea = serializers.IntegerField()
    indicador_facturacion = serializers.IntegerField()
    retencion = Retencion41Serializer()
    nombre_item = serializers.CharField(max_length=80)
    indicador_bien_o_servicio = serializers.IntegerField()
    cantidad_item = serializers.CharField(max_length=30)
    precio_unitario_item = serializers.CharField(max_length=30)
    monto_item = serializers.CharField(max_length=30)
    descripcion_item = serializers.CharField(max_length=1000, required=False, default=None)
    unidad_medida = serializers.IntegerField(required=False, default=None)
    codigos_item = CodigosItemSerializer(many=True, required=False, default=None)
    otra_moneda_detalle = OtraMonedaDetalleSerializer(required=False, default=None)

    def validate_indicador_facturacion(self, value):
        if value != 4:
            raise serializers.ValidationError(
                "indicador_facturacion debe ser 4 (Exento) en un e-CF 47 "
                "(nota DGII para tipos 43/44/47)."
            )
        return value

    def validate_indicador_bien_o_servicio(self, value):
        if value != 2:
            raise serializers.ValidationError(
                "indicador_bien_o_servicio debe ser 2 (Servicio) en un e-CF 47 "
                "(solo servicios a no residentes)."
            )
        return value


class Totales47Serializer(serializers.Serializer):
    """Totales para e-CF 47 — exento + TotalISRRetencion."""
    monto_total = serializers.CharField(max_length=30)
    monto_exento = serializers.CharField(max_length=30, required=False, default=None)
    monto_periodo = serializers.CharField(max_length=30, required=False, default=None)
    saldo_anterior = serializers.CharField(max_length=30, required=False, default=None)
    monto_avance_pago = serializers.CharField(max_length=30, required=False, default=None)
    valor_pagar = serializers.CharField(max_length=30, required=False, default=None)
    total_isr_retencion = serializers.CharField(max_length=30, required=False, default=None)


class Subtotal47Serializer(serializers.Serializer):
    """Subtotal para e-CF 47 — solo exento + total."""
    numero_subtotal = serializers.IntegerField(required=False, default=None)
    descripcion_subtotal = serializers.CharField(max_length=150, required=False, allow_blank=True, default=None)
    orden = serializers.IntegerField(required=False, default=None)
    sub_total_exento = serializers.CharField(max_length=30, required=False, default=None)
    monto_sub_total = serializers.CharField(max_length=30, required=False, default=None)
    lineas = serializers.IntegerField(required=False, default=None)


class Pagina47Serializer(serializers.Serializer):
    """Página para e-CF 47 — solo exento + total."""
    pagina_no = serializers.IntegerField(required=False, default=None)
    no_linea_desde = serializers.IntegerField(required=False, default=None)
    no_linea_hasta = serializers.IntegerField(required=False, default=None)
    subtotal_exento_pagina = serializers.CharField(max_length=30, required=False, default=None)
    monto_subtotal_pagina = serializers.CharField(max_length=30, required=False, default=None)


class BuildECF47Serializer(serializers.Serializer):
    """Construye un e-CF tipo 47 (Pagos al Exterior).

    Comprador y Transporte opcionales. Ítems exentos (IF=4) con Retencion de
    ISR obligatoria. Totales sin gravado/ITBIS: MontoExento + MontoTotal +
    TotalISRRetencion.
    """
    encf = serializers.CharField(max_length=13)
    fecha_vencimiento_secuencia = serializers.CharField(max_length=10, help_text="DD-MM-YYYY")
    fecha_emision = serializers.CharField(max_length=10, help_text="DD-MM-YYYY")
    tipo_pago = serializers.IntegerField(required=False, default=None)
    fecha_limite_pago = serializers.CharField(max_length=10, required=False, default=None)
    termino_pago = serializers.CharField(max_length=30, required=False, allow_blank=True, default=None)
    formas_pago = serializers.ListField(
        child=serializers.DictField(), required=False, default=None
    )
    tipo_cuenta_pago = serializers.ChoiceField(choices=["CT", "AH", "OT"], required=False, default=None)
    numero_cuenta_pago = serializers.CharField(max_length=30, required=False, default=None)
    banco_pago = serializers.CharField(max_length=30, required=False, default=None)
    fecha_desde = serializers.CharField(max_length=10, required=False, default=None)
    fecha_hasta = serializers.CharField(max_length=10, required=False, default=None)
    total_paginas = serializers.IntegerField(required=False, default=None)
    emisor = EmisorSerializer()
    comprador = Comprador47Serializer(required=False, default=None)
    transporte = Transporte47Serializer(required=False, default=None)
    totales = Totales47Serializer()
    items = Item47Serializer(many=True)
    otra_moneda = serializers.DictField(required=False, default=None)
    subtotales = Subtotal47Serializer(many=True, required=False, default=None)
    paginas = Pagina47Serializer(many=True, required=False, default=None)
    informacion_referencia = InformacionReferenciaSerializer(required=False, default=None)

    def validate_encf(self, value):
        from ecf_builder.validators import validar_encf
        if not validar_encf(value, 47):
            raise serializers.ValidationError(
                "encf debe tener formato E+47+10 dígitos (E470000000001)."
            )
        return value

    def validate_tipo_pago(self, value):
        if value is not None and value not in (1, 2, 3):
            raise serializers.ValidationError(
                "tipo_pago solo admite 1=Contado, 2=Crédito, 3=Gratuito."
            )
        return value

    def validate_tipo_cuenta_pago(self, value):
        if value is not None and value not in ("CT", "AH", "OT"):
            raise serializers.ValidationError(
                "tipo_cuenta_pago solo admite CT=Cuenta corriente, AH=Ahorro, OT=Otro."
            )
        return value

    def validate_total_paginas(self, value):
        if value is not None and value < 2:
            raise serializers.ValidationError(
                "total_paginas debe ser mayor que 1 (el XSD exige minExclusive='1'). "
                "Omítalo para documentos de una página."
            )
        return value

    def validate_fecha_vencimiento_secuencia(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_vencimiento_secuencia debe ser DD-MM-YYYY.")
        return value

    def validate_fecha_limite_pago(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_limite_pago debe ser DD-MM-YYYY.")
        return value

    def validate_fecha_desde(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_desde debe ser DD-MM-YYYY.")
        return value

    def validate_fecha_hasta(self, value):
        from ecf_builder.validators import validar_fecha_dd_mm_yyyy
        if value is not None and not validar_fecha_dd_mm_yyyy(value):
            raise serializers.ValidationError("fecha_hasta debe ser DD-MM-YYYY.")
        return value


# ── RFCE ─────────────────────────────────────────────────────────────

class RFCEDocumentoSerializer(serializers.Serializer):
    """Input para la acción rfce (enviar tipo 32 como RFCE)."""
    token = serializers.CharField(
        required=False, allow_blank=True, default="",
        help_text="Token de autenticación de la DGII (opcional, se auto-obtiene).",
    )


# ── Anulación de rangos de e-NCF (servicio ANECF DGII) ───────────────

class RangoAnulacionSerializer(serializers.Serializer):
    """Un rango de e-NCF consecutivos (del mismo tipo) a anular."""
    tipo_ecf = serializers.IntegerField(
        help_text="Tipo e-CF de los e-NCF a anular (31-34, 41, 43-45, 47).",
    )
    secuencia_desde = serializers.CharField(
        max_length=13,
        help_text="e-NCF inicial (E310000000001) o solo el número de secuencia.",
    )
    secuencia_hasta = serializers.CharField(
        max_length=13,
        help_text="e-NCF final (E310000000005) o solo el número de secuencia.",
    )
    cantidad = serializers.IntegerField(required=False, default=None)

    def validate_tipo_ecf(self, value):
        from ecf_builder.anulacion import TIPOS_ANULABLES
        if value not in TIPOS_ANULABLES:
            raise serializers.ValidationError(
                f"tipo_ecf {value} no es anulable vía este servicio. Tipos válidos: "
                f"{sorted(TIPOS_ANULABLES)}."
            )
        return value


class SolicitudAnulacionSerializer(serializers.Serializer):
    """Solicitud de anulación de rangos de e-NCF NO usados (ANECF).

    Solo anula e-NCF nunca firmados/enviados. Un e-CF aceptado se anula
    emitiendo una Nota de Crédito (tipo 34), no con este servicio.
    """
    token = serializers.CharField(
        required=False, allow_blank=True, default="",
        help_text="Token de autenticación de la DGII (opcional, se auto-obtiene).",
    )
    anulaciones = RangoAnulacionSerializer(many=True, help_text="Máximo 10 rangos.")


# ── Receptor ────────────────────────────────────────────────────────

class RecibirECFSerializer(serializers.Serializer):
    """Input para recibir un e-CF de otro contribuyente."""
    tenant = serializers.IntegerField(
        help_text="ID del tenant receptor.",
    )
    xml_signed = serializers.CharField(
        help_text="XML firmado del e-CF recibido (string o base64).",
    )
    formato = serializers.ChoiceField(
        choices=["xml", "base64"],
        default="xml",
        help_text="Formato del campo xml_signed.",
    )


class EnviarAcuseSerializer(serializers.Serializer):
    """Input para generar y enviar el Acuse de Recibo (ARECF) de un e-CF.

    El ARECF se construye con el certificado del tenant receptor y se envía
    a la URL de recepción del emisor (url_receptor, del Directorio DGII).
    En el ambiente de pre-certificación se usa el servicio Emisor-Receptor.
    """
    estado = serializers.ChoiceField(
        choices=["0", "1"],
        default="0",
        help_text="0: e-CF Recibido, 1: e-CF No Recibido.",
    )
    motivo_no_recibido = serializers.IntegerField(
        required=False, allow_null=True,
        help_text="Código del motivo de no recibo (obligatorio si estado=1): "
                  "1 Error de especificación, 2 Error de Firma Digital, "
                  "3 Envío duplicado, 4 RNC Comprador no corresponde.",
    )
    url_receptor = serializers.CharField(
        required=False, allow_blank=True, default="",
        help_text="URL de recepción del emisor (del Directorio DGII). En "
                  "testecf se usa el servicio Emisor-Receptor si se omite.",
    )
    enviar = serializers.BooleanField(
        default=True,
        help_text="Si True, envía el ARECF al emisor tras firmarlo.",
    )

    def validate(self, attrs):
        if attrs.get("estado") == "1" and not attrs.get("motivo_no_recibido"):
            raise serializers.ValidationError(
                "motivo_no_recibido es obligatorio cuando estado=1 (No Recibido)."
            )
        return attrs


class EnviarAprobacionSerializer(serializers.Serializer):
    """Input para generar y enviar la Aprobación Comercial (ACECF) de un e-CF.

    A diferencia del ARECF (solo confirma recepción), el ACECF expresa la
    decisión comercial del receptor: aceptar (1) o rechazar (2) el e-CF.
    Se firma con el certificado del tenant receptor y se envía a la URL de
    recepción del emisor (url_receptor, del Directorio DGII). En el ambiente
    de pre-certificación se usa el servicio Emisor-Receptor.
    """
    estado = serializers.ChoiceField(
        choices=["1", "2"],
        default="1",
        help_text="1: e-CF Aceptado, 2: e-CF Rechazado.",
    )
    detalle_motivo_rechazo = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=250,
        help_text="Detalle del motivo de rechazo (obligatorio si estado=2), máx. 250 chars.",
    )
    url_aceptacion = serializers.CharField(
        required=False, allow_blank=True, default="",
        help_text="URL del servicio de aprobación comercial del emisor "
                  "(campo urlAceptacion del Directorio DGII). En testecf se "
                  "usa el servicio Emisor-Receptor si se omite.",
    )
    enviar = serializers.BooleanField(
        default=True,
        help_text="Si True, envía el ACECF al emisor tras firmarlo.",
    )

    def validate(self, attrs):
        if attrs.get("estado") == "2" and not attrs.get("detalle_motivo_rechazo"):
            raise serializers.ValidationError(
                "detalle_motivo_rechazo es obligatorio cuando estado=2 (Rechazado)."
            )
        return attrs


# ── Batch ────────────────────────────────────────────────────────────

class BatchEnviarSerializer(serializers.Serializer):
    """Input para enviar múltiples documentos a DGII de una vez."""
    documento_ids = serializers.ListField(
        child=serializers.IntegerField(),
        min_length=1,
        max_length=50,
        help_text="Lista de IDs de documentos a enviar.",
    )
    token = serializers.CharField(
        help_text="Token de autenticación de la DGII (bearer).",
    )


# ── Contingencia ────────────────────────────────────────────────────

class EntradaContingenciaSerializer(serializers.Serializer):
    """Input para declarar la entrada en contingencia de un tenant."""
    modalidad = serializers.ChoiceField(
        choices=ModalidadContingencia.choices,
        default=ModalidadContingencia.TOTAL,
    )
    motivo = serializers.ChoiceField(
        choices=MotivoContingencia.choices,
        default=MotivoContingencia.FALTA_CONECTIVIDAD,
    )
    descripcion = serializers.CharField(
        required=False, allow_blank=True, default="",
        help_text="Razón de la solicitud de contingencia (requerida por DGII).",
    )


class SalidaContingenciaSerializer(serializers.Serializer):
    """Input para declarar la salida de contingencia de un tenant."""
    descripcion = serializers.CharField(
        required=False, allow_blank=True, default="",
        help_text="Reseña del inconveniente resuelto.",
    )


# ── Webhook ──────────────────────────────────────────────────────────

class WebhookSubscriptionSerializer(serializers.ModelSerializer):
    """CRUD serializer para suscripciones a webhooks."""
    class Meta:
        model = WebhookSubscription
        fields = [
            "id", "tenant", "url", "events", "secret", "activo", "created_at",
        ]
        read_only_fields = ["id", "tenant", "created_at"]
