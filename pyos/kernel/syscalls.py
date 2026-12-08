"""Tabla de llamadas al sistema (vector 0x80).

Convención: un entero negativo como resultado significa -errno.
Todos los argumentos que vienen de usuario se validan aquí.
"""

from .errors import (KError, EBADF, EFAULT, EINTR, EINVAL, EMFILE, ENOSYS, ENOTDIR, EPERM,  # noqa: F401
                     ESRCH, EFBIG, EBUSY, EACCES)
from .proc.loader import COMPILE_MAX
from .fs.pipe import Pipe, PipeReader, PipeWriter
from .fs.vfs import O_RDONLY, O_RDWR, O_WRONLY, FileOps, OpenFile
from .mm.vmm import PROT_EXEC, PROT_READ, PROT_WRITE
from .version import VERSION
from .ipc import channels as _chan
from . import caps as _caps
from .proc.process import CATCHABLE, SIGINT, SIGKILL, SIGTERM, Block, ProcessExit, Yield

MAX_IO = 1 << 20
MAX_FD = 64
MAX_GROUPS = 32           # 3.0: grupos adicionales de un proceso
_TABLE: dict = {}
_SINCE: dict = {}          # número -> versión de la ABI que la introdujo
_CAPS: dict = {}           # número -> capacidad necesaria (caps.py), si la hay
FIRST_V2 = 80              # las de la 1.x son 0..79 y no cambian
FIRST_V3 = 114             # 3.0: usuarios, permisos, auditoría
FIRST_V4 = 128             # 4.0: cortafuegos (PyNet)


def build_table() -> dict:
    return dict(_TABLE)


def required_caps() -> dict:
    return dict(_CAPS)


def syscall(num: int, name: str, cap=None):
    def deco(fn):
        if num in _TABLE:
            raise RuntimeError(f"syscall duplicada {num}")
        if any(entry[0] == name for entry in _TABLE.values()):
            raise RuntimeError(f"nombre de syscall duplicado {name}")
        _TABLE[num] = (name, fn)
        _SINCE[num] = 1 if num < FIRST_V2 else 2 if num < FIRST_V3 else 3 if num < FIRST_V4 else 4
        if cap is not None:
            _CAPS[num] = cap
        return fn
    return deco


# ---------------------------------------------------------------- validación
def _int(v, lo=None, hi=None) -> int:
    if type(v) is not int:
        raise KError(EINVAL)
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        raise KError(EINVAL)
    return v


def _deny(k, p, what, err=EPERM):
    """3.0: niega, deja constancia en la auditoría y lanza el error."""
    k.audit.record("denegado", p, what)
    raise KError(err, what)


def _may_touch(p, q):
    """3.0: un proceso puede actuar sobre otro del mismo usuario; sobre los demás, con proc.admin."""
    return q.uid == p.uid or _caps.PROC_ADMIN in p.caps


def _seal(p):
    return {"pid": p.pid, "uid": p.uid, "sid": p.sid, "caps": sorted(p.caps)}


def _tty_check(k, p):
    """3.0: la consola en primer plano solo la cambia su sesión (o login/authd con `auth`)."""
    if k.tty.sid and p.sid != k.tty.sid and _caps.AUTH not in p.caps:
        _deny(k, p, "cambiar el primer plano de una consola de otra sesión")


def _str(v, maxlen=4096) -> str:
    if type(v) is not str or len(v) > maxlen or "\0" in v:
        raise KError(EINVAL)
    return v


def _bytes(v) -> bytes:
    if isinstance(v, str):
        v = v.encode("utf-8")
    if not isinstance(v, (bytes, bytearray)) or len(v) > MAX_IO:
        raise KError(EINVAL)
    return bytes(v)


def _fd(p, fd) -> OpenFile:
    of = p.fds.get(_int(fd, 0, MAX_FD - 1))
    if of is None:
        raise KError(EBADF)
    return of


# ---------------------------------------------------------------- procesos
@syscall(0, "exit")
def sys_exit(k, p, status=0):
    raise ProcessExit(_int(status) & 0xFF)


@syscall(1, "spawn")
def sys_spawn(k, p, path, argv=None, fdmap=None, cwd=None, pgid=None, caps=None, uid=None,
              newsid=False, groups=None, limits=None):
    """pgid (2.0): None = el grupo del padre; 0 = grupo nuevo; n = unirse al grupo n.
    caps (2.0): None = las del padre; lista = solo esas (deben estar entre las del padre).
    uid (3.0): lanzar como otro usuario (solo con `auth`: login y authd); newsid: sesión nueva.
    groups (3.0): grupos adicionales del hijo; sin `auth`, solo de entre los propios.
    limits (3.0): {"mem": bytes, "cpu": s}, límites del hijo desde el principio (como setrlimit:
    solo más bajos que los propios). Así svcd lanza un servicio con límites y con su usuario sin
    fork."""
    if caps is not None:
        if not isinstance(caps, (list, tuple)) or len(caps) > _caps.MAX_CAPS:
            raise KError(EINVAL)
        caps = frozenset(_str(c, _caps.MAX_NAME) for c in caps)
        if not caps <= p.caps:
            _deny(k, p, "spawn con capacidades que no tiene: %s" % ",".join(sorted(caps - p.caps)))
    if uid is not None:
        uid = _int(uid, 0, 65535)
        if uid != p.uid and _caps.AUTH not in p.caps:
            _deny(k, p, "spawn como otro usuario (uid %d) sin la capacidad auth" % uid)
    if groups is not None:
        if not isinstance(groups, (list, tuple)) or len(groups) > MAX_GROUPS:
            raise KError(EINVAL)
        groups = [_int(g, 0, 65535) for g in groups]
        if _caps.AUTH not in p.caps and not set(groups) <= set(p.groups):
            _deny(k, p, "spawn con grupos que no tiene: %s" %
                  ",".join(str(g) for g in sorted(set(groups) - set(p.groups))))
    limits = _spawn_limits(p, limits)
    path = _str(path)
    argv = [path] if argv is None else argv
    if not isinstance(argv, (list, tuple)) or not argv or len(argv) > 128:
        raise KError(EINVAL)
    argv = [_str(a) for a in argv]
    cwd = p.cwd if cwd is None else k.vfs.normalize(_str(cwd), p.cwd)
    image, lib = _prepare_image(k, p, path, cwd)       # 2.0: compilar por pasos, antes de los fd
    if fdmap is None:
        fdmap = {i: i for i in (0, 1, 2) if i in p.fds}
    if not isinstance(fdmap, dict) or len(fdmap) > MAX_FD:
        raise KError(EINVAL)
    fds = {}
    for cfd, pfd in fdmap.items():
        _int(cfd, 0, MAX_FD - 1)
        of = _fd(p, pfd)
        fds[cfd] = of
    for of in fds.values():
        of.dup()
    try:
        return k.spawn(p, path, argv, fds, cwd, None if pgid is None else _int(pgid, 0),
                       image, lib, caps, uid, bool(newsid), groups, limits).pid
    except BaseException:
        for of in fds.values():
            of.close()
        raise


def _spawn_limits(p, limits):
    if limits is None:
        return None
    if not isinstance(limits, dict) or len(limits) > 2:
        raise KError(EINVAL)
    out = {}
    for res, value in limits.items():
        res = _str(res, 8)
        if res not in ("mem", "cpu"):
            raise KError(EINVAL, "recurso desconocido: %s" % res)
        value = _int(value, 1 << 20, 1 << 40) if res == "mem" else _int(value, 1, 1 << 30)
        cur = p.rlimits.get(res)
        if cur is not None and value > cur:
            raise KError(EPERM, "solo se puede bajar el límite (%s)" % res)
        out[res] = value
    return out


