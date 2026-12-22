"""5.0.0: BUS RUNNER (juego de LOOK) y su huevo de pascua. La lógica se prueba en CPython con
dobles de LOOK; la partida y la pantalla «EASTER EGG», en la máquina emulada."""
import os
import time

from tests.test_look import LookSession, W, H, exit_look, image, save  # noqa: F401

SRC = open(os.path.join(os.path.dirname(__file__), "..", "pyos", "packages", "look", "lib", "look",
                        "busrunner.py"), encoding="utf-8").read()


class FakeWindow:
    def __init__(self, title, w, h):
        self.title, self.w, self.h, self.wm = title, w, h, None

    def redraw(self):
        pass

    def content(self):
        return (0, 0, self.w, self.h)


class Rng:
    def __init__(self, seq=None):
        self.seq = list(seq or [])

    def below(self, n):
        return self.seq.pop(0) % n if self.seq else 0


def game(best=0):
    saved = []
    g = {"Window": FakeWindow, "tr": lambda s: s, "LRng": Rng, "best_get": lambda n: best,
         "best_put": lambda n, v: saved.append((n, v)), "TITLE_H": 26, "FW": 8, "FH": 19, "VERSION": "5.0.0",
         "T": {"text": 1, "accent": 2, "muted": 3}}
    exec(SRC, g)
    b = g["BusRunner"]()
    return g, b, saved


def test_carriles_saltar_agacharse_y_chocar():
    g, b, saved = game()
    PR = g["BUS_PR"]
    b.on_key("right")
    assert b.state == "run" and b.lane == 2
    b.on_key("right")
    assert b.lane == 2                              # no se sale del bus
    b.objs = [["zombi", 2, PR - 1, 1]]
    b.on_key("up")                                 # salta: el zombi pasa por debajo
    b.step()
    assert b.state == "run"
    b.objs = [["irq", 2, PR - 1, 1]]
    b.on_key("down")
    b.step()
    assert b.state == "run"
    b.objs = [["irq", 2, PR - 1, 1]]
    b.air = b.duck = 0
    b.step()                                       # una interrupción sin agacharse: fin
    assert b.state == "over" and saved == [("look-busrunner", b.score)]


def test_cortafuegos_kcfs_bytes_y_mejoras():
    g, b, saved = game(best=10 ** 6)
    PR = g["BUS_PR"]
    b.on_key("left")                               # carril 0
    b.objs = [["fw", 0, PR, 2]]
    b.on_key("up")                                 # saltar no sirve contra el cortafuegos
    assert b.state == "over" and saved == []       # no supera el récord: no se guarda
    g, b, saved = game()
    b.on_key(" ")
    for i in range(64):                            # 64 bytes de 64 = 4 KiB
        b.objs = [["byte", b.lane, PR, 1]]
        b.touch()
    assert b.bytes == 4096 and b.blocks == 1 and b.score == 100
    b.objs = [["sync", b.lane, PR, 1], ["kcfs", b.lane, PR - 1, 1], ["zombi", 0, PR - 2, 1]]
    b.touch()
    assert b.lives == 1
    b.step()                                       # el pánico de KCFS te da: la vida extra salva
    assert b.state == "run" and b.lives == 0 and b.shield > 0
    b.objs = [["elevar", b.lane, PR, 1]]
    b.touch()
    b.objs = [["kcfs", b.lane, PR - 1, 1]]
    b.step()                                       # con elevar, inmune
    assert b.state == "run"
    b.objs = [["cache", b.lane, PR, 1]]
    b.touch()
    b.objs = [["byte", (b.lane + 1) % 3, PR, 1]]
    n = b.bytes
    b.touch()                                      # imán: también los de otro carril
    assert b.bytes == n + 64


def test_siempre_queda_un_carril_y_la_velocidad_sube():
    g, b, _ = game()
    import random
    b.rng = random.Random(5)
    b.rng.below = lambda n, r=b.rng: r.randrange(n)
    b.state = "run"
    for _ in range(2000):
        b.shield = 99                              # que no acabe: solo se miran las filas
        b.step()
        rows = {}
        for o in b.objs:
            if o[0] in ("fw", "kcfs"):
                for l in range(o[1], o[1] + o[3]):
                    rows.setdefault(o[2], set()).add(l)
        assert all(len(v) < 3 for v in rows.values())
    assert b.speed == 70 and b.rows == 2000


def test_huevo_de_pascua_solo_con_panic_y_vuelve_en_pausa():
    g, b, _ = game()
    b.on_key(" ")
    for ch in "pani":
        b.on_key(ch)
    assert b.state == "run"
    b.on_key("c")
    assert b.state == "egg"
    out = []
    b.draw_content(out, 0, 0, b.w - 2, b.h - 40)
    text = " ".join(c[3].lstrip("- ").strip() for c in out if c[0] == "text")
    assert "EASTER EGG" in text and "PyOS se ha detenido" in text and "no ha pasado nada" in text
    b.on_key("x")
    assert b.state == "pause"
    for ch in "xqpanic":                           # también vale tras otras letras
        b.on_key(ch)
    assert b.state == "egg"


def count(frame, rgb):
    b, g_, r = rgb & 255, (rgb >> 8) & 255, rgb >> 16
    n = 0
    for i in range(0, len(frame), 4 * 7):           # muestra uno de cada 7 píxeles
        if frame[i] == b and frame[i + 1] == g_ and frame[i + 2] == r:
            n += 1
    return n


def test_en_look_se_juega_y_el_huevo_no_toca_el_kernel(image):
    S = LookSession(image)

    def script(s):
        s.keys(b"\x1bl", 0.6)
        s.keys(b"Juegos", 0.6)
        s.keys(b"\r", 2.5)
        s.keys(b"bb", 0.8)                          # la letra salta: Breakout, BUS RUNNER
        s.keys(b"\r", 3.0)
        s.keys(b" ", 1.5)                           # empieza
        s.shot("e5_bus")
        s.keys(b" ", 0.5)                           # pausa
        s.keys(b"panic", 1.0)
        s.shot("e5_bus_egg")
        s.keys(b"x", 1.0)
        s.shot("e5_bus_vuelta")
        exit_look(s)
    S.after = ["cat /root/.look.log", "cat /proc/kcfs", "halt"]
    t = S.run(script)
    assert not S.errors, S.errors
    for n in S.shots:
        save(S, n)
    egg = count(S.shots["e5_bus_egg"], 0x0B1426)
    assert egg > 2000, egg                          # el fondo de la pantalla de pánico
    assert count(S.shots["e5_bus_vuelta"], 0x0B1426) < egg // 10
    assert count(S.shots["e5_bus"], 0x0A0F1E) > 1000      # el bus
    tail = t.split("has salido de PyOS LOOK")[1]
    assert "No such file" in tail.split("cat /proc/kcfs")[0]          # LOOK no falló
    assert "panico: no" in tail and "oops_syscall: 0" in tail          # el kernel ni se enteró
