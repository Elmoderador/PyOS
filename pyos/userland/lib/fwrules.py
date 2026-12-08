# /lib/fwrules.py — reglas del cortafuegos en texto (4.0.0, PyNet). include("/lib/fwrules.py")
# Formato de /etc/pyos/firewall.rules (lo escribe netd) y de la orden `cortafuegos`:
#   defecto entrada permitir|bloquear
#   defecto salida permitir|bloquear
#   <in|out> <allow|deny> <tcp|udp|icmp|any> [port=N] [uid=N] [remote=a.b.c.d/n]
# El kernel valida cada regla otra vez (fw_set): este fichero solo traduce.

FW_DIRS = {"entrada": "in", "salida": "out", "in": "in", "out": "out"}
FW_ACTS = {"permitir": "allow", "bloquear": "deny", "allow": "allow", "deny": "deny"}


def fw_parse_rule(words):
    if len(words) < 3 or words[0] not in FW_DIRS or words[1] not in FW_ACTS:
        raise ValueError(tr("regla no válida: %s") % " ".join(words))
    r = {"dir": FW_DIRS[words[0]], "action": FW_ACTS[words[1]], "proto": words[2]}
    for w in words[3:]:
        k, sep, v = w.partition("=")
        if not sep or k not in ("port", "uid", "remote", "puerto", "desde", "hacia"):
            raise ValueError(tr("opción no válida: %s") % w)
        k = {"puerto": "port", "desde": "remote", "hacia": "remote"}.get(k, k)
        if k in ("port", "uid"):
            if not v.isdigit():
                raise ValueError(tr("%s tiene que ser un número") % k)
            v = int(v)
        r[k] = v
    return r


def fw_parse(text):
    """(reglas, defecto de entrada, defecto de salida)."""
    rules, d = [], {"in": "allow", "out": "allow"}
    for n, line in enumerate(text.splitlines()):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        if words[0] == "defecto":
            if len(words) != 3 or words[1] not in FW_DIRS or words[2] not in FW_ACTS:
                raise ValueError(tr("línea %d: %s") % (n + 1, line))
            d[FW_DIRS[words[1]]] = FW_ACTS[words[2]]
            continue
        rules.append(fw_parse_rule(words))
    return rules, d["in"], d["out"]


def fw_rule_text(r):
    out = [r["dir"], r["action"], r.get("proto") or "any"]
    for k in ("port", "uid", "remote"):
        if r.get(k) is not None:
            out.append("%s=%s" % (k, r[k]))
    return " ".join(out)


def fw_format(rules, din, dout):
    lines = ["# Cortafuegos de PyOS (4.0). Lo escribe netd: cámbialo con `elevar cortafuegos ...`.",
             "defecto entrada %s" % ("permitir" if din == "allow" else "bloquear"),
             "defecto salida %s" % ("permitir" if dout == "allow" else "bloquear")]
    return "\n".join(lines + [fw_rule_text(r) for r in rules]) + "\n"


def fw_describe(r):
    """Una regla en palabras."""
    act = tr("permitir") if r["action"] == "allow" else tr("bloquear")
    where = tr("entrada") if r["dir"] == "in" else tr("salida")
    s = "%s %s %s" % (act, where, r.get("proto") or "any")
    if r.get("port") is not None:
        s += tr(" puerto %d") % r["port"]
    if r.get("uid") is not None:
        s += tr(" del uid %d") % r["uid"]
    if r.get("remote"):
        s += (tr(" desde %s") if r["dir"] == "in" else tr(" hacia %s")) % r["remote"]
    return s
