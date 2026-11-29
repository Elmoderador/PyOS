# conf — configuración del sistema.   conf get <clave> | conf set <clave> <valor> | conf list [prefijo]
include("/lib/conf.py")


def main(argv):
    if len(argv) >= 3 and argv[1] == "get":
        v = conf_get(argv[2])
        if v is None:
            print(tr("conf: %s no está definida") % argv[2])
            return 1
        print(v)
        return 0
    if len(argv) >= 4 and argv[1] == "set":
        try:
            conf_set(argv[2], " ".join(argv[3:]))
        except ValueError as e:
            print(tr("conf: %s") % e)
            return 1
        return 0
    if len(argv) in (2, 3) and argv[1] == "list":
        pre = argv[2] if len(argv) == 3 else ""
        rep = _conf_ask({"op": "list", "prefix": pre})
        vals = rep["values"] if rep is not None else conf_load()[0]
        for k in sorted(vals):
            if k.startswith(pre):
                print("%s = %s" % (k, vals[k]))
        return 0
    print(tr("uso: conf get <clave> | conf set <clave> <valor> | conf list [prefijo]"))
    return 2
