"""Canales con nombre (2.0): reglas del módulo y uso real desde procesos de PyOS."""
from pyos.kernel.version import VERSION
from pyos.kernel import syscalls
import pytest

from pyos.kernel.errors import (KError, EADDRINUSE, EAGAIN, EINTR, EINVAL, EMSGSIZE, ENOBUFS, ENOENT,
                               EPIPE)
from pyos.kernel.fs.vfs import O_NONBLOCK, O_RDWR, OpenFile
from pyos.kernel.ipc import channels as ch
from pyos.kernel.proc.process import Block, Process

from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_sec import boot
from pyos.hal.emulated import elevated  # noqa: E402


# ---------------------------------------------------------------- copia de mensajes
def test_copia_profunda_de_datos_planos():
    inner = [1, 2.5, None, True]
    msg = {"a": inner, "b": (b"x", bytearray(b"y")), "c": "ñ", "d": 2 ** 70}
    out, size = ch.copy_message(msg)
    assert out == {"a": [1, 2.5, None, True], "b": (b"x", b"y"), "c": "ñ", "d": 2 ** 70}
    assert out["a"] is not inner and type(out["b"][1]) is bytes and size > 0
    inner.append(9)                          # el emisor cambia su lista después: no afecta
    assert out["a"] == [1, 2.5, None, True]


@pytest.mark.parametrize("bad", [
    object(), {1: "clave no str"}, [set()], type("L", (list,), {})(), {"f": len},
    type("S", (str,), {})("subclase"),
])
def test_rechaza_lo_que_no_es_dato_plano(bad):
    with pytest.raises(KError) as e:
        ch.copy_message(bad)
    assert e.value.errno == EINVAL


def test_limites_de_tamano_profundidad_y_ciclos():
    for bad in (b"x" * (ch.MSG_MAX_BYTES + 1), "x" * (ch.MSG_MAX_BYTES + 1),
                [0] * (ch.MSG_MAX_NODES + 1)):
        with pytest.raises(KError) as e:
            ch.copy_message(bad)
        assert e.value.errno == EMSGSIZE
    deep = []
    for _ in range(ch.MSG_MAX_DEPTH + 2):
        deep = [deep]
    cyc = []
    cyc.append(cyc)                          # una lista que se contiene a sí misma
    for bad in (deep, cyc):
        with pytest.raises(KError) as e:
            ch.copy_message(bad)
        assert e.value.errno == EMSGSIZE


# ---------------------------------------------------------------- registro y extremos
class Waker(object):
    def __init__(self):
        self.woken = []

    def wake(self, p):
        self.woken.append(p)


def _p(pid=1):
    return Process(pid, None, "p")


def _of(ops, flags=O_RDWR):
    return OpenFile(ops, flags, "chan")


def test_nombres_validos_y_unicos():
    reg = ch.ChannelRegistry(Waker())
    for bad in ("", "Mayus", "con espacio", "-empieza", "x" * 65, 3):
        with pytest.raises(KError) as e:
            reg.listen(bad, 1)
        assert e.value.errno == EINVAL
    lst = reg.listen("uc", 1)
    with pytest.raises(KError) as e:
        reg.listen("uc", 2)
    assert e.value.errno == EADDRINUSE
    with pytest.raises(KError) as e:
        reg.connect("nadie", 2)
    assert e.value.errno == ENOENT
    lst.close(None)                          # cerrar libera el nombre
    reg.listen("uc", 2)


def test_conexion_mensajes_en_orden_y_cierre():
    reg = ch.ChannelRegistry(Waker())
    lst = reg.listen("svc", 10)
    lof = _of(lst)
    assert lst.poll(lof)[0] is False
    cli = reg.connect("svc", 20)
    assert lst.poll(lof)[0] is True and reg.listing() == [("svc", 10, 1)]
    srv = lst.accept(lof, _p(10))
    cof, sof = _of(cli), _of(srv)
    assert cli.peer_pid == 10 and srv.peer_pid == 20
    for i in range(3):
        cli.send(cof, _p(20), {"n": i})
    assert [srv.recv(sof, _p(10)) for _ in range(3)] == [(True, {"n": 0}), (True, {"n": 1}),
                                                         (True, {"n": 2})]
    with pytest.raises(Block):               # vacío: se bloquea
        srv.recv(sof, _p(10))
    with pytest.raises(KError) as e:         # no bloqueante: EAGAIN
        srv.recv(_of(srv, O_RDWR | O_NONBLOCK), _p(10))
    assert e.value.errno == EAGAIN
    q = _p(10)
    q.pending_signals.append(15)
    with pytest.raises(KError) as e:         # señal pendiente: EINTR
        srv.recv(sof, q)
    assert e.value.errno == EINTR
    cli.send(cof, _p(20), "último")
    cli.close(cof)
    assert srv.poll(sof)[0] is True
    assert srv.recv(sof, _p(10)) == (True, "último")   # lo pendiente se entrega antes del EOF
    assert srv.recv(sof, _p(10)) == (False, None)
    with pytest.raises(KError) as e:
        srv.send(sof, _p(10), 1)
    assert e.value.errno == EPIPE


