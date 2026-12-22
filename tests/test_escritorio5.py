"""5.0.0, Bloque C: teclas con modificador en el driver PS/2 (D5-5), encajar ventanas con
Super+flechas y en cuartos, recordar el sitio de cada ventana, pantalla de atajos (CC) y el panel
con todas las apps (Alt+A)."""
import os
import time

from pyos.kernel.drivers.ps2kbd import PS2Keyboard
from tests.test_look import ICON, LookSession, W, H, TASK_Y, exit_look, image, save  # noqa: F401

CORE = open(os.path.join(os.path.dirname(__file__), "..", "pyos", "packages", "look", "lib", "look", "core.py"),
            encoding="utf-8").read()


class HW:
    def __init__(self):
        self.q = []

    def read_scancode(self):
        return self.q.pop(0) if self.q else None


def kbd(mods):
    out = []
    hw = HW()
    k = PS2Keyboard(hw, out.append, lambda: out.append(b"CAD"))
    k.mods = mods

    def press(*codes):
        hw.q.extend(codes)
        k.interrupt()
        got = b"".join(out)
        del out[:]
        return got
    return press


def test_driver_ps2_modificadores_solo_con_pantalla_grafica():
    p = kbd(False)                                   # consola de texto: lo de siempre
    assert p(0x1D, 0xE0, 0x4B, 0xE0, 0xCB, 0x9D) == b"\x1b[D"          # Ctrl+←
    assert p(0xE0, 0x5B) == b"\x1b[29~" and p(0xE0, 0xDB) == b""      # Super: al pulsarla
    p = kbd(True)                                    # LOOK (gfx): con modificador
    assert p(0x1D, 0xE0, 0x4B, 0xE0, 0xCB, 0x9D) == b"\x1b[1;5D"       # Ctrl+←
    assert p(0x2A, 0xE0, 0x48, 0xE0, 0xC8, 0xAA) == b"\x1b[1;2A"       # Mayús+↑
    assert p(0x38, 0x1D, 0xE0, 0x49, 0xE0, 0xC9, 0x9D, 0xB8) == b"\x1b[5;7~"   # Ctrl+Alt+RePág
    assert p(0xE0, 0x4D, 0xE0, 0xCD) == b"\x1b[C"                      # sin modificador: igual
    assert p(0xE0, 0x5B, 0xE0, 0x4B, 0xE0, 0xCB, 0xE0, 0xDB) == b"\x1b[1;9D"   # Super+←: sin menú
    assert p(0xE0, 0x5B, 0xE0, 0x5B) == b""                           # mantenida: aún nada
    assert p(0xE0, 0xDB) == b"\x1b[29~"                               # Super sola: menú al soltarla
    assert p(0x1D, 0x38, 0xE0, 0x53) == b"CAD"                        # Ctrl+Alt+Supr, como siempre


def test_look_entiende_las_secuencias_con_modificador():
    g = {}
    exec(CORE[CORE.index("SEQS = {"):CORE.index("def update_note")], g)
    assert g["seq_name"]("[1;5C") == "ctrl-right" and g["seq_name"]("[1;9D") == "super-left"
    assert g["seq_name"]("[5;7~") == "ctrl-alt-pgup" and g["seq_name"]("[A") == "up"
    assert g["seq_name"]("[1;99A") == "?"
    # las ventanas que no las piden reciben la flecha sola (como antes de la 5.0.0)
    assert g["plain_key"]("ctrl-shift-left") == "left" and g["plain_key"]("alt-tab") == "alt-tab"
    assert g["plain_key"]("shift-tab") == "shift-tab" and g["plain_key"]("alt-x") == "alt-x"


def px(frame, x, y):
    return frame[(y * W + x) * 4 + 2] << 16 | frame[(y * W + x) * 4 + 1] << 8 | frame[(y * W + x) * 4]


