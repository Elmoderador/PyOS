"""Disciplina de línea de la TTY: la cola de líneas sin leer está acotada (entrada desde la
UART o el teclado que nadie lee no hace crecer la memoria del kernel)."""
import pytest

from pyos.kernel.drivers import tty as ttymod
from pyos.kernel.errors import KError
from pyos.kernel.proc.process import Block, Process


class _Screen(object):
    def __init__(self):
        self.out = bytearray()

    def write(self, data):
        self.out += data


class _K(object):
    def __init__(self):
        self.current = Process(5, None, "lector")
        self.signals = []

    def wake(self, p):
        pass

    def send_signal(self, p, sig):
        self.signals.append((p.pid, sig))

    def power_button(self):
        pass


def _tty():
    k = _K()
    scr = _Screen()
    return k, scr, ttymod.TTY(k, scr, None)


def test_lineas_canonicas_y_borrado():
    k, scr, t = _tty()
    t.feed(b"hol\x7fla\n")
    assert t.read(100) == b"hola\n"
    t.feed(b"abc\x15xy\n")
    assert t.read(1) == b"x" and t.read(100) == b"y\n"
    with pytest.raises(Block):
        t.read(10)
    k.current.pending_signals.append(2)
    with pytest.raises(KError):
        t.read(10)


def test_ctrl_d_y_ctrl_c():
    k, scr, t = _tty()
    t.feed(b"\x04")
    assert t.read(10) == b""
    t.feed(b"medio\x03")
    assert b"^C" in bytes(scr.out) and t.line == bytearray()


def test_cola_de_lineas_acotada():
    k, scr, t = _tty()
    t.feed(b"x\n" * (ttymod.MAX_COOKED + 500))
    assert len(t.cooked) == ttymod.MAX_COOKED
    assert t.dropped_lines == 500
    assert bytes(scr.out).count(b"\a") >= 500
    t.feed(b"\x04" * 10)                       # Ctrl+D tampoco hace crecer la cola
    assert len(t.cooked) == ttymod.MAX_COOKED
    # al leer, vuelve a aceptar líneas
    for _ in range(ttymod.MAX_COOKED):
        assert t.read(10).startswith(b"x")
    t.feed(b"nueva\n")
    assert t.read(100).endswith(b"nueva\n")


def test_linea_mas_larga_que_el_maximo_se_corta():
    k, scr, t = _tty()
    t.feed(b"a" * (ttymod.MAX_LINE + 100) + b"\n")
    assert len(t.read(10 ** 6)) == ttymod.MAX_LINE + 1
