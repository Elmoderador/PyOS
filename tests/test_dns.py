"""Resolutor DNS del kernel: recursos acotados y puerto de origen al azar.

Antes (1.0.2): una consulta abandonada por una señal vivía 6 s con un puerto reservado, sin
límite (un bucle de resolve+señal agotaba los 16384 puertos efímeros del sistema); el puerto
de origen era secuencial; la caché no tenía tope; una etiqueta de más de 63 bytes generaba un
paquete mal formado y una de más de 255 dejaba la consulta y su puerto ocupados."""
import struct

import pytest

from pyos.kernel.errors import KError
from pyos.kernel.net import stack as stk
from pyos.kernel.net.pkt import udp
from tests.test_netsec import ME, OTHER, frame_ip, stack
from tests.test_kping import _net, _proc


def _answer(st, q, ip=b"\x0a\x00\x00\x07", ttl=60):
    qid = [k for k, v in st.dns_q.items() if v is q][0]
    name = b"".join(bytes([len(lb)]) + lb for lb in q["labels"]) + b"\x00"
    resp = struct.pack("!HHHHHH", qid, 0x8180, 1, 1, 0, 0) + name + b"\x00\x01\x00\x01"
    resp += b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, ttl, 4) + ip
    st.input(frame_ip(17, udp(OTHER, ME, 53, q["port"], resp)))


def test_resolucion_normal_y_cache():
    st, clk = stack()
    q = st.resolve_start("pyos.test")
    _answer(st, q)
    assert q["done"] and q["result"] == [b"\x0a\x00\x00\x07"]
    assert st.dns_q == {} and q["port"] not in st.udp_ports
    q2 = st.resolve_start("PyOS.test.")
    assert q2["done"] and q2["result"] == q["result"]


def test_puerto_de_origen_al_azar():
    st, clk = stack()
    vals = iter([0, 9000, 77, 16000])
    st.rand = lambda: next(vals)
    a = st.resolve_start("a.test")
    b = st.resolve_start("b.test")
    assert a["port"] != b["port"]
    assert abs(a["port"] - b["port"]) != 1           # no consecutivos
    assert all(49152 <= q["port"] <= 65535 for q in (a, b))


@pytest.mark.parametrize("name", ["a" * 64 + ".test", "a..b", "", "x" * 256])
def test_etiquetas_invalidas_no_dejan_nada_ocupado(name):
    st, clk = stack()
    ports = dict(st.udp_ports)
    with pytest.raises((OSError, UnicodeError)):
        st.resolve_start(name)
    assert st.dns_q == {} and st.udp_ports == ports


def test_consultas_en_vuelo_acotadas():
    st, clk = stack()
    for i in range(stk.DNS_Q_MAX):
        st.resolve_start("n%d.test" % i)
    with pytest.raises(OSError) as e:
        st.resolve_start("otra.test")
    assert e.value.args[0] == stk.EAGAIN
    assert len(st.dns_q) == stk.DNS_Q_MAX


def test_cancelar_libera_la_consulta_y_el_puerto():
    st, clk = stack()
    q = st.resolve_start("pyos.test")
    st.resolve_cancel(q)
    assert st.dns_q == {} and q["port"] not in st.udp_ports and q["done"]
    st.resolve_cancel(q)                              # dos veces: sin efecto
    _answer_ok = [k for k in st.dns_q]
    assert _answer_ok == []


def test_cache_acotada():
    st, clk = stack()
    for i in range(stk.DNS_CACHE_MAX + 20):
        q = st.resolve_start("h%d.test" % i)
        _answer(st, q, ttl=60 + i)
    assert len(st.dns_cache) == stk.DNS_CACHE_MAX
    assert "h%d.test" % (stk.DNS_CACHE_MAX + 19) in st.dns_cache
    assert "h0.test" not in st.dns_cache              # se fue la que antes caducaba


