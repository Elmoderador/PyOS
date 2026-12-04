"""Historial persistente de la shell (Term 2.0)."""
from tests.secbench import _image
from tests.test_sec import boot
from pyos.hal.emulated import elevated  # noqa: E402


def test_historial_persistente_y_expansion():
    img = _image()
    out = boot(img, ["echo uno", "echo dos", "echo dos", "!!", "history", "!1", "!99",
                     "!1 extra", "halt"], timeout=60)
    h = out.split("# history", 1)[1].split("prueba@pyos:", 1)[0]
    # "echo dos" dos veces seguidas cuenta una; history también se registra (como en bash)
    assert "    1  echo uno\n    2  echo dos\n    3  history" in h.replace("\r", "")
    assert "# !!\necho dos\ndos" in out.replace("\r", "")
    assert "# !1\necho uno\nuno" in out.replace("\r", "")
    assert "!99: no está en el historial" in out
    assert "uno extra" in out
    out = boot(img, ["history 3", "halt"], timeout=60)                  # tras reiniciar
    h = out.split("# history 3", 1)[1].split("prueba@pyos:", 1)[0]
    assert "echo uno extra" in h and "halt" in h


def test_avisos_de_servicios_en_la_shell():
    from tests.sysfuzz import add_files
    img = _image()
    add_files(img, {"/etc/svc/enabled": b"eventd\nlogd\n",
                    "/etc/svc/caido.svc": b"name: caido\nexec: /bin/false.py\nrestart: on-failure\ndescription: x\n"})
    out = boot(img, [*elevated("svc start caido"), "sleep 0.3", "echo hola", "halt"], timeout=60)
    assert "[aviso] el servicio caido ha fallado (estado 1) (reintento en 1 s)" in out
    # sin eventd la shell funciona igual, sin avisos
    out = boot(_image(), ["echo sigo", "halt"], timeout=60)
    assert "sigo" in out and "[aviso]" not in out
