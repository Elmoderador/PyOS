"""4.0.0, fase 1: contratos versionados de los servicios (/lib/svcapi.py, docs/API_SERVICIOS.md).

Unitarias: la biblioteca. De sistema: confd, ucd, authd y eventd con el contrato v1 (versión,
operaciones, errores con código, rechazo de versiones) y con el formato de la 3.x, que tiene que
responder exactamente como antes (sin "v" ni claves internas)."""
import ast
import os
import tempfile
from pathlib import Path

from pyos.__main__ import run_machine
from pyos.hal.emulated import ScriptConsole
from pyos.tools import mkimage
from tests.sysfuzz import add_files

SRC = (Path(__file__).resolve().parent.parent / "pyos" / "userland" / "lib" / "svcapi.py").read_text("utf-8")


def lib():
    g = {"tr": lambda s: s, "close": lambda fd: None}
    exec(compile(SRC, "svcapi.py", "exec"), g)
    return g


OPS = {"get": {"cap": None, "desc": "x"}, "set": {"cap": "config", "desc": "y"}}


def test_comprobacion_del_mensaje():
    g = lib()
    chk = g["svc_check"]
    assert chk({"v": 1, "op": "get"}, OPS) is None
    assert chk({"v": 1, "op": "contrato"}, OPS) is None
    assert chk("hola", OPS)["error"]["code"] == "peticion"
    assert chk({"v": "1", "op": "get"}, OPS)["error"]["code"] == "peticion"
    assert chk({"v": True, "op": "get"}, OPS)["error"]["code"] == "peticion"
    r = chk({"v": 2, "op": "get"}, OPS)
    assert r["error"]["code"] == "version" and r["error"]["supported"] == [1] and r["v"] == 1
    assert chk({"v": 1}, OPS)["error"]["code"] == "peticion"
    assert chk({"v": 1, "op": "x" * 40}, OPS)["error"]["code"] == "peticion"
    assert chk({"v": 1, "op": "borrar"}, OPS)["error"]["code"] == "op"


def test_respuestas_y_conversion():
    g = lib()
    assert g["svc_ok"]({"value": 3, "_code": "x", "ok": False}) == {"v": 1, "ok": True, "value": 3}
    assert g["svc_err"]("inventado", "m")["error"]["code"] == "fallo"       # solo códigos conocidos
    assert g["svc_from_legacy"]({"error": "no", "_code": "permiso"}) == \
        {"v": 1, "ok": False, "error": {"code": "permiso", "msg": "no"}}
    assert g["svc_from_legacy"]({"error": "no"})["error"]["code"] == "fallo"
    assert g["svc_from_legacy"]({"value": None}) == {"v": 1, "ok": True, "value": None}
    assert g["svc_legacy"]({"error": "no", "_code": "permiso"}) == {"error": "no"}
    assert g["svc_legacy"]({}) == {}


def test_despacho_v1_con_el_manejador_de_siempre():
    g = lib()
    visto = []

    def handle(m):
        visto.append(m)
        if m["op"] == "set":
            return {"error": "sin permiso", "_code": "permiso"}
        if m["op"] == "get":
            raise OSError(5, "disco")
        return {}
    v1 = g["svc_v1"]
    assert v1({"v": 1, "op": "set", "key": "a"}, "config", OPS, handle)["error"]["code"] == "permiso"
    assert visto[-1] == {"op": "set", "key": "a"}                           # sin "v"
    assert v1({"v": 1, "op": "get"}, "config", OPS, handle)["error"]["code"] == "fallo"
    c = v1({"v": 1, "op": "contrato"}, "config", OPS, handle)
    assert c["ok"] and c["service"] == "config" and c["versions"] == [1]
    assert [o["op"] for o in c["ops"]] == ["get", "set"] and c["ops"][1]["cap"] == "config"


def test_cliente():
    g = lib()
    sent = []
    replies = [{"v": 1, "ok": True, "value": "es"}, {"v": 1, "ok": False, "error": {"code": "permiso", "msg": "no"}},
               {"value": "viejo"}]
    g["chan_send"] = lambda fd, m: sent.append(m)
    g["chan_recv"] = lambda fd: replies.pop(0)
    call = g["svc_call"]
    assert call("config", "get", {"key": "sys.idioma", "v": 9}, connect=lambda n: 3) == {"value": "es"}
    assert sent[0] == {"v": 1, "op": "get", "key": "sys.idioma"}
    try:
        call("config", "set", connect=lambda n: 3)
        raise AssertionError("tenía que fallar")
    except g["SvcError"] as e:
        assert e.code == "permiso"
    try:
        call("config", "get", connect=lambda n: 3)
        raise AssertionError("tenía que fallar")
    except g["SvcError"] as e:
        assert e.code == "interno"                    # el servicio no habla el contrato