def test_encajar_panel_de_apps_atajos_y_sitio_recordado(image):
    S = LookSession(image)

    def script(s):
        s.click(*ICON(0), double=True)                  # Terminal
        time.sleep(0.8)
        s.keys(b"\x1b[1;9D", 0.8)                       # Super+←: mitad izquierda
        s.shot("c5_izquierda")
        s.keys(b"\x1b[1;9A", 0.8)                       # Super+↑: cuarto de arriba a la izquierda
        s.shot("c5_cuarto")
        s.keys(b"\x1b[1;9C", 0.8)                       # Super+→: cuarto de arriba a la derecha
        s.shot("c5_cuarto_der")
        s.keys(b"\x1bw", 0.6)                           # cierra la terminal
        s.keys(b"\x1ba", 1.5)                           # Alt+A: todas las apps
        s.shot("c5_panel")
        s.keys(b"calcu", 0.8)                           # filtra
        s.shot("c5_panel_filtro")
        s.keys(b"\r", 1.2)                              # abre la Calculadora (y se cierra el panel)
        s.shot("c5_calculadora")
        s.keys(b"\x1bw", 0.6)
        s.keys(b"\x1bc", 2.0)                           # CC -> Atajos de teclado
        for _ in range(7):
            s.keys(b"\x1b[B", 0.3)
        s.keys(b"\r\t\r", 0.6)                          # cuerpo, Tab: «Cambiar...», Intro
        s.keys(b"\x1b[20~", 0.6)                        # F9: el atajo nuevo de «Abrir el menú»
        s.shot("c5_atajos")
        s.keys(b"\x1bw", 0.6)
        exit_look(s)
    S.after = ["cat /root/.look.conf", "cat /root/.look.log", "halt"]
    t = S.run(script)
    assert not S.errors, S.errors
    for n in S.shots:
        save(S, n)
    tail = t.split("PyOS LOOK")[-1]
    assert "atajo.menu=f9" in tail
    assert "No such file" in tail.split("cat /root/.look.log", 1)[1].split("prueba@pyos:")[0]
    term_bg = 0x0B1220
    f = S.shots
    assert px(f["c5_izquierda"], 20, 400) == term_bg and px(f["c5_izquierda"], W - 20, 400) != term_bg
    assert px(f["c5_cuarto"], 20, 200) == term_bg and px(f["c5_cuarto"], 20, (H - 34) * 3 // 4) != term_bg
    assert px(f["c5_cuarto_der"], W - 20, 200) == term_bg and px(f["c5_cuarto_der"], 20, 200) != term_bg
    assert f["c5_panel"] != f["c5_panel_filtro"] != f["c5_calculadora"]


def test_una_ventana_que_se_mueve_se_vuelve_a_abrir_donde_se_dejo(image):
    S = LookSession(image)
    nw, nh = 640, 460                                     # Notas
    x0, y0 = (W - nw) // 2 - 60, (H - 34 - nh) // 2 - 60    # aprox.: el título está debajo

    def script(s):
        s.click(*ICON(2), double=True)                  # Notas
        time.sleep(0.8)
        s.shot("n_antes")
        s.drag(x0 + 200, y0 + 10, x0 + 320, y0 + 90)    # se arrastra por el título
        time.sleep(0.6)
        s.shot("n_movida")
        s.keys(b"\x1bw", 0.8)
        s.click(*ICON(2), double=True)                  # otra vez: donde se dejó
        time.sleep(0.8)
        s.shot("n_otra_vez")
        s.keys(b"\x1bw", 0.8)
        exit_look(s)
    S.after = ["cat /root/.look.conf", "halt"]
    t = S.run(script)
    assert not S.errors, S.errors
    import re
    m = re.search(r"ventana\.notes\.640x460=(\d+),(\d+),640,460", t)
    assert m, t[-1500:]
    def diff(a, b):
        fa, fb = S.shots[a], S.shots[b]
        return sum(1 for y in range(0, H, 8) for x in range(0, W, 8) if px(fa, x, y) != px(fb, x, y))
    assert diff("n_otra_vez", "n_movida") < 40          # el mismo sitio (salvo el cursor del texto)
    assert diff("n_antes", "n_movida") > 400


def test_arrastrar_al_borde_media_y_a_la_esquina_cuarto():
    src = CORE[CORE.index("    def snap_zone"):CORE.index("    def snap_rect")]
    ns = {"TASK_H": 34}
    exec("class WM:\n    W, H = 1024, 768\n" + src, ns)
    wm = ns["WM"]()
    z = wm.snap_zone
    assert z(0, 71) == "left" and z(1023, 400) == "right" and z(500, 0) == "max"   # el borde: mitad
    assert z(0, 10) == "tl" and z(1023, 20) == "tr" and z(0, 730) == "bl"           # la esquina: cuarto
    assert z(500, 400) is None
