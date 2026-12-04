# elevar — ejecuta una orden con permisos de administrador (PyOS 3.0, D20).
#   elevar [-c cap,cap] orden [args...]
# authd pide la contraseña de un administrador en una pantalla de confianza (solo authd lee el
# teclado mientras tanto) y lanza la orden con tu usuario y las capacidades aprobadas. La orden
# no es interactiva: no lee del teclado y su salida aparece al terminar.
# Sin -c se piden las capacidades de administración habituales (las que se pueden conceder).
include("/lib/caps.py")
include("/lib/auth.py")


def resolve(name):
    if "/" in name:
        return name if name.startswith("/") else getcwd().rstrip("/") + "/" + name
    for d in ("/bin/", "/sbin/", "/usr/local/bin/"):
        if exists(d + name + ".py"):
            return d + name + ".py"
    return None


def main(argv):
    args = argv[1:]
    caps = list(ELEVATABLE)
    if len(args) >= 2 and args[0] == "-c":
        caps = [c for c in args[1].split(",") if c]
        args = args[2:]
    if not args or args[0] in ("-h", "--help"):
        print(tr("uso: elevar [-c cap,cap] orden [args...]"))
        print(tr("capacidades que se pueden pedir: %s") % ", ".join(ELEVATABLE))
        return 2
    path = resolve(args[0])
    if path is None:
        print(tr("elevar: no existe la orden %s") % args[0])
        return 127
    r = elevate(path, [path] + args[1:], caps, " ".join(args)[:80])
    if "error" in r:
        print(tr("elevar: %s") % r["error"])
        return 1
    out = r.get("output", "")
    if out:
        print(out, end="" if out.endswith("\n") else "\n")
    st = r.get("status")
    return st if type(st) is int else 0
