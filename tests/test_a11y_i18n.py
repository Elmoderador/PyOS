"""PyOS 2.0: idiomas (tr/trn y catálogos) y accesibilidad (teclado, escala de la pantalla)."""
import json
from pathlib import Path

import pytest

from pyos.kernel.drivers import gfx as gfxmod
from pyos.kernel.drivers.ps2kbd import LAYOUTS, PS2Keyboard
from pyos.tools import i18n
from tests.pvm_check import run_pvm
from tests.test_ps2kbd import ALT, ALT_UP, CTRL, CTRL_UP, SHIFT, SHIFT_UP, _HW, tap

LIBPY = (Path(__file__).resolve().parent.parent / "pyos" / "userland" / "lib" / "libpy.py").read_text("utf-8")
LOOK_DIR = Path(__file__).resolve().parent.parent / "pyos" / "packages" / "look" / "lib" / "look"


# ------------------------------------------------------------------ teclado
def make(layout="es", clock=None):
    out = []
    hw = _HW()
    k = PS2Keyboard(hw, out.append, lambda: out.append(b"<CAD>"), layout=layout)
    t = [0.0]
    k.clock = clock or (lambda: t[0])

    def feed(*codes):
        del out[:]
        hw.queue.extend(codes)
        k.interrupt()
        return b"".join(out)
    return k, feed, t


def test_alt_y_numero_sirve_para_los_escritorios_de_look():
    for lay in ("es", "us", "fr", "de"):
        k, feed, _ = make(lay)
        assert feed(ALT, *tap(0x03), ALT_UP) == b"\x1b2", lay      # Alt+2 en cualquier distribución


def test_mayus_tab_es_backtab():
    k, feed, _ = make()
    assert feed(*tap(0x0F)) == b"\t"
    assert feed(SHIFT, *tap(0x0F), SHIFT_UP) == b"\x1b[Z"


def test_teclas_fijas():
    k, feed, _ = make()
    k.set_options({"fijas": True})
    assert feed(CTRL, CTRL_UP) == b""                  # Ctrl sola: se engancha
    assert k.options()["enganchadas"] == ["ctrl"]
    assert feed(*tap(0x2E)) == b"\x03"                  # ...y la siguiente tecla es Ctrl+C
    assert feed(*tap(0x2E)) == b"c"                     # solo una vez
    feed(SHIFT, SHIFT_UP)
    assert feed(*tap(0x1E)) == b"A"
    feed(SHIFT, SHIFT_UP)
    feed(SHIFT, SHIFT_UP)                               # dos veces: se suelta
    assert feed(*tap(0x1E)) == b"a"
    # mantener el modificador como siempre sigue funcionando
    assert feed(CTRL, *tap(0x2E), CTRL_UP) == b"\x03"
    k.set_options({"fijas": False})
    feed(CTRL, CTRL_UP)
    assert feed(*tap(0x2E)) == b"c"


def test_teclado_lento_repeticion_y_rebote():
    k, feed, t = make()
    k.set_options({"lento": True})
    assert feed(0x1E) == b"a"                           # pulsación
    t[0] = 0.3
    assert feed(0x1E) == b""                            # autorrepetición demasiado pronto
    t[0] = 1.05
    assert feed(0x1E) == b"a"                           # pasado el retardo, repite
    t[0] = 1.2
    assert feed(0x1E) == b""                            # pero despacio
    t[0] = 1.6
    assert feed(0x1E) == b"a"
    assert feed(0x9E) == b""                            # suelta
    t[0] = 1.7
    assert feed(*tap(0x1E)) == b""                      # pulsación doble sin querer: fuera
    t[0] = 2.5
    assert feed(*tap(0x1E)) == b"a"


@pytest.mark.parametrize("lay,codes,want", [
    ("de", tap(0x15), b"z"), ("de", tap(0x2C), b"y"), ("de", tap(0x27), "ö".encode()),
    ("fr", tap(0x10), b"a"), ("fr", tap(0x1E), b"q"), ("fr", tap(0x27), b"m"), ("fr", tap(0x32), b","),
    ("fr", tap(0x03), "é".encode()), ("gb", (SHIFT, *tap(0x04), SHIFT_UP), "£".encode()),
    ("it", tap(0x27), "ò".encode()), ("latam", tap(0x0D), "¿".encode()),
    ("br", tap(0x27), "ç".encode()), ("pt", tap(0x0D), "«".encode()),
])
def test_distribuciones(lay, codes, want):
    k, feed, _ = make(lay)
    assert feed(*codes) == want


def test_teclas_muertas_nuevas():
    k, feed, _ = make("pt")
    assert feed(*tap(0x2B), *tap(0x1E)) == "ã".encode()           # ~ + a
    k, feed, _ = make("de")
    assert feed(0xE0, ALT, *tap(0x10), 0xE0, ALT_UP) == b"@"        # AltGr+Q


