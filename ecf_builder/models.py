"""
Dataclasses para construir documentos e-CF tipos 31, 32, 33 y 34.

Campos obligatorios según XSD marcados sin default.
Campos opcionales con default=None.
Listas opcionales con default_factory=list.

Fechas como str en formato DD-MM-YYYY (lo que exige la DGII).
FechaHoraFirma como str en formato DD-MM-YYYY HH:MM:SS.

Fuentes:
- XSD e-CF 31 v.1.0.xsd  → tipo_ecf=31 (Factura Crédito Fiscal)
- XSD e-CF 32 v.1.0.xsd  → tipo_ecf=32 (Factura Consumo)
- XSD e-CF 33 v.1.0.xsd  → tipo_ecf=33 (Nota de Débito)
  - IdDoc: FechaVencimientoSecuencia obligatorio (línea 13 del XSD)
  - InformacionReferencia: OBLIGATORIO (línea 427 del XSD)
  - CodigoModificacion: 1=Anula, 2=Corrige texto, 3=Corrige montos,
    4=Reemplazo contingencia, 5=Ref. Factura Consumo (línea 641)
- XSD e-CF 34 v.1.0.xsd  → tipo_ecf=34 (Nota de Crédito)
  - IdDoc: IndicadorNotaCredito obligatorio (0=<=30d, 1=>30d, línea 499)
  - IdDoc SIN: TerminoPago, TablaFormasPago, TipoCuentaPago,
    NumeroCuentaPago, BancoPago
  - InformacionReferencia: OBLIGATORIO (línea 409 del XSD)
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


# ---------------------------------------------------------------------------
# Enums como literales (no se usa enum.Enum para mantener stdlib puro y
# evitar conversiones al serializar a XML)
# ---------------------------------------------------------------------------

# TipoeCF: 31=Crédito Fiscal, 32=Consumo, 33=Débito, 34=Crédito
# TipoPago: 1=Contado, 2=Crédito, 3=Gratuito
# TipoIngresos: "01".."06"
# FormaPago: 1..8
# IndicadorFacturacion: 0..4
# IndicadorBienoServicio: 1=Bien, 2=Servicio
# CodigoModificacion: 1..5 (solo tipos 33/34)
# IndicadorNotaCredito: 0..1 (solo tipo 34)


@dataclass
class FormaDePago:
    forma_pago: int          # 1..8
    monto_pago: str          # Decimal18


@dataclass
class IdDoc:
    tipo_ecf: int            # 31 | 32
    encf: str                # 13 chars alfanuméricos
    tipo_ingresos: str       # "01".."06"
    tipo_pago: int           # 1..3
    fecha_vencimiento_secuencia: Optional[str] = None   # DD-MM-YYYY, obligatorio en 31
    indicador_envio_diferido: Optional[int] = None
    indicador_monto_gravado: Optional[int] = None
    indicador_servicio_todo_incluido: Optional[int] = None
    fecha_limite_pago: Optional[str] = None
    termino_pago: Optional[str] = None
    formas_pago: list[FormaDePago] = field(default_factory=list)
    tipo_cuenta_pago: Optional[str] = None
    numero_cuenta_pago: Optional[str] = None
    banco_pago: Optional[str] = None
    fecha_desde: Optional[str] = None
    fecha_hasta: Optional[str] = None
    total_paginas: Optional[int] = None


@dataclass
class IdDoc33:
    """IdDoc para tipo 33 (Nota de Débito) — FechaVencimientoSecuencia obligatorio."""
    tipo_ecf: int = 33
    encf: str = ""
    fecha_vencimiento_secuencia: str = ""   # DD-MM-YYYY, OBLIGATORIO en 33
    indicador_envio_diferido: Optional[int] = None
    indicador_monto_gravado: Optional[int] = None
    indicador_servicio_todo_incluido: Optional[int] = None
    tipo_ingresos: Optional[str] = None     # "01".."06"
    tipo_pago: int = 1
    fecha_limite_pago: Optional[str] = None
    termino_pago: Optional[str] = None
    formas_pago: list[FormaDePago] = field(default_factory=list)
    tipo_cuenta_pago: Optional[str] = None
    numero_cuenta_pago: Optional[str] = None
    banco_pago: Optional[str] = None
    fecha_desde: Optional[str] = None
    fecha_hasta: Optional[str] = None
    total_paginas: Optional[int] = None


@dataclass
class IdDoc34:
    """IdDoc para tipo 34 (Nota de Crédito) — IndicadorNotaCredito obligatorio.

    SIN: TerminoPago, TablaFormasPago, TipoCuentaPago, NumeroCuentaPago,
    BancoPago (no existen en el XSD de tipo 34).
    Fuente: e-CF 34 v.1.0.xsd, líneas 8-25.
    """
    tipo_ecf: int = 34
    encf: str = ""
    indicador_nota_credito: int = 0   # 0=<=30d, 1=>30d, OBLIGATORIO
    indicador_envio_diferido: Optional[int] = None
    indicador_monto_gravado: Optional[int] = None
    indicador_servicio_todo_incluido: Optional[int] = None
    tipo_ingresos: Optional[str] = None
    tipo_pago: int = 1
    fecha_limite_pago: Optional[str] = None
    fecha_desde: Optional[str] = None
    fecha_hasta: Optional[str] = None
    total_paginas: Optional[int] = None


@dataclass
class Emisor:
    rnc_emisor: str                  # 9 u 11 dígitos
    razon_social_emisor: str
    direccion_emisor: str
    fecha_emision: str               # DD-MM-YYYY
    nombre_comercial: Optional[str] = None
    sucursal: Optional[str] = None
    municipio: Optional[str] = None
    provincia: Optional[str] = None
    telefonos: list[str] = field(default_factory=list)   # max 3, formato NNN-NNN-NNNN
    correo_emisor: Optional[str] = None
    web_site: Optional[str] = None
    actividad_economica: Optional[str] = None
    codigo_vendedor: Optional[str] = None
    numero_factura_interna: Optional[str] = None
    numero_pedido_interno: Optional[int] = None
    zona_venta: Optional[str] = None
    ruta_venta: Optional[str] = None
    informacion_adicional_emisor: Optional[str] = None


@dataclass
class Comprador31:
    """Comprador para e-CF tipo 31 — RNC y RazonSocial obligatorios."""
    rnc_comprador: str
    razon_social_comprador: str
    contacto_comprador: Optional[str] = None
    correo_comprador: Optional[str] = None
    direccion_comprador: Optional[str] = None
    municipio_comprador: Optional[str] = None
    provincia_comprador: Optional[str] = None
    fecha_entrega: Optional[str] = None
    contacto_entrega: Optional[str] = None
    direccion_entrega: Optional[str] = None
    telefono_adicional: Optional[str] = None
    fecha_orden_compra: Optional[str] = None
    numero_orden_compra: Optional[str] = None
    codigo_interno_comprador: Optional[str] = None
    responsable_pago: Optional[str] = None
    informacion_adicional_comprador: Optional[str] = None


@dataclass
class Comprador32:
    """Comprador para e-CF tipo 32 — todos los campos opcionales."""
    rnc_comprador: Optional[str] = None
    identificador_extranjero: Optional[str] = None
    razon_social_comprador: Optional[str] = None
    contacto_comprador: Optional[str] = None
    correo_comprador: Optional[str] = None
    direccion_comprador: Optional[str] = None
    municipio_comprador: Optional[str] = None
    provincia_comprador: Optional[str] = None
    fecha_entrega: Optional[str] = None
    contacto_entrega: Optional[str] = None
    direccion_entrega: Optional[str] = None
    telefono_adicional: Optional[str] = None
    fecha_orden_compra: Optional[str] = None
    numero_orden_compra: Optional[str] = None
    codigo_interno_comprador: Optional[str] = None
    responsable_pago: Optional[str] = None
    informacion_adicional_comprador: Optional[str] = None


@dataclass
class Totales:
    monto_total: str                 # Decimal18, obligatorio
    monto_gravado_total: Optional[str] = None
    monto_gravado_i1: Optional[str] = None
    monto_gravado_i2: Optional[str] = None
    monto_gravado_i3: Optional[str] = None
    monto_exento: Optional[str] = None
    itbis1: Optional[int] = None
    itbis2: Optional[int] = None
    itbis3: Optional[int] = None
    total_itbis: Optional[str] = None
    total_itbis1: Optional[str] = None
    total_itbis2: Optional[str] = None
    total_itbis3: Optional[str] = None
    monto_no_facturable: Optional[str] = None
    monto_periodo: Optional[str] = None
    saldo_anterior: Optional[str] = None
    monto_avance_pago: Optional[str] = None
    valor_pagar: Optional[str] = None
    # Retenciones solo en tipo 31
    total_itbis_retenido: Optional[str] = None
    total_isr_retencion: Optional[str] = None
    total_itbis_percepcion: Optional[str] = None
    total_isr_percepcion: Optional[str] = None
    # Impuestos adicionales (ej. Propina Legal en restaurantes)
    monto_impuesto_adicional: Optional[str] = None
    impuestos_adicionales: list[ImpuestoAdicional] = field(default_factory=list)
    # OtraMoneda para 44/45 - impuestos adicionales
    monto_impuesto_adicional_otra_moneda: Optional[str] = None
    impuestos_adicionales_otra_moneda: list = field(default_factory=list)


@dataclass
class Retencion:
    indicador_agente_retencion_o_percepcion: Optional[int] = None
    monto_itbis_retenido: Optional[str] = None
    monto_isr_retenido: Optional[str] = None


@dataclass
class ImpuestoAdicional:
    """Impuesto adicional distinto de ITBIS.

    Uso típico en restaurantes: Propina Legal (TipoImpuesto 001, tasa 10%).
    Fuente: e-CF 32 v.1.0.xsd líneas 145-160 (ImpuestosAdicionales).
    """
    tipo_impuesto: str                          # "001" = Propina Legal
    tasa_impuesto_adicional: str                # "10.00"
    monto_impuesto_selectivo_consumo_especifico: Optional[str] = None
    monto_impuesto_selectivo_consumo_advalorem: Optional[str] = None
    otros_impuestos_adicionales: Optional[str] = None


@dataclass
class Item:
    numero_linea: int                # 1..1000
    indicador_facturacion: int       # 0..4
    nombre_item: str
    indicador_bien_o_servicio: int   # 1=Bien, 2=Servicio
    cantidad_item: str               # Decimal18 > 0
    precio_unitario_item: str        # Decimal20
    monto_item: str                  # Decimal18
    descripcion_item: Optional[str] = None
    unidad_medida: Optional[int] = None
    precio_unitario_referencia: Optional[str] = None
    descuento_monto: Optional[str] = None
    recargo_monto: Optional[str] = None
    retencion: Optional[Retencion] = None   # solo tipo 31


@dataclass
class InformacionReferencia:
    """Referencia al e-CF original que se está modificando.

    OBLIGATORIO en tipos 33 (Nota de Débito) y 34 (Nota de Crédito).
    Opcional en tipos 31 y 32.

    Fuente: e-CF 33 v.1.0.xsd línea 427, e-CF 34 v.1.0.xsd línea 409.
    """
    ncf_modificado: str                    # AlfNum11a19, OBLIGATORIO
    fecha_ncf_modificado: str              # DD-MM-YYYY, OBLIGATORIO
    codigo_modificacion: int               # 1..5, OBLIGATORIO
    rnc_otro_contribuyente: Optional[str] = None   # RNCValidationType
    razon_modificacion: Optional[str] = None       # AlfNum90


@dataclass
class Transporte:
    """Sección Transporte (opcional) para e-CF 44."""
    conductor: Optional[str] = None
    documento_transporte: Optional[str] = None
    ficha: Optional[str] = None
    placa: Optional[str] = None
    ruta_transporte: Optional[str] = None
    zona_transporte: Optional[str] = None
    numero_albaran: Optional[str] = None


@dataclass
class ImpuestoAdicionalItem:
    """Impuesto adicional dentro de TablaImpuestoAdicional por ítem (máx 2).

    En el XSD 44, solo TipoImpuesto es obligatorio a nivel de ítem.
    """
    tipo_impuesto: str
    tasa_impuesto_adicional: Optional[str] = None
    otros_impuestos_adicionales: Optional[str] = None


@dataclass
class Subtotal:
    """Subtotal dentro de la sección Subtotales.

    Fuente: e-CF 33 v.1.0.xsd línea 344.
    """
    numero_subtotal: Optional[int] = None
    descripcion_subtotal: Optional[str] = None
    orden: Optional[int] = None
    sub_total_monto_gravado_total: Optional[str] = None
    sub_total_monto_gravado_i1: Optional[str] = None
    sub_total_monto_gravado_i2: Optional[str] = None
    sub_total_monto_gravado_i3: Optional[str] = None
    sub_tota_itbis: Optional[str] = None
    sub_tota_itbis1: Optional[str] = None
    sub_tota_itbis2: Optional[str] = None
    sub_tota_itbis3: Optional[str] = None
    sub_total_impuesto_adicional: Optional[str] = None
    sub_total_exento: Optional[str] = None
    monto_sub_total: Optional[str] = None
    lineas: Optional[int] = None


@dataclass
class DescuentoORecargo:
    """Descuento o recargo a nivel de documento.

    Fuente: e-CF 33 v.1.0.xsd línea 371.
    """
    numero_linea: int                           # OBLIGATORIO
    tipo_ajuste: int                            # OBLIGATORIO
    indicador_norma_1007: Optional[int] = None
    descripcion_descuentoo_recargo: Optional[str] = None
    tipo_valor: Optional[int] = None
    valor_descuentoo_recargo: Optional[str] = None
    monto_descuentoo_recargo: Optional[str] = None
    monto_descuentoo_recargo_otra_moneda: Optional[str] = None
    indicador_facturacion_descuentoo_recargo: Optional[int] = None


@dataclass
class ECF31:
    """Factura de Crédito Fiscal Electrónica."""
    id_doc: IdDoc
    emisor: Emisor
    comprador: Comprador31
    totales: Totales
    items: list[Item]
    fecha_hora_firma: str            # DD-MM-YYYY HH:MM:SS


@dataclass
class ECF32:
    """Factura de Consumo Electrónica."""
    id_doc: IdDoc
    emisor: Emisor
    comprador: Comprador32
    totales: Totales
    items: list[Item]
    fecha_hora_firma: str            # DD-MM-YYYY HH:MM:SS
    informacion_referencia: Optional[InformacionReferencia] = None
    subtotales: list[Subtotal] = field(default_factory=list)
    descuentos_o_recargos: list[DescuentoORecargo] = field(default_factory=list)


@dataclass
class ECF33:
    """Nota de Débito Electrónica.

    InformacionReferencia es OBLIGATORIO (XSD línea 427: minOccurs="1").
    IdDoc.fecha_vencimiento_secuencia es OBLIGATORIO (XSD línea 13).
    """
    id_doc: IdDoc33
    emisor: Emisor
    totales: Totales
    items: list[Item]
    informacion_referencia: InformacionReferencia   # OBLIGATORIO
    fecha_hora_firma: str            # DD-MM-YYYY HH:MM:SS
    comprador: Optional[Comprador32] = None   # opcional en 33
    subtotales: list[Subtotal] = field(default_factory=list)
    descuentos_o_recargos: list[DescuentoORecargo] = field(default_factory=list)


@dataclass
class ECF34:
    """Nota de Crédito Electrónica.

    InformacionReferencia es OBLIGATORIO (XSD línea 409: minOccurs="1").
    IdDoc tiene IndicadorNotaCredito (obligatorio) en vez de
    FechaVencimientoSecuencia.
    IdDoc SIN: TerminoPago, TablaFormasPago, TipoCuentaPago,
    NumeroCuentaPago, BancoPago (XSD líneas 8-25).
    """
    id_doc: IdDoc34
    emisor: Emisor
    totales: Totales
    items: list[Item]
    informacion_referencia: InformacionReferencia   # OBLIGATORIO
    fecha_hora_firma: str            # DD-MM-YYYY HH:MM:SS
    comprador: Optional[Comprador32] = None   # opcional en 34
    subtotales: list[Subtotal] = field(default_factory=list)
    descuentos_o_recargos: list[DescuentoORecargo] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Dataclasses para e-CF tipo 41 (Comprobante de Compras Electrónico)
#
# Fuente: XSD e-CF 41 v.1.0.xsd
#
# Semántica fiscal (Descripción Técnica de e-CF, DGII):
# - El e-CF 41 lo emite el contribuyente cuando ADQUIERE bienes o servicios
#   de personas no registradas como contribuyentes (proveedores informales).
#   Por eso el Emisor es el comprador real y la sección Comprador contiene
#   los datos del proveedor (RNC/Cédula + Razón Social).
# - Retención de ITBIS: obligatoria en la práctica (100%) para que la compra
#   sea deducible y el ITBIS acreditable (TotalITBISRetenido + Retencion).
# - Retención de ISR: condicional a que el 'IndicadorBienoServicio' sea 2
#   (servicios) y exista retención (MontoISRRetenido).
# ---------------------------------------------------------------------------


@dataclass
class IdDoc41:
    """IdDoc para tipo 41 (Compras) — FechaVencimientoSecuencia obligatorio.

    Diferencias vs. 31/32: SIN IndicadorEnvioDiferido, SIN
    IndicadorServicioTodoIncluido, SIN TipoIngresos, SIN FechaDesde/FechaHasta.
    TipoPago es opcional en el XSD.
    """
    tipo_ecf: int = 41
    encf: str = ""
    fecha_vencimiento_secuencia: str = ""   # DD-MM-YYYY, OBLIGATORIO
    indicador_monto_gravado: Optional[int] = None   # 0|1
    tipo_pago: Optional[int] = None         # 1..3 (opcional en 41)
    fecha_limite_pago: Optional[str] = None
    termino_pago: Optional[str] = None
    formas_pago: list[FormaDePago] = field(default_factory=list)   # max 7
    tipo_cuenta_pago: Optional[str] = None  # CT|AH|OT
    numero_cuenta_pago: Optional[str] = None
    banco_pago: Optional[str] = None
    total_paginas: Optional[int] = None


@dataclass
class Comprador41:
    """Comprador para e-CF tipo 41 — datos del PROVEEDOR informal.

    RNCComprador y RazonSocialComprador son obligatorios (XSD).
    RNCComprador admite cédula (11 dígitos) o RNC (9 dígitos) del vendedor.
    """
    rnc_comprador: str
    razon_social_comprador: str
    contacto_comprador: Optional[str] = None
    correo_comprador: Optional[str] = None
    direccion_comprador: Optional[str] = None
    municipio_comprador: Optional[str] = None
    provincia_comprador: Optional[str] = None
    codigo_interno_comprador: Optional[str] = None
    responsable_pago: Optional[str] = None
    informacion_adicional_comprador: Optional[str] = None


@dataclass
class OtraMoneda:
    """OtraMoneda a nivel de Encabezado (tipo 41). Bloque completo opcional."""
    tipo_moneda: Optional[str] = None        # código ISO (USD, EUR, ...)
    tipo_cambio: Optional[str] = None
    monto_gravado_total_otra_moneda: Optional[str] = None
    monto_gravado1_otra_moneda: Optional[str] = None
    monto_gravado2_otra_moneda: Optional[str] = None
    monto_gravado3_otra_moneda: Optional[str] = None
    monto_exento_otra_moneda: Optional[str] = None
    total_itbis_otra_moneda: Optional[str] = None
    total_itbis1_otra_moneda: Optional[str] = None
    total_itbis2_otra_moneda: Optional[str] = None
    total_itbis3_otra_moneda: Optional[str] = None
    monto_total_otra_moneda: Optional[str] = None
    # Para 44/45 - impuestos adicionales en otra moneda
    monto_impuesto_adicional_otra_moneda: Optional[str] = None
    impuestos_adicionales_otra_moneda: list = field(default_factory=list)


@dataclass
class CodigosItem:
    """Códigos de producto dentro de TablaCodigosItem (máx. 5 por ítem)."""
    tipo_codigo: str    # AlfNum14, OBLIGATORIO
    codigo_item: str    # AlfNum35, OBLIGATORIO


@dataclass
class SubDescuento:
    """Sub-descuento por ítem (TablaSubDescuento, máx. 12)."""
    tipo_sub_descuento: str                  # "$" | "%", OBLIGATORIO
    sub_descuento_porcentaje: Optional[str] = None
    monto_sub_descuento: Optional[str] = None


@dataclass
class SubRecargo:
    """Sub-recargo por ítem (TablaSubRecargo, máx. 12)."""
    tipo_sub_recargo: str                    # "$" | "%", OBLIGATORIO
    sub_recargo_porcentaje: Optional[str] = None
    monto_sub_recargo: Optional[str] = None


@dataclass
class OtraMonedaDetalle:
    """OtraMonedaDetalle por ítem (tipo 41). Todo el bloque opcional."""
    precio_otra_moneda: Optional[str] = None
    descuento_otra_moneda: Optional[str] = None
    recargo_otra_moneda: Optional[str] = None
    monto_item_otra_moneda: Optional[str] = None


@dataclass
class Item41:
    """Item del DetallesItems en e-CF 41.

    Retencion es OBLIGATORIO por ítem (XSD minOccurs="1"). El
    IndicadorAgenteRetencionoPercepcion indica agente retenedor (1|2) y
    MontoISRRetenido aplica solo cuando IndicadorBienoServicio == 2.
    NO tiene PrecioUnitarioReferencia (a diferencia de 31/32).
    """
    numero_linea: int                # 0..9999 (NumeroLineaType)
    indicador_facturacion: int       # 0..4
    retencion: Retencion             # OBLIGATORIO en 41
    nombre_item: str
    indicador_bien_o_servicio: int   # 1=Bien, 2=Servicio
    cantidad_item: str               # Decimal18 > 0
    precio_unitario_item: str        # Decimal20
    monto_item: str                  # Decimal18
    descripcion_item: Optional[str] = None
    unidad_medida: Optional[int] = None
    fecha_elaboracion: Optional[str] = None
    fecha_vencimiento_item: Optional[str] = None
    descuento_monto: Optional[str] = None
    recargo_monto: Optional[str] = None
    codigos_item: list[CodigosItem] = field(default_factory=list)      # max 5
    sub_descuentos: list[SubDescuento] = field(default_factory=list)   # max 12
    sub_recargos: list[SubRecargo] = field(default_factory=list)       # max 12
    otra_moneda_detalle: Optional[OtraMonedaDetalle] = None


@dataclass
class Pagina:
    """Una página de la sección Paginacion (tipo 41). Todos los campos opcionales."""
    pagina_no: Optional[int] = None
    no_linea_desde: Optional[int] = None
    no_linea_hasta: Optional[int] = None
    subtotal_monto_gravado_pagina: Optional[str] = None
    subtotal_monto_gravado1_pagina: Optional[str] = None
    subtotal_monto_gravado2_pagina: Optional[str] = None
    subtotal_monto_gravado3_pagina: Optional[str] = None
    subtotal_exento_pagina: Optional[str] = None
    subtotal_itbis_pagina: Optional[str] = None
    subtotal_itbis1_pagina: Optional[str] = None
    subtotal_itbis2_pagina: Optional[str] = None
    subtotal_itbis3_pagina: Optional[str] = None
    monto_subtotal_pagina: Optional[str] = None
    # Para 44/45
    subtotal_impuesto_adicional_pagina: Optional[str] = None
    subtotal_monto_no_facturable_pagina: Optional[str] = None


@dataclass
class ECF41:
    """Comprobante de Compras Electrónico (e-CF 41).

    El Emisor es el contribuyente que compra; la sección Comprador contiene
    los datos del proveedor informal. InformacionReferencia es opcional.
    """
    id_doc: IdDoc41
    emisor: Emisor
    comprador: Comprador41
    totales: Totales
    items: list[Item41]
    fecha_hora_firma: str            # DD-MM-YYYY HH:MM:SS
    otra_moneda: Optional[OtraMoneda] = None
    subtotales: list[Subtotal] = field(default_factory=list)
    descuentos_o_recargos: list[DescuentoORecargo] = field(default_factory=list)
    paginas: list[Pagina] = field(default_factory=list)
    informacion_referencia: Optional[InformacionReferencia] = None


# ---------------------------------------------------------------------------
# Dataclasses para e-CF tipo 43 (Gastos Menores Electrónico)
#
# Fuente: XSD e-CF 43 v.1.0.xsd y Descripción Técnica DGII (Formato 2).
#
# Semántica fiscal:
# - El e-CF 43 lo emite el contribuyente por compras a proveedores informales
#   de bajo monto. NO tiene sección Comprador (matriz DGII: 0 = no corresponde).
# - Todos los ítems son EXENTOS: IndicadorFacturacion debe ser 4 (nota 50 DGII).
# - Totales solo admite MontoExento + MontoTotal (+ period/saldo/avance/valor a
#   pagar). No hay MontoGravado/ITBIS ni retenciones en ítems.
# - MontoTotal = MontoExento (campo 110 con 43 100% exento); MontoPeriodo =
#   MontoTotal (campo 112, MontoNoFacturable=0 en 43); ValorPagar =
#   MontoTotal - MontoAvancePago ± SaldoAnterior (campo 115).
# ---------------------------------------------------------------------------


@dataclass
class IdDoc43:
    """IdDoc para tipo 43 (Gastos Menores) — FechaVencimientoSecuencia obligatorio.

    Diferencias vs. 31/32/41: SIN IndicadorMontoGravado, SIN
    IndicadorServicioTodoIncluido, SIN TipoIngresos, SIN FechaLimitePago,
    SIN TerminoPago/TablaFormasPago, SIN TipoCuentaPago/NumeroCuentaPago/
    BancoPago. Solo TipoPago y TotalPaginas son opcionales.
    """
    tipo_ecf: int = 43
    encf: str = ""
    fecha_vencimiento_secuencia: str = ""   # DD-MM-YYYY, OBLIGATORIO
    tipo_pago: Optional[int] = None         # 1..3 (opcional en 43)
    total_paginas: Optional[int] = None


@dataclass
class Item43:
    """Item del DetallesItems en e-CF 43.

    El IndicadorFacturacion DEBE ser 4 (Exento) en todos los ítems (nota 50
    DGII para 43/44/47). NO tiene Retencion (a diferencia de 41), ni
    PrecioUnitarioReferencia, ni DescuentoMonto/RecargoMonto.
    """
    numero_linea: int                # 1..1000
    indicador_facturacion: int       # 4=Exento (regla DGII 43/44/47)
    nombre_item: str
    indicador_bien_o_servicio: int   # 1=Bien, 2=Servicio
    cantidad_item: str               # Decimal18 > 0
    precio_unitario_item: str        # Decimal20
    monto_item: str                  # Decimal18
    descripcion_item: Optional[str] = None
    unidad_medida: Optional[int] = None
    codigos_item: list[CodigosItem] = field(default_factory=list)      # max 5
    otra_moneda_detalle: Optional[OtraMonedaDetalle] = None


@dataclass
class ECF43:
    """Gastos Menores Electrónico (e-CF 43).

    SIN sección Comprador (no existe en el XSD 43). InformacionReferencia es
    condicional/opcional. Orden de secciones según e-CF 43 v.1.0.xsd.
    """
    id_doc: IdDoc43
    emisor: Emisor
    totales: Totales
    items: list[Item43]
    fecha_hora_firma: str            # DD-MM-YYYY HH:MM:SS
    otra_moneda: Optional[OtraMoneda] = None
    subtotales: list[Subtotal] = field(default_factory=list)
    paginas: list[Pagina] = field(default_factory=list)
    informacion_referencia: Optional[InformacionReferencia] = None


# ---------------------------------------------------------------------------
# Dataclasses para e-CF tipo 44 (Regímenes Especiales)
#
# Fuente: XSD e-CF 44 v.1.0.xsd y Descripción Técnica DGII.
#
# Semántica fiscal:
# - El e-CF 44 tiene Comprador (obligatorio) con RNCComprador opcional y
#   IdentificadorExtranjero para compradores sin RNC.
# - Incluye sección Transporte (opcional).
# - Totales incluye ImpuestoAdicional (hasta 20) y MontoImpuestoAdicional.
# - Ítems NO tienen Retencion, SÍ tienen TablaImpuestoAdicional (hasta 2 por ítem).
# - Subtotales y Paginación incluyen SubTotalImpuestoAdicional.
# - Incluye DescuentosORecargos (sin IndicadorNorma1007).
# ---------------------------------------------------------------------------


@dataclass
class Comprador44:
    """Comprador para e-CF 44 (Regímenes Especiales).

    RNCComprador es opcional (minOccurs=0). Si no tiene RNC, se usa
    IdentificadorExtranjero. RazonSocialComprador es obligatorio.
    """
    rnc_comprador: Optional[str] = None
    identificador_extranjero: Optional[str] = None
    razon_social_comprador: str = ""
    contacto_comprador: Optional[str] = None
    correo_comprador: Optional[str] = None
    direccion_comprador: Optional[str] = None
    municipio_comprador: Optional[str] = None
    provincia_comprador: Optional[str] = None
    codigo_interno_comprador: Optional[str] = None
    informacion_adicional_comprador: Optional[str] = None


@dataclass
class Transporte:
    """Sección Transporte (opcional) para e-CF 44."""
    conductor: Optional[str] = None
    documento_transporte: Optional[str] = None
    ficha: Optional[str] = None
    placa: Optional[str] = None
    ruta_transporte: Optional[str] = None
    zona_transporte: Optional[str] = None
    numero_albaran: Optional[str] = None


@dataclass
class IdDoc44:
    """IdDoc para tipo 44 (Regímenes Especiales).

    Incluye TipoIngresos, TipoPago, FechaLimitePago, TerminoPago,
    TablaFormasPago (hasta 7), TipoCuentaPago, NumeroCuentaPago, BancoPago,
    FechaDesde, FechaHasta, TotalPaginas.
    """
    tipo_ecf: int = 44
    encf: str = ""
    fecha_vencimiento_secuencia: str = ""
    indicador_envio_diferido: Optional[int] = None
    indicador_servicio_todo_incluido: Optional[int] = None
    tipo_ingresos: str = ""
    tipo_pago: int = 1
    fecha_limite_pago: Optional[str] = None
    termino_pago: Optional[str] = None
    formas_pago: list = field(default_factory=list)
    tipo_cuenta_pago: Optional[str] = None
    numero_cuenta_pago: Optional[str] = None
    banco_pago: Optional[str] = None
    fecha_desde: Optional[str] = None
    fecha_hasta: Optional[str] = None
    total_paginas: Optional[int] = None


@dataclass
class Item44:
    """Item del DetallesItems en e-CF 44.

    NO tiene Retencion. SÍ tiene TablaImpuestoAdicional (máx 2).
    Incluye DescuentoMonto, TablaSubDescuento, RecargoMonto, TablaSubRecargo.
    """
    numero_linea: int
    indicador_facturacion: int
    nombre_item: str
    indicador_bien_o_servicio: int
    cantidad_item: str
    precio_unitario_item: str
    monto_item: str
    descripcion_item: Optional[str] = None
    unidad_medida: Optional[int] = None
    fecha_elaboracion: Optional[str] = None
    fecha_vencimiento_item: Optional[str] = None
    descuento_monto: Optional[str] = None
    sub_descuentos: list = field(default_factory=list)
    recargo_monto: Optional[str] = None
    sub_recargos: list = field(default_factory=list)
    impuestos_adicionales: list = field(default_factory=list)
    codigos_item: list = field(default_factory=list)
    otra_moneda_detalle: Optional[OtraMonedaDetalle] = None


@dataclass
class ECF44:
    """Regímenes Especiales Electrónico (e-CF 44).

    Incluye Comprador (obligatorio), Transporte (opcional), Totales con
    ImpuestosAdicionales, DescuentosORecargos, Subtotales, Paginación,
    InformacionReferencia.
    """
    id_doc: IdDoc44
    emisor: Emisor
    comprador: Comprador44
    transporte: Optional[Transporte] = None
    totales: Totales = None
    items: list = field(default_factory=list)
    fecha_hora_firma: str = ""
    otra_moneda: Optional[OtraMoneda] = None
    subtotales: list = field(default_factory=list)
    descuentos_o_recargos: list = field(default_factory=list)
    paginas: list = field(default_factory=list)
    informacion_referencia: Optional[InformacionReferencia] = None


# ---------------------------------------------------------------------------
# Dataclasses para e-CF tipo 45 (Gubernamental)
#
# Fuente: XSD e-CF 45 v.1.0.xsd y Descripción Técnica DGII.
#
# Semántica fiscal:
# - El e-CF 45 tiene Comprador obligatorio con RNCComprador obligatorio.
# - Similar al 31/32/44 pero con IndicadorMontoGravado e IndicadorServicioTodoIncluido.
# - Ítems con Retencion OBLIGATORIA (como 41).
# - Subtotales y Paginación con gravado/ITBIS/ImpuestoAdicional completos.
# - DescuentosORecargos CON IndicadorNorma1007.
# ---------------------------------------------------------------------------


@dataclass
class Comprador45:
    """Comprador para e-CF 45 (Gubernamental).

    RNCComprador y RazonSocialComprador son obligatorios.
    Incluye campos de entrega.
    """
    rnc_comprador: str
    razon_social_comprador: str
    contacto_comprador: Optional[str] = None
    correo_comprador: Optional[str] = None
    direccion_comprador: Optional[str] = None
    municipio_comprador: Optional[str] = None
    provincia_comprador: Optional[str] = None
    fecha_entrega: Optional[str] = None
    contacto_entrega: Optional[str] = None
    direccion_entrega: Optional[str] = None
    telefono_adicional: Optional[str] = None
    fecha_orden_compra: Optional[str] = None
    numero_orden_compra: Optional[str] = None
    codigo_interno_comprador: Optional[str] = None
    responsable_pago: Optional[str] = None
    informacion_adicional_comprador: Optional[str] = None


@dataclass
class IdDoc45:
    """IdDoc para tipo 45 (Gubernamental).

    Incluye IndicadorMontoGravado, IndicadorServicioTodoIncluido, TipoIngresos,
    TipoPago, FechaLimitePago, TerminoPago, TablaFormasPago, TipoCuentaPago,
    NumeroCuentaPago, BancoPago, FechaDesde, FechaHasta, TotalPaginas.
    """
    tipo_ecf: int = 45
    encf: str = ""
    fecha_vencimiento_secuencia: str = ""
    indicador_envio_diferido: Optional[int] = None
    indicador_monto_gravado: Optional[int] = None
    indicador_servicio_todo_incluido: Optional[int] = None
    tipo_ingresos: str = ""
    tipo_pago: int = 1
    fecha_limite_pago: Optional[str] = None
    termino_pago: Optional[str] = None
    formas_pago: list = field(default_factory=list)
    tipo_cuenta_pago: Optional[str] = None
    numero_cuenta_pago: Optional[str] = None
    banco_pago: Optional[str] = None
    fecha_desde: Optional[str] = None
    fecha_hasta: Optional[str] = None
    total_paginas: Optional[int] = None


@dataclass
class Item45:
    """Item del DetallesItems en e-CF 45.

    Retencion OBLIGATORIA (como 41). Incluye DescuentoMonto, TablaSubDescuento,
    RecargoMonto, TablaSubRecargo, FechaElaboracion, FechaVencimientoItem.
    """
    numero_linea: int
    indicador_facturacion: int
    retencion: 'Retencion'  # OBLIGATORIA
    nombre_item: str
    indicador_bien_o_servicio: int
    cantidad_item: str
    precio_unitario_item: str
    monto_item: str
    descripcion_item: Optional[str] = None
    unidad_medida: Optional[int] = None
    fecha_elaboracion: Optional[str] = None
    fecha_vencimiento_item: Optional[str] = None
    descuento_monto: Optional[str] = None
    sub_descuentos: list = field(default_factory=list)
    recargo_monto: Optional[str] = None
    sub_recargos: list = field(default_factory=list)
    codigos_item: list = field(default_factory=list)
    otra_moneda_detalle: Optional[OtraMonedaDetalle] = None


@dataclass
class ECF45:
    """Gubernamental Electrónico (e-CF 45).

    Comprador obligatorio con RNC. Ítems con Retencion obligatoria.
    Subtotales/Paginación con gravado/ITBIS/ImpuestoAdicional.
    DescuentosORecargos con IndicadorNorma1007.
    """
    id_doc: IdDoc45
    emisor: Emisor
    comprador: Comprador45
    totales: Totales
    items: list
    fecha_hora_firma: str
    otra_moneda: Optional[OtraMoneda] = None
    subtotales: list = field(default_factory=list)
    descuentos_o_recargos: list = field(default_factory=list)
    paginas: list = field(default_factory=list)
    informacion_referencia: Optional[InformacionReferencia] = None


# ---------------------------------------------------------------------------
# Dataclasses para e-CF tipo 46 (Exportaciones)
#
# Fuente: XSD e-CF 46 v.1.0.xsd y Descripción Técnica DGII.
#
# Semántica fiscal:
# - El e-CF 46 tiene Comprador con campos extranjeros (PaisComprador,
#   IdentificadorExtranjero). RNCComprador es opcional.
# - Incluye sección InformacionesAdicionales con datos de exportación
#   (FechaEmbarque, NumeroEmbarque, NumeroContenedor, PuertoEmbarque,
#   CondicionesEntrega, TotalFob, Seguro, Flete, OtrosGastos, TotalCif,
#   RegimenAduanero, PesoBruto, PesoNeto, etc.).
# - Subtotales/Paginación con gravado/ITBIS3 (sin ITBIS1/ITBIS2).
# - DescuentosORecargos SIN IndicadorNorma1007.
# - Ítems sin Retencion, con ImpuestoAdicional (max 2).
# ---------------------------------------------------------------------------


@dataclass
class InformacionesAdicionales:
    """Informaciones adicionales para e-CF 46 (Exportaciones)."""
    fecha_embarque: Optional[str] = None
    numero_embarque: Optional[str] = None
    numero_contenedor: Optional[str] = None
    numero_referencia: Optional[str] = None
    nombre_puerto_embarque: Optional[str] = None
    condiciones_entrega: Optional[str] = None  # Incoterms (3 chars)
    total_fob: Optional[str] = None
    seguro: Optional[str] = None
    flete: Optional[str] = None
    otros_gastos: Optional[str] = None
    total_cif: Optional[str] = None
    regimen_aduanero: Optional[str] = None
    nombre_puerto_salida: Optional[str] = None
    nombre_puerto_desembarque: Optional[str] = None
    peso_bruto: Optional[str] = None
    peso_neto: Optional[str] = None
    unidad_peso_bruto: Optional[int] = None
    unidad_peso_neto: Optional[int] = None
    cantidad_bulto: Optional[str] = None
    unidad_bulto: Optional[int] = None
    volumen_bulto: Optional[str] = None
    unidad_volumen: Optional[int] = None


@dataclass
class Mineria:
    """Sección Mineria (opcional) por ítem en e-CF 46 (Exportaciones)."""
    peso_neto_kilogramo: Optional[str] = None
    peso_neto_mineria: Optional[str] = None
    tipo_afiliacion: Optional[int] = None     # 1=Afiliada, 2=No afiliada
    liquidacion: Optional[int] = None         # 1=Provisional, 2=Final


@dataclass
class Comprador46:
    """Comprador para e-CF 46 (Exportaciones).

    RNCComprador opcional. Si no tiene RNC, usa IdentificadorExtranjero.
    Incluye PaisComprador y campos de entrega.
    """
    rnc_comprador: Optional[str] = None
    identificador_extranjero: Optional[str] = None
    razon_social_comprador: str = ""
    contacto_comprador: Optional[str] = None
    correo_comprador: Optional[str] = None
    direccion_comprador: Optional[str] = None
    municipio_comprador: Optional[str] = None
    provincia_comprador: Optional[str] = None
    pais_comprador: Optional[str] = None
    fecha_entrega: Optional[str] = None
    contacto_entrega: Optional[str] = None
    direccion_entrega: Optional[str] = None
    telefono_adicional: Optional[str] = None
    fecha_orden_compra: Optional[str] = None
    numero_orden_compra: Optional[str] = None
    codigo_interno_comprador: Optional[str] = None
    responsable_pago: Optional[str] = None
    informacion_adicional_comprador: Optional[str] = None


@dataclass
class IdDoc46:
    """IdDoc para tipo 46 (Exportaciones).

    Similar a 31/32 pero sin IndicadorMontoGravado/IndicadorServicioTodoIncluido.
    """
    tipo_ecf: int = 46
    encf: str = ""
    fecha_vencimiento_secuencia: str = ""
    indicador_envio_diferido: Optional[int] = None
    tipo_ingresos: str = ""
    tipo_pago: int = 1
    fecha_limite_pago: Optional[str] = None
    termino_pago: Optional[str] = None
    formas_pago: list = field(default_factory=list)
    tipo_cuenta_pago: Optional[str] = None
    numero_cuenta_pago: Optional[str] = None
    banco_pago: Optional[str] = None
    fecha_desde: Optional[str] = None
    fecha_hasta: Optional[str] = None
    total_paginas: Optional[int] = None


@dataclass
class Item46:
    """Item del DetallesItems en e-CF 46.

    SIN Retencion. SIN TablaImpuestoAdicional (no existe en el XSD 46).
    CON sección Mineria (opcional). Incluye DescuentoMonto, TablaSubDescuento,
    RecargoMonto, TablaSubRecargo.
    """
    numero_linea: int
    indicador_facturacion: int
    nombre_item: str
    indicador_bien_o_servicio: int
    cantidad_item: str
    precio_unitario_item: str
    monto_item: str
    descripcion_item: Optional[str] = None
    unidad_medida: Optional[int] = None
    fecha_elaboracion: Optional[str] = None
    fecha_vencimiento_item: Optional[str] = None
    descuento_monto: Optional[str] = None
    sub_descuentos: list = field(default_factory=list)
    recargo_monto: Optional[str] = None
    sub_recargos: list = field(default_factory=list)
    codigos_item: list = field(default_factory=list)
    mineria: Optional[Mineria] = None
    otra_moneda_detalle: Optional[OtraMonedaDetalle] = None


@dataclass
class Transporte46:
    """Sección Transporte (opcional) para e-CF 46 (Exportaciones)."""
    via_transporte: Optional[int] = None        # 1=Terrestre, 2=Marítimo, 3=Aérea
    pais_origen: Optional[str] = None
    direccion_destino: Optional[str] = None
    pais_destino: Optional[str] = None
    rnc_identificacion_compania_transportista: Optional[str] = None
    nombre_compania_transportista: Optional[str] = None
    numero_viaje: Optional[str] = None
    conductor: Optional[str] = None
    documento_transporte: Optional[str] = None
    ficha: Optional[str] = None
    placa: Optional[str] = None
    ruta_transporte: Optional[str] = None
    zona_transporte: Optional[str] = None
    numero_albaran: Optional[str] = None


@dataclass
class ECF46:
    """Exportaciones Electrónico (e-CF 46).

    Comprador con campos extranjeros. InformacionesAdicionales (export-specific).
    Subtotales/Paginación con ITBIS3 (sin ITBIS1/2).
    DescuentosORecargos sin IndicadorNorma1007.
    """
    id_doc: IdDoc46
    emisor: Emisor
    comprador: Comprador46
    informaciones_adicionales: Optional[InformacionesAdicionales] = None
    transporte: Optional[Transporte46] = None
    totales: Totales = None
    items: list = field(default_factory=list)
    fecha_hora_firma: str = ""
    otra_moneda: Optional[OtraMoneda] = None
    subtotales: list = field(default_factory=list)
    descuentos_o_recargos: list = field(default_factory=list)
    paginas: list = field(default_factory=list)
    informacion_referencia: Optional[InformacionReferencia] = None


# ---------------------------------------------------------------------------
# Dataclasses para e-CF tipo 47 (Pagos al Exterior)
#
# Fuente: XSD e-CF 47 v.1.0.xsd y Descripción Técnica DGII.
#
# Semántica fiscal:
# - Comprador OPCIONAL (solo IdentificadorExtranjero + RazonSocialComprador).
# - Transporte opcional con solo PaisDestino.
# - Totales exentos: MontoExento + MontoTotal + TotalISRRetencion (retención
#   de ISR en cada ítem, OBLIGATORIA).
# - Ítems con Retencion (IndicadorAgenteRetencionoPercepcion + MontoISRRetenido).
# - Subtotales/Paginación solo con exento.
# ---------------------------------------------------------------------------


@dataclass
class IdDoc47:
    """IdDoc para tipo 47 (Pagos al Exterior).

    Similar a 43/44 pero con TablaFormasPago/TipoCuentaPago/BancoPago.
    SIN TipoIngresos. TipoPago es opcional (minOccurs=0).
    """
    tipo_ecf: int = 47
    encf: str = ""
    fecha_vencimiento_secuencia: str = ""
    tipo_pago: Optional[int] = None
    fecha_limite_pago: Optional[str] = None
    termino_pago: Optional[str] = None
    formas_pago: list = field(default_factory=list)
    tipo_cuenta_pago: Optional[str] = None
    numero_cuenta_pago: Optional[str] = None
    banco_pago: Optional[str] = None
    fecha_desde: Optional[str] = None
    fecha_hasta: Optional[str] = None
    total_paginas: Optional[int] = None


@dataclass
class Comprador47:
    """Comprador para e-CF 47 (Pagos al Exterior) — opcional.

    Solo IdentificadorExtranjero y RazonSocialComprador existen en el XSD 47.
    """
    identificador_extranjero: Optional[str] = None
    razon_social_comprador: Optional[str] = None


@dataclass
class Transporte47:
    """Sección Transporte (opcional) para e-CF 47 — solo PaisDestino."""
    pais_destino: Optional[str] = None


@dataclass
class Item47:
    """Item del DetallesItems en e-CF 47.

    Retencion OBLIGATORIA (IndicadorAgenteRetencionoPercepcion +
    MontoISRRetenido). SIN descuentos/recargos por ítem (no existen en el
    XSD 47). IndicadorFacturacion = 4 (Exento) — nota DGII 43/44/47.
    """
    numero_linea: int
    indicador_facturacion: int
    retencion: 'Retencion'   # OBLIGATORIA
    nombre_item: str
    indicador_bien_o_servicio: int
    cantidad_item: str
    precio_unitario_item: str
    monto_item: str
    descripcion_item: Optional[str] = None
    unidad_medida: Optional[int] = None
    codigos_item: list = field(default_factory=list)
    otra_moneda_detalle: Optional[OtraMonedaDetalle] = None


@dataclass
class ECF47:
    """Pagos al Exterior Electrónico (e-CF 47).

    Comprador opcional. Ítems exentos (IF=4) con Retencion de ISR obligatoria.
    Totales sin gravado/ITBIS; solo MontoExento + MontoTotal + TotalISRRetencion.
    """
    id_doc: IdDoc47
    emisor: Emisor
    comprador: Optional[Comprador47] = None
    transporte: Optional[Transporte47] = None
    totales: Totales = None
    items: list = field(default_factory=list)
    fecha_hora_firma: str = ""
    otra_moneda: Optional[OtraMoneda] = None
    subtotales: list = field(default_factory=list)
    paginas: list = field(default_factory=list)
    informacion_referencia: Optional[InformacionReferencia] = None
