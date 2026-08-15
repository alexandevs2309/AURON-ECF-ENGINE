"""
Vistas API para el motor e-CF.

Endpoints principales:
- /api/auth/         — JWT login/refresh
- /api/tenants/      — CRUD tenants (super_admin)
- /api/certificados/ — Upload/manage certificados .p12
- /api/secuencias/   — CRUD secuencias NCF + reservar número
- /api/documentos/   — CRUD documentos + firmar + enviar + consultar
- /api/build/        — Construir XML desde datos estructurados

Seguridad multi-tenant:
- Todos los viewsets filtran por request.tenant_id (inyectado por TenantMiddleware).
- Los super_admin pueden acceder a cualquier tenant via query param ?tenant=X.
- Las acciones de ciclo de vida verifican que el certificado pertenece al mismo tenant.
"""
import logging

from django.contrib.auth.models import User
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_view, OpenApiTypes
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from ecf_data.models import (
    CertificadoDigital,
    DocumentoECF,
    DocumentoECFRecibido,
    EstadoDocumento,
    RegistroContingencia,
    SecuenciaNCF,
    Tenant,
    WebhookSubscription,
)

from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
)

from .audit import log_action
from .idempotency import check_idempotency, mark_submitted
from ecf_dgii_client.rate_limiter import dgii_rate_limit
from .permissions import (
    IsEmisor,
    IsLector,
    IsSuperAdmin,
    IsSuperAdminOrTenantAdmin,
    TenantObjectPermission,
    TenantViewPermission,
    _resolve_profile,
)
from .webhooks import dispatch_webhooks

from .serializers import (
    AnularDocumentoSerializer,
    BatchEnviarSerializer,
    BuildECF31Serializer,
    BuildECF32Serializer,
    BuildECF33Serializer,
    BuildECF34Serializer,
    BuildECF41Serializer,
    BuildECF43Serializer,
    BuildECF44Serializer,
    BuildECF45Serializer,
    BuildECF46Serializer,
    BuildECF47Serializer,
    CertificadoDigitalReadSerializer,
    CertificadoDigitalSerializer,
    ConsultarEstadoSerializer,
    DocumentoECFDetailSerializer,
    DocumentoECFSerializer,
    EnviarDocumentoSerializer,
    EnviarAcuseSerializer,
    EnviarAprobacionSerializer,
    EntradaContingenciaSerializer,
    FirmarDocumentoSerializer,
    RecibirECFSerializer,
    ReservarNumeroSerializer,
    RFCEDocumentoSerializer,
    SalidaContingenciaSerializer,
    SecuenciaNCFSerializer,
    SolicitudAnulacionSerializer,
    TenantSerializer,
    UserSerializer,
    WebhookSubscriptionSerializer,
)

logger = logging.getLogger(__name__)


# ── Helper ───────────────────────────────────────────────────────────

def _get_tenant_queryset(request, model_class, base_qs=None):
    """Filtra un queryset por tenant del usuario autenticado.

    super_admin: puede ver todo (filtra por ?tenant=X si se provee).
    Otros roles: solo ven su propio tenant.

    Usa _resolve_profile() (no request.user_profile directo): el middleware
    corre antes de que DRF autentique al usuario, así que el perfil solo se
    rellena vía fallback cuando un permiso lo resuelve.
    """
    qs = base_qs or model_class.objects.all()
    profile = _resolve_profile(request)
    if profile is not None:
        if profile.is_super_admin:
            tenant_id = request.query_params.get("tenant")
            if tenant_id:
                qs = qs.filter(pk=tenant_id) if model_class is Tenant else qs.filter(tenant_id=tenant_id)
        else:
            if model_class is Tenant:
                qs = qs.filter(pk=profile.tenant_id)
            else:
                qs = qs.filter(tenant_id=profile.tenant_id)
    else:
        qs = qs.none()
    return qs


def _contingencia_serialize(registro: RegistroContingencia) -> dict:
    """Serializa un RegistroContingencia para la API (sin exponer FK completo)."""
    return {
        "id": registro.pk,
        "tenant": registro.tenant_id,
        "modalidad": registro.modalidad,
        "modalidad_display": registro.get_modalidad_display(),
        "motivo": registro.motivo,
        "motivo_display": registro.get_motivo_display(),
        "descripcion": registro.descripcion,
        "entrada_en": registro.entrada_en.isoformat(),
        "salida_en": registro.salida_en.isoformat() if registro.salida_en else None,
        "activa": registro.esta_activa,
    }


def _reservar_encf(tenant: Tenant, tipo: int) -> str:
    """Reserva el siguiente e-NCF de la SecuenciaNCF activa del tenant.

    e-NCF = E + tipo(2 dígitos) + secuencia(10 dígitos) → 13 chars.
    Lanza ValueError si no hay secuencia activa o está agotada/vencida.
    """
    seq = SecuenciaNCF.objects.filter(
        tenant=tenant, tipo_documento=tipo, activa=True,
    ).first()
    if not seq:
        raise ValueError(
            f"No hay SecuenciaNCF activa para el tipo {tipo} del tenant."
        )
    numero = seq.reservar_siguiente_numero()
    return f"E{tipo}{numero:010d}"


