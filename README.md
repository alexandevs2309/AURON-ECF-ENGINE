# ecf-signing

Módulo Python standalone para firma digital de documentos e-CF (República Dominicana).

## Instalación

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

## Correr las pruebas

```bash
TEST_CERT_PASSWORD=pass123 pytest
```

Los 4 tests corren con el certificado autofirmado incluido en `tests/fixtures/`.

## Uso básico

```python
from ecf_signing import sign_ecf

signed_xml = sign_ecf(
    xml_bytes=open("mi_ecf.xml", "rb").read(),
    p12_bytes=open("certificado.p12", "rb").read(),
    password="mi_contraseña",
)
```

## Limitaciones de esta fase

- No validado contra el ambiente de pre-certificación real de la DGII —
  solo consistencia estructural interna. Ver `NOTES.md`.
- El certificado de prueba (`tests/fixtures/test_certificate.p12`) es
  autofirmado y no será aceptado por la DGII en producción.
- Cero llamadas HTTP — este módulo es completamente offline.
