"""Fuzzer de la pila de red: tramas reales capturadas de una sesión simulada (DHCP, ARP, DNS,
ICMP, TCP cliente y servidor), mutadas al azar o campo a campo con las sumas de comprobación
recalculadas para que lleguen a la lógica de cada protocolo. NetStack.input() y tick() no
pueden lanzar nunca una excepción: en el kernel, eso sería tumbarlo desde la red.

    python tests/netfuzz.py [iteraciones] [semilla]
"""
import os
import random
import struct
import sys
import traceback

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pyos.kernel.net.pkt import checksum, pseudo_sum, s2ip  # noqa: E402
from pyos.kernel.net.stack import NetStack, Socket  # noqa: E402
from tests.netsim import Clock, Router, SimNIC, wire  # noqa: E402


def session():
    """Una sesión completa; devuelve las tramas que recibió la pila y la pila en un estado
    con conexiones, escuchas y consultas a medias."""
    clk = Clock()
    r = Router(clk)
    nic = SimNIC(b"\x52\x54\x00\x12\x34\x56")
    wire(nic, r.nic)
    rng = random.Random(3)
    st = NetStack(nic, clk, rand=lambda: rng.getrandbits(32))
    seen = []

    def run(secs, until=None):
        end = clk.t + secs
        while clk.t < end:
            for f in nic.poll():
                seen.append(bytes(f))
                st.input(f)
            st.tick()
            r.step()
            if until is not None and until():
                return
            clk.t += 0.01

    st.dhcp_start()
    run(10, lambda: st.configured)
    q = st.resolve_start("pyos.test")
    run(5, lambda: q["done"])
    st.ping_send(s2ip("10.0.2.2"), 7, 1)
    run(2)
    c = Socket(st, "tcp")
    st.tcp_connect(c, s2ip("10.0.2.2"), 7)
    run(5, lambda: c.state == "ESTABLISHED")
    st.tcp_send(c, b"hola" * 300)
    run(3)
    lst = Socket(st, "tcp")
    st.tcp_listen(lst, 8080, 4)
    rc = Socket(r.st, "tcp")
    r.st.tcp_connect(rc, s2ip("10.0.2.15"), 8080)
    run(3, lambda: lst.backlog)
    u = Socket(st, "udp")
    st.udp_bind(u, 5000)
    return st, clk, seen


def fix_checksums(f):
    """Recalcula la suma de la cabecera IP y la de TCP/UDP/ICMP si la trama lo permite.

    La suma de transporte cubre hasta la longitud total IP, no hasta el final de la trama:
    las tramas cortas llevan relleno Ethernet (hasta 60 bytes). Hasta la 1.0.1 se sumaba el
    relleno, y toda mutación de un SYN, un SYN-ACK o un ACK moría en la suma de comprobación."""
    f = bytearray(f)
    if len(f) < 34 or f[12:14] != b"\x08\x00":
        return bytes(f)
    ihl = (f[14] & 0x0F) * 4
    if ihl < 20 or 14 + ihl > len(f):
        return bytes(f)
    f[24:26] = b"\0\0"
    f[24:26] = struct.pack("!H", checksum(bytes(f[14:14 + ihl])))
    proto = f[23]
    src, dst = bytes(f[26:30]), bytes(f[30:34])
    seg = 14 + ihl
    total = struct.unpack("!H", bytes(f[16:18]))[0]
    end = 14 + total if ihl <= total and 14 + total <= len(f) else len(f)
    body = bytes(f[seg:end])
    if proto == 6 and len(body) >= 20:
        f[seg + 16:seg + 18] = b"\0\0"
        f[seg + 16:seg + 18] = struct.pack("!H", checksum(bytes(f[seg:end]), pseudo_sum(src, dst, 6, len(body))))
    elif proto == 17 and len(body) >= 8:
        f[seg + 6:seg + 8] = b"\0\0"
        f[seg + 6:seg + 8] = struct.pack("!H", checksum(bytes(f[seg:end]), pseudo_sum(src, dst, 17, len(body))) or 0xFFFF)
    elif proto == 1 and len(body) >= 4:
        f[seg + 2:seg + 4] = b"\0\0"
        f[seg + 2:seg + 4] = struct.pack("!H", checksum(bytes(f[seg:end])))
    return bytes(f)


