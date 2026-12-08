"""PyJIT, prueba de concepto (4.0.0, fase 10): qué pares de instrucciones de la PVM se ejecutan
más en las cargas del banco (tests/pvm_bench.py) y del userland real (analizar y formatear
reglas del cortafuegos, compilar con chunkparse). Sirve para decidir si merecen
superinstrucciones nuevas. No cambia la PVM: instrumenta una COPIA de vm.py en memoria,
añadiendo un contador antes de despachar cada instrucción.

    python3 research/pyjit_pares.py
"""
import collections
import os
import sys
import types

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from pyos.kernel.cpu import isa                                   # noqa: E402
from pyos.kernel.cpu.compiler import compile_source              # noqa: E402
from pyos.kernel.proc.loader import build_builtins               # noqa: E402
import tests.pvm_bench as bench                                   # noqa: E402

PAIRS = collections.Counter()
SINGLE = collections.Counter()


def instrumented_vm():
    path = os.path.join(ROOT, "pyos", "kernel", "cpu", "vm.py")
    src = open(path, encoding="utf-8").read()
    old = "                op = ops[pc]\n                arg = args[pc]\n"
    assert src.count(old) == 1
    new = old + "                _P[(_last[0], op)] += 1\n                _S[op] += 1\n                _last[0] = op\n"
    src = src.replace(old, new)
    mod = types.ModuleType("pyos.kernel.cpu.vm_perfil")
    mod.__package__ = "pyos.kernel.cpu"
    mod._P, mod._S, mod._last = PAIRS, SINGLE, [None]
    exec(compile(src, path, "exec"), mod.__dict__)
    return mod


def names():
    out = {}
    for k, v in vars(isa).items():
        if k.isupper() and type(v) is int:
            out.setdefault(v, k)
    return out


USERLAND = {
    "cortafuegos": open(os.path.join(ROOT, "pyos", "userland", "lib", "fwrules.py"), encoding="utf-8").read() + """
txt = "\\n".join("in deny tcp port=%d remote=10.0.%d.0/24" % (p, p % 250) for p in range(1, 400))
for k in range(20):
    rules, a, b = fw_parse("defecto entrada bloquear\\n" + txt)
    s = fw_format(rules, a, b)
    d = [fw_describe(r) for r in rules]
""",
}


def run(vm_mod, src):
    code = compile_source(src, "<perfil>")
    g = {"tr": lambda s: s}
    gate = vm_mod.SyscallGate(1)
    g["syscall"] = gate
    vm = vm_mod.PVM(build_builtins(), gate)
    vm.frames.append(vm_mod.Frame(code, g))
    while True:
        r, v = vm.run(1000000)
        if r != vm_mod.R_BUDGET:
            break
    assert r == vm_mod.R_EXIT, (r, v)
    return vm.icount


def main():
    vm_mod = instrumented_vm()
    nm = names()
    loads = dict(bench.PROGRAMS)
    loads.update(USERLAND)
    total = 0
    for name, src in loads.items():
        n = run(vm_mod, src)
        total += n
        print("%-12s %9d instrucciones" % (name, n))
    print("total        %9d" % total)
    print("\nInstrucciones más frecuentes:")
    for op, c in SINGLE.most_common(12):
        print("  %-22s %6.2f %%" % (nm.get(op, op), 100.0 * c / total))
    print("\nPares más frecuentes (candidatos a superinstrucción):")
    for (a, b), c in PAIRS.most_common(15):
        print("  %-22s -> %-22s %6.2f %%" % (nm.get(a, a), nm.get(b, b), 100.0 * c / total))


if __name__ == "__main__":
    main()