# ------------------------------------------------------------ desde las syscalls (kernelnet)
def test_senal_cancela_la_consulta_y_no_abre_otra():
    k, net = _net()
    a = _proc(k, 10)
    from pyos.kernel.proc.process import Block
    with pytest.raises(Block):
        net.resolve(a, "pyos.test")
    assert len(net.stack.dns_q) == 1
    a.pending_signals.append(10)
    with pytest.raises(KError):
        net.resolve(a, "pyos.test")
    assert net.stack.dns_q == {} and a.dns_query is None
    with pytest.raises(KError):                       # con la señal aún pendiente: nada nuevo
        net.resolve(a, "otro.test")
    assert net.stack.dns_q == {}


def test_bucle_resolve_senal_no_agota_puertos():
    k, net = _net()
    a = _proc(k, 10)
    from pyos.kernel.proc.process import Block
    for i in range(20000):
        a.pending_signals[:] = []
        try:
            net.resolve(a, "n%d.test" % (i % 50))
        except Block:
            pass
        a.pending_signals.append(10)
        with pytest.raises(KError):
            net.resolve(a, "n%d.test" % (i % 50))
    assert net.stack.dns_q == {}
    used = [p for p, s in net.stack.udp_ports.items() if s is None]
    assert used == []


def test_al_salir_el_proceso_se_libera_su_consulta_y_sus_ping():
    k, net = _net()
    a = _proc(k, 10)
    from pyos.kernel.proc.process import Block
    with pytest.raises(Block):
        net.resolve(a, "pyos.test")
    with pytest.raises(Block):
        net.ping(a, "10.0.0.9", 3, 1, 2000)
    net.process_exited(a)
    assert net.stack.dns_q == {} and net.stack.pings == {}


def test_nombre_invalido_es_einval():
    k, net = _net()
    a = _proc(k, 10)
    with pytest.raises(KError) as e:
        net.resolve(a, "a" * 64 + ".test")
    assert e.value.errno == 22 and net.stack.dns_q == {}


# ---------------------------------------------------------------- 2.0.1 (RFC 5452)
def _resp(st, q, name_labels=None, qd=1, flags=0x8180, src=None, sport=53, qtype=1):
    qid = [k for k, v in st.dns_q.items() if v is q][0]
    labels = q["labels"] if name_labels is None else name_labels
    name = b"".join(bytes([len(lb)]) + lb for lb in labels) + b"\x00"
    resp = struct.pack("!HHHHHH", qid, flags, qd, 1, 0, 0) + name + struct.pack("!HH", qtype, 1)
    resp += b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, 60, 4) + b"\x0a\x00\x00\x66"
    st.input(frame_ip(17, udp(src or OTHER, ME, sport, q["port"], resp), src=src or OTHER))


@pytest.mark.parametrize("kw", [
    {"name_labels": [b"evil", b"test"]},            # otra pregunta
    {"qd": 0},
    {"qd": 2},
    {"flags": 0x0100},                              # no es una respuesta
    {"qtype": 28},                                  # AAAA en vez de A
    {"sport": 5353},                                # no viene del puerto 53
    {"src": b"\x0a\x00\x00\x63"},                   # no viene del servidor DNS
])
def test_respuesta_falsa_se_descarta_y_la_buena_sigue_valiendo(kw):
    st, clk = stack()
    q = st.resolve_start("pyos.test")
    _resp(st, q, **kw)
    assert not q["done"] and st.dns_q                     # la consulta sigue esperando
    assert "pyos.test" not in st.dns_cache
    _answer(st, q)
    assert q["done"] and q["result"] == [b"\x0a\x00\x00\x07"]


def test_pregunta_en_mayusculas_vale():
    st, clk = stack()
    q = st.resolve_start("pyos.test")
    _resp(st, q, name_labels=[b"PyOS", b"TEST"])
    assert q["done"] and q["result"] == [b"\x0a\x00\x00\x66"]
