# /sbin/ucd — servicio de UC (SPEC_UC §2). Canal "uc": estado, historial, volver.
# Publica en eventd: uc.reboot.required (hay una versión en prueba esperando reinicio) y
# uc.update.failed (el último arranque de prueba no se confirmó y se volvió atrás).
# Las importaciones de paquetes .ucb las hace uc-lite (proceso del usuario que lee el paquete
# en flujo); ucd NO confirma arranques (D17: solo init).
include("/lib/uclib.py")
include("/lib/events.py")


def notify(topic, data):
    try:
        bus = ev_connect()
        ev_publish(bus, topic, data)
        close(bus)
    except OSError:
        pass


def handle(msg, caps=()):
    if type(msg) is not dict:
        return {"error": tr("petición no válida")}
    op = msg.get("op")
    if op == "estado":
        return {"info": update_info(), "history": history_tail(10)}
    if op == "historial":
        return {"history": history_tail(int(msg.get("n", 50)) if type(msg.get("n")) is int else 50)}
    if op == "volver":
        if "update.stage" not in caps:            # 3.0: la identidad la sella el kernel
            return {"error": tr("volver a la versión anterior necesita permiso de administrador "
                                "(elevar uc volver)")}
        ok, why = update_rollback()
        if ok:
            history_add(update_info().get("version"), why["version"], None, [], "volver",
                        "conjunto " + why["set"])
            notify("uc.reboot.required", {"version": why["version"]})
        return {"ok": ok, "result": why}
    return {"error": tr("orden desconocida: %s") % op}


def announce():
    info = update_info()
    if not info.get("available"):
        return
    other = [n for n, s in (info.get("sets") or {}).items() if n != info.get("booted")]
    if other and info.get("active") == other[0] and info["sets"][other[0]]["state"] == "probando":
        notify("uc.reboot.required", {"version": info["sets"][other[0]]["version"]})
    for line in history_tail(1):
        if " vuelta-atras " in line:
            notify("uc.update.failed", {"detail": line})


AUTO_EVERY_MS = 10 * 60 * 1000          # ucd mira la política cada 10 min; uc-lite decide


JOB_OUTPUT_MAX = 64 * 1024


def start_job(op):
    """3.0: `uc buscar` / `uc descargar` de cualquier usuario los hace ucd (uid 0, con sus
    capacidades) con uc-lite: consultar y bajar una versión firmada no instala nada. Devuelve
    (pid, lectura de la salida)."""
    r, w = pipe()
    null = open("/dev/null", O_RDWR)
    try:
        pid = spawn("/sbin/uc-lite.py", ["uc-lite", op], {0: null, 1: w, 2: w})
    finally:
        close(w)
        close(null)
    return pid, r


def main(argv):
    lst = chan_listen("uc")
    announce()
    conns = []
    peers = {}
    worker = None
    job = None                           # {"op", "pid", "out" (fd), "buf", "clients": [fd...]}
    next_auto = uptime_ms() + 60 * 1000  # el primer intento, al minuto de arrancar
    while True:
        if worker is not None:
            got, _st = waitpid(worker, True)
            if got == worker:
                worker = None
        elif job is None and uptime_ms() >= next_auto:
            next_auto = uptime_ms() + AUTO_EVERY_MS
            try:                         # la vía en línea la hace uc-lite: ucd sigue respondiendo
                worker = spawn("/sbin/uc-lite.py", ["uc-lite", "auto"])
            except OSError:
                worker = None
        watch = [lst] + conns + ([job["out"]] if job is not None else [])
        r, _ = poll(watch, [], 1000)
        if job is not None and job["out"] in r:
            data = read(job["out"], 4096)
            if data:
                if len(job["buf"]) < JOB_OUTPUT_MAX:
                    job["buf"] += data[:JOB_OUTPUT_MAX - len(job["buf"])]
            else:
                close(job["out"])
                st = waitpid(job["pid"])[1]
                rep = {"status": st, "output": job["buf"].decode("utf-8", "replace")}
                for c in job["clients"]:
                    try:
                        chan_send(c, rep)
                    except OSError:
                        pass
                job = None
        if lst in r:
            try:
                fd, _pid = chan_accept(lst)
                conns.append(fd)
                try:
                    peers[fd] = chan_info(fd).get("peer_caps") or []
                except OSError:
                    peers[fd] = []
            except OSError:
                pass
        for fd in r:
            if fd == lst or fd not in conns:
                continue
            try:
                msg = chan_recv(fd)
            except (EOFError, OSError):
                close(fd)
                conns.remove(fd)
                peers.pop(fd, None)
                if job is not None and fd in job["clients"]:
                    job["clients"].remove(fd)
                continue
            if type(msg) is dict and msg.get("op") in ("buscar", "descargar"):
                if worker is not None:
                    rep = {"error": tr("hay una comprobación automática en curso; prueba en un momento")}
                elif job is not None and job["op"] != msg["op"]:
                    rep = {"error": tr("ucd está haciendo otra cosa (%s); prueba en un momento") % job["op"]}
                else:
                    if job is None:
                        try:
                            pid, out = start_job(msg["op"])
                            job = {"op": msg["op"], "pid": pid, "out": out, "buf": b"", "clients": []}
                        except OSError as e:
                            rep = {"error": str(e)}
                    if job is not None:
                        job["clients"].append(fd)      # la respuesta llega al acabar uc-lite
                        continue
            else:
                try:
                    rep = handle(msg, peers.get(fd, []))
                except OSError as e:
                    rep = {"error": str(e)}
            try:
                chan_send(fd, rep)
            except OSError:
                pass
