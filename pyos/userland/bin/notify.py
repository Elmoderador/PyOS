# notify — avisos del sistema (G6).
#   notify "texto"      publica un aviso (tema notify.user): LOOK lo muestra y queda en el historial
#   notify --historial  los últimos avisos (notify., uc., servicios caídos), también de antes
#                       de reiniciar (/var/lib/notify/history)
include("/lib/events.py")


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help", "help"):
        print(tr('uso: notify "texto" | notify --historial'))
        return 0 if len(argv) > 1 else 2
    try:
        bus = ev_connect()
    except OSError:
        print(tr("notify: eventd no está en marcha"))
        return 1
    try:
        if argv[1] == "--historial":
            chan_send(bus, {"op": "history", "n": 50})
            rep = chan_recv(bus)
            for l in rep.get("lines", []):
                seq, t, topic, text = (l.split(" ", 3) + ["", "", "", ""])[:4]
                print("%5s %-22s %s" % (seq, topic, text))
            if not rep.get("lines"):
                print(tr("(sin avisos)"))
            return 0
        ev_publish(bus, "notify.user", {"text": " ".join(argv[1:])})
        sleep_ms(50)
        r, _ = poll([bus], [], 0)
        if r:
            print(tr("notify: %s") % chan_recv(bus).get("error"))
            return 1
        return 0
    finally:
        close(bus)
