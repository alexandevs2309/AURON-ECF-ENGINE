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