@syscall(2, "waitpid")
def sys_waitpid(k, p, pid=-1, nohang=False):
    return k.reap(p, _int(pid, -1), bool(nohang))


@syscall(3, "getpid")
def sys_getpid(k, p):
    return p.pid


@syscall(4, "getppid")
def sys_getppid(k, p):
    return p.ppid


@syscall(5, "kill")
def sys_kill(k, p, pid, sig=SIGTERM):
    """kill(pid, sig); con pid < 0, a todo el grupo de procesos -pid (2.0). init no recibe."""
    pid = _int(pid)
    if _int(sig) not in (SIGINT, SIGKILL, SIGTERM):
        raise KError(EINVAL)
    if pid < 0:
        if pid == -1:
            # el grupo de init: ahí están sus hijos (shell, supervisor...). No hay "matar todo".
            raise KError(EPERM, "no se puede señalar al grupo de init")
        members = k.ptable.group(-pid)
        if not members:
            raise KError(ESRCH)
        targets = [q for q in members if q.pid != 1]
        if not targets:
            raise KError(EPERM, "init ignora señales")
        targets = [q for q in targets if _may_touch(p, q)]      # 3.0: solo los propios
        if not targets:
            _deny(k, p, "señal al grupo %d, que es de otro usuario" % -pid)
        for q in targets:
            k.send_signal(q, sig)
        return 0
    target = k.procs.get(pid)
    if target is None or pid == 0:
        raise KError(ESRCH)
    if pid == 1:
        raise KError(EPERM, "init ignora señales")
    if not _may_touch(p, target):
        _deny(k, p, "señal %d al pid %d (uid %d)" % (sig, pid, target.uid))
    k.send_signal(target, sig)
    return 0


@syscall(6, "sleep")
def sys_sleep(k, p, ms):
    return k.sleep(p, _int(ms, 0, 3600000))


@syscall(7, "yield")
def sys_yield(k, p):
    k.sched.need_resched = True
    return 0


@syscall(8, "fork")
def sys_fork(k, p):
    return k.fork(p)


@syscall(9, "exec")
def sys_exec(k, p, path, argv=None):
    path = _str(path)
    argv = [path] if argv is None else argv
    if not isinstance(argv, (list, tuple)) or not argv or len(argv) > 128:
        raise KError(EINVAL)
    argv = [_str(a) for a in argv]
    image, lib = _prepare_image(k, p, path, p.cwd)     # 2.0: compilar por pasos
    k.exec(p, path, argv, image, lib)
    return None     # no vuelve: la imagen del proceso ha sido sustituida


# ---------------------------------------------------------------- ficheros
@syscall(10, "open")
def sys_open(k, p, path, flags=O_RDONLY):
    of = k.vfs.open(_str(path), _int(flags, 0, 0xFFFF), p.cwd, cred=p)
    fd = p.alloc_fd(of, 0, MAX_FD)
    if fd < 0:
        of.close()
        raise KError(EMFILE)
    return fd


@syscall(11, "close")
def sys_close(k, p, fd):
    of = _fd(p, fd)
    del p.fds[fd]
    of.close()
    return 0


@syscall(12, "read")
def sys_read(k, p, fd, n):
    return _fd(p, fd).read(_int(n, 0, MAX_IO))


@syscall(13, "write")
def sys_write(k, p, fd, data):
    return _fd(p, fd).write(_bytes(data))


@syscall(14, "lseek")
def sys_lseek(k, p, fd, off, whence=0):
    return _fd(p, fd).seek(_int(off), _int(whence, 0, 2))


@syscall(15, "pipe")
def sys_pipe(k, p):
    pipe = Pipe(k)
    r = OpenFile(PipeReader(pipe), O_RDONLY, "pipe:[r]")
    w = OpenFile(PipeWriter(pipe), O_WRONLY, "pipe:[w]")
    rfd = p.alloc_fd(r, 0, MAX_FD)
    wfd = p.alloc_fd(w, 0, MAX_FD) if rfd >= 0 else -1
    if wfd < 0:
        if rfd >= 0:
            del p.fds[rfd]
        r.close()
        w.close()
        raise KError(EMFILE)
    return (rfd, wfd)


@syscall(16, "dup2")
def sys_dup2(k, p, old, new):
    of = _fd(p, old)
    new = _int(new, 0, MAX_FD - 1)
    if new == old:
        return new
    if new in p.fds:
        p.fds.pop(new).close()
    p.fds[new] = of.dup()
    return new


@syscall(17, "stat")
def sys_stat(k, p, path):
    return k.vfs.stat(_str(path), p.cwd, cred=p)


@syscall(18, "readdir")
def sys_readdir(k, p, path):
    return [tuple(e) for e in k.vfs.readdir(_str(path), p.cwd, cred=p)]


@syscall(19, "mkdir")
def sys_mkdir(k, p, path, perm=None):
    """perm (3.0): permisos de la carpeta nueva (por defecto 755)."""
    k.vfs.mkdir(_str(path), p.cwd, cred=p, perm=None if perm is None else _int(perm, 0, 0o1777))
    return 0


@syscall(20, "rmdir")
def sys_rmdir(k, p, path):
    k.vfs.rmdir(_str(path), p.cwd, cred=p)
    return 0


@syscall(21, "unlink")
def sys_unlink(k, p, path):
    k.vfs.unlink(_str(path), p.cwd, cred=p)
    return 0


@syscall(22, "rename")
def sys_rename(k, p, old, new):
    k.vfs.rename(_str(old), _str(new), p.cwd, cred=p)
    return 0


@syscall(23, "chdir")
def sys_chdir(k, p, path):
    target = k.vfs.normalize(_str(path), p.cwd)
    if k.vfs.stat(target, cred=p)["type"] != "dir":
        raise KError(ENOTDIR)
    k.vfs.access(target, 1, cred=p)                 # 3.0: entrar necesita x
    p.cwd = target
    return 0


@syscall(24, "getcwd")
def sys_getcwd(k, p):
    return p.cwd


@syscall(25, "sync")
def sys_sync(k, p):
    k.vfs.sync()
    return 0


@syscall(26, "statfs")
def sys_statfs(k, p, path=None):
    """Sin ruta: el volumen de datos (como en la 1.x). Con ruta (2.0): el volumen que la
    contiene, con "volume" = "data" | "system" y "readonly"."""
    if path is None:
        return k.rootfs.statfs()
    from .fs.volumes import base_fs
    fs, _, _ = k.vfs.resolve(_str(path), p.cwd)
    base = base_fs(fs)
    if not hasattr(base, "statfs"):
        raise KError(EINVAL, "ese sistema de archivos no tiene estadísticas")
    st = dict(base.statfs())
    st["volume"] = "system" if base is k.sysfs else ("data" if base is k.rootfs else base.name)
    st["readonly"] = bool(getattr(base, "readonly", False))
    return st


# ---------------------------------------------------------------- memoria
def _prot(v) -> int:
    v = _int(v, 0, 7)
    return v & (PROT_READ | PROT_WRITE | PROT_EXEC)


@syscall(30, "sbrk")
def sys_sbrk(k, p, incr):
    return p.aspace.sbrk(_int(incr, -(1 << 30), 1 << 30))