def _construir_xml(tipo: int, data: dict, fecha_hora_firma: str | None = None):
    """Construye el modelo e-CF y su XML desde datos validados.

    Retorna (xml_bytes, fecha_hora_firma).
    data ya debe ser validated_data de un BuildECF*Serializer.
    """
    from datetime import datetime, timedelta, timezone

    from ecf_builder import (
        ecf31_to_xml, ecf32_to_xml, ecf33_to_xml, ecf34_to_xml,
        ecf41_to_xml, ecf43_to_xml, ecf44_to_xml, ecf45_to_xml,
        ecf46_to_xml, ecf47_to_xml,
    )
    from ecf_builder.models import (
        ECF31, ECF32, ECF33, ECF34, ECF41, ECF43, ECF44, ECF45, ECF46, ECF47,
        Emisor, Totales, Item, Item41, Item43, Item44, Item45, Item46, Item47,
        ImpuestoAdicional,
        Comprador31, Comprador32, Comprador41, Comprador44, Comprador45,
        Comprador46, Comprador47,
        IdDoc, IdDoc33, IdDoc34, IdDoc41, IdDoc43, IdDoc44, IdDoc45,
        IdDoc46, IdDoc47,
        InformacionReferencia, FormaDePago,
        Retencion, CodigosItem, SubDescuento, SubRecargo,
        OtraMonedaDetalle, OtraMoneda, Subtotal, DescuentoORecargo, Pagina,
        Transporte, Transporte46, Transporte47, ImpuestoAdicionalItem,
        Mineria, InformacionesAdicionales,
    )

    if fecha_hora_firma is None:
        tz_rd = timezone(timedelta(hours=-4))
        fecha_hora_firma = datetime.now(tz_rd).strftime("%d-%m-%Y %H:%M:%S")

    emisor_data = data.pop("emisor")
    comprador_data = data.pop("comprador", None)
    totales_data = data.pop("totales")
    items_data = data.pop("items")
    informacion_ref_data = data.pop("informacion_referencia", None)
    formas_pago_data = data.pop("formas_pago", None) or []

    emisor = Emisor(**emisor_data)
    impuestos_adicionales = totales_data.pop("impuestos_adicionales", None) or []
    totales = Totales(**totales_data)
    if impuestos_adicionales:
        totales.impuestos_adicionales = [
            ImpuestoAdicional(**ia) for ia in impuestos_adicionales
        ]
    formas_pago = [FormaDePago(**fp) for fp in formas_pago_data]

    if tipo == 31:
        items = [Item(**item) for item in items_data]
        id_doc = IdDoc(
            tipo_ecf=31,
            encf=data["encf"],
            tipo_ingresos=data["tipo_ingresos"],
            tipo_pago=data["tipo_pago"],
            fecha_vencimiento_secuencia=data.get("fecha_vencimiento_secuencia"),
            indicador_envio_diferido=data.get("indicador_envio_diferido"),
            indicador_monto_gravado=data.get("indicador_monto_gravado"),
        )
        id_doc.formas_pago = formas_pago
        comprador = Comprador31(**comprador_data) if comprador_data else Comprador32()
        doc_model = ECF31(
            id_doc=id_doc, emisor=emisor, comprador=comprador,
            totales=totales, items=items,
            fecha_hora_firma=fecha_hora_firma,
        )
    elif tipo == 32:
        items = [Item(**item) for item in items_data]
        id_doc = IdDoc(
            tipo_ecf=32,
            encf=data["encf"],
            tipo_ingresos=data["tipo_ingresos"],
            tipo_pago=data["tipo_pago"],
            fecha_vencimiento_secuencia=data.get("fecha_vencimiento_secuencia"),
            indicador_envio_diferido=data.get("indicador_envio_diferido"),
            indicador_monto_gravado=data.get("indicador_monto_gravado"),
        )
        id_doc.formas_pago = formas_pago
        comprador = Comprador32(**comprador_data) if comprador_data else Comprador32()
        doc_model = ECF32(
            id_doc=id_doc, emisor=emisor, comprador=comprador,
            totales=totales, items=items,
            fecha_hora_firma=fecha_hora_firma,
        )
    elif tipo == 33:
        items = [Item(**item) for item in items_data]
        informacion_ref = InformacionReferencia(**informacion_ref_data)
        comprador = Comprador32(**comprador_data) if comprador_data else None
        id_doc = IdDoc33(
            tipo_ecf=33,
            encf=data["encf"],
            fecha_vencimiento_secuencia=data["fecha_vencimiento_secuencia"],
            indicador_envio_diferido=data.get("indicador_envio_diferido"),
            indicador_monto_gravado=data.get("indicador_monto_gravado"),
        )
        id_doc.formas_pago = formas_pago
        doc_model = ECF33(
            id_doc=id_doc, emisor=emisor, totales=totales,
            items=items, informacion_referencia=informacion_ref,
            fecha_hora_firma=fecha_hora_firma, comprador=comprador,
        )
    elif tipo == 41:
        # e-CF 41 (Comprobante de Compras): el Emisor es el comprador real y
        # la sección Comprador lleva los datos del proveedor informal.
        comprador = Comprador41(**comprador_data) if comprador_data else None
        items41 = []
        for item in items_data:
            _item = dict(item)
            ret = _item.pop("retencion", None)
            _item["retencion"] = Retencion(**ret) if ret else None
            _item["codigos_item"] = [
                CodigosItem(**c) for c in (_item.pop("codigos_item", None) or [])
            ]
            _item["sub_descuentos"] = [
                SubDescuento(**s) for s in (_item.pop("sub_descuentos", None) or [])
            ]
            _item["sub_recargos"] = [
                SubRecargo(**s) for s in (_item.pop("sub_recargos", None) or [])
            ]
            omd = _item.pop("otra_moneda_detalle", None)
            _item["otra_moneda_detalle"] = OtraMonedaDetalle(**omd) if omd else None
            items41.append(Item41(**{k: v for k, v in _item.items() if v is not None}))
        id_doc = IdDoc41(
            encf=data["encf"],
            fecha_vencimiento_secuencia=data["fecha_vencimiento_secuencia"],
            indicador_monto_gravado=data.get("indicador_monto_gravado"),
            tipo_pago=data.get("tipo_pago"),
            fecha_limite_pago=data.get("fecha_limite_pago"),
            termino_pago=data.get("termino_pago"),
            tipo_cuenta_pago=data.get("tipo_cuenta_pago"),
            numero_cuenta_pago=data.get("numero_cuenta_pago"),
            banco_pago=data.get("banco_pago"),
            total_paginas=data.get("total_paginas"),
        )
        id_doc.formas_pago = formas_pago
        otra_moneda_data = data.pop("otra_moneda", None)
        otra_moneda = OtraMoneda(**otra_moneda_data) if otra_moneda_data else None
        subtotales = [Subtotal(**s) for s in (data.pop("subtotales", None) or [])]
        descuentos = [
            DescuentoORecargo(**d) for d in (data.pop("descuentos_o_recargos", None) or [])
        ]
        paginas = [Pagina(**p) for p in (data.pop("paginas", None) or [])]
        informacion_ref = (
            InformacionReferencia(**informacion_ref_data) if informacion_ref_data else None
        )
        doc_model = ECF41(
            id_doc=id_doc, emisor=emisor, comprador=comprador,
            totales=totales, items=items41,
            fecha_hora_firma=fecha_hora_firma,
            otra_moneda=otra_moneda,
            subtotales=subtotales, descuentos_o_recargos=descuentos,
            paginas=paginas, informacion_referencia=informacion_ref,
        )
    elif tipo == 43:
        # e-CF 43 (Gastos Menores Electrónico): sin sección Comprador, ítems
        # 100% exentos (IF=4), Totales sin gravado/ITBIS.
        items43 = []
        for item in items_data:
            _item = dict(item)
            _item["codigos_item"] = [
                CodigosItem(**c) for c in (_item.pop("codigos_item", None) or [])
            ]
            omd = _item.pop("otra_moneda_detalle", None)
            _item["otra_moneda_detalle"] = OtraMonedaDetalle(**omd) if omd else None
            items43.append(Item43(**{k: v for k, v in _item.items() if v is not None}))
        id_doc = IdDoc43(
            encf=data["encf"],
            fecha_vencimiento_secuencia=data["fecha_vencimiento_secuencia"],
            tipo_pago=data.get("tipo_pago"),
            total_paginas=data.get("total_paginas"),
        )
        otra_moneda_data = data.pop("otra_moneda", None)
        otra_moneda = OtraMoneda(**otra_moneda_data) if otra_moneda_data else None
        subtotales = [Subtotal(**s) for s in (data.pop("subtotales", None) or [])]
        paginas = [Pagina(**p) for p in (data.pop("paginas", None) or [])]
        informacion_ref = (
            InformacionReferencia(**informacion_ref_data) if informacion_ref_data else None
        )
        doc_model = ECF43(
            id_doc=id_doc, emisor=emisor,
            totales=totales, items=items43,
            fecha_hora_firma=fecha_hora_firma,
            otra_moneda=otra_moneda,
            subtotales=subtotales,
            paginas=paginas, informacion_referencia=informacion_ref,
        )
    elif tipo == 44:
        # e-CF 44 (Regímenes Especiales): Comprador obligatorio, Transporte opcional,
        # Ítems 100% exentos (IF=4), Totales con ImpuestoAdicional.
        items44 = []
        for item in items_data:
            _item = dict(item)
            _item["codigos_item"] = [
                CodigosItem(**c) for c in (_item.pop("codigos_item", None) or [])
            ]
            _item["sub_descuentos"] = [
                SubDescuento(**s) for s in (_item.pop("sub_descuentos", None) or [])
            ]
            _item["sub_recargos"] = [
                SubRecargo(**s) for s in (_item.pop("sub_recargos", None) or [])
            ]
            _item["impuestos_adicionales"] = [
                ImpuestoAdicionalItem(**ia) for ia in (_item.pop("impuestos_adicionales", None) or [])
            ]
            omd = _item.pop("otra_moneda_detalle", None)
            _item["otra_moneda_detalle"] = OtraMonedaDetalle(**omd) if omd else None
            items44.append(Item44(**{k: v for k, v in _item.items() if v is not None}))
        id_doc = IdDoc44(
            encf=data["encf"],
            fecha_vencimiento_secuencia=data["fecha_vencimiento_secuencia"],
            indicador_envio_diferido=data.get("indicador_envio_diferido"),
            indicador_servicio_todo_incluido=data.get("indicador_servicio_todo_incluido"),
            tipo_ingresos=data.get("tipo_ingresos"),
            tipo_pago=data.get("tipo_pago"),
            fecha_limite_pago=data.get("fecha_limite_pago"),
            termino_pago=data.get("termino_pago"),
            fecha_desde=data.get("fecha_desde"),
            fecha_hasta=data.get("fecha_hasta"),
            total_paginas=data.get("total_paginas"),
        )
        id_doc.formas_pago = formas_pago
        comprador = Comprador44(**comprador_data) if comprador_data else None
        transporte_data = data.pop("transporte", None)
        transporte = Transporte(**transporte_data) if transporte_data else None
        otra_moneda_data = data.pop("otra_moneda", None)
        otra_moneda = OtraMoneda(**otra_moneda_data) if otra_moneda_data else None
        subtotales = [Subtotal(**s) for s in (data.pop("subtotales", None) or [])]
        descuentos = [
            DescuentoORecargo(**d) for d in (data.pop("descuentos_o_recargos", None) or [])
        ]
        paginas = [Pagina(**p) for p in (data.pop("paginas", None) or [])]
        informacion_ref = (
            InformacionReferencia(**informacion_ref_data) if informacion_ref_data else None
        )
        doc_model = ECF44(
            id_doc=id_doc, emisor=emisor, comprador=comprador, transporte=transporte,
            totales=totales, items=items44,
            fecha_hora_firma=fecha_hora_firma,
            otra_moneda=otra_moneda,
            subtotales=subtotales, descuentos_o_recargos=descuentos,
            paginas=paginas, informacion_referencia=informacion_ref,
        )
    elif tipo == 45:
        # e-CF 45 (Gubernamental): Comprador obligatorio con RNC, Ítems con
        # Retencion obligatoria, Subtotales/Paginación con gravado/ITBIS/impuesto
        # adicional, DescuentosORecargos con IndicadorNorma1007.
        items45 = []
        for item in items_data:
            _item = dict(item)
            ret = _item.pop("retencion", None)
            _item["retencion"] = Retencion(**ret) if ret else None
            _item["codigos_item"] = [
                CodigosItem(**c) for c in (_item.pop("codigos_item", None) or [])
            ]
            _item["sub_descuentos"] = [
                SubDescuento(**s) for s in (_item.pop("sub_descuentos", None) or [])
            ]
            _item["sub_recargos"] = [
                SubRecargo(**s) for s in (_item.pop("sub_recargos", None) or [])
            ]
            omd = _item.pop("otra_moneda_detalle", None)
            _item["otra_moneda_detalle"] = OtraMonedaDetalle(**omd) if omd else None
            items45.append(Item45(**{k: v for k, v in _item.items() if v is not None}))
        id_doc = IdDoc45(
            encf=data["encf"],
            fecha_vencimiento_secuencia=data["fecha_vencimiento_secuencia"],
            indicador_envio_diferido=data.get("indicador_envio_diferido"),
            indicador_monto_gravado=data.get("indicador_monto_gravado"),
            indicador_servicio_todo_incluido=data.get("indicador_servicio_todo_incluido"),
            tipo_ingresos=data.get("tipo_ingresos"),
            tipo_pago=data.get("tipo_pago"),
            fecha_limite_pago=data.get("fecha_limite_pago"),
            termino_pago=data.get("termino_pago"),
            fecha_desde=data.get("fecha_desde"),
            fecha_hasta=data.get("fecha_hasta"),
            total_paginas=data.get("total_paginas"),
        )
        id_doc.formas_pago = formas_pago
        comprador = Comprador45(**comprador_data) if comprador_data else None
        otra_moneda_data = data.pop("otra_moneda", None)
        otra_moneda = OtraMoneda(**otra_moneda_data) if otra_moneda_data else None
        subtotales = [Subtotal(**s) for s in (data.pop("subtotales", None) or [])]
        descuentos = [
            DescuentoORecargo(**d) for d in (data.pop("descuentos_o_recargos", None) or [])
        ]
        paginas = [Pagina(**p) for p in (data.pop("paginas", None) or [])]
        informacion_ref = (
            InformacionReferencia(**informacion_ref_data) if informacion_ref_data else None
        )
        doc_model = ECF45(
            id_doc=id_doc, emisor=emisor, comprador=comprador,
            totales=totales, items=items45,
            fecha_hora_firma=fecha_hora_firma,
            otra_moneda=otra_moneda,
            subtotales=subtotales, descuentos_o_recargos=descuentos,
            paginas=paginas, informacion_referencia=informacion_ref,
        )
    elif tipo == 46:
        # e-CF 46 (Exportaciones): Comprador con RNC opcional o IdentificadorExtranjero,
        # InformacionesAdicionales export-specific, Transporte con ViaTransporte,
        # Ítems SIN Retencion pero CON Mineria (opcional), Totales con ITBIS3
        # (MontoGravadoI3/ITBIS3/TotalITBIS3), DescuentosORecargos SIN IndicadorNorma1007.
        items46 = []
        for item in items_data:
            _item = dict(item)
            _item["codigos_item"] = [
                CodigosItem(**c) for c in (_item.pop("codigos_item", None) or [])
            ]
            _item["sub_descuentos"] = [
                SubDescuento(**s) for s in (_item.pop("sub_descuentos", None) or [])
            ]
            _item["sub_recargos"] = [
                SubRecargo(**s) for s in (_item.pop("sub_recargos", None) or [])
            ]
            mn = _item.pop("mineria", None)
            _item["mineria"] = Mineria(**mn) if mn else None
            omd = _item.pop("otra_moneda_detalle", None)
            _item["otra_moneda_detalle"] = OtraMonedaDetalle(**omd) if omd else None
            items46.append(Item46(**{k: v for k, v in _item.items() if v is not None}))
        id_doc = IdDoc46(
            encf=data["encf"],
            fecha_vencimiento_secuencia=data["fecha_vencimiento_secuencia"],
            indicador_envio_diferido=data.get("indicador_envio_diferido"),
            tipo_ingresos=data.get("tipo_ingresos"),
            tipo_pago=data.get("tipo_pago"),
            fecha_limite_pago=data.get("fecha_limite_pago"),
            termino_pago=data.get("termino_pago"),
            tipo_cuenta_pago=data.get("tipo_cuenta_pago"),
            numero_cuenta_pago=data.get("numero_cuenta_pago"),
            banco_pago=data.get("banco_pago"),
            fecha_desde=data.get("fecha_desde"),
            fecha_hasta=data.get("fecha_hasta"),
            total_paginas=data.get("total_paginas"),
        )
        id_doc.formas_pago = formas_pago
        comprador = Comprador46(**comprador_data) if comprador_data else None
        info_adic_data = data.pop("informaciones_adicionales", None)
        informaciones_adicionales = (
            InformacionesAdicionales(**info_adic_data) if info_adic_data else None
        )
        transporte_data = data.pop("transporte", None)
        transporte = Transporte46(**transporte_data) if transporte_data else None
        otra_moneda_data = data.pop("otra_moneda", None)
        otra_moneda = OtraMoneda(**otra_moneda_data) if otra_moneda_data else None
        subtotales = [Subtotal(**s) for s in (data.pop("subtotales", None) or [])]
        descuentos = [
            DescuentoORecargo(**d) for d in (data.pop("descuentos_o_recargos", None) or [])
        ]
        paginas = [Pagina(**p) for p in (data.pop("paginas", None) or [])]
        informacion_ref = (
            InformacionReferencia(**informacion_ref_data) if informacion_ref_data else None
        )
        doc_model = ECF46(
            id_doc=id_doc, emisor=emisor, comprador=comprador,
            informaciones_adicionales=informaciones_adicionales,
            transporte=transporte, totales=totales, items=items46,
            fecha_hora_firma=fecha_hora_firma,
            otra_moneda=otra_moneda,
            subtotales=subtotales, descuentos_o_recargos=descuentos,
            paginas=paginas, informacion_referencia=informacion_ref,
        )
    elif tipo == 47:
        # e-CF 47 (Pagos al Exterior): Comprador opcional (solo IdentificadorExtranjero
        # + RazonSocialComprador), Transporte solo PaisDestino, Ítems exentos (IF=4)
        # con Retencion de ISR OBLIGATORIA, Totales con MontoExento + TotalISRRetencion.
        items47 = []
        for item in items_data:
            _item = dict(item)
            ret = _item.pop("retencion", None)
            _item["retencion"] = Retencion(**ret) if ret else None
            _item["codigos_item"] = [
                CodigosItem(**c) for c in (_item.pop("codigos_item", None) or [])
            ]
            omd = _item.pop("otra_moneda_detalle", None)
            _item["otra_moneda_detalle"] = OtraMonedaDetalle(**omd) if omd else None
            items47.append(Item47(**{k: v for k, v in _item.items() if v is not None}))
        id_doc = IdDoc47(
            encf=data["encf"],
            fecha_vencimiento_secuencia=data["fecha_vencimiento_secuencia"],
            tipo_pago=data.get("tipo_pago"),
            fecha_limite_pago=data.get("fecha_limite_pago"),
            termino_pago=data.get("termino_pago"),
            tipo_cuenta_pago=data.get("tipo_cuenta_pago"),
            numero_cuenta_pago=data.get("numero_cuenta_pago"),
            banco_pago=data.get("banco_pago"),
            fecha_desde=data.get("fecha_desde"),
            fecha_hasta=data.get("fecha_hasta"),
            total_paginas=data.get("total_paginas"),
        )
        id_doc.formas_pago = formas_pago
        comprador = Comprador47(**comprador_data) if comprador_data else None
        transporte_data = data.pop("transporte", None)
        transporte = Transporte47(**transporte_data) if transporte_data else None
        otra_moneda_data = data.pop("otra_moneda", None)
        otra_moneda = OtraMoneda(**otra_moneda_data) if otra_moneda_data else None
        subtotales = [Subtotal(**s) for s in (data.pop("subtotales", None) or [])]
        paginas = [Pagina(**p) for p in (data.pop("paginas", None) or [])]
        informacion_ref = (
            InformacionReferencia(**informacion_ref_data) if informacion_ref_data else None
        )
        doc_model = ECF47(
            id_doc=id_doc, emisor=emisor, comprador=comprador,
            transporte=transporte, totales=totales, items=items47,
            fecha_hora_firma=fecha_hora_firma,
            otra_moneda=otra_moneda,
            subtotales=subtotales,
            paginas=paginas, informacion_referencia=informacion_ref,
        )
    else:
        items = [Item(**item) for item in items_data]
        informacion_ref = InformacionReferencia(**informacion_ref_data)
        comprador = Comprador32(**comprador_data) if comprador_data else None
        id_doc = IdDoc34(
            tipo_ecf=34,
            encf=data["encf"],
            indicador_nota_credito=data["indicador_nota_credito"],
            indicador_envio_diferido=data.get("indicador_envio_diferido"),
            indicador_monto_gravado=data.get("indicador_monto_gravado"),
        )
        doc_model = ECF34(
            id_doc=id_doc, emisor=emisor, totales=totales,
            items=items, informacion_referencia=informacion_ref,
            fecha_hora_firma=fecha_hora_firma, comprador=comprador,
        )

    _validar_fiscal_totales(doc_model)

    builders = {
        31: ecf31_to_xml,
        32: ecf32_to_xml,
        33: ecf33_to_xml,
        34: ecf34_to_xml,
        41: ecf41_to_xml,
        43: ecf43_to_xml,
        44: ecf44_to_xml,
        45: ecf45_to_xml,
        46: ecf46_to_xml,
        47: ecf47_to_xml,
    }
    xml_bytes = builders[tipo](doc_model)
    return xml_bytes, fecha_hora_firma


def _validar_fiscal_totales(doc_model) -> None:
    """Valida la coherencia aritmética de Totales antes de generar el XML.

    Tipos 31-41: TotalITBIS = MontoGravadoTotal * 18% (MontoGravadoTotal es la
    base, neta si IndicadorMontoGravado=1), MontoTotal = gravado + exento +
    ITBIS + adicional, ValorPagar = MontoTotal.

    Tipo 43 (Gastos Menores): sin gravado/ITBIS. MontoTotal = MontoExento,
    MontoPeriodo = MontoTotal, ValorPagar = MontoTotal - MontoAvancePago ±
    SaldoAnterior (campos 110/112/115 DGII). La regla 31-41 queda intacta.

    Tipo 47 (Pagos al Exterior): mismo esquema que el 43 (ítems exentos, sin
    gravado/ITBIS); el TotalISRRetencion es informativo y no afecta la
    cuadratura. La regla 31-41 queda intacta.

    Lanza ValueError con el detalle si hay inconsistencia.
    """
    from ecf_builder.fiscal import validar_totales, validar_totales_gastos_menores

    t = doc_model.totales
    id_doc = doc_model.id_doc
    if getattr(id_doc, "tipo_ecf", None) in (43, 47):
        validar_totales_gastos_menores(
            monto_total=t.monto_total,
            monto_exento=t.monto_exento,
            monto_periodo=t.monto_periodo,
            saldo_anterior=t.saldo_anterior,
            monto_avance_pago=t.monto_avance_pago,
            valor_pagar=t.valor_pagar,
        )
        return

    validar_totales(
        monto_total=t.monto_total,
        monto_gravado_total=t.monto_gravado_total,
        monto_exento=t.monto_exento,
        total_itbis=t.total_itbis,
        monto_impuesto_adicional=t.monto_impuesto_adicional,
        valor_pagar=t.valor_pagar,
        indicador_monto_gravado=getattr(id_doc, "indicador_monto_gravado", None),
    )


