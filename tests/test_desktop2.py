"""Desktop 2.0 (G5–G8): ventanas de otros procesos (LOOK_API 2), escritorios virtuales,
avisos, lanzador y las apps del sistema. Mismo banco que tests/test_look.py."""
import time

import pytest

from tests.lookdriver import LookSession
from tests.sysfuzz import add_files
from tests.test_look import ICON, exit_look, image  # noqa: F401  (fixture)

W, H = 1024, 768
TASK_Y = H - 17

CLIENTE = b'''
include("/lib/look2.py")


def main(argv):
    w = LookWindow("Remota", 300, 200)
    w.draw([("rect", 0, 0, w.w, w.h, 0x123456), ("text", 20, 20, "hola LOOK_API 2", 0xFFFFFF)])
    got = []
    t0 = uptime_ms()
    while uptime_ms() - t0 < 15000 and not w.closed:
        for ev in w.events(500):
            if ev.get("op") == "key":
                got.append(ev["key"])
                w.draw([("rect", 0, 0, w.w, w.h, 0x654321)])
        if "z" in got:
            sleep_ms(2500)                    # deja ver el cambio antes de cerrar
            break
    write_file("/root/remota.txt", "teclas=%s api=%d\\n" % ("".join(got), LOOK_API_CLIENT))
    w.close()
'''


def px(frame, x, y, w=W):
    o = (y * w + x) * 4
    return frame[o + 2] << 16 | frame[o + 1] << 8 | frame[o]


def test_ventana_de_otro_proceso(image):
    add_files(image, {"/bin/cliente.py": CLIENTE})
    S = LookSession(image)

    def script(s):
        s.click(*ICON(0), double=True)                  # terminal de LOOK
        time.sleep(1.0)
        s.keys(b"cliente &\r", 3.0)                      # abre su ventana
        s.shot("remota")
        s.keys(b"xz", 1.2)                               # las teclas llegan al cliente
        s.shot("cambiada")
        time.sleep(3.0)
        s.shot("cerrada")
        exit_look(s)
    S.after = ["cat /root/remota.txt", "cat /var/log/look.log", "halt"]
    t = S.run(script)
    assert not S.errors, S.errors
    out = t.split("cat /root/remota.txt", 1)[1]
    assert "teclas=xz api=2" in out
    a, b, c = S.shots["remota"], S.shots["cambiada"], S.shots["cerrada"]
    cols = set(px(a, x, y) for x in range(200, 820, 20) for y in range(150, 600, 20))
    assert 0x123456 in cols                                     # se dibujó lo del cliente
    assert 0x654321 in set(px(b, x, y) for x in range(200, 820, 20) for y in range(150, 600, 20))
    assert 0x654321 not in set(px(c, x, y) for x in range(200, 820, 20) for y in range(150, 600, 20))
    assert "No such file" in out.split("cat /var/log/look.log")[1]      # sin fallos


def test_escritorios_avisos_lanzador_y_apps_del_sistema(image):
    S = LookSession(image)

    def script(s):
        s.click(*ICON(0), double=True)                   # terminal en el escritorio 1
        time.sleep(1.0)
        s.keys(b"notify aviso de prueba\r", 1.5)
        s.shot("aviso")
        s.keys(b"\x1b2", 0.8)                            # Alt+2: escritorio vacío
        s.shot("escritorio2")
        s.keys(b"\x1bl", 0.8)                            # Alt+L: lanzador
        s.keys(b"moni", 0.8)
        s.shot("lanzador")
        s.keys(b"\r", 2.0)                               # abre el Monitor
        s.shot("monitor")
        s.keys(b"\x1bn", 1.0)                            # Alt+N: panel de avisos
        s.shot("avisos")
        s.keys(b"\x1bw", 0.5)
        s.keys(b"\x1bl", 0.6)
        s.keys(b"explo\r", 2.0)                          # Explorador
        s.shot("explorador")
        s.keys(b"\x1bw", 0.5)
        s.keys(b"\x1bw", 0.5)
        s.keys(b"\x1b1", 0.8)                            # vuelve al escritorio 1
        s.shot("escritorio1")
        exit_look(s)
    S.after = ["cat /var/log/look.log", "notify --historial", "halt"]
    t = S.run(script)
    assert not S.errors, S.errors
    assert "No such file" in t.split("cat /var/log/look.log")[1].split("root@pyos")[0]
    sh = S.shots
    assert sh["aviso"] != sh["escritorio2"] and sh["escritorio2"] != sh["lanzador"]
    assert sh["lanzador"] != sh["monitor"] and sh["monitor"] != sh["avisos"]
    assert sh["escritorio1"] != sh["escritorio2"]
    assert "aviso de prueba" in t.split("notify --historial", 1)[1]


KEYS = [b"a", b"z", b"1", b" ", b"/", b"\r", b"\x7f", b"\t", b"\x1b[A", b"\x1b[B", b"\x1b[C",
        b"\x1b[D", b"\x1b[5~", b"\x1b[6~", b"\x1b[3~", b"\x14", b"\x06", b"\x17", "ñ".encode()]


def test_fuzz_apps_del_sistema(image):
    """Las apps 2.0 (abiertas desde el lanzador) no lanzan excepciones con entrada al azar."""
    import random
    rng = random.Random(23)
    S = LookSession(image, timeout=600)

    def script(s):
        for name in (b"explo", b"moni", b"diag", b"actua", b"aviso", b"buscar", b"ter"):
            s.keys(b"\x1b\x1b", 0.1)
            s.keys(b"\x1bl", 0.5)
            s.keys(name + b"\r", 1.5)
            for _ in range(25):
                r = rng.random()
                x, y = rng.randrange(0, W), rng.randrange(0, H - 36)
                if r < 0.4:
                    s.click(x, y)
                elif r < 0.5:
                    s.click(x, y, double=True)
                elif r < 0.6:
                    s.click(x, y, button=2)
                    s.keys(b"\x1b", 0.05)
                else:
                    s.keys(rng.choice(KEYS), 0.03)
            s.keys(b"\x1b\x1b", 0.1)
        for _ in range(3):
            s.keys(b"\x1b\x1b", 0.2)
            s.click(44, TASK_Y)
            s.keys(b"\x1b[A\x1b[A\r", 2.0)
            if s.machine.kernel.gfx.owner is None:
                break
            s.keys(b"\x1b[D\r", 2.0)
            if s.machine.kernel.gfx.owner is None:
                break
    S.after = ["cat /var/log/look.log", "halt"]
    t = S.run(script)
    assert not S.errors, S.errors
    log = t.split("cat /var/log/look.log", 1)[1].split("root@pyos", 1)[0]
    assert "No such file" in log, log
