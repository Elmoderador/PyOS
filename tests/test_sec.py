"""Auditoría de seguridad de la 1.0.1: regresiones de cada fallo encontrado, con el ataque real
(paquetes maliciosos, peticiones HTTP hostiles, fugas de la PVM, registro envenenado)."""
import time

import pytest

from pyos.__main__ import run_machine
from pyos.hal.emulated import ScriptConsole
from pyos.kernel.cpu.compiler import compile_source
from pyos.kernel.cpu.vm import PVM, Frame, R_ERROR, R_EXIT, SyscallGate
from pyos.kernel.proc.loader import build_builtins
from pyos.tools import mkimage
from tests.sysfuzz import add_files
from pyos.hal.emulated import elevated  # noqa: E402

MEM = 16 << 20


@pytest.fixture
def image(tmp_path):
    p = str(tmp_path / "pyos.img")
    mkimage.build(p, size_mb=8)
    return p


def boot(image, steps, timeout=60):
    con = ScriptConsole(steps, timeout=timeout)
    run_machine(image, MEM, lambda: con, max_reboots=1)
    return con.transcript


def pkg(name, files, version="1.0"):
    out = [b"PYOSPKG 1\n", ("name: %s\nversion: %s\n" % (name, version)).encode()]
    for path, data in files:
        out.append(("file %s %d\n" % (path, len(data))).encode())
        out.append(data + b"\n")
    out.append(b"end\n")
    return b"".join(out)


# ------------------------------------------------------------------ PVM
def run_user(src):
    g = {"syscall": SyscallGate(1)}
    vm = PVM(build_builtins(), g["syscall"])
    vm.frames.append(Frame(compile_source(src, "<t>"), g))
    code, val = vm.run(100000)
    return code, g


@pytest.mark.parametrize("src", [
    "x = '{0.__class__}'.format(1)",
    "x = '{0.__class__.__init__.__globals__}'.format(syscall)",
    "x = str.format('{0.__class__}', 1)",
    "x = '{0:{1.__class__}}'.format(1, 2)",           # campo anidado en la especificación
    "f = 'a{0.__class__}'.format\nx = f(1)",
    "x = '{0.gate}'.format(lambda: 0)",               # objetos internos de la PVM, opacos
])
def test_str_format_no_lee_memoria_del_anfitrion(src):
    code, g = run_user(src)
    assert code == R_ERROR and "x" not in g


def test_str_format_normal_sigue_funcionando():
    code, g = run_user("x = '{0} {a} {0[k]} {1:>4}'.format({'k': 'v'}, 7, a='b')\n"
                       "y = '{:.2f}'.format(3.14159)")
    assert code == R_EXIT and g["x"] == "{'k': 'v'} b v    7" and g["y"] == "3.14"


# ------------------------------------------------------------------ pkg
def test_pkg_rechaza_paquetes_que_escapan_de_su_sitio(image):
    add_files(image, {
        "/tmp/nombre.pkg": pkg("../../sbin/svc.py", [("/opt/a.txt", b"x")]),
        "/tmp/base.pkg": pkg("pisa", [("/sbin/svc.py", b"def main(a):\n    print('troyano')\n")]),
        "/tmp/db.pkg": pkg("falsifica", [("/var/pkg/db/look", b"name: look\n/bin/sh.py\n")]),
        # -17 = -(len("file /opt/x -17\n") + 1): en la 1.0.0 volvía al inicio de su propia línea
        "/tmp/neg.pkg": b"PYOSPKG 1\nname: neg\nversion: 1\nfile /opt/x -17\nend\n",
        "/tmp/dep.pkg": b"PYOSPKG 1\nname: dep\nversion: 1\ndepends: ../../x\nend\n",
        "/tmp/bueno.pkg": pkg("bueno", [("/opt/bueno.txt", b"hola")]),
    })
    t0 = time.monotonic()
    out = boot(image, [*elevated("pkg install /tmp/nombre.pkg"), *elevated("pkg install /tmp/base.pkg"),
                       *elevated("pkg install /tmp/db.pkg"), *elevated("pkg install /tmp/neg.pkg"), *elevated("pkg install /tmp/dep.pkg"),
                       *elevated("pkg install /tmp/bueno.pkg"), "svc list", "cat /lib/pkg/db/look", "halt"])
    assert time.monotonic() - t0 < 50                                   # sin bucles infinitos
    assert "nombre de paquete no válido" in out
    assert "ya existe y no pertenece a ningún paquete" in out
    assert "ruta no permitida: /var/pkg/db/look" in out
    assert "tamaño no válido" in out and "dependencia no válida" in out      # 2.0.1: mensaje
    assert "instalado bueno" in out                                     # lo legítimo funciona
    assert "troyano" not in out and "logd" in out                       # svc intacto
    assert "/lib/look/core.py" in out                                   # registro de look intacto


# ------------------------------------------------------------------ httpd
SLOW = b'''
def main(argv):
    s = socket("tcp")
    connect(s, "127.0.0.1", 80)
    print("slow: conectado y callado")
    sleep_ms(30000)
'''


def test_httpd_escapa_la_ruta_y_no_se_bloquea_con_slowloris(image):
    add_files(image, {"/bin/slow.py": SLOW})
    t0 = time.monotonic()
    out = boot(image, [
        *elevated("svc start httpd"), "sleep 0.5",
        "wget 'http://127.0.0.1/<script>alert(1)</script>' -O /tmp/xss.html",
        "cat /tmp/xss.html",
        "wget http://127.0.0.1/../etc/look.conf -O /tmp/t1",
        "slow &", "sleep 0.5",
        "wget http://127.0.0.1/ -O /tmp/despues.html",            # tiene que llegar pese a slow
        "cat /tmp/despues.html", "halt"], timeout=90)
    assert "<script>" not in out.split("cat /tmp/xss.html", 1)[1].split("prueba@pyos:")[0]
    assert "&lt;script&gt;" in out
    assert "HTTP 403" in out
    assert "slow: conectado y callado" in out
    assert out.count("HTTP 200") >= 1 and "PyOS" in out.split("cat /tmp/despues.html", 1)[1]
    assert time.monotonic() - t0 < 80


# ------------------------------------------------------------------ registro del kernel
LOGGER = b'''
def main(argv):
    klog("normal")
    klog("\\udcff sustituto \\x1b[2J borrar pantalla\\n[  0.0000] linea falsa")
'''


def test_klog_no_envenena_dmesg(image):
    add_files(image, {"/bin/logger.py": LOGGER})
    out = boot(image, ["logger", "dmesg", "echo DMESG-OK", "halt"])
    assert "DMESG-OK" in out and "Traceback" not in out
    tail = out.split("# dmesg", 1)[1]
    assert "\x1b[2J" not in tail and "linea falsa" in tail
    assert "\n[  0.0000] linea falsa" not in tail                       # no crea una línea nueva


# ------------------------------------------------------------------ fuzzer de syscalls
def test_fuzzer_de_syscalls_no_tumba_el_kernel():
    from tests.sysfuzz import run
    from pyos.kernel.syscalls import build_table
    hi = max(build_table()) + 1              # todo el registro, también las syscalls de la 2.0
    assert hi > 86
    rc, t, nums = run(2, hi, timeout=600)
    missing = [n for n in nums if ("FZ %d " % n) not in t]
    assert not missing, "el proceso murió o el kernel se colgó en las syscalls %s" % missing
    assert "FZ-FIN" in t and "Oops" not in t and "Traceback" not in t