def _registrar_rechazo(doc: DocumentoECF, error: Exception, contexto: str) -> None:
    """Persiste un rechazo de la DGII en el documento y despacha webhook.

    El estado pasa a RECHAZADO (desde FIRMADO, ENVIADO o PENDIENTE_VERIFICAR)
    para que el operador pueda corregir y reenviar.
    """
    detalle = {
        "error": str(error),
        "contexto": contexto,
        "status_code": getattr(error, "status_code", None),
        "dgii_code": getattr(error, "dgii_code", None),
    }
    try:
        doc.marcar_rechazado(dgii_response=detalle)
    except ValueError:
        logger.warning(
            "No se pudo marcar rechazado el doc %s (estado %s): %s",
            doc.pk, doc.get_estado_display(), error,
        )
        return
    dispatch_webhooks(doc, "rechazado")


def _respuesta_rechazo(error: Exception):
    """Respuesta 400 estructurada para un rechazo de la DGII."""
    return Response(
        {
            "error": f"DGII rechazó el documento: {error}",
            "dgii_status_code": getattr(error, "status_code", None),
            "dgii_codigo": getattr(error, "dgii_code", None),
            "estado": EstadoDocumento.RECHAZADO,
        },
        status=status.HTTP_400_BAD_REQUEST,
    )


def _token_para_batch(doc: DocumentoECF, token_body: str) -> str:
    """Token para el batch: el del body si hay; si no, auto-obtenido por tenant."""
    token = (token_body or "").strip()
    if token:
        return token
    return _obtener_token_dgii(doc)


def _guardar_resultado_batch(task_id: str, resultados: dict) -> None:
    from .batch_tasks import guardar_resultado
    guardar_resultado(task_id, resultados)


def _enviar_documento_batch(doc: DocumentoECF, token: str):
    """Envía un documento dentro de un lote, con guard de concurrencia.

    Retorna (resultado, detalle) donde resultado ∈
    {enviado, ya_enviado, rechazado, pendiente_verificacion, temporal, error}.
    """
    from django.db import transaction
    from ecf_dgii_client.client import submit_ecf
    from ecf_dgii_client.exceptions import (
        ECFRejectionError,
        PermanentRejectionError,
        ECFSubmitTimeoutError,
        TemporaryDGIIError,
    )

    if not doc.xml_signed:
        return "error", "Documento sin XML firmado."

    error_canal = _error_canal_rfce(doc)
    if error_canal:
        return "error", error_canal

    try:
        with transaction.atomic():
            d = DocumentoECF.objects.select_for_update().get(pk=doc.pk)
            if d.estado in (
                EstadoDocumento.ENVIADO,
                EstadoDocumento.ACEPTADO,
                EstadoDocumento.OBSERVADO,
                EstadoDocumento.PENDIENTE_VERIFICAR,
            ):
                return "ya_enviado", d
            if d.estado not in (
                EstadoDocumento.FIRMADO,
                EstadoDocumento.EN_CONTINGENCIA,
                EstadoDocumento.RECHAZADO,
            ):
                return "error", f"Estado no enviable: {d.get_estado_display()}"

            with dgii_rate_limit():
                result = submit_ecf(
                    bytes(d.xml_signed), token, ambiente=d.tenant.ambiente,
                )
            track_id = result.get("trackId", result.get("TrackId", ""))
            d.marcar_enviado(track_id)
            d.dgii_response = result
            d.save(update_fields=["dgii_response"])
    except ECFRejectionError as e:
        _registrar_rechazo(doc, e, "BatchEnviar")
        return "rechazado", str(e)
    except PermanentRejectionError as e:
        _registrar_rechazo(doc, e, "BatchEnviar")
        return "rechazado", str(e)
    except ECFSubmitTimeoutError as e:
        try:
            doc.marcar_pendiente_verificar(dgii_response={"error": str(e)})
            dispatch_webhooks(doc, "pendiente_verificacion")
        except ValueError:
            pass
        return "pendiente_verificacion", str(e)
    except TemporaryDGIIError as e:
        return "temporal", str(e)
    except Exception as e:
        logger.warning("Batch enviar error doc %s: %s", doc.pk, e)
        return "error", str(e)

    mark_submitted(d.pk, d.tenant_id, track_id)
    dispatch_webhooks(d, "enviado")
    return "enviado", d


def _datos_nota_credito(doc: DocumentoECF, motivo: str) -> dict:
    """Deriva los datos de la Nota de Crédito (tipo 34) desde el XML original.

    Parsea `doc.xml_unsigned` (emisor, comprador, totales, items) y arma el
    dict que consume `_construir_xml(34, data)` con InformacionReferencia
    apuntando al e-CF anulado (CodigoModificacion=1, motivo como razón).
    """
    from datetime import date

    from lxml import etree

    if not doc.xml_unsigned:
        raise ValueError("El documento no tiene XML original para emitir la Nota de Crédito.")

    root = etree.fromstring(bytes(doc.xml_unsigned))

    def _t(el, tag):
        if el is None:
            return None
        x = el.find(tag)
        return x.text if x is not None else None

    def _int(el, tag):
        value = _t(el, tag)
        return int(value) if value else None

    emisor_el = root.find("Encabezado/Emisor")
    emisor = {
        "rnc_emisor": _t(emisor_el, "RNCEmisor"),
        "razon_social_emisor": _t(emisor_el, "RazonSocialEmisor"),
        "direccion_emisor": _t(emisor_el, "DireccionEmisor"),
        "fecha_emision": date.today().strftime("%d-%m-%Y"),
        "nombre_comercial": _t(emisor_el, "NombreComercial"),
        "municipio": _t(emisor_el, "Municipio"),
        "provincia": _t(emisor_el, "Provincia"),
        "correo_emisor": _t(emisor_el, "CorreoEmisor"),
    }

    comprador_el = root.find("Encabezado/Comprador")
    comprador = {
        "rnc_comprador": _t(comprador_el, "RNCComprador"),
        "razon_social_comprador": _t(comprador_el, "RazonSocialComprador"),
        "direccion_comprador": _t(comprador_el, "DireccionComprador"),
    }

    items = []
    for it in root.findall("DetallesItems/Item"):
        items.append({
            "numero_linea": _int(it, "NumeroLinea"),
            "indicador_facturacion": _int(it, "IndicadorFacturacion"),
            "nombre_item": _t(it, "NombreItem"),
            "indicador_bien_o_servicio": _int(it, "IndicadorBienoServicio"),
            "cantidad_item": _t(it, "CantidadItem"),
            "precio_unitario_item": _t(it, "PrecioUnitarioItem"),
            "monto_item": _t(it, "MontoItem"),
            "descripcion_item": _t(it, "DescripcionItem"),
            "unidad_medida": _int(it, "UnidadMedida"),
        })

    totales_el = root.find("Encabezado/Totales")
    impuestos = []
    for imp in totales_el.findall("ImpuestosAdicionales/ImpuestoAdicional"):
        impuestos.append({
            "tipo_impuesto": _t(imp, "TipoImpuesto"),
            "tasa_impuesto_adicional": _t(imp, "TasaImpuestoAdicional"),
            "monto_impuesto_selectivo_consumo_especifico": _t(
                imp, "MontoImpuestoSelectivoConsumoEspecifico"),
            "monto_impuesto_selectivo_consumo_advalorem": _t(
                imp, "MontoImpuestoSelectivoConsumoAdvalorem"),
            "otros_impuestos_adicionales": _t(imp, "OtrosImpuestosAdicionales"),
        })

    totales = {
        "monto_total": _t(totales_el, "MontoTotal"),
        "monto_gravado_total": _t(totales_el, "MontoGravadoTotal"),
        "monto_exento": _t(totales_el, "MontoExento"),
        "total_itbis": _t(totales_el, "TotalITBIS"),
        "monto_impuesto_adicional": _t(totales_el, "MontoImpuestoAdicional"),
        "valor_pagar": _t(totales_el, "ValorPagar"),
    }
    if impuestos:
        totales["impuestos_adicionales"] = impuestos

    dias = (date.today() - doc.fecha_emision).days
    indicador_nota_credito = 1 if dias > 30 else 0

    # Preserva IndicadorMontoGravado del documento original para que la NC
    # mantenga el mismo tratamiento del ITBIS (18/118 vs 18%).
    id_doc_el = root.find("Encabezado/IdDoc")
    indicador_monto_gravado = _int(id_doc_el, "IndicadorMontoGravado")

    return {
        "indicador_nota_credito": indicador_nota_credito,
        "indicador_monto_gravado": indicador_monto_gravado,
        "emisor": emisor,
        "comprador": comprador,
        "totales": totales,
        "items": items,
        "informacion_referencia": {
            "ncf_modificado": doc.encf,
            "fecha_ncf_modificado": doc.fecha_emision.strftime("%d-%m-%Y"),
            "codigo_modificacion": 1,
            "razon_modificacion": motivo,
        },
    }


def _obtener_token_dgii(doc: DocumentoECF) -> str:
    """Retorna un token DGII vigente para el tenant del documento.

    Si el token cacheado expiró o no existe, lo obtiene firmando la
    semilla con el certificado activo del tenant y lo guarda con TTL.
    """
    return _token_dgii_tenant(doc.tenant)


def _token_dgii_tenant(tenant: Tenant) -> str:
    """Token DGII vigente para un tenant (reusa o renueva el cacheado)."""
    from datetime import timedelta

    from django.utils import timezone as dj_timezone

    if tenant.dgii_token_vigente():
        return tenant.dgii_token

    cert = CertificadoDigital.objects.filter(
        tenant=tenant, estado="activo",
    ).order_by("-fecha_activacion").first()
    if not cert:
        raise ValueError(
            "No hay certificado activo para obtener el token de autenticación DGII."
        )

    from ecf_dgii_client.client import get_access_token_with_expiry

    password = cert.get_password()
    token, expira = get_access_token_with_expiry(
        cert.get_p12_bytes(password), password, ambiente=tenant.ambiente,
    )
    tenant.dgii_token = token
    # Usa la expiración real reportada por la DGII; fallback conservador 4h.
    if expira is not None:
        tenant.dgii_token_expira_en = expira
    else:
        tenant.dgii_token_expira_en = dj_timezone.now() + timedelta(hours=4)
    tenant.save(update_fields=["dgii_token", "dgii_token_expira_en", "updated_at"])
    return token


def _token_de(request, data: dict, doc: DocumentoECF) -> str:
    """Token DGII: el del body si se envía; si no, auto-obtenido del motor."""
    token = (data.get("token") or "").strip()
    if token:
        return token
    return _obtener_token_dgii(doc)


# ── Ruteo RFCE (tipo 32 < RD$250,000.00) ──────────────────────────────
# Per la DGII, las facturas de consumo (tipo 32) con monto total < 250k se
# envían como RFCE, no como e-CF 32 completo. Estas helpers evitan que un
# 32 "pequeño" salga por el canal equivocado.

UMBRAL_RFCE = 250000


def _monto_total_ecf32(doc: DocumentoECF):
    """Monto total (Decimal) de un e-CF 32 parseando el XML almacenado, o None."""
    from decimal import Decimal

    from ecf_builder.fiscal import to_decimal
    from ecf_builder.resumen_consumo import resumen_de_ecf32

    for field in ("xml_signed", "xml_unsigned"):
        raw = getattr(doc, field, None)
        if not raw:
            continue
        try:
            resumen = resumen_de_ecf32(bytes(raw))
        except Exception:
            continue
        if to_decimal(resumen.monto_total) is not None:
            return Decimal(resumen.monto_total)
    return None


def _error_canal_rfce(doc: DocumentoECF) -> str | None:
    """Devuelve un mensaje de error si el e-CF 32 debe enviarse como RFCE.

    Un tipo 32 con monto total < RD$250,000.00 NO puede enviarse con
    /enviar/ o /reenviar/; debe usar la acción /rfce/. Devuelve None si el
    envío como e-CF completo es correcto (tipo ≠ 32, o monto ≥ umbral, o
    monto no determinable).
    """
    if doc.tipo_documento != 32:
        return None
    monto = _monto_total_ecf32(doc)
    if monto is None or monto >= UMBRAL_RFCE:
        return None
    return (
        "El e-CF tipo 32 con monto total menor a RD$250,000.00 debe enviarse "
        "como RFCE usando la acción /rfce/ (POST /api/documentos/{id}/rfce/)."
    )



# ── Auth ─────────────────────────────────────────────────────────────

