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


def handle(msg):
    if type(msg) is not dict:
        return {"error": tr("petición no válida")}
    op = msg.get("op")
    if op == "estado":
        return {"info": update_info(), "history": history_tail(10)}
    if op == "historial":
        return {"history": history_tail(int(msg.get("n", 50)) if type(msg.get("n")) is int else 50)}
    if op == "volver":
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


def main(argv):
    lst = chan_listen("uc")
    announce()
    conns = []
    worker = None
    next_auto = uptime_ms() + 60 * 1000  # el primer intento, al minuto de arrancar
    while True:
        if worker is not None:
            got, _st = waitpid(worker, True)
            if got == worker:
                worker = None
        elif uptime_ms() >= next_auto:
            next_auto = uptime_ms() + AUTO_EVERY_MS
            try:                         # la vía en línea la hace uc-lite: ucd sigue respondiendo
                worker = spawn("/sbin/uc-lite.py", ["uc-lite", "auto"])
            except OSError:
                worker = None
        r, _ = poll([lst] + conns, [], 1000)
        if lst in r:
            try:
                fd, _pid = chan_accept(lst)
                conns.append(fd)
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
                continue
            try:
                rep = handle(msg)
            except OSError as e:
                rep = {"error": str(e)}
            try:
                chan_send(fd, rep)
            except OSError:
                pass
