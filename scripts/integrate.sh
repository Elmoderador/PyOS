#!/bin/bash
# Integración local de PyOS 2.0 (decisión D8: la verificación se hace aquí, no en CI remota).
#
#   scripts/integrate.sh [--sin-uefi]
#
# Sobre una instantánea del árbol (sin build/ ni .git): batería completa en CPython 3.13 y en
# CPython 3.6 (el intérprete del arranque UEFI) en paralelo; fuzzer de syscalls; y, salvo
# --sin-uefi, el disco UEFI + prueba de humo + actualización en QEMU/OVMF.
# Variables: PY313 (python3), PY36 (/opt/py36/bin/python3.6), PY36PATH (PYTHONPATH extra de 3.6),
#            OUT (directorio de resultados, build/integrate).
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PY313=${PY313:-python3}
PY36=${PY36:-/opt/py36/bin/python3.6}
OUT=${OUT:-$ROOT/build/integrate}
SNAP=$(mktemp -d)
mkdir -p "$OUT"
(cd "$ROOT" && tar --exclude=./build --exclude=./.git --exclude=__pycache__ -cf - .) | tar -xf - -C "$SNAP"
echo "instantánea: $SNAP"
(cd "$SNAP" && $PY313 -m pytest -q -p no:cacheprovider > "$OUT/pytest-3.13.txt" 2>&1; echo "EXIT=$?" >> "$OUT/pytest-3.13.txt") &
(cd "$SNAP" && PYTHONPATH=${PY36PATH:-} $PY36 -m pytest -q -p no:cacheprovider > "$OUT/pytest-3.6.txt" 2>&1; echo "EXIT=$?" >> "$OUT/pytest-3.6.txt") &
wait
# el fuzzer va después: las pruebas de tiempo (T-UC-13, expropiación) miden tiempo real
(cd "$SNAP" && $PY313 tests/sysfuzz.py > "$OUT/sysfuzz.txt" 2>&1; echo "EXIT=$?" >> "$OUT/sysfuzz.txt")
if [ "${1:-}" != "--sin-uefi" ]; then
  W="$SNAP/build/uefi/work"
  mkdir -p "$W"
  for d in edk2 edk2-libc; do                    # reutiliza el Python.efi ya compilado
    [ -d "$ROOT/build/uefi/work/$d" ] && ln -s "$ROOT/build/uefi/work/$d" "$W/$d"
  done
  (cd "$SNAP" && $PY313 -c "
from pyos.tools import mkuefi
mkuefi.build_disk('build/uefi', work='build/uefi/work', formats=())" > "$OUT/mkuefi.txt" 2>&1 &&
   PYOS_SMOKE_OUT="$OUT" timeout 2400 $PY313 tests/uefi_smoke.py build/uefi/pyos-uefi.img > "$OUT/uefi-smoke.txt" 2>&1
   echo "EXIT=$?" >> "$OUT/uefi-smoke.txt")
  # validación de arranque hasta LOOK (docs/VALIDACION_ARRANQUE.md): OVMF normal y, si se ha
  # compilado (scripts/build_ovmf_estricto.sh), OVMF con la página 0 protegida
  (cd "$SNAP" && timeout 2400 $PY313 scripts/validate_boot_qemu.py build/uefi/pyos-uefi.img \
     "$OUT/validacion-qemu-ovmf" > "$OUT/validacion-qemu-ovmf.txt" 2>&1; echo "EXIT=$?" >> "$OUT/validacion-qemu-ovmf.txt")
  if [ -f "$ROOT/build/ovmf-estricto/OVMF_CODE.fd" ]; then
    (cd "$SNAP" && timeout 2400 $PY313 scripts/validate_boot_qemu.py build/uefi/pyos-uefi.img \
       "$OUT/validacion-qemu-estricto" --ovmf "$ROOT/build/ovmf-estricto/OVMF_CODE.fd" \
       "$ROOT/build/ovmf-estricto/OVMF_VARS.fd" --nombre "QEMU + OVMF con la página 0 protegida" \
       > "$OUT/validacion-qemu-estricto.txt" 2>&1; echo "EXIT=$?" >> "$OUT/validacion-qemu-estricto.txt")
  fi
  (cd "$SNAP" && PYOS_UEFI_WORK="$W" timeout 7000 $PY313 tests/uefi_update.py "$OUT/uefi-update" > "$OUT/uefi-update.txt" 2>&1
   echo "EXIT=$?" >> "$OUT/uefi-update.txt")
fi
rm -rf "$SNAP"
echo "== resultados en $OUT"
for f in "$OUT"/*.txt; do printf "%-24s %s\n" "$(basename "$f")" "$(tail -n 2 "$f" | tr '\n' ' ')"; done
