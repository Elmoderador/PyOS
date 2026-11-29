"""Capacidades por proceso (PyOS 2.0, decisión D2; ARCHITECTURE_V2 §5.1).

Una capacidad es un permiso con nombre. Cada proceso tiene un conjunto; los hijos lo heredan
(fork, spawn, exec) y solo pueden reducirlo, salvo por las capacidades de fichero de los
programas del volumen de sistema (verificado y de solo lectura), que se suman al ejecutarlos.

  update.stage     pedir al kernel que verifique e instale un paquete firmado (update_*)
  update.commit    confirmar un arranque de prueba: SOLO el PID 1, nunca se hereda
  system.write     escribir el volumen de sistema (solo el propio kernel, durante update_*)
  disk.raw         operaciones de bloque sobre los discos (fsck con reparación)
  net.admin        configurar la red y escuchar en puertos < 1024
  power            apagar y reiniciar
  sys.nice         subir la prioridad (bajar nice) de cualquier proceso
  config           escribir la configuración del sistema (confd)
  svc.admin        arrancar y parar servicios (svcd)
  lx               subsistema Linux (modo alojado)
  ipc.register:*   registrar canales con nombre no reservados
  ipc.register:<n> registrar el canal reservado <n> (uc, config, events, svc, notify, desktop)

Una capacidad no sustituye a la verificación de firma: con update.stage solo se instala lo
firmado por una clave del almacén y para su canal (UC-14).
"""

UPDATE_STAGE = "update.stage"
UPDATE_COMMIT = "update.commit"
SYSTEM_WRITE = "system.write"
DISK_RAW = "disk.raw"
NET_ADMIN = "net.admin"
POWER = "power"
SYS_NICE = "sys.nice"
CONFIG = "config"
SVC_ADMIN = "svc.admin"
LX = "lx"
IPC_ANY = "ipc.register:*"

RESERVED_CHANNELS = ("uc", "config", "events", "svc", "notify", "desktop")
MAX_CAPS = 64
MAX_NAME = 48

ALL = frozenset([UPDATE_STAGE, UPDATE_COMMIT, SYSTEM_WRITE, DISK_RAW, NET_ADMIN, POWER, SYS_NICE,
                 CONFIG, SVC_ADMIN, LX, IPC_ANY] + ["ipc.register:" + n for n in RESERVED_CHANNELS])

# Lo que recibe lo que lanza el usuario (shell y sus hijos): todo salvo instalar actualizaciones,
# confirmar arranques, escribir el sistema y el disco en bruto (ARCHITECTURE_V2 §5.1).
USER_DEFAULT = frozenset([NET_ADMIN, POWER, CONFIG, SVC_ADMIN, LX, IPC_ANY])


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
