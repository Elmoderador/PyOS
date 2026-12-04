# /lib/auth.py — usuarios, permisos y elevación (PyOS 3.0, D19/D20).  include("/lib/auth.py")
#
#   getuid(), cred_info(pid), chmod(ruta, permisos), chown(ruta, uid), mkdir_perm(ruta, permisos)
#   audit_read(desde, cuántos) -> {"events": [...], "seq"}       (los tuyos; todos con `audit`)
#   auth_ask(mensaje) -> respuesta de authd;  elevate(ruta, argv, capacidades, motivo)
#   Solo para login/authd (capacidad auth): spawn_as, tty_claim, secure_begin/end, audit_log
#   Cuentas: /etc/pyos/users (uid 0, 600): "PYOSUSERS 1" y una línea nombre:uid:rol:hash:casa
#   Grupos (3.0): /etc/pyos/groups (uid 0, 644): "PYOSGROUPS 1" y nombre:gid:miembro,miembro
#   Cada cuenta tiene además su grupo propio (gid = uid). chgrp(ruta, gid), groups_of(nombre)
include("/lib/chan.py")

SYS_GETUID, SYS_CRED_INFO, SYS_TTY_CLAIM, SYS_SECURE_BEGIN, SYS_SECURE_END = 114, 115, 116, 117, 118
SYS_CHMOD, SYS_CHOWN, SYS_AUDIT_READ, SYS_AUDIT_LOG = 119, 120, 121, 122
SYS_CHGRP = 123
SYS_VOL_INFO, SYS_VOL_SETUP, SYS_VOL_SLOT, SYS_VOL_RECOVERY = 124, 125, 126, 127
VOL_ITERS = 600000                      # PBKDF2 de cada entrada de la cabecera de cifrado (OWASP 2023)
SYS_CRYPTO = 112

USERS_FILE = "/etc/pyos/users"
USERS_MAGIC = "PYOSUSERS 1"
ROLES = ("admin", "usuario")
UID_FIRST = 1000
UID_GUEST = 60000
GUEST_NAME = "invitado"
PBKDF2_ITER = 600000             # 3.0: igual que la cabecera; /etc/pyos/users está en claro si
                                 # los datos no se cifran (el cifrado es opcional)
PASSWORD_MIN = 12                # 3.0 (decisión del propietario): la cabecera de cifrado y el
                                 # fichero de cuentas se pueden atacar sin conexión
GROUPS_FILE = "/etc/pyos/groups"
GROUPS_MAGIC = "PYOSGROUPS 1"
GID_FIRST = 5000                 # los grupos propios de las cuentas son su uid (1000...)


def getuid():
    return _check(syscall(SYS_GETUID))


def cred_info(pid=0):
    """{"pid", "uid", "sid", "pgid", "caps"} del propio proceso o de uno del mismo usuario."""
    return _check(syscall(SYS_CRED_INFO, pid))


def my_caps():
    return cred_info(0)["caps"]


def tty_claim(sid):
    return _check(syscall(SYS_TTY_CLAIM, sid))


def secure_begin(where="tty"):
    return _check(syscall(SYS_SECURE_BEGIN, where))


def secure_end():
    return _check(syscall(SYS_SECURE_END))


def chmod(path, perm):
    return _check(syscall(SYS_CHMOD, path, perm))


def chown(path, uid):
    return _check(syscall(SYS_CHOWN, path, uid))


def chgrp(path, gid):
    return _check(syscall(SYS_CHGRP, path, gid))


def mkdir_perm(path, perm):
    return _check(syscall(SYS_MKDIR, path, perm))


def audit_read(since=0, limit=100):
    return _check(syscall(SYS_AUDIT_READ, since, limit))


def audit_log(kind, detail, uid=None):
    return _check(syscall(SYS_AUDIT_LOG, kind, detail, uid))


def spawn_as(path, argv, uid, caps, fds=None, cwd=None, newsid=False, groups=None):
    """Lanza `path` como el usuario `uid` con exactamente `caps` (necesita la capacidad auth) y,
    3.0, sus grupos adicionales (`groups`, lista de gid)."""
    return _check(syscall(SYS_SPAWN, path, argv, fds, cwd, None, list(caps), uid, newsid,
                          None if groups is None else list(groups)))