@syscall(31, "mmap")
def sys_mmap(k, p, length, prot=PROT_READ | PROT_WRITE):
    length = _int(length, 1, 1 << 30)
    addr = p.aspace.find_free(length)
    p.aspace.map(addr, length, _prot(prot), "anon")
    return addr


@syscall(32, "munmap")
def sys_munmap(k, p, addr, length):
    p.aspace.unmap(_int(addr, 0), _int(length, 1))
    return 0


@syscall(33, "mprotect")
def sys_mprotect(k, p, addr, length, prot):
    p.aspace.protect(_int(addr, 0), _int(length, 1), _prot(prot))
    return 0


@syscall(34, "peek")
def sys_peek(k, p, addr, n):
    return p.aspace.read(_int(addr), _int(n, 0, MAX_IO))


@syscall(35, "poke")
def sys_poke(k, p, addr, data):
    p.aspace.write(_int(addr), _bytes(data))
    return 0


# ---------------------------------------------------------------- sistema
@syscall(40, "uptime")
def sys_uptime(k, p, precise=False):
    """Milisegundos desde el arranque. precise=True: microsegundos (para medir latencias
    por debajo del milisegundo). Ambos salen del reloj monótono: antes los milisegundos
    contaban ticks, que se cobran al sondear el temporizador y tras una syscall larga
    llegaban tarde (o se perdían)."""
    if precise is True:                       # nunca la verdad de un objeto del usuario
        return int(k.clock() * 1000000)
    return int(k.clock() * 1000)


@syscall(41, "time")
def sys_time(k, p):
    return k.m.wall()


@syscall(42, "uname")
def sys_uname(k, p):
    import sys
    return ("PyOS", "pyos", VERSION, "CPython " + sys.version.split()[0], k.m.kind)


@syscall(43, "dmesg")
def sys_dmesg(k, p):
    return k.log.dump()


@syscall(44, "setfg")
def sys_setfg(k, p, pids):
    if not isinstance(pids, (list, tuple)) or len(pids) > MAX_FD:
        raise KError(EINVAL)
    fg = {_int(x, 1) for x in pids}
    _tty_check(k, p)
    for pid in fg:                                  # 3.0: solo procesos de la propia sesión
        q = k.procs.get(pid)
        if q is not None and q.sid != p.sid and _caps.AUTH not in p.caps:
            _deny(k, p, "poner en primer plano el pid %d, de otra sesión" % pid)
    k.tty.fg = fg
    return 0


@syscall(46, "signal")
def sys_signal(k, p, sig, handler):
    sig = _int(sig)
    if sig not in CATCHABLE:
        raise KError(EINVAL, "señal no capturable")
    from .cpu.vm import VMFunction
    if handler is None or handler == "default":
        p.sighandlers.pop(sig, None)
    elif handler == "ignore" or type(handler) is VMFunction:
        p.sighandlers[sig] = handler
    else:
        raise KError(EINVAL)
    return 0


@syscall(47, "hwinfo")
def sys_hwinfo(k, p):
    return dict(k.m.info())


@syscall(48, "pycompile")
def sys_pycompile(k, p, source, filename="<stdin>"):
    """Compila código Python a la PVM y lo devuelve como función ejecutable.

    Si el código es una sola expresión, guarda su valor en `_` (modo REPL).
    Devuelve (función, es_expresión) o {"error": mensaje} si no compila.

    2.0: se compila por pasos (la syscall cede la CPU entre ellos y se reanuda); el resultado
    es el mismo. Una señal la interrumpe (EINTR).
    """
    from .cpu.chunkparse import TooBig
    from .cpu.compiler import CompileError
    from .cpu.vm import VMFunction
    arg = source
    job = k.compiler.resume(p, source)          # reintento: ya validado y codificado
    if job is None or type(filename) is not str or job.key[1] != filename:
        source = _str(source, 1 << 20)
        if len(source) > COMPILE_MAX:              # caracteres: por debajo del tope en bytes
            raise KError(EFBIG, "se compilan como mucho %d caracteres" % COMPILE_MAX)
        filename = _str(filename, 256)
        data = source.encode("utf-8") if filename.startswith("/") else source
    else:
        data = job.src
    if filename.startswith("/"):              # fichero (include, scripts): caché SHA-256 del cargador
        try:
            code = k.compiler.compile_cached(p, data, filename, arg=arg)
            return (VMFunction(code, p.globals, (), {}, ()), False)
        except KError as e:
            if e.errno == EINTR:
                raise
            return {"error": str(e.args[1]) if len(e.args) > 1 else str(e)}
    try:
        code, is_expr = k.compiler.compile_repl(p, source, filename)
    except SyntaxError as e:
        return {"error": "%s, línea %s: %s" % (filename, e.lineno, e.msg)}
    except CompileError as e:
        return {"error": str(e)}
    except TooBig as e:
        raise KError(EFBIG, str(e))
    return (VMFunction(code, p.globals, (), {}, ()), is_expr)


def _prepare_image(k, p, path, cwd):
    """Antes de exec/spawn: lee el programa y libpy una vez y los compila por pasos (Yield
    entre turnos). Devuelve (bytes del programa, bytes de libpy), que la carga usará tal cual.
    Lo que no cabe en el tope de compilación se deja a la carga, que da EFBIG."""
    from .proc.image import LIBPY
    abspath = k.vfs.normalize(path, cwd)
    k.vfs.access(abspath, 4, cred=p)                 # 3.0: ejecutar exige poder leerlo
    prep = getattr(p, "exec_prep", None)
    if prep is None or prep[0] != abspath:
        p.exec_prep = None
        image = k.image_loader.read_file(abspath, cwd)
        lib = k.image_loader.read_file(LIBPY)
        prep = p.exec_prep = (abspath, image, lib)
    _, image, lib = prep
    try:
        if len(lib) <= COMPILE_MAX:
            k.compiler.compile_cached(p, lib, LIBPY)
        if len(image) <= COMPILE_MAX:
            k.compiler.compile_cached(p, image, abspath)
    except (Yield, Block):
        raise                                  # sigue en curso: se conservan los bytes
    except BaseException:
        p.exec_prep = None
        raise
    p.exec_prep = None
    return image, lib


@syscall(49, "kbdlayout")
def sys_kbdlayout(k, p, layout=None):
    if k.kbd is None:
        raise KError(19, "no hay teclado PS/2 (consola serie o emulada)")
    if layout is not None:
        from .drivers.ps2kbd import LAYOUTS
        if _str(layout, 8) not in LAYOUTS:
            raise KError(EINVAL)
        k.kbd.set_layout(layout)
        k.log("teclado: distribución cambiada a '%s'" % layout)
    return k.kbd.layout_name


@syscall(50, "lx_available")
def sys_lx_available(k, p):
    return k.linux.available()


@syscall(51, "lx_spawn", cap=_caps.LX)
def sys_lx_spawn(k, p, argv):
    if not isinstance(argv, (list, tuple)) or not argv or len(argv) > 256:
        raise KError(EINVAL)
    try:
        return k.linux.spawn(p, [_str(a) for a in argv])
    except OSError as e:
        raise KError(e.errno or 2, str(e))


@syscall(52, "lx_read")
def sys_lx_read(k, p, h, n=4096):
    return k.linux.read(p, _int(h, 1), _int(n, 1, MAX_IO))


@syscall(53, "lx_write")
def sys_lx_write(k, p, h, data):
    return k.linux.write(p, _int(h, 1), _bytes(data))


