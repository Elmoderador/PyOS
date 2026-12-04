"""SDK (G9): documentación de la ABI al día, plantillas y paquetes hechos con la herramienta."""
import os

from pyos.kernel.version import VERSION
from pyos.tools import mkimage, release, sdk
from tests.sysfuzz import add_files
from tests.test_sec import boot
from tests.uc_harness import T0
from pyos.hal.emulated import elevated  # noqa: E402

DOC = os.path.join(os.path.dirname(__file__), "..", "docs", "SDK.md")


def test_la_tabla_de_syscalls_del_sdk_esta_al_dia():
    assert sdk.syscall_table_md() in open(DOC, encoding="utf-8").read()


def test_plantillas_empaquetadas_y_firmadas_se_instalan_y_funcionan(tmp_path):
    keys = mkimage.BuildKeys.ephemeral(build="pruebas")
    img = str(tmp_path / "p.img")
    mkimage.build(img, size_mb=8, keys=keys, release=mkimage.Release(keys, released=T0))
    sdk.nuevo(str(tmp_path / "hola"), "texto")
    sdk.nuevo(str(tmp_path / "ventana"), "ventana")
    p1 = sdk.empaquetar(str(tmp_path / "hola"), str(tmp_path / "hola.pkg"))
    kf = tmp_path / "dev.key"                       # clave del desarrollador = la de releases de
    release.save_key(str(kf), keys.release[0], keys.release[1])   # prueba (está en el almacén)
    p2 = sdk.firmar(str(tmp_path / "ventana"), str(kf), str(tmp_path / "ventana.pkg"))
    add_files(img, {"/root/hola.pkg": open(p1, "rb").read(), "/root/ventana.pkg": open(p2, "rb").read()})
    out = boot(img, [*elevated("pkg install /root/hola.pkg"), "holamundo SDK", *elevated("pkg install /root/ventana.pkg"),
                     "holaventana", "halt"])
    assert "instalado holamundo 1.0.0 (1 ficheros, sin firma: paquete local)" in out
    assert "hola, SDK (PyOS %s)" % VERSION in out
    assert "instalado holaventana 1.0.0 (1 ficheros, firma verificada: pyos-release-dev)" in out
    assert "holaventana: LOOK no está en marcha" in out          # sin LOOK, error claro