# ---------------------------------------------------------------- cuentas
def valid_name(name):
    if type(name) is not str or not 0 < len(name) <= 32 or name == GUEST_NAME:
        return False
    if not ("a" <= name[0] <= "z"):
        return False
    for c in name:
        if not ("a" <= c <= "z" or "0" <= c <= "9" or c in "_-"):
            return False
    return True


def users_parse(text):
    lines = text.splitlines()
    if not lines or lines[0].strip() != USERS_MAGIC:
        raise ValueError(tr("%s no tiene el formato esperado") % USERS_FILE)
    out = {}
    for l in lines[1:]:
        if not l.strip() or l.startswith("#"):
            continue
        parts = l.split(":")
        if len(parts) != 5 or not valid_name(parts[0]) or not parts[1].isdigit() or parts[2] not in ROLES:
            raise ValueError(tr("línea de cuenta no válida"))
        out[parts[0]] = {"uid": int(parts[1]), "rol": parts[2], "hash": parts[3], "casa": parts[4]}
    return out


def users_dump(users):
    out = [USERS_MAGIC]
    for name, u in sorted(users.items(), key=lambda kv: kv[1]["uid"]):
        out.append("%s:%d:%s:%s:%s" % (name, u["uid"], u["rol"], u["hash"], u["casa"]))
    return "\n".join(out) + "\n"


def users_load():
    try:
        return users_parse(read_file(USERS_FILE).decode("utf-8"))
    except OSError:
        pass
    try:                         # corte de luz entre el sync del temporal y el rename
        return users_parse(read_file(USERS_FILE + ".nuevo").decode("utf-8"))
    except (OSError, ValueError):
        return {}


def users_save(users):
    """Escribe con permisos 600 desde el principio (el fichero temporal se protege antes de
    escribir nada), lo lleva al disco y lo pone en su sitio con rename. Si un corte de luz
    deja solo el temporal, users_load lo usa (está completo: se escribió con sync)."""
    try:
        mkdir_perm("/etc/pyos", 0o755)
    except OSError:
        pass
    tmp = USERS_FILE + ".nuevo"
    fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC)
    try:
        chmod(tmp, 0o600)
        data = users_dump(users).encode("utf-8")
        off = 0
        while off < len(data):
            off += write(fd, data[off:])
    finally:
        close(fd)
    sync()                       # 3.0: el temporal completo en el disco antes de sustituir
    rename(tmp, USERS_FILE)      # rename sustituye al anterior en una sola operación
    sync()                       # una cuenta creada o una contraseña cambiada no se pierde


# ---------------------------------------------------------------- grupos (3.0)
def groups_parse(text):
    lines = text.splitlines()
    if not lines or lines[0].strip() != GROUPS_MAGIC:
        raise ValueError(tr("%s no tiene el formato esperado") % GROUPS_FILE)
    out = {}
    for l in lines[1:]:
        if not l.strip() or l.startswith("#"):
            continue
        parts = l.split(":")
        if len(parts) != 3 or not valid_name(parts[0]) or not parts[1].isdigit():
            raise ValueError(tr("línea de grupo no válida"))
        members = [m for m in parts[2].split(",") if m]
        if not all(valid_name(m) for m in members):
            raise ValueError(tr("línea de grupo no válida"))
        out[parts[0]] = {"gid": int(parts[1]), "miembros": sorted(set(members))}
    return out


def groups_dump(groups):
    out = [GROUPS_MAGIC]
    for name, g in sorted(groups.items(), key=lambda kv: kv[1]["gid"]):
        out.append("%s:%d:%s" % (name, g["gid"], ",".join(sorted(set(g["miembros"])))))
    return "\n".join(out) + "\n"


def groups_load():
    try:
        return groups_parse(read_file(GROUPS_FILE).decode("utf-8"))
    except OSError:
        return {}


def groups_save(groups):
    """Como users_save: temporal completo en el disco y rename (644: los nombres son públicos)."""
    try:
        mkdir_perm("/etc/pyos", 0o755)
    except OSError:
        pass
    tmp = GROUPS_FILE + ".nuevo"
    fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC)
    try:
        chmod(tmp, 0o644)
        data = groups_dump(groups).encode("utf-8")
        off = 0
        while off < len(data):
            off += write(fd, data[off:])
    finally:
        close(fd)
    sync()
    rename(tmp, GROUPS_FILE)
    sync()


