# /lib/caps.py — capacidades por proceso (PyOS 2.0, D2).  Uso:  include("/lib/caps.py")
SYS_CAP_GET, SYS_CAP_DROP = 99, 100
# Lo que recibe lo que lanza el usuario (igual que caps.USER_DEFAULT del kernel).
USER_CAPS = ["config", "ipc.register:*", "lx", "net.admin", "power", "svc.admin"]


def cap_get(pid=0):
    return _check(syscall(SYS_CAP_GET, pid))


def cap_drop(names):
    return _check(syscall(SYS_CAP_DROP, list(names)))


def cap_keep(names):
    """Se queda solo con las capacidades `names` (y las que ya no tuviera, no las gana)."""
    keep = set(names)
    return cap_drop([c for c in cap_get() if c not in keep])


def spawn_caps(path, argv=None, fds=None, cwd=None, pgid=None, caps=None):
    """spawn() con un conjunto de capacidades para el hijo (subconjunto de las propias)."""
    if caps is not None:
        mine = set(cap_get())
        caps = [c for c in caps if c in mine]
    return _check(syscall(SYS_SPAWN, path, argv, fds, cwd, pgid, caps))


def system_services():
    """{nombre: {"exec", "essential", "caps"}} de /lib/pyos/services (volumen de sistema)."""
    out = {}
    try:
        text = read_file("/lib/pyos/services").decode()
    except OSError:
        return out
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 2 or line.lstrip().startswith("#"):
            continue
        d = {"exec": parts[1], "essential": False, "caps": []}
        for kv in parts[2:]:
            k, _, v = kv.partition("=")
            if k == "essential":
                d["essential"] = v == "yes"
            elif k == "caps":
                d["caps"] = [c for c in v.split(",") if c]
        out[parts[0]] = d
    return out
