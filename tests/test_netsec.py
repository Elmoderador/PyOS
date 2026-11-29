"""Seguridad de la pila de red: paquetes hostiles concretos (regresiones de la auditoría de la
1.0.1) y una pasada corta del fuzzer. Ninguno puede lanzar una excepción ni colgar el kernel."""
import struct
import time

from pyos.kernel.net.pkt import checksum, eth, ipv4, pseudo_sum, s2ip, tcp, udp
from pyos.kernel.net.stack import NetStack, Socket
from tests.netfuzz import (COVERED, coverage_counter, fix_checksums, fuzz, fuzz_stateful,
                           record)
from tests.netsim import Clock, Router, SimNIC, wire

MAC = b"\x52\x54\x00\x12\x34\x56"
PEER = b"\x52\x54\x00\xaa\xbb\xcc"
ME, OTHER = s2ip("10.0.2.15"), s2ip("10.0.2.2")


def stack():
    clk = Clock()
    nic = SimNIC(MAC)
    r = Router(clk)
    wire(nic, r.nic)
    st = NetStack(nic, clk, rand=lambda: 12345)
    st.configure(ME, s2ip("255.255.255.0"), OTHER, OTHER)
    st.arp[OTHER] = (PEER, 1e12)
    return st, clk


def frame_ip(proto, payload, src=OTHER, dst=ME):
    return eth(MAC, PEER, 0x0800, ipv4(src, dst, proto, payload, 1))