def groups_of(name, groups=None):
    """gid de los grupos adicionales de la cuenta `name`."""
    if groups is None:
        try:
            groups = groups_load()
        except ValueError:
            return []
    return sorted(g["gid"] for g in groups.values() if name in g["miembros"])


def next_gid(groups):
    return max([GID_FIRST - 1] + [g["gid"] for g in groups.values()]) + 1


def next_uid(users):
    used = [u["uid"] for u in users.values() if u["uid"] < UID_GUEST]
    return max([UID_FIRST - 1] + used) + 1


def _hex(b):
    return "".join("%02x" % x for x in b)


def _unhex(s):
    return bytes(int(s[i:i + 2], 16) for i in range(0, len(s), 2))


def _pbkdf2(pw, salt, iterations):
    return _check(syscall(SYS_CRYPTO, "pbkdf2", [pw.encode("utf-8"), salt, iterations]))


# ---------------------------------------------------------------- cifrado del volumen (3.0)
def vol_info():
    try:
        return _check(syscall(SYS_VOL_INFO))
    except OSError:
        return {"state": "sin cifrar", "available": False}


def _vol_kek(pw):
    fd = open("/dev/random")
    try:
        salt = read(fd, 16)
    finally:
        close(fd)
    return salt, VOL_ITERS, _pbkdf2(pw, salt, VOL_ITERS)


def vol_setup(uid, pw):
    """Cifra el volumen de datos con la contraseña de la cuenta uid. Devuelve la clave de
    recuperación (solo esta vez)."""
    return _check(syscall(SYS_VOL_SETUP, "u%d" % uid, *_vol_kek(pw)))


def vol_slot(uid, pw=None):
    """Pone (o cambia) la entrada de la cuenta en la cabecera; pw None la quita."""
    if pw is None:
        return _check(syscall(SYS_VOL_SLOT, "u%d" % uid))
    return _check(syscall(SYS_VOL_SLOT, "u%d" % uid, *_vol_kek(pw)))


def vol_recovery():
    return _check(syscall(SYS_VOL_RECOVERY))


def password_hash(pw, iterations=PBKDF2_ITER):
    fd = open("/dev/random")
    try:
        salt = read(fd, 16)
    finally:
        close(fd)
    return "pbkdf2-sha256$%d$%s$%s" % (iterations, _hex(salt), _hex(_pbkdf2(pw, salt, iterations)))


def password_check(pw, stored):
    parts = stored.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2-sha256" or not parts[1].isdigit():
        raise ValueError(tr("contraseña guardada en un formato desconocido"))
    it = int(parts[1])
    if not 1000 <= it <= 1000000:
        raise ValueError(tr("contraseña guardada en un formato desconocido"))
    got = _hex(_pbkdf2(pw, _unhex(parts[2]), it))
    want = parts[3]
    if len(got) != len(want):
        return False
    diff = 0
    for i in range(len(got)):                 # sin cortar en la primera diferencia
        diff |= ord(got[i]) ^ ord(want[i])
    return diff == 0


# ---------------------------------------------------------------- authd
def auth_ask(msg):
    """Una petición a authd. Devuelve su respuesta (un dict) o {"error": ...}."""
    try:
        fd = chan_connect("auth")
    except OSError:
        return {"error": tr("el servicio de autenticación (authd) no está en marcha")}
    try:
        chan_send(fd, msg)
        r = chan_recv(fd)
    except (OSError, EOFError) as e:
        r = {"error": str(e)}
    finally:
        close(fd)
    return r if type(r) is dict else {"error": tr("respuesta no válida de authd")}


def elevate(path, argv, caps, reason=""):
    """Pide a authd que ejecute `path` con las capacidades `caps` (un administrador lo aprueba en
    una pantalla de confianza). Devuelve {"status", "output"} o {"error"}."""
    return auth_ask({"op": "elevate", "path": path, "argv": list(argv), "caps": list(caps),
                     "reason": reason, "cwd": getcwd()})
