# /sbin/svcd — supervisor de servicios de PyOS 2.0 (svc2). Lo arranca `svc boot`.
#
# Definiciones en /etc/svc/<n>.svc. Campos v1: name, exec, args, description. Campos v2:
#   requires: a b        servicios que tienen que estar listos antes (orden de arranque)
#   restart: no | on-failure | always     (por defecto: no, como en la 1.x)
#   ready: chan <nombre>  el servicio está listo cuando registra ese canal (si no, al lanzarse)
#   mem: <MB>  cpu: <s>   límites del proceso (setrlimit), además de la cuota por defecto
#   caps: ...             informativo: las capacidades las decide /lib/pyos/services (D2)
#   uid: <n>              (3.0) usuario del servicio; sin él, SERVICE_UID (99). Los del sistema
#                         usan el de /lib/pyos/services (uid=, owns=), no el de /etc.
#
# 3.0: ningún servicio corre como root salvo authd. Cada uno tiene su uid y solo es dueño de lo
# que escribe (owns= en /lib/pyos/services); svcd se lo prepara antes de lanzarlo. Antes un fallo
# en httpd (que atiende la red) daba escritura sobre todo lo de root: /etc, /var...
#
# Capacidades (D2): un servicio recibe las de usuario (/lib/caps.py USER_CAPS) más las que le
# da /lib/pyos/services, del volumen de sistema, si su exec coincide. Así un .svc escrito en
# /etc (escribible) no puede pedir update.stage.
#
# Los servicios son hijos de svcd: los vigila con waitpid() y los reinicia con espera
# creciente (1 s, 2 s, 4 s... hasta 30 s; vuelve a 1 s si duró más de 60 s en marcha).
# Mantiene /var/run/<n>.pid (compatibilidad con la 1.x), publica sys.service.* en eventd si
# está en marcha y atiende peticiones en el canal "svc" (ver /sbin/svc.py).
#
# 4.0 (PyCore): latido. A un servicio con heartbeat=<canal> en /lib/pyos/services (o
# «heartbeat: <canal>» en su .svc) svcd le pide {"v": 1, "op": "contrato"} cada HB_EVERY_MS,
# sin bloquearse: conecta, envía y espera la respuesta en el mismo poll() que las peticiones.
# Si no responde en HB_TIMEOUT_MS, se vuelve a probar en seguida; con HB_MISSES fallos seguidos
# se da por colgado: evento sys.service.hung, SIGKILL y su política restart: de siempre. Un
# servicio que se cuelga se detecta, como mucho, en HB_EVERY_MS + HB_MISSES × (HB_TIMEOUT_MS +
# 200 ms del periodo del bucle) = 9,4 s, más lo que tarde svcd en tener CPU.
include("/lib/events.py")
include("/lib/jobs.py")
include("/lib/caps.py")
include("/lib/svcapi.py")

SYS_CHMOD, SYS_CHOWN, SYS_CHGRP = 119, 120, 123
SERVICE_UID = 99                     # servicios de /etc/svc sin uid: (ningún fichero es suyo)
LEGACY_SNAPSHOT = "/var/lib/uc/etc-snapshot"
SVCDIR = "/etc/svc"
SYSTEM = system_services()
RUN = "/var/run"
STOP_GRACE_MS = 3000
READY_WAIT_MS = 5000
BACKOFF_MAX_MS = 30000
STABLE_MS = 60000
HB_EVERY_MS = 5000
HB_TIMEOUT_MS = 2000
HB_MISSES = 2
# 4.0.0 (auditoría, A4/A5): clientes del canal "svc". svcd tiene 64 descriptores y los necesita
# para el latido, los registros y lanzar servicios: los clientes no pueden quedárselos.
MAX_CONNS = 24
UID_CONNS = 4                        # de un mismo uid de persona
USER_UID_MIN = 1000
IDLE_MS = 30000                      # un cliente callado se cierra
# Errores de svcd o del sistema al sondear (no del servicio sondeado): no cuentan como fallo
# del latido (A5/A6: antes svcd mataba servicios sanos porque a él le faltaban descriptores).
EMFILE, ENOBUFS = 24, 105
NAME_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789._-"


