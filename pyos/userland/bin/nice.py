# nice — ejecuta una orden con menos prioridad.   nice [-n N] orden [args...]   (N de 0 a 19; 10 por defecto)
include("/lib/jobs.py")


def main(argv):
    args = argv[1:]
    n = 10
    if len(args) >= 2 and args[0] == "-n":
        if not args[1].isdigit():
            print(tr("uso: nice [-n 0..19] orden [args...]"))
            return 2
        n = int(args[1])
        args = args[2:]
    if not args:
        print(getpriority())
        return 0
    try:
        setpriority(0, max(getpriority(), min(19, n)))
    except OSError as e:
        print(tr("nice: %s") % e)
        return 1
    path = args[0]
    if "/" not in path:
        for d in ("/bin/", "/sbin/", "/usr/local/bin/"):
            if exists(d + path + ".py"):
                path = d + path + ".py"
                break
    try:
        exec(path, args)
    except OSError as e:
        print(tr("nice: %s: %s") % (args[0], e))
        return 127
