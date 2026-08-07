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