def valid_service_name(name):
    """4.0.0 (auditoría, A7): el nombre forma rutas (/etc/svc/<n>.svc, /var/log/<n>.log,
    /var/run/<n>.pid): sin «/», sin «..» y con caracteres seguros."""
    return (type(name) is str and 0 < len(name) <= 32 and name[0].isalnum()
            and all(c in NAME_CHARS for c in name) and ".." not in name)


def parse(name):
    if not valid_service_name(name):
        return None
    sysd = SYSTEM.get(name)
    if sysd is not None and sysd.get("mandatory"):
        # 3.0: authd y compañía no dependen de /etc (que una 2.x o un usuario pueden cambiar)
        return {"name": name, "exec": sysd["exec"], "args": "", "requires": "", "restart": "always",
                "ready": sysd.get("ready", ""), "mem": "", "cpu": "", "caps": "",
                "description": tr("servicio obligatorio del sistema")}
    path = SVCDIR + "/" + name + ".svc"
    try:
        st = stat(path)
        text = read_file(path).decode()
    except (OSError, ValueError):
        return None
    if st.get("uid", 0) != 0 or st.get("perm", 0) & 0o022:
        # 4.0.0 (A7): como apps.policy o pkgkeys, una definición solo cuenta si es de root y
        # nadie más puede cambiarla.
        klog("svcd: %s no es solo de root: se ignora" % path)
        return None
    d = {"name": name, "args": "", "description": "", "requires": "", "restart": "no",
         "ready": "", "mem": "", "cpu": "", "caps": ""}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and ":" in line:
            k, v = line.split(":", 1)
            d[k.strip()] = v.strip()
    if "exec" not in d or d["restart"] not in ("no", "on-failure", "always"):
        return None
    u = d.get("uid", "")
    if u and not (u.isdigit() and 0 < int(u) < 65536):
        return None                    # 4.0.0 (A7): un servicio de /etc/svc nunca corre como root
    for k in ("mem", "cpu"):
        if d[k] and not d[k].isdigit():
            return None
    return d


def _mkparents(path):
    cur = ""
    for part in [x for x in path.split("/") if x][:-1]:
        cur += "/" + part
        if not exists(cur):
            mkdir(cur)


def _own(path, uid):
    st = stat(path)
    if st.get("uid") != uid:
        _check(syscall(SYS_CHOWN, path, uid))
    if st.get("gid", st.get("uid")) != uid:
        _check(syscall(SYS_CHGRP, path, uid))


def _own_tree(path, uid):
    _own(path, uid)
    for name, t in listdir(path):
        if name == "etc-snapshot":          # la copia de /etc de una 2.x: sigue siendo de root
            continue
        if t == "dir":
            _own_tree(path + "/" + name, uid)
        else:
            _own(path + "/" + name, uid)


def give(path, uid):
    """Deja path (y, si es un directorio, lo que tiene dentro) a nombre de uid; si no existe, lo
    crea. Las rutas salen de /lib/pyos/services (sistema, verificado): ninguna está dentro de algo
    que sea de un servicio, así que un servicio no puede cambiar a qué apuntan."""
    is_dir = path.endswith("/")
    p = path.rstrip("/")
    try:
        if not exists(p):
            _mkparents(p)
            if is_dir:
                mkdir(p)
            else:
                write_file(p, b"")
        if is_dir:
            _own_tree(p, uid)
        else:
            _own(p, uid)
    except OSError as e:
        print(tr("svcd: no se pudo preparar %s para el uid %d: %s") % (p, uid, e))


def mandatory():
    return sorted(n for n, d in SYSTEM.items() if d.get("mandatory"))


def enabled():
    """Los obligatorios primero (3.0), luego los de /etc/svc/enabled."""
    try:
        en = [l.strip() for l in read_file(SVCDIR + "/enabled").decode().splitlines() if l.strip()]
    except OSError:
        en = []
    must = mandatory()
    return must + [n for n in en if n not in must]


class Service:
    def __init__(self, name):
        self.name = name
        self.pid = None
        self.state = "parado"          # parado | activo | reinicio | fallido | parando
        self.wanted = False
        self.restarts = 0
        self.started_at = 0
        self.retry_at = None
        self.backoff = 1000
        self.stop_deadline = None
        self.last_status = None
        self.ready_chan = None         # canal que debe registrar para estar "listo"
        self.ready = True
        self.hb_chan = ""              # 4.0: canal del latido ("" = sin latido)
        self.hb_fd = None              # sondeo en curso
        self.hb_deadline = 0
        self.hb_next = 0
        self.hb_misses = 0
        self.hb_ok_at = None           # último latido respondido (uptime_ms)
        self.hung = 0                  # veces que se ha dado por colgado


