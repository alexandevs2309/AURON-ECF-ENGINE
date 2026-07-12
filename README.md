# auron-ecf-engine

Motor de facturación electrónica (e-CF) para República Dominicana.
Multi-tenant a futuro. Primer consumidor: D'Yiya Restaurant OS (POS).

## Instalación

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

## Correr las pruebas

```bash
pytest
```

## Módulos

### `ecf_signing/` — Firma digital XMLDSIG

Firma documentos e-CF con XMLDSIG enveloped (RSA-SHA256 + C14N).
Implementación manual con `lxml` + `cryptography` (no usa `signxml`).

```python
from ecf_signing import sign_ecf

signed_xml = sign_ecf(
    xml_bytes=open("mi_ecf.xml", "rb").read(),
    p12_bytes=open("certificado.p12", "rb").read(),
    password="mi_contraseña",
)
```

### `ecf_builder/` — Construcción de XML

Construye y valida e-CF tipos 31, 32, 33 y 34 contra XSD oficial.

| Tipo | Descripción | Obligatorio |
|------|-------------|-------------|
| 31 | Factura de Crédito Fiscal | `FechaVencimientoSecuencia` |
| 32 | Factura de Consumo | — |
| 33 | Nota de Débito | `FechaVencimientoSecuencia` + `InformacionReferencia` |
| 34 | Nota de Crédito | `IndicadorNotaCredito` + `InformacionReferencia` |

```python
from ecf_builder import ecf31_to_xml
from ecf_builder.models import ECF31, IdDoc, Emisor, Comprador31, Totales, Item

doc = ECF31(
    id_doc=IdDoc(tipo_ecf=31, encf="E310000000001", tipo_ingresos="01", tipo_pago=1, fecha_vencimiento_secuencia="31-12-2025"),
    emisor=Emisor(rnc_emisor="101234567", razon_social_emisor="Mi Empresa", direccion_emisor="Calle 1", fecha_emision="11-07-2026"),
    comprador=Comprador31(rnc_comprador="101234568", razon_social_comprador="Cliente SRL"),
    totales=Totales(monto_total="590.00", monto_gravado_i1="500.00", total_itbis="90.00", itbis1=18),
    items=[Item(numero_linea=1, indicador_facturacion=1, nombre_item="Servicio", indicador_bien_o_servicio=2, cantidad_item="1", precio_unitario_item="500.00", monto_item="500.00")],
    fecha_hora_firma="11-07-2026 14:30:00",
)
xml_bytes = ecf31_to_xml(doc)
```

### `ecf_dgii_client/` — Cliente HTTP DGII

Cliente para los 5 endpoints oficiales de la DGII (autenticación, envío, consultas, RFCE).

```python
from ecf_dgii_client import DGIIClient

client = DGIIClient(cert_path="certificado.pem", key_path="clave.pem", rnc="101234567")
token = client.get_access_token()
track_id = client.submit_ecf(xml_bytes, token)
```

## Flujo completo

```
build (ecf_builder) → sign (ecf_signing) → submit (ecf_dgii_client) → query
```

## Limitaciones

- **Pre-certificación**: validación XSD interna solamente. No probado contra Testecf real.
- **Certificado**: el de prueba (`tests/fixtures/test_certificate.p12`) es autofirmado. La DGII requiere certificado de PSC autorizada para producción.
- **XSD**: tipos 41, 44, 45, 46, 47 no implementados aún.

## Stack

Python >=3.12 · lxml · cryptography · httpx · pytest
