"""VFS: tabla de montaje, resolución de rutas y ficheros abiertos."""


from ..errors import KError, EACCES, EBADF, EBUSY, EINVAL, ENAMETOOLONG, ENOENT, EPERM, EROFS, ESPIPE, EXDEV

O_RDONLY, O_WRONLY, O_RDWR = 0, 1, 2
O_ACCMODE = 3
O_CREAT, O_EXCL, O_TRUNC, O_APPEND = 0x40, 0x80, 0x200, 0x400
O_NONBLOCK = 0x800
SEEK_SET, SEEK_CUR, SEEK_END = 0, 1, 2
MAX_PATH = 1024
MAX_NAME = 58

# 3.0 (C2): permisos al estilo Unix sin grupos: rwx del dueño (bits 6..8) y de los demás (0..2);
# los de grupo se guardan pero no se usan. STICKY en un directorio: solo el dueño de cada entrada
# (o el del directorio) la borra o la mueve. fs.admin se salta todo.
R, W, X = 4, 2, 1
STICKY = 0o1000
DEFAULT_FILE, DEFAULT_DIR = 0o644, 0o755


def in_group(cred, gid):
    """3.0: ¿pertenece `cred` al grupo `gid`? Su grupo propio o uno de sus grupos adicionales."""
    return gid == getattr(cred, "gid", None) or gid in getattr(cred, "groups", ())


def allowed(cred, meta, want):
    """meta = (tipo, uid, permisos[, gid]). ¿Puede `cred` hacer `want` (máscara de R/W/X)?
    Como en Unix: si es el dueño cuentan sus bits; si no, y es del grupo, los del grupo; si
    no, los de los demás (aunque los de los demás den más)."""
    uid, perm = meta[1], meta[2]
    gid = meta[3] if len(meta) > 3 else None
    if cred.uid == uid:
        bits = (perm >> 6) & 7
    elif gid is not None and in_group(cred, gid):
        bits = (perm >> 3) & 7
    else:
        bits = perm & 7
    return bits & want == want


def _privileged(cred):
    return cred is None or "fs.admin" in cred.caps


class FileOps:
    """Operaciones de un fichero abierto. Las subclasses implementan lo que soporten."""
    seekable = True

    def read(self, of, n: int) -> bytes:
        raise KError(EBADF)

    def write(self, of, data: bytes) -> int:
        raise KError(EBADF)

    def size(self) -> int:
        return 0

    def poll(self, of):
        """(listo para leer, listo para escribir, cola de espera). Por defecto, siempre listo."""
        return True, True, None

    def close(self, of) -> None:
        pass


class OpenFile:
    """Descripción de fichero abierto (compartida entre fds heredados)."""

    def __init__(self, ops: FileOps, flags: int, path: str):
        self.ops = ops
        self.flags = flags
        self.path = path
        self.offset = 0
        self.refs = 1

    @property
    def readable(self) -> bool:
        return (self.flags & O_ACCMODE) in (O_RDONLY, O_RDWR)

    @property
    def writable(self) -> bool:
        return (self.flags & O_ACCMODE) in (O_WRONLY, O_RDWR)

    def read(self, n: int) -> bytes:
        if not self.readable:
            raise KError(EBADF, "no abierto para lectura")
        return self.ops.read(self, n)

    def write(self, data: bytes) -> int:
        if not self.writable:
            raise KError(EBADF, "no abierto para escritura")
        return self.ops.write(self, data)

    def seek(self, off: int, whence: int) -> int:
        if not self.ops.seekable:
            raise KError(ESPIPE)
        base = {SEEK_SET: 0, SEEK_CUR: self.offset, SEEK_END: self.ops.size()}.get(whence)
        if base is None or base + off < 0:
            raise KError(EINVAL)
        self.offset = base + off
        return self.offset

    def dup(self) -> "OpenFile":
        self.refs += 1
        return self

    def close(self) -> None:
        self.refs -= 1
        if self.refs == 0:
            self.ops.close(self)


def normpath(path, cwd="/"):
    """Normalización de rutas POSIX propia (sin depender del módulo os del host)."""
    full = path if path.startswith("/") else cwd.rstrip("/") + "/" + path
    out = []
    for part in full.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if out:
                out.pop()
            continue
        out.append(part)
    return "/" + "/".join(out)


def dirname(path):
    head = path.rsplit("/", 1)[0]
    return head or "/"


def basename(path):
    return path.rsplit("/", 1)[-1]


def check_name(name: str) -> None:
    if name in ("", ".", "..") or "/" in name or "\0" in name:
        raise KError(EINVAL, f"nombre inválido: {name!r}")
    if len(name.encode("utf-8")) > MAX_NAME:
        raise KError(ENAMETOOLONG)