class Supervisor:
    def __init__(self):
        self.svcs = {}
        self.bus = None
        self.by_pid = {}
        self.peer_caps = []
        self.starting = []             # 4.0.0 (A11): cadena de dependencias en curso

    def svc(self, name):
        s = self.svcs.get(name)
        if s is None:
            s = Service(name)
            self.svcs[name] = s
        return s

    # ------------------------------------------------------------ eventos
    def event(self, topic, data):
        for _ in range(2):
            if self.bus is None:
                try:
                    self.bus = ev_connect()
                    set_nonblock(self.bus)
                except OSError:
                    self.bus = None
                    return
            try:
                ev_publish(self.bus, topic, data)
                return
            except OSError:
                close(self.bus)               # eventd se reinició: reconectar una vez
                self.bus = None

    # ------------------------------------------------------------ arrancar y parar
    def caps_for(self, d):
        sysd = SYSTEM.get(d["name"])
        extra = sysd["caps"] if sysd is not None and sysd["exec"] == d["exec"] else []
        return sorted(set(USER_CAPS) | set(extra))

    def system_def(self, d):
        sysd = SYSTEM.get(d["name"])
        return sysd if sysd is not None and sysd["exec"] == d["exec"] else None

    def identity(self, d):
        """(uid, rutas que son suyas) del servicio."""
        sysd = self.system_def(d)
        if sysd is not None:
            if d["name"] == "ucd" and exists(LEGACY_SNAPSHOT + "/meta"):
                # Arranque de prueba que viene de una 2.x: su init restaurará esa copia de /etc
                # si esta versión no se confirma, y la copia está en /var/lib/uc. Hasta
                # confirmar, ucd sigue como en la 2.x (root) para no dejarle cambiarla.
                return 0, []
            return sysd["uid"], sysd["owns"]
        u = d.get("uid", "")
        return (int(u) if u.isdigit() and int(u) < 65536 else SERVICE_UID), []

    def spawn(self, s, d):
        uid, owns = self.identity(d)
        for path in owns:
            give(path, uid)
        log = open("/var/log/" + s.name + ".log", O_WRONLY | O_CREAT | O_APPEND)
        argv = [s.name] + d["args"].split()
        mine = set(cap_get())
        caps = [c for c in self.caps_for(d) if c in mine]
        limits = {}
        if d["mem"]:
            limits["mem"] = int(d["mem"]) << 20
        if d["cpu"]:
            limits["cpu"] = int(d["cpu"])
        try:
            # grupo propio (pgid 0): el Ctrl+C de una orden no le llega
            pid = _check(syscall(SYS_SPAWN, d["exec"], argv, {1: log, 2: log}, "/", 0, caps, uid,
                                 False, None, limits or None))
        finally:
            close(log)
        return pid

    def start(self, name, why="start"):
        if not valid_service_name(name):
            return tr("svc: nombre de servicio no válido: %s") % str(name)[:40]
        if name in self.starting:
            # 4.0.0 (auditoría, A11): antes, recursión sin fin y svcd terminaba.
            return tr("svc: dependencia circular: %s") % " -> ".join(self.starting + [name])
        self.starting.append(name)
        try:
            return self._start(name, why)
        finally:
            self.starting.pop()

    def _start(self, name, why):
        d = parse(name)
        if d is None:
            return tr("svc: servicio desconocido o mal definido: ") + name
        s = self.svc(name)
        if s.pid is not None:
            s.wanted = True
            return tr("svc: %s ya está en marcha (pid %d)") % (name, s.pid)
        msgs = []
        for dep in d["requires"].split():
            if dep == name:
                continue
            dsv = self.svcs.get(dep)
            if dsv is None or dsv.pid is None:
                msgs.append(self.start(dep, tr("dependencia de ") + name))
            if self.svcs.get(dep) is None or self.svcs[dep].pid is None:
                s.state = "fallido"
                msgs.append(tr("svc: %s no arranca: falta su dependencia %s") % (name, dep))
                return "\n".join(msgs)
        try:
            pid = self.spawn(s, d)
        except OSError as e:
            s.state = "fallido"
            msgs.append(tr("svc: no se pudo arrancar %s: %s") % (name, e))
            return "\n".join(msgs)
        s.pid, s.state, s.wanted = pid, "activo", True
        s.started_at, s.retry_at, s.stop_deadline = uptime_ms(), None, None
        sysd = self.system_def(d)
        s.hb_chan = (sysd or {}).get("heartbeat") or d.get("heartbeat", "")
        self.hb_reset(s)
        s.hb_next = uptime_ms() + HB_EVERY_MS
        self.by_pid[pid] = s
        write_file(RUN + "/" + name + ".pid", str(pid) + "\n")
        ready = self.wait_ready(s, d)
        self.event("sys.service.started", {"name": name, "pid": pid, "why": why})
        msgs.append(tr("svc: %s arrancado (pid %d)") % (name, pid))
        if not ready and s.pid is not None:
            msgs.append(tr("svc: AVISO: %s no estuvo listo en %d ms (no registra el canal %s): no "
                        "cuenta como sano") % (name, READY_WAIT_MS, s.ready_chan))
        return "\n".join(msgs)

    def wait_ready(self, s, d):
        parts = d["ready"].split()
        s.ready_chan, s.ready = None, True
        if len(parts) != 2 or parts[0] != "chan":
            return True
        s.ready_chan, s.ready = parts[1], False
        t0 = uptime_ms()
        while uptime_ms() - t0 < READY_WAIT_MS:
            try:
                names = [l.split()[0] for l in read_file("/proc/channels").decode().splitlines() if l]
            except OSError:
                names = []
            if parts[1] in names:
                s.ready = True
                return True
            if s.pid is None:
                return False
            self.reap()
            sleep_ms(20)
        self.event("sys.service.failed", {"name": s.name, "why": tr("no está listo")})
        return False

    def check_ready(self, s):
        """Un servicio lento que acaba registrando su canal pasa a estar listo."""
        if s.ready or s.ready_chan is None:
            return s.ready
        try:
            names = [l.split()[0] for l in read_file("/proc/channels").decode().splitlines() if l]
        except OSError:
            names = []
        s.ready = s.ready_chan in names
        return s.ready

    def stop(self, name):
        if name in mandatory():
            return tr("svc: %s es obligatorio y no se puede parar") % name
        s = self.svcs.get(name)
        if s is None or s.pid is None:
            if s is not None:
                s.wanted, s.retry_at = False, None
                if s.state == "reinicio":
                    s.state = "parado"
            return tr("svc: %s no está en marcha") % name
        s.wanted = False
        pid = s.pid
        s.state = "parando"
        s.stop_deadline = uptime_ms() + STOP_GRACE_MS
        try:
            kill(pid, SIGTERM)
        except OSError:
            pass
        return tr("svc: %s detenido (pid %d)") % (name, pid)

    # ------------------------------------------------------------ vigilancia
    def reap(self):
        while True:
            try:
                pid, status = waitpid(-1, True)
            except OSError:
                return
            if pid == 0:
                return
            s = self.by_pid.pop(pid, None)
            if s is not None:
                self.exited(s, status)

    def exited(self, s, status):
        d = parse(s.name)
        s.pid, s.stop_deadline, s.last_status = None, None, status
        self.hb_reset(s)
        try:
            unlink(RUN + "/" + s.name + ".pid")
        except OSError:
            pass
        policy = d["restart"] if d is not None else "no"
        again = s.wanted and (policy == "always" or (policy == "on-failure" and status != 0))
        if not s.wanted:
            s.state = "parado"
            self.event("sys.service.stopped", {"name": s.name, "status": status})
            return
        if not again:
            s.state = "fallido" if status != 0 else "parado"
            s.wanted = False
            self.event("sys.service.failed" if status != 0 else "sys.service.stopped",
                       {"name": s.name, "status": status})
            return
        now = uptime_ms()
        if now - s.started_at > STABLE_MS:
            s.backoff = 1000
        s.state = "reinicio"
        s.retry_at = now + s.backoff
        self.event("sys.service.failed", {"name": s.name, "status": status,
                                          "retry_ms": s.backoff})
        s.backoff = min(s.backoff * 2, BACKOFF_MAX_MS)

    # ------------------------------------------------------------ latido (4.0)
    def hb_reset(self, s):
        if s.hb_fd is not None:
            try:
                close(s.hb_fd)
            except OSError:
                pass
        s.hb_fd, s.hb_misses = None, 0

    def hb_fds(self):
        return [s.hb_fd for s in self.svcs.values() if s.hb_fd is not None]

    def hb_reply(self, fd):
        """El servicio del sondeo fd ha contestado (o cerrado)."""
        for s in self.svcs.values():
            if s.hb_fd == fd:
                try:
                    r = chan_recv(fd)
                    ok = type(r) is dict and r.get("v") == SVC_VERSION
                except (EOFError, OSError):
                    ok = False
                try:
                    close(fd)
                except OSError:
                    pass
                s.hb_fd = None
                if ok:
                    s.hb_misses, s.hb_ok_at = 0, uptime_ms()
                    s.hb_next = s.hb_ok_at + HB_EVERY_MS
                else:
                    self.hb_miss(s, tr("respuesta no válida"))
                return True
        return False

    def hb_miss(self, s, why):
        s.hb_misses += 1
        s.hb_next = uptime_ms()                # se vuelve a probar en seguida
        if s.hb_misses < HB_MISSES or s.pid is None:
            return
        s.hung += 1
        klog("svcd: %s (pid %d) no responde al latido (%s): se reinicia" % (s.name, s.pid, why))
        self.event("sys.service.hung", {"name": s.name, "pid": s.pid, "why": why})
        self.hb_reset(s)
        try:
            kill(s.pid, SIGKILL)
        except OSError:
            pass

    def hb_tick(self, now):
        for s in list(self.svcs.values()):
            if not s.hb_chan or s.pid is None or s.state != "activo":
                continue
            if s.hb_fd is not None:
                if now >= s.hb_deadline:
                    self.hb_reset_fd(s)
                    self.hb_miss(s, tr("sin respuesta en %d ms") % HB_TIMEOUT_MS)
                continue
            if now < s.hb_next or not self.check_ready(s):
                continue
            try:
                fd = chan_connect(s.hb_chan)
            except OSError as e:
                if e.args and e.args[0] in (EMFILE, ENOBUFS):
                    s.hb_next = now + HB_EVERY_MS          # problema de svcd, no del servicio
                    continue
                self.hb_miss(s, str(e))
                continue
            try:
                chan_send(fd, {"v": SVC_VERSION, "op": "contrato"})
            except OSError as e:
                close(fd)
                if e.args and e.args[0] in (EMFILE, ENOBUFS):
                    s.hb_next = now + HB_EVERY_MS
                    continue
                self.hb_miss(s, str(e))
                continue
            s.hb_fd, s.hb_deadline = fd, now + HB_TIMEOUT_MS

    def hb_reset_fd(self, s):
        try:
            close(s.hb_fd)
        except OSError:
            pass
        s.hb_fd = None

    def tick(self):
        self.reap()
        now = uptime_ms()
        self.hb_tick(now)
        for s in list(self.svcs.values()):
            if s.state == "reinicio" and s.wanted and s.retry_at is not None and now >= s.retry_at:
                s.restarts += 1
                s.retry_at = None
                self.start(s.name, "reinicio")
            if s.state == "parando" and s.pid is not None and s.stop_deadline is not None \
                    and now >= s.stop_deadline:
                try:
                    kill(s.pid, SIGKILL)
                except OSError:
                    pass
                s.stop_deadline = None

    # ------------------------------------------------------------ peticiones
    def status(self, names):
        out = []
        en = enabled()
        for n in names:
            d = parse(n)
            s = self.svcs.get(n)
            st = "parado"
            if s is not None:
                st = ("activo:%d" % s.pid) if s.pid is not None and s.state == "activo" else s.state
            out.append({"name": n, "state": st, "boot": n in en,
                        "restarts": s.restarts if s is not None else 0,
                        "restart": d["restart"] if d else "-",
                        "heartbeat": self.hb_text(s),
                        "description": d["description"] if d else tr("(definición inválida)")})
        return out

    def hb_text(self, s):
        if s is None or not s.hb_chan:
            return "-"
        text = tr("sin respuesta aún") if s.hb_ok_at is None else \
            tr("hace %d ms") % (uptime_ms() - s.hb_ok_at)
        return text + (tr(" · colgado %d veces") % s.hung if s.hung else "")

    def boot(self):
        return [self.start(n, "arranque") for n in enabled()]

    def health(self):
        """Servicios esenciales (/lib/pyos/services) habilitados: si todos están en marcha y
        desde hace cuánto (ventana de estabilidad para confirmar un arranque de prueba, D17)."""
        now = uptime_ms()
        out, healthy, stable = [], True, None
        en = enabled()
        for n in sorted(SYSTEM):
            if not SYSTEM[n]["essential"] or n not in en:
                continue
            s = self.svcs.get(n)
            up = now - s.started_at if s is not None and s.pid is not None and s.state == "activo" else None
            if up is not None and not self.check_ready(s):
                up = None                  # en marcha pero colgado: no cuenta (T-UC-7)
            if up is None:
                healthy = False
            else:
                stable = up if stable is None else min(stable, up)
            out.append({"name": n, "up_ms": up, "restarts": s.restarts if s is not None else 0})
        return {"healthy": healthy, "stable_ms": stable or 0, "services": out}

    def request(self, msg):
        if type(msg) is not dict:
            return {"error": tr("petición no válida")}
        op = msg.get("op")
        name = msg.get("name")
        if op == "status":
            names = [name] if type(name) is str else sorted(set(
                n[:-4] for n, t in listdir(SVCDIR) if n.endswith(".svc")) | set(mandatory()))
            return {"services": self.status(names)}
        if op == "health":
            return self.health()
        if op != "boot" and type(name) is not str:
            return {"error": tr("falta el nombre del servicio")}
        if "svc.admin" not in self.peer_caps:
            return {"error": tr("arrancar o parar servicios necesita la capacidad svc.admin")}
        if op == "boot":
            return {"text": "\n".join(m for m in self.boot() if m)}
        if op == "start":
            return {"text": self.start(name)}
        if op == "stop":
            return {"text": self.stop(name)}
        if op == "restart":
            text = self.stop(name)
            s = self.svcs.get(name)
            t0 = uptime_ms()
            while s is not None and s.pid is not None and uptime_ms() - t0 < STOP_GRACE_MS + 500:
                self.tick()
                sleep_ms(20)
            return {"text": text + "\n" + self.start(name)}
        return {"error": tr("orden desconocida: ") + str(op)}


