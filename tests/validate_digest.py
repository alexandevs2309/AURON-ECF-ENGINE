#!/usr/bin/env python3
"""
Valida el DigestValue que produce nuestro sign_ecf() contra el que produce
la App Firma Digital oficial de la DGII.

CONTEXTO:
El DigestValue con xmlns ordenados fue validado contra el repo Node.js
(victors1681/dgii-ecf) pero NO contra el ambiente real de la DGII. Si hay
diferencia, todas las firmas serán rechazadas en Testecf. Este script
resuelve esa incógnita ANTES de pedir el certificado real.

Uso:
    python tests/validate_digest.py
        → genera tests/fixtures/test_digest_input.xml (si no existe),
          calcula el DigestValue de nuestro signer y lo imprime junto con
          las instrucciones para compararlo contra el exe oficial.

    python tests/validate_digest.py --xml <archivo> --expected-digest "<b64>"
        → calcula el DigestValue del XML dado y lo compara con el esperado
          (PASS/FAIL). Útil cuando ya tienes el DigestValue del exe oficial.

NO requiere certificado ni variables de entorno: el DigestValue se calcula
ANTES de la firma y no depende del certificado.
"""
import argparse
import base64
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

from lxml import etree

from ecf_signing.signer import _sort_xmlns_attrs, _compute_digest

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
INPUT_XML = FIXTURES / "test_digest_input.xml"

# Estructura mínima válida de e-CF tipo 31 (misma que firma el exe oficial).
# Se escribe en tests/fixtures/test_digest_input.xml si no existe.
MINIMAL_ECF31 = """<?xml version="1.0" encoding="UTF-8"?>
<ECF>
  <Encabezado>
    <Version>1.0</Version>
    <IdDoc>
      <TipoeCF>31</TipoeCF>
      <eNCF>E3100000001</eNCF>
      <FechaVencimientoSecuencia>31-12-2026</FechaVencimientoSecuencia>
      <IndicadorMontoGravado>1</IndicadorMontoGravado>
      <TipoIngresos>01</TipoIngresos>
      <TipoPago>1</TipoPago>
    </IdDoc>
    <Emisor>
      <RNCEmisor>130000001</RNCEmisor>
      <RazonSocialEmisor>Empresa de Prueba SRL</RazonSocialEmisor>
      <DireccionEmisor>Av. Principal #1, Santo Domingo</DireccionEmisor>
      <FechaEmision>01-08-2026</FechaEmision>
    </Emisor>
    <Comprador>
      <RNCComprador>101000001</RNCComprador>
      <RazonSocialComprador>Comprador de Prueba</RazonSocialComprador>
    </Comprador>
    <Totales>
      <MontoGravadoTotal>1000.00</MontoGravadoTotal>
      <TotalITBIS>180.00</TotalITBIS>
      <MontoTotal>1180.00</MontoTotal>
    </Totales>
  </Encabezado>
  <DetallesItems>
    <Item>
      <NumeroLinea>1</NumeroLinea>
      <IndicadorFacturacion>1</IndicadorFacturacion>
      <NombreItem>Servicio de prueba</NombreItem>
      <IndicadorBienoServicio>2</IndicadorBienoServicio>
      <CantidadItem>1.00</CantidadItem>
      <PrecioUnitarioItem>1000.00</PrecioUnitarioItem>
      <MontoItem>1000.00</MontoItem>
    </Item>
  </DetallesItems>
  <FechaHoraFirma>01-08-2026 10:00:00</FechaHoraFirma>
</ECF>
"""


def ensure_input_xml() -> Path:
    """Guarda el XML de input (sin firmar) si no existe y lo devuelve."""
    FIXTURES.mkdir(parents=True, exist_ok=True)
    if not INPUT_XML.exists():
        INPUT_XML.write_text(MINIMAL_ECF31, encoding="utf-8")
        print(f"✓ Input XML generado en: {INPUT_XML}")
    return INPUT_XML


def compute_digest_from_file(path: Path) -> tuple[str, str]:
    """Devuelve (digest_base64, sha256_hex) del XML del archivo dado."""
    root = etree.parse(str(path)).getroot()
    digest = _compute_digest(root)
    sha256_hex = hashlib.sha256(_sort_xmlns_attrs(root).encode("utf-8")).hexdigest()
    return digest, sha256_hex


