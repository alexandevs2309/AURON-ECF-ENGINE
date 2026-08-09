#!/usr/bin/env python3
"""
Verifica que los XSD oficiales de la DGII no hayan cambiado.

Descarga el XSD actual de e-CF desde la documentación oficial de la DGII
(la misma página de donde se obtuvo el XSD de ANECF v.1.0) y compara el
hash SHA256 contra el guardado en `xsd/checksums.txt`.

Uso (antes de cada deploy a producción):
    python scripts/check_dgii_schema.py

Salidas:
    exit 0  → "✓ XSD sin cambios"
    exit 1  → al menos un XSD cambió (revisar builder.py y validator.py)
    exit 2  → no se pudo verificar (red caída / archivo ausente / checksum faltante)
"""
import hashlib
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent

try:
    import httpx
except ImportError:
    # Si hay un venv en la raíz del proyecto, reinvocar con él.
    venv_python = ROOT / ".venv" / "bin" / "python"
    if venv_python.exists():
        import os
        os.execv(str(venv_python), [str(venv_python), __file__, *sys.argv[1:]])
    print("✗ Falta la dependencia httpx (pip install httpx)", file=sys.stderr)
    sys.exit(2)

XSD_DIR = ROOT / "xsd"
CHECKSUMS_FILE = XSD_DIR / "checksums.txt"

# Página de documentación oficial e-CF de la DGII. Los XSD se descargan desde
# esta página (misma fuente de la que se obtuvo `ANECF v.1.0`).
DGII_DOC_BASE = (
    "https://dgii.gov.do/cicloContribuyente/facturacion/"
    "comprobantesFiscalesElectronicosE-CF/"
    "Documentacin sobre eCF/Documentación Técnica (XSD)/"
)

ALERTA = "⚠ ALERTA: El XSD de la DGII cambió. Revisar builder.py y validator.py."


def load_expected() -> dict[str, str]:
    """Carga {nombre_archivo: sha256} desde checksums.txt."""
    if not CHECKSUMS_FILE.exists():
        print(
            f"✗ No existe {CHECKSUMS_FILE}. "
            "Ejecútalo después de descargar los XSD a xsd/.",
            file=sys.stderr,
        )
        sys.exit(2)
    expected: dict[str, str] = {}
    for line in CHECKSUMS_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(maxsplit=1)
        if len(parts) != 2:
            print(f"✗ Línea malformada en checksums.txt: {line!r}", file=sys.stderr)
            sys.exit(2)
        expected[parts[1]] = parts[0].lower()
    return expected


def download_xsd(filename: str, timeout: float = 30.0) -> bytes | None:
    """Descarga el XSD desde la documentación oficial de la DGII."""
    url = DGII_DOC_BASE + quote(filename)
    try:
        resp = httpx.get(url, timeout=timeout, follow_redirects=True)
        resp.raise_for_status()
    except (httpx.TimeoutException, httpx.HTTPStatusError, httpx.RequestError) as exc:
        print(f"✗ Error descargando {filename}: {exc}", file=sys.stderr)
        return None
    return resp.content


def main() -> int:
    expected = load_expected()
    if not expected:
        print("✗ checksums.txt está vacío.", file=sys.stderr)
        return 2

    changed: list[str] = []
    unverified: list[str] = []

    for filename, expected_hash in expected.items():
        content = download_xsd(filename)
        if content is None:
            unverified.append(filename)
            continue
        actual = hashlib.sha256(content).hexdigest()
        if actual == expected_hash:
            print(f"✓ {filename} — sin cambios")
        else:
            print(f"⚠ {filename} — hash cambió: {expected_hash} → {actual}")
            changed.append(filename)

    print()
    if changed:
        print(ALERTA)
        for name in changed:
            print(f"   - {name}")
        return 1
    if unverified:
        print(
            "⚠ No se pudo verificar todo (red o archivo inaccesible). "
            "No se confirmó que los XSD estén sin cambios.",
            file=sys.stderr,
        )
        return 2
    print("✓ XSD sin cambios")
    return 0


if __name__ == "__main__":
    sys.exit(main())
