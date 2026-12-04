"""PyOS 3.0 en LOOK: la petición de administrador sale ENCIMA del escritorio (authd tiene la
pantalla y el teclado; LOOK espera y luego lo redibuja todo), y «Cerrar sesión» devuelve a
login (con entrada automática, el modo de un solo usuario apaga)."""
from pyos.tools import mkimage
from tests.lookdriver import LookSession

W, H = 1024, 768
TASK_Y = H - 17
ICON = lambda i: (52, 52 + 88 * i)     # noqa: E731


def px(frame, x, y):
    i = (y * W + x) * 4
    return frame[i + 2] << 16 | frame[i + 1] << 8 | frame[i]


def test_peticion_de_confianza_encima_de_look_y_cerrar_sesion(tmp_path):
    img = str(tmp_path / "pyos.img")
    mkimage.build(img, size_mb=16)
    S = LookSession(img)

    def script(s):
        s.shot("antes")
        s.click(*ICON(0), double=True)                          # Terminal de LOOK
        s.keys(b"elevar -c config conf set uc.auto no\r", 2.5)
        s.shot("peticion")                                       # el panel de authd
        s.keys(b"prueba", 0.4)                                   # va a authd, no a la terminal
        s.shot("tecleando")
        s.keys(b"\r", 2.5)
        s.keys(b"conf get uc.auto\r", 1.5)
        s.shot("despues")
        s.keys(b"\x1bw", 0.5)                                    # cierra la terminal
        s.click(44, TASK_Y)
        s.keys(b"\x1b[A" * 3 + b"\r", 0.8)                       # "Cerrar sesión"
        s.keys(b"\r", 1.5)                                       # confirmar
    S.after = []
    t = S.run(script)
    assert not S.errors, S.errors
    assert px(S.shots["peticion"], 5, 5) == 0x0B1426              # authd cubre todo el escritorio
    assert px(S.shots["despues"], 5, 5) != 0x0B1426               # LOOK lo redibujó (expose)
    assert "seg: elevacion uid=1000" in t and "/bin/conf.py set uc.auto no -> config (aprobó prueba)" in t
    assert "denegado" not in t                                   # LOOK no toca nada del sistema
    assert "sesión cerrada: prueba" in t                         # login lo registra
    assert "Sistema detenido" in t                               # un solo usuario: apaga


def test_ventana_de_seguridad(tmp_path):
    img = str(tmp_path / "pyos.img")
    mkimage.build(img, size_mb=16)
    S = LookSession(img)

    def script(s):
        s.shot("antes")
        s.keys(b"\x1bl", 0.8)                                    # buscador (Alt+L)
        s.keys(b"Segur", 0.6)
        s.keys(b"\r", 3.0)
        s.shot("seguridad")
    S.after = ["halt"]
    S.run(script)
    assert not S.errors, S.errors
    a, b = S.shots["antes"], S.shots["seguridad"]
    changed = sum(1 for y in range(100, 500, 20) for x in range(150, 800, 20) if px(a, x, y) != px(b, x, y))
    assert changed > 100                                         # hay una ventana nueva encima
