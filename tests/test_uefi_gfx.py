"""HAL UEFI, framebuffer (uefi_gfx.LinearFramebuffer) con un módulo edk2 simulado que se
comporta como un firmware con la PÁGINA 0 PROTEGIDA (detección de punteros nulos de edk2): tocar
las direcciones 0..4095 es un fallo de página que, en el firmware real, Python no puede capturar.

Regresión: hasta 2.0.0-dev la copia rápida de LOOK leía y escribía la página física 0 (truco
sobre el fallo de edk2.writemem); en un firmware así LOOK se habría quedado en negro."""
import sys
import types

import pytest


class PageFault(BaseException):
    """En el firmware real no hay excepción: la máquina se cuelga. BaseException para que ningún
    `except Exception` de la HAL pueda ocultarla."""


class FakeEdk2(object):
    def __init__(self, patched, writemem_ok=True):
        self.mem = {}
        self.next_page = 0x7000_0000
        if patched:
            self.PYOS_PATCH_LEVEL = 1
        self.writemem_ok = writemem_ok
        self.touched0 = False
        self.calls = {"writemem": 0, "writemem_dword": 0}

    def _chk(self, addr, n):
        if addr < 4096:
            self.touched0 = True
            raise PageFault("acceso a 0x%x (página 0 protegida)" % addr)

    def _addr(self, lo, hi):
        return (hi << 32) | lo

    def allocphysmem(self, size, maxaddr):
        a = self.next_page
        self.next_page += 4096
        return (a,)

    def writemem(self, lo, hi, data):
        a = self._addr(lo, hi)
        self._chk(a, len(data))
        self.calls["writemem"] += 1
        if not self.writemem_ok:            # el fallo original: copia desde la página 0
            self._chk(0, len(data))
        for i, b in enumerate(data):
            self.mem[a + i] = b

    def writemem_dword(self, lo, hi, v):
        a = self._addr(lo, hi)
        self._chk(a, 4)
        self.calls["writemem_dword"] += 1
        for i in range(4):
            self.mem[a + i] = (v >> (8 * i)) & 0xFF

    def readmem(self, lo, hi, n):
        a = self._addr(lo, hi)
        self._chk(a, n)
        return bytes(self.mem.get(a + i, 0) for i in range(n))

    def readmem_dword(self, lo, hi):
        b = self.readmem(lo, hi, 4)
        return int.from_bytes(b, "little")


@pytest.fixture
def gfxmod(monkeypatch):
    monkeypatch.setitem(sys.modules, "edk2", types.ModuleType("edk2"))
    sys.modules.pop("pyos.hal.uefi_gfx", None)
    from pyos.hal import uefi_gfx
    yield uefi_gfx
    sys.modules.pop("pyos.hal.uefi_gfx", None)


def _fb(mod, edk, w=64, h=8):
    fb = mod.LinearFramebuffer("prueba", 0x1_8000_0000, w, h, w * 4, edk=edk)   # por encima de 4 GiB
    fb.begin()
    return fb


def _px(edk, fb, x, y):
    a = fb.base + y * fb.pitch + 4 * x
    return int.from_bytes(bytes(edk.mem.get(a + i, 0) for i in range(4)), "little")


def test_parcheado_copia_rapida_sin_tocar_la_pagina_0(gfxmod):
    edk = FakeEdk2(patched=True)
    fb = _fb(gfxmod, edk)
    assert fb.fast and not edk.touched0
    fb.span(3, 2, 40, 0x123456)
    fb.pixels(0, 5, [0xAA0000, 0x00BB00, 0x0000CC])
    fb.end()
    assert _px(edk, fb, 3, 2) == 0x123456 and _px(edk, fb, 42, 2) == 0x123456
    assert _px(edk, fb, 43, 2) == 0 and _px(edk, fb, 2, 2) == 0
    assert [_px(edk, fb, i, 5) for i in range(3)] == [0xAA0000, 0x00BB00, 0x0000CC]
    assert edk.calls["writemem"] >= 2 and not edk.touched0


def test_sin_parche_camino_lento_y_nunca_writemem(gfxmod):
    edk = FakeEdk2(patched=False, writemem_ok=False)
    fb = _fb(gfxmod, edk)
    assert not fb.fast and "sin el parche" in fb.why_slow
    fb.span(0, 0, 10, 0xFFFFFF)
    fb.end()
    assert edk.calls["writemem"] == 0 and not edk.touched0
    assert _px(edk, fb, 9, 0) == 0xFFFFFF


def test_parche_declarado_pero_writemem_roto_se_detecta_sin_pagina_0(gfxmod):
    """Si un Python.efi dijera estar parcheado y no lo estuviera, la autoprueba lo vería. Aquí
    el fallo original lee la página 0: la autoprueba no debe llegar a provocarlo antes de
    comprobar en su propia página... y si lo provoca, el fallo de página no se oculta."""
    edk = FakeEdk2(patched=True, writemem_ok=False)
    with pytest.raises(PageFault):
        _fb(gfxmod, edk)


def test_el_codigo_no_contiene_el_truco_de_la_pagina_0():
    import pathlib
    src = (pathlib.Path(__file__).resolve().parent.parent / "pyos/hal/uefi_gfx.py").read_text("utf-8")
    code = src.split('"""', 2)[2]
    assert "readmem(0, 0" not in code and "writemem_dword(0, 0" not in code
    assert "writemem(4 *" not in code
