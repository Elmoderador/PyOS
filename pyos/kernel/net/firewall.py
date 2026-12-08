"""Cortafuegos de PyNet (4.0.0, fase 6): reglas de entrada y de salida en la pila IPv4.

Una regla: {"dir": "in"|"out", "action": "allow"|"deny", "proto": "tcp"|"udp"|"icmp"|"any",
"port": puerto o None, "uid": uid o None, "remote": "a.b.c.d/n" o None}.
  - port: en la entrada, el puerto local de destino; en la salida, el puerto remoto.
  - uid: solo en la salida (dueño del socket o del ping). En la entrada, el kernel no sabe aún
    qué proceso recibirá el paquete, así que una regla de entrada con uid no coincide nunca
    (se rechaza al cargarla).
Gana la primera regla que coincide; si ninguna coincide, la política por defecto de esa
dirección («allow» al arrancar: el mismo comportamiento que la 3.x). El tráfico de loopback
(127.0.0.0/8 y la propia IP hacia sí misma) no se filtra: los servicios locales no dependen de
la red. Un paquete de entrada denegado se descarta en silencio (sin RST ni ICMP); una salida
denegada devuelve EACCES al programa. Cada regla cuenta sus coincidencias.
"""
import struct

FW_MAX_RULES = 128
DIRS = ("in", "out")
ACTIONS = ("allow", "deny")
PROTOS = ("tcp", "udp", "icmp", "any")


class FirewallError(ValueError):
    pass


def _cidr(text):
    ip, _, bits = text.partition("/")
    parts = ip.split(".")
    if len(parts) != 4 or not all(p.isdigit() and int(p) < 256 for p in parts):
        raise FirewallError("dirección no válida: %s" % text)
    n = int(bits) if bits else 32
    if not 0 <= n <= 32:
        raise FirewallError("máscara no válida: %s" % text)
    addr = struct.unpack("!I", bytes(int(p) for p in parts))[0]
    mask = (0xFFFFFFFF << (32 - n)) & 0xFFFFFFFF if n else 0
    return addr & mask, mask


def check_rule(r):
    """Regla limpia (dict con todas las claves) o FirewallError."""
    if type(r) is not dict:
        raise FirewallError("una regla tiene que ser un dict")
    out = {"dir": r.get("dir"), "action": r.get("action"), "proto": r.get("proto", "any"),
           "port": r.get("port"), "uid": r.get("uid"), "remote": r.get("remote")}
    if out["dir"] not in DIRS or out["action"] not in ACTIONS or out["proto"] not in PROTOS:
        raise FirewallError("dirección, acción o protocolo no válidos")
    if out["port"] is not None:
        if type(out["port"]) is not int or not 0 < out["port"] < 65536:
            raise FirewallError("puerto no válido")
        if out["proto"] not in ("tcp", "udp"):
            raise FirewallError("un puerto solo tiene sentido con tcp o udp")
    if out["uid"] is not None:
        if type(out["uid"]) is not int or not 0 <= out["uid"] < 65536:
            raise FirewallError("uid no válido")
        if out["dir"] == "in":
            raise FirewallError("una regla de entrada no puede filtrar por uid")
    if out["remote"] is not None:
        if type(out["remote"]) is not str or len(out["remote"]) > 18:
            raise FirewallError("remote no válido")
        _cidr(out["remote"])
    extra = set(r) - set(out)
    if extra:
        raise FirewallError("claves desconocidas: %s" % ", ".join(sorted(str(x) for x in extra)))
    return out


class Firewall(object):
    def __init__(self):
        self.rules = []                 # [(regla, (red, máscara) o None)]
        self.hits = []
        self.default = {"in": "allow", "out": "allow"}
        self.counts = {"in_deny": 0, "out_deny": 0, "default_in": 0, "default_out": 0}

    def load(self, rules, default_in="allow", default_out="allow"):
        """Sustituye todas las reglas de una vez (o ninguna si alguna no vale)."""
        if type(rules) not in (list, tuple) or len(rules) > FW_MAX_RULES:
            raise FirewallError("como mucho %d reglas" % FW_MAX_RULES)
        if default_in not in ACTIONS or default_out not in ACTIONS:
            raise FirewallError("política por defecto no válida")
        clean = []
        for r in rules:
            c = check_rule(r)
            clean.append((c, _cidr(c["remote"]) if c["remote"] else None))
        self.rules = clean
        self.hits = [0] * len(clean)
        self.default = {"in": default_in, "out": default_out}

    def describe(self):
        return {"default_in": self.default["in"], "default_out": self.default["out"],
                "rules": [dict(r, hits=h) for (r, _), h in zip(self.rules, self.hits)],
                "counts": dict(self.counts)}

    def allows(self, direction, proto, port, remote, uid=None):
        """remote: 4 bytes de la IP remota. True si el tráfico pasa."""
        if not self.rules and self.default[direction] == "allow":
            return True                 # el caso de siempre: sin coste
        rip = struct.unpack("!I", bytes(remote))[0]
        for i, (r, net) in enumerate(self.rules):
            if r["dir"] != direction:
                continue
            if r["proto"] != "any" and r["proto"] != proto:
                continue
            if r["port"] is not None and r["port"] != port:
                continue
            if r["uid"] is not None and r["uid"] != uid:
                continue
            if net is not None and (rip & net[1]) != net[0]:
                continue
            self.hits[i] += 1
            ok = r["action"] == "allow"
            if not ok:
                self.counts[direction + "_deny"] += 1
            return ok
        self.counts["default_" + direction] += 1
        ok = self.default[direction] == "allow"
        if not ok:
            self.counts[direction + "_deny"] += 1
        return ok
