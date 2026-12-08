"""Medidas de KCFS (4.0.0, fase 2). No forma parte de pytest.

    python3 tests/bench_kcfs.py [repeticiones]

Mide con el reloj del anfitrión, en el KCFS del árbol (kernel de mentira de tests/test_kcfs.py,
el mismo que usan las pruebas unitarias):
  - normal: una línea de klog (lo único de la ruta normal que cambia: el parámetro echo);
  - detección: classify() de un KernelPanic y de una excepción cualquiera;
  - oops: Kcfs.oops() (lo que se añade a un Oops de IRQ o de syscall);
  - captura: Kcfs.panic() completo, caso normal y peor caso (mensaje de 1 MiB, 2000 líneas de
    klog de 5000 caracteres, RecursionError con pila profunda).
Las cifras son del CPython del anfitrión (3.13 en el entorno de pruebas), no de UEFI."""
import os
import statistics
import sys
import timeit

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from pyos.kernel import kcfs                       # noqa: E402
from pyos.kernel.errors import KernelPanic        # noqa: E402
from pyos.kernel.klog import KernelLog            # noqa: E402
from tests.test_kcfs import K, panic_of, nivel2   # noqa: E402


def per_call(stmt, n, reps):
    t = timeit.repeat(stmt, number=n, repeat=reps)
    v = [x / n * 1e6 for x in t]
    return statistics.median(v), min(v), max(v)


def recursion():
    def r(n):
        return r(n + 1)
    old = sys.getrecursionlimit()
    sys.setrecursionlimit(1000)
    try:
        return panic_of(lambda: r(0))
    finally:
        sys.setrecursionlimit(old)


def capture(make_k, exc, reps):
    v = []
    for _ in range(reps):
        k = make_k()
        k.m.clock = lambda: 0.0     # la medida va por fuera
        t = timeit.default_timer()
        k.kcfs.panic(k, exc)
        v.append((timeit.default_timer() - t) * 1e6)
        assert k.kcfs.depth == 1
    return statistics.median(v), min(v), max(v), len(k.m.console.screen)


def main(argv):
    reps = int(argv[1]) if len(argv) > 1 else 7
    log = KernelLog(lambda b: None, lambda: 1.0)
    rows = []
    rows.append(("normal: klog() de una línea", per_call(lambda: log("net: x"), 20000, reps)))
    e1, e2 = KernelPanic("x", "memoria"), ValueError("y")
    rows.append(("detección: classify(KernelPanic)", per_call(lambda: kcfs.classify(e1), 50000, reps)))
    rows.append(("detección: classify(ValueError)", per_call(lambda: kcfs.classify(e2), 50000, reps)))
    c = kcfs.Kcfs()
    rows.append(("oops: Kcfs.oops()", per_call(lambda: c.oops("irq", "irq 7 (x)", e2, 0, 1.0), 20000, reps)))
    for name, (med, lo, hi) in rows:
        print("%-38s mediana=%.3f µs  min=%.3f  max=%.3f" % (name, med, lo, hi))

    def normal_k():
        k = K()
        for i in range(30):
            k.log("net: línea %d" % i)
        k.m.console.screen = b""
        return k

    def heavy_k():
        k = K()
        for i in range(2000):
            k.log("x" * 5000)
        k.m.console.screen = b""
        return k
    exc = panic_of(nivel2)
    for name, mk, e in (("captura: pánico típico", normal_k, exc),
                        ("captura: mensaje de 1 MiB + klog lleno", heavy_k, KernelPanic("M" * (1 << 20))),
                        ("captura: RecursionError (pila profunda)", normal_k, recursion())):
        med, lo, hi, size = capture(mk, e, reps)
        print("%-38s mediana=%.1f µs  min=%.1f  max=%.1f  pantalla=%d bytes" % (name, med, lo, hi, size))


if __name__ == "__main__":
    main(sys.argv)