def raw_tcp(sport, dport, seq, ack, flags, opts=b"", data=b"", off=None):
    hdr_len = 20 + len(opts)
    off = hdr_len if off is None else off
    seg = struct.pack("!HHIIBBHHH", sport, dport, seq, ack, (off // 4) << 4, flags, 65535, 0, 0) + opts + data
    cs = checksum(seg, pseudo_sum(OTHER, ME, 6, len(seg)))
    return frame_ip(6, seg[:16] + struct.pack("!H", cs) + seg[18:])


def deadline(fn, secs=2.0):
    t0 = time.monotonic()
    fn()
    assert time.monotonic() - t0 < secs, "la pila se quedó en un bucle"


def test_mss_cero_no_cuelga_el_kernel():
    st, clk = stack()
    lst = Socket(st, "tcp")
    st.tcp_listen(lst, 80, 4)
    syn = raw_tcp(4000, 80, 1000, 0, 0x02, opts=b"\x02\x04\x00\x00")       # MSS = 0
    st.input(syn)
    srv = None
    for _ in range(3):
        st.tick()
    # completar el saludo y obligar a enviar datos: con MSS 0 el bucle de envío no avanzaba
    synack_seq = st.tcp_conns[(80, OTHER, 4000)].iss
    st.input(raw_tcp(4000, 80, 1001, (synack_seq + 1) & 0xFFFFFFFF, 0x10))
    srv = lst.backlog[0] if lst.backlog else st.tcp_conns[(80, OTHER, 4000)]
    deadline(lambda: st.tcp_send(srv, b"x" * 5000))
    clk.t += 5
    deadline(st.tick)                                                       # retransmisión
    assert srv.peer_mss >= 88


def test_data_offset_imposible_se_descarta():
    st, clk = stack()
    lst = Socket(st, "tcp")
    st.tcp_listen(lst, 80, 4)
    st.input(raw_tcp(4001, 80, 1, 0, 0x02, opts=b"\x02\x04", off=60))       # offset > segmento
    st.input(raw_tcp(4002, 80, 1, 0, 0x02, off=8))                          # offset < 20
    st.input(raw_tcp(4003, 80, 1, 0, 0x02, opts=b"\x02\x04\x05"))           # MSS truncado
    assert (80, OTHER, 4001) not in st.tcp_conns and (80, OTHER, 4002) not in st.tcp_conns


def dhcp_reply(st, opts, mt_len=1):
    xid = st.dhcp["xid"]
    bootp = bytearray(240)
    bootp[0] = 2
    bootp[4:8] = struct.pack("!I", xid)
    bootp[16:20] = ME
    bootp[28:34] = MAC
    bootp[236:240] = b"\x63\x82\x53\x63"
    data = bytes(bootp) + opts + b"\xff"
    return eth(MAC, PEER, 0x0800, ipv4(OTHER, s2ip("255.255.255.255"), 17, udp(OTHER, s2ip("255.255.255.255"), 67, 68, data), 9))


def test_dhcp_con_opciones_vacias_o_cortas():
    clk = Clock()
    nic = SimNIC(MAC)
    wire(nic, SimNIC(PEER))                       # el otro extremo solo escucha
    st = NetStack(nic, clk, rand=lambda: 777)
    st.dhcp_start()
    st.tick()
    st.input(dhcp_reply(st, b"\x35\x00"))                                   # opción 53 sin datos
    st.input(dhcp_reply(st, b"\x35\x01\x02\x36\x02\x0a\x00"))               # servidor de 2 bytes
    st.tick()
    st.input(dhcp_reply(st, b"\x35\x01\x05\x01\x01\xff\x03\x02\x0a\x00\x06\x00"))   # máscara/gw/dns cortos
    if st.configured:
        info = st.info()
        assert len(st.mask) == 4 and len(st.gw) == 4 and len(st.dns) == 4


def test_dns_con_registro_a_truncado():
    st, clk = stack()
    q = st.resolve_start("pyos.test")
    st.tick()
    qid = [k for k in st.dns_q][0]
    port = st.dns_q[qid]["port"]
    name = b"\x04pyos\x04test\x00"
    resp = struct.pack("!HHHHHH", qid, 0x8180, 1, 1, 0, 0) + name + b"\x00\x01\x00\x01"
    resp += b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, 60, 4) + b"\x0a\x00"     # dice 4, trae 2
    st.input(frame_ip(17, udp(OTHER, ME, 53, port, resp)))
    assert q["done"] and all(len(ip) == 4 for ip in q["result"])


def test_fuzzer_de_red_corto():
    assert fuzz(4000, seed=5) == {}


def test_fuzzer_con_estado_corto():
    assert fuzz_stateful(3000, seed=5) == {}


def test_el_fuzzer_con_estado_llega_a_todos_los_analizadores():
    sc = record()
    cnt, restore = coverage_counter()
    try:
        fuzz_stateful(1500, seed=2, script=sc)
    finally:
        restore()
    for name in COVERED:
        assert cnt[name] > 0, "ninguna trama mutada llega a %s" % name


def test_fix_checksums_respeta_el_relleno_ethernet():
    # SYN de 58 bytes rellenado a 60: la suma TCP cubre hasta la longitud total IP
    seg = raw_tcp(4000, 80, 1, 0, 0x02, opts=b"\x02\x04\x05\xb4")
    padded = seg + b"\x00" * (60 - len(seg))
    assert fix_checksums(padded) == padded


def test_red_de_seguridad_de_interrupciones():
    import pytest
    from pyos.kernel.errors import KernelPanic
    from pyos.kernel.interrupts import IDT, InterruptController
    logs = []
    idt = IDT()
    intc = InterruptController(idt, lambda m, level="info": logs.append(m))
    hits = []

    def malo():
        raise IndexError("driver roto")
    intc.request_irq(3, malo, "roto", lambda: True)
    intc.request_irq(5, lambda: hits.append(1), "bueno", lambda: True)
    intc.sti()
    for _ in range(4):
        intc.service()                          # no lanza: registra y sigue
    assert len(hits) == 4 and intc.errors[3] == 4
    assert sum("Oops en la IRQ 3" in m for m in logs) == 3          # registro limitado

    def panico():
        raise KernelPanic("de verdad")
    intc.request_irq(7, panico, "panico", lambda: True)
    with pytest.raises(KernelPanic):
        intc.service()


def test_kernelnet_descarta_la_trama_que_hace_fallar_a_la_pila():
    from pyos.kernel.net.kernelnet import KernelNet
    logs = []

    class K:
        args = {}
        timed = set()

        def clock(self):
            return 0.0

        def log(self, m, level="info"):
            logs.append(m)
    st, clk = stack()
    net = KernelNet.__new__(KernelNet)
    net.k, net.stack, net.pending = K(), st, [b"\x00" * 64, b"\x01" * 64]

    def roto(f):
        raise struct.error("cabecera imposible")
    st.input = roto
    net.interrupt()
    assert net.bad_frames == 2 and any("paquete descartado" in m for m in logs)


# ---------------------------------------------------------------- 2.0: límites de ARP
def _arp(op, sha, spa, tpa, tha=b"\0" * 6):
    from pyos.kernel.net.pkt import ETH_ARP
    payload = struct.pack("!HHBBH", 1, 0x0800, 6, 4, op) + sha + spa + tha + tpa
    return eth(b"\xff" * 6, sha, ETH_ARP, payload)


def test_la_tabla_arp_no_acepta_entradas_que_nadie_pidio_y_esta_acotada():
    from tests.test_net import configured
    from pyos.kernel.net import stack as stk
    clk, r, nic, st = configured()
    me, other = st.ip, s2ip("10.0.2.99")
    base = len(st.arp)
    for i in range(2000):                         # respuestas y peticiones para OTRO equipo
        ip = bytes([10, 0, 2 + (i >> 8) % 200, i & 255])
        st.input(_arp(2 if i % 2 else 1, bytes([2, 0, 0, 0, i >> 8, i & 255]), ip, other))
    assert len(st.arp) == base                    # nada nuevo: no iban dirigidas a nosotros
    for i in range(1000):                         # peticiones dirigidas a nosotros: sí, con tope
        ip = bytes([10, 1, i >> 8, i & 255])
        st.input(_arp(1, bytes([2, 1, 0, 0, i >> 8, i & 255]), ip, me))
    assert len(st.arp) <= stk.ARP_MAX and st.stats["arp_evict"] > 0
    victim = s2ip("10.1.3.231")                  # la última sigue (desalojo por caducidad)
    assert victim in st.arp


def test_destinos_sin_resolver_acotados():
    from tests.test_net import configured
    from pyos.kernel.net import stack as stk
    clk, r, nic, st = configured()
    s = Socket(st, "udp")
    drops = st.stats["drop"]
    for i in range(150):                          # 150 equipos distintos de la red local
        st.udp_sendto(s, b"x" * 1000, (s2ip("10.0.2.%d" % (100 + i)), 9))
    assert len(st.arp_pending) == stk.ARP_PENDING_MAX
    assert st.stats["drop"] - drops == 150 - stk.ARP_PENDING_MAX


def _listener(st, port=80, backlog=8):
    s = Socket(st, "tcp")
    st.tcp_listen(s, port, backlog)
    return s


def test_inundacion_de_syn_acotada_y_el_servicio_sigue_vivo():
    """2.0: antes, cada SYN falso creaba una conexión semiabierta sin límite (memoria del
    kernel y coste de tick() sin tope). Ahora hay SYN_Q_MAX por escucha y cae la más vieja."""
    from pyos.kernel.net import stack as stk
    st, clk = stack()
    lst = _listener(st)
    for i in range(5000):
        st.input(raw_tcp(1024 + i, 80, 1000 + i, 0, 0x02))
    half = [c for c in st.tcp_conns.values() if c.state == "SYN_RCVD"]
    assert len(half) == stk.SYN_Q_MAX == len(st.tcp_conns)
    st.tick()
    # un cliente legítimo llega en plena inundación y completa la conexión
    st.input(raw_tcp(60000, 80, 5000, 0, 0x02))
    c = st.tcp_conns[(80, OTHER, 60000)]
    st.input(raw_tcp(60000, 80, 5001, (c.iss + 1) & 0xFFFFFFFF, 0x10))
    assert c.state == "ESTABLISHED" and lst.backlog == [c]
    # una expulsada que responde tarde recibe RST, sin romper nada
    st.input(raw_tcp(1024, 80, 1001, 12345, 0x10))
    assert (80, OTHER, 1024) not in st.tcp_conns


def test_tope_global_de_conexiones_tcp(monkeypatch):
    from pyos.kernel.net import stack as stk
    monkeypatch.setattr(stk, "TCP_CONNS_MAX", 100)
    st, clk = stack()
    for port in range(1000, 1004):
        _listener(st, port)
    for i in range(400):
        st.input(raw_tcp(2000 + i, 1000 + i % 4, 1, 0, 0x02))
    assert len(st.tcp_conns) == 100


def test_al_tope_se_sacrifica_antes_una_conexion_en_time_wait(monkeypatch):
    from pyos.kernel.net import stack as stk
    monkeypatch.setattr(stk, "TCP_CONNS_MAX", 3)
    st, clk = stack()
    _listener(st, 80)
    for i in range(3):
        st.input(raw_tcp(3000 + i, 80, 1, 0, 0x02))
    victim = st.tcp_conns[(80, OTHER, 3001)]
    st._time_wait(victim)
    st.input(raw_tcp(4000, 80, 1, 0, 0x02))
    assert (80, OTHER, 4000) in st.tcp_conns and (80, OTHER, 3001) not in st.tcp_conns
    st.input(raw_tcp(4001, 80, 1, 0, 0x02))            # sin TIME_WAIT que sacrificar
    assert (80, OTHER, 4001) not in st.tcp_conns and len(st.tcp_conns) == 3
