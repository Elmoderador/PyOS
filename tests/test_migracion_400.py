"""4.0.0, fase 11: una máquina con el CÓDIGO PUBLICADO de la 3.1.0 se actualiza a la 4.0 por UC.

La parte 3.1.0 (imagen, cuenta, datos y `uc importar`) la hace el código de la 3.1.0 en otro
proceso: PYOS_SRC_310 es su carpeta (la del zip publicado PyOS-v3.1.0.zip, descomprimido). Sin
ella, la prueba se omite. La 4.0 la construye el código actual con las mismas claves
(desechables, de prueba).

Dos casos:
  - bien: arranca de prueba la 4.0, conserva los datos, netd (servicio nuevo y obligatorio)
    arranca sin tocar /etc, el cortafuegos está abierto como en la 3.x y se confirma;
  - fallo forzado: la 4.0 trae un servicio esencial roto; no se confirma, el watchdog reinicia,
    se agotan los intentos y vuelve sola la 3.1.0 con los datos intactos."""
import json
import os
import subprocess
import sys
import tempfile

import pytest

from pyos.__main__ import run_machine
from pyos.hal.emulated import ScriptConsole
from pyos.tools import mkimage, release

SRC_310 = os.environ.get("PYOS_SRC_310", "")
MEM = 16 << 20

PHASE_310 = r'''
import json, os, sys
sys.path.insert(0, os.getcwd())
import tests.conftest                                     # cuenta de pruebas con entrada automática
from pyos.tools import mkimage, release
from pyos.__main__ import run_machine
from pyos.hal.emulated import ScriptConsole, elevated
from tests.sysfuzz import add_files
cmd, work = sys.argv[1], sys.argv[2]
img = os.path.join(work, "pyos-310.img")
if cmd == "build":
    keys = mkimage.BuildKeys.ephemeral(build="pruebas")
    kd = os.path.join(work, "claves")
    os.makedirs(kd)
    for role, (kid, seed, _pub) in (("root", keys.root), ("recovery", keys.recovery), ("release", keys.release)):
        release.save_key(os.path.join(kd, role + ".key"), kid, seed)
    prev = os.path.join(work, "anterior")
    os.makedirs(prev)
    for i, (rec, sig) in enumerate(keys.chain, 1):
        open(os.path.join(prev, "keyrec-%d" % i), "wb").write(rec)
        open(os.path.join(prev, "keyrec-%d.sig" % i), "wb").write(sig)
    mkimage.build(img, size_mb=24, keys=keys,
                  cmdline=mkimage.DEFAULT_CMDLINE + " uc.stable=1 uc.watchdog=" + sys.argv[3],
                  release=mkimage.Release(keys, version="3.1.0", released="2026-12-04T00:00:00Z"))
    add_files(img, {"/root/notas.txt": b"mis datos de la 3.1.0\n"})
    print(json.dumps({"img": img, "claves": kd, "anterior": prev}))
else:
    add_files(img, {"/root/up.ucb": open(os.path.join(work, sys.argv[3]), "rb").read()})
    con = ScriptConsole(["uc estado", *elevated("uc importar /root/up.ucb"), "uc estado", "halt"], timeout=300)
    run_machine(img, 16 << 20, lambda: con, max_reboots=1)
    sys.stdout.write(con.transcript)
'''


def v310(work, *args):
    script = os.path.join(work, "fase310.py")
    with open(script, "w") as f:
        f.write(PHASE_310)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=SRC_310, PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, script, *args], cwd=SRC_310, env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=1200)
    assert r.returncode == 0, r.stderr.decode()[-3000:]
    return r.stdout.decode("utf-8", "replace")


def release_400(info, extra_files=None):
    k = release.keys_from_dir(info["claves"])
    chain, changes = release.build_keychain(info["claves"], info["anterior"])
    assert changes == []
    files = mkimage.system_files()
    files.update(extra_files or {})
    sysimg, _ = mkimage.build_system_volume(files)
    rel = mkimage.Release(k, version="4.0.0", system=sysimg, change="U", min_from="3.1.0",
                          released="2026-12-05T00:00:00Z")
    return release.make_ucb(rel, chain)


def prepare(watchdog, extra_files=None):
    if not SRC_310 or not os.path.isfile(os.path.join(SRC_310, "pyos", "kernel", "version.py")):
        pytest.skip("sin el código publicado de la 3.1.0 (PYOS_SRC_310)")
    work = tempfile.mkdtemp()
    info = json.loads(v310(work, "build", work, str(watchdog)).strip().splitlines()[-1])
    with open(os.path.join(work, "u400.ucb"), "wb") as f:
        f.write(release_400(info, extra_files))
    out = v310(work, "importar", work, "u400.ucb")
    assert "PyOS 4.0.0 preparado en el conjunto B" in out, out[-3000:]
    return info


def test_la_310_publicada_instala_y_confirma_la_400():
    import tests.conftest  # noqa: F401
    info = prepare(600)
    con = ScriptConsole(["sleep 4", "cat /root/notas.txt", "svc status netd", "cortafuegos",
                         "cat /proc/kcfs", "sleep 62", "uc estado", "halt"], timeout=400)
    run_machine(info["img"], MEM, lambda: con, max_reboots=1)
    t = con.transcript
    assert ("TRIAL boot of PyOS 4.0.0" in t or "arranque de PRUEBA de PyOS 4.0.0" in t), t[-3000:]
    assert "mis datos de la 3.1.0" in t
    assert "netd" in t.split("svc status netd", 1)[1].split("prueba@pyos", 1)[0]
    assert "Por defecto: entrada permitir, salida permitir" in t and "(sin reglas)" in t
    assert "panico_anterior: no" in t
    assert ("update confirmed: PyOS 4.0.0" in t or "actualización confirmada: PyOS 4.0.0" in t)
    assert "PyOS instalado:  4.0.0" in t.rsplit("# uc estado", 1)[1]
    assert "KERNEL PANIC" not in t and "Traceback" not in t


def test_fallo_forzado_en_la_400_vuelve_sola_a_la_310():
    import tests.conftest  # noqa: F401
    info = prepare(8, {"/sbin/ucd.py": b"def main(a):\n    exit(3)\n"})
    con = ScriptConsole(["sleep 30", "sleep 30", "sleep 30", "sleep 30", "cat /root/notas.txt",
                         "uc estado", "uc historial", "halt"], timeout=500)
    run_machine(info["img"], MEM, lambda: con, max_reboots=8)
    t = con.transcript
    assert ("TRIAL boot of PyOS 4.0.0" in t or "arranque de PRUEBA de PyOS 4.0.0" in t)
    assert "update confirmed" not in t and "actualización confirmada" not in t
    assert ("the update to 4.0.0 was never confirmed: went back to 3.1.0" in t
            or "la actualización a 4.0.0 no llegó a confirmarse: se volvió a 3.1.0" in t)
    tail = t.rsplit("# uc estado", 1)[1]
    assert "PyOS instalado:  3.1.0" in tail and "mala" in tail
    assert "mis datos de la 3.1.0" in t.rsplit("# cat /root/notas.txt", 1)[1]