@syscall(54, "lx_wait")
def sys_lx_wait(k, p, h, nohang=False):
    return k.linux.wait(p, _int(h, 1), bool(nohang))


@syscall(55, "lx_kill")
def sys_lx_kill(k, p, h):
    return k.linux.kill(p, _int(h, 1))


@syscall(56, "lx_close")
def sys_lx_close(k, p, h):
    return k.linux.close_stdin(p, _int(h, 1))


@syscall(57, "ttyctl")
def sys_ttyctl(k, p, op, arg=None):
    """Control de la consola: raw on/off, lectura sin bloqueo, tamaño en celdas."""
    op = _str(op, 16)
    if op == "raw":
        # arg: True | False | "nosig" (LOOK) | "edit" (editor de línea de la shell, 2.0)
        if k.tty.secure_pid is not None and k.tty.secure_pid != p.pid:
            raise KError(EBUSY, "authd está pidiendo una contraseña")
        if not k.tty.may_read(p):          # 3.0: el modo de la consola es cosa de su sesión
            _deny(k, p, "cambiar el modo de la consola de otra sesión")
        k.tty.set_raw(p.pid, bool(arg), isig=arg not in ("nosig", "edit"), keep=(arg == "edit"))
        return 0
    if op == "fg":
        return sorted(q.pid for q in k.tty.foreground())
    if op == "pgrp":
        return k.tty.fg_pgid
    if op == "read":
        if k.tty.raw_owner != p.pid:
            raise KError(EINVAL, "la consola no está en modo crudo")
        return k.tty.read_nowait(_int(1 if arg is None else arg, 1, MAX_IO))
    if op == "size":
        return p.winsize if p.winsize is not None else k.tty.size()
    if op == "winsize":
        # Tamaño de terminal virtual (ventana de LOOK) que heredan los hijos de este proceso.
        if arg is None:
            p.winsize = None
            return 0
        if not isinstance(arg, (tuple, list)) or len(arg) != 2:
            raise KError(EINVAL)
        p.winsize = (_int(arg[0], 10, 1000), _int(arg[1], 5, 1000))
        return 0
    raise KError(EINVAL)


@syscall(58, "gfx_open")
def sys_gfx_open(k, p, opts=None):
    """opts (2.0, opcional): {"zoom": "1"|"1.5"|"2", "cursor": 1|2|3}. El dueño puede volver
    a llamarla con opciones para cambiar la escala o el cursor sin soltar la pantalla.
    3.0: la pantalla es de la sesión que tiene la consola; fuera de ella hace falta `display`
    (login, y LOOK por capacidad de fichero)."""
    if opts is not None and not isinstance(opts, dict):
        raise KError(EINVAL)
    if _caps.DISPLAY not in p.caps and not (k.tty.sid and p.sid == k.tty.sid):
        _deny(k, p, "abrir la pantalla desde fuera de la sesión activa sin la capacidad display")
    return k.gfx.open(p, opts)


@syscall(59, "gfx_draw")
def sys_gfx_draw(k, p, cmds):
    return k.gfx.draw(p, cmds)


@syscall(60, "gfx_poll")
def sys_gfx_poll(k, p, timeout_ms=0):
    return k.gfx.poll(p, _int(timeout_ms, 0, 3600000))


@syscall(61, "gfx_close")
def sys_gfx_close(k, p):
    k.gfx._check_owner(p)
    k.gfx.close(p.pid)
    return 0


@syscall(62, "gfx_cursor")
def sys_gfx_cursor(k, p, visible=None, x=None, y=None):
    return k.gfx.set_cursor(p, visible, None if x is None else (x, y))


@syscall(63, "fdctl")
def sys_fdctl(k, p, fd, op, arg=None):
    """Opciones de un descriptor: 'nonblock' (True/False)."""
    from .fs.vfs import O_NONBLOCK
    of = _fd(p, fd)
    op = _str(op, 16)
    if op == "nonblock":
        if arg:
            of.flags |= O_NONBLOCK
        else:
            of.flags &= ~O_NONBLOCK
        return 0
    raise KError(EINVAL)


def _net(k):
    if k.net is None:
        raise KError(19, "no hay red")
    return k.net


@syscall(64, "net_info")
def sys_net_info(k, p):
    if k.net is None:
        return {"available": False, "reason": getattr(k.m, "nic_error", "") or "sin tarjeta de red soportada"}
    return k.net.info()


@syscall(65, "net_config", cap=_caps.NET_ADMIN)
def sys_net_config(k, p, spec):
    n = _net(k)
    spec = _str(spec, 128)
    if spec == "dhcp":
        n.stack.dhcp_start()
    else:
        n.config_static(spec)
    return 0


@syscall(66, "socket")
def sys_socket(k, p, kind="tcp"):
    from .fs.vfs import O_RDWR
    sf = _net(k).socket(p, _str(kind, 8))
    of = OpenFile(sf, O_RDWR, "socket:[%s]" % kind)
    fd = p.alloc_fd(of, 0, MAX_FD)
    if fd < 0:
        sf.close(of)
        raise KError(EMFILE)
    return fd


@syscall(67, "connect")
def sys_connect(k, p, fd, ip, port):
    return _net(k).connect(p, _fd(p, fd), _str(ip, 64), _int(port, 1, 65535))


@syscall(68, "bind")
def sys_bind(k, p, fd, port):
    port = _int(port, 0, 65535)
    if 0 < port < 1024 and _caps.NET_BIND not in p.caps and _caps.NET_ADMIN not in p.caps:
        raise KError(EPERM, "los puertos < 1024 necesitan net.bind (o net.admin)")
    return _net(k).bind(p, _fd(p, fd), port)


@syscall(69, "listen")
def sys_listen(k, p, fd, backlog=5):
    return _net(k).listen(p, _fd(p, fd), _int(backlog, 1, 64))


@syscall(70, "accept")
def sys_accept(k, p, fd):
    from .fs.vfs import O_RDWR
    sf, addr = _net(k).accept(p, _fd(p, fd))
    of = OpenFile(sf, O_RDWR, "socket:[tcp]")
    nfd = p.alloc_fd(of, 0, MAX_FD)
    if nfd < 0:
        sf.close(of)
        raise KError(EMFILE)
    return (nfd, addr[0], addr[1])


@syscall(71, "sendto")
def sys_sendto(k, p, fd, data, ip, port):
    from .net.pkt import s2ip
    n = _net(k)
    s = n.sock_of(_fd(p, fd))
    try:
        addr = (s2ip(_str(ip, 64)), _int(port, 1, 65535))
    except ValueError:
        raise KError(EINVAL)
    return n.sendto(s, _bytes(data), addr)


@syscall(72, "recvfrom")
def sys_recvfrom(k, p, fd, n=65536):
    return _net(k).recvfrom(p, _fd(p, fd), _int(n, 1, MAX_IO))


@syscall(73, "ping")
def sys_ping(k, p, ip, ident, seq, timeout_ms=2000):
    return _net(k).ping(p, _str(ip, 64), _int(ident, 0, 65535), _int(seq, 0, 65535),
                        _int(timeout_ms, 1, 60000))


@syscall(74, "resolve")
def sys_resolve(k, p, name):
    return _net(k).resolve(p, _str(name, 253))


