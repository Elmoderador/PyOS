"""Term 2.0 (G1): sesiones independientes en la consola de texto y avisos de UC."""
import re

from pyos.hal.emulated import Raw
from tests.secbench import _image
from tests.test_sec import boot

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def test_sesiones_independientes_y_ctrl_c_solo_a_la_activa():
    out = boot(_image(), [
        "term", Raw(b"echo uno-de-s1\r", 0.5), Raw(b"spin\r", 0.5),
        Raw(b"\x1bn", 0.8), Raw(b"echo dos-de-s2\r", 0.6),
        Raw(b"\x1b1", 0.5), Raw(b"\x03", 0.6), Raw(b"echo vuelve-s1\r", 0.6),
        Raw(b"\x1b2", 0.4), Raw(b"echo s2-sigue\r", 0.6),
        Raw(b"\x1bx", 0.5), Raw(b"\x1bq", 1.0), Raw(b"echo fuera\r", 1.0), "halt"], timeout=60)
    t = ANSI.sub("|", out.split("# term", 1)[1])
    assert "[1:sh]" in t and " 1:sh [2:sh]" in t                 # barra de sesiones
    assert "uno-de-s1" in t and "dos-de-s2" in t
    assert "^CInterrupt" in t                                     # spin de la sesión 1
    assert "vuelve-s1" in t and "s2-sigue" in t                   # la 2 no se enteró
    assert "Sistema detenido" in out


def test_term_ayuda():
    out = boot(_image(), ["term --help", "halt"])
    assert "Alt+N nueva sesión" in out


def test_ordenes_unificadas_responden_a_help():
    out = boot(_image(), ["pyos", "pkg help", "svc", "uc help", "halt"], timeout=60)
    assert "uso: pkg" in out and "uso: uc estado" in out
