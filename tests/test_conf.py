"""Configuración del sistema: /lib/conf.py, confd y la orden conf."""
from pyos.kernel.version import VERSION
from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_sec import boot
from pyos.hal.emulated import elevated

WATCH = b'''
include("/lib/events.py")
include("/lib/conf.py")


def main(argv):
    bus = ev_connect()
    ev_subscribe(bus, ["sys.config."])
    sleep_ms(50)
    conf_set("uc.auto", "instalar")
    ev = ev_next(bus, 3000)
    print("EVENTO", ev["topic"], ev["data"]["key"], ev["data"]["value"], ev["data"]["by"] == getpid())
'''


def _block(out, cmd):
    return out.split("# " + cmd, 1)[1].split("prueba@pyos:", 1)[0]


def test_configuracion_con_y_sin_confd():
    img = _image()
    add_files(img, {"/bin/vigila.py": WATCH})
    # 3.0: cambiar la configuración del sistema y arrancar servicios se pide con `elevar`
    out = boot(img, [
        "conf get uc.auto", "conf set uc.auto no"] + elevated("conf set uc.auto no") + [
        "conf get uc.auto", "cat /etc/pyos.conf",
        "conf set Mal.Clave x", "conf get nada.de_nada"] +
        elevated("svc start confd") + elevated("svc start eventd") + ["conf get uc.auto", "conf list uc."] +
        elevated("vigila") + ["conf get uc.auto", "halt"], timeout=120)
    assert _block(out, "conf get uc.auto").strip() == "descargar"          # valor por defecto
    assert "ermission denied" in _block(out, "conf set uc.auto no") or \
        "necesita la capacidad config" in _block(out, "conf set uc.auto no")
    assert "[uc]\nauto = no" in _block(out, "cat /etc/pyos.conf").replace("\r", "")
    assert "clave o valor no válidos" in out and "nada.de_nada no está definida" in out
    after = out.split("# elevar svc start eventd", 1)[1]
    assert _block(after, "conf get uc.auto").strip() == "no"               # confd lee /etc
    lst = _block(after, "conf list uc.")
    assert "uc.auto = no" in lst and "uc.tipos = S,P" in lst
    assert "EVENTO sys.config.changed uc.auto instalar True" in out
    assert _block(out.split("# elevar vigila", 1)[1], "conf get uc.auto").strip() == "instalar"
    assert "Traceback" not in out


def test_uc_estado():
    out = boot(_image(), ["uc estado"] + elevated("conf set uc.auto no") + ["uc estado", "uc nada", "halt"],
               timeout=60)
    first = _block(out, "uc estado")
    from pyos.tools.mkimage import base_version
    assert "PyOS instalado:  %s (stable), conjunto A" % base_version() in first
    assert "automáticas:     descargar (tipos S,P)" in first
    second = out.split("# elevar conf set uc.auto no", 1)[1]
    assert "automáticas:     no (tipos S,P)" in _block(second, "uc estado")
    assert "uso: uc estado | buscar" in out