def test_todas_las_distribuciones_tienen_tabla_valida():
    for name, lay in LAYOUTS.items():
        for code, v in lay.items():
            if isinstance(code, str):
                continue
            assert len(v) == 3, (name, hex(code))


# ------------------------------------------------------------------ pantalla escalada
class FB(object):
    desc = "framebuffer en memoria"

    def __init__(self, w=1280, h=800):
        self.width, self.height = w, h
        self.px = {}
        self.calls = 0

    def begin(self):
        pass

    def end(self):
        pass

    def span(self, x, y, n, c):
        for i in range(n):
            self.px[(x + i, y)] = c

    def spans(self, items, c):
        for x, y, n in items:
            self.span(x, y, n, c)

    def pixels(self, x, y, cs):
        for i, c in enumerate(cs):
            self.px[(x + i, y)] = c

    def read(self, x, y, n):
        return [self.px.get((x + i, y), 0) for i in range(n)]


def gfx_with(fb):
    g = gfxmod.Gfx.__new__(gfxmod.Gfx)
    gfxmod.Gfx.__init__(g, None, None)
    g.fb = fb
    g.p = gfxmod.Painter(fb)
    g.owner = 1
    g.cursor_on = False
    return g


def test_escala_150_y_200_lleva_las_coordenadas_a_la_pantalla():
    fb = FB()
    g = gfx_with(fb)
    g.configure({"zoom": "1.5"})
    fb.px.clear()
    info = g.info()
    assert (info["width"], info["height"]) == (853, 533) and info["physical"] == (1280, 800)
    assert info["zooms"] == ["1", "1.5"]                 # 200 %: 640x400, LOOK no cabe
    g._draw_zoom([("rect", 10, 10, 20, 20, 0xFF0000)])
    assert fb.px.get((15, 15)) == 0xFF0000 and fb.px.get((44, 44)) == 0xFF0000
    assert (45, 45) not in fb.px
    with pytest.raises(Exception):
        g.configure({"zoom": "2"})                       # por debajo del mínimo (800x500)


def test_texto_ampliado_usa_la_fuente_grande():
    fb = FB(1920, 1200)
    g = gfx_with(fb)
    g.configure({"zoom": "2"})
    fb.px.clear()
    g._draw_zoom([("text", 0, 0, "H", 0xFFFFFF)])
    xs = [x for (x, y) in fb.px]
    ys = [y for (x, y) in fb.px]
    assert max(xs) < 16 and max(ys) < 38 and max(ys) - min(ys) > 15   # glifo de 16x32, nítido
    fb2 = FB()
    g2 = gfx_with(fb2)
    g2.p.text(0, 0, "AB", 0xFFFFFF, None, 4)            # espaciado amplio: 4 px entre letras
    assert max(x for (x, y) in fb2.px) >= 12


def test_cursor_grande():
    fb = FB()
    g = gfx_with(fb)
    g.cursor_on = True
    g.configure({"cursor": 3})
    assert (g.cur_w, g.cur_h) == (36, 57)


# ------------------------------------------------------------------ idiomas
TR_PROG = '''
I18N["ready"] = True
I18N["lang"] = "%s"
I18N["cat"] = {"Hola": "Hello", "dos\\\\nlíneas": "two\\\\nlines"}
I18N["easy"] = %s
out = [tr("Hola"), tr("Adiós"), tr("dos\\nlíneas"), trn(0, "%%d fichero", "%%d ficheros") %% 0,
       trn(1, "%%d fichero", "%%d ficheros") %% 1, i18n_date(2026, 12, 25)]
'''


def test_tr_trn_y_fecha():
    out = eval(run_pvm(LIBPY + TR_PROG % ("en-US", "{}"))[0])
    assert out == ["Hello", "Adiós", "two\nlines", "0 ficheros", "1 fichero", "12/25/2026"]
    out = eval(run_pvm(LIBPY + TR_PROG % ("fr", "{}"))[0])
    assert out[3] == "0 fichero" and out[5] == "25/12/2026"    # en francés el 0 va en singular
    out = eval(run_pvm(LIBPY + TR_PROG % ("de", '{"Hola": "Hallo, ganz einfach"}'))[0])
    assert out[0] == "Hallo, ganz einfach" and out[5] == "25.12.2026"   # lectura fácil primero


def test_idiomas_declarados():
    ns = {"syscall": None}
    exec(compile(LIBPY, "libpy", "exec"), ns)
    langs = ns["I18N_LANGS"]
    assert set(langs) == set(ns["I18N_ORDER"]) and len(langs) == 14
    for code, (name, chain, plural, fmt) in langs.items():
        for c in chain:
            assert c in i18n.CATALOGS, (code, c)


