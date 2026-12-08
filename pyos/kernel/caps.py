"""Capacidades por proceso (PyOS 2.0, decisión D2; ARCHITECTURE_V2 §5.1).

Una capacidad es un permiso con nombre. Cada proceso tiene un conjunto; los hijos lo heredan
(fork, spawn, exec) y solo pueden reducirlo, salvo por las capacidades de fichero de los
programas del volumen de sistema (verificado y de solo lectura), que se suman al ejecutarlos.

  update.stage     pedir al kernel que verifique e instale un paquete firmado (update_*)
  update.commit    confirmar un arranque de prueba: SOLO el PID 1, nunca se hereda
  system.write     escribir el volumen de sistema (solo el propio kernel, durante update_*)
  disk.raw         operaciones de bloque sobre los discos (fsck con reparación)
  net.admin        configurar la red (y escuchar en puertos < 1024)
  net.bind         (4.0.0) solo escuchar en puertos < 1024: lo que necesita un servidor como httpd
  power            apagar y reiniciar
  sys.nice         subir la prioridad (bajar nice) de cualquier proceso
  config           escribir la configuración del sistema (confd)
  svc.admin        arrancar y parar servicios (svcd)
  lx               subsistema Linux (modo alojado)
  ipc.register:*   registrar canales con nombre no reservados
  ipc.register:<n> registrar el canal reservado <n> (uc, config, events, svc, notify, desktop, auth)
  auth             (3.0) cambiar de usuario y usar la consola/pantalla de confianza (login, authd)
  proc.admin       (3.0) señales, prioridad y datos de procesos de otros usuarios
  fs.admin         (3.0) saltarse los permisos de los ficheros
  display          (3.0) abrir la pantalla fuera de la sesión que tiene la consola
  audit            (3.0) leer los sucesos de seguridad de todos los usuarios

3.0 (D19): las capacidades deciden las operaciones del sistema; el uid, los datos. Lo que lanza
una persona tiene USER_DEFAULT; el resto se pide a authd (D20), que solo puede conceder
ELEVATABLE y lo hace lanzando un proceso nuevo: nadie gana capacidades que su padre no tenga
(salvo las de fichero del volumen de sistema).

Una capacidad no sustituye a la verificación de firma: con update.stage solo se instala lo
firmado por una clave del almacén y para su canal (UC-14).
"""

UPDATE_STAGE = "update.stage"
UPDATE_COMMIT = "update.commit"
SYSTEM_WRITE = "system.write"
DISK_RAW = "disk.raw"
NET_ADMIN = "net.admin"
NET_BIND = "net.bind"          # 4.0.0: escuchar en puertos < 1024, sin configurar la red
POWER = "power"
SYS_NICE = "sys.nice"
CONFIG = "config"
SVC_ADMIN = "svc.admin"
LX = "lx"
IPC_ANY = "ipc.register:*"
AUTH = "auth"
PROC_ADMIN = "proc.admin"
FS_ADMIN = "fs.admin"
DISPLAY = "display"
AUDIT = "audit"

RESERVED_CHANNELS = ("uc", "config", "events", "svc", "notify", "desktop", "auth", "net")   # 4.0: net (netd)
MAX_CAPS = 64
MAX_NAME = 48

ALL = frozenset([UPDATE_STAGE, UPDATE_COMMIT, SYSTEM_WRITE, DISK_RAW, NET_ADMIN, NET_BIND, POWER, SYS_NICE,
                 CONFIG, SVC_ADMIN, LX, IPC_ANY, AUTH, PROC_ADMIN, FS_ADMIN, DISPLAY, AUDIT] +
                ["ipc.register:" + n for n in RESERVED_CHANNELS])

# Lo que recibe una sesión (3.0, D19): apagar, el subsistema Linux y canales no reservados.
USER_DEFAULT = frozenset([POWER, LX, IPC_ANY])