def fix_lengths(f):
    """Tras recortar o alargar: longitud total IP y longitud UDP coherentes con la trama, para
    que la pila no la descarte de entrada y llegue al analizador del protocolo."""
    f = bytearray(f)
    if len(f) < 34 or f[12:14] != b"\x08\x00":
        return f
    ihl = (f[14] & 0x0F) * 4
    if ihl < 20 or 14 + ihl > len(f):
        return f
    f[16:18] = struct.pack("!H", len(f) - 14)
    if f[23] == 17 and len(f) >= 14 + ihl + 8:
        f[14 + ihl + 4:14 + ihl + 6] = struct.pack("!H", len(f) - 14 - ihl)
    return f


EXTREMES = [0, 1, 0x7F, 0x80, 0xFF]


def mutate(rng, base):
    f = bytearray(base)
    kind = rng.random()
    if kind < 0.25:                                   # bytes al azar
        for _ in range(rng.randint(1, 8)):
            if f:
                f[rng.randrange(len(f))] = rng.randrange(256)
        return bytes(f)
    if kind < 0.35:                                   # truncar o alargar
        if rng.random() < 0.5:
            return bytes(f[:rng.randrange(len(f) + 1)])
        return bytes(f) + bytes(rng.randrange(256) for _ in range(rng.randint(1, 64)))
    # mutación estructurada: un byte de cabecera a un valor extremo (IHL, longitudes, flags,
    # data offset, opciones, contadores DNS...) y sumas recalculadas
    lo = 14
    hi = min(len(f), 14 + 120)
    if hi <= lo:
        return bytes(f)
    for _ in range(rng.randint(1, 3)):
        i = rng.randrange(lo, hi)
        f[i] = rng.choice(EXTREMES) if rng.random() < 0.6 else rng.randrange(256)
    if rng.random() < 0.2:
        f += bytes(rng.randrange(256) for _ in range(rng.randint(1, 40)))
    return fix_checksums(f)


def fuzz(iterations=20000, seed=1, verbose=False):
    rng = random.Random(seed)
    st, clk, seen = session()
    seen = [f for f in seen if len(f) >= 14]
    crashes = {}
    for it in range(iterations):
        base = rng.choice(seen)
        frame = mutate(rng, base)
        try:
            st.input(frame)
            if it % 50 == 0:
                clk.t += 0.5
                st.tick()
        except Exception as e:
            tb = traceback.extract_tb(e.__traceback__)[-1]
            key = (type(e).__name__, tb.name, tb.lineno)
            if key not in crashes:
                crashes[key] = (str(e)[:120], frame)
                if verbose:
                    print("%s en %s:%d: %s" % (key[0], key[1], key[2], str(e)[:100]))
            st, clk, _ = session()                       # pila nueva: la vieja puede quedar rara
    return crashes


# ================================================================== fuzzer con estado (1.0.2)
# El fuzzer de arriba muta tramas contra una pila ya configurada y sin nada pendiente: nunca
# llega a DNS (no hay consultas abiertas), ve DHCP cuando ya terminó y nunca envía datos.
# Este graba una sesión como guion (tramas recibidas, llamadas y reloj), la reproduce hasta
# justo antes de cada trama -la pila queda en el estado exacto en que la esperaba- y muta
# ESA trama. Después hace lo que haría un programa (enviar datos, dejar pasar el tiempo) y
# comprueba tres oráculos: ni excepciones, ni cuelgues, ni estados imposibles.

MAC_ME = b"\x52\x54\x00\x12\x34\x56"


class Script(object):
    def __init__(self):
        self.events = []       # ("frame", t, bytes) | ("call", t, nombre, args) | ("tick", t)

    def frames(self):
        return [i for i, e in enumerate(self.events) if e[0] == "frame"]