def test_extraccion_y_formato_de_catalogo(tmp_path, monkeypatch):
    doms = i18n.extract_all()
    assert "Ajustes" in doms["look"] and "Idioma: %s (%s)" in doms["sistema"]
    src = tmp_path / "locale"
    (src / "de").mkdir(parents=True)
    (src / "de" / "look.json").write_text(json.dumps({"Ajustes": "Einstellungen",
                                                      "no existe": "x"}), "utf-8")
    monkeypatch.setattr(i18n, "LOCALE_SRC", src)
    cat = i18n.build_cat("de", "look", set(doms["look"])).decode("utf-8").split("\n")
    assert cat[0].startswith("#PYOS-CAT") and cat[1:3] == ["Ajustes", "Einstellungen"]
    assert "no existe" not in cat                    # lo que ya no está en el código no se copia


def test_los_catalogos_estan_bien():
    """Marcadores %s/%d iguales, sin caracteres que la fuente no tenga, sin sobrantes."""
    assert i18n.check() == []


def test_los_textos_envueltos_no_cambian_el_programa():
    """tr() no puede quedar envolviendo algo que no es un texto literal."""
    import ast
    for p in i18n.source_files():
        for n in ast.walk(ast.parse(p.read_text("utf-8"))):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "tr":
                assert len(n.args) == 1, "%s:%d" % (p, n.lineno)


def test_no_se_traducen_protocolos_ni_campos_de_proc():
    """HTTP, cabeceras y nombres de campo de /proc son datos: traducirlos rompería el programa."""
    import ast
    for p in i18n.source_files():
        for n in ast.walk(ast.parse(p.read_text("utf-8"))):
            if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Name)):
                continue
            if n.func.id == "tr" and isinstance(n.args[0], ast.Constant):
                v = n.args[0].value
                assert not v.startswith(("GET ", "HTTP/1", "text/", "application/")), "%s:%d" % (p, n.lineno)
            if n.func.id in ("field", "proc_field") and len(n.args) > 1:
                a = n.args[1]
                assert not (isinstance(a, ast.Call) and getattr(a.func, "id", "") == "tr"), "%s:%d" % (p, n.lineno)


