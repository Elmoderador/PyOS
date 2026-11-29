"""ping del kernel: cada petición pendiente pertenece a un proceso. Otro proceso no puede
robarle la respuesta, ni dejarle una entrada inexistente que acabe en un Oops."""
import pytest

from pyos.kernel.errors import KError
from pyos.kernel.net import kernelnet as kn
from pyos.kernel.proc.process import Block, Process


class _Clock(object):
    t = 100.0

    def __call__(self):
        return self.t


class _Procs(object):
    def __init__(self):
        self.by_pid = {}

    def get(self, pid):
        return self.by_pid.get(pid)


class _K(object):
    def __init__(self):
        self.clock = _Clock()
        self.entropy = None
        self.logs = []
        self.woken = []
        self.procs = _Procs()
        self.current = None

        class _M(object):
            nic_error = ""
        self.m = _M()

    def log(self, msg, level="info"):
        self.logs.append(msg)

    def wake(self, p):
        self.woken.append(p)


def _net():
    k = _K()
    net = kn.KernelNet(k, kn.NullNIC(), {"net": "off"})
    net.config_static("10.0.0.2/24,10.0.0.1,10.0.0.1")
    return k, net


def _proc(k, pid):
    p = Process(pid, None, "p%d" % pid)
    k.procs.by_pid[pid] = p
    return p


def _call(net, p, ip, ident, seq, timeout=2000):
    try:
        return ("ret", net.ping(p, ip, ident, seq, timeout))
    except Block as b:
        return ("block", b)


def test_loopback_responde():
    k, net = _net()
    a = _proc(k, 10)
    kind, _ = _call(net, a, "127.0.0.1", 7, 1)
    assert kind == "block"
    net.interrupt()                                   # procesa el bucle local
    kind, rtt = _call(net, a, "127.0.0.1", 7, 1)
    assert kind == "ret" and rtt is not None and rtt >= 0
    assert (7, 1) not in net.stack.pings and a.deadline is None


def test_otro_proceso_no_puede_reutilizar_una_peticion_pendiente():
    k, net = _net()
    a, b = _proc(k, 10), _proc(k, 11)
    assert _call(net, a, "10.0.0.9", 5, 1)[0] == "block"      # sin respuesta todavía
    with pytest.raises(KError) as e:
        net.ping(b, "127.0.0.1", 5, 1, 2000)
    assert e.value.errno == kn.EBUSY
    assert net.stack.pings[(5, 1)][4] == 10


def test_otro_proceso_no_lee_el_resultado_ajeno():
    k, net = _net()
    a, b = _proc(k, 10), _proc(k, 11)
    assert _call(net, a, "127.0.0.1", 5, 2)[0] == "block"
    net.interrupt()                                   # la respuesta llega para A
    with pytest.raises(KError):
        net.ping(b, "127.0.0.1", 5, 2, 2000)          # B no se la lleva
    assert _call(net, a, "127.0.0.1", 5, 2)[0] == "ret"


def test_entrada_perdida_no_produce_keyerror():
    """Si la entrada desaparece mientras el proceso espera (p. ej. la purga de entradas
    caducadas), al despertar recibe "sin respuesta" en vez de un KeyError."""
    k, net = _net()
    a = _proc(k, 10)
    assert _call(net, a, "10.0.0.9", 6, 1)[0] == "block"
    net.stack.ping_forget(6, 1)
    a.pending_signals.append(2)
    with pytest.raises(KError):                       # la señal pendiente se respeta: EINTR
        net.ping(a, "10.0.0.9", 6, 1, 2000)
    a.pending_signals[:] = []
    assert _call(net, a, "10.0.0.9", 6, 1)[0] == "block"
    net.stack.ping_forget(6, 1)
    assert _call(net, a, "10.0.0.9", 6, 1) == ("ret", None)
    assert a.deadline is None


def test_entrada_de_un_proceso_muerto_se_reutiliza():
    k, net = _net()
    a, b = _proc(k, 10), _proc(k, 11)
    assert _call(net, a, "10.0.0.9", 8, 1)[0] == "block"
    del k.procs.by_pid[10]                            # A murió esperando
    assert _call(net, b, "127.0.0.1", 8, 1)[0] == "block"
    assert net.stack.pings[(8, 1)][4] == 11


def test_tabla_de_pings_acotada():
    k, net = _net()
    a = _proc(k, 10)
    for i in range(kn.PINGS_MAX):
        a.deadline = None
        assert _call(net, a, "10.0.0.9", 9, i)[0] == "block"
    a.deadline = None
    with pytest.raises(KError):
        net.ping(a, "10.0.0.9", 9, 60000, 2000)
    # pasado el plazo máximo, las entradas viejas se purgan y vuelve a haber sitio
    k.clock.t += kn.PING_STALE_S + 1
    a.deadline = None
    assert _call(net, a, "10.0.0.9", 9, 60000)[0] == "block"
    assert len(net.stack.pings) == 1


def test_dueno_zombi_cuenta_como_muerto():
    from pyos.kernel.proc.process import ZOMBIE
    k, net = _net()
    a, b = _proc(k, 10), _proc(k, 11)
    assert _call(net, a, "10.0.0.9", 4, 1)[0] == "block"
    a.state = ZOMBIE
    assert _call(net, b, "127.0.0.1", 4, 1)[0] == "block"
