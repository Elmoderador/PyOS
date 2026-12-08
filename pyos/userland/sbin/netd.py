# /sbin/netd — servicio de red de PyOS 4.0 (PyNet), canal "net" (reservado), contrato v1.
#
#   estado       configuración de la interfaz (net_info) y resumen del cortafuegos
#   reglas       reglas, políticas por defecto y contadores (fw_get)
#   aplicar      {rules, default_in, default_out}: cambia TODAS las reglas. Pide que quien
#                pregunta tenga net.admin (sellado por el kernel al conectar); el kernel las
#                valida (todo o nada) y netd las guarda en /etc/pyos/firewall.rules
#   diagnostico  comprobaciones de verdad: interfaz configurada, ping a la puerta de enlace y
#                resolución DNS (cada una con su resultado o su error)
#
# Al arrancar aplica /etc/pyos/firewall.rules si existe. Corre con su propio uid y solo tiene
# net.admin (para fw_set) y su canal. No usa confd: así no necesita la capacidad config, que
# permitiría cambiar toda la configuración del sistema.
include("/lib/chan.py")
include("/lib/svcapi.py")
include("/lib/fwrules.py")

RULES = "/etc/pyos/firewall.rules"
DIAG_HOST = "github.com"

OPS = {
    "estado": {"cap": None, "desc": "interfaz de red y resumen del cortafuegos"},
    "reglas": {"cap": None, "desc": "reglas del cortafuegos con sus contadores"},
    "aplicar": {"cap": "net.admin", "desc": "sustituye todas las reglas (rules, default_in, default_out)"},
    "diagnostico": {"cap": None, "desc": "interfaz, ping a la puerta de enlace y DNS"},
}


def fw_get():
    return _check(syscall(SYS_FW_GET))


def fw_set(rules, din, dout):
    return _check(syscall(SYS_FW_SET, rules, din, dout))


def load_saved():
    try:
        text = read_file(RULES).decode()
    except OSError:
        return
    try:
        rules, din, dout = fw_parse(text)
        n = fw_set(rules, din, dout)
        klog("netd: cortafuegos: %d reglas de %s" % (n, RULES))
    except (ValueError, OSError) as e:
        klog("netd: %s no se aplica (todo sigue permitido): %s" % (RULES, e))


def diagnostico():
    out = []
    info = net_info()
    ok = bool(info) and bool(info.get("configured"))
    out.append({"check": "interfaz", "ok": ok, "detail": "%s/%s gw %s dns %s (%s)" % (
        info.get("ip"), info.get("mask"), info.get("gw"), info.get("dns"), info.get("method"))
        if info else tr("no hay red")})
    if ok and info.get("gw") and info["gw"] != "0.0.0.0":
        try:
            ms = ping(info["gw"], getpid() & 0xFFFF, 1, 1000)
            out.append({"check": "gateway", "ok": ms is not None,
                        "detail": (tr("%d ms") % int(ms)) if ms is not None else tr("sin respuesta en 1 s")})
        except OSError as e:
            out.append({"check": "gateway", "ok": False, "detail": str(e)})
    if ok:
        try:
            ips = resolve(DIAG_HOST)
            out.append({"check": "dns", "ok": bool(ips), "detail": "%s -> %s" % (DIAG_HOST, ", ".join(ips[:2]))})
        except OSError as e:
            out.append({"check": "dns", "ok": False, "detail": str(e)})
    return out


def handle(msg, caps):
    op = msg.get("op")
    if op == "estado":
        fw = fw_get()
        return {"net": net_info(), "rules": len(fw["rules"]), "default_in": fw["default_in"],
                "default_out": fw["default_out"], "counts": fw["counts"]}
    if op == "reglas":
        return fw_get()
    if op == "aplicar":
        if "net.admin" not in caps:
            return {"error": tr("cambiar el cortafuegos necesita la capacidad net.admin"), "_code": E_PERM}
        rules = msg.get("rules")
        din, dout = msg.get("default_in", "allow"), msg.get("default_out", "allow")
        try:
            n = fw_set(rules, din, dout)
        except OSError as e:
            return {"error": str(e), "_code": E_VALUE}
        try:
            write_file(RULES, fw_format(rules, din, dout))
            saved = True
        except (OSError, KeyError, TypeError) as e:
            saved = False
            klog("netd: reglas aplicadas pero no guardadas: %s" % e)
        return {"rules": n, "saved": saved}
    if op == "diagnostico":
        return {"checks": diagnostico()}
    return {"error": tr("operación desconocida: %s") % op, "_code": E_OP}


def main(argv):
    load_saved()
    lst = chan_listen("net")
    conns = []
    caps_of = {}
    uid_of = {}
    while True:
        r, _ = poll([lst] + conns, [], 1000)
        for fd in r:
            if fd == lst:
                try:
                    fd2, pid = chan_accept(lst)
                    got = svc_admit(fd2, [uid_of.get(c) for c in conns])     # 4.0.0: B1
                    if got is not None:
                        conns.append(fd2)
                        caps_of[fd2], uid_of[fd2] = got
                except OSError:
                    pass
                continue
            try:
                msg = chan_recv(fd)
            except (EOFError, OSError):
                close(fd)
                conns.remove(fd)
                caps_of.pop(fd, None)
                continue
            try:
                if svc_is_v(msg):
                    rep = svc_v1(msg, "net", OPS, lambda m: handle(m, caps_of.get(fd, [])))
                else:
                    rep = svc_err(E_VERSION, tr("netd solo habla el contrato v1 (docs/API_SERVICIOS.md)"))
            except Exception as e:                       # ninguna petición tira netd
                klog("netd: error atendiendo una petición: %s: %s" % (type(e).__name__, e))
                rep = svc_err(E_INTERNAL, tr("petición no válida"))
            try:
                chan_send(fd, rep)
            except OSError:
                close(fd)                                # no lee sus respuestas (B1)
                conns.remove(fd)
                caps_of.pop(fd, None)
                uid_of.pop(fd, None)
