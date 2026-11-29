# monitor — Monitor del sistema (G2): CPU, memoria, procesos, almacenamiento y servicios.
#   monitor             pantalla completa, se refresca cada segundo (q sale, ↑↓ elige, k mata)
#   monitor --una-vez   una instantánea en texto (lo que se ve, sin interacción)
include("/lib/chan.py")
include("/lib/sysmon.py")


def once():
    a = snapshot()
    sleep_ms(300)
    for l in render(snapshot(a)):
        print(l)
    return 0


def live():
    cols, rows = ttyctl("size")
    ttyctl("raw", "nosig")
    sel = 0
    prev = snapshot()
    msg = ""
    try:
        while True:
            snap = snapshot(prev)
            prev = snap
            lines = render(snap, cols)
            head = [l for l in lines if not l[:5].strip().isdigit()]
            procs = snap["procs"]
            sel = max(0, min(sel, len(procs) - 1))
            out = [tr("\x1b[1;1H\x1b[7m PyOS Monitor   q sale · flechas eligen · k mata \x1b[K\x1b[0m")]
            for l in head:
                out.append("\x1b[K" + l)
            body = [l for l in lines if l[:5].strip().isdigit()]
            for i, l in enumerate(body[:max(1, rows - len(head) - 3)]):
                out.append(("\x1b[7m%s\x1b[0m" % l if i == sel else l) + "\x1b[K")
            out.append("\x1b[K" + msg)
            write(STDOUT, "\r\n".join(out) + "\x1b[J")
            t0 = uptime_ms()
            while uptime_ms() - t0 < 1000:
                k = ttyctl("read", 16)
                if not k:
                    sleep_ms(50)
                    continue
                if k in (b"q", b"Q", b"\x03"):
                    return 0
                if k == b"\x1b[A":
                    sel -= 1
                elif k == b"\x1b[B":
                    sel += 1
                elif k in (b"k", b"K") and procs:
                    pid = procs[sel]["pid"]
                    try:
                        kill(pid, SIGTERM)
                        msg = tr("SIGTERM enviado a %d") % pid
                    except OSError as e:
                        msg = tr("kill %d: %s") % (pid, e)
                break
    finally:
        ttyctl("raw", False)
        write(STDOUT, "\r\n")


def main(argv):
    if len(argv) > 1 and argv[1] in ("--una-vez", "-1"):
        return once()
    if len(argv) > 1:
        print(tr("uso: monitor [--una-vez]"))
        return 0 if argv[1] in ("-h", "--help", "help") else 2
    return live()
