"""5.0.0 (U6): arreglos rápidos de UX.
- El lema del selector no usa caracteres que la consola de texto UEFI no tiene (la «—» salía
  como un espacio): todo lo que escribe el arranque cabe en Latin-1.
- El escritorio tiene un icono por cosa (sin Procesos/Monitor ni Archivos/Explorador repetidos;
  los cuatro siguen en el menú de inicio).
- Los nombres del escritorio en castellano caben en una línea (antes «Calculado-ra»)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOOK = ROOT / "pyos" / "packages" / "look" / "lib" / "look"


def test_el_arranque_solo_escribe_latin1():
    from pyos.boot import bootmsg, selector
    for code in bootmsg.BASE:
        t = bootmsg.texts(code)
        out = selector.render(selector.pyos_entries(t) + [selector.recovery_entry(t)], 0, "",
                              t, code)
        out = out if isinstance(out, str) else "\n".join(out)
        assert all(ord(c) < 256 for c in out), (code, [c for c in out if ord(c) >= 256])
    src = (ROOT / "pyos" / "uefi" / "start.py").read_text("utf-8")
    table = src[src.index("_TEXT"):]
    assert all(ord(c) < 256 for c in table.split("\ndef ", 1)[0])


def _desktop_src():
    src = (LOOK / "apps.py").read_text("utf-8")
    return src[src.index("def desktop_icons_raw"):].split("\ndef ", 1)[0]


def test_un_icono_por_cosa_y_todos_siguen_en_el_menu():
    d = _desktop_src()
    classes = re.findall(r"launch\(wm, (\w+)", d)
    assert len(classes) == len(set(classes))
    assert "Monitor" in classes and "Procs" not in classes
    assert "Files" in classes and "Explorer" not in classes
    menu = ((LOOK / "apps.py").read_text("utf-8").replace(d, "") +
            (LOOK / "apps3.py").read_text("utf-8"))           # todo menos el escritorio
    for c in ("Files", "Explorer", "Procs", "Monitor"):
        assert "launch(wm, %s)" % c in menu, c


def test_los_nombres_del_escritorio_caben_en_una_linea():
    core = (LOOK / "core.py").read_text("utf-8")
    ns = {"FW": 8, "tr": lambda s: s}
    exec(core[core.index("def clip_text"):core.index("def fmt_size")], ns)
    col = int(re.search(r"^ICON_COL = (\d+)", core, re.M).group(1))
    for label in re.findall(r'\(tr\("([^"]+)"\)', _desktop_src()):
        lines = ns["icon_label_lines"](label, col - 4)
        assert not any(l.endswith("-") for l in lines), (label, lines)
