"""5.0.0, Bloque E: fondo según la hora del día (función 20) y animaciones cortas desactivables
(función 19)."""
import os
import time

from tests.sysfuzz import add_files
from tests.test_look import LookSession, W, exit_look, image, save  # noqa: F401

FONDOS = open(os.path.join(os.path.dirname(__file__), "..", "pyos", "packages", "look", "lib", "look",
                           "fondos.py"), encoding="utf-8").read()


def ns():
    g = {"tr": lambda s: s}
    exec(FONDOS.split("\nclass ", 1)[0], g)                    # sin la galería (es una ventana)
    return g


def test_franjas_y_recetas():
    g = ns()
    assert [g["franja"](h) for h in (0, 5, 6, 8, 9, 17, 18, 20, 21, 23)] == [
        "noche", "noche", "amanecer", "amanecer", "dia", "dia", "atardecer", "atardecer", "noche", "noche"]
    assert g["dinamico_de_ajuste"]("dinamico:montes") == "montes"
    assert g["dinamico_de_ajuste"]("dinamico:nada") == "" and g["dinamico_de_ajuste"]("fondo:3") == ""
    for band, capas in g["DINAMICOS"]["montes"][1].items():
        w, h, px = g["capas_render"](capas, 64, 48)           # se dibuja sin fallar
        assert len(px) == 64 * 48 * 3, band
    assert len(g["FONDOS"]) == 101                             # la galería no cambia


def px(frame, x, y):
    return frame[(y * W + x) * 4 + 2] << 16 | frame[(y * W + x) * 4 + 1] << 8 | frame[(y * W + x) * 4]


def test_fondo_segun_la_hora_en_look(image):
    utc = int(time.time()) % 86400 // 3600
    shots = {}
    for band, hour, top in (("noche", 2, 0x020617), ("dia", 12, 0x38BDF8)):
        tz = hour - utc                                        # la hora local que se quiere
        add_files(image, {"/root/.look.conf": ("wallpaper=dinamico:montes\ntz=%d\nanimaciones=no\n" % tz).encode()})
        S = LookSession(image)

        def script(s):
            time.sleep(0.5)
            s.shot("e5_" + band)
            exit_look(s)
        S.after = ["cat /root/.look.log", "halt"]
        t = S.run(script)
        assert not S.errors, S.errors
        save(S, "e5_" + band)
        assert "No such file" in t.split("cat /root/.look.log", 1)[1].split("prueba@pyos:")[0]
        shots[band] = S.shots["e5_" + band]
        assert px(shots[band], W // 2, 1) == top, (band, hex(px(shots[band], W // 2, 1)))


def test_animar_encima_de_paint_no_multiplica_la_imagen_en_memoria(image):
    """Cada paso de una animación daña 8 tiras; Paint manda su imagen entera en cada región.
    Antes del arreglo eso eran 8 copias a la vez (18 MB medidos y MemoryError en el fuzz)."""
    from tests.test_look import ICON
    S = LookSession(image)
    peak = [0]

    def sample(s):
        for p in list(s.machine.kernel.procs.values()):
            if p.vm is not None and p.vm.mem is not None and "look" in p.name:
                peak[0] = max(peak[0], p.vm.mem.used)

    def script(s):
        s.click(44, 768 - 17)
        s.keys(b"\x1b[B" * 6 + b"\r", 1.0)            # Paint (menú PyOS)
        for _ in range(3):
            s.click(*ICON(0), double=True)             # Terminal encima: se anima al abrir
            for _ in range(6):
                time.sleep(0.05)
                sample(s)
            s.keys(b"\x1bw", 0.3)                      # y al cerrar
            for _ in range(6):
                time.sleep(0.05)
                sample(s)
        exit_look(s)
    S.after = ["cat /root/.look.log", "halt"]
    t = S.run(script)
    assert not S.errors, S.errors
    assert "No such file" in t.split("cat /root/.look.log", 1)[1].split("prueba@pyos:")[0]
    assert 0 < peak[0] < 8 << 20, peak[0]
