"""Cuotas de la 1.0.2: ninguna instrucción de la PVM puede congelar el planificador, y ningún
proceso puede quedarse con toda la memoria. Cada ataque tiene que fallar rápido y con un
error del programa (no del kernel); lo legítimo tiene que seguir funcionando."""
import time

import pytest

from pyos.kernel.cpu.compiler import compile_source
from pyos.kernel.cpu.limits import MemAccount
from pyos.kernel.cpu.vm import PVM, Frame, SyscallGate, R_ERROR, R_EXIT
from pyos.kernel.proc.loader import build_builtins
from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_sec import boot


def run(src, quota=64 << 20, slice_=300):
    g = {"syscall": SyscallGate(1)}
    vm = PVM(build_builtins(), g["syscall"])
    vm.mem = MemAccount(quota)
    vm.mem.roots = lambda: (vm.frames, g)
    vm.frames.append(Frame(compile_source(src, "<t>"), g))
    worst = 0.0
    while True:
        t0 = time.monotonic()
        code, val = vm.run(slice_)
        worst = max(worst, time.monotonic() - t0)
        if code != 0:
            return code, val, g, worst


ATTACKS = {
    "pow": ("x = 10 ** 10 ** 8", OverflowError),
    "lshift": ("x = 1 << (1 << 40)", OverflowError),
    "gen_sum": ("def g():\n    while True:\n        yield 1\nx = sum(g())", TimeoutError),
    "hash": ("class A:\n    def __hash__(self):\n        while True:\n            pass\nx = {A()}", TimeoutError),
    "sort_key": ("def k(v):\n    while True:\n        pass\nx = sorted([1, 2], key=k)", TimeoutError),
    "sum_range": ("x = sum(range(10 ** 12))", OverflowError),
    "max_range": ("x = max(range(10 ** 12))", OverflowError),
    "map_list": ("x = list(map(list, [range(10 ** 9)]))", OverflowError),
    "iter_int": ("x = list(iter(int, 1))", OverflowError),
    "unpack": ("x = [*range(10 ** 9)]", OverflowError),
    "join": ("x = ''.join(map(str, range(10 ** 9)))", OverflowError),
    "str_join_unbound": ("x = str.join('', map(str, range(10 ** 9)))", OverflowError),
    "bytes": ("x = bytes(1 << 33)", MemoryError),
    "seq_mul": ("x = [0] * (1 << 33)", MemoryError),
    "ljust": ("x = 'a'.ljust(1 << 33)", MemoryError),
    "replace": ("x = ('a' * 1000).replace('', 'b' * 1000000)", MemoryError),
    "fmt": ("x = '{:>1000000000}'.format(1)", ValueError),
    "fstring": ("n = 1000000000\nx = f'{1:{n}}'", ValueError),
    "percent": ("x = '%*d' % (1000000000, 1)", ValueError),
    "powmod": ("x = pow(7, 1 << 130000, (1 << 130000) - 1)", OverflowError),
    "from_bytes": ("x = int.from_bytes(bytes(1 << 20), 'big')", OverflowError),
    "int_parse": ("x = int('9' * 1000000)", ValueError),
}


@pytest.mark.parametrize("name", sorted(ATTACKS))
def test_ataque_falla_rapido_y_dentro_del_programa(name):
    src, exc = ATTACKS[name]
    t0 = time.monotonic()
    code, val, g, worst = run(src)
    assert code == R_ERROR and isinstance(val.exc, exc), (name, val)
    assert "x" not in g
    assert time.monotonic() - t0 < 2.0 and worst < 1.0


def test_round_con_exponente_enorme_no_calcula_la_potencia():
    code, val, g, worst = run("x = round(5, -(10 ** 8))\ny = round(1234, -2)\nz = round(2.675, 2)")
    assert code == R_EXIT and g["x"] == 0 and g["y"] == 1200 and g["z"] == round(2.675, 2)
    assert worst < 0.5


LEGIT = '''
a = 2 ** 100000
b = sum(range(10 ** 6))
c = sorted(range(5000), key=lambda v: -v)[0]
d = '{:>10}|{:.3f}'.format('x', 3.14159)
e = pow(3, 10 ** 6, 10 ** 9 + 7)
f = int.from_bytes(b'\\x01' * 1000, 'big').bit_length()
g_ = list(range(1000))[-1]
h = ''.join(str(i) for i in range(1000))[:5]
i_ = str.join('-', ['a', 'b'])
j = 'ab'.ljust(5, '.') + 'x' * 3
def inf():
    n = 0
    while True:
        n += 1
        yield n
def gt10():
    for v in inf():
        yield v > 10
k = any(gt10())          # generador de verdad: any() tiene que cortocircuitar
l = '%5d|%-3s|' % (42, 'a')
m = [0] * 1000 + [1]
n = max([3, 1, 2], key=lambda v: -v)
o = '\\t'.expandtabs(4)
p = dict.fromkeys('abc', 0)
q = bytearray(10) + b'12'
r = [*range(5), *'ab']
s = len(str(a))
'''