def test_cola_llena_bloquea_y_se_libera_al_recibir():
    reg = ch.ChannelRegistry(Waker())
    lst = reg.listen("lleno", 1)
    cli = reg.connect("lleno", 2)
    srv = lst.accept(_of(lst), _p(1))
    cof, sof = _of(cli), _of(srv)
    for i in range(ch.QUEUE_MAX_MSGS):
        cli.send(cof, _p(2), i)
    assert cli.poll(cof)[1] is False
    with pytest.raises(Block):
        cli.send(cof, _p(2), "uno más")
    srv.recv(sof, _p(1))
    assert cli.poll(cof)[1] is True
    cli.send(cof, _p(2), "uno más")
    big = b"x" * (ch.MSG_MAX_BYTES - 100)    # límite en bytes además de en mensajes
    reg2 = ch.ChannelRegistry(Waker())
    l2 = reg2.listen("bytes", 1)
    c2 = reg2.connect("bytes", 2)
    n = 0
    with pytest.raises(Block):
        while True:
            c2.send(_of(c2), _p(2), big)
            n += 1
    assert n == ch.QUEUE_MAX_BYTES // (ch.MSG_MAX_BYTES - 100 + ch._SCALAR)
    assert l2.backlog


def _pair(reg, name, cpid=2, spid=1):
    lst = reg.listen(name, spid)
    cli = reg.connect(name, cpid)
    return cli, lst.accept(_of(lst), _p(spid))


def test_memoria_en_cola_por_emisor_y_total(monkeypatch):
    reg = ch.ChannelRegistry(Waker())
    a, a_srv = _pair(reg, "a")
    b, _ = _pair(reg, "b")
    msg = b"x" * 40000
    size = ch.copy_message(msg)[1]
    for _ in range(6):                       # 6 * ~40 KB en "a"
        a.send(_of(a), _p(2), msg)
    assert reg.by_pid[2] == 6 * size and reg.total == 6 * size
    monkeypatch.setattr(ch, "SENDER_MAX_BYTES", 8 * size)
    b.send(_of(b), _p(2), msg)
    b.send(_of(b), _p(2), msg)
    with pytest.raises(Block) as e:          # el mismo emisor, por otro canal: ya no puede
        b.send(_of(b), _p(2), msg)
    assert e.value.wq is reg.sender_wq(2)
    other, _ = _pair(reg, "c", cpid=3)
    other.send(_of(other), _p(3), msg)       # otro proceso sí puede
    a_srv.recv(_of(a_srv), _p(1))            # se consume uno: el emisor vuelve a tener sitio
    assert reg.by_pid[2] == 7 * size
    b.send(_of(b), _p(2), msg)
    monkeypatch.setattr(ch, "TOTAL_MAX_BYTES", reg.total + size - 1)
    with pytest.raises(KError) as e:
        other.send(_of(other), _p(3), msg)
    assert e.value.errno == ENOBUFS
    a_srv.close(None)                        # el receptor cierra: lo suyo se libera ya
    assert reg.by_pid[2] == 3 * size


def test_cerrar_la_escucha_da_eof_a_lo_no_aceptado():
    reg = ch.ChannelRegistry(Waker())
    lst = reg.listen("efimero", 1)
    cli = reg.connect("efimero", 2)
    cof = _of(cli)
    lst.close(None)
    assert cli.recv(cof, _p(2)) == (False, None) and reg.listing() == []
    with pytest.raises(KError) as e:
        reg.connect("efimero", 3)
    assert e.value.errno == ENOENT


def test_backlog_acotado():
    reg = ch.ChannelRegistry(Waker())
    reg.listen("cola", 1)
    for _ in range(ch.BACKLOG_MAX):
        reg.connect("cola", 2)
    with pytest.raises(KError) as e:
        reg.connect("cola", 2)
    assert e.value.errno == EAGAIN


