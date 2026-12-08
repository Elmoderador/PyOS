# /lib/svcapi.py — contratos versionados de los servicios de PyOS (4.0.0).  include("/lib/svcapi.py")
#
# Formato de la versión 1 (docs/API_SERVICIOS.md):
#   petición   {"v": 1, "op": "<operación>", ...argumentos}
#   respuesta  {"v": 1, "ok": True, ...resultado}
#              {"v": 1, "ok": False, "error": {"code": "<código>", "msg": "<texto>"[, ...]}}
# Un mensaje SIN "v" es del formato de la 3.x y el servicio lo atiende exactamente como antes
# (compatibilidad). Un "v" que no sea un entero soportado se rechaza con el código "version" y la
# lista de versiones que el servicio entiende ("supported").
#
# Toda operación de un contrato está en su tabla OPS; además, todos los servicios con contrato
# responden a "contrato": nombre del servicio, versiones y operaciones (con la capacidad que
# piden, informativa: los permisos los sigue comprobando el servicio con la identidad que sella el
# kernel, no este módulo).
#
# Lado servidor:
#   rep = svc_v1(msg, "config", OPS, lambda m: handle(m, ...))
#       msg: el mensaje recibido (con "v"); el último argumento atiende la operación con el
#       formato de siempre (el mensaje sin "v") y devuelve el dict de la 3.x. Si ese dict trae
#       "error", la respuesta v1 es un error con el código de "_code" (o "fallo" si no lo trae).
#   svc_legacy(rep) quita las claves internas ("_code") antes de responder a un cliente 3.x.
# Lado cliente:
#   r = svc_call("config", "get", {"key": "sys.idioma"})       -> dict del resultado
#   (lanza SvcError, con .code, .msg y .rep, si el servicio responde un error, y OSError si no hay
#   canal)

SVC_VERSION = 1
SVC_VERSIONS = [1]
SVC_MAX_OP = 32

# Códigos de error (datos del protocolo: no se traducen; el texto de "msg" sí).
E_REQUEST = "peticion"      # el mensaje no es un dict o le falta "op"
E_VERSION = "version"       # versión que el servicio no entiende
E_OP = "op"                 # operación desconocida
E_PERM = "permiso"          # la identidad del que pide no tiene permiso
E_VALUE = "valor"           # argumento no válido
E_BUSY = "ocupado"          # el servicio está haciendo otra cosa; reintentar más tarde
E_FAIL = "fallo"            # la operación se intentó y no salió
E_INTERNAL = "interno"      # fallo del propio servicio
SVC_CODES = [E_REQUEST, E_VERSION, E_OP, E_PERM, E_VALUE, E_BUSY, E_FAIL, E_INTERNAL]


class SvcError(Exception):
    """Error de un servicio: e.code (código del contrato), e.msg (texto), e.rep (respuesta)."""
    pass


def svc_error(code, msg, rep=None):
    # Sin __init__ propio: la PVM no deja llamar a Exception.__init__ desde código de usuario.
    e = SvcError(msg)
    e.code = code
    e.msg = msg
    e.rep = rep
    return e


def svc_ok(result=None):
    rep = {"v": SVC_VERSION, "ok": True}
    if result:
        for k, val in result.items():
            if k not in ("v", "ok", "error") and not (type(k) is str and k.startswith("_")):
                rep[k] = val
    return rep


def svc_err(code, msg, extra=None):
    e = {"code": code if code in SVC_CODES else E_FAIL, "msg": msg}
    if extra:
        for k, val in extra.items():
            if k not in ("code", "msg"):
                e[k] = val
    return {"v": SVC_VERSION, "ok": False, "error": e}


def svc_is_v(msg):
    return type(msg) is dict and "v" in msg


def svc_legacy(rep):
    """Respuesta para un cliente 3.x: sin las claves internas (las que empiezan por "_")."""
    if type(rep) is not dict:
        return rep
    return dict((k, val) for k, val in rep.items() if not (type(k) is str and k.startswith("_")))