@extend_schema(
    summary="Usuario autenticado",
    description="Retorna los datos del usuario actualmente autenticado vía JWT.",
    tags=["Auth"],
    responses={200: UserSerializer},
)
class CurrentUserView(APIView):
    """GET /api/auth/me/ — retorna el usuario autenticado."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        data = UserSerializer(request.user).data
        if hasattr(request, "user_profile") and request.user_profile is not None:
            data["profile"] = {
                "tenant_id": request.user_profile.tenant_id,
                "rol": request.user_profile.rol,
                "tenant_rnc": request.user_profile.tenant.rnc,
                "tenant_razon_social": request.user_profile.tenant.razon_social,
            }
        return Response(data)


@extend_schema(
    summary="Login — obtener token JWT",
    description="Envía usuario y contraseña para obtener access y refresh tokens.",
    tags=["Auth"],
)
class LoginView(TokenObtainPairView):
    """POST /api/auth/login/ — JWT login."""
    pass


@extend_schema(
    summary="Refrescar token JWT",
    description="Envía refresh token para obtener un nuevo access token.",
    tags=["Auth"],
)
class TokenRefreshViewSchema(TokenRefreshView):
    """POST /api/auth/refresh/ — JWT refresh."""
    pass


# ── Tenant ───────────────────────────────────────────────────────────

@extend_schema_view(
    list=extend_schema(summary="Listar tenants", tags=["Tenants"]),
    create=extend_schema(summary="Crear tenant", tags=["Tenants"]),
    retrieve=extend_schema(summary="Detalle tenant", tags=["Tenants"]),
    update=extend_schema(summary="Actualizar tenant", tags=["Tenants"]),
    partial_update=extend_schema(summary="Actualizar tenant (parcial)", tags=["Tenants"]),
    destroy=extend_schema(summary="Eliminar tenant", tags=["Tenants"]),
)
class TenantViewSet(viewsets.ModelViewSet):
    """CRUD de tenants (empresas contribuyentes).

    Solo super_admin puede crear/eliminar.
    tenant_admin puede ver y actualizar su propio tenant.
    """
    serializer_class = TenantSerializer
    permission_classes = [permissions.IsAuthenticated, TenantViewPermission]
    filterset_fields = ["rnc", "ambiente", "activo"]

    def get_queryset(self):
        return _get_tenant_queryset(self.request, Tenant)

    def perform_create(self, serializer):
        tenant = serializer.save()
        log_action(self.request, "create", "Tenant", tenant.pk,
                   changes={"rnc": {"new": tenant.rnc}, "razon_social": {"new": tenant.razon_social}})

    def perform_update(self, serializer):
        old_data = {"razon_social": serializer.instance.razon_social}
        tenant = serializer.save()
        log_action(self.request, "update", "Tenant", tenant.pk,
                   changes={"razon_social": {"old": old_data["razon_social"], "new": tenant.razon_social}})

    def perform_destroy(self, instance):
        log_action(self.request, "delete", "Tenant", instance.pk)
        instance.delete()

    # ── Contingencia (Instructivo Contingencia FE, DGII) ─────────────

    @extend_schema(
        summary="Estado actual de contingencia",
        description=(
            "Devuelve el registro de contingencia activo del tenant (si existe).\n\n"
            "Cuando hay una contingencia activa, el motor fuerza IndicadorEnvioDiferido=1 "
            "en los e-CF construidos (flujo offline hasta reestablecer conexión)."
        ),
        tags=["Contingencia"],
        responses={200: "Registro de contingencia activo o null"},
    )
    @action(detail=True, methods=["get"], url_path="contingencia-activa",
            permission_classes=[permissions.IsAuthenticated])
    def contingencia_activa(self, request, pk=None):
        """GET /api/tenants/{id}/contingencia-activa/ — registro activo o null."""
        tenant = self.get_object()
        activo = tenant.contingencias.filter(salida_en__isnull=True).first()
        if not activo:
            return Response({"en_contingencia": False, "registro": None})
        return Response({"en_contingencia": True, "registro": _contingencia_serialize(activo)})

    @extend_schema(
        summary="Histórico de contingencias",
        description="Lista todas las contingencias declaradas por el tenant (entradas y salidas).",
        tags=["Contingencia"],
    )
    @action(detail=True, methods=["get"], url_path="contingencia-historico",
            permission_classes=[permissions.IsAuthenticated])
    def contingencia_historico(self, request, pk=None):
        """GET /api/tenants/{id}/contingencia-historico/ — histórico completo."""
        tenant = self.get_object()
        registros = tenant.contingencias.all()
        return Response({
            "tenant": tenant.pk,
            "contingencias": [_contingencia_serialize(r) for r in registros],
        })

    @extend_schema(
        summary="Declarar entrada en contingencia",
        description=(
            "Declara la entrada del tenant en estado de contingencia (Total o Parcial), "
            "según el Instructivo Contingencia FE de la DGII. Requiere descripción del motivo.\n\n"
            "Mientras la contingencia esté activa, los e-CF construidos se generan con "
            "IndicadorEnvioDiferido=1 y quedan disponibles para reenvío al salir."
        ),
        tags=["Contingencia"],
        request=EntradaContingenciaSerializer,
    )
    @action(detail=True, methods=["post"], url_path="contingencia-entrada",
            permission_classes=[permissions.IsAuthenticated, IsSuperAdminOrTenantAdmin])
    def contingencia_entrada(self, request, pk=None):
        """POST /api/tenants/{id}/contingencia-entrada/ — inicia contingencia."""
        tenant = self.get_object()
        ser = EntradaContingenciaSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        if tenant.contingencias.filter(salida_en__isnull=True).exists():
            return Response(
                {"error": "El tenant ya tiene una contingencia activa. Declare la salida antes de iniciar otra."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        registro = RegistroContingencia.objects.create(
            tenant=tenant,
            modalidad=ser.validated_data["modalidad"],
            motivo=ser.validated_data["motivo"],
            descripcion=ser.validated_data.get("descripcion", ""),
        )
        log_action(request, "contingencia_entrada", "RegistroContingencia", registro.pk,
                   changes={"modalidad": {"new": registro.modalidad},
                            "motivo": {"new": registro.motivo}})
        return Response(_contingencia_serialize(registro), status=status.HTTP_201_CREATED)

    @extend_schema(
        summary="Declarar salida de contingencia",
        description=(
            "Cierra la contingencia activa del tenant. Una vez subsanada la causa, "
            "los e-CF emitidos en contingencia deben enviarse a la DGII en un plazo "
            "máximo de 72 horas (falta de conectividad) o 30 días (reemplazo de "
            "comprobantes no electrónicos)."
        ),
        tags=["Contingencia"],
        request=SalidaContingenciaSerializer,
    )
    @action(detail=True, methods=["post"], url_path="contingencia-salida",
            permission_classes=[permissions.IsAuthenticated, IsSuperAdminOrTenantAdmin])
    def contingencia_salida(self, request, pk=None):
        """POST /api/tenants/{id}/contingencia-salida/ — finaliza contingencia."""
        tenant = self.get_object()
        ser = SalidaContingenciaSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        activo = tenant.contingencias.filter(salida_en__isnull=True).first()
        if not activo:
            return Response(
                {"error": "El tenant no tiene una contingencia activa."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        activo.cerrar(ser.validated_data.get("descripcion", ""))
        log_action(request, "contingencia_salida", "RegistroContingencia", activo.pk)

        pendientes = DocumentoECF.objects.filter(
            tenant=tenant, estado=EstadoDocumento.EN_CONTINGENCIA,
        )
        return Response({
            "registro": _contingencia_serialize(activo),
            "pendientes_reenvio": pendientes.count(),
            "nota": "Envía los e-CF en contingencia con POST /api/documentos/batch-enviar/ dentro del plazo DGII.",
        })


# ── CertificadoDigital ──────────────────────────────────────────────

@extend_schema_view(
    list=extend_schema(summary="Listar certificados", tags=["Certificados"]),
    create=extend_schema(summary="Subir certificado .p12", tags=["Certificados"],
        description="Acepta certificado .p12 en base64 + password. Se cifra inmediatamente con Fernet."),
    retrieve=extend_schema(summary="Detalle certificado", tags=["Certificados"]),
    update=extend_schema(summary="Actualizar certificado", tags=["Certificados"]),
    partial_update=extend_schema(summary="Actualizar certificado (parcial)", tags=["Certificados"]),
    destroy=extend_schema(summary="Eliminar certificado", tags=["Certificados"]),
)
class CertificadoDigitalViewSet(viewsets.ModelViewSet):
    """Upload y gestión de certificados .p12 cifrados.

    Solo tenant_admin y super_admin pueden gestionar certificados.
    """
    permission_classes = [permissions.IsAuthenticated, IsSuperAdminOrTenantAdmin]

    def get_queryset(self):
        return _get_tenant_queryset(self.request, CertificadoDigital)

    def get_serializer_class(self):
        if self.action in ("list", "retrieve"):
            return CertificadoDigitalReadSerializer
        return CertificadoDigitalSerializer

    def create(self, request, *args, **kwargs):
        from .permissions import _resolve_profile
        profile = _resolve_profile(request)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cert = serializer.save(tenant=profile.tenant if profile else None)
        log_action(request, "create", "CertificadoDigital", cert.pk,
                   changes={"emisor_cn": {"new": cert.emisor_cn}, "numero_serie": {"new": cert.numero_serie}})
        return Response(
            CertificadoDigitalReadSerializer(cert).data,
            status=status.HTTP_201_CREATED,
        )

    def perform_destroy(self, instance):
        log_action(self.request, "delete", "CertificadoDigital", instance.pk,
                   changes={"emisor_cn": {"old": instance.emisor_cn}})
        instance.delete()


# ── SecuenciaNCF ────────────────────────────────────────────────────

@extend_schema_view(
    list=extend_schema(summary="Listar secuencias NCF", tags=["Secuencias NCF"]),
    create=extend_schema(summary="Crear secuencia NCF", tags=["Secuencias NCF"]),
    retrieve=extend_schema(summary="Detalle secuencia NCF", tags=["Secuencias NCF"]),
    update=extend_schema(summary="Actualizar secuencia NCF", tags=["Secuencias NCF"]),
    partial_update=extend_schema(summary="Actualizar secuencia NCF (parcial)", tags=["Secuencias NCF"]),
    destroy=extend_schema(summary="Eliminar secuencia NCF", tags=["Secuencias NCF"]),
)
class SecuenciaNCFViewSet(viewsets.ModelViewSet):
    """CRUD de secuencias NCF + acción reservar_siguiente_numero.

    Solo tenant_admin y super_admin pueden gestionar secuencias.
    emisor puede reservar números.
    """
    serializer_class = SecuenciaNCFSerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdminOrTenantAdmin]
    filterset_fields = ["tenant", "tipo_documento", "activa"]

    def get_queryset(self):
        return _get_tenant_queryset(self.request, SecuenciaNCF)

    def perform_create(self, serializer):
        from .permissions import _resolve_profile
        profile = _resolve_profile(self.request)
        secuencia = serializer.save(tenant=profile.tenant if profile else None)
        log_action(self.request, "create", "SecuenciaNCF", secuencia.pk,
                   changes={"tipo_documento": {"new": secuencia.tipo_documento},
                            "rango": {"new": f"{secuencia.rango_inicio}-{secuencia.rango_fin}"}})

    @extend_schema(
        summary="Reservar siguiente NCF",
        description="Reserva el siguiente número de la secuencia con lock de fila (select_for_update).",
        tags=["Secuencias NCF"],
        responses={200: ReservarNumeroSerializer},
    )
    @action(detail=True, methods=["post"], url_path="reservar", permission_classes=[permissions.IsAuthenticated, IsEmisor])
    def reservar(self, request, pk=None):
        """POST /api/secuencias/{id}/reservar/ — reserva el siguiente NCF."""
        secuencia = self.get_object()
        try:
            numero = secuencia.reservar_siguiente_numero()
        except ValueError as e:
            return Response(
                {"error": str(e)},
                status=status.HTTP_409_CONFLICT,
            )
        secuencia.refresh_from_db()
        log_action(request, "reservar_ncf", "SecuenciaNCF", secuencia.pk,
                   changes={"numero_reservado": {"new": numero}})
        return Response({
            "numero_reservado": numero,
            "proximo_numero": secuencia.proximo_numero,
            "agotada": secuencia.proximo_numero > secuencia.rango_fin,
        })


# ── DocumentoECF ────────────────────────────────────────────────────

@extend_schema_view(
    list=extend_schema(summary="Listar documentos e-CF", tags=["Documentos e-CF"]),
    create=extend_schema(summary="Crear documento e-CF", tags=["Documentos e-CF"]),
    retrieve=extend_schema(summary="Detalle documento e-CF", tags=["Documentos e-CF"]),
    update=extend_schema(summary="Actualizar documento e-CF", tags=["Documentos e-CF"]),
    partial_update=extend_schema(summary="Actualizar documento e-CF (parcial)", tags=["Documentos e-CF"]),
    destroy=extend_schema(summary="Eliminar documento e-CF", tags=["Documentos e-CF"]),
)
class DocumentoECFViewSet(viewsets.ModelViewSet):
    """CRUD de documentos e-CF + acciones de ciclo de vida.

    Acciones:
    - firmar: BORRADOR → FIRMADO (emisor)
    - enviar: FIRMADO → ENVIADO (emisor)
    - aceptar: ENVIADO → ACEPTADO (emisor)
    - rechazar: ENVIADO → RECHAZADO (emisor)
    - contingencia: BORRADOR → EN_CONTINGENCIA (emisor)
    - observar: ENVIADO → OBSERVADO (emisor)
    - anular: ACEPTADO → ANULADO (emisor)
    """
    permission_classes = [permissions.IsAuthenticated, IsLector]
    filterset_fields = ["tenant", "tipo_documento", "estado"]

    def get_queryset(self):
        qs = _get_tenant_queryset(self.request, DocumentoECF)
        qs = qs.select_related("tenant", "certificado")
        encf = self.request.query_params.get("encf")
        if encf:
            qs = qs.filter(encf=encf)
        return qs

    def get_serializer_class(self):
        if self.action == "retrieve":
            return DocumentoECFDetailSerializer
        return DocumentoECFSerializer

    def perform_create(self, serializer):
        from .permissions import _resolve_profile
        profile = _resolve_profile(self.request)
        doc = serializer.save(tenant=profile.tenant if profile else None)
        log_action(self.request, "create", "DocumentoECF", doc.pk,
                   changes={"encf": {"new": doc.encf}, "tipo_documento": {"new": doc.tipo_documento}})

    @extend_schema(
        summary="Construir, persistir y asignar e-NCF",
        description=(
            "Construye el XML (sin firmar), reserva e-NCF de la SecuenciaNCF "
            "del tenant si no se provee uno, y persiste el documento en BORRADOR. "
            "Luego: POST /{id}/firmar/ → POST /{id}/enviar/ → POST /{id}/consultar-estado/."
        ),
        tags=["Documentos e-CF"],
        request=None,
    )
    @action(detail=False, methods=["post"], url_path="build", permission_classes=[permissions.IsAuthenticated, IsEmisor])
    def build(self, request):
        """POST /api/documentos/build/ — construye y persiste un e-CF.

        Body: {tipo, encf(opcional), ...campos del build según tipo...}.
        Si no se envía encf, se reserva de la SecuenciaNCF del tenant.
        """
        from datetime import datetime

        from .permissions import _resolve_profile

        tipo_raw = request.data.get("tipo")
        try:
            tipo = int(tipo_raw)
        except (TypeError, ValueError):
            return Response(
                {"error": "Campo 'tipo' es obligatorio (31 | 32 | 33 | 34 | 41 | 43 | 44 | 45 | 46 | 47)."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        BUILDERS = {
            31: BuildECF31Serializer,
            32: BuildECF32Serializer,
            33: BuildECF33Serializer,
            34: BuildECF34Serializer,
            41: BuildECF41Serializer,
            43: BuildECF43Serializer,
            44: BuildECF44Serializer,
            45: BuildECF45Serializer,
            46: BuildECF46Serializer,
            47: BuildECF47Serializer,
        }
        serializer_cls = BUILDERS.get(tipo)
        if not serializer_cls:
            return Response(
                {"error": f"Tipo {tipo} no soportado. Use 31, 32, 33, 34, 41, 43, 44, 45, 46 o 47."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        profile = _resolve_profile(request)
        tenant = profile.tenant if profile else None
        if tenant is None:
            return Response(
                {"error": "El usuario no tiene un tenant asociado."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = dict(request.data)
        data.pop("tipo", None)

        encf = (data.get("encf") or "").strip()
        if not encf:
            try:
                encf = _reservar_encf(tenant, tipo)
            except ValueError as e:
                return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        data["encf"] = encf

        ser = serializer_cls(data=data)
        ser.is_valid(raise_exception=True)

        try:
            xml_bytes, fecha_hora_firma = _construir_xml(tipo, dict(ser.validated_data))
        except Exception as e:
            return Response(
                {"error": f"Error al construir el e-CF: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        fecha_emision_str = ser.validated_data["emisor"]["fecha_emision"]
        try:
            fecha_emision = datetime.strptime(fecha_emision_str, "%d-%m-%Y").date()
        except ValueError:
            return Response(
                {"error": "emisor.fecha_emision debe ser DD-MM-YYYY."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        doc = DocumentoECF.objects.create(
            tenant=tenant,
            tipo_documento=tipo,
            encf=encf,
            fecha_emision=fecha_emision,
            xml_unsigned=xml_bytes,
            estado=EstadoDocumento.BORRADOR,
        )
        log_action(request, "build", "DocumentoECF", doc.pk,
                   changes={"encf": {"new": encf}, "tipo_documento": {"new": tipo}})
        return Response(DocumentoECFSerializer(doc).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        summary="Firmar documento",
        description="Firma el documento con un certificado .p12. BORRADOR → FIRMADO.",
        tags=["Documentos e-CF"],
        request=FirmarDocumentoSerializer,
    )
    @action(detail=True, methods=["post"], url_path="firmar", permission_classes=[permissions.IsAuthenticated, IsEmisor])
    def firmar(self, request, pk=None):
        """POST /api/documentos/{id}/firmar/ — firma el documento con un certificado."""
        doc = self.get_object()
        ser = FirmarDocumentoSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        cert = get_object_or_404(
            CertificadoDigital, pk=ser.validated_data["certificado_id"], tenant=doc.tenant,
        )

        if not doc.xml_unsigned:
            return Response(
                {"error": "El documento no tiene XML unsigned para firmar."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            from ecf_signing import sign_ecf
            p12_bytes = cert.get_p12_bytes(cert.get_password())
            xml_signed = sign_ecf(bytes(doc.xml_unsigned), p12_bytes, cert.get_password())
            doc.marcar_firmado(xml_signed, cert)
        except Exception as e:
            return Response(
                {"error": f"Error al firmar: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        log_action(request, "sign", "DocumentoECF", doc.pk,
                   changes={"estado": {"new": "firmado"}, "certificado_id": {"new": cert.pk}})
        return Response(DocumentoECFSerializer(doc).data)

    @extend_schema(
        summary="Enviar a DGII",
        description="Envía el documento firmado a la DGII y obtiene track_id. FIRMADO → ENVIADO.",
        tags=["Documentos e-CF"],
        request=EnviarDocumentoSerializer,
    )
    @action(detail=True, methods=["post"], url_path="enviar", permission_classes=[permissions.IsAuthenticated, IsEmisor])
    def enviar(self, request, pk=None):
        """POST /api/documentos/{id}/enviar/ — envía a DGII y marca track_id."""
        doc = self.get_object()
        ser = EnviarDocumentoSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        if not doc.xml_signed:
            return Response(
                {"error": "El documento no está firmado."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        error_canal = _error_canal_rfce(doc)
        if error_canal:
            return Response(
                {"error": error_canal},
                status=status.HTTP_400_BAD_REQUEST,
            )

        cached = check_idempotency(doc.pk, doc.tenant_id)
        if cached:
            return Response(DocumentoECFSerializer(doc).data)

        try:
            from django.db import transaction
            from ecf_dgii_client.client import submit_ecf
            from ecf_dgii_client.exceptions import (
                ECFRejectionError,
                PermanentRejectionError,
                ECFSubmitTimeoutError,
                TemporaryDGIIError,
            )

            with transaction.atomic():
                doc = DocumentoECF.objects.select_for_update().get(
                    pk=doc.pk, tenant_id=doc.tenant_id,
                )
                if doc.estado in (
                    EstadoDocumento.ENVIADO,
                    EstadoDocumento.ACEPTADO,
                    EstadoDocumento.OBSERVADO,
                    EstadoDocumento.PENDIENTE_VERIFICAR,
                ):
                    return Response(DocumentoECFSerializer(doc).data)
                if doc.estado not in (
                    EstadoDocumento.FIRMADO,
                    EstadoDocumento.EN_CONTINGENCIA,
                    EstadoDocumento.RECHAZADO,
                ):
                    return Response(
                        {"error": f"No se puede enviar: estado actual es '{doc.get_estado_display()}'."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                with dgii_rate_limit():
                    result = submit_ecf(
                        bytes(doc.xml_signed),
                        _token_de(request, ser.validated_data, doc),
                        ambiente=doc.tenant.ambiente,
                    )
                track_id = result.get("trackId", result.get("TrackId", ""))
                doc.marcar_enviado(track_id)
                doc.dgii_response = result
                doc.save(update_fields=["dgii_response"])
        except ECFRejectionError as e:
            _registrar_rechazo(doc, e, "Enviar")
            return _respuesta_rechazo(e)
        except PermanentRejectionError as e:
            _registrar_rechazo(doc, e, "Enviar")
            return _respuesta_rechazo(e)
        except ECFSubmitTimeoutError as e:
            try:
                doc.marcar_pendiente_verificar(dgii_response={"error": str(e)})
                dispatch_webhooks(doc, "pendiente_verificacion")
            except ValueError:
                pass
            return Response(
                {
                    "error": (
                        "Timeout al enviar a DGII: resultado incierto. El documento "
                        f"quedó en '{doc.get_estado_display()}'. Consulte su estado "
                        "antes de reenviar para evitar duplicados."
                    ),
                    "estado": EstadoDocumento.PENDIENTE_VERIFICAR,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except TemporaryDGIIError as e:
            return Response(
                {"error": f"DGII no disponible (temporal). No se envió: {e}"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except Exception as e:
            return Response(
                {"error": f"Error al enviar a DGII: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        mark_submitted(doc.pk, doc.tenant_id, track_id)
        dispatch_webhooks(doc, "enviado")
        log_action(request, "send", "DocumentoECF", doc.pk,
                   changes={"estado": {"new": "enviado"}, "track_id": {"new": track_id}})
        return Response(DocumentoECFSerializer(doc).data)

    @extend_schema(
        summary="Marcar como aceptado",
        description="Marca el documento como aceptado por la DGII. ENVIADO → ACEPTADO.",
        tags=["Documentos e-CF"],
    )
    @action(detail=True, methods=["post"], url_path="aceptar", permission_classes=[permissions.IsAuthenticated, IsEmisor])
    def aceptar(self, request, pk=None):
        """POST /api/documentos/{id}/aceptar/ — marca como aceptado."""
        doc = self.get_object()
        try:
            doc.marcar_aceptado()
        except ValueError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        dispatch_webhooks(doc, "aceptado")
        log_action(request, "accept", "DocumentoECF", doc.pk,
                   changes={"estado": {"new": "aceptado"}})
        return Response(DocumentoECFSerializer(doc).data)

    @extend_schema(
        summary="Marcar como rechazado",
        description="Marca el documento como rechazado por la DGII. ENVIADO → RECHAZADO.",
        tags=["Documentos e-CF"],
    )
    @action(detail=True, methods=["post"], url_path="rechazar", permission_classes=[permissions.IsAuthenticated, IsEmisor])
    def rechazar(self, request, pk=None):
        """POST /api/documentos/{id}/rechazar/ — marca como rechazado."""
        doc = self.get_object()
        try:
            doc.marcar_rechazado(dgii_response=request.data.get("dgii_response"))
        except ValueError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        dispatch_webhooks(doc, "rechazado")
        log_action(request, "reject", "DocumentoECF", doc.pk,
                   changes={"estado": {"new": "rechazado"}})
        return Response(DocumentoECFSerializer(doc).data)

    @extend_schema(
        summary="Poner en contingencia",
        description="Pone el documento en estado de contingencia. BORRADOR → EN_CONTINGENCIA.",
        tags=["Documentos e-CF"],
    )
    @action(detail=True, methods=["post"], url_path="contingencia", permission_classes=[permissions.IsAuthenticated, IsEmisor])
    def contingencia(self, request, pk=None):
        """POST /api/documentos/{id}/contingencia/ — pone en contingencia."""
        doc = self.get_object()
        try:
            doc.marcar_contingencia()
        except ValueError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        log_action(request, "contingency", "DocumentoECF", doc.pk,
                   changes={"estado": {"new": "en_contingencia"}})
        return Response(DocumentoECFSerializer(doc).data)

    @extend_schema(
        summary="Anular e-CF aceptado",
        description=(
            "Anula un e-CF previamente aceptado emitiendo una Nota de Crédito "
            "Electrónica (tipo 34) que referencia al e-CF original. "
            "Requiere motivo. Irreversible."
        ),
        tags=["Documentos e-CF"],
        request=AnularDocumentoSerializer,
    )
    @action(detail=True, methods=["post"], url_path="anular", permission_classes=[permissions.IsAuthenticated, IsEmisor])
    def anular(self, request, pk=None):
        """POST /api/documentos/{id}/anular/ — emite NC tipo 34 y anula el e-CF.

        Un e-CF ACEPTADO no se borra del servicio de anulación de rangos
        (ese solo aplica a e-NCF no usados); se anula fiscalmente emitiendo
        una Nota de Crédito Electrónica tipo 34 que referencia al original.
        """
        from datetime import date

        doc = self.get_object()
        ser = AnularDocumentoSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        if doc.estado != EstadoDocumento.ACEPTADO:
            return Response(
                {"error": f"No se puede anular: estado actual es '{doc.get_estado_display()}'. Solo documentos aceptados pueden anularse."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not doc.xml_unsigned:
            return Response(
                {"error": "El documento no tiene XML original; no se puede emitir la Nota de Crédito."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            encf_nc = _reservar_encf(doc.tenant, 34)
        except ValueError as e:
            return Response(
                {"error": f"No se pudo reservar e-NCF para la Nota de Crédito: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        nc = None
        try:
            from ecf_signing import sign_ecf
            from ecf_dgii_client.client import submit_ecf
            from ecf_dgii_client.exceptions import (
                ECFRejectionError,
                PermanentRejectionError,
                ECFSubmitTimeoutError,
                TemporaryDGIIError,
            )

            data = _datos_nota_credito(doc, ser.validated_data["motivo"])
            data["encf"] = encf_nc
            xml_nc, _ = _construir_xml(34, data)

            cert = CertificadoDigital.objects.filter(
                tenant=doc.tenant, estado="activo",
            ).order_by("-fecha_activacion").first()
            if not cert:
                raise ValueError(
                    "No hay certificado activo para firmar la Nota de Crédito."
                )
            p12_bytes = cert.get_p12_bytes(cert.get_password())
            xml_firmado = sign_ecf(xml_nc, p12_bytes, cert.get_password())

            # Persiste la NC (firmada) ANTES de enviar para no perder el e-NCF
            # reservado si la DGII la rechaza o el envío es de resultado incierto.
            nc = DocumentoECF.objects.create(
                tenant=doc.tenant,
                tipo_documento=34,
                encf=encf_nc,
                fecha_emision=date.today(),
                xml_unsigned=xml_nc,
                xml_signed=xml_firmado,
                estado=EstadoDocumento.FIRMADO,
                certificado=cert,
            )

            token = _token_de(request, ser.validated_data, doc)
            with dgii_rate_limit():
                result = submit_ecf(
                    xml_firmado, token, ambiente=doc.tenant.ambiente,
                )
            track_id = result.get("trackId", result.get("TrackId", ""))
            nc.marcar_enviado(track_id)
            nc.dgii_response = result
            nc.save(update_fields=["dgii_response"])

            doc.marcar_anulado(motivo=ser.validated_data["motivo"], dgii_response=result)
            dispatch_webhooks(doc, "anulado")
            dispatch_webhooks(nc, "enviado")
        except ECFRejectionError as e:
            if nc is not None:
                _registrar_rechazo(nc, e, "Anular")
            return _respuesta_rechazo(e)
        except PermanentRejectionError as e:
            if nc is not None:
                _registrar_rechazo(nc, e, "Anular")
            return _respuesta_rechazo(e)
        except ECFSubmitTimeoutError as e:
            if nc is not None:
                try:
                    nc.marcar_pendiente_verificar(dgii_response={"error": str(e)})
                    dispatch_webhooks(nc, "pendiente_verificacion")
                except ValueError:
                    pass
            return Response(
                {
                    "error": (
                        "Timeout al anular: resultado incierto. El documento original "
                        f"sigue ACEPTADO y la Nota de Crédito quedó en "
                        f"'{EstadoDocumento.PENDIENTE_VERIFICAR}'. Consulte su estado "
                        "antes de reintentar para evitar duplicados."
                    ),
                    "estado": EstadoDocumento.PENDIENTE_VERIFICAR,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except TemporaryDGIIError as e:
            return Response(
                {
                    "error": (
                        "DGII no disponible (temporal). No se envió la Nota de Crédito; "
                        f"queda en '{EstadoDocumento.FIRMADO}' para reintentar: {e}"
                    ),
                    "estado": EstadoDocumento.FIRMADO,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except Exception as e:
            return Response(
                {"error": f"Error al anular e-CF: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        log_action(request, "anular", "DocumentoECF", doc.pk,
                   changes={"estado": {"new": "anulado"},
                            "nota_credito_encf": {"new": encf_nc},
                            "motivo": {"new": ser.validated_data["motivo"]}})
        data_resp = DocumentoECFSerializer(doc).data
        data_resp["nota_credito"] = DocumentoECFSerializer(nc).data
        return Response(data_resp)

    @extend_schema(
        summary="Marcar como observado",
        description="Marca el documento como observado por la DGII. ENVIADO → OBSERVADO.",
        tags=["Documentos e-CF"],
    )
    @action(detail=True, methods=["post"], url_path="observar", permission_classes=[permissions.IsAuthenticated, IsEmisor])
    def observar(self, request, pk=None):
        """POST /api/documentos/{id}/observar/ — marca como observado."""
        doc = self.get_object()
        try:
            doc.marcar_observado(dgii_response=request.data.get("dgii_response"))
        except ValueError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        dispatch_webhooks(doc, "observado")
        log_action(request, "observe", "DocumentoECF", doc.pk,
                   changes={"estado": {"new": "observado"}})
        return Response(DocumentoECFSerializer(doc).data)

    @extend_schema(
        summary="Consultar estado en DGII",
        description="Consulta el estado actual del documento en la DGII usando su track_id.",
        tags=["Documentos e-CF"],
    )
    @action(detail=True, methods=["post"], url_path="consultar-estado", permission_classes=[permissions.IsAuthenticated, IsEmisor])
    def consultar_estado(self, request, pk=None):
        """POST /api/documentos/{id}/consultar-estado/ — consulta estado en DGII.

        Si el documento no tiene track_id pero está en PENDIENTE_VERIFICAR
        (timeout incierto), se consulta por RNC emisor + eNCF (query_trackids).
        """
        doc = self.get_object()
        ser = ConsultarEstadoSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        token = _token_de(request, ser.validated_data, doc)

        try:
            from ecf_dgii_client.client import query_result_by_trackid, query_trackids

            if doc.track_id:
                result = query_result_by_trackid(
                    doc.track_id, token, ambiente=doc.tenant.ambiente,
                )
            elif doc.estado == EstadoDocumento.PENDIENTE_VERIFICAR:
                items = query_trackids(
                    doc.tenant.rnc, doc.encf, token,
                    ambiente=doc.tenant.ambiente,
                )
                if not items:
                    return Response(
                        {
                            "error": (
                                "La DGII no reporta ningún envío para este e-NCF. "
                                "El documento sigue pendiente de verificación."
                            ),
                            "estado": EstadoDocumento.PENDIENTE_VERIFICAR,
                        },
                        status=status.HTTP_404_NOT_FOUND,
                    )
                primer = items[0]
                track_id = primer.get("trackId") or primer.get("TrackId")
                if track_id:
                    doc.track_id = track_id
                    doc.save(update_fields=["track_id"])
                result = primer
            else:
                return Response(
                    {"error": "El documento no tiene track_id (no fue enviado)."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            dgii_estado = (result.get("estado") or "").lower()
            if "aceptado" in dgii_estado:
                doc.marcar_aceptado(dgii_response=result)
                dispatch_webhooks(doc, "aceptado")
                log_action(request, "accept", "DocumentoECF", doc.pk,
                           changes={"estado": {"new": "aceptado"}})
            elif "rechazado" in dgii_estado:
                doc.marcar_rechazado(dgii_response=result)
                dispatch_webhooks(doc, "rechazado")
                log_action(request, "reject", "DocumentoECF", doc.pk,
                           changes={"estado": {"new": "rechazado"}})
            elif "observado" in dgii_estado:
                doc.marcar_observado(dgii_response=result)
                dispatch_webhooks(doc, "observado")
                log_action(request, "observe", "DocumentoECF", doc.pk,
                           changes={"estado": {"new": "observado"}})
            else:
                doc.dgii_response = result
                doc.save(update_fields=["dgii_response"])
                dispatch_webhooks(doc, "consultar_estado")
        except ECFRejectionError as e:
            _registrar_rechazo(doc, e, "ConsultarEstado")
            return _respuesta_rechazo(e)
        except PermanentRejectionError as e:
            _registrar_rechazo(doc, e, "ConsultarEstado")
            return _respuesta_rechazo(e)
        except Exception as e:
            return Response(
                {"error": f"Error al consultar DGII: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(DocumentoECFSerializer(doc).data)

    @extend_schema(
        summary="Enviar tipo 32 como RFCE",
        description="Envía un documento tipo 32 como Resumen de Facturas de Consumo Electrónico. Facturas < $250k.",
        tags=["Documentos e-CF"],
    )
    @action(detail=True, methods=["post"], url_path="rfce", permission_classes=[permissions.IsAuthenticated, IsEmisor])
    def rfce(self, request, pk=None):
        """POST /api/documentos/{id}/rfce/ — envía tipo 32 como RFCE (facturas < $250k)."""
        doc = self.get_object()

        if doc.tipo_documento != 32:
            return Response(
                {"error": "RFCE solo aplica para facturas de consumo (tipo 32)."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ser = RFCEDocumentoSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        if not doc.xml_signed:
            return Response(
                {"error": "El documento no está firmado."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        cached = check_idempotency(doc.pk, doc.tenant_id)
        if cached:
            return Response(DocumentoECFSerializer(doc).data)

        try:
            from django.db import transaction
            from ecf_builder.resumen_consumo import (
                resumen_de_ecf32,
                codigo_seguridad_cf,
            )
            from ecf_builder import rfce_to_xml
            from ecf_signing import sign_ecf
            from ecf_dgii_client.client import submit_rfce
            from ecf_dgii_client.exceptions import (
                ECFRejectionError,
                PermanentRejectionError,
                ECFSubmitTimeoutError,
                TemporaryDGIIError,
            )

            with transaction.atomic():
                doc = DocumentoECF.objects.select_for_update().get(
                    pk=doc.pk, tenant_id=doc.tenant_id,
                )
                if doc.estado in (
                    EstadoDocumento.ENVIADO,
                    EstadoDocumento.ACEPTADO,
                    EstadoDocumento.OBSERVADO,
                    EstadoDocumento.PENDIENTE_VERIFICAR,
                ):
                    return Response(DocumentoECFSerializer(doc).data)
                if doc.estado not in (
                    EstadoDocumento.FIRMADO,
                    EstadoDocumento.EN_CONTINGENCIA,
                    EstadoDocumento.RECHAZADO,
                ):
                    return Response(
                        {"error": f"No se puede enviar RFCE: estado actual es '{doc.get_estado_display()}'."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                monto_ecf32 = _monto_total_ecf32(doc)
                if monto_ecf32 is not None and monto_ecf32 >= UMBRAL_RFCE:
                    return Response(
                        {"error": (
                            "RFCE solo aplica a facturas de consumo (tipo 32) con "
                            "monto total menor a RD$250,000.00. Envíe el e-CF 32 "
                            "completo con la acción /enviar/."
                        )},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                # 1. Derivar el resumen (RFCE) del e-CF 32 firmado ya almacenado.
                source = bytes(doc.xml_signed)
                resumen = resumen_de_ecf32(source)
                resumen.codigo_seguridad = codigo_seguridad_cf(source)

                # 2. Construir el XML del RFCE (se valida contra el XSD RFCE 32).
                xml_unsigned = rfce_to_xml(resumen)

                # 3. Firmar el RFCE con el certificado digital activo del emisor.
                cert = CertificadoDigital.objects.filter(
                    tenant=doc.tenant, estado="activo",
                ).order_by("-fecha_activacion").first()
                if cert is None:
                    return Response(
                        {"error": "No hay un certificado digital activo para firmar el RFCE."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                password = cert.get_password()
                xml_firmado = sign_ecf(
                    xml_unsigned,
                    cert.get_p12_bytes(password),
                    password,
                    inject_fecha_hora_firma=False,
                )

                with dgii_rate_limit():
                    result = submit_rfce(
                        xml_firmado,
                        _token_de(request, ser.validated_data, doc),
                        ambiente=doc.tenant.ambiente,
                    )
                track_id = result.get("trackId", result.get("TrackId", ""))
                doc.marcar_enviado(track_id)
                doc.dgii_response = result
                doc.save(update_fields=["dgii_response"])
        except ECFRejectionError as e:
            _registrar_rechazo(doc, e, "RFCE")
            return _respuesta_rechazo(e)
        except PermanentRejectionError as e:
            _registrar_rechazo(doc, e, "RFCE")
            return _respuesta_rechazo(e)
        except ECFSubmitTimeoutError as e:
            try:
                doc.marcar_pendiente_verificar(dgii_response={"error": str(e)})
                dispatch_webhooks(doc, "pendiente_verificacion")
            except ValueError:
                pass
            return Response(
                {
                    "error": (
                        "Timeout al enviar RFCE a DGII: resultado incierto. El documento "
                        f"quedó en '{doc.get_estado_display()}'. Consulte su estado "
                        "antes de reenviar para evitar duplicados."
                    ),
                    "estado": EstadoDocumento.PENDIENTE_VERIFICAR,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except TemporaryDGIIError as e:
            return Response(
                {"error": f"DGII no disponible (temporal). No se envió: {e}"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except Exception as e:
            return Response(
                {"error": f"Error al enviar RFCE a DGII: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        mark_submitted(doc.pk, doc.tenant_id, track_id)
        dispatch_webhooks(doc, "enviado")
        log_action(request, "send_rfce", "DocumentoECF", doc.pk,
                   changes={"estado": {"new": "enviado"}, "track_id": {"new": track_id}})
        return Response(DocumentoECFSerializer(doc).data)

    @extend_schema(
        summary="Envío batch a DGII",
        description="Envía múltiples documentos firmados a DGII en background. Retorna task_id para consultar estado.",
        tags=["Documentos e-CF"],
        request=BatchEnviarSerializer,
    )
    @action(detail=False, methods=["post"], url_path="batch-enviar", permission_classes=[permissions.IsAuthenticated, IsEmisor])
    def batch_enviar(self, request):
        """POST /api/documentos/batch-enviar/ — envía múltiples documentos firmados a DGII en background."""
        import uuid
        import threading

        ser = BatchEnviarSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        doc_ids = ser.validated_data["documento_ids"]
        token = ser.validated_data["token"]

        # Filtrar por tenant del usuario
        docs = self.get_queryset().filter(
            pk__in=doc_ids,
            estado__in=[EstadoDocumento.FIRMADO, EstadoDocumento.EN_CONTINGENCIA],
        )
        task_id = str(uuid.uuid4())

        # Store initial task state (in production use Redis/DB)
        from ecf_api.health import _metrics_lock
        # For now, just spawn background thread
        def process_batch():
            resultados = {"enviado": 0, "rechazado": 0, "pendiente_verificacion": 0,
                          "temporal": 0, "error": 0}
            for doc in docs:
                cached = check_idempotency(doc.pk, doc.tenant_id)
                if cached:
                    resultados["enviado"] += 1
                    continue
                status_, _detalle = _enviar_documento_batch(
                    doc, _token_para_batch(doc, token),
                )
                resultados[status_] = resultados.get(status_, 0) + 1
            _guardar_resultado_batch(task_id, resultados)

        threading.Thread(target=process_batch, daemon=True).start()

        return Response({
            "task_id": task_id,
            "status": "processing",
            "total_docs": docs.count(),
            "message": "Procesamiento en background. Consulte el estado con GET /api/documentos/batch-enviar/<task_id>/",
        }, status=status.HTTP_202_ACCEPTED)


# ── Build XML ───────────────────────────────────────────────────────

@extend_schema(
    summary="Construir XML sin firmar",
    description=(
        "Construye un e-CF XML sin firmar desde datos JSON estructurados.\n\n"
        "Tipos disponibles: 31 (Factura Crédito Fiscal), 32 (Factura Consumo), "
        "33 (Nota Débito), 34 (Nota Crédito), 41 (Comprobante de Compras), "
        "43 (Gastos Menores).\n\n"
        "Retorna el XML como string en campo 'xml' junto con la fecha_hora_firma."
    ),
    tags=["Build XML"],
    request=None,
    responses={200: {"type": "object", "properties": {
        "tipo_ecf": {"type": "integer"},
        "xml": {"type": "string", "description": "XML completo sin firmar"},
        "fecha_hora_firma": {"type": "string", "description": "DD-MM-YYYY HH:MM:SS"},
    }}},
)
class BuildXMLView(APIView):
    """POST /api/build/{tipo}/ — construye XML sin firmar desde datos JSON.

    Tipos: 31, 32, 33, 34, 41, 43, 44, 45, 46, 47.
    Retorna el XML como string en campo 'xml'.
    """
    permission_classes = [permissions.IsAuthenticated, IsEmisor]

    def post(self, request, tipo):
        tipo = int(tipo)

        BUILDERS = {
            31: BuildECF31Serializer,
            32: BuildECF32Serializer,
            33: BuildECF33Serializer,
            34: BuildECF34Serializer,
            41: BuildECF41Serializer,
            43: BuildECF43Serializer,
            44: BuildECF44Serializer,
            45: BuildECF45Serializer,
            46: BuildECF46Serializer,
            47: BuildECF47Serializer,
        }

        if tipo not in BUILDERS:
            return Response(
                {"error": f"Tipo {tipo} no soportado. Use 31, 32, 33, 34, 41, 43, 44, 45, 46 o 47."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer_cls = BUILDERS[tipo]
        ser = serializer_cls(data=request.data)
        ser.is_valid(raise_exception=True)

        data = dict(ser.validated_data)
        tenant_id = getattr(request, "user_profile", None) and request.user_profile.tenant_id
        en_contingencia = False
        if tenant_id:
            en_contingencia = RegistroContingencia.objects.filter(
                tenant_id=tenant_id, salida_en__isnull=True,
            ).exists()

        if en_contingencia:
            data["indicador_envio_diferido"] = 1

        try:
            xml_bytes, fecha_hora_firma = _construir_xml(tipo, data)
            return Response({
                "tipo_ecf": tipo,
                "xml": xml_bytes.decode("utf-8"),
                "fecha_hora_firma": fecha_hora_firma,
                "en_contingencia": en_contingencia,
                "indicador_envio_diferido": data.get("indicador_envio_diferido"),
            })

        except Exception as e:
            return Response(
                {"error": f"Error al construir XML: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )


# ── Anulación de rangos de e-NCF no usados (ANECF) ──────────────────


@extend_schema(
    summary="Anular rangos de e-NCF no usados",
    description=(
        "Envía a la DGII una Solicitud de Anulación de Rangos (servicio ANECF) "
        "para e-NCF que NUNCA fueron firmados/enviados. Un e-CF aceptado NO se "
        "anula con este servicio: se anula emitiendo una Nota de Crédito "
        "(tipo 34) vía POST /api/documentos/{id}/anular/."
    ),
    tags=["Documentos e-CF"],
    request=SolicitudAnulacionSerializer,
)
class AnularSecuenciasView(APIView):
    """POST /api/anulaciones/ — anula rangos de e-NCF no usados en la DGII."""
    permission_classes = [permissions.IsAuthenticated, IsSuperAdminOrTenantAdmin]

    def post(self, request):
        ser = SolicitudAnulacionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        profile = getattr(request, "user_profile", None)
        if profile is None or profile.tenant_id is None:
            return Response(
                {"error": "Usuario sin tenant asignado."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        tenant = Tenant.objects.get(pk=profile.tenant_id)

        cert = CertificadoDigital.objects.filter(
            tenant=tenant, estado="activo",
        ).order_by("-fecha_activacion").first()
        if not cert:
            return Response(
                {"error": "No hay certificado activo para firmar la solicitud."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from datetime import datetime, timedelta, timezone

        from ecf_builder.anulacion import (
            RangoAnulacion,
            SolicitudAnulacion,
            solicitud_anulacion_to_xml,
        )
        from ecf_signing import sign_ecf

        tz_rd = timezone(timedelta(hours=-4))
        solicitud = SolicitudAnulacion(
            rnc_emisor=tenant.rnc,
            fecha_hora_anulacion=datetime.now(tz_rd).strftime("%d-%m-%Y %H:%M:%S"),
            anulaciones=[
                RangoAnulacion(
                    no_linea=i,
                    tipo_ecf=a["tipo_ecf"],
                    secuencia_desde=a["secuencia_desde"],
                    secuencia_hasta=a["secuencia_hasta"],
                    cantidad=a.get("cantidad"),
                )
                for i, a in enumerate(ser.validated_data["anulaciones"], start=1)
            ],
        )

        try:
            xml = solicitud_anulacion_to_xml(solicitud)
            password = cert.get_password()
            xml_firmado = sign_ecf(
                xml, cert.get_p12_bytes(password), password,
                inject_fecha_hora_firma=False,
            )
        except Exception as e:
            return Response(
                {"error": f"Error al firmar la solicitud de anulación: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        token = (ser.validated_data.get("token") or "").strip() or _token_dgii_tenant(tenant)

        try:
            from ecf_dgii_client.client import anular_ecf
            from ecf_dgii_client.exceptions import (
                ECFRejectionError,
                ECFSubmitTimeoutError,
                PermanentRejectionError,
                TemporaryDGIIError,
            )

            with dgii_rate_limit():
                result = anular_ecf(xml_firmado, token, ambiente=tenant.ambiente)
        except ECFRejectionError as e:
            return _respuesta_rechazo(e)
        except PermanentRejectionError as e:
            return _respuesta_rechazo(e)
        except ECFSubmitTimeoutError as e:
            return Response(
                {"error": f"Timeout al anular: resultado incierto, no reintentar a ciegas: {e}"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except TemporaryDGIIError as e:
            return Response(
                {"error": f"DGII no disponible (temporal). No se envió la solicitud: {e}"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        log_action(request, "anular_secuencias", "Tenant", tenant.pk,
                   changes={"anulaciones": ser.validated_data["anulaciones"],
                            "respuesta": result})
        return Response(result)


# ── Receptor de e-CFs ──────────────────────────────────────────────


@extend_schema(
    summary="Estado de una tarea batch",
    description="Consulta el resultado de un envío batch por task_id.",
    tags=["Documentos e-CF"],
)
class BatchStatusView(APIView):
    """GET /api/documentos/batch-enviar/<task_id>/ — estado de la tarea batch."""

    permission_classes = [permissions.IsAuthenticated, IsEmisor]

    def get(self, request, task_id):
        from .batch_tasks import obtener_resultado
        resultado = obtener_resultado(task_id)
        if resultado is None:
            return Response(
                {"status": "processing", "message": "Tarea en proceso o desconocida."},
                status=status.HTTP_202_ACCEPTED,
            )
        return Response(resultado)


@extend_schema(
    summary="Recibir e-CF de otro contribuyente",
    description=(
        "Recibe un e-CF firmado de otro contribuyente y lo almacena como "
        "documento recibido. Acepta XML directo o en base64.\n\n"
        "Parsea el XML para extraer: encf, RNC emisor, razón social, "
        "monto total, total ITBIS, tipo de documento y fecha de emisión."
    ),
    tags=["Receptor"],
    request=RecibirECFSerializer,
    responses={201: {"type": "object", "properties": {
        "id": {"type": "integer"},
        "encf": {"type": "string"},
        "rnc_emisor": {"type": "string"},
        "estado": {"type": "string"},
    }}},
)
class RecibirECFView(APIView):
    """POST /api/recibir/ — recibe un e-CF de otro contribuyente."""
    permission_classes = [permissions.IsAuthenticated, IsEmisor]

    def post(self, request):
        ser = RecibirECFSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        # Validar que el tenant del request coincide con el del body
        tenant_id = ser.validated_data["tenant"]
        if hasattr(request, "user_profile") and request.user_profile is not None:
            if not request.user_profile.is_super_admin:
                if tenant_id != request.user_profile.tenant_id:
                    return Response(
                        {"error": "No tiene permiso para recibir e-CFs para otro tenant."},
                        status=status.HTTP_403_FORBIDDEN,
                    )

        tenant = get_object_or_404(Tenant, pk=tenant_id)

        import base64
        xml_data = ser.validated_data["xml_signed"]
        if ser.validated_data["formato"] == "base64":
            try:
                xml_bytes = base64.b64decode(xml_data)
            except Exception:
                return Response({"error": "base64 invalido."}, status=status.HTTP_400_BAD_REQUEST)
        else:
            xml_bytes = xml_data.encode("utf-8")

        try:
            from lxml import etree
            from ecf_signing.signer import _safe_parser
            root = etree.fromstring(xml_bytes, parser=_safe_parser())
            ns = {"ecf": "http://dgii.gov.do/ecf/v1"}

            def _find(tag):
                el = root.find(f".//ecf:{tag}", ns)
                return el if el is not None else root.find(f".//{tag}")

            encf_el = _find("Encf")
            rnc_el = _find("RNCEmisor")
            razon_el = _find("RazonSocialEmisor")
            monto_el = _find("MontoTotal")
            itbis_el = _find("TotalITBIS")
            tipo_el = _find("TipoECF")
            fecha_el = _find("FechaEmision")

            encf = encf_el.text if encf_el is not None else ""
            rnc_emisor = rnc_el.text if rnc_el is not None else ""
            razon_social = razon_el.text if razon_el is not None else ""
            monto_total = float(monto_el.text or 0) if monto_el is not None else 0
            total_itbis = float(itbis_el.text or 0) if itbis_el is not None else 0
            tipo_doc = int(tipo_el.text or 32) if tipo_el is not None else 32
            fecha_str = fecha_el.text if fecha_el is not None else None

            from datetime import datetime as dt
            fecha_emision = None
            if fecha_str:
                for fmt in ("%d-%m-%Y", "%Y-%m-%d"):
                    try:
                        fecha_emision = dt.strptime(fecha_str, fmt).date()
                        break
                    except ValueError:
                        continue
        except Exception as e:
            return Response({"error": f"Error al parsear XML: {e}"}, status=status.HTTP_400_BAD_REQUEST)

        if DocumentoECFRecibido.objects.filter(tenant=tenant, encf=encf).exists():
            return Response({"error": f"El e-CF {encf} ya fue recibido."}, status=status.HTTP_409_CONFLICT)

        recibido = DocumentoECFRecibido.objects.create(
            tenant=tenant, tipo_documento=tipo_doc, encf=encf,
            rnc_emisor=rnc_emisor, razon_social_emisor=razon_social,
            monto_total=monto_total, total_itbis=total_itbis,
            xml_signed=xml_bytes, fecha_emision=fecha_emision, estado="recibido",
        )
        log_action(request, "receive", "DocumentoECFRecibido", recibido.pk,
                   changes={"encf": {"new": encf}, "rnc_emisor": {"new": rnc_emisor}})
        return Response({"id": recibido.pk, "encf": encf, "rnc_emisor": rnc_emisor, "estado": "recibido"},
                        status=status.HTTP_201_CREATED)


@extend_schema(
    summary="Enviar Acuse de Recibo (ARECF)",
    description=(
        "Genera, firma y envía el Acuse de Recibo de un e-CF recibido al emisor.\n\n"
        "El ARECF confirma al emisor que su e-CF fue recibido (Estado 0) o no "
        "(Estado 1, con motivo). Se firma con el certificado .p12 del tenant "
        "receptor y se envía a la URL de recepción del emisor.\n\n"
        "El e-CF recibido debe pertenecer al tenant del usuario autenticado."
    ),
    tags=["Receptor"],
    request=EnviarAcuseSerializer,
)
class EnviarAcuseView(APIView):
    """POST /api/recibir/{id}/acuse/ — genera, firma y envía el ARECF."""
    permission_classes = [permissions.IsAuthenticated, IsEmisor]

    def post(self, request, pk):
        profile = _resolve_profile(request)
        if profile is None:
            return Response({"error": "No autenticado."}, status=status.HTTP_401_UNAUTHORIZED)

        qs = DocumentoECFRecibido.objects.all()
        if not profile.is_super_admin:
            qs = qs.filter(tenant_id=profile.tenant_id)
        recibido = qs.select_related("tenant").filter(pk=pk).first()
        if recibido is None:
            return Response({"error": "e-CF recibido no encontrado."}, status=status.HTTP_404_NOT_FOUND)

        tenant = recibido.tenant
        cert = (
            CertificadoDigital.objects.filter(tenant=tenant, estado="activo")
            .order_by("-fecha_activacion")
            .first()
        )
        if cert is None:
            return Response(
                {"error": "El tenant receptor no tiene un certificado digital activo."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ser = EnviarAcuseSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        from datetime import datetime as dt
        from ecf_builder.acuse import AcuseRecibo, acuse_to_xml
        from ecf_signing import sign_ecf

        acuse = AcuseRecibo(
            rnc_emisor=recibido.rnc_emisor,
            rnc_comprador=tenant.rnc,
            encf=recibido.encf,
            estado=data["estado"],
            motivo_no_recibido=data.get("motivo_no_recibido"),
            fecha_hora_acuse=dt.now().strftime("%d-%m-%Y %H:%M:%S"),
        )

        try:
            xml_unsigned = acuse_to_xml(acuse)
            p12_bytes = cert.get_p12_bytes(cert.get_password())
            xml_firmado = sign_ecf(
                xml_unsigned, p12_bytes, cert.get_password(),
                inject_fecha_hora_firma=False,
            )
        except Exception as e:
            recibido.marcar_acuse_error({"error": f"Error al firmar ARECF: {e}"})
            return Response(
                {"error": f"Error al firmar ARECF: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not data["enviar"]:
            recibido.marcar_acuse_enviado(xml_firmado, {"enviado": False})
            log_action(request, "acuse_generado", "DocumentoECFRecibido", recibido.pk,
                       changes={"encf": {"new": recibido.encf}, "estado_acuse": {"new": "pendiente"}})
            return Response({
                "id": recibido.pk, "encf": recibido.encf,
                "acuse_estado": "pendiente",
                "acuse_xml_b64": __import__("base64").b64encode(xml_firmado).decode("utf-8"),
            })

        try:
            from ecf_dgii_client.client import submit_arecf
            from ecf_dgii_client.rate_limiter import dgii_rate_limit
            with dgii_rate_limit():
                resultado = submit_arecf(
                    xml_firmado,
                    _obtener_token_dgii(recibido),
                    ambiente=tenant.ambiente,
                    url_receptor=data.get("url_receptor") or "",
                )
            recibido.marcar_acuse_enviado(xml_firmado, resultado)
        except Exception as e:
            recibido.marcar_acuse_error({"error": f"Error al enviar ARECF: {e}"})
            log_action(request, "acuse_error", "DocumentoECFRecibido", recibido.pk,
                       changes={"encf": {"new": recibido.encf}, "error": {"new": str(e)}})
            return Response(
                {"error": f"Error al enviar ARECF: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        log_action(request, "acuse", "DocumentoECFRecibido", recibido.pk,
                   changes={"encf": {"new": recibido.encf}, "acuse_estado": {"new": "enviado"}})
        return Response({
            "id": recibido.pk, "encf": recibido.encf,
            "acuse_estado": "enviado",
            "respuesta": resultado,
        })


@extend_schema(
    summary="Aprobar o rechazar comercialmente un e-CF recibido (ACECF)",
    description=(
        "Genera, firma y envía la Aprobación Comercial (ACECF) para el e-CF "
        "recibido. Estado 1 = Aceptado, Estado 2 = Rechazado (con "
        "DetalleMotivoRechazo). Se firma con el certificado .p12 del tenant "
        "receptor y se envía a la URL de recepción del emisor.\n\n"
        "El e-CF recibido debe pertenecer al tenant del usuario autenticado."
    ),
    tags=["Receptor"],
    request=EnviarAprobacionSerializer,
)
class EnviarAprobacionView(APIView):
    """POST /api/recibir/{id}/aprobacion/ — genera, firma y envía el ACECF."""
    permission_classes = [permissions.IsAuthenticated, IsEmisor]

    def post(self, request, pk):
        profile = _resolve_profile(request)
        if profile is None:
            return Response({"error": "No autenticado."}, status=status.HTTP_401_UNAUTHORIZED)

        qs = DocumentoECFRecibido.objects.all()
        if not profile.is_super_admin:
            qs = qs.filter(tenant_id=profile.tenant_id)
        recibido = qs.select_related("tenant").filter(pk=pk).first()
        if recibido is None:
            return Response({"error": "e-CF recibido no encontrado."}, status=status.HTTP_404_NOT_FOUND)

        tenant = recibido.tenant
        cert = (
            CertificadoDigital.objects.filter(tenant=tenant, estado="activo")
            .order_by("-fecha_activacion")
            .first()
        )
        if cert is None:
            return Response(
                {"error": "El tenant receptor no tiene un certificado digital activo."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ser = EnviarAprobacionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        from datetime import datetime as dt
        from ecf_builder.aprobacion import AprobacionComercial, acecf_to_xml
        from ecf_signing import sign_ecf

        aprobacion = AprobacionComercial(
            rnc_emisor=recibido.rnc_emisor,
            encf=recibido.encf,
            fecha_emision=(
                recibido.fecha_emision.strftime("%d-%m-%Y")
                if recibido.fecha_emision else ""
            ),
            monto_total=recibido.monto_total,
            rnc_comprador=tenant.rnc,
            estado=data["estado"],
            detalle_motivo_rechazo=data.get("detalle_motivo_rechazo"),
            fecha_hora_aprobacion=dt.now().strftime("%d-%m-%Y %H:%M:%S"),
        )

        try:
            xml_unsigned = acecf_to_xml(aprobacion)
            p12_bytes = cert.get_p12_bytes(cert.get_password())
            xml_firmado = sign_ecf(
                xml_unsigned, p12_bytes, cert.get_password(),
                inject_fecha_hora_firma=False,
            )
        except Exception as e:
            return Response(
                {"error": f"Error al firmar ACECF: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not data["enviar"]:
            log_action(request, "aprobacion_generada", "DocumentoECFRecibido", recibido.pk,
                       changes={"encf": {"new": recibido.encf}, "estado_aprobacion": {"new": "pendiente"}})
            return Response({
                "id": recibido.pk, "encf": recibido.encf,
                "aprobacion_estado": "pendiente",
                "aprobacion_xml_b64": __import__("base64").b64encode(xml_firmado).decode("utf-8"),
            })

        try:
            from ecf_dgii_client.client import submit_acecf
            from ecf_dgii_client.rate_limiter import dgii_rate_limit
            with dgii_rate_limit():
                resultado = submit_acecf(
                    xml_firmado,
                    _obtener_token_dgii(recibido),
                    ambiente=tenant.ambiente,
                    url_aceptacion=data.get("url_aceptacion") or "",
                )
        except Exception as e:
            log_action(request, "aprobacion_error", "DocumentoECFRecibido", recibido.pk,
                       changes={"encf": {"new": recibido.encf}, "error": {"new": str(e)}})
            return Response(
                {"error": f"Error al enviar ACECF: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        log_action(request, "aprobacion", "DocumentoECFRecibido", recibido.pk,
                   changes={"encf": {"new": recibido.encf}, "aprobacion_estado": {"new": "enviado"}})
        return Response({
            "id": recibido.pk, "encf": recibido.encf,
            "aprobacion_estado": "enviado",
            "respuesta": resultado,
        })


# ── Catálogos DGII ─────────────────────────────────────────────────


CATALOGOS = {
    "unidades_medida": [
        {"codigo": 1, "nombre": "Unidad"}, {"codigo": 2, "nombre": "Gramos"},
        {"codigo": 3, "nombre": "Kilogramos"}, {"codigo": 4, "nombre": "Litros"},
        {"codigo": 5, "nombre": "Galones"}, {"codigo": 6, "nombre": "Onzas"},
        {"codigo": 7, "nombre": "Metro"}, {"codigo": 8, "nombre": "Metro Cuadrado"},
        {"codigo": 9, "nombre": "Metro Cubico"}, {"codigo": 10, "nombre": "Pieza"},
        {"codigo": 11, "nombre": "Par"}, {"codigo": 12, "nombre": "Docena"},
        {"codigo": 13, "nombre": "Quintal"}, {"codigo": 14, "nombre": "Tonelada"},
        {"codigo": 15, "nombre": "Medio"},
    ],
    "tipos_pago": [
        {"codigo": 1, "nombre": "Contado"}, {"codigo": 2, "nombre": "Credito"},
        {"codigo": 3, "nombre": "Tarjeta Credito"}, {"codigo": 4, "nombre": "Tarjeta Debito"},
        {"codigo": 5, "nombre": "Cheque"},
    ],
    "tipos_ingresos": [
        {"codigo": "01", "nombre": "Ventas"}, {"codigo": "02", "nombre": "Servicios"},
        {"codigo": "03", "nombre": "Both"},
    ],
    "indicador_facturacion": [
        {"codigo": 1, "nombre": "Fisico"}, {"codigo": 2, "nombre": "Electronico"},
    ],
    "indicador_bien_servicio": [
        {"codigo": 1, "nombre": "Bien"}, {"codigo": 2, "nombre": "Servicio"},
    ],
    "codigo_modificacion": [
        {"codigo": 1, "nombre": "Anula"}, {"codigo": 2, "nombre": "Corrige Texto"},
        {"codigo": 3, "nombre": "Corrige Montos"}, {"codigo": 4, "nombre": "Reemplazo"},
        {"codigo": 5, "nombre": "Ref. Consumo"},
    ],
}


@extend_schema(
    summary="Listar catálogos DGII",
    description="Lista los nombres de catálogos disponibles.",
    tags=["Catálogos"],
    responses={200: {"type": "object", "properties": {"catalogos": {"type": "array", "items": {"type": "string"}}}}},
)
class CatalogoListView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsLector]

    def get(self, request):
        return Response({"catalogos": list(CATALOGOS.keys())})


@extend_schema(
    summary="Detalle de catálogo DGII",
    description="Retorna los ítems del catálogo específico por nombre.",
    tags=["Catálogos"],
    responses={200: {"type": "object", "properties": {"nombre": {"type": "string"}, "items": {"type": "array"}}}},
)
class CatalogoRetrieveView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsLector]

    def get(self, request, nombre):
        if nombre not in CATALOGOS:
            return Response(
                {"error": f"Catalogo '{nombre}' no encontrado. Disponibles: {list(CATALOGOS.keys())}"},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response({"nombre": nombre, "items": CATALOGOS[nombre]})


# ── Export / Backup ─────────────────────────────────────────────────


@extend_schema(
    summary="Descargar XML de documento",
    description="Descarga el XML firmado (o sin firmar) de un documento e-CF como archivo adjunto.",
    tags=["Export"],
    responses={200: OpenApiTypes.BINARY},
)
class ExportDocumentoView(APIView):
    """GET /api/export/{id}/ — descarga el XML de un documento."""
    permission_classes = [permissions.IsAuthenticated, IsLector]

    def get(self, request, pk):
        from .permissions import _resolve_profile
        profile = _resolve_profile(request)
        if not profile:
            return Response({"error": "No autenticado"}, status=status.HTTP_401_UNAUTHORIZED)

        qs = DocumentoECF.objects.all()
        if not profile.is_super_admin:
            qs = qs.filter(tenant_id=profile.tenant_id)
        doc = qs.filter(pk=pk).first()
        if doc is None:
            from django.http import Http404
            raise Http404

        xml_data = doc.xml_signed or doc.xml_unsigned
        if not xml_data:
            return Response({"error": "El documento no tiene XML."}, status=status.HTTP_404_NOT_FOUND)
        from django.http import HttpResponse
        resp = HttpResponse(bytes(xml_data), content_type="application/xml")
        resp["Content-Disposition"] = f'attachment; filename="{doc.encf}.xml"'
        return resp


@extend_schema(
    summary="Representación Impresa (PDF)",
    description=(
        "Descarga la Representación Impresa de un e-CF en PDF, generada desde "
        "el XML del documento (tipos 31/32/33/34). Incluye emisor, comprador, "
        "detalle de bienes/servicios, totales (gravado, exento, ITBIS, impuestos "
        "adicionales como Propina Legal) y referencia al original para ND/NC."
    ),
    tags=["Export"],
    responses={200: {"description": "PDF de la Representación Impresa"}},
)
class RepresentacionImpresaView(APIView):
    """GET /api/export/{id}/representacion/ — descarga la RI del documento en PDF."""
    permission_classes = [permissions.IsAuthenticated, IsLector]

    def get(self, request, pk):
        from .permissions import _resolve_profile
        profile = _resolve_profile(request)
        if not profile:
            return Response({"error": "No autenticado"}, status=status.HTTP_401_UNAUTHORIZED)

        qs = DocumentoECF.objects.all()
        if not profile.is_super_admin:
            qs = qs.filter(tenant_id=profile.tenant_id)
        doc = qs.filter(pk=pk).first()
        if doc is None:
            from django.http import Http404
            raise Http404

        try:
            from .representacion import generar_representacion_impresa
            pdf_bytes = generar_representacion_impresa(doc)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except Exception:
            logger.exception("Error generando la Representación Impresa de %s", doc.encf)
            return Response(
                {"error": "No se pudo generar la Representación Impresa."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        from django.http import HttpResponse
        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{doc.encf}_RI.pdf"'
        return resp


@extend_schema(
    summary="Historial de documentos",
    description=(
        "Retorna el historial completo de documentos e-CF de un tenant como JSON.\n\n"
        "Incluye: encf, tipo_documento, estado, track_id, fecha_emision, "
        "creado_en, firmado_en, enviado_en, aceptado_en, rechazado_en."
    ),
    tags=["Export"],
    responses={200: {"type": "object", "properties": {
        "tenant": {"type": "object"},
        "total_documentos": {"type": "integer"},
        "documentos": {"type": "array"},
    }}},
)
class ExportHistorialView(APIView):
    """GET /api/export/historial/{tenant_id}/ — historial de docs como JSON."""
    permission_classes = [permissions.IsAuthenticated, IsLector]

    def get(self, request, tenant_id):
        from .permissions import _resolve_profile
        profile = _resolve_profile(request)
        if not profile:
            return Response({"error": "No autenticado"}, status=status.HTTP_401_UNAUTHORIZED)

        if not profile.is_super_admin and tenant_id != profile.tenant_id:
            return Response({"error": "No tiene acceso a este tenant."},
                            status=status.HTTP_403_FORBIDDEN)

        tenant = get_object_or_404(Tenant, pk=tenant_id)
        docs = DocumentoECF.objects.filter(tenant=tenant).order_by("-creado_en")
        historial = []
        for doc in docs:
            historial.append({
                "encf": doc.encf, "tipo_documento": doc.tipo_documento,
                "estado": doc.estado, "track_id": doc.track_id,
                "fecha_emision": doc.fecha_emision.isoformat(),
                "creado_en": doc.creado_en.isoformat(),
                "firmado_en": doc.firmado_en.isoformat() if doc.firmado_en else None,
                "enviado_en": doc.enviado_en.isoformat() if doc.enviado_en else None,
                "aceptado_en": doc.aceptado_en.isoformat() if doc.aceptado_en else None,
                "rechazado_en": doc.rechazado_en.isoformat() if doc.rechazado_en else None,
            })
        from django.http import JsonResponse
        return JsonResponse({
            "tenant": {"id": tenant.pk, "rnc": tenant.rnc, "razon_social": tenant.razon_social},
            "total_documentos": len(historial), "documentos": historial,
        })


# ── Webhooks ────────────────────────────────────────────────────────


@extend_schema_view(
    list=extend_schema(summary="Listar webhooks", tags=["Webhooks"]),
    create=extend_schema(summary="Crear webhook", tags=["Webhooks"]),
    retrieve=extend_schema(summary="Detalle webhook", tags=["Webhooks"]),
    update=extend_schema(summary="Actualizar webhook", tags=["Webhooks"]),
    partial_update=extend_schema(summary="Actualizar webhook (parcial)", tags=["Webhooks"]),
    destroy=extend_schema(summary="Eliminar webhook", tags=["Webhooks"]),
)
class WebhookViewSet(viewsets.ModelViewSet):
    """CRUD de suscripciones a webhooks para notificaciones de estado.

    Solo tenant_admin y super_admin pueden gestionar webhooks.
    """
    serializer_class = WebhookSubscriptionSerializer
    permission_classes = [permissions.IsAuthenticated, IsSuperAdminOrTenantAdmin]

    def get_queryset(self):
        return _get_tenant_queryset(self.request, WebhookSubscription)

    def perform_create(self, serializer):
        from .permissions import _resolve_profile
        profile = _resolve_profile(self.request)
        webhook = serializer.save(tenant=profile.tenant if profile else None)
        log_action(self.request, "create", "WebhookSubscription", webhook.pk,
                   changes={"url": {"new": webhook.url}})

    def perform_destroy(self, instance):
        log_action(self.request, "delete", "WebhookSubscription", instance.pk,
                   changes={"url": {"old": instance.url}})
        instance.delete()
