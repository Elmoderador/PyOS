"""Migración de PyOS 1.x a 2.0 (decisión D5): un disco 2.0 nuevo y esta herramienta, que copia
/root y /etc del disco 1.x al volumen de datos del disco 2.0.

    python -m pyos migrate DISCO_1X DISCO_2_0 [--simular]

DISCO_* puede ser la imagen de PyOS (disk.img) o el disco UEFI completo en bruto (.img, el que
genera mkuefi). Para .vdi/.vhdx/.vmdk, conviértelos antes con `qemu-img convert -O raw`.

Garantías:
  * El disco 1.x se abre en SOLO LECTURA (el fichero se abre "rb" y el sistema de archivos se
    monta con readonly=True): la herramienta no puede modificarlo. La línea 1.x queda intacta.
  * En el disco 2.0 solo escribe dentro de /root y /etc del volumen de DATOS; la zona de
    arranque y el volumen de sistema (firmados y verificados) no se tocan.
  * Política de /etc: los ficheros de configuración del usuario pasan tal cual; las unidades
    de servicio de SISTEMA de la 2.0 (/etc/svc/<servicio>.svc de los servicios de
    /lib/pyos/services) se quedan las de la 2.0, porque las de 1.x no tienen capacidades ni
    comprobación de salud; /etc/svc/enabled se fusiona (los de la 2.0 primero, después los
    servicios de 1.x que existan en el disco nuevo). Lo que no se copia se informa.
  * Lo que NO migra: programas y paquetes instalados en 1.x (en 2.0, /bin, /sbin, /lib y /usr
    son del sistema verificado; los del usuario van a /usr/local con `pkg`): se listan para
    reinstalarlos.
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time

from ..hal.emulated import SECTOR
from ..kernel.errors import KError
from ..kernel.fs.buffercache import BufferCache
from ..kernel.fs.pyfs import BLOCK, PyFS
from ..kernel.update import bootfmt
from ..boot.bootrecord import BootRecord, BootRecordError
from . import mkimage
from .mkimage import DiskController

MAX_FILE = 16 * 1024 * 1024
TREES = ("root", "etc")


class MigrateError(Exception):
    pass


class ReadOnlyDisk(object):
    """Disco de solo lectura: cualquier escritura es un error (nunca debería ocurrir)."""

    def __init__(self, path):
        self._f = open(path, "rb")
        self._f.seek(0, 2)
        size = self._f.tell()
        if size % SECTOR:
            raise MigrateError("%s: el tamaño no es múltiplo de 512" % path)
        self.sectors = size // SECTOR

    def read(self, lba, n):
        if lba < 0 or n < 0 or lba + n > self.sectors:
            raise MigrateError("lectura fuera del disco 1.x (lba %d)" % lba)
        self._f.seek(lba * SECTOR)
        return self._f.read(n * SECTOR)

    def write(self, lba, data):
        raise MigrateError("intento de escribir en el disco 1.x (no debería ocurrir)")

    def flush(self):
        pass

    def close(self):
        self._f.close()


def open_v1(path):
    disk = ReadOnlyDisk(path)
    try:
        head = disk.read(0, 1)
        try:
            is_v2 = bootfmt.read_record(disk)[0] is not None
        except Exception:                          # disco diminuto: no llega a la copia (LBA 63)
            is_v2 = False
        if is_v2:
            raise MigrateError("%s ya es un disco de PyOS 2.0" % path)
        try:
            rec = BootRecord.unpack(head)
        except BootRecordError as e:
            raise MigrateError("%s no es un disco de PyOS 1.x: %s" % (path, e))
        nblocks = (disk.sectors - rec.fs_lba) * SECTOR // BLOCK
        fs = PyFS(BufferCache(disk, rec.fs_lba, BLOCK, nblocks), time.time, readonly=True)
    except Exception:
        disk.close()
        raise
    return disk, fs


def _read(fs, parts):
    f = fs.open(parts, 0)
    out = []
    off = 0
    try:
        while True:
            b = fs.read(f.ino, off, 65536)
            if not b:
                break
            out.append(b)
            off += len(b)
    finally:
        f.close(None)
    return b"".join(out)


def walk(fs, parts, out, skipped):
    try:
        entries = fs.readdir(parts)
    except KError:
        return
    for name, typ in sorted(entries):
        p = parts + [name]
        if typ == "dir":
            walk(fs, p, out, skipped)
        elif typ == "file":
            st = fs.stat(p)
            if st["size"] > MAX_FILE:
                skipped.append(("/" + "/".join(p), "más de 16 MiB"))
                continue
            out["/" + "/".join(p)] = _read(fs, p)
        else:
            skipped.append(("/" + "/".join(p), "tipo %s" % typ))


def _system_services():
    """Servicios de sistema de la 2.0 (sus unidades en /etc/svc son las de la 2.0)."""
    names = set()
    text = mkimage.system_files().get("/lib/pyos/services", b"").decode()
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            names.add(line.split()[0])
    return names


def plan(v1_files, v2_files, system_services):
    """Qué se escribe en el disco 2.0. Devuelve (escribir {ruta: bytes}, conservadas [(ruta,
    motivo)])."""
    write, kept = {}, []
    for path, data in sorted(v1_files.items()):
        if path.startswith("/etc/svc/") and path.endswith(".svc") and \
                path[9:-4] in system_services and path in v2_files:
            if v2_files[path] != data:
                kept.append((path, "unidad de un servicio de sistema: se queda la de la 2.0"))
            continue
        if path == "/etc/svc/enabled":
            new = [l.strip() for l in v2_files.get(path, b"").decode().splitlines() if l.strip()]
            for l in data.decode("utf-8", "replace").splitlines():
                l = l.strip()
                if l and l not in new:
                    if "/etc/svc/%s.svc" % l in v2_files or "/etc/svc/%s.svc" % l in v1_files:
                        new.append(l)
                    else:
                        kept.append((path, "servicio %s: no existe en el disco nuevo" % l))
            write[path] = ("\n".join(new) + "\n").encode()
            continue
        write[path] = data
    return write, kept


def migrate(v1_path, v2_path, simulate=False):
    disk1, fs1 = open_v1(v1_path)
    try:
        v1_files, skipped = {}, []
        for t in TREES:
            walk(fs1, [t], v1_files, skipped)
        pkgs = []
        try:
            pkgs = sorted(n for n, typ in fs1.readdir(["var", "pkg", "db"])
                          if typ == "file" and n not in mkimage.DEFAULT_PACKAGES)
        except KError:
            pass
    finally:
        disk1.close()
    disk2 = DiskController(v2_path)
    try:
        try:
            rec, _ = bootfmt.read_record(disk2)
        except Exception:                          # disco diminuto o ilegible
            rec = None
        if rec is None:
            raise MigrateError("%s no es un disco de PyOS 2.0 (créalo con mkuefi o mkimage)"
                               % v2_path)
        fs2 = PyFS(mkimage._mount(disk2), time.time, readonly=simulate)
        v2_files = {}
        for t in TREES:
            walk(fs2, [t], v2_files, [])
        write, kept = plan(v1_files, v2_files, _system_services())
        if not simulate:
            for path, data in sorted(write.items()):
                mkimage.install_file(fs2, path, data)
            fs2.unmount()
    finally:
        disk2.close()
    return {"copied": sorted(write), "kept_v2": kept, "skipped": skipped, "packages": pkgs,
            "bytes": sum(len(d) for d in write.values()), "simulated": simulate}


# --------------------------------------------------------------- discos UEFI completos
def esp_offset(path):
    """Si `path` es un disco UEFI de PyOS (GPT con la partición EFI), devuelve el byte donde
    empieza la partición; si no, None."""
    with open(path, "rb") as f:
        f.seek(512)
        hdr = f.read(92)
        if hdr[:8] != b"EFI PART":
            return None
        entries_lba, = struct.unpack_from("<Q", hdr, 72)
        f.seek(entries_lba * 512)
        ent = f.read(128)
        first, = struct.unpack_from("<Q", ent, 32)
        return first * 512 if first else None


def _mtools(args):
    try:
        subprocess.run(args, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError:
        raise MigrateError("hacen falta las mtools (mcopy) para leer discos UEFI completos")
    except subprocess.CalledProcessError as e:
        raise MigrateError("mtools: %s" % e.stderr.decode("utf-8", "replace").strip())


def migrate_any(v1_path, v2_path, simulate=False):
    """Como migrate(), pero acepta también discos UEFI completos (.img en bruto: GPT + FAT con
    \\pyos\\disk.img dentro). El de 1.x se extrae a una copia temporal (el original solo se
    lee); el de 2.0 se extrae, se migra y se vuelve a escribir en su sitio."""
    tmp = tempfile.mkdtemp(prefix="pyos-migrate-")
    try:
        off1 = esp_offset(v1_path)
        if off1 is not None:
            src = os.path.join(tmp, "v1.img")
            _mtools(["mcopy", "-n", "-i", "%s@@%d" % (v1_path, off1), "::/pyos/disk.img", src])
            os.chmod(src, 0o400)
            v1_path = src
        off2 = esp_offset(v2_path)
        if off2 is None:
            return migrate(v1_path, v2_path, simulate)
        dst = os.path.join(tmp, "v2.img")
        _mtools(["mcopy", "-n", "-i", "%s@@%d" % (v2_path, off2), "::/pyos/disk.img", dst])
        r = migrate(v1_path, dst, simulate)
        if not simulate:
            _mtools(["mcopy", "-o", "-i", "%s@@%d" % (v2_path, off2), dst, "::/pyos/disk.img"])
        return r
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def report_text(r):
    lines = ["%s %d ficheros de /root y /etc (%d bytes)" % (
        "Se copiarían" if r["simulated"] else "Copiados", len(r["copied"]), r["bytes"])]
    for p, why in r["kept_v2"]:
        lines.append("  conservado de la 2.0: %s (%s)" % (p, why))
    for p, why in r["skipped"]:
        lines.append("  no copiado: %s (%s)" % (p, why))
    if r["packages"]:
        lines.append("Paquetes instalados en 1.x que hay que reinstalar con 'pkg install': " +
                     ", ".join(r["packages"]))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pyos migrate",
                                 description="copia /root y /etc de un disco 1.x a uno 2.0")
    ap.add_argument("v1", help="disco o imagen de PyOS 1.x (solo se lee)")
    ap.add_argument("v2", help="disco o imagen de PyOS 2.0 recién creado")
    ap.add_argument("--simular", action="store_true", help="no escribir; solo informar")
    a = ap.parse_args(argv)
    try:
        r = migrate_any(a.v1, a.v2, a.simular)
    except (MigrateError, OSError, KError) as e:
        print("migrate: %s" % e, file=sys.stderr)
        return 1
    print(report_text(r))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