def print_instructions() -> None:
    print()
    print("=== INSTRUCCIONES PARA VALIDAR CONTRA EL EXE OFICIAL ===")
    print("1. Descarga la App Firma Digital de la DGII desde:")
    print("   https://dgii.gov.do/cicloContribuyente/facturacion/")
    print("   comprobantesFiscalesElectronicos/Paginas/default.aspx")
    print("2. Firma el archivo test_input.xml generado por este script")
    print("   usando la App Firma Digital con un certificado válido")
    print("3. Abre el XML firmado por el exe y busca <DigestValue>")
    print("4. Compara ese valor con el DigestValue que imprimió este script")
    print("5. Si son IGUALES: el signer está correcto para producción")
    print("6. Si son DIFERENTES: hay una discrepancia en la canonicalización")
    print("   Reportar a: [tu correo] con ambos XMLs adjuntos")
    print()


def validate_against_known_digest(xml_path: Path, expected_digest: str) -> int:
    """Calcula el DigestValue del XML dado y lo compara con el esperado."""
    actual, sha256_hex = compute_digest_from_file(xml_path)
    print(f"Archivo      : {xml_path}")
    print(f"DigestValue  : {actual}")
    print(f"SHA256 (hex) : {sha256_hex}")
    print()
    if actual == expected_digest.strip():
        print("PASS ✓ — El DigestValue coincide con el esperado.")
        return 0
    print("FAIL ✗ — El DigestValue NO coincide con el esperado.")
    print(f"  Esperado : {expected_digest.strip()}")
    print(f"  Obtenido : {actual}")
    return 1


def compare_with_node() -> int:
    """
    Automatiza la comparación contra el repo de referencia Node.js
    (victors1681/dgii-ecf) ejecutando tests/validate_digest_node.sh.

    Devuelve 0 si ambos DigestValue coinciden, 1 si no. Imprime el output
    completo del script para diagnóstico.
    """
    script = ROOT / "tests" / "validate_digest_node.sh"
    if not script.exists():
        print(f"⚠ No existe {script}; no se puede comparar con Node.")
        return 1
    print()
    print("=== COMPARACIÓN CONTRA EL REPO DE REFERENCIA (Node.js) ===")
    print(f"Ejecutando: {script}")
    print()
    try:
        result = subprocess.run(
            [str(script)],
            capture_output=True,
            text=True,
            cwd=str(ROOT),
            timeout=600,
        )
    except subprocess.TimeoutExpired:
        print("FAIL ✗ — Tiempo de espera agotado ejecutando validate_digest_node.sh.")
        return 1
    print(result.stdout)
    if result.stderr:
        print(result.stderr)
    if result.returncode == 0:
        print("PASS ✓ — Nuestro _compute_digest() coincide con el repo de referencia.")
        return 0
    print("FAIL ✗ — Nuestro _compute_digest() NO coincide con el repo de referencia.")
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Valida el DigestValue de nuestro signer contra la DGII."
    )
    parser.add_argument(
        "--xml",
        type=Path,
        help="Archivo XML de input (si se omite, se usa/genera "
        "tests/fixtures/test_digest_input.xml).",
    )
    parser.add_argument(
        "--expected-digest",
        help="DigestValue esperado (base64) para comparación automática.",
    )
    parser.add_argument(
        "--no-node",
        action="store_true",
        help="No ejecutar la comparación contra el repo de referencia Node.js.",
    )
    args = parser.parse_args()

    if args.expected_digest:
        xml_path = args.xml or ensure_input_xml()
        return validate_against_known_digest(xml_path, args.expected_digest)

    xml_path = ensure_input_xml()
    digest, sha256_hex = compute_digest_from_file(xml_path)

    print(f"Input XML   : {xml_path}")
    print()
    print("=== XML serializado por _sort_xmlns_attrs() ===")
    root = etree.parse(str(xml_path)).getroot()
    print(_sort_xmlns_attrs(root))
    print()
    print("=== RESULTADOS DEL DIGEST ===")
    print(f"DigestValue (base64) : {digest}")
    print(f"SHA256 (hex)         : {sha256_hex}")
    print()

    result = 0
    if not args.no_node and shutil.which("node"):
        result = compare_with_node()

    print_instructions()
    return result


if __name__ == "__main__":
    sys.exit(main())