class VFS:
    def __init__(self):
        self.mounts: dict = {}
        self.fallback: dict = {}       # 2.0: ruta de solo lectura -> ruta de respaldo (volumes.py)

    def mount(self, mountpoint: str, fs) -> None:
        self.mounts[mountpoint] = fs

    def normalize(self, path: str, cwd: str = "/") -> str:
        if not isinstance(path, str) or not path:
            raise KError(ENOENT)
        if len(path) > MAX_PATH:
            raise KError(ENAMETOOLONG)
        return normpath(path, cwd)

    def resolve(self, path: str, cwd: str = "/"):
        p = self.normalize(path, cwd)
        best = "/"
        for mp in self.mounts:
            if mp != "/" and (p == mp or p.startswith(mp + "/")) and len(mp) > len(best):
                best = mp
        rel = p if best == "/" else p[len(best):]
        return self.mounts[best], [x for x in rel.split("/") if x], p

    def _fallback(self, p):
        for src, dst in self.fallback.items():
            if p == src or p.startswith(src + "/"):
                return dst + p[len(src):]
        return None

    # ------------------------------------------------------------ 3.0: permisos
    def _deny(self, cred, p, what):
        msg = "%s: %s" % (what, p)
        cb = getattr(self, "on_deny", None)
        if cb is not None:
            cb(cred, msg)
        raise KError(EACCES, msg)

    def _check(self, cred, fs, parts, p, target=0, parent=0, sticky=False):
        """Comprueba x en cada directorio del camino, `parent` en el directorio que contiene la
        entrada y `target` en la entrada (si existe). Sin cred o con fs.admin no se comprueba;
        tampoco en volúmenes de solo lectura (todo legible; escribir da EROFS) ni en los que no
        guardan dueño (dev, proc)."""
        if _privileged(cred) or getattr(fs, "readonly", False):
            return None
        chain_of = getattr(fs, "meta_chain", None)
        if chain_of is None:
            return None
        chain = chain_of(parts)
        n = len(parts)
        for i in range(min(len(chain), n)):
            if chain[i][0] != "dir" or not allowed(cred, chain[i], X):
                if chain[i][0] == "dir":
                    self._deny(cred, p, "sin permiso para entrar en una carpeta del camino")
        if parent and len(chain) >= n and n > 0:
            if not allowed(cred, chain[n - 1], parent):
                self._deny(cred, p, "sin permiso de escritura en la carpeta")
            if sticky and len(chain) == n + 1 and chain[n - 1][2] & STICKY:
                if cred.uid not in (chain[n][1], chain[n - 1][1]):
                    self._deny(cred, p, "carpeta con bit pegajoso y la entrada es de otro")
        if target and len(chain) == n + 1 and not allowed(cred, chain[n], target):
            self._deny(cred, p, "permiso denegado")
        return chain

    @staticmethod
    def _owner(cred, perm, fs=None, parts=None):
        """Dueño de lo que se crea. 3.0: un proceso con fs.admin (lo elevado conserva el uid de
        quien lo pidió, D20) que crea algo en una carpeta AJENA y sin bit pegajoso le da el dueño
        de esa carpeta: lo que un administrador instala en /etc o /usr/local sigue siendo del
        sistema. Antes quedaba del usuario, y un programa suyo sin permisos podía cambiarlo
        después (p. ej. añadir raíces TLS de confianza para todos)."""
        if cred is None:
            return None
        uid, gid = cred.uid, getattr(cred, "gid", cred.uid)
        if fs is not None and parts and _privileged(cred):
            chain = fs.meta_chain(parts)
            n = len(parts)
            if len(chain) >= n and chain[n - 1][0] == "dir" and not chain[n - 1][2] & STICKY:
                uid = chain[n - 1][1]
                gid = chain[n - 1][3] if len(chain[n - 1]) > 3 else uid
        return (uid, perm, gid)

    def _open_on(self, fs, parts, p, flags, cred):
        acc = flags & O_ACCMODE
        want = (R if acc != O_WRONLY else 0) | (W if acc != O_RDONLY or flags & O_TRUNC else 0)
        chain = self._check(cred, fs, parts, p, target=want)
        if chain is not None and len(chain) == len(parts) and flags & O_CREAT:
            self._check(cred, fs, parts, p, parent=W | X)          # crear: escribir en la carpeta
        if cred is None or getattr(fs, "meta_chain", None) is None:
            return fs.open(parts, flags)
        return fs.open(parts, flags, self._owner(cred, DEFAULT_FILE, fs, parts))

    def open(self, path, flags, cwd="/", cred=None) -> OpenFile:
        fs, parts, p = self.resolve(path, cwd)
        try:
            return OpenFile(self._open_on(fs, parts, p, flags, cred), flags, p)
        except KError as e:
            alt = self._fallback(p) if e.errno == ENOENT and self.fallback else None
            if alt is None or flags & (O_CREAT | O_TRUNC) or (flags & O_ACCMODE) != O_RDONLY:
                raise
            fs2, parts2, p2 = self.resolve(alt)
            return OpenFile(self._open_on(fs2, parts2, p2, flags, cred), flags, p2)

    def access(self, path, want, cwd="/", cred=None) -> None:
        """3.0: EACCES si `cred` no puede `want` (R/W/X) sobre la ruta (si existe)."""
        fs, parts, p = self.resolve(path, cwd)
        self._check(cred, fs, parts, p, target=want)

    def stat(self, path, cwd="/", cred=None) -> dict:
        fs, parts, p = self.resolve(path, cwd)
        try:
            self._check(cred, fs, parts, p)
            return fs.stat(parts)
        except KError as e:
            alt = self._fallback(p) if e.errno == ENOENT and self.fallback else None
            if alt is None:
                raise
            fs2, parts2, p2 = self.resolve(alt)
            self._check(cred, fs2, parts2, p2)
            return fs2.stat(parts2)

    def readdir(self, path, cwd="/", cred=None) -> list:
        fs, parts, p = self.resolve(path, cwd)
        alt = self._fallback(p) if self.fallback else None
        try:
            self._check(cred, fs, parts, p, target=R)
            entries = fs.readdir(parts)
        except KError as e:
            if alt is None or e.errno != ENOENT:
                raise
            entries = []
            fs2, parts2, _ = self.resolve(alt)
            entries = fs2.readdir(parts2)
            alt = None
        names = {n for n, _ in entries}
        if alt is not None:
            try:
                fs2, parts2, _ = self.resolve(alt)
                for n, t in fs2.readdir(parts2):
                    if n not in names:
                        entries.append((n, t))
                        names.add(n)
            except KError:
                pass
        for mp in self.mounts:
            if mp != "/" and dirname(mp) == p and basename(mp) not in names:
                entries.append((basename(mp), "dir"))
        return sorted(entries)

    def _not_mountpoint(self, p: str) -> None:
        if p in self.mounts:
            raise KError(EBUSY, "es un punto de montaje")

    def mkdir(self, path, cwd="/", cred=None, perm=None) -> None:
        fs, parts, p = self.resolve(path, cwd)
        self._check(cred, fs, parts, p, parent=W | X)
        if (cred is None and perm is None) or getattr(fs, "meta_chain", None) is None:
            fs.mkdir(parts)
        else:
            perm = DEFAULT_DIR if perm is None else perm
            fs.mkdir(parts, (0, perm) if cred is None else self._owner(cred, perm, fs, parts))

    def rmdir(self, path, cwd="/", cred=None) -> None:
        fs, parts, p = self.resolve(path, cwd)
        self._not_mountpoint(p)
        self._check(cred, fs, parts, p, parent=W | X, sticky=True)
        fs.rmdir(parts)

    def unlink(self, path, cwd="/", cred=None) -> None:
        fs, parts, p = self.resolve(path, cwd)
        self._not_mountpoint(p)
        self._check(cred, fs, parts, p, parent=W | X, sticky=True)
        fs.unlink(parts)

    def rename(self, old, new, cwd="/", cred=None) -> None:
        fa, pa, a = self.resolve(old, cwd)
        fb, pb, b = self.resolve(new, cwd)
        self._not_mountpoint(a)
        self._not_mountpoint(b)
        self._check(cred, fa, pa, a, parent=W | X, sticky=True)
        self._check(cred, fb, pb, b, parent=W | X, sticky=True)
        if fa is not fb:
            from .volumes import base_fs, rename_parts
            if base_fs(fa) is not base_fs(fb):
                raise KError(EXDEV)
            base_fs(fa).rename(rename_parts(fa, pa), rename_parts(fb, pb))
            return
        fa.rename(pa, pb)

    def _meta_target(self, path, cwd, cred):
        fs, parts, p = self.resolve(path, cwd)
        if getattr(fs, "readonly", False):
            raise KError(EROFS)
        if getattr(fs, "set_owner", None) is None:
            raise KError(EPERM, "este sistema de archivos no guarda dueños")
        self._check(cred, fs, parts, p)
        return fs, parts, p

    def chmod(self, path, perm, cwd="/", cred=None) -> None:
        fs, parts, p = self._meta_target(path, cwd, cred)
        st = fs.stat(parts)
        if not _privileged(cred) and st.get("uid") != cred.uid:
            self._deny(cred, p, "solo el dueño cambia los permisos")
        fs.set_owner(parts, perm=perm)

    def chown(self, path, uid, cwd="/", cred=None) -> None:
        fs, parts, p = self._meta_target(path, cwd, cred)
        fs.stat(parts)
        fs.set_owner(parts, uid=uid)

    def chgrp(self, path, gid, cwd="/", cred=None) -> None:
        """3.0: el dueño pasa un fichero a uno de SUS grupos; con fs.admin, a cualquiera."""
        fs, parts, p = self._meta_target(path, cwd, cred)
        st = fs.stat(parts)
        if not _privileged(cred):
            if st.get("uid") != cred.uid:
                self._deny(cred, p, "solo el dueño cambia el grupo")
            if not in_group(cred, gid):
                self._deny(cred, p, "no eres del grupo %d" % gid)
        fs.set_owner(parts, gid=gid)

    def sync(self) -> None:
        for fs in self.mounts.values():
            fs.sync()
