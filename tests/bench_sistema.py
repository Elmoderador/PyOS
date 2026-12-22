"""Medidas de sistema en la máquina emulada (4.0.0, fase 0). No forma parte de pytest.

    python3 tests/bench_sistema.py [repeticiones]       (por defecto 3)

Arranca una imagen nueva hasta el escritorio de LOOK y anota, en cada repetición:
  - look_ms: lo que LOOK dice en su registro («look: desktop ready in N ms»; «escritorio listo en N ms» antes de 5.0.0), reloj de la máquina;
  - pared_s: segundos reales desde encender hasta ese mensaje;
  - sondeos: veces que el ejecutor sondeó las interrupciones (intc.polls) hasta ese momento;
  - instr: instrucciones de la PVM de todos los procesos vivos (las de /proc/stat).
Imprime cada repetición y la mediana, el mínimo y el máximo. Las cifras son de la máquina
emulada sobre el CPython del anfitrión: sirven para comparar versiones en el mismo equipo, no
para hablar de UEFI (eso se mide en QEMU con tests/uefi_*.py)."""
import os
import re
import statistics
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from pyos.tools import mkimage                      # noqa: E402
import tests.conftest  # noqa: E402,F401  (cuenta de pruebas con entrada automática, como en pytest)
from tests.lookdriver import LookSession            # noqa: E402

LISTO = re.compile(r"(?:look: desktop ready in|escritorio listo en) (\d+) ms")


def una_vez():
    img = os.path.join(tempfile.mkdtemp(), "pyos.img")
    mkimage.build(img, size_mb=16)
    S = LookSession(img, timeout=120)
    out = {}
    t0 = [time.time()]

    def script(s):
        k = s.machine.kernel
        fin = time.time() + 90
        while time.time() < fin:
            buf = "\n".join(str(x) for x in list(getattr(k.log, "buf", [])))
            m = LISTO.search(buf)
            if m:
                out["look_ms"] = int(m.group(1))
                out["pared_s"] = time.time() - t0[0]
                out["sondeos"] = k.intc.polls
                out["instr"] = sum(p.vm.icount for p in k.procs.values() if p.vm is not None)
                return
            time.sleep(0.05)
        raise AssertionError("LOOK no avisó de que el escritorio estaba listo")
    S.after = []
    t0[0] = time.time()
    S.run(script)
    if S.errors:
        raise AssertionError(S.errors[0])
    return out


def main(argv):
    n = int(argv[1]) if len(argv) > 1 else 3
    filas = []
    for i in range(n):
        r = una_vez()
        filas.append(r)
        print("rep %d: look_ms=%d pared_s=%.2f sondeos=%d instr=%d"
              % (i + 1, r["look_ms"], r["pared_s"], r["sondeos"], r["instr"]))
    for k in ("look_ms", "pared_s", "sondeos", "instr"):
        v = [f[k] for f in filas]
        print("%-8s mediana=%s min=%s max=%s" % (k, round(statistics.median(v), 2), round(min(v), 2),
                                                round(max(v), 2)))


if __name__ == "__main__":
    main(sys.argv)
