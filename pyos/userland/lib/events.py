# /lib/events.py — cliente del bus de eventos (eventd).  Uso:  include("/lib/events.py")
#   bus = ev_connect()                      conecta con eventd (OSError si no está en marcha)
#   ev_publish(bus, "sys.algo", {"x": 1})
#   ev_subscribe(bus, ["uc.", "sys."])      prefijos de tema; "" = todos
#   ev = ev_next(bus, timeout_ms=None)      {"topic", "data", "from", "seq"} o None si vence

include("/lib/chan.py")


def ev_connect():
    return chan_connect("events")


def ev_publish(bus, topic, data=None):
    chan_send(bus, {"op": "pub", "topic": topic, "data": data})


def ev_subscribe(bus, prefixes):
    chan_send(bus, {"op": "sub", "topics": list(prefixes)})


def ev_next(bus, timeout_ms=None):
    r, _ = poll([bus], [], timeout_ms)
    if not r:
        return None
    msg = chan_recv(bus)
    if msg.get("op") == "error":
        raise ValueError("eventd: " + str(msg.get("error")))
    return msg


def ev_publish_wait(bus, topic, data=None, timeout_ms=3000):
    """Publica y espera a que eventd lo haya procesado (para procesos que van a terminar en
    seguida: eventd lee los permisos del emisor con cap_get, que necesita el proceso vivo).
    Devuelve None, o el motivo si eventd lo rechazó."""
    ev_publish(bus, topic, data)
    chan_send(bus, {"op": "history", "n": 1})
    while True:
        r, _ = poll([bus], [], timeout_ms)
        if not r:
            return tr("eventd no responde")
        msg = chan_recv(bus)
        if msg.get("op") == "error":
            return str(msg.get("error"))
        if msg.get("op") == "history":
            return None
