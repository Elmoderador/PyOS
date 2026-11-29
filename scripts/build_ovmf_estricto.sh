#!/bin/bash
# OVMF con la página 0 protegida (detección de punteros nulos de edk2), para la prueba de
# regresión del arranque hasta LOOK (docs/VALIDACION_ARRANQUE.md). Usa el árbol de edk2 que
# ya descargó mkuefi (build/uefi/work/edk2). Deja OVMF_CODE.fd y OVMF_VARS.fd en
# build/ovmf-estricto/.
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
E="$ROOT/build/uefi/work/edk2"
[ -d "$E/OvmfPkg" ] || { echo "falta $E: ejecuta antes mkuefi (python3 -m pyos.tools.mkuefi)"; exit 1; }
(cd "$E" && source edksetup.sh >/dev/null && \
  build -a X64 -t GCC5 -b RELEASE -p OvmfPkg/OvmfPkgX64.dsc -n 2 \
    --pcd gEfiMdeModulePkgTokenSpaceGuid.PcdNullPointerDetectionPropertyMask=0x01 >/dev/null)
mkdir -p "$ROOT/build/ovmf-estricto"
cp "$E/Build/OvmfX64/RELEASE_GCC5/FV/OVMF_CODE.fd" "$E/Build/OvmfX64/RELEASE_GCC5/FV/OVMF_VARS.fd" \
   "$ROOT/build/ovmf-estricto/"
sha256sum "$ROOT/build/ovmf-estricto/"*.fd
