"""Decodificador de scancodes PS/2 (set 1) del driver de teclado."""
import pytest

from pyos.kernel.drivers.ps2kbd import PS2Keyboard


class _HW(object):
    def __init__(self):
        self.queue = []

    def read_scancode(self):
        return self.queue.pop(0) if self.queue else None


def make(layout="es"):
    out, cad = [], []
    hw = _HW()
    k = PS2Keyboard(hw, out.append, lambda: cad.append(1), layout=layout)

    def feed(*codes):
        del out[:]
        hw.queue.extend(codes)
        k.interrupt()
        return b"".join(out)
    return k, feed, cad


def tap(code):
    return (code, code | 0x80)


SHIFT, SHIFT_UP = 0x2A, 0xAA
CTRL, CTRL_UP = 0x1D, 0x9D
ALT, ALT_UP = 0x38, 0xB8


def test_letras_mayus_y_bloq_mayus():
    k, feed, _ = make()
    assert feed(*tap(0x1E)) == b"a"
    assert feed(SHIFT, *tap(0x1E), SHIFT_UP) == b"A"
    feed(*tap(0x3A))
    assert feed(*tap(0x1E)) == b"A"
    assert feed(SHIFT, *tap(0x1E), SHIFT_UP) == b"a"
    assert k.scancodes > 0


def test_bloq_mayus_afecta_a_enye_y_ce_cedilla():
    k, feed, _ = make("es")
    assert feed(*tap(0x27)) == "ñ".encode()
    feed(*tap(0x3A))
    assert feed(*tap(0x27)) == "Ñ".encode()
    assert feed(*tap(0x2B)) == "Ç".encode()
    assert feed(SHIFT, *tap(0x27), SHIFT_UP) == "ñ".encode()
    # no afecta a símbolos: Bloq Mayús + 1 sigue siendo "1"
    assert feed(*tap(0x02)) == b"1"


def test_ctrl_letra_y_ctrl_corchete():
    k, feed, _ = make("es")
    assert feed(CTRL, *tap(0x2E), CTRL_UP) == b"\x03"
    assert feed(CTRL, *tap(0x1B), CTRL_UP) == b"\x1d"


def test_alt_meta_y_altgr():
    k, feed, _ = make("es")
    assert feed(ALT, *tap(0x20), ALT_UP) == b"\x1bd"
    assert feed(ALT, *tap(0x0F), ALT_UP) == b"\x1b\t"
    assert feed(0xE0, ALT, *tap(0x03), 0xE0, ALT_UP) == b"@"
    assert feed(0xE0, ALT, *tap(0x1A), 0xE0, ALT_UP) == b"["


def test_teclas_muertas():
    k, feed, _ = make("es")
    assert feed(*tap(0x28), *tap(0x12)) == "é".encode()
    assert feed(SHIFT, *tap(0x28), SHIFT_UP, *tap(0x16)) == "ü".encode()
    assert feed(*tap(0x28), *tap(0x39)) == "´".encode()
    assert feed(*tap(0x28), *tap(0x2D)) == "´x".encode()
    assert feed(*tap(0x28), *tap(0x28)) == "´".encode()
    assert k.dead is None


def test_flechas_funciones_y_ctrl_alt_supr():
    k, feed, cad = make()
    assert feed(0xE0, 0x48, 0xE0, 0xC8) == b"\x1b[A"
    assert feed(*tap(0x3B)) == b"\x1bOP"
    feed(CTRL, ALT, 0xE0, 0x53)
    assert cad == [1]
    feed(0xE0, 0xD3, ALT_UP, CTRL_UP)
    feed(CTRL, ALT, 0x53)           # Supr del bloque numérico
    assert cad == [1, 1]


def test_mayus_falso_e0_no_suelta_mayus_real():
    """Con Mayús pulsado, el teclado envía E0 AA ... E0 2A alrededor de las
    flechas; eso no debe cambiar el estado real de Mayús."""
    k, feed, _ = make()
    feed(SHIFT)
    assert feed(0xE0, 0xAA, 0xE0, 0x48, 0xE0, 0xC8, 0xE0, 0x2A) == b"\x1b[A"
    assert k.shift
    assert feed(*tap(0x1E)) == b"A"
    # Bloq Num activo: E0 2A ... E0 AA tampoco debe dejar Mayús pegado
    feed(SHIFT_UP)
    feed(0xE0, 0x2A, 0xE0, 0x48, 0xE0, 0xC8, 0xE0, 0xAA)
    assert not k.shift
    assert feed(*tap(0x1E)) == b"a"


def test_pausa_no_activa_ctrl():
    k, feed, _ = make()
    assert feed(0xE1, 0x1D, 0x45, 0xE1, 0x9D, 0xC5) == b""
    assert not k.ctrl and k.numlock
    assert feed(*tap(0x2E)) == b"c"


def test_bloque_numerico_y_bloq_num():
    k, feed, _ = make()
    assert k.numlock
    assert feed(*tap(0x47), *tap(0x4C), *tap(0x52), *tap(0x53)) == b"750."
    assert feed(*tap(0x37), *tap(0x4A), *tap(0x4E)) == b"*-+"
    assert feed(0xE0, 0x35, 0xE0, 0xB5, 0xE0, 0x1C, 0xE0, 0x9C) == b"/\r"
    # Mayús con Bloq Num activo -> navegación
    assert feed(SHIFT, *tap(0x48), SHIFT_UP) == b"\x1b[A"
    feed(*tap(0x45))
    assert not k.numlock
    assert feed(*tap(0x48), *tap(0x49), *tap(0x53), *tap(0x4C)) == b"\x1b[A\x1b[5~\x1b[3~"
    # Ctrl+Alt+Supr del bloque numérico sigue funcionando sin Bloq Num
    k2, feed2, cad = make()
    feed2(*tap(0x45))
    feed2(CTRL, ALT, 0x53)
    assert cad == [1]


def test_distribucion_us_y_cambio():
    k, feed, _ = make("us")
    assert feed(SHIFT, *tap(0x03), SHIFT_UP) == b"@"
    assert feed(*tap(0x28)) == b"'"
    k.set_layout("es")
    assert feed(*tap(0x28), *tap(0x1E)) == "á".encode()
    with pytest.raises(ValueError):
        k.set_layout("xx")
    assert make("zz")[0].layout_name == "es"


def test_open_directo_denegado():
    from pyos.kernel.errors import KError
    k, _, _ = make()
    with pytest.raises(KError):
        k.open(0)


def test_basura_aleatoria_no_rompe_el_estado():
    import random
    rnd = random.Random(7)
    k, feed, _ = make()
    for _ in range(20):
        out = feed(*[rnd.randrange(256) for _ in range(200)])
        assert isinstance(out, bytes)
    # tras soltar todos los modificadores vuelve a un estado usable
    feed(SHIFT_UP, CTRL_UP, ALT_UP, 0xE0, ALT_UP, 0x36 | 0x80)
    if k.caps:
        feed(*tap(0x3A))
    k.dead = None
    assert feed(*tap(0x1E)) == b"a"
