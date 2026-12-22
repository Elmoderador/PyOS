"""PyOS 3.0: cortes de luz en el sistema arrancado (hallazgo de la prueba de los tres apagones
en QEMU+OVMF, vídeo 01). Antes, nada de lo escrito en una sesión llegaba al disco hasta el
apagado o hasta que se llenaba la caché: un corte justo después de crear la primera cuenta la
perdía y el siguiente arranque volvía a ofrecer el asistente de «primera cuenta»."""
import os
import tempfile
import time

from pyos.__main__ import run_machine
from pyos.boot.firmware import EXIT_POWER_CUT
from pyos.hal.emulated import Expect, PowerCut, ScriptConsole, recovery_ack, unlock
from pyos.kernel.fs.pyfs import PyFS
from pyos.kernel.main import WRITEBACK_S
from pyos.tools import mkimage
from tests.sysfuzz import add_files, castellano

MEM = 16 << 20
PROMPT = b"ana@pyos:/home/ana# "


def image(account=False):
    p = os.path.join(tempfile.mkdtemp(), "pyos.img")
    mkimage.build(p, size_mb=8, account=account)
    castellano(p)
    return p


def boot(img, steps, prompt=PROMPT):
    con = ScriptConsole(steps, timeout=60, prompt=prompt)
    rc = run_machine(img, MEM, lambda: con, max_reboots=1)
    return rc, con.transcript


def first_account(crypt=False):
    steps = [Expect("Nombre (min", "ana\r"), Expect("Contrase", "claveuno1234\r"),
             Expect("Repite", "claveuno1234\r")]
    if crypt:      # 3.0: el cifrado es opcional; se activa a mano
        steps += ["usuarios cifrar", Expect("Contrase", "claveuno1234\r"), recovery_ack()]
    return steps


def login(crypted=False):
    # con los datos cifrados, el kernel pide la contraseña al arrancar
    return ([unlock("claveuno1234")] if crypted else []) + [Expect("Usuario: ", "ana\r"),
                                                       Expect("Contrase", "claveuno1234\r")]


def on_disk(img, path):
    disk = mkimage.DiskController(img)
    try:
        fs = PyFS(mkimage._mount(disk, "claveuno1234", partial=True), time.time, readonly=True)
        clean = fs.was_clean
        try:
            parts = [c for c in path.split("/") if c]
            ino = fs.inode_of(parts)
            data = fs.read(ino, 0, fs.stat(parts)["size"])
        except Exception:
            data = None
        return clean, data
    finally:
        disk.close()


def test_la_primera_cuenta_sobrevive_a_un_corte_inmediato():
    img = image()
    rc, out = boot(img, first_account() + [PowerCut(0.2)])
    assert rc == EXIT_POWER_CUT and "primera cuenta creada: ana" in out
    clean, users = on_disk(img, "/etc/pyos/users")
    assert not clean                                   # corte de verdad: volumen sin desmontar
    assert users is not None and b"\nana:1000:admin:" in users
    rc, out = boot(img, login() + ["usuarios yo", "halt"])
    assert "was not unmounted cleanly" in out and "Primera cuenta" not in out
    assert "uid 1000" in out


def test_lo_escrito_sin_sync_llega_al_disco_en_unos_segundos():
    img = image()
    steps = first_account() + ["echo sin sync > /home/ana/nota.txt", PowerCut(WRITEBACK_S + 2)]
    rc, out = boot(img, steps)
    assert rc == EXIT_POWER_CUT
    clean, data = on_disk(img, "/home/ana/nota.txt")
    assert not clean and data == b"sin sync\n"


def test_con_los_datos_cifrados_lo_escrito_sin_sync_tambien_llega():
    img = image()
    steps = first_account(crypt=True) + ["echo cifrado y sin sync > /home/ana/nota.txt",
                                         PowerCut(WRITEBACK_S + 2)]
    rc, out = boot(img, steps)
    assert rc == EXIT_POWER_CUT and "hecho: guarda la clave de recuperación" in out, out[-1500:]
    clean, data = on_disk(img, "/home/ana/nota.txt")
    assert not clean and data == b"cifrado y sin sync\n"
    rc, out = boot(img, login(crypted=True) + ["cat /home/ana/nota.txt", "halt"])
    assert "cifrado y sin sync" in out


def test_cuentas_completas_en_el_temporal_si_el_corte_fue_antes_del_rename():
    img = image()
    users = "PYOSUSERS 1\nana:1000:admin:%s:/home/ana\n" % mkimage.password_hash("claveuno1234")
    add_files(img, {"/etc/pyos/users.nuevo": users.encode(), "/home/ana/.keep": b""})
    rc, out = boot(img, login(crypted=False) + ["usuarios yo", "halt"])
    assert "Primera cuenta" not in out and "uid 1000" in out
