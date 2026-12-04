"""pkg2: transacciones, rollback y recuperación tras un corte."""
from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_sec import boot, pkg
from pyos.hal.emulated import elevated  # noqa: E402


def _block(out, cmd):
    return out.split("# " + cmd, 1)[1].split("prueba@pyos:", 1)[0]


def test_actualizar_volver_atras_quitar_y_reinstalar():
    v1 = pkg("demo", [("/usr/local/bin/demo.py", b"def main(a):\n    print('v1')\n"),
                      ("/usr/local/share/demo/viejo.txt", b"solo v1")], "1.0")
    v2 = pkg("demo", [("/usr/local/bin/demo.py", b"def main(a):\n    print('v2')\n")], "2.0")
    img = _image()
    add_files(img, {"/root/v1.pkg": v1, "/root/v2.pkg": v2})
    out = boot(img, [
        *elevated("pkg install /root/v1.pkg"), *elevated("pkg install /root/v2.pkg"), "/usr/local/bin/demo.py",
        "ls /usr/local/share/demo", *elevated("pkg rollback demo"), "/usr/local/bin/demo.py",
        "cat /usr/local/share/demo/viejo.txt", "pkg list", *elevated("pkg rollback demo"),
        *elevated("pkg remove demo"), "ls /usr/local/bin", *elevated("pkg rollback demo"), "pkg list",
        "ls /var/pkg/tx", "halt"], timeout=120)
    assert "v2" in _block(out, "/usr/local/bin/demo.py")
    assert "viejo.txt" not in _block(out, "ls /usr/local/share/demo")   # v2 ya no lo trae
    assert "pkg: demo vuelve a la versión 1.0" in out
    after = out.split("# elevar pkg rollback demo", 1)[1]
    assert "v1" in _block(after, "/usr/local/bin/demo.py") and "solo v1" in after
    assert "demo         1.0" in _block(after, "pkg list")
    assert "no hay una versión anterior de demo" in out          # un solo nivel de deshacer
    assert "desinstalado demo (pkg rollback demo lo reinstala)" in out
    assert "demo.py" not in _block(out, "ls /usr/local/bin")
    last = out.split("# elevar pkg remove demo", 1)[1]
    assert "demo vuelve a la versión 1.0" in last and "demo         1.0" in _block(last, "pkg list")
    assert "stage" not in _block(out, "ls /var/pkg/tx") and "journal" not in _block(out, "ls /var/pkg/tx")
    assert "Traceback" not in out


def test_recuperacion_de_una_transaccion_cortada():
    rec = b"name: corte\nversion: 9\ndescription: x\ndepends: \n/usr/local/bin/corte.py\n"
    complete = {
        "/var/pkg/tx/stage/f0": b"def main(a):\n    print('terminada')\n",
        "/var/pkg/tx/stage/record": rec,
        "/var/pkg/tx/journal": (b"PKGTX 1\nwrite: /var/pkg/tx/stage/f0 /usr/local/bin/corte.py\n"
                                b"db: /var/pkg/tx/stage/record corte\nend\n"),
    }
    img = _image()
    add_files(img, complete)
    out = boot(img, ["pkg list", "/usr/local/bin/corte.py", "halt"], timeout=120)
    assert "completando una operación que quedó a medias" in out
    assert "corte        9" in out and "terminada" in out
    torn = dict(complete)
    torn["/var/pkg/tx/journal"] = b"PKGTX 1\nwrite: /var/pkg/tx/stage/f0 /usr/local/bin/corte.py\n"
    img = _image()
    add_files(img, torn)
    out = boot(img, ["pkg list", "ls /usr/local/bin", "ls /var/pkg/tx", "halt"], timeout=120)
    assert "completando" not in out and "corte" not in _block(out, "pkg list")
    assert "corte.py" not in _block(out, "ls /usr/local/bin")     # sin "end": no se aplicó nada
    assert "stage" not in _block(out, "ls /var/pkg/tx")
