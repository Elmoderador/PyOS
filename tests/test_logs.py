"""Log estructurado del kernel (klog_read), logd 2.0 y la orden logs."""
from pyos.kernel.version import VERSION
from pyos.kernel.klog import KernelLog

from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_sec import boot
from pyos.hal.emulated import elevated


def test_registros_secuencia_y_perdidas():
    t = [1.5]
    log = KernelLog(lambda b: None, lambda: t[0], capacity=3)
    for i in range(5):
        log("mm: línea %d" % i, "warn" if i == 4 else "info")
    log("sin prefijo de subsistema")
    recs, last, lost = log.read(0)
    assert [r["seq"] for r in recs] == [4, 5, 6] and last == 6 and lost == 3
    assert recs[1]["sub"] == "mm" and recs[1]["level"] == "warn" and recs[2]["sub"] == "kernel"
    assert log.read(6) == ([], 6, 0) and log.read(5)[0][0]["seq"] == 6
    assert log.read(0, limit=1)[0][0]["seq"] == 4
    assert log.dump().count("\n") == 3                   # dmesg en texto, como en la 1.x


PROG = '''
def main(argv):
    klog("hola desde un programa")
    write_file("/var/log/kernel.log", "x" * 300000)     # fuerza la rotación de logd
'''.encode("utf-8")


def test_logd_y_logs_en_el_sistema():
    img = _image()
    add_files(img, {"/bin/escribe.py": PROG})
    # 3.0: /var/log es del sistema; el programa que fuerza la rotación necesita fs.admin
    out = boot(img, ["segv", *elevated("-c fs.admin escribe"), "logs -s user:escribe.py", "logs -l warn -n 3",
                     "logs -l nada", "sleep 2.5", "ls /var/log", "cat /var/log/kernel.log",
                     "halt"], timeout=120)
    sel = out.split("# logs -s user:escribe.py", 1)[1].split("prueba@pyos:", 1)[0]
    assert "info  user:escribe.py escribe.py[" in sel and "hola desde un programa" in sel
    warn = out.split("# logs -l warn -n 3", 1)[1].split("prueba@pyos:", 1)[0]
    assert "warn" in warn and "segfault" in warn and " info " not in warn
    assert "uso: logs" in out
    ls = out.split("# ls /var/log", 1)[1].split("prueba@pyos:", 1)[0]
    assert "kernel.log.1" in ls                               # rotó el fichero de 300 KB
    klog = out.split("# cat /var/log/kernel.log", 1)[1].split("prueba@pyos:", 1)[0]
    assert "hola desde un programa" in klog and "PyOS " + VERSION not in klog.split("hola", 1)[1]
    assert klog.count("hola desde un programa") == 1          # sin duplicados