def record():
    """Sesión de referencia contra el enrutador simulado, grabada como guion."""
    clk = Clock()
    r = Router(clk)
    nic = SimNIC(MAC_ME)
    wire(nic, r.nic)
    rng = random.Random(3)
    st = NetStack(nic, clk, rand=lambda: rng.getrandbits(32))
    sc = Script()
    ev = sc.events
    socks = {}

    def call(name, *args):
        ev.append(("call", clk.t, name, args))
        return _do(st, socks, name, args)

    def run(secs, until=None):
        end = clk.t + secs
        while clk.t < end:
            for f in nic.poll():
                ev.append(("frame", clk.t, bytes(f)))
                st.input(f)
            ev.append(("tick", clk.t))
            st.tick()
            r.step()
            if until is not None and until():
                return
            clk.t += 0.01

    call("dhcp_start")
    run(10, lambda: st.configured)
    q = call("resolve", "pyos.test")
    run(5, lambda: q["done"])
    call("ping", "10.0.2.2", 7, 1)
    run(2)
    call("connect", "c1", "10.0.2.2", 7)
    run(5, lambda: socks["c1"].state == "ESTABLISHED")
    call("send", "c1", b"hola" * 300)
    run(3)
    call("listen", "l1", 8080)
    rc = Socket(r.st, "tcp")
    r.st.tcp_connect(rc, s2ip("10.0.2.15"), 8080)
    run(3, lambda: socks["l1"].backlog)
    call("connect", "c2", "10.0.2.2", 80)
    run(3, lambda: socks["c2"].state == "ESTABLISHED")
    call("send", "c2", b"GET / HTTP/1.0\r\n\r\n")
    run(5)
    q2 = call("resolve", "lejos.test")
    run(5, lambda: q2["done"])
    return sc


def _do(st, socks, name, args):
    if name == "dhcp_start":
        return st.dhcp_start()
    if name == "resolve":
        q = st.resolve_start(args[0])
        socks.setdefault("_queries", []).append(q)
        return q
    if name == "ping":
        return st.ping_send(s2ip(args[0]), args[1], args[2])
    if name == "connect":
        s = Socket(st, "tcp")
        socks[args[0]] = s
        return st.tcp_connect(s, s2ip(args[1]), args[2])
    if name == "send":
        return st.tcp_send(socks[args[0]], args[1])
    if name == "listen":
        s = Socket(st, "tcp")
        socks[args[0]] = s
        return st.tcp_listen(s, args[1], 4)
    raise ValueError(name)


def replay(sc, upto):
    """Pila nueva, llevada al estado exacto de justo antes del evento `upto`."""
    clk = Clock()
    nic = SimNIC(MAC_ME)
    sink = SimNIC(b"\x52\x54\x00\x00\x00\x01")
    wire(nic, sink)                   # lo que envía la pila se queda en el sumidero
    sink.inbox = _Sink()
    rng = random.Random(3)
    st = NetStack(nic, clk, rand=lambda: rng.getrandbits(32))
    socks = {}
    for e in sc.events[:upto]:
        clk.t = e[1]
        if e[0] == "frame":
            st.input(e[2])
        elif e[0] == "tick":
            st.tick()
        else:
            _do(st, socks, e[2], e[3])
    return st, clk, socks


def mutate_deep(rng, base):
    """Como mutate(), pero en cualquier byte de la trama (las opciones de DHCP empiezan en el
    byte 282 y mutate() solo toca los 120 primeros) y con valores extremos de 16 bits."""
    f = bytearray(base)
    if len(f) <= 14:
        return bytes(f)
    for _ in range(rng.randint(1, 3)):
        i = rng.randrange(14, len(f))
        r = rng.random()
        if r < 0.5:
            f[i] = rng.choice(EXTREMES)
        elif r < 0.8 and i + 1 < len(f):
            f[i:i + 2] = rng.choice([b"\x00\x00", b"\xff\xff", b"\x00\x01", b"\x7f\xff"])
        else:
            f[i] = rng.randrange(256)
    if rng.random() < 0.15:
        f = f[:rng.randrange(14, len(f) + 1)]
    return fix_checksums(f)


def _l4(f):
    """(protocolo, inicio del segmento, puerto origen) o None."""
    if len(f) < 34 or f[12:14] != b"\x08\x00":
        return None
    seg = 14 + (f[14] & 15) * 4
    if len(f) < seg + 4:
        return None
    return f[23], seg, struct.unpack("!H", bytes(f[seg:seg + 2]))[0]