def test_el_contrato_de_authd_cubre_todas_sus_operaciones():
    src = (Path(__file__).resolve().parent.parent / "pyos" / "userland" / "sbin" / "authd.py").read_text("utf-8")
    tree = ast.parse(src)
    ops = contract = None
    for n in tree.body:
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name):
            if n.targets[0].id == "OPS":
                ops = {k.value for k in n.value.keys}
            if n.targets[0].id == "CONTRACT":
                contract = {k.value for k in n.value.keys}
    assert ops and contract == ops | {"users"}


# ------------------------------------------------------------------ en el sistema
PROG = b'''
include("/lib/chan.py")
include("/lib/svcapi.py")

def raw(chan, msg):
    fd = chan_connect(chan)
    chan_send(fd, msg)
    r = chan_recv(fd)
    close(fd)
    return r

def v1(chan, op, args=None):
    try:
        print("V1", chan, op, "OK", sorted(svc_call(chan, op, args).keys()))
    except SvcError as e:
        print("V1", chan, op, "ERR", e.code)

def main(argv):
    v1("config", "get", {"key": "sys.idioma"})
    v1("config", "set", {"key": "red.nombre_equipo", "value": "x"})
    v1("config", "set", {"key": "malaclave", "value": "x"})
    v1("config", "borrar")
    c = svc_call("config", "contrato")
    print("CONTRATO config", c["service"], c["versions"], [o["op"] for o in c["ops"]])
    print("VERSION2", raw("config", {"v": 2, "op": "get", "key": "sys.idioma"}))
    print("VERSIONSTR", raw("config", {"v": "1", "op": "get"})["error"]["code"])
    print("VIEJO get", sorted(raw("config", {"op": "get", "key": "sys.idioma"}).keys()))
    print("VIEJO set", raw("config", {"op": "set", "key": "red.nombre_equipo", "value": "x"}).keys())
    v1("uc", "estado")
    v1("uc", "volver")
    v1("uc", "nada")
    print("VIEJO uc", sorted(raw("uc", {"op": "estado"}).keys()))
    print("VIEJO uc volver", sorted(raw("uc", {"op": "volver"}).keys()))
    v1("auth", "users")
    v1("auth", "guest")
    c = svc_call("auth", "contrato")
    print("CONTRATO auth", len(c["ops"]))
    print("VIEJO auth", sorted(raw("auth", {"op": "users"}).keys()))
    print("VIEJO auth guest", sorted(raw("auth", {"op": "guest"}).keys()))
    fd = chan_connect("events")
    chan_send(fd, {"v": 1, "op": "pub", "topic": "notify.prueba", "data": "hola"})
    r = chan_recv(fd)
    print("EV pub", r["ok"], type(r.get("seq")).__name__)
    chan_send(fd, {"v": 1, "op": "pub", "topic": "sys.falso", "data": 1})
    print("EV sys", chan_recv(fd)["error"]["code"])
    chan_send(fd, {"v": 1, "op": "history", "n": 5})
    r = chan_recv(fd)
    print("EV history", r["ok"], type(r["lines"]).__name__)
    chan_send(fd, {"v": 1, "op": "contrato"})
    print("EV contrato", [o["op"] for o in chan_recv(fd)["ops"]])
    chan_send(fd, {"op": "pub", "topic": "sys.falso", "data": 1})
    print("EV viejo", chan_recv(fd))
    close(fd)
'''


def test_servicios_con_contrato_v1_y_formato_viejo():
    img = os.path.join(tempfile.mkdtemp(), "s.img")
    mkimage.build(img, size_mb=8)
    add_files(img, {"/root/contratos.py": PROG})
    con = ScriptConsole(["sleep 2", "/root/contratos.py", "halt"], timeout=120)
    run_machine(img, 64 << 20, lambda: con, max_reboots=1)
    out = con.transcript
    assert "V1 config get OK ['value']" in out
    assert "V1 config set ERR permiso" in out                       # el usuario no tiene config
    assert "V1 config set ERR valor" in out
    assert "V1 config borrar ERR op" in out
    assert "CONTRATO config config [1] ['get', 'list', 'set', 'unset']" in out
    v2 = out.split("VERSION2 ", 1)[1].split("\n")[0]
    assert "'code': 'version'" in v2 and "'supported': [1]" in v2
    assert "VERSIONSTR peticion" in out
    assert "VIEJO get ['value']" in out
    assert "VIEJO set dict_keys(['error'])" in out                  # sin "_code" ni "v"
    assert "V1 uc estado OK ['history', 'info']" in out
    assert "V1 uc volver ERR permiso" in out
    assert "V1 uc nada ERR op" in out
    assert "VIEJO uc ['history', 'info']" in out
    assert "VIEJO uc volver ['error']" in out
    assert "V1 auth users OK ['users']" in out
    assert "V1 auth guest ERR permiso" in out                       # solo login
    assert "CONTRATO auth 18" in out
    assert "VIEJO auth ['users']" in out
    assert "VIEJO auth guest ['error']" in out
    assert "EV pub True int" in out
    assert "EV sys permiso" in out
    assert "EV history True list" in out
    assert "EV contrato ['history', 'pub', 'sub']" in out
    assert "EV viejo {'op': 'error', 'error': 'sin permiso para publicar en sys.falso'}" in out