@syscall(75, "exctb")
def sys_exctb(k, p, exc):
    """Traceback de PVM de una excepción capturada por el programa: [(fichero, línea, función)],
    del marco más interno al más externo. Solo lee lo que la propia PVM anotó."""
    if not isinstance(exc, BaseException):
        raise KError(EINVAL)
    tb = getattr(exc, "_pvm_tb", None) or []
    return [(str(f), int(l), str(n)) for f, l, n in tb[:32]]


@syscall(76, "klog")
def sys_klog(k, p, msg):
    """Una línea de un programa en el log del kernel (como escribir en /dev/kmsg)."""
    k.log("%s[%d]: %s" % (p.name, p.pid, _printable(_str(msg, 400))), "info",
          "user:" + p.name[:16], p.pid)
    return 0


@syscall(88, "klog_read")
def sys_klog_read(k, p, since=0, limit=256):
    """Registros estructurados del log del kernel con secuencia > since (como mucho `limit`).
    Devuelve (registros, última secuencia, perdidos por el anillo)."""
    return k.log.read(_int(since, 0), _int(limit, 1, 1024))


def _printable(text):
    """Texto de un programa que va a un registro compartido: sin caracteres de control (ni ESC:
    nada de secuencias ANSI ni líneas falsas) y sin sustitutos sueltos, que al codificar en
    UTF-8 harían fallar a quien lo lea (dmesg)."""
    out = []
    for ch in text:
        o = ord(ch)
        if o < 0x20 or o == 0x7F or 0xD800 <= o <= 0xDFFF or 0x80 <= o < 0xA0:
            out.append("?")
        else:
            out.append(ch)
    return "".join(out)


@syscall(77, "setrlimit")
def sys_setrlimit(k, p, res, value):
    """Límite de recursos del proceso (y de los hijos que cree después). Solo se puede bajar.
    'mem': bytes de memoria del heap; 'cpu': segundos de CPU (None = sin límite)."""
    res = _str(res, 8)
    if res not in ("mem", "cpu"):
        raise KError(EINVAL, "recurso desconocido: %s" % res)
    cur = p.rlimits.get(res)
    if res == "mem":
        value = _int(value, 1 << 20, 1 << 40)
        if cur is not None and value > cur:
            raise KError(EPERM, "solo se puede bajar el límite de memoria")
        p.rlimits["mem"] = value
        if p.vm is not None and p.vm.mem is not None:
            p.vm.mem.quota = value
        return 0
    if value is None:
        if cur is not None:
            raise KError(EPERM, "no se puede quitar un límite de CPU")
        return 0
    value = _int(value, 1, 1 << 30)
    if cur is not None and value > cur:
        raise KError(EPERM, "solo se puede bajar el límite de CPU")
    p.rlimits["cpu"] = value
    return 0


