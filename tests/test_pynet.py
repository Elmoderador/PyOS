"""4.0.0, fase 6 (PyNet): cortafuegos en la pila IPv4, netd (contrato v1) y la orden
cortafuegos. Unitarias sobre la pila simulada (tests/netsim.py) y de sistema."""
import struct

import pytest

from pyos.hal.emulated import elevated
from pyos.kernel.net import firewall as fwmod
from pyos.kernel.net.firewall import Firewall, FirewallError
from pyos.kernel.net.pkt import checksum, pseudo_sum, s2ip
from pyos.kernel.net.stack import Socket
from tests.netfuzz import fuzz, fuzz_stateful
from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_netsec import OTHER, ME, frame_ip, raw_tcp, stack
from tests.test_sec import boot


def test_validacion_de_reglas_todo_o_nada():
    fw = Firewall()
    fw.load([{"dir": "in", "action": "deny", "proto": "tcp", "port": 22}])
    for bad in ([{"dir": "in", "action": "deny", "proto": "tcp", "uid": 1000}],          # uid en entrada
                [{"dir": "out", "action": "deny", "proto": "icmp", "port": 3}],          # puerto sin tcp/udp
                [{"dir": "out", "action": "nope", "proto": "tcp"}],
                [{"dir": "out", "action": "deny", "proto": "tcp", "remote": "10.0.0.300/8"}],
                [{"dir": "out", "action": "deny", "proto": "tcp", "rara": 1}],
                ["no es un dict"], [{"dir": "in", "action": "allow"}] * 129):
        with pytest.raises(FirewallError):
            fw.load(bad)
        assert fw.rules[0][0]["port"] == 22 and len(fw.rules) == 1      # no cambió nada
    with pytest.raises(FirewallError):
        fw.load([], default_in="quizas")


def test_primera_regla_que_coincide_y_contadores():
    fw = Firewall()
    fw.load([{"dir": "out", "action": "allow", "proto": "tcp", "port": 443, "remote": "10.0.0.0/8"},
             {"dir": "out", "action": "deny", "proto": "tcp", "port": 443},
             {"dir": "out", "action": "deny", "proto": "any", "uid": 1001}], default_out="allow")
    assert fw.allows("out", "tcp", 443, s2ip("10.1.2.3"), 1000)
    assert not fw.allows("out", "tcp", 443, s2ip("8.8.8.8"), 1000)
    assert not fw.allows("out", "udp", 53, s2ip("8.8.8.8"), 1001)
    assert fw.allows("out", "udp", 53, s2ip("8.8.8.8"), 1000)
    d = fw.describe()
    assert [r["hits"] for r in d["rules"]] == [1, 1, 1] and d["counts"]["out_deny"] == 2
    assert d["counts"]["default_out"] == 1


def test_entrada_denegada_se_descarta_sin_rst_y_lo_saliente_vuelve():
    st, clk = stack()
    lst = Socket(st, "tcp")
    st.tcp_listen(lst, 22, 8)
    st.fw.load([], default_in="deny")
    sent = []
    st.nic.send = lambda frame: sent.append(frame)
    st.input(raw_tcp(40000, 22, 1000, 0, 0x02))                  # SYN al 22
    assert not lst.syn_q and not sent                            # ni SYN_RCVD ni RST
    assert st.stats["fw_drop"] == 1
    # conexión saliente: su respuesta entra aunque la entrada esté cerrada (con estado)
    c = Socket(st, "tcp")
    st.tcp_connect(c, OTHER, 80)
    st.input(raw_tcp(80, c.lport, 7000, (c.iss + 1) & 0xFFFFFFFF, 0x12))   # SYN+ACK
    assert c.state == "ESTABLISHED"
    # loopback no se filtra
    assert st._fw_in(6, s2ip("127.0.0.1"), b"\0" * 20)


