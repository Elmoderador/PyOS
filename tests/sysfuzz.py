"""Fuzzer de syscalls: un programa de usuario llama a cada syscall con argumentos hostiles.

El kernel nunca puede colgarse ni caerse: como mucho mata al proceso que abusa (EFAULT y
SIGKILL), y lo normal es que devuelva un error. Los objetos con métodos especiales que se
cuelgan o lanzan excepciones comprueban que el kernel no ejecuta código del usuario dentro
de una syscall.

    python tests/sysfuzz.py [desde] [hasta]
"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pyos.__main__ import run_machine  # noqa: E402
from pyos.hal.emulated import ScriptConsole  # noqa: E402
from pyos.kernel.fs.pyfs import PyFS  # noqa: E402
from pyos.tools import mkimage  # noqa: E402

# syscalls que no se prueban a ciegas: terminan o sustituyen el proceso, crean procesos sin
# límite o apagan la máquina (se prueban aparte, a mano)
SKIP = {0, 1, 5, 8, 9, 45, 51}

PROGRAM = r'''
class Boom:
    def _b(self, *a):
        raise ValueError("boom")
    __index__ = __int__ = __hash__ = __eq__ = __str__ = __len__ = __iter__ = __bool__ = _b
    __repr__ = __fspath__ = __bytes__ = __float__ = __lt__ = __getitem__ = _b


class Hang:
    def _h(self, *a):
        while True:
            pass
    __index__ = __int__ = __hash__ = __eq__ = __str__ = __len__ = __iter__ = __bool__ = _h
    __fspath__ = __bytes__ = __float__ = __lt__ = __getitem__ = _h


VALUES = [None, -1, 0, 1, 7, 2 ** 70, -(2 ** 70), 3.5, float("nan"), "", "x" * 200000,
          "a\x00b", "/..", "\udcff", b"\xff" * 16, bytearray(4), [], {}, [1, [2, [3]]],
          ("a", 1), {"a": [1]}, Boom(), True]


def main(argv):
    n = int(argv[1])
    seed = n * 7919 + 1
    def rnd(k):
        nonlocal_seed[0] = (nonlocal_seed[0] * 1103515245 + 12345) & 0x7FFFFFFF
        return nonlocal_seed[0] % k
    nonlocal_seed = [seed]
    errs = oks = 0
    for i in range(160):
        arity = rnd(4)
        args = [VALUES[rnd(len(VALUES))] for _ in range(arity)]
        if i % 10 == 9 and arity:
            args[rnd(arity)] = Hang()          # si el kernel lo toca, se cuelga: lo veríamos
        try:
            r = syscall(n, *args)
            if isinstance(r, int) and r < 0:
                errs += 1
            else:
                oks += 1
        except Exception:
            errs += 1
    print("FZ %d ok=%d err=%d" % (n, oks, errs))
'''


SYSTEM_PREFIXES = ("/bin/", "/sbin/", "/lib/", "/usr/share/")


def add_files(image, files):
    """Escribe ficheros en el volumen de DATOS de una imagen apagada. En PyOS 2.0 /bin, /sbin,
    /lib y /usr/share son del volumen de sistema (solo lectura, verificado): lo que una prueba
    quiere poner ahí va a /usr/local/..., que el sistema encuentra por la ruta de respaldo."""
    disk = mkimage.DiskController(image)
    try:
        fs = PyFS(mkimage._mount(disk), time.time)
        for path, data in files.items():
            if path.startswith(SYSTEM_PREFIXES):
                path = "/usr/local" + path
            mkimage.install_file(fs, path, data)
        fs.unmount()
    finally:
        disk.close()


def run(lo=2, hi=80, timeout=600):
    d = tempfile.mkdtemp()
    img = os.path.join(d, "fz.img")
    mkimage.build(img, size_mb=16)
    add_files(img, {"/bin/fz.py": PROGRAM.encode()})
    nums = [n for n in range(lo, hi) if n not in SKIP]
    steps = ["fz %d" % n for n in nums] + ["echo FZ-FIN", "dmesg", "halt"]
    con = ScriptConsole(steps, timeout=timeout)
    rc = run_machine(img, 16 << 20, lambda: con, max_reboots=1)
    return rc, con.transcript, nums


if __name__ == "__main__":
    lo = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    if len(sys.argv) > 2:
        hi = int(sys.argv[2])
    else:
        from pyos.kernel.syscalls import build_table
        hi = max(build_table()) + 1
    rc, t, nums = run(lo, hi)
    done = [n for n in nums if ("FZ %d " % n) in t]
    killed = [n for n in nums if ("FZ %d " % n) not in t]
    print("rc", rc, "FZ-FIN" in t)
    print("terminadas:", len(done), "| proceso muerto o colgado en:", killed)
    for line in t.splitlines():
        if "Oops" in line or "Traceback" in line or "Error" in line[:40]:
            print("  ", line[:160])
    print(t[-1500:])


def castellano(img):
    """5.0.0: un disco nuevo sale en inglés. Las pruebas que miran los textos de la interfaz en
    castellano fijan sys.idioma = es-ES (como un sistema que ya lo eligió)."""
    add_files(img, {"/etc/pyos.conf": b"[sys]\nidioma = es-ES\n"})
