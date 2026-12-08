# /sbin/svc — gestor de servicios de PyOS.
#   svc list | status [n] | start n | stop n | restart n | enable n | disable n | boot
# Definiciones en /etc/svc/<n>.svc (name/exec/args/description), habilitados en
# /etc/svc/enabled, PID en /var/run/<n>.pid, salida del servicio en /var/log/<n>.log.
#
# PyOS 2.0: si existe /sbin/svcd.py, `svc boot` arranca el supervisor (svc2) y las demás
# órdenes se le piden por el canal "svc". Sin supervisor, funciona como en la 1.x.
include("/lib/chan.py")
include("/lib/caps.py")

SVCD = "/sbin/svcd.py"
SVCDIR = "/etc/svc"
ENABLED = SVCDIR + "/enabled"
RUN = "/var/run"


def svc_state(st):
    """Estado que da svcd (parado, activo:PID, reinicio, fallido, parando), traducido."""
    name, sep, pid = st.partition(":")
    local = {"parado": tr("parado"), "activo": tr("activo"), "reinicio": tr("reinicio"),
             "fallido": tr("fallido"), "parando": tr("parando")}.get(name, name)
    return local + sep + pid


def valid_name(name):
    """4.0.0 (auditoría, A7): como en svcd, el nombre forma rutas: sin «/» ni «..»."""
    ok = "abcdefghijklmnopqrstuvwxyz0123456789._-"
    return (0 < len(name) <= 32 and name[0].isalnum() and all(c in ok for c in name)
            and ".." not in name)


def parse(name):
    if not valid_name(name):
        return None
    try:
        text = read_file(SVCDIR + "/" + name + ".svc").decode()
    except OSError:
        return None
    d = {"name": name, "args": "", "description": ""}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and ":" in line:
            k, v = line.split(":", 1)
            d[k.strip()] = v.strip()
    if "exec" not in d:
        return None
    return d


def services():
    return sorted(n[:-4] for n, t in listdir(SVCDIR) if n.endswith(".svc"))


def enabled():
    try:
        return [l.strip() for l in read_file(ENABLED).decode().splitlines() if l.strip()]
    except OSError:
        return []


def set_enabled(names):
    write_file(ENABLED, "".join(n + "\n" for n in names))


def pid_of(name):
    """PID si el servicio sigue vivo (comprueba /proc/<pid>/cmdline, no solo el pidfile)."""
    try:
        pid = int(read_file(RUN + "/" + name + ".pid").decode().strip())
    except (OSError, ValueError):
        return None
    try:
        cmd = read_file("/proc/%d/cmdline" % pid).decode()
    except OSError:
        return None
    parts = cmd.split()
    return pid if parts and parts[0] == name else None


def start(name):
    d = parse(name)
    if d is None:
        print(tr("svc: servicio desconocido o mal definido: ") + name)
        return 1
    pid = pid_of(name)
    if pid is not None:
        print(tr("svc: %s ya está en marcha (pid %d)") % (name, pid))
        return 0
    log = open("/var/log/" + name + ".log", O_WRONLY | O_CREAT | O_APPEND)
    try:
        pid = spawn_caps(d["exec"], [name] + d["args"].split(), {1: log, 2: log}, "/", None,
                         USER_CAPS)
    except OSError as e:
        print(tr("svc: no se pudo arrancar %s: %s") % (name, e))
        return 1
    finally:
        close(log)
    write_file(RUN + "/" + name + ".pid", str(pid) + "\n")
    print(tr("svc: %s arrancado (pid %d)") % (name, pid))
    return 0


def stop(name):
    pid = pid_of(name)
    if pid is None:
        print(tr("svc: %s no está en marcha") % name)
        return 1
    kill(pid, SIGTERM)
    try:
        unlink(RUN + "/" + name + ".pid")
    except OSError:
        pass
    print(tr("svc: %s detenido (pid %d)") % (name, pid))
    return 0