def main(argv):
    sup = Supervisor()
    lst = chan_listen("svc")
    conns = []
    peers = {}                       # fd -> (capacidades, uid, última actividad)
    while True:
        hb = sup.hb_fds()
        now = uptime_ms()
        for fd in [f for f in conns if now - peers[f][2] > IDLE_MS]:
            close(fd)
            conns.remove(fd)
            peers.pop(fd, None)
        try:
            r, _ = poll([lst] + conns + hb, [], 200)
        except OSError:
            r = []
        if lst in r:
            try:
                fd, pid = chan_accept(lst)
            except OSError:
                fd = None
            if fd is not None:
                try:
                    info = chan_info(fd)
                    caps, uid = info.get("peer_caps") or [], info.get("peer_uid")
                    set_nonblock(fd)                          # A4: nunca se bloquea al responder
                except OSError:
                    caps, uid = None, None
                mine = sum(1 for f in conns if peers[f][1] == uid)
                if caps is None or len(conns) >= MAX_CONNS or (
                        type(uid) is int and uid >= USER_UID_MIN and mine >= UID_CONNS):
                    close(fd)                                 # A5: sin sitio para este cliente
                else:
                    conns.append(fd)
                    peers[fd] = (caps, uid, uptime_ms())      # 3.0: sellado al conectar
        for fd in r:
            if fd == lst:
                continue
            if fd in hb:
                sup.hb_reply(fd)
                continue
            if fd not in conns:
                continue
            try:
                msg = chan_recv(fd)
            except (EOFError, OSError):
                close(fd)
                conns.remove(fd)
                peers.pop(fd, None)
                continue
            caps, uid, _ = peers[fd]
            peers[fd] = (caps, uid, uptime_ms())
            sup.peer_caps = caps
            try:
                rep = sup.request(msg)
            except Exception as e:                            # ninguna petición tira svcd
                klog("svcd: error atendiendo una petición: %s: %s" % (type(e).__name__, e))
                rep = {"error": tr("petición no válida")}
            try:
                chan_send(fd, rep)
            except OSError:
                close(fd)                                     # A4: no lee sus respuestas
                conns.remove(fd)
                peers.pop(fd, None)
        try:
            sup.tick()
        except Exception as e:
            klog("svcd: error en la vigilancia: %s: %s" % (type(e).__name__, e))