def mutate_proto(rng, base):
    """Mutaciones que entienden el protocolo de la trama: los campos de los que depende la
    lógica (data offset y MSS de TCP, opciones de DHCP, longitudes de DNS), y recortes con las
    longitudes IP/UDP corregidas para que la trama llegue al analizador."""
    f = bytearray(base)
    info = _l4(f)
    if info is None:
        return mutate_deep(rng, base)
    proto, seg, sport = info
    if proto == 6 and len(f) >= seg + 20:
        off = (f[seg + 12] >> 4) * 4
        r = rng.random()
        if r < 0.35:
            f[seg + 12] = (rng.randrange(16) << 4) | (f[seg + 12] & 15)        # data offset
        elif r < 0.75 and off > 20:
            opts = f[seg + 20:seg + off]
            i = opts.find(b"\x02\x04")
            if i >= 0:                                                     # valor del MSS
                v = rng.choice([0, 1, 2, 87, 88, 536, 1460, 65535])
                f[seg + 20 + i + 2:seg + 20 + i + 4] = struct.pack("!H", v)
            else:
                f[seg + 20 + rng.randrange(off - 20)] = rng.choice(EXTREMES)
        else:
            f = fix_lengths(f[:rng.randrange(seg + 14, len(f) + 1)])       # opciones cortadas
    elif proto == 17 and sport == 67 and len(f) > seg + 8 + 240:
        o = seg + 8 + 240                                                  # opciones DHCP
        opts = []
        while o < len(f) and f[o] != 255:
            if f[o] == 0:
                o += 1
                continue
            if o + 1 >= len(f):
                break
            opts.append(o)
            o += 2 + f[o + 1]
        r = rng.random()
        if opts and r < 0.6:
            o = rng.choice(opts)
            ln = rng.choice([0, 1, 2, 3, 5, 255])
            if rng.random() < 0.5:                         # cambia la longitud y el contenido
                body = bytes(rng.randrange(256) for _ in range(min(ln, 8)))
                f = f[:o + 1] + bytearray([ln]) + body + f[o + 2 + f[o + 1]:]
            else:
                f[o + 1] = ln                              # solo la longitud
            f = fix_lengths(f)
        else:
            f = fix_lengths(f[:rng.randrange(seg + 8 + 240, len(f) + 1)])
    elif proto == 17 and sport == 53 and len(f) >= seg + 8 + 12:
        d = seg + 8
        r = rng.random()
        if r < 0.3:
            i = d + 4 + 2 * rng.randrange(4)                               # contadores
            f[i:i + 2] = struct.pack("!H", rng.choice([0, 1, 2, 255, 65535]))
        elif r < 0.6:
            f = fix_lengths(f[:rng.randrange(d + 12, len(f) + 1)])         # respuesta cortada
        else:
            j = rng.randrange(d + 12, max(d + 13, len(f) - 1))             # rdlength y otros
            f[j:j + 2] = struct.pack("!H", rng.choice([0, 2, 4, 16, 255, 65535]))
            if rng.random() < 0.5:
                f = fix_lengths(f[:len(f) - rng.randrange(0, 4)])
    else:
        return mutate_deep(rng, base)
    return fix_checksums(f)


class _Sink(list):
    def append(self, x):
        pass


class Hang(Exception):
    pass


def _guard(fn, secs=2.0):
    """Ejecuta fn con un límite de tiempo (detecta bucles infinitos como el del MSS 0)."""
    import signal

    def h(*a):
        raise Hang()
    old = signal.signal(signal.SIGALRM, h)
    signal.setitimer(signal.ITIMER_REAL, secs)
    try:
        fn()
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def invariants(st, socks):
    """Estados imposibles que no lanzan excepción pero rompen a quien los use."""
    bad = []
    if st.configured:
        for name in ("ip", "mask", "gw", "dns"):
            v = getattr(st, name)
            if not isinstance(v, (bytes, bytearray)) or len(v) != 4:
                bad.append("%s de %r bytes" % (name, len(v) if hasattr(v, "__len__") else v))
    for q in socks.get("_queries", []):
        for ip in (q.get("result") or []):
            if len(ip) != 4:
                bad.append("DNS devuelve una IP de %d bytes" % len(ip))
    for s in list(st.tcp_conns.values()):
        if getattr(s, "peer_mss", 536) < 1:
            bad.append("MSS del otro extremo = %d" % s.peer_mss)
    return bad


def program_actions(st, clk, socks):
    """Lo que haría un programa después: enviar por cada conexión abierta y dejar pasar el
    tiempo (retransmisiones, plazos de DHCP y DNS)."""
    for s in list(st.tcp_conns.values()):
        if s.state in ("ESTABLISHED", "CLOSE_WAIT"):
            st.tcp_send(s, b"y" * 3000)
    for _ in range(4):
        clk.t += 1.5
        st.tick()


