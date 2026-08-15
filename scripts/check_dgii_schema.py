#!/usr/bin/env python3
"""
Verifica la trazabilidad de los XSD de la DGII (e-CF v1.0).

Distingue entre:
  - XSD OFICIALES: el hash que publica la DGII (en `xsd/checksums.txt`).
  - XSD PARCHEADOS: archivos locales que difieren del oficial para que el
    esquema compile con lxml/XML Schema 1.0. El parche se documenta en
    `xsd/patches.json` con: hash oficial, hash efectivo y motivo.
  - XSD locales sin parche: deben ser idénticos al oficial.
  - COMPILACIÓN: todos los XSD locales deben compilar con lxml.

Uso (antes de cada deploy a producción):
    python scripts/check_dgii_schema.py

Salidas:
    exit 0  → "✓ XSD sin cambios"
    exit 1  → al menos un XSD cambió, un parche no coincide, o un XSD no compila
    exit 2  → no se pudo verificar (red caída / archivo ausente / checksum faltante)
"""
import hashlib
import json
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent

try:
    import httpx
    from lxml import etree
except ImportError:
    # Si hay un venv en la raíz del proyecto, reinvocar con él.
    venv_python = ROOT / ".venv" / "bin" / "python"
    if venv_python.exists():
        import os
        os.execv(str(venv_python), [str(venv_python), __file__, *sys.argv[1:]])
    print("✗ Falta la dependencia httpx/lxml (pip install httpx lxml)", file=sys.stderr)
    sys.exit(2)

XSD_DIR = ROOT / "xsd"
CHECKSUMS_FILE = XSD_DIR / "checksums.txt"
PATCHES_FILE = XSD_DIR / "patches.json"

DGII_DOC_BASE = (
    "https://dgii.gov.do/cicloContribuyente/facturacion/"
    "comprobantesFiscalesElectronicosE-CF/"
    "Documentacin sobre eCF/Documentación Técnica (XSD)/"
)

ALERTA = "⚠ ALERTA: Alguno de los XSD de la DGII cambió. Revisar builders y parches."


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_checksums() -> dict[str, str]:
    """Carga {nombre_archivo: sha256_oficial} desde checksums.txt."""
    if not CHECKSUMS_FILE.exists():
        print(f"✗ No existe {CHECKSUMS_FILE}.", file=sys.stderr)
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


def load_patches() -> dict:
    """Carga xsd/patches.json (información de parches) o {} si no existe."""
    if not PATCHES_FILE.exists():
        return {}
    return json.loads(PATCHES_FILE.read_text(encoding="utf-8"))


def download_xsd(filename: str, timeout: float = 30.0) -> bytes | None:
    """Descarga el XSD oficial desde la documentación de la DGII."""
    url = DGII_DOC_BASE + quote(filename)
    try:
        resp = httpx.get(url, timeout=timeout, follow_redirects=True)
        resp.raise_for_status()
    except (httpx.TimeoutException, httpx.HTTPStatusError, httpx.RequestError) as exc:
        print(f"✗ Error descargando {filename}: {exc}", file=sys.stderr)
        return None
    return resp.content


def main() -> int:
    expected = load_checksums()
    patches = load_patches()
    patches_map = patches.get("parches", {}) if isinstance(patches, dict) else {}

    if not expected:
        print("✗ checksums.txt está vacío.", file=sys.stderr)
        return 2

    changed: list[str] = []
    unverified: list[str] = []

    # Descarga única por archivo (evita golpear dos veces el portal DGII)
    print("Descargando XSD oficiales desde la DGII…")
    downloads: dict[str, bytes | None] = {}
    for filename in expected:
        downloads[filename] = download_xsd(filename)

    # ── 1. XSD OFICIALES: comparar descarga vs checksums.txt ──────────────
    print()
    print("── XSD OFICIALES (DGII vs checksums.txt) ──")
    for filename, expected_hash in sorted(expected.items()):
        content = downloads[filename]
        if content is None:
            unverified.append(filename)
            continue
        actual = _sha256(content)
        if actual == expected_hash:
            print(f"✓ {filename} — sin cambios")
        else:
            print(f"⚠ {filename} — hash cambió: {expected_hash} → {actual}")
            changed.append(filename)

    # Consistencia: los oficial_sha256 de patches.json deben estar en checksums.txt
    print()
    print("── CONSISTENCIA patches.json ↔ checksums.txt ──")
    for fname, patch in sorted(patches_map.items()):
        if fname not in expected:
            print(f"⚠ {fname} — parcheado pero sin hash oficial en checksums.txt")
            changed.append(fname)
        elif patch.get("oficial_sha256", "").lower() != expected[fname]:
            print(
                f"⚠ {fname} — oficial_sha256 de patches.json no coincide con checksums.txt"
            )
            changed.append(fname)
        else:
            print(f"✓ {fname} — oficial_sha256 consistente")

    # ── 2. XSD PARCHEADOS: verificar hash efectivo del archivo local ──────
    if patches_map:
        print()
        print("── XSD PARCHEADOS (archivo local vs patches.json) ──")
        for fname, patch in sorted(patches_map.items()):
            local = XSD_DIR / fname
            if not local.exists():
                print(f"✗ {fname} — archivo local ausente (esperado parcheado)")
                changed.append(fname)
                continue
            actual = _sha256(local.read_bytes())
            if actual == patch.get("efectivo_sha256", "").lower():
                print(
                    f"✓ {fname} — parche aplicado y verificado "
                    f"(efectivo {actual[:12]}…)"
                )
            else:
                print(
                    f"⚠ {fname} — hash efectivo no coincide: "
                    f"local {actual} ≠ esperado {patch.get('efectivo_sha256')}"
                )
                changed.append(fname)

    # ── 3. XSD locales sin parche: deben ser idénticos al oficial ──────────
    no_patch = [f for f in expected if f not in patches_map]
    if no_patch:
        print()
        print("── XSD LOCALES SIN PARCHE (idénticos al oficial) ──")
        for filename in sorted(no_patch):
            local = XSD_DIR / filename
            if not local.exists():
                print(f"✗ {filename} — archivo local ausente")
                changed.append(filename)
                continue
            content = downloads[filename]
            if content is None:
                unverified.append(filename)
                continue
            if _sha256(local.read_bytes()) == _sha256(content):
                print(f"✓ {filename} — idéntico al oficial")
            else:
                print(
                    f"⚠ {filename} — difiere del oficial pero no está registrado "
                    f"como parcheado en patches.json"
                )
                changed.append(filename)

    # ── 4. COMPILACIÓN: todos los XSD locales deben compilar con lxml ──────
    print()
    print("── COMPILACIÓN (lxml XMLSchema sobre archivos locales) ──")
    for filename in sorted(expected):
        local = XSD_DIR / filename
        if not local.exists():
            print(f"✗ {filename} — archivo local ausente")
            changed.append(filename)
            continue
        try:
            etree.XMLSchema(etree.parse(str(local)))
            print(f"✓ {filename} — compila")
        except Exception as exc:
            print(f"⚠ {filename} — NO compila: {str(exc)[:140]}")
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
    print("✓ XSD sin cambios: oficiales verificados, parches aplicados y compilando")
    return 0


if __name__ == "__main__":
    sys.exit(main())