# ---------------------------------------------------------------- en PyOS (sistema completo)
SERVER = b'''
include("/lib/chan.py")


def main(argv):
    lst = chan_listen("eco")
    try:
        chan_listen("eco")
    except OSError as e:
        print("doble registro:", e.args[0])
    try:
        chan_connect("nadie")
    except OSError as e:
        print("sin servicio:", e.args[0])
    pid = fork()
    if pid == 0:
        c = chan_connect("eco")
        chan_send(c, {"op": "eco", "datos": [1, 2.5, None, b"\\x00\\xff", ("t", True)]})
        print("hijo recibe:", chan_recv(c))
        try:
            chan_send(c, {"mal": print})
        except OSError as e:
            print("no plano:", e.args[0])
        try:
            chan_send(c, b"x" * 70000)
        except OSError as e:
            print("demasiado grande:", e.args[0])
        exit(0)
    r, w = poll([lst], [], 5000)
    print("poll escucha:", r == [lst])
    conn, peer = chan_accept(lst)
    print("cliente es el hijo:", peer == pid, chan_info(conn)["name"])
    print("/proc/channels:", read_file("/proc/channels").decode().split())
    msg = chan_recv(conn)
    print("padre recibe:", msg)
    chan_send(conn, {"respuesta": msg["datos"]})
    waitpid(pid)
    try:
        chan_recv(conn)
    except EOFError:
        print("EOF tras morir el hijo")
    close(lst)
    print("libre de nuevo:", chan_listen("eco") >= 0)
    info = sysinfo()
    print("sysinfo:", info["kernel"], info["abi"], info["syscalls"][84])
'''


def test_canales_entre_procesos_de_pyos():
    img = _image()
    add_files(img, {"/bin/chandemo.py": SERVER})
    out = boot(img, ["chandemo", "cat /proc/channels", "halt"], timeout=120)
    datos = "[1, 2.5, None, b'\\x00\\xff', ('t', True)]"
    assert "doble registro: 98" in out and "sin servicio: 2" in out
    assert "poll escucha: True" in out and "cliente es el hijo: True eco" in out
    chans = out.split("/proc/channels: [", 1)[1].split("]", 1)[0]
    assert "'eco'" in chans                    # junto a los de los servicios base
    assert "padre recibe: {'op': 'eco', 'datos': %s}" % datos in out
    assert "hijo recibe: {'respuesta': %s}" % datos in out
    assert "no plano: 22" in out and "demasiado grande: 90" in out
    assert "EOF tras morir el hijo" in out and "libre de nuevo: True" in out
    assert "sysinfo: %s %d chan_send" % (VERSION, syscalls.ABI_VERSION) in out   # 4.0: ABI 4
    after = out.split("# cat /proc/channels", 1)[1].split("#", 1)[0]
    assert "eco" not in after                 # el proceso terminó: su nombre quedó libre
    assert "Traceback" not in out


# ---------------------------------------------------------------- eventd (bus de eventos)
EVDEMO = '''
include("/lib/events.py")


def main(argv):
    sub = ev_connect()
    ev_subscribe(sub, ["demo.", "app.update."])
    lento = ev_connect()
    ev_subscribe(lento, [""])               # se suscribe a todo y no lee nunca
    pid = fork()
    if pid == 0:
        pub = ev_connect()
        sleep_ms(50)
        ev_publish(pub, "demo.hola", {"n": 1})
        ev_publish(pub, "otro.tema", "no me toca")
        ev_publish(pub, "app.update.available", {"version": "2.0.1"})
        for i in range(100):
            ev_publish(pub, "ruido.x", i)
        chan_send(pub, {"op": "pub", "topic": "Mal Tema"})
        print("error esperado:", chan_recv(pub)["error"])
        exit(0)
    a = ev_next(sub, 5000)
    b = ev_next(sub, 5000)
    print("evento:", a["topic"], a["data"], a["from"] == pid)
    print("evento:", b["topic"], b["data"], b["seq"] > a["seq"])
    print("nada más:", ev_next(sub, 300))
    waitpid(pid)
    sleep_ms(100)
    print(read_file("/var/run/eventd.stats").decode())
'''.encode("utf-8")


def test_eventd_publicar_suscribirse_y_no_bloquearse():
    img = _image()
    add_files(img, {"/bin/evdemo.py": EVDEMO})
    out = boot(img, [*elevated("svc start eventd"), "evdemo", "halt"], timeout=120)
    assert "svc: eventd arrancado" in out
    assert "evento: demo.hola {'n': 1} True" in out
    assert "evento: app.update.available {'version': '2.0.1'} True" in out
    assert "nada más: None" in out and "error esperado: tema no válido" in out
    stats = dict(l.split() for l in out.split("evdemo", 1)[1].splitlines()
                 if l.split()[:1] in (["published"], ["dropped"], ["delivered"]))
    # 103 del programa + los sys.service.* que svcd publicó al arrancar los servicios (antes
    # de que hubiera suscriptores: no se entregan ni se descartan)
    assert int(stats["published"]) >= 103
    # el suscriptor lento tiene cola para 64 mensajes: el resto se descarta, sin bloquear a nadie
    assert int(stats["dropped"]) == 103 - 64
    assert "Traceback" not in out
