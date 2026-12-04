"""3.1.0: los 101 fondos incluidos de LOOK (pyos/packages/look/lib/look/fondos.py).

Se comprueba que todos se dibujan a cualquier tamaño, que la PVM da exactamente los mismos bytes
que CPython, y que ninguno se pasa del presupuesto de instrucciones de la PVM (en QEMU sin
aceleración la PVM hace unas 30.000 instrucciones por segundo: un fondo caro se notaría)."""
from pathlib import Path

import pytest

from pyos.kernel.cpu.compiler import compile_source
from pyos.kernel.cpu.vm import PVM, Frame, R_EXIT, SyscallGate
from pyos.kernel.proc.loader import build_builtins

SRC = (Path(__file__).resolve().parent.parent / "pyos" / "packages" / "look" / "lib" / "look"
       / "fondos.py").read_text("utf-8")
PRE = "def tr(s):\n    return s\nclass Window:\n    pass\n"
PRESUPUESTO = 160_000          # instrucciones de la PVM por fondo a 256x184 (1024x768 / 4)


@pytest.fixture(scope="module")
def F():
    ns = {"tr": lambda s: s, "Window": object}
    exec(compile(SRC, "fondos.py", "exec"), ns)
    return ns


def pvm(src, slice_=1000):
    vm = PVM(build_builtins(), SyscallGate(1))
    g = {}
    vm.frames.append(Frame(compile_source(PRE + SRC + "\n" + src, "<fondos>"), g))
    n = 0
    while vm.run(slice_)[0] != R_EXIT:
        n += 1
        assert n < 10_000, "no termina"
    return g, (n + 1) * slice_


def px_at(w, px, x, y):
    o = (y * w + x) * 3
    return px[o] << 16 | px[o + 1] << 8 | px[o + 2]


def test_son_101_con_nombre_unico(F):
    nombres = [n for n, capas in F["FONDOS"]]
    assert len(nombres) == 101 and len(set(nombres)) == 101
    assert nombres[99] == "Orgullo LGTBIQ+ y trans" and nombres[100] == "Orgullo femboy"
    assert all(capas for n, capas in F["FONDOS"])


@pytest.mark.parametrize("size", [(1, 1), (7, 3), (48, 27), (256, 184), (480, 262), (200, 300)])
def test_todos_se_dibujan_a_cualquier_tamano(F, size):
    w, h = size
    for n in range(1, 102):
        rw, rh, px = F["fondo_render"](n, w, h)
        assert (rw, rh) == (w, h) and len(px) == w * h * 3, n


def test_es_determinista(F):
    for n in (19, 28, 52, 100):
        assert F["fondo_render"](n, 256, 184) == F["fondo_render"](n, 256, 184)


def test_valor_del_ajuste(F):
    f = F["fondo_de_ajuste"]
    assert f("fondo:1") == 1 and f("fondo:101") == 101
    for v in ("fondo:0", "fondo:102", "fondo:", "fondo:x", "fondo:-3", "", "/usr/share/images/paisaje.bmp"):
        assert f(v) == 0, v


def test_bandera_femboy(F):
    w, h, px = F["fondo_render"](101, 256, 182)
    franjas = [px_at(w, px, 128, h * (2 * i + 1) // 14) for i in range(7)]
    assert franjas == [0xD260A5, 0xE4AFCD, 0xFEFEFE, 0x57CEF8, 0xFEFEFE, 0xE4AFCD, 0xD260A5]


def test_orgullo_arcoiris_y_corazon_trans(F):
    w, h, px = F["fondo_render"](100, 256, 184)
    assert px_at(w, px, 0, 0) == 0xE40303 and px_at(w, px, w - 1, h - 1) == 0x750787
    centro = {px_at(w, px, w // 2, y) for y in range(h // 4, h * 3 // 4)}
    assert {0x5BCEFA, 0xF5A9B8, 0xFFFFFF} <= centro
    # simétrico respecto a la columna central cx = w // 2: el corazón está centrado
    cx = w // 2
    for y in range(0, h, 3):
        for x in range(1, cx):
            assert px_at(w, px, x, y) == px_at(w, px, 2 * cx - x, y), (x, y)


def test_la_pvm_dibuja_lo_mismo_que_cpython(F):
    g, _ = pvm("R = [bytes(fondo_render(n, 48, 27)[2]) for n in range(1, 102)]")
    for n in range(1, 102):
        assert g["R"][n - 1] == bytes(F["fondo_render"](n, 48, 27)[2]), n


def test_ninguno_se_pasa_del_presupuesto_de_la_pvm():
    _, base = pvm("")
    caros = []
    for n in range(1, 102):
        _, coste = pvm("R = fondo_render(%d, 256, 184)" % n)
        if coste - base > PRESUPUESTO:
            caros.append((n, coste - base))
    assert not caros, caros
