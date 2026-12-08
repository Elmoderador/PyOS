# cortafuegos — reglas del cortafuegos de PyOS 4.0 (las aplica netd; las valida el kernel).
#   cortafuegos                         reglas, políticas por defecto y contadores
#   cortafuegos añadir <regla>          p. ej.: entrada bloquear tcp puerto=22
#                                               salida bloquear udp uid=1000 hacia=8.8.8.8/32
#   cortafuegos borrar <n>              quita la regla número n
#   cortafuegos defecto entrada|salida permitir|bloquear
#   cortafuegos vaciar                  sin reglas y todo permitido (como la 3.x)
#   cortafuegos diagnostico             interfaz, puerta de enlace y DNS
# Cambiar algo necesita net.admin: `elevar cortafuegos añadir ...`.
include("/lib/chan.py")
include("/lib/svcapi.py")
include("/lib/fwrules.py")


def show():
    r = svc_call("net", "reglas")
    print(tr("Por defecto: entrada %s, salida %s") % (
        tr("permitir") if r["default_in"] == "allow" else tr("bloquear"),
        tr("permitir") if r["default_out"] == "allow" else tr("bloquear")))
    if not r["rules"]:
        print(tr("(sin reglas)"))
    for i, rule in enumerate(r["rules"]):
        print("%3d  %-48s %s" % (i + 1, fw_describe(rule), tr("%d coincidencias") % rule["hits"]))
    c = r["counts"]
    print(tr("Bloqueados: %d de entrada, %d de salida") % (c["in_deny"], c["out_deny"]))
    return 0


def current():
    r = svc_call("net", "reglas")
    rules = [dict((k, v) for k, v in x.items() if k != "hits") for x in r["rules"]]
    return rules, r["default_in"], r["default_out"]


def apply(rules, din, dout):
    rep = svc_call("net", "aplicar", {"rules": rules, "default_in": din, "default_out": dout})
    print(tr("cortafuegos: %d reglas aplicadas%s") % (rep["rules"], "" if rep["saved"] else
                                                       tr(" (no se pudieron guardar: se pierden al reiniciar)")))
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "ver"
    try:
        if cmd == "ver":
            return show()
        if cmd == "diagnostico":
            for c in svc_call("net", "diagnostico")["checks"]:
                print("%-10s %s  %s" % (c["check"], "OK " if c["ok"] else tr("MAL"), c["detail"]))
            return 0
        rules, din, dout = current()
        if cmd in ("añadir", "anadir") and len(argv) > 3:
            rules.append(fw_parse_rule(argv[2:]))
        elif cmd == "borrar" and len(argv) == 3 and argv[2].isdigit() and 0 < int(argv[2]) <= len(rules):
            del rules[int(argv[2]) - 1]
        elif cmd == "defecto" and len(argv) == 4 and argv[2] in FW_DIRS and argv[3] in FW_ACTS:
            if FW_DIRS[argv[2]] == "in":
                din = FW_ACTS[argv[3]]
            else:
                dout = FW_ACTS[argv[3]]
        elif cmd == "vaciar":
            rules, din, dout = [], "allow", "allow"
        else:
            print(tr("uso: cortafuegos [ver | añadir <regla> | borrar <n> | defecto entrada|salida "
                     "permitir|bloquear | vaciar | diagnostico]"))
            return 2
        return apply(rules, din, dout)
    except SvcError as e:
        print(tr("cortafuegos: %s") % e.msg)
        return 1
    except ValueError as e:
        print(tr("cortafuegos: %s") % e)
        return 2
