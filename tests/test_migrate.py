"""D5: `pyos migrate` copia /root y /etc de un disco 1.x (imagen real hecha con las
herramientas de PyOS 1.0.1, en tests/data) a un disco 2.0, sin tocar el disco 1.x."""
import gzip
import hashlib

import pytest

from pyos.__main__ import run_machine
from pyos.hal.emulated import ScriptConsole
from pyos.tools import migrate, mkimage
from pathlib import Path

FIXTURE_GZ = Path(__file__).parent / "data" / "pyos-1.0.1-fixture.img.gz"


@pytest.fixture
def fixture_v1(tmp_path):
    """Disco 1.x hecho con mkimage de PyOS 1.0.1 (+ /root, /etc, un .svc, un paquete)."""
    p = tmp_path / "v1.img"
    p.write_bytes(gzip.decompress(FIXTURE_GZ.read_bytes()))
    return p


def test_migrar_desde_1x(tmp_path, capsys, fixture_v1):
    v1 = fixture_v1
    before = hashlib.sha256(v1.read_bytes()).hexdigest()
    v2 = str(tmp_path / "v2.img")
    mkimage.build(v2, size_mb=8)
    assert migrate.main([str(v1), v2]) == 0
    out = capsys.readouterr().out
    assert hashlib.sha256(v1.read_bytes()).hexdigest() == before          # 1.x intacto
    assert "Copiados 6 ficheros" in out
    assert "/etc/svc/ucd.svc (unidad de un servicio de sistema" in out
    assert "servicio fantasma: no existe" in out
    assert "reinstalar con 'pkg install': juego" in out and "look" not in out.split("pkg install")[1]
    con = ScriptConsole(["cat /root/notas.txt", "cat /root/proy/a.py", "cat /etc/hostname",
                         "cat /etc/svc/enabled", "cat /etc/svc/ucd.svc", "uc estado", "halt"])
    run_machine(v2, 16 << 20, lambda: con, max_reboots=1)
    t = con.transcript
    assert "hola desde 1.x" in t and "print(1)" in t and "mi-pc" in t
    en = t.split("# cat /etc/svc/enabled", 1)[1].split("prueba@pyos:", 1)[0]
    assert "ucd" in en and "mio" in en and "fantasma" not in en
    assert "/sbin/ucd.py" in t.split("# cat /etc/svc/ucd.svc", 1)[1].split("prueba@pyos:", 1)[0]
    from pyos.tools.mkimage import base_version
    assert "PyOS instalado:  %s" % base_version() in t


def test_migrate_rechaza_discos_que_no_son(tmp_path, fixture_v1):
    v2 = str(tmp_path / "v2.img")
    mkimage.build(v2, size_mb=8)
    with pytest.raises(migrate.MigrateError, match="ya es un disco de PyOS 2.0"):
        migrate.migrate(v2, v2)
    junk = tmp_path / "x.img"
    junk.write_bytes(b"\xAA" * 4096)
    with pytest.raises(migrate.MigrateError, match="no es un disco de PyOS 1.x"):
        migrate.migrate(str(junk), v2)
    with pytest.raises(migrate.MigrateError, match="no es un disco de PyOS 2.0"):
        migrate.migrate(str(fixture_v1), str(junk))


def test_simular_no_escribe(tmp_path, fixture_v1):
    v2 = tmp_path / "v2.img"
    mkimage.build(str(v2), size_mb=8)
    before = hashlib.sha256(v2.read_bytes()).hexdigest()
    r = migrate.migrate(str(fixture_v1), str(v2), simulate=True)
    assert r["simulated"] and len(r["copied"]) == 6
    assert hashlib.sha256(v2.read_bytes()).hexdigest() == before


def test_discos_uefi_completos(tmp_path, fixture_v1):
    """GPT + FAT con \\pyos\\disk.img dentro, como los de mkuefi (1.x y 2.0)."""
    import subprocess
    if not shutil_which("mcopy") or not shutil_which("sgdisk") or not shutil_which("mkfs.vfat"):
        pytest.skip("faltan mtools/sgdisk/dosfstools")

    def uefi(path, inner):
        fat = str(tmp_path / (path + ".fat"))
        with open(fat, "wb") as f:
            f.truncate(64 << 20)
        subprocess.run(["mkfs.vfat", "-F", "32", fat], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["mmd", "-i", fat, "::/pyos"], check=True)
        subprocess.run(["mcopy", "-i", fat, str(inner), "::/pyos/disk.img"], check=True)
        raw = str(tmp_path / path)
        with open(raw, "wb") as f:
            f.truncate(66 << 20)
        subprocess.run(["sgdisk", "-o", "-n", "1:2048:133119", "-t", "1:ef00", raw], check=True,
                       stdout=subprocess.DEVNULL)
        with open(raw, "r+b") as d, open(fat, "rb") as s:
            d.seek(2048 * 512)
            d.write(s.read())
        return raw
    v2_inner = tmp_path / "inner2.img"
    mkimage.build(str(v2_inner), size_mb=8)
    d1 = uefi("v1-uefi.img", fixture_v1)
    d2 = uefi("v2-uefi.img", v2_inner)
    h1 = hashlib.sha256(open(d1, "rb").read()).hexdigest()
    assert migrate.esp_offset(d1) == 2048 * 512 and migrate.esp_offset(str(fixture_v1)) is None
    r = migrate.migrate_any(d1, d2)
    assert len(r["copied"]) == 6
    assert hashlib.sha256(open(d1, "rb").read()).hexdigest() == h1
    out = tmp_path / "back.img"
    subprocess.run(["mcopy", "-i", "%s@@%d" % (d2, 2048 * 512), "::/pyos/disk.img", str(out)],
                   check=True)
    import time
    from pyos.kernel.fs.pyfs import PyFS
    disk = mkimage.DiskController(str(out))
    try:
        files = {}
        migrate.walk(PyFS(mkimage._mount(disk), time.time, readonly=True), ["root"], files, [])
    finally:
        disk.close()
    assert files["/root/notas.txt"] == b"hola desde 1.x\n"


def shutil_which(n):
    import shutil
    return shutil.which(n)
