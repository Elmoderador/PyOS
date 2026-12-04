"""3.0: los avisos de versión nueva no ocultan una corrección de seguridad, tampoco cuando viene
junto a un cambio mayor (U+S) o a un Patch (P+S).

Se comprueba cada sitio donde el usuario ve el aviso:
  - PyOS Term: el recuadro de sh.py (update_box);
  - LOOK: el tipo que se saca del manifiesto en caché (look.pending_update), la ventana de
    aviso (UpdateNotice.lines) y la línea del centro de avisos (core.update_note), que con
    "avisos tranquilos" es lo único que se ve;
  - eventd: el texto que queda en `notify --historial`;
  - la política: con uc.tipos=S un U+S se avisa pero no se instala solo;
y, de extremo a extremo, una versión U+S servida por la API simulada con uc.tipos=S."""
import ast
import os

import pytest

from pyos.kernel.crypto import manifest as mf
from pyos.tools import mkimage

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEC = "Trae arreglos de seguridad: conviene instalarla pronto."
US = {"kernel": "U", "system": "S", "bootloader": "none"}
PS = {"kernel": "S", "system": "P", "bootloader": "none"}


def extract(rel, names, ns=None, cls=None):
    """Funciones de un fuente de PyOS sin ejecutar el resto del módulo (que usa syscalls)."""
    path = os.path.join(ROOT, rel)
    tree = ast.parse(open(path, encoding="utf-8").read())
    body = tree.body
    if cls is not None:
        body = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls).body
    keep = [n for n in body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert sorted(n.name for n in keep) == sorted(names), (rel, names)
    ns = dict(ns or {})
    ns.setdefault("tr", lambda s: s)
    exec(compile(ast.Module(body=keep, type_ignores=[]), path, "exec"), ns)
    return ns


@pytest.fixture(scope="module")
def keys():
    return mkimage.BuildKeys.ephemeral(build="pruebas")


def manifest_text(keys, change, version="3.0.0"):
    r = mkimage.Release(keys, version=version, change=change, min_from="2.0.0",
                        released="2026-02-01T00:00:00Z", system=b"\0" * (4096 * 4))
    return r.manifest


# ---------------------------------------------------------------- PyOS Term
def term_box(tipo):
    out = []
    ns = extract("pyos/userland/bin/sh.py", ["update_box"],
                 {"box": lambda lines: out.extend(lines)})
    ns["update_box"]({"version": "3.0.0", "tipo": tipo})
    return out


@pytest.mark.parametrize("tipo,want", [
    ("U+S", [SEC, "Trae funciones nuevas o cambios en cómo funciona."]),
    ("P+S", [SEC, "Trae arreglos de fallos."]),
    ("U+P+S", [SEC, "Trae arreglos de fallos.", "Trae funciones nuevas o cambios en cómo funciona."]),
    ("S", [SEC]),
])
def test_term_la_seguridad_va_primero(tipo, want):
    lines = term_box(tipo)
    assert lines[1:1 + len(want)] == want, lines          # justo tras "Hay una versión nueva"


@pytest.mark.parametrize("tipo", ["U", "P", "", None])
def test_term_sin_s_no_dice_seguridad(tipo):
    assert SEC not in term_box(tipo)


# ---------------------------------------------------------------- LOOK
def look_tipo(manifest):
    files = {"/var/lib/uc/online": b"available: v3.0.0\n", "/var/lib/uc/cache/v3.0.0/manifest": manifest}

    def read_file(p):
        if p not in files:
            raise OSError(p)
        return files[p]
    ns = extract("pyos/packages/look/bin/look.py", ["pending_update"],
                 {"read_file": read_file, "syscall": lambda n: {"version": "2.0.0", "sets": {}}})
    return ns["pending_update"]()


def test_look_lee_u_mas_s_del_manifiesto(keys):
    m = manifest_text(keys, US)
    assert b"type: U+S" in m
    assert look_tipo(m)["tipo"] == "U+S"


def test_look_manifiesto_antiguo_type_u_con_componente_s(keys):
    """Un manifiesto anterior a 3.0 con `type: U` (el mayor) y un componente change=S: LOOK
    lo lee por los componentes y avisa de la seguridad."""
    m = manifest_text(keys, US).replace(b"type: U+S", b"type: U")
    assert mf.parse_manifest(m)["type_legacy"] is True              # aunque la firma no valga aquí
    assert look_tipo(m)["tipo"] == "U+S"


def window_lines(data):
    ns = extract("pyos/packages/look/lib/look/apps3.py", ["lines"], cls="UpdateNotice")

    class W:
        state = "aviso"
        detail = ""
    w = W()
    w.data = data
    return ns["lines"](w)


@pytest.mark.parametrize("tipo,estado", [("U+S", "confirmar"), ("U+S", None), ("P+S", "descargada")])
def test_look_ventana_de_aviso(tipo, estado):
    d = {"version": "3.0.0", "actual": "2.0.0", "tipo": tipo}
    if estado:
        d["estado"] = estado
    out = window_lines(d)
    assert out[1] == SEC, out
    if estado == "confirmar":
        assert "Es un cambio grande: tú decides cuándo instalarla." in out


def test_look_centro_de_avisos():
    note = extract("pyos/packages/look/lib/look/core.py", ["update_note"])["update_note"]
    assert note({"version": "3.0.0", "tipo": "U+S"}).endswith("(trae arreglos de seguridad)")
    assert note({"version": "3.0.0", "tipo": "P+S"}).endswith("(trae arreglos de seguridad)")
    assert "seguridad" not in note({"version": "3.0.0", "tipo": "U"})
    assert "seguridad" not in note({"version": "3.0.0"})


def test_look_usa_update_note_en_los_dos_caminos():
    """El aviso que llega por el bus y el que se encuentra al abrir LOOK usan la misma línea."""
    core = open(os.path.join(ROOT, "pyos/packages/look/lib/look/core.py"), encoding="utf-8").read()
    look = open(os.path.join(ROOT, "pyos/packages/look/bin/look.py"), encoding="utf-8").read()
    assert 'self.notes.append((ev["topic"], update_note(d)))' in core
    assert 'wm.notes.append(("uc.update.available", update_note(upd)))' in look


# ---------------------------------------------------------------- historial (eventd)
def test_historial_de_avisos():
    text_of = extract("pyos/userland/sbin/eventd.py", ["text_of"])["text_of"]
    t = text_of("uc.update.available", {"version": "3.0.0", "tipo": "U+S", "estado": "confirmar"})
    assert "versión mayor" in t and t.endswith("(trae arreglos de seguridad)"), t
    assert "seguridad" not in text_of("uc.update.available", {"version": "3.0.0", "tipo": "U"})


# ---------------------------------------------------------------- política
def test_politica_u_mas_s(keys):
    ns = extract("pyos/userland/lib/ucnet.py", ["release_kinds", "changes_allowed"])
    m = mf.parse_manifest(manifest_text(keys, US))
    assert ns["release_kinds"](m) == ["U", "S"]
    assert ns["changes_allowed"](m, "S") is False          # un U nunca se instala solo con tipos=S
    assert ns["changes_allowed"](m, "S,P") is False
    assert ns["changes_allowed"](m, "U,S") is True
    assert ns["changes_allowed"](m, "S,P,U") is True


# ---------------------------------------------------------------- de extremo a extremo
def test_u_mas_s_con_tipos_s_se_avisa_con_la_seguridad_y_no_se_instala():
    pytest.importorskip("cryptography")
    import tests.test_uc_online as on
    from tests.tlssim import run_tls_machine
    keys, img, pki, gh, r, files = on.preparar(auto="instalar", version="3.0.0", change=US)
    files["/etc/pyos.conf"] = files["/etc/pyos.conf"].replace(b"tipos = S,P", b"tipos = S")
    tr, log = run_tls_machine(files, [on.AUTO_WAIT, "uc estado", "notify --historial", "uc buscar", "halt"],
                              pki, gh, img=img, timeout=400)
    st = on.out_of(tr, "uc estado")
    assert "probando" not in st and "PyOS instalado:  2.0.0" in st, st
    h = on.out_of(tr, "notify --historial")
    assert "PyOS 3.0.0 disponible" in h and "(trae arreglos de seguridad)" in h, h
    b = on.out_of(tr, "uc buscar")
    assert "tipo U+S" in b and "uc: trae correcciones de seguridad" in b, b