def status(names):
    en = enabled()
    print("%-10s %-10s %-8s %s" % (tr("SERVICIO"), tr("ESTADO"), tr("ARRANQUE"), tr("DESCRIPCIÓN")))
    for n in names:
        d = parse(n)
        pid = pid_of(n)
        st = (tr("activo:%d") % pid) if pid else tr("parado")
        print("%-10s %-10s %-8s %s" % (n, st, tr("sí") if n in en else tr("no"),
                                       tr(d["description"]) if d else tr("(definición inválida)")))
    return 0


# ------------------------------------------------------------------ cliente de svcd (svc2)
def svcd_connect(wait_ms=0):
    t0 = uptime_ms()
    while True:
        try:
            return chan_connect("svc")
        except OSError:
            if uptime_ms() - t0 >= wait_ms:
                return None
            sleep_ms(20)


def ask(fd, msg):
    chan_send(fd, msg)
    rep = chan_recv(fd)
    if "error" in rep:
        print("svc: " + rep["error"])
        return None
    return rep


def boot_svcd():
    """Lanza el supervisor (hijo de esta orden; al salir ella, lo adopta init) y le pide que
    arranque los servicios habilitados."""
    log = open("/var/log/svcd.log", O_WRONLY | O_CREAT | O_APPEND)
    try:
        spawn(SVCD, ["svcd"], {1: log, 2: log}, "/")
    finally:
        close(log)
    fd = svcd_connect(5000)
    if fd is None:
        print(tr("svc: el supervisor no respondió; servicios en modo 1.x"))
        return None
    rep = ask(fd, {"op": "boot"})
    if rep is not None and rep["text"]:
        print(rep["text"])
    return 0


def remote(fd, cmd, arg):
    if cmd in ("list", "status"):
        rep = ask(fd, {"op": "status", "name": arg})
        if rep is None:
            return 1
        print("%-10s %-10s %-8s %-8s %s" % (tr("SERVICIO"), tr("ESTADO"), tr("ARRANQUE"), tr("REINICIOS"),
                                            tr("DESCRIPCIÓN")))
        for s in rep["services"]:
            print("%-10s %-10s %-8s %-8s %s" % (s["name"], svc_state(s["state"]), tr("sí") if s["boot"] else tr("no"),
                                               "%d/%s" % (s["restarts"], s["restart"]), tr(s["description"])))
            if arg and s.get("heartbeat", "-") != "-":           # 4.0: solo con un nombre
                print("%-10s %s %s" % ("", tr("latido:"), s["heartbeat"]))
        return 0
    rep = ask(fd, {"op": cmd, "name": arg})
    if rep is None:
        return 1
    print(rep["text"])
    return 0 if "no se pudo" not in rep["text"] and "desconocido" not in rep["text"] else 1


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help", "help"):
        print(tr("uso: svc list | status [srv] | start|stop|restart|enable|disable srv | boot"))
        return 0
    cmd = argv[1]
    arg = argv[2] if len(argv) > 2 else None
    if arg is not None and not valid_name(arg):
        print(tr("svc: nombre de servicio no válido: %s") % arg[:40])
        return 2
    if cmd == "boot":
        if exists(SVCD) and svcd_connect() is None and boot_svcd() is not None:
            return 0
        for n in enabled():
            start(n)
        return 0
    fd = svcd_connect() if cmd in ("list", "status", "start", "stop", "restart") else None
    if fd is not None:
        if cmd not in ("list", "status") and arg is None:
            print(tr("svc: falta el nombre del servicio"))
            return 2
        return remote(fd, cmd, arg)
    if cmd in ("list", "status"):
        return status([arg] if arg else services())
    if arg is None:
        print(tr("svc: falta el nombre del servicio"))
        return 2
    if cmd == "start":
        return start(arg)
    if cmd == "stop":
        return stop(arg)
    if cmd == "restart":
        stop(arg)
        sleep_ms(50)
        return start(arg)
    if cmd in ("enable", "disable"):
        if parse(arg) is None:
            print(tr("svc: servicio desconocido: ") + arg)
            return 1
        en = [n for n in enabled() if n != arg]
        if cmd == "enable":
            en.append(arg)
        set_enabled(en)
        print((tr("svc: %s habilitado en el arranque") if cmd == "enable"
               else tr("svc: %s deshabilitado en el arranque")) % arg)
        return 0
    print(tr("svc: orden desconocida: ") + cmd)
    return 2
