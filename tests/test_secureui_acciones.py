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
         "STDOUT": 1, "STDIN": 0, "open": None,
         # 4.0.0: TtyUI.ask descarta lo tecleado antes de mostrar la petición (_drain); aquí lo
         # de `tty` se teclea después de verla, así que en ese momento no hay nada pendiente
         "poll": lambda r, w=(), ms=None: ([], [])}
    exec(compile(SRC, "secureui.py", "exec"), g)
    return g


def test_teclas_de_funcion():
    k = ns()["_keys_text"]
    assert k(b"\x1bOQ") == ["f2"] and k(b"\x1bOP\x1bOS") == ["f1", "f4"]
    assert k(b"\x1b[15~\x1b[Ca") == ["a"]                 # F5+ y flechas laterales: se ignoran
    assert k(b"\x1b[A\x1b[Bz") == ["up", "down", "z"]     # 5.0.0: arriba/abajo, para choose()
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


def test_tty_lo_tecleado_antes_se_descarta_y_lo_de_despues_no_se_pierde():
    """4.0.0 (fallo intermitente de test_elevar_programa_ajeno…): antes, si «ana⏎clave⏎» llegaba
    en una sola lectura, ask() se quedaba con «ana» y tiraba «clave»; y lo tecleado antes de que
    saliera la petición se usaba o se perdía según el momento. Ahora: lo de antes se descarta
    siempre y lo de después se reparte entre los campos."""
    g = ns(tty=b"ana\rclave\r")
    antes = [b"tecleado-antes\r"]
    g["poll"] = lambda r, w=(), ms=None: (list(r), []) if antes else ([], [])
    leer = g["read"]
    g["read"] = lambda fd, n: antes.pop(0) if antes else leer(fd, n)
    ui = g["TtyUI"].__new__(g["TtyUI"])
    ui.fd, ui.hint, ui.out = 0, False, []
    ui._w = lambda s: ui.out.append(s)
    r = ui.ask("t", [], [("user", "Usuario", False), ("password", "Contraseña", True)])
    assert r == {"user": "ana", "password": "clave"}


# ------------------------------------------------------------ 5.0.0 (U4)
CAMPOS = [("user", "Usuario", False), ("password", "Contraseña", True)]


def test_flechas_no_escriben_nada_en_un_formulario():
    g = ns([b"\x1b[Aana\x1b[B\r", b"clave\r"])
    assert g["GfxUI"]({}, raw=False).ask("t", [], CAMPOS) == {"user": "ana", "password": "clave"}


def test_gfx_valor_inicial_se_acepta_con_intro_o_se_sustituye_al_teclear():
    g = ns([b"\r", b"clave\r"])
    assert g["GfxUI"]({}, raw=False).ask("t", [], CAMPOS, values={"user": "ana"}) == \
        {"user": "ana", "password": "clave"}
    g = ns([b"luis\r", b"clave\r"])                         # lo primero tecleado lo sustituye
    assert g["GfxUI"]({}, raw=False).ask("t", [], CAMPOS, values={"user": "ana"})["user"] == "luis"
    g = ns([b"\x08\x08x\r", b"c\r"])                        # borrar también empieza de cero
    assert g["GfxUI"]({}, raw=False).ask("t", [], CAMPOS, values={"user": "ana"})["user"] == "x"


def test_gfx_f3_muestra_la_contrasena_solo_si_se_permite():
    def shown(reveal, keys):
        g = ns(keys)
        g["GfxUI"]({}, raw=False).ask("t", [], CAMPOS, reveal=reveal)
        return [c[3] for d in g["dibujos"] for c in d if c[0] == "text"]
    t = shown(True, [b"ana\rclave", b"\x1bOR", b"\r"])
    assert "clave_" in t and "*****_" in t and any("F3: ocultar" in x for x in t)
    t = shown(False, [b"ana\rclave", b"\x1bOR", b"\r"])
    assert "clave_" not in t and not any("F3" in x for x in t)


def test_choose_gfx_y_tty():
    g = ns([b"\x1b[B\x1b[B\x1b[A\r"])
    assert g["GfxUI"]({}, raw=False).choose("t", [], ["a", "b", "c"], 0) == 1
    g2 = ns([b"3\r"])
    assert g2["GfxUI"]({}, raw=False).choose("t", [], ["a", "b", "c"]) == 2
    assert ns([b"\x1b"])["GfxUI"]({}, raw=False).choose("t", [], ["a"]) is None
    for data, want in ((b"\r", 1), (b"3\r", 2), (b"9\r1\r", 0), (b"\x1b", None)):
        g = ns(tty=data)
        ui = g["TtyUI"].__new__(g["TtyUI"])
        ui.fd, ui.hint, ui.out = 0, False, []
        ui._w = lambda s: ui.out.append(s)
        assert ui.choose("t", [], ["a", "b", "c"], 1) == want, data