# ------------------------------------------------------------------ doble búfer (parpadeo)
class RecFB(FB):
    """Pantalla que apunta cada escritura: sirve para ver si sale algo a medias."""

    def __init__(self, w=320, h=240):
        FB.__init__(self, w, h)
        self.writes = []

    def blit(self, x, y, data):
        for i in range(0, len(data), 4):
            c = data[i] | (data[i + 1] << 8) | (data[i + 2] << 16)
            self.px[(x + i // 4, y)] = c
            self.writes.append((x + i // 4, y, c))


def gfx_db(fb):
    g = gfx_with(fb)
    g.sh = gfxmod.Shadow(fb.width, fb.height)
    g.p = gfxmod.Painter(g.sh)

    class P(object):
        pid = 1
    return g, P()


def test_un_fotograma_sale_entero_y_cada_pixel_una_sola_vez():
    fb = RecFB()
    g, p = gfx_db(fb)
    # lo que hace LOOK al redibujar una ventana: fondo, cuerpo encima y texto encima
    g.draw(p, [("clip", 0, 0, 320, 240), ("rect", 0, 0, 320, 240, 0x101010),
               ("rect", 20, 20, 100, 60, 0xEEEEEE), ("text", 24, 24, "Hola", 0x000000),
               ("noclip",)])
    assert fb.px[(5, 5)] == 0x101010 and fb.px[(60, 70)] == 0xEEEEEE
    seen = {}
    for x, y, c in fb.writes:
        seen[(x, y)] = seen.get((x, y), 0) + 1
    assert max(seen.values()) == 1          # nada se pinta y luego se tapa: no hay parpadeo
    assert all(c != 0x101010 for x, y, c in fb.writes if 20 <= x < 120 and 20 <= y < 80)
    fb.writes.clear()
    g.draw(p, [("clip", 20, 20, 100, 60), ("rect", 20, 20, 100, 60, 0xEEEEEE), ("noclip",)])
    assert fb.writes and all(20 <= x < 120 and 20 <= y < 80 for x, y, c in fb.writes)


def test_el_cursor_va_encima_y_al_moverse_deja_lo_de_debajo():
    fb = RecFB()
    g, p = gfx_db(fb)
    g.cursor_on = True
    g.mx, g.my = 50, 50
    g.draw(p, [("rect", 0, 0, 320, 240, 0x336699)])
    assert fb.px[(50, 50)] == 0x000000 and fb.px[(51, 52)] == 0xFFFFFF     # flecha
    g.draw(p, [("clip", 40, 40, 40, 40), ("rect", 40, 40, 40, 40, 0x00FF00), ("noclip",)])
    assert fb.px[(50, 50)] == 0x000000 and fb.px[(70, 70)] == 0x00FF00     # sigue encima
    fb.writes.clear()
    g.mx, g.my = 150, 150
    g._cursor_move()
    assert fb.px[(50, 50)] == 0x00FF00 and fb.px[(51, 52)] == 0x00FF00     # restaurado
    assert fb.px[(150, 150)] == 0x000000
    assert all(c in (0x00FF00, 0x336699, 0x000000, 0xFFFFFF) for x, y, c in fb.writes)


def test_filas_enteras_en_una_copia_con_el_cursor_compuesto():
    from pyos.hal.emulated import MemFramebuffer
    fb = MemFramebuffer(200, 120)
    g, p = gfx_db(fb)
    g.cursor_on = True
    g.mx, g.my = 10, 10
    g._cursor_show()
    fb.calls = 0
    g.draw(p, [("rect", 0, 0, 200, 120, 0x224466)])
    assert fb.pixel(10, 10) == 0x000000 and fb.pixel(11, 12) == 0xFFFFFF    # cursor encima
    assert fb.pixel(100, 100) == 0x224466 and fb.pixel(30, 10) == 0x224466
    assert fb.calls == 200 * 120             # una sola copia: todos los píxeles, una vez


def test_catalogo_formato_2_con_lista_compartida(tmp_path, monkeypatch):
    """Los textos originales van una vez (.ids); cada idioma solo sus traducciones, en orden."""
    src = tmp_path / "locale"
    (src / "de").mkdir(parents=True)
    (src / "de" / "look.json").write_text(json.dumps({"Ajustes": "Einstellungen",
                                                      "a\nb": "c\nd"}), "utf-8")
    monkeypatch.setattr(i18n, "LOCALE_SRC", src)
    msgids = {"Ajustes", "a\nb", "Sin traducir"}
    files = {"/usr/share/locale/look.ids": i18n.build_ids("look", msgids),
             "/usr/share/locale/de/look.cat": i18n.build_cat2("de", "look", msgids)}
    ns = {"syscall": None}
    exec(compile(LIBPY, "libpy", "exec"), ns)

    def read_file(path):
        if path not in files:
            raise OSError(2, path)
        return files[path]
    ns["read_file"] = read_file
    ns["i18n_init"](["look"], lang="de", facil=False)
    tr = ns["tr"]
    assert tr("Ajustes") == "Einstellungen" and tr("a\nb") == "c\nd" and tr("Sin traducir") == "Sin traducir"
    # una lista compartida distinta (otra versión): el catálogo se ignora, no se desplaza
    files["/usr/share/locale/look.ids"] = i18n.build_ids("look", msgids | {"Nuevo"})
    ns["I18N"]["ids"] = {}
    ns["i18n_init"](["look"], lang="de", facil=False)
    assert tr("Ajustes") == "Ajustes"


def test_las_imagenes_llevan_formato_2_y_ocupan_menos():
    f = i18n.image_files()
    assert "/usr/share/locale/look.ids" in f and "/usr/share/locale/sistema.ids" in f
    assert f["/usr/share/locale/de/look.cat"].startswith(b"#PYOS-CAT 2 de look ")
    assert f["/usr/share/locale/en-GB/look.cat"].startswith(b"#PYOS-CAT 1")     # variante: claves
    # 4.0.0: 360 KiB -> 460 KiB. Los ~190 textos nuevos de la 4.0 (Control Center, cortafuegos,
    # paquetes de terceros) suben los catálogos; con los 8 idiomas traducidos se estiman ~430 KiB
    # 5.0.0: 460 KiB -> 520 KiB. Bloque UX (pantallas de inicio de sesión en 8 idiomas) y bloques
    # B–E (~95 textos más: perfiles, atajos, iconos, panel de apps): medido 493 KiB.
    assert sum(len(v) for v in f.values()) < 520 * 1024


def test_nombres_largos_de_iconos_en_dos_lineas():
    src = (LOOK_DIR / "core.py").read_text("utf-8")
    ns = {"FW": 8, "tr": lambda s: s}
    exec(src[src.index("def clip_text"):src.index("def fmt_size")], ns)
    f = ns["icon_label_lines"]
    assert f("Archivos", 84) == ["Archivos"]
    assert f("Mise à jour", 84) == ["Mise à", "jour"]
    assert f("Aplikazioak", 84) == ["Aplikazio-", "ak"]
    for label in ("Einstellungen", "Configurações do sistema e mais coisas", "Arakatzailea"):
        lines = f(label, 84)
        assert 1 <= len(lines) <= 2 and all(len(l) * 8 <= 84 for l in lines)
    assert ns["latched_label"]("mayus") == "Mayús" and ns["latched_label"]("ctrl") == "Ctrl"
