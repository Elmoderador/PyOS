"""4.0.0, fase 3 (PyCore): latido de servicios en svcd y proveedores de /proc fuera de main.py.

El latido: un servicio con heartbeat que deja de responder se detecta en un tiempo acotado
(HB_EVERY_MS + HB_MISSES × (HB_TIMEOUT_MS + periodo del bucle)), se mata y se reinicia según su
restart:, y vuelve a responder. Uno sano no se toca. Los servicios del sistema con latido
(confd, eventd, ucd) responden."""
import ast
import os
import re

from pyos.hal.emulated import elevated
from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_sec import boot

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "pyos")

LATIDO = b'''
include("/lib/chan.py")

def main(argv):
    lst = chan_listen("latido")
    conns = []
    while True:
        r, _ = poll([lst] + conns, [], 100)
        for fd in r:
            if fd == lst:
                fd2, pid = chan_accept(lst)
                conns.append(fd2)
                continue
            try:
                m = chan_recv(fd)
            except (EOFError, OSError):
                close(fd)
                conns.remove(fd)
                continue
            if type(m) is dict and m.get("op") == "colgar":
                while True:                     # deja de atender: colgado de verdad
                    sleep_ms(1000)
            chan_send(fd, {"v": 1, "ok": True, "service": "latido", "versions": [1], "ops": []})
'''

PRUEBA = b'''
include("/lib/events.py")
include("/lib/svcapi.py")

def main(argv):
    bus = ev_connect()
    ev_subscribe(bus, ["sys.service."])
    print("ANTES", svc_call("latido", "contrato")["service"])
    fd = chan_connect("latido")
    t0 = uptime_ms()
    chan_send(fd, {"op": "colgar"})
    hung = None
    started = None
    while uptime_ms() - t0 < 20000 and started is None:
        ev = ev_next(bus, 1000)
        if ev is None:
            continue
        if ev["topic"] == "sys.service.hung" and ev["data"]["name"] == "latido":
            hung = uptime_ms() - t0
        if hung is not None and ev["topic"] == "sys.service.started" and ev["data"]["name"] == "latido":
            started = uptime_ms() - t0
    print("COLGADO_MS", hung)
    print("REINICIADO_MS", started)
    sleep_ms(300)
    print("DESPUES", svc_call("latido", "contrato")["service"])
'''


def svcdef(name, exec_, extra=""):
    return ("name: %s\nexec: %s\n%sdescription: prueba\n" % (name, exec_, extra)).encode()


def test_servicio_colgado_se_detecta_en_tiempo_acotado_y_se_reinicia():
    img = _image()
    add_files(img, {"/bin/latido.py": LATIDO, "/root/prueba_latido.py": PRUEBA,
                    "/etc/svc/latido.svc": svcdef("latido", "/bin/latido.py",
                                                  "restart: always\nready: chan latido\nheartbeat: latido\n")})
    out = boot(img, [*elevated("svc start latido"), "/root/prueba_latido.py", "svc status latido",
                     "svc status confd", "halt"], timeout=180)
    assert "ANTES latido" in out and "DESPUES latido" in out
    hung = int(re.search(r"COLGADO_MS (\d+)", out).group(1))
    assert hung <= 5000 + 2 * (2000 + 200) + 500, hung        # cota de la cabecera de svcd
    assert re.search(r"REINICIADO_MS (\d+)", out)
    assert "colgado 1 veces" in out                              # svc status latido
    assert re.search(r"latido: hace \d+ ms\s*\n", out.split("svc status confd", 1)[1])


SANO = b'''
include("/lib/chan.py")
include("/lib/svcapi.py")

def main(argv):
    sleep_ms(13000)                 # mas de dos periodos de latido
    print("SANO", svc_call("latido", "contrato")["service"])
'''


def test_servicio_sano_no_se_toca():
    img = _image()
    add_files(img, {"/bin/latido.py": LATIDO, "/root/sano.py": SANO,
                    "/etc/svc/latido.svc": svcdef("latido", "/bin/latido.py",
                                                  "restart: always\nready: chan latido\nheartbeat: latido\n")})
    out = boot(img, [*elevated("svc start latido"), "/root/sano.py", "svc status latido", "svc list",
                     "halt"], timeout=180)
    assert "SANO latido" in out
    tail = out.split("svc status latido", 1)[1]
    assert re.search(r"latido: hace \d+ ms\s*\n", tail) and "colgado" not in tail
    assert re.search(r"latido\s+\S+\s+\S+\s+0/always", out.split("svc list", 1)[1])


def _methods(path, cls):
    tree = ast.parse(open(path, encoding="utf-8").read())
    for n in tree.body:
        if isinstance(n, ast.ClassDef) and n.name == cls:
            return {f.name for f in n.body if isinstance(f, ast.FunctionDef)}
    return set()


def test_los_proveedores_de_proc_salen_de_main_y_procfs_los_encuentra():
    from pyos.kernel.fs.procfs import ProcFS
    from pyos.kernel.main import Kernel
    from pyos.kernel.procinfo import ProcInfo
    prov = _methods(os.path.join(SRC, "kernel", "procinfo.py"), "ProcInfo")
    main = _methods(os.path.join(SRC, "kernel", "main.py"), "Kernel")
    assert not {m for m in main if m.startswith("proc_")}          # ninguno queda en main.py
    assert issubclass(Kernel, ProcInfo)
    for name in ProcFS.GLOBAL:
        assert "proc_" + name in prov, name
    assert "proc_process_file" in prov
