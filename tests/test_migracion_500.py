"""5.0.0: una máquina con el CÓDIGO PUBLICADO de la 4.0.0 (etiqueta v4.0.0) se actualiza a la 5.0
por UC. Como test_migracion_400.py: la parte 4.0.0 la hace su propio código en otro proceso
(PYOS_SRC_400 = carpeta del código publicado; sin ella, la prueba se omite) y la 5.0 la construye
el código actual con las mismas claves desechables.

Dos casos:
  - bien: arranca de prueba la 5.0, conserva los datos, se confirma, y el sistema sigue en
    castellano (la 4.0.0 no escribía sys.idioma; la 5.0 pasa a inglés solo en discos nuevos);
  - fallo forzado: la 5.0 trae ucd roto; no se confirma y vuelve sola la 4.0.0 con los datos."""
import json
import os
import subprocess
import sys
import tempfile

import pytest

from pyos.__main__ import run_machine
from pyos.hal.emulated import ScriptConsole
from pyos.tools import mkimage, release

SRC_400 = os.environ.get("PYOS_SRC_400", "")
MEM = 16 << 20

PHASE_400 = r'''
import json, os, sys
sys.path.insert(0, os.getcwd())
import tests.conftest                                     # cuenta de pruebas con entrada automática
from pyos.tools import mkimage, release
from pyos.__main__ import run_machine
from pyos.hal.emulated import ScriptConsole, elevated
from tests.sysfuzz import add_files
cmd, work = sys.argv[1], sys.argv[2]
img = os.path.join(work, "pyos-400.img")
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
                  release=mkimage.Release(keys, version="4.0.0", released="2026-12-12T00:00:00Z"))
    add_files(img, {"/root/notas.txt": b"mis datos de la 4.0.0\n"})
    print(json.dumps({"img": img, "claves": kd, "anterior": prev}))
else:
    add_files(img, {"/root/up.ucb": open(os.path.join(work, sys.argv[3]), "rb").read()})
    con = ScriptConsole(["uc estado", *elevated("uc importar /root/up.ucb"), "uc estado", "halt"], timeout=300)
    run_machine(img, 16 << 20, lambda: con, max_reboots=1)
    sys.stdout.write(con.transcript)
'''


def v400(work, *args):
    script = os.path.join(work, "fase400.py")
    with open(script, "w") as f:
        f.write(PHASE_400)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=SRC_400, PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, script, *args], cwd=SRC_400, env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=1200)
    assert r.returncode == 0, r.stderr.decode()[-3000:]
    return r.stdout.decode("utf-8", "replace")


def release_500(info, extra_files=None):
    k = release.keys_from_dir(info["claves"])
    chain, changes = release.build_keychain(info["claves"], info["anterior"])
    assert changes == []
    files = mkimage.system_files()
    files.update(extra_files or {})
    sysimg, _ = mkimage.build_system_volume(files)
    rel = mkimage.Release(k, version="5.0.0", system=sysimg, change="U", min_from="4.0.0",
                          released="2026-12-20T00:00:00Z")
    return release.make_ucb(rel, chain)


def prepare(watchdog, extra_files=None):
    if not SRC_400 or not os.path.isfile(os.path.join(SRC_400, "pyos", "kernel", "version.py")):
        pytest.skip("sin el código publicado de la 4.0.0 (PYOS_SRC_400)")
    work = tempfile.mkdtemp()
    info = json.loads(v400(work, "build", work, str(watchdog)).strip().splitlines()[-1])
    with open(os.path.join(work, "u500.ucb"), "wb") as f:
        f.write(release_500(info, extra_files))
    out = v400(work, "importar", work, "u500.ucb")
    assert "PyOS 5.0.0 preparado en el conjunto B" in out, out[-3000:]
    return info


def test_la_400_publicada_instala_y_confirma_la_500_y_sigue_en_castellano():
    import tests.conftest  # noqa: F401
    info = prepare(600)
    con = ScriptConsole(["sleep 4", "cat /root/notas.txt", "cat /etc/pyos.conf", "cat /proc/kcfs",
                         "sleep 62", "uc estado", "halt"], timeout=400)
    run_machine(info["img"], MEM, lambda: con, max_reboots=1)
    t = con.transcript
    assert "arranque de PRUEBA de PyOS 5.0.0" in t, t[-3000:]          # en castellano: no cambia
    assert "mis datos de la 4.0.0" in t
    assert "keeping es-ES" in t and "idioma = es-ES" in t.split("cat /etc/pyos.conf", 1)[1]
    assert "panico_anterior: no" in t
    assert "update confirmed: PyOS 5.0.0" in t                         # registro técnico: inglés
    assert "PyOS instalado:  5.0.0" in t.rsplit("# uc estado", 1)[1]
    assert "KERNEL PANIC" not in t and "Traceback" not in t


def test_fallo_forzado_en_la_500_vuelve_sola_a_la_400():
    import tests.conftest  # noqa: F401
    info = prepare(8, {"/sbin/ucd.py": b"def main(a):\n    exit(3)\n"})
    con = ScriptConsole(["sleep 30", "sleep 30", "sleep 30", "sleep 30", "cat /root/notas.txt",
                         "uc estado", "uc historial", "halt"], timeout=500)
    run_machine(info["img"], MEM, lambda: con, max_reboots=8)
    t = con.transcript
    assert ("TRIAL boot of PyOS 5.0.0" in t or "arranque de PRUEBA de PyOS 5.0.0" in t)
    assert "update confirmed" not in t and "actualización confirmada" not in t
    assert ("the update to 5.0.0 was never confirmed: went back to 4.0.0" in t
            or "la actualización a 5.0.0 no llegó a confirmarse: se volvió a 4.0.0" in t)
    tail = t.rsplit("# uc estado", 1)[1]
    assert "PyOS instalado:  4.0.0" in tail and "mala" in tail
    assert "mis datos de la 4.0.0" in t.rsplit("# cat /root/notas.txt", 1)[1]
