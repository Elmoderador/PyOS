"""3.0 (cierre): una máquina con el CÓDIGO PUBLICADO de la 2.0.1 instala la 3.0.0 por UC.

La parte 2.0.1 (imagen, `uc importar`) la hace el código publicado de la 2.0.1 (2f0d727, rama
v2.0.1), sacado con
`git archive` a una carpeta temporal y ejecutado en otro proceso: no se toca la rama ni su
worktree. La 3.0.0 la construye el código actual con las mismas claves (desechables, de prueba)
y el procedimiento de claves de publicación (`release.keys_from_dir` + `build_keychain`).

Comprueba: el analizador de manifiestos 2.0.1 acepta el de la 3.0.0 (`type: U`, un solo tipo),
el almacén de claves de la 2.0.1 acepta la cadena de la 3.0.0, el arranque de prueba de la
3.0.0 llega al asistente de la primera cuenta, conserva los datos de la 2.x (/root) y se
confirma; y que un manifiesto `U+P+S` lo rechaza la 2.0.1 (falla cerrado) sin tocar nada."""
import json
import os
import subprocess
import sys
import tempfile

import pytest

from pyos.__main__ import run_machine
from pyos.hal.emulated import Expect, ScriptConsole
from pyos.tools import mkimage, release

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEM = 16 << 20
REF = os.environ.get("PYOS_REF_201", "2f0d727")         # la 2.0.1 publicada (rama v2.0.1)

PHASE_201 = r'''
import json, os, sys, time
sys.path.insert(0, os.getcwd())
from pyos.tools import mkimage, release
from pyos.__main__ import run_machine
from pyos.hal.emulated import ScriptConsole
from tests.sysfuzz import add_files
cmd, work = sys.argv[1], sys.argv[2]
img = os.path.join(work, "pyos-201.img")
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
                  cmdline=mkimage.DEFAULT_CMDLINE + " uc.stable=1 uc.watchdog=120",
                  release=mkimage.Release(keys, version="2.0.1", released="2026-01-15T00:00:00Z",
                                          rollback={"kernel": 2, "system": 2}))
    add_files(img, {"/root/notas.txt": b"mis datos de la 2.0.1\n"})
    print(json.dumps({"img": img, "claves": kd, "anterior": prev}))
else:
    add_files(img, {"/root/up.ucb": open(os.path.join(work, sys.argv[3]), "rb").read()})
    con = ScriptConsole(["uc estado", "uc importar /root/up.ucb", "uc estado", "halt"], timeout=240)
    rc = run_machine(img, 16 << 20, lambda: con, max_reboots=1)
    sys.stdout.write(con.transcript)
'''


def v201(work, *args):
    src = os.path.join(work, "v201src")
    if not os.path.isdir(src):
        os.makedirs(src)
        tar = subprocess.run(["git", "-C", ROOT, "archive", REF], stdout=subprocess.PIPE,
                             check=True).stdout
        subprocess.run(["tar", "-x", "-C", src], input=tar, check=True)
    script = os.path.join(work, "fase201.py")
    with open(script, "w") as f:
        f.write(PHASE_201)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=src, PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, script, *args], cwd=src, env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=900)
    assert r.returncode == 0, r.stderr.decode()[-3000:]
    return r.stdout.decode("utf-8", "replace")


def release_300(info, change="U"):
    k = release.keys_from_dir(info["claves"])                 # como construir_release
    chain, changes = release.build_keychain(info["claves"], info["anterior"])
    assert changes == []                                      # mismas claves que la 2.0.1
    rel = mkimage.Release(k, version="3.0.0", change=change, min_from="2.0.1",
                          released="2026-12-01T00:00:00Z")
    return release.make_ucb(rel, chain)


@pytest.fixture(scope="module")
def work():
    if subprocess.run(["git", "-C", ROOT, "rev-parse", "-q", "--verify", REF + "^{commit}"],
                      stdout=subprocess.DEVNULL).returncode != 0:
        pytest.skip("no está %s (el código publicado de la 2.0.1) en este repositorio" % REF)
    return tempfile.mkdtemp()


def test_la_201_publicada_instala_y_arranca_la_300(work):
    info = json.loads(v201(work, "build", work).strip().splitlines()[-1])
    with open(os.path.join(work, "u300.ucb"), "wb") as f:
        f.write(release_300(info))
    out = v201(work, "importar", work, "u300.ucb")
    assert "PyOS instalado:  2.0.1" in out
    assert "PyOS 3.0.0 preparado en el conjunto B" in out, out[-3000:]
    # siguiente arranque: el de prueba de la 3.0.0 (lo arranca el bootloader nuevo)
    steps = [Expect("Nombre (min", "ana\r"), Expect("Contrase", "claveuno1234\r"),
             Expect("Repite", "claveuno1234\r"),
             "cat /root/notas.txt", "sleep 4", "uc estado", "usuarios cifrado", "halt"]
    con = ScriptConsole(steps, timeout=300, prompt=b"@pyos:")
    run_machine(info["img"], MEM, lambda: con, max_reboots=1)
    t = con.transcript
    assert ("TRIAL boot of PyOS 3.0.0" in t or "arranque de PRUEBA de PyOS 3.0.0" in t), t[-3000:]
    assert "Bienvenido a PyOS. Aún no hay ninguna cuenta." in t and "Tus ficheros de /root" in t
    assert "mis datos de la 2.0.1" in t
    assert ("update confirmed: PyOS 3.0.0" in t or "actualización confirmada: PyOS 3.0.0" in t)
    assert "PyOS instalado:  3.0.0" in t.rsplit("# uc estado", 1)[1]
    assert "KERNEL PANIC" not in t and "Traceback" not in t


def test_la_201_rechaza_un_manifiesto_combinado_sin_tocar_nada(work):
    work2 = tempfile.mkdtemp()
    info = json.loads(v201(work2, "build", work2).strip().splitlines()[-1])
    with open(os.path.join(work2, "mixto.ucb"), "wb") as f:
        f.write(release_300(info, change={"kernel": "U", "system": "P", "bootloader": "S"}))
    out = v201(work2, "importar", work2, "mixto.ucb")
    assert "preparado" not in out.split("# uc importar", 1)[1], out[-2000:]
    assert "PyOS instalado:  2.0.1" in out.rsplit("# uc estado", 1)[1]