def test_salida_denegada_devuelve_eacces_por_uid():
    st, clk = stack()
    st.fw.load([{"dir": "out", "action": "deny", "proto": "udp", "port": 53, "uid": 1000}])
    s = Socket(st, "udp")
    s.uid = 1000
    with pytest.raises(OSError) as e:
        st.udp_sendto(s, b"x", (OTHER, 53))
    assert e.value.args[0] == 13
    s2 = Socket(st, "udp")
    s2.uid = 0
    assert st.udp_sendto(s2, b"x", (OTHER, 53)) == 1
    st.fw.load([{"dir": "out", "action": "deny", "proto": "icmp"}])
    with pytest.raises(OSError) as e:
        st.ping_send(OTHER, 1, 1, uid=1000)
    assert e.value.args[0] == 13 and (1, 1) not in st.pings


def test_fuzzer_con_el_cortafuegos_activo(monkeypatch):
    orig = fwmod.Firewall.__init__

    def init(self):
        orig(self)
        # también la carga la pila del router simulado: reglas que no impiden su DHCP
        self.load([{"dir": "in", "action": "deny", "proto": "tcp", "port": 23},
                   {"dir": "in", "action": "allow", "proto": "udp", "remote": "10.0.2.0/24"},
                   {"dir": "in", "action": "deny", "proto": "udp", "port": 9999},
                   {"dir": "in", "action": "deny", "proto": "icmp"},
                   {"dir": "out", "action": "deny", "proto": "tcp", "port": 25}])
    monkeypatch.setattr(fwmod.Firewall, "__init__", init)
    assert fuzz(3000, seed=11) == {}
    assert fuzz_stateful(2000, seed=11) == {}


# ------------------------------------------------------------------ en el sistema
PROG = b'''
include("/lib/chan.py")
include("/lib/svcapi.py")

def main(argv):
    r = svc_call("net", "estado")
    print("NETD", r["rules"], r["default_in"], r["default_out"])
    try:
        svc_call("net", "aplicar", {"rules": [], "default_in": "deny"})
        print("APLICAR SI")
    except SvcError as e:
        print("APLICAR", e.code)
    c = svc_call("net", "contrato")
    print("OPS", [o["op"] for o in c["ops"]])
    try:
        fd = chan_listen("net")
        print("SUPLANTAR SI")
    except OSError as e:
        print("SUPLANTAR NO")
'''


def test_netd_y_cortafuegos_en_el_sistema():
    img = _image()
    add_files(img, {"/root/net.py": PROG})
    out = boot(img, ["/root/net.py",
                     *elevated("cortafuegos añadir entrada bloquear tcp puerto=2323"),
                     *elevated("cortafuegos defecto salida permitir"),
                     "cortafuegos", "cortafuegos añadir salida bloquear tcp", "cat /etc/pyos/firewall.rules",
                     "svc status netd", "halt"], timeout=180)
    assert "NETD 0 allow allow" in out
    assert "APLICAR permiso" in out                              # sin net.admin
    assert "OPS ['aplicar', 'diagnostico', 'estado', 'reglas']" in out
    assert "SUPLANTAR NO" in out                                 # canal reservado
    assert "cortafuegos: 1 reglas aplicadas" in out
    assert "bloquear entrada tcp puerto 2323" in out
    assert "cambiar el cortafuegos necesita la capacidad net.admin" in out   # sin elevar
    assert "in deny tcp port=2323" in out                        # guardado por netd
    assert "latido:" in out                                       # netd tiene latido


def test_las_reglas_guardadas_se_aplican_al_arrancar():
    img = _image()
    add_files(img, {"/etc/pyos/firewall.rules": b"defecto entrada permitir\nin deny tcp port=2323\n"})
    out = boot(img, ["cortafuegos", "dmesg", "halt"], timeout=180)
    assert "netd: cortafuegos: 1 reglas de /etc/pyos/firewall.rules" in out
    assert "bloquear entrada tcp puerto 2323" in out