def svc_from_legacy(rep):
    """Respuesta de un manejador de la 3.x -> respuesta v1."""
    if type(rep) is not dict:
        return svc_err(E_INTERNAL, tr("respuesta interna no válida"))
    if "error" in rep:
        return svc_err(rep.get("_code") or E_FAIL, str(rep["error"]))
    return svc_ok(rep)


def svc_check(msg, ops):
    """None si el mensaje v1 es aceptable; si no, la respuesta de error."""
    if type(msg) is not dict:
        return svc_err(E_REQUEST, tr("el mensaje debe ser un dict"))
    v = msg.get("v")
    if type(v) is not int or type(v) is bool:
        return svc_err(E_REQUEST, tr("versión no válida: debe ser un número entero"))
    if v not in SVC_VERSIONS:
        return svc_err(E_VERSION, tr("versión %d no soportada") % v, {"supported": list(SVC_VERSIONS)})
    op = msg.get("op")
    if type(op) is not str or not 0 < len(op) <= SVC_MAX_OP:
        return svc_err(E_REQUEST, tr("falta la operación"))
    if op != "contrato" and op not in ops:
        return svc_err(E_OP, tr("operación desconocida: %s") % op)
    return None


def svc_contract(service, ops):
    lst = []
    for name in sorted(ops):
        d = ops[name]
        lst.append({"op": name, "cap": d.get("cap"), "desc": d.get("desc", "")})
    return svc_ok({"service": service, "versions": list(SVC_VERSIONS), "ops": lst})


def svc_v1(msg, service, ops, legacy_handle):
    """Atiende un mensaje v1 con el manejador de la 3.x (ver la cabecera)."""
    bad = svc_check(msg, ops)
    if bad is not None:
        return bad
    if msg["op"] == "contrato":
        return svc_contract(service, ops)
    m = dict((k, val) for k, val in msg.items() if k != "v")
    try:
        rep = legacy_handle(m)
    except OSError as e:
        return svc_err(E_FAIL, str(e))
    return svc_from_legacy(rep)


def svc_call(channel, op, args=None, connect=None):
    """Una petición v1 a un servicio. Devuelve el resultado (sin "v" ni "ok")."""
    msg = {"v": SVC_VERSION, "op": op}
    if args:
        for k, val in args.items():
            if k not in ("v", "op"):
                msg[k] = val
    fd = (connect or chan_connect)(channel)
    try:
        chan_send(fd, msg)
        rep = chan_recv(fd)
    finally:
        close(fd)
    if type(rep) is not dict or rep.get("v") != SVC_VERSION:
        raise svc_error(E_INTERNAL, tr("respuesta sin contrato de %s") % channel, rep)
    if not rep.get("ok"):
        e = rep.get("error") if type(rep.get("error")) is dict else {}
        raise svc_error(e.get("code", E_FAIL), e.get("msg", ""), rep)
    return dict((k, val) for k, val in rep.items() if k not in ("v", "ok"))


# 4.0.0 (auditoría, B1): todos los servicios con canal aceptan así a sus clientes. Antes, un
# cliente que no leía sus respuestas bloqueaba el servicio entero (svcd lo mataba por el latido
# y el ataque se podía repetir sin fin) y muchas conexiones abiertas le agotaban los descriptores.
SVC_MAX_CONNS = 24                   # conexiones de clientes a la vez (hay 64 descriptores)
SVC_UID_CONNS = 4                    # de ellas, de un mismo uid de persona
SVC_USER_UID_MIN = 1000


def svc_admit(fd, uids, max_conns=None, uid_conns=None):
    """Después de chan_accept: deja fd no bloqueante y comprueba los límites. `uids`: los uid de
    las conexiones ya abiertas. Devuelve (capacidades, uid) o None si la ha cerrado."""
    try:
        info = chan_info(fd)
        set_nonblock(fd)
    except OSError:
        close(fd)
        return None
    uid = info.get("peer_uid")
    if len(uids) >= (max_conns or SVC_MAX_CONNS) or (
            type(uid) is int and uid >= SVC_USER_UID_MIN and uids.count(uid) >= (uid_conns or SVC_UID_CONNS)):
        close(fd)
        return None
    return info.get("peer_caps") or [], uid
