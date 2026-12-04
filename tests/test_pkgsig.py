"""pkg2 firmado (PYOSPKG 2, SPEC_UC §8.2)."""
import os
import tempfile

import pytest

from pyos.kernel.crypto.manifest import ManifestError, verify_pkgmanifest
from pyos.tools import mkimage
from tests.sysfuzz import add_files
from tests.test_sec import boot
from tests.uc_harness import T0
from pyos.hal.emulated import elevated  # noqa: E402


def _split(blob):
    pos = len(b"PYOSPKG 2\n")
    out = []
    for _ in range(2):
        nl = blob.index(b"\n", pos)
        size = int(blob[pos:nl].split(b" ")[1])
        out.append(blob[nl + 1:nl + 1 + size])
        pos = nl + 1 + size
    return out


def test_manifiesto_de_paquete_firmado():
    keys = mkimage.BuildKeys.ephemeral(build="pruebas")
    ring = {keys.release[0]: {"pubkey": keys.release[2], "channels": ["stable"]}}
    blob = mkimage.pack2({"name": "demo", "version": "1.0", "depends": "a, b"},
                         {"/bin/demo.py": b"x", "/usr/share/demo/d": b"yy"}, keys)
    man, sig = _split(blob)
    m = verify_pkgmanifest(man, sig, ring)
    assert m["depends"] == ["a", "b"] and m["files"][0] == (
        "/bin/demo.py", "2d711642b726b04401627ca9fbac32f5c8530fb1903cc4db02258717921a4881", 1)
    bad = bytearray(man)
    bad[20] ^= 1
    with pytest.raises(ManifestError):
        verify_pkgmanifest(bytes(bad), sig, ring)
    with pytest.raises(ManifestError) as e:
        verify_pkgmanifest(man, sig, {})
    assert "desconocida" in str(e.value)
    for evil in (b"file: /../x sha256=%s size=1" % (b"0" * 64), b"file: /a sha256=zz size=1"):
        m2 = man.replace(b"\nend\n", b"\n" + evil + b"\nend\n")
        with pytest.raises(ManifestError):
            verify_pkgmanifest(m2, keys.sign(m2), ring)


def test_paquete_firmado_manipulado_se_rechaza():
    keys = mkimage.BuildKeys.ephemeral(build="pruebas")
    img = os.path.join(tempfile.mkdtemp(), "p.img")
    mkimage.build(img, size_mb=8, keys=keys, release=mkimage.Release(keys, released=T0))
    good = mkimage.pack2({"name": "hola", "version": "1.0"},
                         {"/bin/hola.py": b"def main(a):\n    print('hola firmado')\n"}, keys)
    tampered = good.replace(b"hola firmado", b"hola troyano")
    man, sig = _split(good)
    badsig = good.replace(man, man.replace(b"version: 1.0", b"version: 9.0"))
    other = mkimage.BuildKeys.ephemeral(build="pruebas")
    foreign = mkimage.pack2({"name": "ajeno", "version": "1.0"}, {"/bin/ajeno.py": b"x"}, other)
    add_files(img, {"/root/good.pkg": good, "/root/t.pkg": tampered, "/root/s.pkg": badsig,
                    "/root/f.pkg": foreign})
    out = boot(img, [*elevated("pkg install /root/t.pkg"), *elevated("pkg install /root/s.pkg"), *elevated("pkg install /root/f.pkg"),
                     *elevated("pkg install /root/good.pkg"), "hola", "halt"])
    assert "no coincide con su hash firmado" in out
    assert "firma: firma no válida" in out
    assert out.count("firma: firma no válida") == 2          # misma key_id, otra clave
    assert "instalado hola 1.0 (1 ficheros, firma verificada: pyos-release-dev)" in out
    assert "hola firmado" in out and "troyano" not in out