# Lo que authd puede conceder tras la contraseña de un administrador (D20). Nunca update.commit
# (solo el PID 1), system.write (solo el kernel) ni auth.
ELEVATABLE = frozenset([NET_ADMIN, NET_BIND, CONFIG, SVC_ADMIN, SYS_NICE, DISK_RAW, PROC_ADMIN, FS_ADMIN,
                        UPDATE_STAGE, AUDIT])


def valid_name(c):
    if type(c) is not str or not 0 < len(c) <= MAX_NAME:
        return False
    if c in ALL:
        return True
    if c.startswith("ipc.register:"):
        n = c[len("ipc.register:"):]
        return bool(n) and all(ch.isalnum() or ch in "._-" for ch in n)
    return False


def inherit(parent_caps, child_pid):
    """Conjunto inicial de un hijo: el del padre sin update.commit (UC-46)."""
    if child_pid == 1:
        return frozenset(parent_caps)
    return frozenset(c for c in parent_caps if c != UPDATE_COMMIT)


def has(caps, cap):
    if cap in caps:
        return True
    if cap.startswith("ipc.register:"):
        name = cap[len("ipc.register:"):]
        return name not in RESERVED_CHANNELS and IPC_ANY in caps
    return False


def channel_cap(name):
    return "ipc.register:" + name


APP_POLICY = "/etc/pyos/apps.policy"


def parse_apppolicy(text, warnings=None):
    """4.0.0, PySecurity: políticas por aplicación del administrador (/etc/pyos/apps.policy).
    '<ruta absoluta> max=<cap>[,<cap>...]' o 'max=-' (ninguna) por línea: el techo de
    capacidades de un proceso que ejecuta ese programa, por mucho que las herede, se las den
    por fichero o se las conceda authd. No se aplica a /sbin (los servicios del sistema y init:
    una política no puede dejar el sistema sin authd). Devuelve {ruta: frozenset}.

    4.0.0 (auditoría, A10): falla CERRADA. Una línea de política cuyas capacidades no son
    válidas (mal escritas, `max=` vacío) deja el programa sin ninguna, en vez de sin techo; los
    nombres desconocidos se descartan. Separa con espacios o tabuladores. Si se da `warnings`
    (una lista), se añaden ahí (número de línea, motivo) para avisar al administrador.
    El mismo código está en /lib/caps.py (authd lo usa para los intérpretes): deben coincidir
    (tests/test_auditoria_400.py)."""
    out = {}
    for n, line in enumerate(text.splitlines(), 1):
        line = line.split("#", 1)[0].strip()        # «# pkg:<nombre>»: la escribe pkg
        if not line:
            continue
        parts = line.split(None, 1)
        path = parts[0]
        rest = parts[1].strip() if len(parts) > 1 else ""
        if not path.startswith("/") or not rest.startswith("max="):
            if warnings is not None:
                warnings.append((n, "línea sin «/ruta max=...»: se ignora"))
            continue
        if path.startswith("/sbin/"):
            if warnings is not None:
                warnings.append((n, "los programas de /sbin no admiten política: se ignora"))
            continue
        spec = rest[4:].strip()
        if spec == "-":
            out[path] = frozenset()
            continue
        names = [c.strip() for c in spec.split(",") if c.strip()]
        good = [c for c in names if valid_name(c)]
        if warnings is not None and (len(good) != len(names) or not names):
            warnings.append((n, "capacidades desconocidas en %s: %s (se descartan)" % (
                path, ",".join(c for c in names if c not in good) or "(ninguna)")))
        out[path] = frozenset(good)
    return out


def parse_filecaps(text):
    """`/lib/pyos/filecaps` del volumen de sistema: '<ruta absoluta> <cap>[,<cap>...]' por línea.
    Devuelve {ruta: frozenset}. update.commit no se puede conceder por fichero."""
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        path, _, rest = line.partition(" ")
        caps = [c.strip() for c in rest.split(",") if c.strip()]
        if not path.startswith("/") or not caps:
            continue
        good = frozenset(c for c in caps if valid_name(c) and c != UPDATE_COMMIT)
        if good:
            out[path] = good
    return out
