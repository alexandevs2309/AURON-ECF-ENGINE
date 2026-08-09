"""
Modelos de datos multi-tenant para el motor e-CF.

Estrategia de cifrado del certificado (.p12):
- Los bytes del archivo .p12 se cifran con Fernet (AES-128-CBC + HMAC-SHA256).
- La llave Fernet viene de settings.ECF_CERT_ENCRYPTION_KEY (variable de entorno).
- Nunca se almacena el .p12 en texto plano ni en un FileField sin cifrar.
- La contraseña del certificado TAMBIÉN se cifra con Fernet, en campo separado.
- En __str__(), admin, y logs: NUNCA se expone el contenido del certificado
  ni su contraseña — solo metadatos (emisor, vencimiento, estado).
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone


# ── Helpers de cifrado ──────────────────────────────────────────────

def _get_fernet():
    """Devuelve una instancia Fernet con la llave de settings."""
    import os
    from cryptography.fernet import Fernet
    key = getattr(settings, "ECF_CERT_ENCRYPTION_KEY", "") or os.environ.get("ECF_CERT_ENCRYPTION_KEY", "")
    if not key:
        raise RuntimeError(
            "ECF_CERT_ENCRYPTION_KEY no está configurada. "
            "Define la variable de entorno con una llave Fernet válida."
        )
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt_bytes(data: bytes) -> bytes:
    """Cifra bytes con Fernet. Devuelve token Fernet (base64)."""
    return _get_fernet().encrypt(data)


def decrypt_bytes(token: bytes) -> bytes:
    """Descifra un token Fernet. Lanza InvalidToken si la llave es incorrecta."""
    if isinstance(token, memoryview):
        token = bytes(token)
    return _get_fernet().decrypt(token)


def encrypt_text(text: str) -> bytes:
    """Cifra un string (contraseña del cert)."""
    return _get_fernet().encrypt(text.encode("utf-8"))


def decrypt_text(token: bytes) -> str:
    """Descifra un token Fernet a string."""
    if isinstance(token, memoryview):
        token = bytes(token)
    return _get_fernet().decrypt(token).decode("utf-8")


# ── Choices ─────────────────────────────────────────────────────────

class AmbienteDGII(models.IntegerChoices):
    """Ambiente de la DGII al que se conecta el tenant."""
    TEST = 1, "Testecf (pruebas)"
    CERTIFICACION = 2, "Certecf (certificación)"
    PRODUCCION = 3, "eCF (producción)"


class TipoDocumento(models.IntegerChoices):
    """Tipos de e-CF según XSD de la DGII (TipoeCFType).

    Campo IntegerField puro — acepta cualquier entero 1-99 para
    futuros tipos sin necesidad de migración. Los choices son solo
    para legibilidad en admin/forms.
    """
    FACTURA_CREDITO_FISCAL = 31, "Factura de Crédito Fiscal"
    FACTURA_CONSUMO = 32, "Factura de Consumo"
    NOTA_DEBITO = 33, "Nota de Débito"
    NOTA_CREDITO = 34, "Nota de Crédito"
    COMPRAS = 41, "Compras"
    GASTOS_MENORES = 43, "Gastos Menores"
    REGIMENES_ESPECIALES = 44, "Regímenes Especiales"
    GUBERNAMENTAL = 45, "Gubernamental"
    EXPORTACIONES = 46, "Comprobante de Exportaciones"
    PAGOS_EXTERIOR = 47, "Comprobante para Pagos al Exterior"


class EstadoDocumento(models.TextChoices):
    """Estados del documento e-CF — máquina de estados.

    Transiciones válidas:
    BORRADOR → FIRMADO → ENVIADO → ACEPTADO → ANULADO
                                 → RECHAZADO
                                 → OBSERVADO
    BORRADOR → EN_CONTINGENCIA → ENVIADO → ACEPTADO → ANULADO
                                          → RECHAZADO
                                          → OBSERVADO
    FIRMADO → PENDIENTE_VERIFICAR  (timeout incierto al enviar)
    PENDIENTE_VERIFICAR → ENVIADO / ACEPTADO / RECHAZADO / FIRMADO
    """
    BORRADOR = "borrador", "Borrador"
    FIRMADO = "firmado", "Firmado"
    ENVIADO = "enviado", "Enviado a DGII"
    ACEPTADO = "aceptado", "Aceptado"
    RECHAZADO = "rechazado", "Rechazado"
    EN_CONTINGENCIA = "en_contingencia", "En Contingencia"
    OBSERVADO = "observado", "Observado"
    ANULADO = "anulado", "Anulado"
    PENDIENTE_VERIFICAR = "pendiente_verificar", "Pendiente de verificación"


class EstadoCertificado(models.TextChoices):
    ACTIVO = "activo", "Activo"
    VENCIDO = "vencido", "Vencido"
    REVOCADO = "revocado", "Revocado"


class RolChoices(models.TextChoices):
    """Roles de usuario dentro de un tenant."""
    SUPER_ADMIN = "super_admin", "Super Administrador"
    TENANT_ADMIN = "tenant_admin", "Administrador Tenant"
    EMISOR = "emisor", "Emisor"
    LECTOR = "lector", "Lector"


# ── Modelos ─────────────────────────────────────────────────────────

class Tenant(models.Model):
    """Empresa/contribuyente que usa el motor e-CF."""
    rnc = models.CharField(
        max_length=11, unique=True,
        help_text="RNC del contribuyente (9 u 11 dígitos)",
    )
    razon_social = models.CharField(max_length=150)
    nombre_comercial = models.CharField(max_length=150, blank=True, default="")
    direccion = models.CharField(max_length=200, blank=True, default="")
    municipio = models.CharField(max_length=100, blank=True, default="")
    provincia = models.CharField(max_length=100, blank=True, default="")
    telefono = models.CharField(max_length=12, blank=True, default="")
    correo = models.EmailField(blank=True, default="")
    ambiente = models.IntegerField(
        choices=AmbienteDGII.choices,
        default=AmbienteDGII.TEST,
        help_text="Ambiente DGII: Testecf(1), Certecf(2), eCF(3). "
                  "Default TESTECF hasta autorización de producción.",
    )
    # Caché del token de autenticación DGII (obtenido firmando la semilla).
    # Permite que acciones como enviar/consultar-estado no requieran que el
    # cliente pase el token: el motor lo obtiene y lo reutiliza hasta que expira.
    dgii_token = models.TextField(
        blank=True, default="",
        help_text="Token de autenticación DGII (caché). Nunca exponer.",
    )
    dgii_token_expira_en = models.DateTimeField(
        null=True, blank=True,
        help_text="Fecha de expiración del token DGII cacheado.",
    )
    activo = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Tenant"
        verbose_name_plural = "Tenants"
        ordering = ["razon_social"]

    def __str__(self):
        return f"{self.razon_social} ({self.rnc})"

    def dgii_token_vigente(self) -> bool:
        """True si hay un token DGII cacheado y aún no expira."""
        return bool(self.dgii_token) and self.dgii_token_expira_en is not None \
            and self.dgii_token_expira_en > timezone.now()


class CertificadoDigital(models.Model):
    """Certificado digital .p12 de un tenant.

    Cifrado en reposo:
    - certificado_cifrado: bytes del .p12 cifrados con Fernet.
    - password_cifrado: contraseña del .p12 cifrada con Fernet.
    - Ambos campos almacenan tokens Fernet (base64), no texto plano.
    - Para descifrar: usa decrypt_bytes()/decrypt_text() con la misma llave.

    Historial: un tenant puede tener múltiples certificados (rotación).
    Solo uno debe estar en estado 'activo' por tenant a la vez.
    """
    tenant = models.ForeignKey(
        Tenant, on_delete=models.CASCADE, related_name="certificados",
    )
    # ── Datos cifrados en reposo (Fernet) ──
    certificado_cifrado = models.BinaryField(
        help_text="Bytes del .p12 cifrados con Fernet. Nunca exponer en texto plano.",
    )
    password_cifrado = models.BinaryField(
        help_text="Contraseña del .p12 cifrada con Fernet. Nunca exponer en logs/admin.",
    )
    # ── Metadatos (no sensibles) ──
    emisor_cn = models.CharField(
        max_length=200, blank=True, default="",
        help_text="Common Name del emisor del certificado (extraído al guardar).",
    )
    numero_serie = models.CharField(
        max_length=100, blank=True, default="",
        help_text="Número de serie del certificado.",
    )
    fecha_activacion = models.DateTimeField()
    fecha_vencimiento = models.DateTimeField()
    estado = models.CharField(
        max_length=20, choices=EstadoCertificado.choices,
        default=EstadoCertificado.ACTIVO,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Certificado Digital"
        verbose_name_plural = "Certificados Digitales"
        ordering = ["-fecha_activacion"]

    def __str__(self):
        return (
            f"Certificado {self.emisor_cn or '(sin CN)'} "
            f"— {self.get_estado_display()} "
            f"(vence {self.fecha_vencimiento:%d-%m-%Y})"
        )

    def get_p12_bytes(self, password: str | None = None) -> bytes:
        """Descifra y devuelve los bytes del .p12.

        Si se pasa password, valida que coincida con la almacenada.
        Nunca loguee el resultado.
        """
        p12_bytes = decrypt_bytes(self.certificado_cifrado)
        if password is not None:
            stored = decrypt_text(self.password_cifrado)
            if password != stored:
                from ecf_signing.exceptions import CertificateError
                raise CertificateError("Contraseña del certificado incorrecta.")
        return p12_bytes

    def get_password(self) -> str:
        """Descifra y devuelve la contraseña del .p12.

        Usar solo internamente — nunca en logs, __str__, ni admin.
        """
        return decrypt_text(self.password_cifrado)


class SecuenciaNCF(models.Model):
    """Secuencia de NCF autorizada por la DGII para un tenant + tipo de documento.

    Control de concurrencia:
    - reservar_siguiente_numero() usa select_for_update() dentro de
      transaction.atomic() para garantizar que dos ventas simultáneas
      nunca reciban el mismo número.
    - El lock se aplica a nivel de fila (ROW) en PostgreSQL.
      En SQLite se simula con database-level lock.
    """
    tenant = models.ForeignKey(
        Tenant, on_delete=models.CASCADE, related_name="secuencias_ncf",
    )
    tipo_documento = models.IntegerField(
        choices=TipoDocumento.choices,
        help_text="Tipo de e-CF (31, 32, 33, 34...)",
    )
    rango_inicio = models.PositiveIntegerField(
        help_text="Primer número autorizado por la DGII",
    )
    rango_fin = models.PositiveIntegerField(
        help_text="Último número autorizado por la DGII",
    )
    proximo_numero = models.PositiveIntegerField(
        help_text="Siguiente número disponible (se incrementa al reservar)",
    )
    fecha_vencimiento = models.DateField(
        help_text="Fecha de vencimiento de la secuencia ante la DGII",
    )
    activa = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Secuencia NCF"
        verbose_name_plural = "Secuencias NCF"
        unique_together = [("tenant", "tipo_documento", "rango_inicio")]
        ordering = ["tenant", "tipo_documento", "rango_inicio"]

    def __str__(self):
        return (
            f"NCF {self.get_tipo_documento_display()} "
            f"{self.rango_inicio}-{self.rango_fin} "
            f"({self.tenant.rnc})"
        )

    def clean(self):
        if self.rango_inicio >= self.rango_fin:
            raise ValidationError("rango_inicio debe ser menor que rango_fin.")
        if self.proximo_numero < self.rango_inicio or self.proximo_numero > self.rango_fin + 1:
            raise ValidationError("proximo_numero debe estar dentro del rango.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    @transaction.atomic
    def reservar_siguiente_numero(self) -> int:
        """Reserva el siguiente número de la secuencia con lock de fila.

        Usa select_for_update() para serializar accesos concurrentes.
        Retorna el número reservado.
        Lanza ValueError si la secuencia se agotó o está vencida.
        """
        # Lock de fila — serializa accesos concurrentes a esta secuencia
        fila = SecuenciaNCF.objects.select_for_update().get(pk=self.pk)

        if not fila.activa:
            raise ValueError(f"Secuencia {fila.pk} está inactiva.")

        if fila.fecha_vencimiento < timezone.now().date():
            raise ValueError(f"Secuencia {fila.pk} está vencida.")

        if fila.proximo_numero > fila.rango_fin:
            raise ValueError(
                f"Secuencia {fila.pk} agotada: "
                f"próximo={fila.proximo_numero}, fin={fila.rango_fin}."
            )

        numero = fila.proximo_numero
        fila.proximo_numero += 1
        fila.save(update_fields=["proximo_numero", "updated_at"])
        return numero


class DocumentoECF(models.Model):
    """Documento e-CF emitido por un tenant.

    Máquina de estados:
    BORRADOR → FIRMADO → ENVIADO → ACEPTADO → ANULADO
                                → RECHAZADO
                                → OBSERVADO
    BORRADOR → EN_CONTINGENCIA → ENVIADO → ACEPTADO → ANULADO
                                          → RECHAZADO
                                          → OBSERVADO
    FIRMADO → PENDIENTE_VERIFICAR → ENVIADO / ACEPTADO / RECHAZADO / FIRMADO

    Campos de XML:
    - xml_unsigned: XML construido por ecf_builder (sin firmar).
    - xml_signed: XML firmado por ecf_signing (listo para enviar).
    Ambos se almacenan como BinaryField para no perdificar encoding.
    """
    tenant = models.ForeignKey(
        Tenant, on_delete=models.CASCADE, related_name="documentos",
    )
    tipo_documento = models.IntegerField(choices=TipoDocumento.choices)
    encf = models.CharField(
        max_length=13, db_index=True,
        help_text="e-NCF asignado (13 caracteres alfanuméricos)",
    )
    estado = models.CharField(
        max_length=20, choices=EstadoDocumento.choices,
        default=EstadoDocumento.BORRADOR, db_index=True,
    )
    # ── XML ──
    xml_unsigned = models.BinaryField(blank=True, null=True)
    xml_signed = models.BinaryField(blank=True, null=True)
    # ── Tracking DGII ──
    track_id = models.CharField(
        max_length=50, blank=True, default="", db_index=True,
        help_text="TrackId asignado por la DGII al recibir el e-CF",
    )
    dgii_response = models.JSONField(
        blank=True, null=True,
        help_text="Respuesta completa de la DGII (JSON)",
    )
    # ── Timestamps de transiciones ──
    fecha_emision = models.DateField()
    creado_en = models.DateTimeField(auto_now_add=True)
    firmado_en = models.DateTimeField(blank=True, null=True)
    enviado_en = models.DateTimeField(blank=True, null=True)
    aceptado_en = models.DateTimeField(blank=True, null=True)
    rechazado_en = models.DateTimeField(blank=True, null=True)
    contingencia_en = models.DateTimeField(blank=True, null=True)
    observado_en = models.DateTimeField(blank=True, null=True)
    anulado_en = models.DateTimeField(blank=True, null=True)
    # ── Referencia a certificado usado para firmar ──
    certificado = models.ForeignKey(
        CertificadoDigital, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="documentos_firmados",
    )

    class Meta:
        verbose_name = "Documento e-CF"
        verbose_name_plural = "Documentos e-CF"
        unique_together = [("tenant", "encf")]
        ordering = ["-creado_en"]

    def __str__(self):
        return (
            f"{self.get_tipo_documento_display()} {self.encf} "
            f"— {self.get_estado_display()}"
        )

    # ── Transiciones de estado ──

    def marcar_firmado(self, xml_signed: bytes, certificado: CertificadoDigital | None = None):
        if self.estado != EstadoDocumento.BORRADOR:
            raise ValueError(
                f"No se puede firmar: estado actual es '{self.get_estado_display()}', "
                f"se esperaba 'Borrador'."
            )
        self.xml_signed = xml_signed
        self.certificado = certificado
        self.estado = EstadoDocumento.FIRMADO
        self.firmado_en = timezone.now()
        self.save(update_fields=[
            "xml_signed", "certificado", "estado", "firmado_en",
        ])

    def marcar_enviado(self, track_id: str):
        if self.estado not in (
            EstadoDocumento.FIRMADO,
            EstadoDocumento.EN_CONTINGENCIA,
            EstadoDocumento.RECHAZADO,
            EstadoDocumento.PENDIENTE_VERIFICAR,
        ):
            raise ValueError(
                f"No se puede enviar: estado actual es '{self.get_estado_display()}'."
            )
        self.track_id = track_id
        self.estado = EstadoDocumento.ENVIADO
        self.enviado_en = timezone.now()
        self.save(update_fields=["track_id", "estado", "enviado_en"])

    def marcar_aceptado(self, dgii_response: dict | None = None):
        if self.estado not in (EstadoDocumento.ENVIADO, EstadoDocumento.PENDIENTE_VERIFICAR):
            raise ValueError(
                f"No se puede aceptar: estado actual es '{self.get_estado_display()}'."
            )
        self.estado = EstadoDocumento.ACEPTADO
        self.aceptado_en = timezone.now()
        self.dgii_response = dgii_response
        self.save(update_fields=["estado", "aceptado_en", "dgii_response"])

    def marcar_rechazado(self, dgii_response: dict | None = None):
        if self.estado not in (
            EstadoDocumento.ENVIADO,
            EstadoDocumento.PENDIENTE_VERIFICAR,
            EstadoDocumento.FIRMADO,
        ):
            raise ValueError(
                f"No se puede rechazar: estado actual es '{self.get_estado_display()}'."
            )
        self.estado = EstadoDocumento.RECHAZADO
        self.rechazado_en = timezone.now()
        self.dgii_response = dgii_response
        self.save(update_fields=["estado", "rechazado_en", "dgii_response"])

    def marcar_pendiente_verificar(self, dgii_response: dict | None = None):
        """FIRMADO → PENDIENTE_VERIFICAR: el envío hizo timeout con resultado
        incierto. El documento debe resolverse consultando su estado por
        RNC+eNCF (query_trackids) o manualmente. NO reintentar a ciegas.
        """
        if self.estado != EstadoDocumento.FIRMADO:
            raise ValueError(
                f"No se puede marcar pendiente de verificación: estado actual es "
                f"'{self.get_estado_display()}', se esperaba 'Firmado'."
            )
        self.estado = EstadoDocumento.PENDIENTE_VERIFICAR
        self.dgii_response = dgii_response
        self.save(update_fields=["estado", "dgii_response"])

    def marcar_contingencia(self):
        if self.estado != EstadoDocumento.BORRADOR:
            raise ValueError(
                f"No se puede poner en contingencia: estado actual es "
                f"'{self.get_estado_display()}'."
            )
        self.estado = EstadoDocumento.EN_CONTINGENCIA
        self.contingencia_en = timezone.now()
        self.save(update_fields=["estado", "contingencia_en"])

    def marcar_para_reenvio(self):
        """RECHAZADO/PENDIENTE_VERIFICAR → FIRMADO: prepara para reenvío.

        El documento vuelve a estado FIRMADO para ser re-firmado y re-enviado.
        Aplica a documentos rechazados o con envío de resultado incierto.
        """
        if self.estado not in (EstadoDocumento.RECHAZADO, EstadoDocumento.PENDIENTE_VERIFICAR):
            raise ValueError(
                f"No se puede preparar para reenvío: estado actual es "
                f"'{self.get_estado_display()}'. Solo documentos rechazados "
                f"o pendientes de verificación."
            )
        self.estado = EstadoDocumento.FIRMADO
        self.track_id = ""
        self.dgii_response = None
        self.rechazado_en = None
        self.enviado_en = None
        self.save(update_fields=[
            "estado", "track_id", "dgii_response", "rechazado_en", "enviado_en",
        ])

    def marcar_observado(self, dgii_response: dict | None = None):
        """ENVIADO → OBSERVADO: La DGII puso el documento en observación."""
        if self.estado != EstadoDocumento.ENVIADO:
            raise ValueError(
                f"No se puede marcar como observado: estado actual es "
                f"'{self.get_estado_display()}', se esperaba 'Enviado a DGII'."
            )
        self.estado = EstadoDocumento.OBSERVADO
        self.observado_en = timezone.now()
        self.dgii_response = dgii_response
        self.save(update_fields=["estado", "observado_en", "dgii_response"])

    def marcar_anulado(self, motivo: str = "", dgii_response: dict | None = None):
        """ACEPTADO → ANULADO: El contribuyente anula un e-CF ya aceptado.

        La anulación es irreversible. Solo aplica a documentos en estado ACEPTADO.
        Requiere motivo obligatorio.
        """
        if self.estado != EstadoDocumento.ACEPTADO:
            raise ValueError(
                f"No se puede anular: estado actual es "
                f"'{self.get_estado_display()}', se esperaba 'Aceptado'."
            )
        if not motivo:
            raise ValueError("El motivo de anulación es obligatorio.")
        self.estado = EstadoDocumento.ANULADO
        self.anulado_en = timezone.now()
        self.dgii_response = dgii_response or {"anulacion": {"motivo": motivo}}
        self.save(update_fields=["estado", "anulado_en", "dgii_response"])


class UserProfile(models.Model):
    """Perfil de usuario Django vinculado a un tenant.

    Cada usuario del sistema pertenece a un tenant y tiene un rol
    que determina sus permisos.
    """
    user = models.OneToOneField(
        "auth.User", on_delete=models.CASCADE, related_name="profile",
    )
    tenant = models.ForeignKey(
        Tenant, on_delete=models.CASCADE, related_name="usuarios",
    )
    rol = models.CharField(
        max_length=20, choices=RolChoices.choices,
        default=RolChoices.LECTOR,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Perfil de Usuario"
        verbose_name_plural = "Perfiles de Usuarios"
        unique_together = [("user", "tenant")]
        ordering = ["user__username"]

    def __str__(self):
        return f"{self.user.username} — {self.get_rol_display()} ({self.tenant.rnc})"

    @property
    def is_super_admin(self):
        return self.rol == RolChoices.SUPER_ADMIN

    @property
    def is_tenant_admin(self):
        return self.rol == RolChoices.TENANT_ADMIN

    @property
    def is_emisor(self):
        return self.rol in (RolChoices.EMISOR, RolChoices.TENANT_ADMIN, RolChoices.SUPER_ADMIN)

    @property
    def is_lector(self):
        return True  # Todos pueden leer


class AuditLog(models.Model):
    """Registro de auditoría de acciones en el sistema.

    Registra quién hizo qué, cuándo, y desde qué IP.
    Nunca almacena datos sensibles (passwords, tokens, certificados).
    """
    user = models.ForeignKey(
        "auth.User", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="audit_logs",
    )
    tenant = models.ForeignKey(
        Tenant, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="audit_logs",
    )
    action = models.CharField(
        max_length=50,
        help_text="Acción realizada: create, update, delete, sign, send, reject, etc.",
    )
    resource_type = models.CharField(
        max_length=100,
        help_text="Tipo de recurso afectado: DocumentoECF, CertificadoDigital, etc.",
    )
    resource_id = models.PositiveIntegerField(
        null=True, blank=True,
        help_text="ID del recurso afectado.",
    )
    changes = models.JSONField(
        blank=True, null=True,
        help_text="Cambios realizados: {\"field\": {\"old\": x, \"new\": y}}",
    )
    ip_address = models.GenericIPAddressField(
        null=True, blank=True,
    )
    user_agent = models.CharField(
        max_length=500, blank=True, default="",
    )
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Audit Log"
        verbose_name_plural = "Audit Logs"
        ordering = ["-timestamp"]
        indexes = [
            models.Index(fields=["tenant", "action", "timestamp"]),
            models.Index(fields=["user", "timestamp"]),
            models.Index(fields=["resource_type", "resource_id"]),
        ]

    def __str__(self):
        user_str = self.user.username if self.user else "system"
        return f"[{self.timestamp:%Y-%m-%d %H:%M}] {user_str} — {self.action} {self.resource_type}#{self.resource_id}"


class DocumentoECFRecibido(models.Model):
    """e-CF recibido de otro contribuyente (receptor).

    Almacena el XML firmado recibido, datos del emisor, y estado de
    validación. El tenant receptor lo valida y almacena para su
    contabilidad/reportes.
    """
    tenant = models.ForeignKey(
        Tenant, on_delete=models.CASCADE, related_name="documentos_recibidos",
    )
    tipo_documento = models.IntegerField(choices=TipoDocumento.choices)
    encf = models.CharField(max_length=13, db_index=True)
    rnc_emisor = models.CharField(
        max_length=11,
        help_text="RNC del emisor del e-CF.",
    )
    razon_social_emisor = models.CharField(max_length=150, blank=True, default="")
    monto_total = models.DecimalField(
        max_digits=14, decimal_places=2, default=0,
    )
    total_itbis = models.DecimalField(
        max_digits=14, decimal_places=2, default=0,
    )
    estado = models.CharField(
        max_length=20,
        choices=[("recibido", "Recibido"), ("validado", "Validado"),
                 ("rechazado", "Rechazado")],
        default="recibido",
    )
    xml_signed = models.BinaryField(
        help_text="XML firmado del e-CF recibido.",
    )
    dgii_response = models.JSONField(blank=True, null=True)
    track_id = models.CharField(max_length=50, blank=True, default="")
    fecha_emision = models.DateField(blank=True, null=True)
    recibido_en = models.DateTimeField(auto_now_add=True)
    validado_en = models.DateTimeField(blank=True, null=True)
    # ── Acuse de Recibo (ARECF) ──
    acuse_estado = models.CharField(
        max_length=20,
        choices=[("pendiente", "Pendiente"), ("enviado", "Enviado"),
                 ("error", "Error")],
        default="pendiente",
        help_text="Estado del Acuse de Recibo enviado al emisor.",
    )
    acuse_xml = models.BinaryField(
        blank=True, null=True,
        help_text="XML del ARECF firmado digitalmente.",
    )
    acuse_enviado_en = models.DateTimeField(blank=True, null=True)
    acuse_respuesta = models.JSONField(
        blank=True, null=True,
        help_text="Respuesta del emisor al acuse de recibo.",
    )

    class Meta:
        verbose_name = "e-CF Recibido"
        verbose_name_plural = "e-CFs Recibidos"
        unique_together = [("tenant", "encf")]
        ordering = ["-recibido_en"]

    def __str__(self):
        return f"{self.encf} de {self.rnc_emisor} — {self.get_estado_display()}"

    def marcar_acuse_enviado(self, xml_acuse: bytes, respuesta: dict | None = None):
        """Registra el envío del ARECF al emisor.

        Args:
            xml_acuse: XML del ARECF firmado.
            respuesta: Respuesta del emisor (opcional).
        """
        self.acuse_estado = "enviado"
        self.acuse_xml = xml_acuse
        self.acuse_enviado_en = timezone.now()
        if respuesta is not None:
            self.acuse_respuesta = respuesta
        self.save(update_fields=[
            "acuse_estado", "acuse_xml", "acuse_enviado_en", "acuse_respuesta",
        ])

    def marcar_acuse_error(self, respuesta: dict | None = None):
        """Marca el ARECF como fallido tras un error de envío."""
        self.acuse_estado = "error"
        if respuesta is not None:
            self.acuse_respuesta = respuesta
        self.save(update_fields=["acuse_estado", "acuse_respuesta"])


class AlertType(models.TextChoices):
    CERT_EXPIRING = "cert_expiring", "Certificado por vencer"
    CERT_EXPIRED = "cert_expired", "Certificado vencido"
    CERT_REVOKED = "cert_revoked", "Certificado revocado"
    DGII_DOWN = "dgii_down", "DGII fuera de servicio"
    RETRY_EXHAUSTED = "retry_exhausted", "Reintentos agotados"
    INVALID_SIGNATURE = "invalid_signature", "Firma inválida"
    REPETITIVE_ERRORS = "repetitive_errors", "Errores repetitivos"
    CONTINGENCIA_VENCIDA = "contingencia_vencida", "Contingencia vencida"


class AlertSeverity(models.TextChoices):
    CRITICAL = "critical", "Crítico"
    WARNING = "warning", "Advertencia"
    INFO = "info", "Información"


class Alert(models.Model):
    tenant = models.ForeignKey(
        Tenant, on_delete=models.CASCADE, related_name="alertas",
    )
    alert_type = models.CharField(max_length=30, choices=AlertType.choices)
    severity = models.CharField(
        max_length=10, choices=AlertSeverity.choices,
        default=AlertSeverity.WARNING,
    )
    title = models.CharField(max_length=200)
    message = models.TextField()
    resource_type = models.CharField(max_length=50, blank=True, default="")
    resource_id = models.PositiveIntegerField(null=True, blank=True)
    acknowledged = models.BooleanField(default=False)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Alerta"
        verbose_name_plural = "Alertas"
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.severity}] {self.title}"

    def acknowledge(self):
        self.acknowledged = True
        self.acknowledged_at = timezone.now()
        self.save(update_fields=["acknowledged", "acknowledged_at"])


class WebhookSubscription(models.Model):
    """Suscripción a notificaciones de cambio de estado de e-CFs.

    Cuando un documento cambia de estado (aceptado, rechazado, etc.),
    se envía un POST a la URL suscrita con el payload del documento.
    """
    tenant = models.ForeignKey(
        Tenant, on_delete=models.CASCADE, related_name="webhooks",
    )
    url = models.URLField(
        help_text="URL que recibirá las notificaciones POST.",
    )
    events = models.JSONField(
        default=list,
        help_text="Lista de eventos: ['aceptado', 'rechazado', 'enviado', 'consultar_estado']",
    )
    secret = models.CharField(
        max_length=200, blank=True, default="",
        help_text="Secret para firmar payload HMAC-SHA256.",
    )
    activo = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Webhook Subscription"
        verbose_name_plural = "Webhook Subscriptions"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.url} ({', '.join(self.events)})"

    def matches_event(self, event: str) -> bool:
        return event in self.events

    def sign_payload(self, payload_bytes: bytes) -> str:
        """Firma el payload con HMAC-SHA256 usando el secret."""
        import hmac
        import hashlib
        if not self.secret:
            return ""
        return hmac.new(
            self.secret.encode(), payload_bytes, hashlib.sha256,
        ).hexdigest()


class ModalidadContingencia(models.TextChoices):
    """Alcance de la contingencia declarada (Instructivo Contingencia FE, DGII)."""
    TOTAL = "total", "Total (todas las operaciones/sucursales)"
    PARCIAL = "parcial", "Parcial (solo una sucursal o unidad de negocio)"


class MotivoContingencia(models.TextChoices):
    """Motivos de entrada en contingencia según el instructivo DGII."""
    FALTA_CONECTIVIDAD = "falta_conectividad", "Falta de conectividad o intermitencia"
    IMPOSIBILIDAD_EMITIR = "imposibilidad_emitir", "Imposibilidad técnica de emitir e-CF"


class RegistroContingencia(models.Model):
    """Declaración de entrada/salida de contingencia de un tenant.

    Implementa el flujo del "Instructivo Contingencia FE" de la DGII:
    - Entrada en contingencia (modalidad Total o Parcial) con descripción.
    - Salida de contingencia una vez subsanada la causa.
    - Histórico de contingencias declaradas.

    Regla: un tenant tiene como máximo UNA contingencia activa
    (salida_en IS NULL) a la vez.
    """
    tenant = models.ForeignKey(
        Tenant, on_delete=models.CASCADE, related_name="contingencias",
    )
    modalidad = models.CharField(
        max_length=10, choices=ModalidadContingencia.choices,
        default=ModalidadContingencia.TOTAL,
    )
    motivo = models.CharField(
        max_length=30, choices=MotivoContingencia.choices,
        default=MotivoContingencia.FALTA_CONECTIVIDAD,
    )
    descripcion = models.TextField(blank=True, default="")
    entrada_en = models.DateTimeField(default=timezone.now)
    salida_en = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Registro de Contingencia"
        verbose_name_plural = "Registros de Contingencia"
        ordering = ["-entrada_en"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant"],
                condition=models.Q(salida_en__isnull=True),
                name="una_contingencia_activa_por_tenant",
            ),
        ]

    def __str__(self):
        estado = "activa" if self.salida_en is None else "cerrada"
        return f"{self.tenant.razon_social} — {self.get_modalidad_display()} ({estado})"

    @property
    def esta_activa(self) -> bool:
        return self.salida_en is None

    def cerrar(self, descripcion_salida: str = ""):
        """Declara la salida de contingencia. Idempotente."""
        if self.salida_en is not None:
            return
        self.salida_en = timezone.now()
        if descripcion_salida:
            self.descripcion = (self.descripcion + "\n" if self.descripcion else "") + \
                f"[Salida] {descripcion_salida}"
        self.save(update_fields=["salida_en", "descripcion"])
