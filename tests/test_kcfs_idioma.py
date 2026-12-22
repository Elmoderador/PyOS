"""5.0.0 (U3): la pantalla gráfica de pánico sale en el idioma del sistema; el texto técnico
(consola, UART, dmesg) sigue en inglés."""
import pytest

from pyos.boot import bootmsg
from pyos.hal.emulated import MemFramebuffer
from pyos.kernel import kcfs, kcfsmsg
from pyos.kernel.drivers import font8x19
from pyos.kernel.errors import KError
from tests.test_kcfs import K, screen
from tests.test_kcfs_pantalla import with_fb


def test_todos_los_idiomas_tienen_todos_los_textos():
    assert set(kcfsmsg.BASE) == set(bootmsg.BASE)          # los mismos idiomas que la BIOS
    for base, table in kcfsmsg.MSG.items():
        assert set(table) == set(kcfsmsg.KEYS), base
        assert table["prev"].count("%s") == 1, base
    for code in kcfsmsg.BASE:
        t = kcfsmsg.texts(code)
        assert set(t) == set(kcfsmsg.KEYS) and "%" not in t["prev"], code


def test_la_entrada_anterior_se_llama_igual_que_en_el_selector():
    for code in kcfsmsg.BASE:
        assert bootmsg.texts(code)["prev_title"] in kcfsmsg.texts(code)["prev"], code


def test_la_fuente_tiene_todas_las_letras():
    for code in kcfsmsg.BASE:
        for v in kcfsmsg.texts(code).values():
            assert all(ord(ch) in font8x19.GLYPHS for ch in v), (code, v)


def test_idioma_desconocido_o_ausente_es_ingles():
    assert kcfsmsg.texts("xx") == kcfsmsg.texts("en-US")
    assert kcfsmsg.texts(None) == kcfsmsg.texts("en-US")


def _drawn(monkeypatch, lang):
    seen = []
    from pyos.kernel.drivers import gfx
    orig = gfx.Painter.text
    monkeypatch.setattr(gfx.Painter, "text",
                        lambda self, x, y, s, *a, **kw: (seen.append(s), orig(self, x, y, s, *a, **kw))[1])
    k = with_fb(K(), MemFramebuffer(800, 600))
    if lang is not None:
        k.boot_lang = lang
    assert k.kcfs.panic(k, KError(5, "verity: bloque 3 no coincide")) == 2
    assert k.kcfs.secondary_count == 0
    return k, " ".join(seen)


@pytest.mark.parametrize("lang,marca", [("de", "Technische Details"), ("es-ES", "Detalles técnicos"),
                                        ("eu", "Xehetasun teknikoak"), (None, "Technical details")])
def test_la_pantalla_sale_en_el_idioma_del_sistema(monkeypatch, lang, marca):
    k, drawn = _drawn(monkeypatch, lang)
    assert marca in drawn
    t = screen(k)                                           # el texto técnico, siempre en inglés
    assert "*** KERNEL PANIC: EIO: verity: bloque 3 no coincide\n*** System halted." in t
    assert "*** KCFS: class almacenamiento" in t