@syscall(78, "getrlimit")
def sys_getrlimit(k, p, res):
    """(límite, uso) del recurso: 'mem' en bytes (uso = última medida del heap), 'cpu' en
    segundos (uso = CPU consumida)."""
    res = _str(res, 8)
    if res == "mem":
        acct = p.vm.mem if p.vm is not None else None
        if acct is None:
            return (p.rlimits.get("mem"), 0)
        if not acct.scanning:                     # medida al momento, con tope de objetos
            acct.start((p.vm.frames, p.globals))
        acct.step(200000)
        return (p.rlimits.get("mem"), acct.used)
    if res == "cpu":
        return (p.rlimits.get("cpu"), p.cpu_ticks // k.hz)
    raise KError(EINVAL, "recurso desconocido: %s" % res)


POLL_MAX = 64


@syscall(79, "poll")
def sys_poll(k, p, rfds, wfds=(), timeout_ms=None):
    """Espera a que alguno de los descriptores esté listo. Devuelve (legibles, escribibles).
    timeout_ms None = sin plazo; 0 = consulta sin esperar."""
    # tipo exacto: una subclase del usuario podría redefinir __len__/__iter__
    if type(rfds) not in (list, tuple) or type(wfds) not in (list, tuple):
        raise KError(EINVAL, "poll necesita listas de descriptores")
    if len(rfds) + len(wfds) > POLL_MAX:
        raise KError(EINVAL, "demasiados descriptores para poll (máximo %d)" % POLL_MAX)
    rd, wr, wqs = [], [], []
    for fds, out, want in ((rfds, rd, 0), (wfds, wr, 1)):
        for fd in fds:
            of = _fd(p, fd)
            ready = of.ops.poll(of)
            if ready[want]:
                out.append(fd)
            elif ready[2] is not None and ready[2] not in wqs:
                wqs.append(ready[2])
    now = k.clock()
    if rd or wr:
        p.deadline = None
        return (rd, wr)
    if timeout_ms is not None:
        timeout_ms = _int(timeout_ms, 0, 3600000)
        if p.deadline is None:
            if timeout_ms == 0:
                return ([], [])
            p.deadline = now + timeout_ms / 1000.0
        elif now >= p.deadline:
            p.deadline = None
            return ([], [])
    if p.pending_signals:
        p.deadline = None
        raise KError(EINTR)
    if not wqs:                 # nada por lo que esperar salvo el plazo
        wqs.append(k.sleep_wq)
    raise Block(wqs[0], p.deadline, tuple(wqs[1:]))


# ---------------------------------------------------------------- 2.0: información del sistema
ABI_VERSION = 4           # nivel de la ABI: el mayor `since` de la tabla. Las 0..79 de la 1.x no
                          # cambian de significado; 80..113 son ABI 2, 114..127 ABI 3 y FIRST_V4
                          # (128) en adelante, ABI 4 (4.0.0). Ninguna anterior cambia.


@syscall(80, "sysinfo")
def sys_sysinfo(k, p):
    """Versión del kernel y de la ABI, y la tabla de syscalls (número -> nombre)."""
    return {"kernel": VERSION, "abi": ABI_VERSION,
            "syscalls": dict((num, entry[0]) for num, entry in _TABLE.items()),
            "since": dict(_SINCE)}


# ---------------------------------------------------------------- 2.0: canales con nombre
def _install(p, ops, path):
    of = OpenFile(ops, O_RDWR, path)
    fd = p.alloc_fd(of, 0, MAX_FD)
    if fd < 0:
        of.close()
        raise KError(EMFILE)
    return fd


@syscall(81, "chan_listen")
def sys_chan_listen(k, p, name):
    """Registra `name` y devuelve un descriptor en escucha. Los nombres reservados (uc, conf,
    events...) exigen la capacidad ipc.register:<nombre>; el resto, ipc.register:*."""
    name = _str(name, _chan.NAME_MAX)
    if not _caps.has(p.caps, _caps.channel_cap(name)):
        _deny(k, p, "registrar el canal '%s' sin la capacidad %s" % (name, _caps.channel_cap(name)))
    lst = k.ipc.listen(name, p.pid)
    lst.cred = _seal(p)
    return _install(p, lst, "chan-listen:[%s]" % name)


@syscall(82, "chan_accept")
def sys_chan_accept(k, p, fd):
    """Acepta una conexión pendiente. Devuelve (descriptor, pid del cliente)."""
    lst = _chan.listener_of(_fd(p, fd))
    ep = lst.accept(_fd(p, fd), p)
    ep.link.pids[ep.side] = p.pid
    try:
        return (_install(p, ep, "chan:[%s]" % lst.name), ep.peer_pid)
    except KError:
        ep.close(None)
        raise


@syscall(83, "chan_connect")
def sys_chan_connect(k, p, name):
    ep = k.ipc.connect(_str(name, _chan.NAME_MAX), p.pid, _seal(p))
    try:
        return _install(p, ep, "chan:[%s]" % name)
    except KError:
        ep.close(None)
        raise


@syscall(84, "chan_send")
def sys_chan_send(k, p, fd, msg):
    of = _fd(p, fd)
    return _chan.endpoint_of(of).send(of, p, msg)


@syscall(85, "chan_recv")
def sys_chan_recv(k, p, fd):
    """(True, mensaje), o (False, None) si el otro extremo cerró y no quedan mensajes."""
    of = _fd(p, fd)
    return _chan.endpoint_of(of).recv(of, p)


@syscall(86, "chan_info")
def sys_chan_info(k, p, fd):
    of = _fd(p, fd)
    if isinstance(of.ops, _chan.Listener):
        return {"kind": "listen", "name": of.ops.name, "pending": len(of.ops.backlog)}
    ep = _chan.endpoint_of(of)
    cred = ep.peer_cred or {}
    return {"kind": "conn", "name": ep.link.name, "peer_pid": ep.peer_pid,
            "peer_closed": ep.link.closed[1 - ep.side],
            # 3.0 (E14): quién era el otro extremo al conectar (no se puede falsear después)
            "peer_uid": cred.get("uid"), "peer_sid": cred.get("sid"),
            "peer_caps": list(cred.get("caps") or [])}


# ---------------------------------------------------------------- 2.0: criptografía
@syscall(87, "ed25519_verify")
def sys_ed25519_verify(k, p, pubkey, message, signature):
    """True si la firma es válida. Función pura: el kernel no guarda ni elige claves aquí.
    Coste acotado: mensaje de MAX_IO como mucho (un SHA-512 en C y una multiplicación doble)."""
    from .crypto import ed25519
    if type(pubkey) is not bytes or type(signature) is not bytes:
        raise KError(EINVAL)
    return ed25519.verify(pubkey, _bytes(message), signature)


@syscall(89, "fsck")
def sys_fsck(k, p):
    """Comprueba (sin reparar) el sistema de archivos raíz. Coste medido: ~19 ms con 64 MB
    y ~47 ms con 256 MB en CPython 3.6 nativo."""
    return k.rootfs.fsck(repair=False)


class _HashFile(FileOps):
    """Descriptor de hash (syscall hash_open): write() añade datos, read() da el resumen."""
    seekable = False

    def __init__(self, h):
        self.h = h

    def write(self, of, data):
        self.h.update(data)
        return len(data)

    def read(self, of, n):
        if of.offset:
            return b""
        d = self.h.hexdigest().encode()
        of.offset = len(d)
        return d[:n]


@syscall(90, "hash_open")
def sys_hash_open(k, p, alg="sha256"):
    import hashlib
    if _str(alg, 16) not in ("sha256", "sha512"):
        raise KError(EINVAL, "algoritmo no admitido")
    return _install(p, _HashFile(hashlib.new(alg)), "hash:[%s]" % alg)


@syscall(91, "manifest_check")
def sys_manifest_check(k, p, manifest, sig=None, keys=None):
    """Analiza un UCMANIFEST 1 y, si se dan `sig` (UCSIG 1) y `keys`
    ({key_id: (pubkey de 32 bytes, [canales])}), verifica la firma. Las claves las da quien
    llama: el anillo de claves del sistema depende de la decisión D1.
    Devuelve (True, manifiesto analizado) o (False, motivo)."""
    from .crypto import manifest as mf
    try:
        if sig is None:
            return (True, mf.parse_manifest(_bytes_exact(manifest)))
        if type(keys) is not dict or len(keys) > 16:
            raise KError(EINVAL)
        ring = {}
        for kid, val in keys.items():
            if type(kid) is not str or type(val) is not tuple or len(val) != 2 \
                    or type(val[0]) is not bytes or type(val[1]) is not list:
                raise KError(EINVAL)
            ring[kid] = {"pubkey": val[0], "channels": [c for c in val[1] if type(c) is str]}
        return (True, mf.verify_manifest(_bytes_exact(manifest), _bytes_exact(sig), ring))
    except mf.ManifestError as e:
        return (False, str(e))


def _bytes_exact(v):
    if type(v) is not bytes or len(v) > MAX_IO:
        raise KError(EINVAL)
    return v


# ---------------------------------------------------------------- 2.0: grupos y sesiones
def _target(k, p, pid):
    pid = _int(pid, 0)
    if pid in (0, p.pid):
        return p
    q = k.procs.get(pid)
    if q is None or q.state == "zombie":
        raise KError(ESRCH)
    return q


@syscall(92, "setpgid")
def sys_setpgid(k, p, pid=0, pgid=0):
    """Mueve un proceso (él mismo o un hijo suyo) a otro grupo de su sesión. pgid 0 = un
    grupo nuevo con el número del proceso. Un líder de sesión no puede cambiar de grupo."""
    q = _target(k, p, pid)
    if q is not p and q.parent is not p:
        raise KError(ESRCH, "solo el propio proceso o un hijo")
    pgid = _int(pgid, 0) or q.pid
    if q.sid != p.sid or q.sid == q.pid:
        raise KError(EPERM)
    if pgid != q.pid and not k.ptable.group(pgid, p.sid):
        raise KError(EPERM, "el grupo %d no existe en esta sesión" % pgid)
    q.pgid = pgid
    return 0


@syscall(93, "getpgid")
def sys_getpgid(k, p, pid=0):
    return _target(k, p, pid).pgid


@syscall(94, "setsid")
def sys_setsid(k, p):
    """Sesión nueva (y grupo nuevo) encabezada por el proceso. Falla si ya encabeza un grupo."""
    if p.pgid == p.pid:
        raise KError(EPERM, "ya encabeza un grupo")
    p.sid = p.pgid = p.pid
    return p.sid


@syscall(95, "getsid")
def sys_getsid(k, p, pid=0):
    return _target(k, p, pid).sid


@syscall(96, "tty_setpgrp")
def sys_tty_setpgrp(k, p, pgid):
    """Grupo en primer plano de la consola (recibe Ctrl+C entero). 0 = ninguno."""
    pgid = _int(pgid, 0)
    if pgid and not k.ptable.group(pgid, p.sid):
        raise KError(EPERM, "el grupo %d no existe en esta sesión" % pgid)
    _tty_check(k, p)
    k.tty.fg_pgid = pgid
    return 0


# ---------------------------------------------------------------- 2.0: prioridad
@syscall(97, "setpriority")
def sys_setpriority(k, p, pid, nice):
    """nice 0..19 del propio proceso o de un hijo. Sin la capacidad sys.nice solo se puede
    BAJAR la prioridad (subir nice); con ella, también subirla, y en cualquier proceso."""
    from .proc.scheduler import NICE_MAX
    q = _target(k, p, pid)
    priv = _caps.SYS_NICE in p.caps and _may_touch(p, q)
    if q is not p and q.parent is not p and not priv:
        raise KError(ESRCH, "solo el propio proceso o un hijo")
    nice = _int(nice, 0, NICE_MAX)
    if nice < q.nice and not priv:
        raise KError(EPERM, "solo se puede bajar la prioridad (falta sys.nice)")
    q.nice = nice
    return 0


@syscall(98, "getpriority")
def sys_getpriority(k, p, pid=0):
    return _target(k, p, pid).nice


@syscall(99, "cap_get")
def sys_cap_get(k, p, pid=0):
    """Capacidades del propio proceso o de otro (lista ordenada). 3.0: de otro usuario, con
    proc.admin."""
    q = _target(k, p, pid)
    if not _may_touch(p, q):
        _deny(k, p, "ver las capacidades del pid %d (uid %d)" % (q.pid, q.uid))
    return sorted(q.caps)


@syscall(100, "cap_drop")
def sys_cap_drop(k, p, names):
    """Renuncia a capacidades (irreversible para este proceso y sus hijos futuros)."""
    if not isinstance(names, (list, tuple)) or len(names) > _caps.MAX_CAPS:
        raise KError(EINVAL)
    drop = frozenset(_str(c, _caps.MAX_NAME) for c in names)
    p.caps = frozenset(p.caps - drop)
    return sorted(p.caps)


# ---------------------------------------------------------------- 2.0: UC (SPEC_UC §4.1)
def _upd(k):
    if k.update is None:
        raise KError(ENOSYS)
    return k.update


def _blob(v, maxlen):
    if isinstance(v, bytearray):
        v = bytes(v)
    if type(v) is not bytes or len(v) > maxlen:
        raise KError(EINVAL)
    return v


@syscall(101, "update_info")
def sys_update_info(k, p):
    return _upd(k).info()


@syscall(102, "update_keyrec", cap=_caps.UPDATE_STAGE)
def sys_update_keyrec(k, p, record, signature):
    return _upd(k).keyrec(p, _blob(record, 16384), _blob(signature, 1024))


@syscall(103, "update_begin", cap=_caps.UPDATE_STAGE)
def sys_update_begin(k, p, manifest, signature):
    return _upd(k).begin(p, _blob(manifest, 16384), _blob(signature, 1024))


@syscall(104, "update_write", cap=_caps.UPDATE_STAGE)
def sys_update_write(k, p, component, offset, data):
    return _upd(k).write(p, _str(component, 16), offset, _blob(data, 64 * 1024))


@syscall(105, "update_finish", cap=_caps.UPDATE_STAGE)
def sys_update_finish(k, p, component):
    return _upd(k).finish(p, _str(component, 16))


@syscall(106, "update_activate", cap=_caps.UPDATE_STAGE)
def sys_update_activate(k, p):
    return _upd(k).activate(p)


@syscall(107, "update_abort", cap=_caps.UPDATE_STAGE)
def sys_update_abort(k, p):
    return _upd(k).abort(p)


@syscall(108, "update_commit", cap=_caps.UPDATE_COMMIT)
def sys_update_commit(k, p):
    return _upd(k).commit(p)


@syscall(109, "update_rollback", cap=_caps.UPDATE_STAGE)
def sys_update_rollback(k, p):
    return _upd(k).rollback(p)


@syscall(110, "pkg_verify")
def sys_pkg_verify(k, p, manifest, signature):
    """pkg2: verifica el manifiesto firmado `UCPKG 1` de un paquete con el almacén de claves del
    sistema. [True, manifiesto] o [False, motivo]. Sin capacidad: solo comprueba."""
    from .crypto.manifest import ManifestError, verify_pkgmanifest
    u = _upd(k)
    try:
        m = verify_pkgmanifest(_blob(manifest, 64 * 1024), _blob(signature, 1024),
                               u.keyring.manifest_keys())
    except ManifestError as e:
        return [False, str(e)]
    if m["channel"] != u.boot.get("channel", "stable"):
        return [False, "el paquete es del canal %s y el sistema de %s"
                % (m["channel"], u.boot.get("channel"))]
    return [True, m]


@syscall(111, "system_verify")
def sys_system_verify(k, p, start=0):
    """Diagnóstico (G3): comprueba con verity los bloques [start, start+256) del volumen de
    sistema, también los que no usa ningún fichero. Trabajo acotado por llamada."""
    vd = getattr(k, "sysdisk", None)
    if vd is None:
        raise KError(ENOSYS, "este sistema no tiene volumen de sistema verificado")
    start = _int(start, 0, vd.nblocks)
    end = min(vd.nblocks, start + 256)
    bad = []
    for b in range(start, end):
        try:
            vd.read_block(b)
        except KError:
            bad.append(b)
    return {"next": end, "total": vd.nblocks, "bad": bad}


@syscall(112, "crypto")
def sys_crypto(k, p, op, args=()):
    """Primitivas de TLS 1.3 (x25519, ecdsa_verify, rsa_verify, aead_seal/open con
    ChaCha20-Poly1305, hash, hmac), por pasos acotados (crypto/jobs.py)."""
    return k.cryptojobs.call(p, _str(op, 16), args)


@syscall(113, "kbdopts")
def sys_kbdopts(k, p, opts=None):
    """Accesibilidad del teclado PS/2: {"fijas": bool, "lento": bool}. Sin argumento, el estado
    (incluye "enganchadas": modificadores fijos esperando la próxima tecla)."""
    if k.kbd is None:
        raise KError(19, "no hay teclado PS/2 (consola serie o emulada)")
    if opts is None:
        return k.kbd.options()
    if not isinstance(opts, dict) or not set(opts) <= {"fijas", "lento"}:
        raise KError(EINVAL)
    r = k.kbd.set_options(opts)
    k.log("teclado: teclas fijas %s, teclado lento %s" % (
        "sí" if r["fijas"] else "no", "sí" if r["lento"] else "no"))
    return r


@syscall(45, "reboot", cap=_caps.POWER)
def sys_reboot(k, p, cmd):
    if _str(cmd) not in ("poweroff", "reboot"):
        raise KError(EINVAL)
    k.request_halt(cmd)
    return 0


# ---------------------------------------------------------------- 3.0: usuarios y auditoría
@syscall(114, "getuid")
def sys_getuid(k, p):
    return p.uid


@syscall(115, "cred_info")
def sys_cred_info(k, p, pid=0):
    """Identidad de un proceso: el propio, uno del mismo usuario o, con proc.admin, cualquiera."""
    q = _target(k, p, pid)
    if not _may_touch(p, q):
        _deny(k, p, "ver la identidad del pid %d (uid %d)" % (q.pid, q.uid))
    return {"pid": q.pid, "uid": q.uid, "gid": q.gid, "groups": list(q.groups), "sid": q.sid,
            "pgid": q.pgid, "caps": sorted(q.caps)}


@syscall(116, "tty_claim", cap=_caps.AUTH)
def sys_tty_claim(k, p, sid):
    """La consola pasa a la sesión `sid` (login al abrir y cerrar sesiones). Lo tecleado y sin
    leer se descarta: no pasa de una sesión a otra."""
    sid = _int(sid, 0)
    tty = k.tty
    tty.sid = sid
    tty.fg = set()
    tty.fg_pgid = 0
    if tty.secure_pid is None:
        tty.line = bytearray()
        tty.cooked.clear()
        owner = k.procs.get(tty.raw_owner) if tty.raw_owner is not None else None
        if owner is None or owner.sid != sid:
            tty.raw_owner = None
            tty.rawbuf = bytearray()
    tty.wq.wake_all()
    return 0


@syscall(117, "secure_begin", cap=_caps.AUTH)
def sys_secure_begin(k, p, where="tty"):
    """Petición de confianza (authd): "tty" = el teclado solo para este proceso; "gfx" = además
    dibuja encima de LOOK, que espera y luego lo redibuja todo. Devuelve 0 o la info de pantalla."""
    where = _str(where, 8)
    if where == "gfx":
        info = k.gfx.secure_begin(p)
        try:
            k.tty.secure_begin(p.pid)
        except KError:
            k.gfx.secure_end(p.pid)
            raise
        return info
    if where != "tty":
        raise KError(EINVAL)
    k.tty.secure_begin(p.pid)
    return 0


@syscall(118, "secure_end", cap=_caps.AUTH)
def sys_secure_end(k, p):
    a = k.gfx.secure_end(p.pid)
    b = k.tty.secure_end(p.pid)
    return 0 if (a or b) else -EINVAL


@syscall(119, "chmod")
def sys_chmod(k, p, path, perm):
    """Permisos de un fichero (rwx de dueño y otros, y el bit pegajoso 0o1000). Solo el dueño
    o fs.admin."""
    k.vfs.chmod(_str(path), _int(perm, 0, 0o1777), p.cwd, cred=p)
    return 0


@syscall(120, "chown", cap=_caps.FS_ADMIN)
def sys_chown(k, p, path, uid):
    k.vfs.chown(_str(path), _int(uid, 0, 65535), p.cwd, cred=p)
    return 0


@syscall(123, "chgrp")
def sys_chgrp(k, p, path, gid):
    """3.0: grupo de un fichero. El dueño, a uno de sus grupos; con fs.admin, a cualquiera."""
    k.vfs.chgrp(_str(path), _int(gid, 0, 65535), p.cwd, cred=p)
    return 0


def _crypt(k):
    if getattr(k, "crypt", None) is None:
        raise KError(ENOSYS, "esta máquina no tiene volumen de datos cifrable")
    return k.crypt


def _slot_args(salt, iters, kek):
    if kek is None:
        return None, None, None
    return _bytes_exact(salt), _int(iters, 1, 1 << 24), _bytes_exact(kek)


@syscall(124, "vol_info")
def sys_vol_info(k, p):
    """3.0: estado del cifrado del volumen de datos (sin claves)."""
    if getattr(k, "crypt", None) is None:
        return {"state": "sin cifrar", "available": False}
    return k.crypt.info()


@syscall(125, "vol_setup", cap=_caps.AUTH)
def sys_vol_setup(k, p, who, salt, iters, kek):
    """3.0 (authd): cifrar el volumen de datos. kek = PBKDF2-HMAC-SHA256(contraseña, salt,
    iters) de la cuenta `who` ("u<uid>"), calculada con la syscall crypto. Devuelve la clave de
    recuperación (solo esta vez)."""
    rec = _crypt(k).setup(_str(who, 16), *_slot_args(salt, iters, kek))
    k.audit.record("sistema", p, "cifrado del volumen de datos activado (%s)" % who)
    return rec


@syscall(126, "vol_slot", cap=_caps.AUTH)
def sys_vol_slot(k, p, who, salt=None, iters=None, kek=None):
    """3.0 (authd): poner o cambiar (kek) o quitar (kek None) la entrada de una cuenta."""
    who = _str(who, 16)
    r = _crypt(k).set_slot(who, *_slot_args(salt, iters, kek))
    if r:
        k.audit.record("sistema", p, "cifrado: entrada de %s %s" % (who, "quitada" if kek is None
                                                                   else "puesta"))
    return r


@syscall(127, "vol_recovery", cap=_caps.AUTH)
def sys_vol_recovery(k, p):
    """3.0 (authd): nueva clave de recuperación; la anterior deja de abrir el volumen."""
    rec = _crypt(k).new_recovery()
    k.audit.record("sistema", p, "cifrado: nueva clave de recuperación")
    return rec


@syscall(121, "audit_read")
def sys_audit_read(k, p, since=0, limit=100):
    """Sucesos de seguridad: los del propio usuario; con la capacidad audit, todos."""
    evs = k.audit.read(p.uid, _caps.AUDIT in p.caps, _int(since, 0), _int(limit, 1, 512))
    return {"events": evs, "seq": k.audit.seq}


@syscall(122, "audit_log", cap=_caps.AUTH)
def sys_audit_log(k, p, kind, detail, uid=None):
    """Para login y authd: sesiones, contraseñas fallidas, elevaciones, cuentas."""
    kind = _str(kind, 32)
    detail = _str(detail, 1024)
    k.audit.record(kind, p, detail, None if uid is None else _int(uid, 0, 65535))
    return 0


@syscall(128, "fw_set", cap=_caps.NET_ADMIN)
def sys_fw_set(k, p, rules, default_in="allow", default_out="allow"):
    """4.0.0 (PyNet): sustituye todas las reglas del cortafuegos (ver net/firewall.py). Todo o
    nada: si una regla no vale, no cambia ninguna (EINVAL con el motivo)."""
    from .net.firewall import FirewallError
    fw = _net(k).stack.fw
    try:
        fw.load(rules, default_in, default_out)
    except FirewallError as e:
        raise KError(EINVAL, str(e))
    k.audit.record("sistema", p, "cortafuegos: %d reglas (entrada %s, salida %s)"
                   % (len(fw.rules), fw.default["in"], fw.default["out"]))
    return len(fw.rules)


@syscall(129, "fw_get")
def sys_fw_get(k, p):
    """Reglas, políticas por defecto y contadores del cortafuegos (de solo lectura)."""
    return _net(k).stack.fw.describe()


@syscall(130, "quota_set", cap=_caps.FS_ADMIN)
def sys_quota_set(k, p, uid, mib=None):
    """4.0.0 (PyStorage): cuota del volumen de datos para uid, en MiB (None la quita). Solo en
    memoria: para que dure, la orden `cuota` la escribe también en /etc/pyos/quotas."""
    from .fs.pyfs import BLOCK
    fs = k.rootfs
    q = dict(fs.quotas or {})
    uid = _int(uid, 0, 65535)
    if mib is None:
        q.pop(uid, None)
    else:
        q[uid] = _int(mib, 0, 1 << 20) * (1 << 20) // BLOCK
    fs.set_quotas(q)
    k.audit.record("sistema", p, "cuota de disco del uid %d: %s" % (uid, "sin cuota" if mib is None else "%d MiB" % mib))
    return 0


@syscall(131, "quota_get")
def sys_quota_get(k, p):
    """{uid: (bloques usados, bloques máximos)} con cuotas; sin fs.admin ni audit, solo el tuyo.
    Sin cuotas activas, {} (el uso no se cuenta)."""
    fs = k.rootfs
    if fs.quotas is None:
        return {}
    every = _caps.FS_ADMIN in p.caps or _caps.AUDIT in p.caps
    out = {}
    for uid in set(fs.quotas) | set(fs.usage or {}):
        if every or uid == p.uid:
            out[uid] = (fs.usage.get(uid, 0), fs.quotas.get(uid))
    return out


@syscall(132, "pkg_verify3")
def sys_pkg_verify3(k, p, manifest, signature):
    """4.0.0 (PyPackage): verifica el manifiesto `UCPKG 2` de un paquete PYOSPKG 3 con el anillo
    de claves de TERCEROS (nunca con el del sistema). [True, manifiesto] o [False, motivo]. Las
    capacidades declaradas solo pueden ser de las que authd concede (ELEVATABLE)."""
    from .crypto.manifest import ManifestError, verify_pkgmanifest3
    try:
        m = verify_pkgmanifest3(_blob(manifest, 64 * 1024), _blob(signature, 1024), k.pkg_keyring(),
                                _caps.ELEVATABLE)
    except ManifestError as e:
        return [False, str(e)]
    return [True, m]
