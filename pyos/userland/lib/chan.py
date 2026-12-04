# /lib/chan.py — sysinfo() y canales con nombre (PyOS 2.0).  Uso:  include("/lib/chan.py")
#
# Va aparte de libpy a propósito: libpy se carga en TODOS los procesos y cada objeto que
# añade cuenta en la medida de memoria de cada uno (ver limits.SYNC_STEP).
SYS_SYSINFO = 80
SYS_CHAN_LISTEN, SYS_CHAN_ACCEPT, SYS_CHAN_CONNECT, SYS_CHAN_SEND, SYS_CHAN_RECV, SYS_CHAN_INFO = 81, 82, 83, 84, 85, 86
EMSGSIZE, EADDRINUSE, ENOBUFS = 90, 98, 105
ERRORS[90] = "Message too long"
ERRORS[105] = "No buffer space available"


def sysinfo():
    """{'kernel': versión, 'abi': versión de la ABI, 'syscalls': {número: nombre}}."""
    return _check(syscall(SYS_SYSINFO))


def chan_listen(name):
    """Registra el canal `name`; devuelve un descriptor en escucha (esperable con poll)."""
    return _check(syscall(SYS_CHAN_LISTEN, name))


def chan_accept(fd):
    """Acepta una conexión: devuelve (descriptor, pid del cliente)."""
    return _check(syscall(SYS_CHAN_ACCEPT, fd))


def chan_connect(name):
    return _check(syscall(SYS_CHAN_CONNECT, name))


def chan_send(fd, msg):
    """Envía un mensaje de datos planos (None, bool, int, float, str, bytes, list, tuple, dict)."""
    return _check(syscall(SYS_CHAN_SEND, fd, msg))


def chan_recv(fd):
    """Siguiente mensaje. EOFError si el otro extremo cerró y no quedan mensajes."""
    r = _check(syscall(SYS_CHAN_RECV, fd))
    if not r[0]:
        raise EOFError(tr("canal cerrado"))
    return r[1]


def chan_info(fd):
    return _check(syscall(SYS_CHAN_INFO, fd))


_HOME = []


def home_dir():
    """3.0: la carpeta de la cuenta de este proceso (authd da la lista de cuentas a cualquiera).
    uid 0 (servicios) -> /root. Sin authd -> la carpeta actual."""
    if _HOME:
        return _HOME[0]
    uid = syscall(114)                      # getuid
    home = "/root" if uid == 0 else None
    if home is None:
        try:
            fd = chan_connect("auth")
            try:
                chan_send(fd, {"op": "users"})
                for u in chan_recv(fd).get("users", []):
                    if u["uid"] == uid:
                        home = u["casa"]
            finally:
                close(fd)
        except (OSError, EOFError):
            pass
    if home is None:
        home = "/home/.invitado-%d" % uid if type(uid) is int and uid >= 60000 else getcwd()
    _HOME.append(home)
    return home
