# /sbin/confd — servicio de configuración (canal "config"). Ver /lib/conf.py.
#   {"op": "get", "key": k}           -> {"value": v o None}
#   {"op": "list", "prefix": p}       -> {"values": {...}}
#   {"op": "set", "key": k, "value": v} -> {} o {"error": ...}; publica sys.config.changed
#   {"op": "unset", "key": k}         -> vuelve al valor por defecto
# 3.0 (P2): leer, cualquiera. Cambiar, solo con la capacidad `config` (se pide con `elevar`),
# salvo las preferencias de la persona sentada delante (USER_KEYS: idioma y accesibilidad), que
# puede cambiar cualquier sesión. La identidad del que pide la sella el kernel al conectar.
# 4.0.0: con "v": 1 en el mensaje responde con el contrato versionado de /lib/svcapi.py
# (docs/API_SERVICIOS.md); sin "v", exactamente como en la 3.x.
include("/lib/conf.py")
include("/lib/events.py")
include("/lib/svcapi.py")

OPS = {
    "get": {"cap": None, "desc": "valor de una clave (key) o None"},
    "list": {"cap": None, "desc": "claves que empiezan por prefix, con su valor"},
    "set": {"cap": "config", "desc": "cambia key a value (sin config, solo sys.idioma y acc.*)"},
    "unset": {"cap": "config", "desc": "devuelve key a su valor por defecto"},
}


def publish(bus, key, value, pid):
    if bus[0] is None:
        try:
            bus[0] = ev_connect()
            set_nonblock(bus[0])
        except OSError:
            bus[0] = None
            return
    try:
        ev_publish(bus[0], "sys.config.changed", {"key": key, "value": value, "by": pid})
    except OSError:
        close(bus[0])
        bus[0] = None


USER_KEYS = ("sys.idioma", "acc.")


def may_set(key, caps):
    return "config" in caps or any(key == k or (k.endswith(".") and key.startswith(k)) for k in USER_KEYS)


def handle(msg, state, bus, pid, caps=()):
    if type(msg) is not dict:
        return {"error": tr("petición no válida")}
    op = msg.get("op")
    vals, user = state
    if op == "get":
        return {"value": vals.get(msg.get("key"))}
    if op == "list":
        pre = msg.get("prefix") or ""
        if type(pre) is not str:
            return {"error": tr("prefijo no válido"), "_code": E_VALUE}
        return {"values": dict((k, v) for k, v in vals.items() if k.startswith(pre))}
    if op in ("set", "unset"):
        key = msg.get("key")
        if not conf_valid_key(key):
            return {"error": tr("clave no válida"), "_code": E_VALUE}
        if not may_set(key, caps):
            return {"error": tr("cambiar %s necesita la capacidad config (usa: elevar conf ...)") % key,
                    "_code": E_PERM}
        if op == "set":
            value = msg.get("value")
            if not conf_valid_value(value):
                return {"error": tr("valor no válido"), "_code": E_VALUE}
            user[key] = value
        else:
            user.pop(key, None)
        conf_write(user)
        state[0], state[1] = conf_load()
        publish(bus, key, state[0].get(key), pid)
        return {}
    return {"error": tr("operación desconocida"), "_code": E_OP}


def respond(msg, state, bus, pid, caps):
    if svc_is_v(msg):
        return svc_v1(msg, "config", OPS, lambda m: handle(m, state, bus, pid, caps))
    return svc_legacy(handle(msg, state, bus, pid, caps))


def main(argv):
    try:
        if conf_recover():
            print(tr("confd: se terminó de guardar una configuración que un corte dejó a medias"))
    except OSError as e:
        print(tr("confd: no se pudo recuperar la configuración a medias: %s") % e)
    lst = chan_listen("config")
    state = list(conf_load())
    bus = [None]
    conns = {}
    while True:
        r, _ = poll([lst] + list(conns))
        if lst in r:
            try:
                fd, pid = chan_accept(lst)
                got = svc_admit(fd, [c[2] for c in conns.values()])     # 4.0.0: B1
                if got is not None:
                    conns[fd] = (pid, got[0], got[1])
            except OSError:
                pass
        for fd in r:
            if fd not in conns:
                continue
            try:
                msg = chan_recv(fd)
            except (EOFError, OSError):
                close(fd)
                del conns[fd]
                continue
            try:
                rep = respond(msg, state, bus, conns[fd][0], conns[fd][1])
            except Exception as e:                       # ninguna petición tira confd
                klog("confd: error atendiendo una petición: %s: %s" % (type(e).__name__, e))
                rep = svc_err(E_INTERNAL, tr("petición no válida")) if svc_is_v(msg) else {"error": tr("petición no válida")}
            try:
                chan_send(fd, rep)
            except OSError:
                close(fd)                                # no lee sus respuestas (B1)
                del conns[fd]
