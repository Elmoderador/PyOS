# /bin/renice N pid ... — cambia la prioridad (nice 0..19; 19 = la que menos) de procesos que ya
# están en marcha (5.0.0). Sin la capacidad sys.nice solo se puede BAJAR la prioridad de un hijo
# propio; para subirla o tocar otros procesos: elevar -c sys.nice renice N pid.
include("/lib/jobs.py")


def main(argv):
    args = argv[1:]
    if len(args) < 2 or not args[0].isdigit() or not all(a.isdigit() for a in args[1:]):
        print(tr("uso: renice 0..19 pid [pid...]"))
        return 2
    n = int(args[0])
    if n > 19:
        print(tr("renice: la prioridad va de 0 (más) a 19 (menos)"))
        return 2
    rc = 0
    for a in args[1:]:
        try:
            setpriority(int(a), n)
            print(tr("renice: pid %s -> %d") % (a, n))
        except OSError as e:
            eprint(tr("renice: pid %s: %s") % (a, e))
            rc = 1
    return rc