def test_lo_legitimo_sigue_funcionando():
    code, val, g, worst = run(LEGIT)
    assert code == R_EXIT, val
    assert g["b"] == 499999500000 and g["c"] == 4999 and g["d"] == "         x|3.142"
    assert g["e"] == pow(3, 10 ** 6, 10 ** 9 + 7) and g["f"] == 7993 and g["g_"] == 999
    assert g["h"] == "01234" and g["i_"] == "a-b" and g["j"] == "ab...xxx" and g["k"] is True
    assert g["l"] == "   42|a  |" and len(g["m"]) == 1001 and g["n"] == 1 and g["o"] == "    "
    assert g["p"] == {"a": 0, "b": 0, "c": 0} and g["q"] == bytearray(10) + b"12"
    assert g["r"] == [0, 1, 2, 3, 4, "a", "b"] and g["s"] == 30103


def test_la_medida_del_heap_ve_lo_que_crece_poco_a_poco():
    acct = MemAccount(64 << 20)
    roots = [[[i, i + 1] for i in range(20000)], {"k": "v" * 100000}]
    used = acct.measure(roots)
    assert 2 << 20 < used < 6 << 20          # ~20000 listas de 2 enteros + 100 KB de texto
    shared = ["x" * 1000] * 50000            # la misma cadena 50000 veces: se cuenta una vez
    used2 = MemAccount(64 << 20).measure([shared])
    assert used2 < 600 << 10


def test_la_medida_corta_al_superar_la_cuota():
    acct = MemAccount(1 << 20)
    acct.start([[bytes(1000) for _ in range(5000)]])
    assert acct.step(10 ** 6) is True


# ------------------------------------------------------------------ en el sistema
PROGS = {
    "/bin/memhog.py": b"def main(argv):\n    l = []\n    i = 0\n    while True:\n        l.append([i, i + 1])\n        i += 1\n",
    "/bin/bighog.py": (b"def main(argv):\n    l = []\n    try:\n        while True:\n"
                       b"            l.append(bytes(1 << 20))\n    except MemoryError:\n"
                       b"        n = len(l)\n        l = None\n        print('bighog: MemoryError tras %d MB' % n)\n"),
    "/bin/spin2.py": b"def main(argv):\n    while True:\n        pass\n",
    "/bin/bomb.py": b"def main(argv):\n    x = 10 ** 10 ** 8\n",
}


def test_cuotas_en_el_sistema(tmp_path):
    img = _image()
    add_files(img, PROGS)
    t0 = time.monotonic()
    out = boot(img, ["memhog", "bighog", "bomb", "ulimit -m 8", "bighog", "ulimit -t 1", "spin2",
                     "ulimit -m 100", "cat /proc/1/status", "echo VIVO", "halt"], timeout=120)
    assert time.monotonic() - t0 < 90
    assert "memoria: pid" in out and "supera su cuota de 64 MB" in out          # memhog
    assert "bighog: MemoryError tras 6" in out                                   # ~64 MB
    assert "OverflowError: entero demasiado grande" in out                       # bomb
    assert "bighog: MemoryError tras " in out.split("ulimit -m 8", 1)[1]
    tail = out.split("ulimit -m 8", 1)[1].split("bighog: MemoryError tras ", 1)[1]
    assert int(tail.split()[0]) <= 8
    assert "agotó su límite de CPU (1 s)" in out
    assert "Operation not permitted" in out.split("ulimit -m 100", 1)[1]
    assert "VmHeap:" in out and "MemQuota:" in out and "VIVO" in out


def test_cuota_sin_pymalloc_como_en_uefi(monkeypatch):
    """El CPython de edk2 no tiene pymalloc: la señal de crecimiento sale del recolector."""
    import resource
    from pyos.hal import emulated
    # El kernel arrancado se importa desde la imagen como `pyoskernel.*` (ImageImporter del
    # bootloader de la ESP), no como `pyos.kernel.*`: se parchea el módulo recién cargado con el
    # gancho de carga de la máquina emulada.
    seen = []

    def hook(module, cand, src, run):
        run()
        if module.__name__ == "pyoskernel.proc.accounting":
            module.USE_BLOCKS = False
            seen.append(module)

    monkeypatch.setattr(emulated.Machine, "kernel_loader_hook", staticmethod(hook), raising=False)
    img = _image()
    add_files(img, {"/bin/memhog.py": PROGS["/bin/memhog.py"]})
    base = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    t0 = time.monotonic()
    out = boot(img, ["memhog", "echo VIVO", "halt"], timeout=120)
    grown = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - base) >> 10
    assert seen and seen[-1].USE_BLOCKS is False, "el kernel arrancado no usó la señal del recolector"
    assert "supera su cuota de 64 MB" in out and "VIVO" in out
    assert time.monotonic() - t0 < 60
    assert grown < 200, "creció %d MB antes de detectarlo" % grown
