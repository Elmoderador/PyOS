"""Volúmenes de PyOS 2.0 (ARCHITECTURE_V2 §5.2, decisión D2 (c) y D4 (b)).

- Volumen de DATOS (PyFS escribible), montado en `/`: `/etc`, `/var`, `/root`, `/home`,
  `/tmp`, `/usr/local`... Es el mismo para los conjuntos A y B.
- Volumen de SISTEMA (PyFS de solo lectura sobre un disco verity del conjunto que arrancó),
  con sus directorios `/bin`, `/sbin`, `/lib` y `/usr` montados encima. `/usr/local` vuelve al
  volumen de datos: es donde pkg instala los paquetes opcionales.

Lectura de respaldo: lo que no está en `/bin`, `/sbin`, `/lib` o `/usr/share` del sistema se
busca en `/usr/local/...`, así un programa de un paquete opcional se ejecuta por su nombre y un
`include("/lib/x.py")` de un paquete encuentra su biblioteca. Solo lectura: escribir en esas
rutas sigue dando EROFS.
"""
from ..errors import KError, EXDEV

SYSTEM_DIRS = ("bin", "sbin", "lib", "usr")
LOCAL = "/usr/local"
FALLBACK = {"/bin": "/usr/local/bin", "/sbin": "/usr/local/sbin", "/lib": "/usr/local/lib",
            "/usr/share": "/usr/local/share"}


class SubFS(object):
    """Un subdirectorio de un sistema de archivos visto como sistema de archivos propio."""

    def __init__(self, fs, prefix, tag):
        self.fs = fs
        self.prefix = list(prefix)
        self.name = fs.name
        self.tag = tag
        self.readonly = getattr(fs, "readonly", False)

    def _p(self, parts):
        return self.prefix + list(parts)

    def open(self, parts, flags, owner=None):
        return self.fs.open(self._p(parts), flags, owner)

    def stat(self, parts):
        return self.fs.stat(self._p(parts))

    def readdir(self, parts):
        return self.fs.readdir(self._p(parts))

    def mkdir(self, parts, owner=None):
        return self.fs.mkdir(self._p(parts), owner)

    def meta_chain(self, parts):
        """3.0: como PyFS.meta_chain pero sin los componentes del prefijo."""
        return self.fs.meta_chain(self._p(parts))[len(self.prefix):]

    def set_owner(self, parts, uid=None, perm=None, gid=None):
        return self.fs.set_owner(self._p(parts), uid, perm, gid)

    def rmdir(self, parts):
        return self.fs.rmdir(self._p(parts))

    def unlink(self, parts):
        return self.fs.unlink(self._p(parts))

    def rename(self, a, b):
        return self.fs.rename(self._p(a), self._p(b))

    def sync(self):
        return self.fs.sync()

    def base(self):
        return self.fs


def base_fs(fs):
    return fs.base() if isinstance(fs, SubFS) else fs


def rename_parts(fs, parts):
    return fs._p(parts) if isinstance(fs, SubFS) else list(parts)


def mount_v2(vfs, datafs, sysfs):
    vfs.mount("/", datafs)
    for d in SYSTEM_DIRS:
        vfs.mount("/" + d, SubFS(sysfs, [d], "system"))
    vfs.mount(LOCAL, SubFS(datafs, ["usr", "local"], "data"))
    vfs.fallback = dict(FALLBACK)


def check_same_fs(fa, fb):
    if base_fs(fa) is not base_fs(fb):
        raise KError(EXDEV)
