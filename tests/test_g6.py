"""Avisos (G6): notify, historial persistente y permisos de publicación (D2)."""
from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_sec import boot

FALSO = b'''
include("/lib/events.py")
def main(argv):
    bus = ev_connect()
    ev_publish(bus, "uc.update.failed", {"x": 1})
    ev_publish(bus, "sys.service.failed", {"name": "falso"})
    for _ in range(2):
        print("respuesta:", chan_recv(bus).get("error"))
'''


def test_notify_historial_y_temas_protegidos():
    img = _image()
    add_files(img, {"/bin/falso.py": FALSO})
    out = boot(img, ["notify hola desde la consola", "falso", "notify --historial", "halt"])
    assert out.count("respuesta: sin permiso para publicar") == 2
    hist = out.split("# notify --historial", 1)[1]
    assert "notify.user" in hist and "hola desde la consola" in hist
    assert "falso" not in hist.split("prueba@pyos:")[0]
    out = boot(img, ["notify --historial", "halt"])                 # tras reiniciar
    assert "hola desde la consola" in out
