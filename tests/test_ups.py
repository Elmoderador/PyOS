"""Versionado U.P.S.: P nunca reinicia S; un Patch no es una corrección de seguridad; la
construcción de una Release se niega a numerar mal. Ver pyos/tools/ups.py y CHANGELOG.md."""
import os
import re
import sys

import pytest

from pyos.tools import ups

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.mark.parametrize("prev,changes,want", [
    ("2.0.1", "P", "2.1.1"),             # P conserva S
    ("2.1.1", "S", "2.1.2"),
    ("2.0.1", "P+S", "2.1.2"),           # una versión con las dos cosas sube las dos
    ("2.0.1", {"kernel": "S", "system": "P", "bootloader": "none"}, "2.1.2"),
    ("2.3.7", "P", "2.4.7"),
    ("2.3.7", {"kernel": "U", "system": "S", "bootloader": "P"}, "3.0.0"),   # U reinicia P y S
    ("1.0.2", "U", "2.0.0"),             # lo publicado: 1.0.2 -> 2.0.0
    ("2.0.0", "S", "2.0.1"),             # lo publicado: 2.0.0 -> 2.0.1
    ("0.0.0", "S", "0.0.1"),
])
def test_siguiente_version(prev, changes, want):
    assert ups.next_version(prev, changes) == want
    assert ups.check(prev, want, changes) == want


@pytest.mark.parametrize("prev,new", [("2.0.1", "2.1.0"), ("2.4.9", "2.5.0"), ("1.0.2", "1.1.0")])
def test_un_patch_que_reinicia_s_se_rechaza(prev, new):
    with pytest.raises(ups.UPSError) as e:
        ups.check(prev, new, "P")
    assert "P nunca reinicia S" in str(e.value)


def test_un_patch_no_cuenta_como_seguridad_ni_al_reves():
    with pytest.raises(ups.UPSError) as e:
        ups.check("2.0.1", "2.0.2", "P")                 # sube S sin declarar seguridad
    assert "ningún componente declara una corrección de seguridad" in str(e.value)
    with pytest.raises(ups.UPSError) as e:
        ups.check("2.0.1", "2.1.1", "S")                 # sube P con solo seguridad
    assert "ningún componente declara un Patch" in str(e.value)
    with pytest.raises(ups.UPSError):
        ups.check("2.0.1", "2.1.1", "P+S")               # con las dos, también sube S
    with pytest.raises(ups.UPSError):
        ups.check("2.0.1", "2.0.3", "S")                 # de uno en uno


@pytest.mark.parametrize("bad", ["2.0", "2.0.01", "v2.0.1", "2.0.1.3", "", None])
def test_versiones_mal_escritas(bad):
    with pytest.raises(ups.UPSError):
        ups.parse(bad)


def test_sin_cambios_no_hay_version_nueva():
    with pytest.raises(ups.UPSError):
        ups.next_version("2.0.1", {"kernel": "none", "system": "none"})
    with pytest.raises(ups.UPSError):
        ups.kinds_of("X")


def test_ningun_entero_de_p_reinicia_s():
    """Barrido: para cualquier versión, un Patch deja S igual y sube P en uno."""
    for u in range(3):
        for p in range(6):
            for s in range(6):
                n = ups.parse(ups.next_version("%d.%d.%d" % (u, p, s), "P"))
                assert n == (u, p + 1, s)


def test_construir_release_se_niega_a_reiniciar_s():
    sys.path.insert(0, os.path.join(ROOT, "scripts", "release"))
    import construir_release as cr
    with pytest.raises(SystemExit):
        cr.comprobar_ups("2.0.1", "2.1.0", "P")
    with pytest.raises(SystemExit):
        cr.comprobar_ups("2.0.1", "2.1.0", "kernel=P,system=P,bootloader=none")
    assert cr.comprobar_ups("2.0.1", "2.1.1", "kernel=P,system=P,bootloader=none") == "2.1.1"
    assert cr.comprobar_ups("2.0.1", "2.1.2", "kernel=S,system=P,bootloader=none") == "2.1.2"
    assert cr.comprobar_ups(None, "3.0.0", "U") is None          # primera versión: sin anterior


def test_la_documentacion_dice_lo_mismo():
    text = open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8").read()
    policy = text.split("## Versionado", 1)[1].split("\n---", 1)[0]
    row_p = [l for l in policy.splitlines() if l.startswith("| **P**")][0]
    assert "S vuelve a 0" not in row_p and "no cambia" in row_p
    assert "P nunca reinicia S" in policy
    assert re.search(r"\| \*\*U\*\* .*P y S vuelven a 0", policy)
