# /sbin/eventd — bus de eventos de PyOS 2.0 sobre el canal "events".
#
# Protocolo (mensajes de datos planos):
#   cliente -> eventd   {"op": "pub", "topic": "uc.update.available", "data": ...}
#                       {"op": "sub", "topics": ["uc.", "sys.service."]}   (prefijos; "" = todo)
#   eventd -> cliente   {"topic": ..., "data": ..., "from": pid del que publicó, "seq": n}
#                       {"op": "error", "error": "..."}  si un mensaje no es válido
#
# Nunca se bloquea por un suscriptor lento: si su cola está llena, el evento se descarta para
# ese suscriptor y se cuenta (/var/run/eventd.stats).
#
# Quién publica qué (D2): "uc." solo procesos con update.stage (ucd, uc-lite); "sys." solo init
# y los servicios del sistema (los que tienen un canal reservado); el resto (notify., app.)
# cualquiera; "from" dice quién fue.
# Avisos (G6): los temas notify., uc. y sys.service.failed se guardan en
# /var/lib/notify/history (los últimos 200) y {"op": "history", "n": N} los devuelve.
include("/lib/chan.py")
include("/lib/caps.py")

HISTORY = "/var/lib/notify/history"
HISTORY_KEEP = 200
KEPT = ("notify.", "uc.", "sys.service.failed")

TOPIC_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789_."
TOPIC_MAX = 64
SUBS_MAX = 16
STATS = "/var/run/eventd.stats"


def valid_topic(t, prefix=False):
    if type(t) is not str or len(t) > TOPIC_MAX or (not t and not prefix):
        return False
    for c in t:
        if c not in TOPIC_CHARS:
            return False
    return True


class Client:
    def __init__(self, fd, pid):
        self.fd = fd
        self.pid = pid
        self.subs = []
        try:
            self.caps = chan_info(fd).get("peer_caps") or []   # 3.0: sellado al conectar
        except OSError:
            self.caps = []


def may_publish(c, topic):
    if topic.startswith("uc."):
        return "update.stage" in c.caps
    if topic.startswith("sys."):            # init y los servicios del sistema (svcd, confd...)
        return c.pid == 1 or any(x.startswith("ipc.register:") and x != "ipc.register:*"
                                 for x in c.caps)
    return True


def text_of(topic, data):
    d = data if type(data) is dict else {}
    if topic.startswith("notify."):
        return str(d.get("text", data))[:200]
    if topic == "uc.reboot.required":
        return tr("PyOS %s preparado: reinicia para usarlo") % d.get("version", "?")
    if topic == "uc.update.available":
        # 3.0: una corrección de seguridad (S, también dentro de U+S o P+S) nunca queda oculta
        sec = " " + tr("(trae arreglos de seguridad)") if "S" in str(d.get("tipo") or "").split("+") else ""
        return tr("PyOS %s disponible%s") % (d.get("version", "?"), {
            "descargada": tr(" y descargada: instálala con 'uc instalar'"),
            "confirmar": tr(": es una versión mayor, instálala con 'uc instalar'")}.get(d.get("estado"), "")) + sec
    if topic == "uc.update.failed" and "detail" in d:
        return tr("actualización rechazada: %s") % str(d["detail"])[:160]
    if topic == "uc.update.failed":
        return tr("la actualización no se confirmó y se volvió a la versión anterior")
    if topic == "sys.service.failed":
        return tr("el servicio %s %s") % (d.get("name", "?"), d.get("why", tr("ha fallado")))
    return str(data)[:200]


def keep(ev, mem):
    if not ev["topic"].startswith(KEPT):
        return
    line = "%d %d %s %s" % (ev["seq"], time(), ev["topic"],
                            text_of(ev["topic"], ev["data"]).replace("\n", " "))
    mem.append(line)
    del mem[:-HISTORY_KEEP]
    try:
        if not exists("/var/lib/notify"):
            mkdir("/var/lib/notify")
        if len(mem) == HISTORY_KEEP:
            write_file(HISTORY, "\n".join(mem) + "\n")
        else:
            write_file(HISTORY, line + "\n", append=True)
    except OSError:
        pass


def deliver(clients, ev, stats):
    for c in clients.values():
        for pre in c.subs:
            if ev["topic"].startswith(pre):
                try:
                    chan_send(c.fd, ev)
                    stats["delivered"] += 1
                except OSError:
                    stats["dropped"] += 1     # cola llena (EAGAIN) o cliente que se va (EPIPE)
                break


def handle(c, msg, clients, stats):
    if type(msg) is not dict:
        return tr("el mensaje debe ser un dict")
    op = msg.get("op")
    if op == "pub":
        topic = msg.get("topic")
        if not valid_topic(topic):
            return tr("tema no válido")
        if not may_publish(c, topic):
            return tr("sin permiso para publicar en %s") % topic
        stats["seq"] += 1
        stats["published"] += 1
        ev = {"topic": topic, "data": msg.get("data"), "from": c.pid, "seq": stats["seq"]}
        keep(ev, stats["mem"])
        deliver(clients, ev, stats)
        return None
    if op == "history":
        n = msg.get("n", 50)
        n = n if type(n) is int and 0 < n <= HISTORY_KEEP else 50
        try:
            chan_send(c.fd, {"op": "history", "lines": stats["mem"][-n:]})
        except OSError:
            pass
        return None
    if op == "sub":
        topics = msg.get("topics")
        if type(topics) is not list or len(topics) > SUBS_MAX:
            return tr("topics debe ser una lista de hasta %d prefijos") % SUBS_MAX
        for t in topics:
            if not valid_topic(t, prefix=True):
                return tr("prefijo no válido")
        c.subs = list(topics)
        return None
    return tr("operación desconocida")


def save_stats(clients, stats):
    try:
        write_file(STATS, "clients %d\npublished %d\ndelivered %d\ndropped %d\n" % (
            len(clients), stats["published"], stats["delivered"], stats["dropped"]))
    except OSError:
        pass


def main(argv):
    lst = chan_listen("events")
    set_nonblock(lst)
    clients = {}
    stats = {"seq": 0, "published": 0, "delivered": 0, "dropped": 0, "mem": []}
    try:
        stats["mem"] = read_file(HISTORY).decode("utf-8", "replace").splitlines()[-HISTORY_KEEP:]
        stats["seq"] = max([int(l.split(" ", 1)[0]) for l in stats["mem"] if l[:1].isdigit()] or [0])
    except OSError:
        pass
    print(tr("eventd: escuchando en el canal 'events' (pid %d)") % getpid())
    save_stats(clients, stats)
    while True:
        r, _ = poll([lst] + list(clients))
        if lst in r:
            while True:
                try:
                    fd, pid = chan_accept(lst)
                except OSError:
                    break
                set_nonblock(fd)
                clients[fd] = Client(fd, pid)
        for fd in r:
            c = clients.get(fd)
            if c is None:
                continue
            while True:
                try:
                    msg = chan_recv(fd)
                except EOFError:
                    close(fd)
                    del clients[fd]
                    break
                except OSError:
                    break                     # EAGAIN: no hay más por ahora
                err = handle(c, msg, clients, stats)
                if err is not None:
                    try:
                        chan_send(fd, {"op": "error", "error": err})
                    except OSError:
                        pass
        save_stats(clients, stats)
