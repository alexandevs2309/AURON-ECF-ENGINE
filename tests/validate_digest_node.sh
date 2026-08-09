#!/usr/bin/env bash
#
# Valida el DigestValue de nuestro _compute_digest() (Python/lxml) contra el
# algoritmo del repo de referencia victors1681/dgii-ecf (Node/xmldom), el
# mismo que usa la App Firma Digital oficial de la DGII.
#
# Pasos:
#   1. Clona o descarga el repo victors1681/dgii-ecf en /tmp/dgii-ecf-ref
#   2. Instala sus dependencias con npm install
#   3. Crea /tmp/compute_digest.mjs (importa Digest del repo, usa el mismo
#      XML de tests/fixtures/test_digest_input.xml y lo digiere)
#   4. Corre ese script con Node.js y captura el output
#   5. Compara automáticamente con el DigestValue de nuestro
#      _compute_digest() en Python
#   6. Imprime PASS o FAIL con ambos valores si difieren
#
# Uso:
#   tests/validate_digest_node.sh
#
# Variables de entorno opcionales:
#   REF_DIR   directorio del repo de referencia (default /tmp/dgii-ecf-ref)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$SCRIPT_DIR")"
REF_DIR="${REF_DIR:-/tmp/dgii-ecf-ref}"
INPUT_XML="${INPUT_XML:-$SCRIPT_DIR/fixtures/test_digest_input.xml}"
TMP_SCRIPT="/tmp/compute_digest.mjs"

if ! command -v node >/dev/null 2>&1; then
  echo "FAIL - Node.js no está instalado (necesario para el repo de referencia)" >&2
  exit 1
fi
if ! command -v git >/dev/null 2>&1; then
  echo "FAIL - git no está instalado" >&2
  exit 1
fi

echo "=== [1/6] Descargando repo victors1681/dgii-ecf ==="
if [ ! -d "$REF_DIR" ]; then
  git clone --depth 1 https://github.com/victors1681/dgii-ecf.git "$REF_DIR"
else
  echo "Repo ya existe en $REF_DIR (skipping clone)"
fi

echo "=== [2/6] npm install ==="
if [ ! -d "$REF_DIR/node_modules" ]; then
  (cd "$REF_DIR" && npm install --no-audit --no-fund)
else
  echo "node_modules ya existe (skipping npm install)"
fi

echo "=== [2b] Compilando TS -> dist (necesario para importar Digest) ==="
if [ ! -f "$REF_DIR/dist/Signature/custom/Digest.js" ]; then
  (cd "$REF_DIR" && npm run build >/dev/null)
fi

echo "=== [3/6] Creando $TMP_SCRIPT ==="
cat > "$TMP_SCRIPT" <<EOF
import { readFileSync } from 'node:fs';
import { Digest } from '$REF_DIR/dist/Signature/custom/Digest.js';

const inputXml = process.argv[2] || process.env.INPUT_XML;
if (!inputXml) {
  console.error('Uso: node $TMP_SCRIPT <archivo.xml>');
  process.exit(1);
}

// El getHash del repo asume que el root es childNodes[0]; xmldom mantiene
// la declaración XML como primer nodo. Nuestro _compute_digest serializa
// sin declaración (etree.tostring), así que la eliminamos para comparar
// la misma representación canónica.
const xml = readFileSync(inputXml, 'utf-8').replace(/^<\?xml[^?]*\?>\s*/, '');
const digest = new Digest().getHash(xml);
process.stdout.write(digest + '\n');
EOF

echo "=== [4/6] Corriendo Digest del repo con Node.js ==="
NODE_DIGEST="$(node "$TMP_SCRIPT" "$INPUT_XML")"
echo "Node (referencia) : $NODE_DIGEST"

echo "=== [5/6] Calculando DigestValue con nuestro _compute_digest() ==="
PY_DIGEST="$(PYTHONPATH="$ROOT" "$ROOT/.venv/bin/python" -c "
import sys
from pathlib import Path
from lxml import etree
from ecf_signing.signer import _compute_digest
print(_compute_digest(etree.parse(sys.argv[1]).getroot()))
" "$INPUT_XML")"
echo "Python (nuestro)  : $PY_DIGEST"

echo "=== [6/6] Comparación ==="
if [ "$NODE_DIGEST" = "$PY_DIGEST" ]; then
  echo "PASS - El DigestValue de nuestro signer coincide con el del repo de referencia"
  exit 0
fi
echo "FAIL - Los DigestValue NO coinciden"
echo "  Node (referencia) : $NODE_DIGEST"
echo "  Python (nuestro)  : $PY_DIGEST"
exit 1
