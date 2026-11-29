# /sbin/svcd — supervisor de servicios de PyOS 2.0 (svc2). Lo arranca `svc boot`.
#
# Definiciones en /etc/svc/<n>.svc. Campos v1: name, exec, args, description. Campos v2:
#   requires: a b        servicios que tienen que estar listos antes (orden de arranque)
#   restart: no | on-failure | always     (por defecto: no, como en la 1.x)
#   ready: chan <nombre>  el servicio está listo cuando registra ese canal (si no, al lanzarse)
#   mem: <MB>  cpu: <s>   límites del proceso (setrlimit), además de la cuota por defecto
#   caps: ...             informativo: las capacidades las decide /lib/pyos/services (D2)
#
# Capacidades (D2): un servicio recibe las de usuario (/lib/caps.py USER_CAPS) más las que le
# da /lib/pyos/services, del volumen de sistema, si su exec coincide. Así un .svc escrito en
# /etc (escribible) no puede pedir update.stage.
#
# Los servicios son hijos de svcd: los vigila con waitpid() y los reinicia con espera
# creciente (1 s, 2 s, 4 s... hasta 30 s; vuelve a 1 s si duró más de 60 s en marcha).
# Mantiene /var/run/<n>.pid (compatibilidad con la 1.x), publica sys.service.* en eventd si
# está en marcha y atiende peticiones en el canal "svc" (ver /sbin/svc.py).
include("/lib/events.py")
include("/lib/jobs.py")
include("/lib/caps.py")

SVCDIR = "/etc/svc"
SYSTEM = system_services()
RUN = "/var/run"
STOP_GRACE_MS = 3000
READY_WAIT_MS = 5000
BACKOFF_MAX_MS = 30000
STABLE_MS = 60000


def parse(name):
    try:
        text = read_file(SVCDIR + "/" + name + ".svc").decode()
    except OSError:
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
    for k in ("mem", "cpu"):
        if d[k] and not d[k].isdigit():
            return None
    return d


def enabled():
    try:
        return [l.strip() for l in read_file(SVCDIR + "/enabled").decode().splitlines() if l.strip()]
    except OSError:
        return []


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


class Supervisor:
    def __init__(self):
        self.svcs = {}
        self.bus = None
        self.by_pid = {}
        self.peer_caps = []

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

    def spawn(self, s, d):
        log = open("/var/log/" + s.name + ".log", O_WRONLY | O_CREAT | O_APPEND)
        argv = [s.name] + d["args"].split()
        caps = self.caps_for(d)
        try:
            if d["mem"] or d["cpu"]:
                pid = fork()
                if pid == 0:
                    setpgid(0, 0)             # grupo propio: el Ctrl+C de una orden no le llega
                    dup2(log, 1)
                    dup2(log, 2)
                    if d["mem"]:
                        setrlimit("mem", int(d["mem"]) << 20)
                    if d["cpu"]:
                        setrlimit("cpu", int(d["cpu"]))
                    cap_keep(caps)
                    try:
                        exec(d["exec"], argv)
                    except OSError:
                        pass
                    exit(127)
            else:
                pid = spawn_caps(d["exec"], argv, {1: log, 2: log}, "/", 0, caps)   # grupo propio
        finally:
            close(log)
        return pid

    def start(self, name, why="start"):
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

    def tick(self):
        self.reap()
        now = uptime_ms()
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
                        "description": d["description"] if d else tr("(definición inválida)")})
        return out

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
            names = [name] if type(name) is str else sorted(
                n[:-4] for n, t in listdir(SVCDIR) if n.endswith(".svc"))
            return {"services": self.status(names)}
        if op == "boot":
            return {"text": "\n".join(m for m in self.boot() if m)}
        if op == "health":
            return self.health()
        if type(name) is not str:
            return {"error": tr("falta el nombre del servicio")}
        if "svc.admin" not in self.peer_caps:
            return {"error": tr("arrancar o parar servicios necesita la capacidad svc.admin")}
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
    peers = {}
    while True:
        r, _ = poll([lst] + conns, [], 200)
        if lst in r:
            try:
                fd, pid = chan_accept(lst)
                conns.append(fd)
                try:
                    peers[fd] = cap_get(pid)
                except OSError:
                    peers[fd] = []
            except OSError:
                pass
        for fd in r:
            if fd == lst:
                continue
            try:
                msg = chan_recv(fd)
            except (EOFError, OSError):
                close(fd)
                conns.remove(fd)
                peers.pop(fd, None)
                continue
            sup.peer_caps = peers.get(fd, [])
            try:
                chan_send(fd, sup.request(msg))
            except OSError:
                pass
        sup.tick()
