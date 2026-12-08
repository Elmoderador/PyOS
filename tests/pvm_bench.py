"""Banco de pruebas de la PVM: instrucciones/segundo en cargas típicas.
    python tests/pvm_bench.py [repeticiones]     (también con python3.6)
4.0.0: antes de la corrección del contador (PVM._run) este banco informaba 0 instrucciones en
cargas que acababan en una sola rodaja; tests/test_pvm_contador.py lo comprueba."""
import sys
import time
sys.path.insert(0, ".")
from pyos.kernel.cpu.compiler import compile_source
from pyos.kernel.cpu.vm import PVM, Frame, SyscallGate, R_EXIT, R_BUDGET
from pyos.kernel.proc.loader import build_builtins

PROGRAMS = {
    "bucles": """
def fib(n):
    a, b = 0, 1
    for i in range(n):
        a, b = b, a + b
    return a
t = 0
for k in range(3000):
    t += fib(30) % 7
""",
    "llamadas": """
def f(x, y):
    return x * 2 + y
t = 0
i = 0
while i < 60000:
    t = f(i, t) % 1000003
    i += 1
""",
    "objetos": """
class P:
    def __init__(self, x, y):
        self.x = x
        self.y = y
    def mover(self, dx):
        self.x += dx
        return self.x + self.y
ps = [P(i, i * 2) for i in range(200)]
t = 0
for r in range(150):
    for p in ps:
        t += p.mover(1)
""",
    "cadenas": """
out = []
for i in range(20000):
    s = "linea %d" % i
    if s.endswith("7"):
        out.append(s.upper())
    d = {"a": i, "b": len(s)}
    out.append(str(d["b"]))
r = ",".join(out)
""",
}


def run(src):
    code = compile_source(src, "<bench>")
    g = {}
    gate = SyscallGate(1)
    g["syscall"] = gate
    vm = PVM(build_builtins(), gate)
    vm.frames.append(Frame(code, g))
    t0 = time.perf_counter()
    while True:
        r, v = vm.run(1000000)
        if r != R_BUDGET:
            break
    dt = time.perf_counter() - t0
    assert r == R_EXIT, (r, v)
    return vm.icount, dt


def main(argv):
    """Cada carga se ejecuta `reps` veces (por defecto 3); se imprime la mediana de kinstr/s y su
    variación (mínimo y máximo). Las instrucciones tienen que salir iguales en cada repetición:
    si no, la medida no es reproducible y el banco se para."""
    reps = int(argv[1]) if len(argv) > 1 else 3
    tot_i = tot_t = 0
    for name, src in PROGRAMS.items():
        runs = [run(src) for _ in range(reps)]
        counts = set(n for n, dt in runs)
        if len(counts) != 1:
            raise SystemExit("%s: instrucciones distintas entre repeticiones: %r" % (name, counts))
        n = runs[0][0]
        rates = sorted(n / dt / 1000 for _, dt in runs)
        dts = sorted(dt for _, dt in runs)
        tot_i += n
        tot_t += dts[len(dts) // 2]
        print("%-9s %9d instr  %6.3f s  %8.0f kinstr/s  (min %.0f, max %.0f, %d rep.)"
              % (name, n, dts[len(dts) // 2], rates[len(rates) // 2], rates[0], rates[-1], reps))
    print("%-9s %9d instr  %6.3f s  %8.0f kinstr/s" % ("TOTAL", tot_i, tot_t, tot_i / tot_t / 1000))


if __name__ == "__main__":
    main(sys.argv)
