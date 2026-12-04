# /lib/caps.py — capacidades por proceso (PyOS 2.0, D2).  Uso:  include("/lib/caps.py")
SYS_CAP_GET, SYS_CAP_DROP = 99, 100
# Lo que recibe lo que lanza el usuario (igual que caps.USER_DEFAULT del kernel). 3.0: el resto
# (red, configuración, servicios...) se pide a authd con `elevar` (D20).
USER_CAPS = ["ipc.register:*", "lx", "power"]
# Las que authd puede conceder tras la contraseña de un administrador (caps.ELEVATABLE).
ELEVATABLE = ["audit", "config", "disk.raw", "fs.admin", "net.admin", "proc.admin", "svc.admin",
              "sys.nice", "update.stage"]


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
    """{nombre: {"exec", "essential", "mandatory", "ready", "caps", "uid", "owns"}} de
    /lib/pyos/services."""
    out = {}
    try:
        text = read_file("/lib/pyos/services").decode()
    except OSError:
        return out
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 2 or line.lstrip().startswith("#"):
            continue
        d = {"exec": parts[1], "essential": False, "mandatory": False, "ready": "", "caps": [],
             "uid": 0, "owns": []}
        for kv in parts[2:]:
            k, _, v = kv.partition("=")
            if k == "essential":
                d["essential"] = v == "yes"
            elif k == "mandatory":                  # 3.0: siempre en marcha, sin .svc en /etc
                d["mandatory"] = v == "yes"
            elif k == "ready":
                d["ready"] = "chan " + v if v else ""
            elif k == "caps":
                d["caps"] = [c for c in v.split(",") if c]
            elif k == "uid" and v.isdigit():         # 3.0: el usuario del servicio
                d["uid"] = int(v)
            elif k == "owns":                        # 3.0: lo que puede escribir
                d["owns"] = [o for o in v.split(",") if o.startswith("/")]
        out[parts[0]] = d
    return out
