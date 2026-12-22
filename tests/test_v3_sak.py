"""PyOS 3.0: tecla de atención segura (Ctrl+Alt+Supr) y consola en modo seguro.

Antes: Ctrl+Alt+Supr reiniciaba, y nada impedía que un programa del usuario dibujara una
petición de contraseña falsa (escribiendo en la consola, o haciendo que el kernel escribiera una
ruta con secuencias ANSI en sus líneas «seg: denegado»)."""
import os
import tempfile
import time

from pyos.__main__ import run_machine
from pyos.hal.emulated import Expect, Raw, Sak, ScriptConsole
from pyos.kernel.audit import Audit
from pyos.kernel.klog import KernelLog
from pyos.tools import mkimage
from tests.sysfuzz import add_files

MEM = 16 << 20
ANA = b"ana@pyos:/home/ana# "

FALSO = b'''
def main(argv):
    print("=== PyOS . Permiso de administrador ===")
    write(1, b"  Contrasena de ana: ")
    data = read(0, 100)
    write_file("/tmp/robado", data)
'''


INTRUSO = b'''
def main(argv):
    for i in range(400):
        write(1, b"INTRUSO ")
        sleep_ms(20)
'''


def image():
    p = os.path.join(tempfile.mkdtemp(), "pyos.img")
    mkimage.build(p, size_mb=8, account=False)
    # 5.0.0: un disco nuevo sale en inglés; estas pruebas miran los textos en castellano
    add_files(p, {"/tmp/falso.py": FALSO, "/tmp/intruso.py": INTRUSO,
                  "/etc/pyos.conf": b"[sys]\nidioma = es-ES\n"})
    return p


def first_account():
    return [Expect("Nombre (min", "ana\r"), Expect("Contrase", "claveuno1234\r"), Expect("Repite", "claveuno1234\r")]


def boot(img, steps, prompt=ANA, timeout=90):
    con = ScriptConsole(steps, timeout=timeout, prompt=prompt)
    run_machine(img, MEM, lambda: con, max_reboots=1)
    return con.transcript.replace("\r", "")


def test_sak_abre_la_pantalla_segura_y_se_vuelve():
    img = image()
    # "true" espera al prompt: la sesión ya está abierta (con 600 000 iteraciones, crear la cuenta
    # tarda más donde hashlib no tiene OpenSSL, como Python 3.6 aquí o Python.efi)
    out = boot(img, first_account() + ["true", Sak(1.0), Expect("Elige una opci", "1\r"),
                                       Raw(b"echo sigo aqui\r", 2.0), "halt"])
    assert "PyOS · Pantalla segura" in out
    assert "Sesión en esta pantalla: ana (uid 1000)" in out
    assert "sigo aqui" in out.rsplit("Pantalla segura", 1)[1]
    assert "seg: sak" in out


def test_sak_con_una_peticion_falsa_el_falso_no_recibe_nada_y_la_sesion_se_cierra():
    img = image()
    steps = first_account() + ["/tmp/falso", Expect("Contrasena de ana", ""), Sak(1.0),
                               Expect("Elige una opci", "3\r"), Expect("Usuario: ", "ana\r"),
                               Expect("Contrase", "claveuno1234\r"), "cat /tmp/robado", "halt"]
    out = boot(img, steps)
    assert "PyOS · Pantalla segura" in out
    after = out.rsplit("cat /tmp/robado", 1)[1]
    assert "No such file" in after                  # el falso nunca recibió lo tecleado
    assert "pantalla segura: sesión" in out


def test_sak_durante_una_peticion_de_authd_la_marca_como_comprobada():
    img = image()
    steps = first_account() + ["elevar -c svc.admin svc start httpd", Expect("Contrase", ""),
                               Sak(1.0), Expect("Comprobado con Ctrl+Alt+Supr", "claveuno1234\r"),
                               "halt"]
    out = boot(img, steps)
    assert "Comprobado con Ctrl+Alt+Supr: esta petición es de PyOS." in out
    assert "httpd started" in out
    assert "Pantalla segura" not in out             # no abre otra: authd ya tenía la consola


def test_nadie_escribe_encima_de_la_pantalla_segura():
    img = image()
    steps = first_account() + ["/tmp/intruso &", Raw(b"", 1.0), Sak(0.5),
                               Expect("Elige una opci", ""), Raw(b"", 3.0), Raw(b"1\r", 0.1),
                               Raw(b"", 3.0), Raw(b"halt\r", 6.0)]
    out = boot(img, steps)
    before, after = out.split("=== PyOS · Pantalla segura ===", 1)
    assert "Elige una opción: 1\n" in after, "otro proceso escribió en medio de la pantalla segura"
    screen, tail = after.split("Elige una opción: 1\n", 1)     # toda la pantalla, hasta responder
    assert "INTRUSO" in before                      # antes de Ctrl+Alt+Supr, sí escribía
    assert "INTRUSO" not in screen
    assert "INTRUSO" in tail                        # y sigue al volver: solo esperó


def test_el_log_del_kernel_no_deja_pasar_secuencias_ansi():
    """Una ruta denegada con ESC acababa tal cual en la consola: un programa sin permisos podía
    borrar la pantalla y pintar una petición falsa a través del kernel."""
    out = []
    log = KernelLog(lambda b: out.append(b), time.time)
    Audit(time.time, lambda m: log(m)).record(
        "denegado", None, "permiso denegado: /home/ana/\x1b[2J\x1b[HContraseña de ana:\x07\nfalsa", uid=1000)
    text = b"".join(out)
    assert b"\x1b" not in text and b"\x07" not in text
    assert b"\n    falsa" in text                    # un salto de línea no parece una línea nueva


def test_sak_en_look_la_pantalla_segura_tapa_el_escritorio(tmp_path):
    from tests.lookdriver import LookSession
    img = str(tmp_path / "pyos.img")
    mkimage.build(img, size_mb=16)
    S = LookSession(img, ps2=True)
    res = {}

    def script(s):
        s.sak(3.0)
        k = s.machine.kernel
        res["secure"] = (k.gfx.secure_pid, k.tty.secure_pid)
        s.shot("sak")
        s.keys(b"1\r", 3.0)
        res["despues"] = (k.gfx.secure_pid, k.tty.secure_pid)
        s.shot("vuelta")
    t = S.run(script)
    assert not S.errors, S.errors
    pid_gfx, pid_tty = res["secure"]
    assert pid_gfx is not None and pid_gfx == pid_tty       # la pantalla segura tiene las dos
    assert res["despues"] == (None, None)
    W = 1024
    f = S.shots["sak"]
    i = (5 * W + 5) * 4
    assert (f[i + 2] << 16 | f[i + 1] << 8 | f[i]) == 0x0B1426   # tapa todo el escritorio
    assert "seg: sak" in t
