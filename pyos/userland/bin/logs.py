# logs — log del kernel con filtros.   logs [-n N] [-l nivel] [-s subsistema] [-f]
#   -l nivel     solo ese nivel o más grave (debug < info < warn < err)
#   -s sub       solo ese subsistema (mm, net, sched, memoria, user:<programa>...)
#   -n N         las N últimas (por defecto todas las que guarda el kernel)
#   -f           sigue mostrando las nuevas (Ctrl+C para salir)
include("/lib/log.py")

LEVELS = ["debug", "info", "warn", "err"]


def main(argv):
    n, level, sub, follow = None, "debug", None, False
    args = argv[1:]
    try:
        while args:
            a = args.pop(0)
            if a == "-f":
                follow = True
            elif a in ("-n", "-l", "-s") and args:
                v = args.pop(0)
                if a == "-n":
                    n = int(v)
                elif a == "-l":
                    if v not in LEVELS:
                        raise ValueError(v)
                    level = v
                else:
                    sub = v
            else:
                raise ValueError(a)
    except ValueError:
        print(tr("uso: logs [-n N] [-l debug|info|warn|err] [-s subsistema] [-f]"))
        return 2
    minlev = LEVELS.index(level)
    since, shown = 0, []
    while True:
        recs, last, lost = klog_read(since, 1024)
        if lost and since:
            print(tr("logs: %d líneas perdidas") % lost)
        new = [r for r in recs if LEVELS.index(r["level"]) >= minlev and (sub is None or r["sub"] == sub)]
        if not follow:
            shown.extend(new)
            if len(recs) == 1024:
                since = last
                continue
            for r in (shown[-n:] if n else shown):
                print("%s %-5s %-10s %s" % (klog_format(r)[:12], r["level"], r["sub"], r["msg"]))
            return 0
        for r in new:
            print("%s %-5s %-10s %s" % (klog_format(r)[:12], r["level"], r["sub"], r["msg"]))
        since = last
        sleep_ms(500)
