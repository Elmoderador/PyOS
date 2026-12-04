# chgrp GRUPO FICHERO... — pasa ficheros tuyos a uno de tus grupos (3.0).
#   GRUPO: nombre de /etc/pyos/groups, el nombre de una cuenta (su grupo propio) o un número.
include("/lib/auth.py")


def resolve(name):
    if name.isdigit():
        return int(name)
    g = groups_load().get(name)
    if g is not None:
        return g["gid"]
    r = auth_ask({"op": "users"})
    for u in r.get("users") or []:
        if u["nombre"] == name:
            return u["uid"]
    return None


def main(argv):
    if len(argv) < 3:
        print(tr("uso: chgrp GRUPO FICHERO..."))
        return 2
    gid = resolve(argv[1])
    if gid is None:
        print(tr("chgrp: no existe el grupo %s") % argv[1])
        return 1
    rc = 0
    for path in argv[2:]:
        try:
            chgrp(path, gid)
        except OSError as e:
            print("chgrp: %s: %s" % (path, e))
            rc = 1
    return rc
