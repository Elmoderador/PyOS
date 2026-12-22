"""4.0.0: pantalla gráfica de pánico de KCFS (kernel/kcfs.py, _gfx_screen).

Va encima del texto de siempre: si no hay framebuffer, si la copia es la lenta (píxel a píxel)
o si el dibujo falla, se queda el texto y el pánico termina igual. Nunca escribe en disco."""
from pyos.hal.emulated import MemFramebuffer
from pyos.kernel import kcfs
from pyos.kernel.errors import KError, KernelPanic
from tests.test_kcfs import K, screen


def with_fb(k, fb, rows=25, cols=80):
    k.m.fb = fb
    k.m.framebuffer = lambda: fb
    con = k.m.console
    con.size = lambda: (cols, rows)
    con.cursor = None

    def goto(r, c):
        con.cursor = (r, c)
    con.goto = goto
    return k


def px(fb, x, y):
    o = y * fb.pitch + 4 * x
    return int.from_bytes(fb.buf[o:o + 4], "little") & 0xFFFFFF


def test_el_panico_pinta_la_pantalla_de_pyos_encima_del_texto():
    fb = MemFramebuffer(800, 600)
    k = with_fb(K(), fb)
    rc = k.kcfs.panic(k, KError(5, "verity: bloque 3 no coincide"))
    assert rc == 2 and k.kcfs.secondary_count == 0
    assert "*** KERNEL PANIC: EIO: verity: bloque 3 no coincide" in screen(k)   # el texto sigue
    assert px(fb, 0, 0) == kcfs.GFX_BG and px(fb, 799, 599) == kcfs.GFX_BG
    assert fb.calls > 1000                                          # hay letras, no solo fondo
    assert any(px(fb, x, y) == kcfs.GFX_INK for y in range(40, 120) for x in range(60, 400))
    assert any(px(fb, x, y) == kcfs.GFX_PANEL for y in range(250, 560) for x in range(60, 700))
    assert k.m.disk_writes == 0
    assert k.m.console.cursor == (25 - kcfs.RESERVE_ROWS, 0)        # para el «Pulsa una tecla»


def test_las_filas_de_abajo_quedan_libres_para_la_consola():
    for w, h in ((640, 480), (800, 600), (1024, 768)):
        fb = MemFramebuffer(w, h)
        k = with_fb(K(), fb)
        k.kcfs.panic(k, KernelPanic("x", "init"))
        bottom = h - kcfs.RESERVE_ROWS * 19
        for y in range(bottom, h, 3):
            assert all(px(fb, x, y) == kcfs.GFX_BG for x in range(0, w, 7)), (w, h, y)


def test_con_la_copia_lenta_no_se_dibuja_nada():
    fb = MemFramebuffer(640, 480)
    fb.fast = False
    k = with_fb(K(), fb)
    assert k.kcfs.panic(k, KernelPanic("x")) == 2
    assert fb.calls == 0 and k.kcfs.secondary_count == 0
    assert "*** KERNEL PANIC: x" in screen(k)


def test_si_el_dibujo_falla_queda_el_texto_y_un_fallo_secundario():
    fb = MemFramebuffer(640, 480)

    def roto(*a):
        raise RuntimeError("framebuffer roto")
    fb.span = roto
    k = with_fb(K(), fb)
    assert k.kcfs.panic(k, KernelPanic("x")) == 2
    assert "*** KERNEL PANIC: x" in screen(k)
    assert ("pantalla gráfica", "RuntimeError") in k.kcfs.secondary


def test_sin_framebuffer_no_pasa_nada():
    k = K()
    assert not hasattr(k.m, "framebuffer")
    assert k.kcfs.panic(k, KernelPanic("x")) == 2 and k.kcfs.secondary_count == 0


def test_sin_tiempo_se_corta_el_dibujo():
    fb = MemFramebuffer(640, 480)
    k = with_fb(K(), fb)
    t = [0.0]

    def reloj():
        t[0] += 10.0                                    # cada consulta: 10 s más tarde
        return t[0]
    k.m.clock = reloj
    assert k.kcfs.panic(k, KernelPanic("x")) == 2
    assert ("pantalla gráfica", "RuntimeError") in k.kcfs.secondary


def test_el_arranque_de_prueba_lo_dice_en_la_pantalla():
    fb = MemFramebuffer(640, 480)
    k = with_fb(K(trial=True), fb)
    assert k.kcfs.panic(k, KernelPanic("x", "almacenamiento")) == 1
    assert px(fb, 0, 0) == kcfs.GFX_BG


def test_textos_de_cada_clase():
    from pyos.kernel import kcfsmsg
    assert {k[2:] for k in kcfsmsg.KEYS if k.startswith("k_")} == set(kcfs.KINDS)
    assert kcfs._wrap("uno dos tres cuatro", 8) == ["uno dos", "tres", "cuatro"]
    assert all(len(x) <= 5 for x in kcfs._wrap("palabralarguísima y más", 5))
