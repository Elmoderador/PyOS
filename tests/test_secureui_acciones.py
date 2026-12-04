"""3.1.0: acciones con tecla en los formularios de /lib/secureui.py (F2 de login)."""
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "pyos" / "userland" / "lib" / "secureui.py").read_text("utf-8")


def ns(keys=(), tty=b""):
    """secureui con dobles de gfx_poll/gfx_draw/ttyctl/read: `keys` son lotes de bytes."""
    lotes = list(keys)
    datos = [tty] if tty else []
    g = {"tr": lambda s: s, "ttyctl": lambda *a: None, "gfx_draw": lambda cmds: g["dibujos"].append(cmds),
         "gfx_poll": lambda ms: {"keys": lotes.pop(0) if lotes else b""}, "dibujos": [],
         "read": lambda fd, n: datos.pop(0) if datos else b"", "write": lambda fd, s: None,
         "STDOUT": 1, "STDIN": 0, "open": None}
    exec(compile(SRC, "secureui.py", "exec"), g)
    return g


def test_teclas_de_funcion():
    k = ns()["_keys_text"]
    assert k(b"\x1bOQ") == ["f2"] and k(b"\x1bOP\x1bOS") == ["f1", "f4"]
    assert k(b"\x1b[A\x1b[15~a") == ["a"]                 # flechas y F5+: se ignoran, como antes
    assert k(b"\x1b") == ["esc"] and k(b"\x1bOx") == ["esc", "O", "x"]


def test_gfx_accion_y_sin_acciones_f2_no_hace_nada():
    campos = [("user", "Usuario", False), ("password", "Contraseña", True)]
    g = ns([b"\x1bOQ"])
    ui = g["GfxUI"]({}, raw=False)
    assert ui.ask("t", [], campos, [("f2", "F2 · INVITADO", "invitado")]) == {"_accion": "invitado"}
    textos = [c[3] for c in g["dibujos"][0] if c[0] == "text"]
    assert "F2 · INVITADO" in textos
    g = ns([b"\x1bOQana\r", b"clave\r"])                  # sin acciones: F2 ni cancela ni escribe
    ui = g["GfxUI"]({}, raw=False)
    assert ui.ask("t", [], campos) == {"user": "ana", "password": "clave"}


def test_tty_accion():
    g = ns(tty=b"\x1bOQ")
    ui = g["TtyUI"].__new__(g["TtyUI"])
    ui.fd, ui.hint, ui.out = 0, False, []
    ui._w = lambda s: ui.out.append(s)
    r = ui.ask("t", ["linea"], [("user", "Usuario", False)], [("f2", "F2 · INVITADO", "invitado")])
    assert r == {"_accion": "invitado"} and "  >> F2 · INVITADO <<\r\n" in ui.out