_COUNTING = [True]           # el fuzzer con estado solo cuenta sus tramas mutadas
COVERED = ("_ip_in", "_tcp_in", "_udp_in", "_dhcp_in", "_arp_in", "_icmp_in", "_dns_in")


def coverage_counter():
    """Cuenta cuántas tramas llegan a cada manejador (instrumentación temporal)."""
    from collections import Counter
    cnt = Counter()
    orig = {}
    for name in COVERED:
        fn = getattr(NetStack, name, None)
        if fn is None:
            continue
        orig[name] = fn

        def w(self, *a, _o=fn, _n=name, **k):
            if _COUNTING[0]:
                cnt[_n] += 1
            return _o(self, *a, **k)
        setattr(NetStack, name, w)

    def restore():
        for name, fn in orig.items():
            setattr(NetStack, name, fn)
    return cnt, restore


def fuzz_stateful(iterations=20000, seed=1, per_state=40, verbose=False, script=None):
    """Devuelve {(tipo, lugar): (mensaje, fase)}: excepciones, cuelgues e invariantes rotos."""
    rng = random.Random(seed)
    sc = script or record()
    points = sc.frames()
    found = {}
    it = 0
    while it < iterations:
        k = rng.choice(points)
        base = sc.events[k][2]
        phase = _phase(sc, k)
        for _ in range(per_state):
            if it >= iterations:
                break
            it += 1
            _COUNTING[0] = False
            st, clk, socks = replay(sc, k)
            r = rng.random()
            frame = (mutate_proto(rng, base) if r < 0.45 else
                     mutate_deep(rng, base) if r < 0.8 else mutate(rng, base))
            follow = rng.randint(0, 3)          # y algunas tramas reales más (p. ej. el ACK)

            def step():
                clk.t = sc.events[k][1]
                _COUNTING[0] = True
                try:
                    st.input(frame)
                finally:
                    _COUNTING[0] = False
                j, fed = k + 1, 0
                while j < len(sc.events) and fed < follow:
                    e = sc.events[j]
                    if e[0] == "frame":
                        clk.t = e[1]
                        st.input(e[2])
                        fed += 1
                    j += 1
                program_actions(st, clk, socks)
            try:
                _guard(step)
                bad = invariants(st, socks)
                if bad:
                    key = ("invariante", bad[0].split(" de ")[0].split(" =")[0])
                    if key not in found:
                        found[key] = (bad[0], phase)
                        if verbose:
                            print("invariante roto en %s: %s" % (phase, bad[0]))
            except Hang:
                key = ("cuelgue", phase)
                if key not in found:
                    found[key] = ("la pila no devuelve el control en 2 s", phase)
                    if verbose:
                        print("cuelgue en %s" % phase)
            except Exception as e:
                tb = traceback.extract_tb(e.__traceback__)[-1]
                key = (type(e).__name__, tb.name, tb.lineno)
                if key not in found:
                    found[key] = (str(e)[:120], phase)
                    if verbose:
                        print("%s en %s:%d (%s): %s" % (key[0], key[1], key[2], phase, str(e)[:100]))
    _COUNTING[0] = True
    return found


def _phase(sc, k):
    """Nombre legible del estado en que la pila espera la trama k."""
    calls = [e[2] for e in sc.events[:k] if e[0] == "call"]
    last = calls[-1] if calls else "inicio"
    f = sc.events[k][2]
    kind = "trama"
    if len(f) > 23 and f[12:14] == b"\x08\x00":
        proto = f[23]
        seg = 14 + (f[14] & 15) * 4
        if proto == 17 and len(f) >= seg + 4:
            sport = struct.unpack("!H", f[seg:seg + 2])[0]
            kind = {67: "DHCP", 53: "DNS"}.get(sport, "UDP")
        elif proto == 6:
            kind = "TCP"
        elif proto == 1:
            kind = "ICMP"
    elif f[12:14] == b"\x08\x06":
        kind = "ARP"
    return "%s tras %s" % (kind, last)


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 20000
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    if "--sin-estado" in sys.argv:
        c = fuzz(n, seed, verbose=True)
    else:
        c = fuzz_stateful(n, seed, verbose=True)
    print("fallos distintos:", len(c))
