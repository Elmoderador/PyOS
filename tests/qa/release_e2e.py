"""Prueba de extremo a extremo del kit de publicación con claves DESECHABLES (solo en memoria,
nunca en disco): construye el disco UEFI de verdad y lo pasa por verificar_release.

    python3 tests/qa/release_e2e.py PyOS-vX.zip SALIDA_NUEVA [TRABAJO_EDK2]

Se ejecuta desde el código descomprimido del .zip. No es una prueba de pytest (tarda minutos)."""
import importlib.util, os, sys
sys.path.insert(0, os.getcwd())
from pyos.tools import mkimage
def load(n):
    s = importlib.util.spec_from_file_location(n, "scripts/release/%s.py" % n); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
cr, vr = load("construir_release"), load("verificar_release")
zipp = sys.argv[1]
v = cr.comprobar_version(); cr.comprobar_zip(zipp, v); print("código == zip, versión", v)
keys = mkimage.BuildKeys.ephemeral(build="publicación", release_channels=("stable",))
for r in ("root", "recovery", "release"):
    k = getattr(keys, r); setattr(keys, r, (k[0].replace("-dev", "-e2e"), k[1], k[2]))
keys.chain = [keys.keyrec(1, "add", keys.release[0], "release", keys.release[2], "stable")]
pub, publ = cr.construir(keys, sys.argv[2], zipp, v, sys.argv[3] if len(sys.argv) > 3 else os.path.expanduser("~/pyos-release/edk2-trabajo"))
del keys
sys.exit(vr.main([pub, "--version", v, "--publicas", publ]))
