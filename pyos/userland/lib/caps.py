# /lib/caps.py — capacidades por proceso (PyOS 2.0, D2).  Uso:  include("/lib/caps.py")
SYS_CAP_GET, SYS_CAP_DROP = 99, 100
# Lo que recibe lo que lanza el usuario (igual que caps.USER_DEFAULT del kernel). 3.0: el resto
# (red, configuración, servicios...) se pide a authd con `elevar` (D20).
USER_CAPS = ["ipc.register:*", "lx", "power"]
# Las que authd puede conceder tras la contraseña de un administrador (caps.ELEVATABLE).
ELEVATABLE = ["audit", "config", "disk.raw", "fs.admin", "net.admin", "net.bind", "proc.admin", "svc.admin",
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
    """{nombre: {"exec", "essential", "mandatory", "ready", "caps", "uid", "owns", "heartbeat"}} de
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
             "uid": 0, "owns": [], "heartbeat": ""}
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
            elif k == "heartbeat":                   # 4.0: canal con contrato v1 que svcd sondea
                d["heartbeat"] = v
            elif k == "owns":                        # 3.0: lo que puede escribir
                d["owns"] = [o for o in v.split(",") if o.startswith("/")]
        out[parts[0]] = d
    return out


# 4.0.0 (auditoría, A9): authd aplica el techo de /etc/pyos/apps.policy también al script que
# ejecuta un intérprete elevado (el kernel solo ve /bin/python.py). Es el MISMO análisis que
# kernel/caps.py parse_apppolicy (tests/test_auditoria_400.py comprueba que coinciden).
APP_POLICY = "/etc/pyos/apps.policy"
CAP_NAMES = ["update.stage", "update.commit", "system.write", "disk.raw", "net.admin", "net.bind",
             "power", "sys.nice", "config", "svc.admin", "lx", "ipc.register:*", "auth",
             "proc.admin", "fs.admin", "display", "audit"]
RESERVED_CHANNELS = ["uc", "config", "events", "svc", "notify", "desktop", "auth", "net"]


def cap_valid_name(c):
    if type(c) is not str or not 0 < len(c) <= 48:
        return False
    if c in CAP_NAMES or c in ["ipc.register:" + n for n in RESERVED_CHANNELS]:
        return True
    if c.startswith("ipc.register:"):
        n = c[len("ipc.register:"):]
        return len(n) > 0 and all(ch.isalnum() or ch in "._-" for ch in n)
    return False


def parse_apppolicy(text):
    out = {}
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split(None, 1)
        path = parts[0]
        rest = parts[1].strip() if len(parts) > 1 else ""
        if not path.startswith("/") or not rest.startswith("max=") or path.startswith("/sbin/"):
            continue
        spec = rest[4:].strip()
        if spec == "-":
            out[path] = []
            continue
        out[path] = sorted(set(c for c in [x.strip() for x in spec.split(",") if x.strip()]
                               if cap_valid_name(c)))
    return out


def app_ceiling(path):
    """Techo de apps.policy para `path` (ruta absoluta normalizada) o None. Como el kernel: el
    fichero solo cuenta si es de root y nadie más puede escribirlo."""
    try:
        st = stat(APP_POLICY)
        if st.get("uid", 0) != 0 or st.get("perm", 0) & 0o022:
            return None
        return parse_apppolicy(read_file(APP_POLICY).decode("utf-8")).get(path)
    except (OSError, ValueError):
        return None
