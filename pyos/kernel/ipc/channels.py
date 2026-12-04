"""Canales con nombre: mensajes estructurados entre procesos (ARCHITECTURE_V2 §4.2).

Un proceso escucha en un nombre (`listen`) y los demás se conectan por nombre (`connect`).
Cada conexión es un par de extremos con una cola acotada por sentido. Los extremos son
ficheros abiertos (`FileOps`): se esperan con poll(), se heredan en fork() y se cierran al
morir el proceso, como las tuberías.

Los mensajes son solo datos planos (None, bool, int, float, str, bytes, list, tuple y dict
con claves str), del tipo exacto: nunca una subclase ni un objeto del usuario. El kernel los
copia al enviarlos, así que el receptor nunca comparte objetos con el emisor.

Memoria: lo que está en cola se descuenta del proceso que lo envió (como mucho
SENDER_MAX_BYTES; al llegar, su envío espera a que se consuma) y de un total del sistema
(TOTAL_MAX_BYTES; al llegar, ENOBUFS). Se devuelve al recibir el mensaje o al cerrarse el
extremo que lo iba a recibir.

Registro de nombres: el primero que lo pide. Restringir quién puede registrar cada nombre
depende de la decisión D2 (capacidades `ipc.register:<n>`) y no se aplica todavía.
"""
from collections import deque

from ..errors import (KError, EAGAIN, EBADF, EINTR, EINVAL, ENOENT, EPIPE, EADDRINUSE, EMSGSIZE,
                      ENOBUFS)
from ..fs.vfs import O_NONBLOCK, FileOps
from ..proc.process import Block, WaitQueue

NAME_MAX = 64
NAME_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789._-")
MSG_MAX_BYTES = 64 * 1024     # tamaño estimado de un mensaje
MSG_MAX_DEPTH = 32
MSG_MAX_NODES = 4096
QUEUE_MAX_MSGS = 64           # por sentido de una conexión
QUEUE_MAX_BYTES = 256 * 1024
BACKLOG_MAX = 16              # conexiones pendientes de accept()
SENDER_MAX_BYTES = 1 << 20    # mensajes en cola enviados por un mismo proceso (entre todos sus canales)
TOTAL_MAX_BYTES = 8 << 20     # todos los mensajes en cola del sistema

_SCALAR = 16                  # coste estimado de un escalar o de la cabecera de un contenedor


def check_name(name):
    if (type(name) is not str or not 0 < len(name) <= NAME_MAX or not set(name) <= NAME_CHARS
            or not name[0].isalnum()):
        raise KError(EINVAL, "nombre de canal no válido")
    return name


def copy_message(obj):
    """Copia profunda de un mensaje de datos planos. Devuelve (copia, bytes estimados).
    KError(EINVAL) si contiene algo que no es un dato plano; KError(EMSGSIZE) si se pasa de
    los límites."""
    state = [0, 0]                       # bytes, nodos

    def charge(n):
        state[0] += n
        state[1] += 1
        if state[0] > MSG_MAX_BYTES or state[1] > MSG_MAX_NODES:
            raise KError(EMSGSIZE, "mensaje demasiado grande")

    def cp(o, depth):
        if depth > MSG_MAX_DEPTH:
            raise KError(EMSGSIZE, "mensaje demasiado anidado")
        t = type(o)
        if o is None or t is bool or t is float:
            charge(_SCALAR)
            return o
        if t is int:
            charge(_SCALAR + o.bit_length() // 8)
            return o
        if t is str:
            if len(o) > MSG_MAX_BYTES:
                raise KError(EMSGSIZE, "mensaje demasiado grande")
            charge(_SCALAR + len(o.encode("utf-8", "surrogatepass")))
            return o
        if t is bytes or t is bytearray:
            charge(_SCALAR + len(o))
            return bytes(o)
        if t is list or t is tuple:
            charge(_SCALAR)
            items = [cp(x, depth + 1) for x in o]
            return items if t is list else tuple(items)
        if t is dict:
            charge(_SCALAR)
            out = {}
            for k, v in o.items():
                if type(k) is not str:
                    raise KError(EINVAL, "las claves de un mensaje deben ser str")
                out[cp(k, depth + 1)] = cp(v, depth + 1)
            return out
        raise KError(EINVAL, "un mensaje solo puede contener datos planos")

    return cp(obj, 0), state[0]


class _Link(object):
    """Conexión entre dos extremos: dos colas (una por sentido) y una cola de espera común."""

    def __init__(self, registry, name):
        self.registry = registry
        self.name = name
        self.queues = (deque(), deque())       # mensajes hacia el extremo 0 y hacia el 1
        self.bytes = [0, 0]
        self.closed = [False, False]
        self.pids = [0, 0]
        self.creds = [None, None]               # 3.0 (E14): credenciales selladas al conectar
        self.wq = WaitQueue(registry.waker, "chan:" + name)

    def drop(self, side):
        """Descarta lo que queda en la cola hacia `side` y devuelve su memoria."""
        q = self.queues[side]
        while q:
            _, size, sender = q.popleft()
            self.registry.refund(sender, size)
        self.bytes[side] = 0


class Endpoint(FileOps):
    seekable = False

    def __init__(self, link, side):
        self.link = link
        self.side = side

    @property
    def peer_pid(self):
        return self.link.pids[1 - self.side]

    @property
    def peer_cred(self):
        """{"pid", "uid", "sid", "caps"} del otro extremo tal como eran al conectar (o None)."""
        return self.link.creds[1 - self.side]

    def _peer_closed(self):
        return self.link.closed[1 - self.side]

    def send(self, of, p, msg):
        link, peer = self.link, 1 - self.side
        if self._peer_closed():
            raise KError(EPIPE, "el otro extremo cerró el canal")
        data, size = copy_message(msg)
        q = link.queues[peer]
        reg = link.registry
        if reg.total + size > TOTAL_MAX_BYTES:
            raise KError(ENOBUFS, "no queda memoria para mensajes en cola")
        if (len(q) >= QUEUE_MAX_MSGS or link.bytes[peer] + size > QUEUE_MAX_BYTES
                or reg.by_pid.get(p.pid, 0) + size > SENDER_MAX_BYTES):
            if of.flags & O_NONBLOCK:
                raise KError(EAGAIN)
            if p.pending_signals:
                raise KError(EINTR)
            raise Block(link.wq if reg.by_pid.get(p.pid, 0) + size <= SENDER_MAX_BYTES
                        else reg.sender_wq(p.pid))
        q.append((data, size, p.pid))
        link.bytes[peer] += size
        reg.charge(p.pid, size)
        link.wq.wake_all()
        return 0

    def recv(self, of, p):
        """Siguiente mensaje, o (False, None) si el otro extremo cerró y no queda nada."""
        link, me = self.link, self.side
        q = link.queues[me]
        if not q:
            if self._peer_closed():
                return False, None
            if of.flags & O_NONBLOCK:
                raise KError(EAGAIN)
            if p.pending_signals:
                raise KError(EINTR)
            raise Block(link.wq)
        data, size, sender = q.popleft()
        link.bytes[me] -= size
        link.registry.refund(sender, size)
        link.wq.wake_all()
        return True, data

    def poll(self, of):
        link, me, peer = self.link, self.side, 1 - self.side
        readable = bool(link.queues[me]) or link.closed[peer]
        writable = link.closed[peer] or (len(link.queues[peer]) < QUEUE_MAX_MSGS
                                         and link.bytes[peer] < QUEUE_MAX_BYTES)
        return readable, writable, link.wq

    def close(self, of):
        self.link.closed[self.side] = True
        self.link.drop(self.side)            # nadie va a leer lo que venía hacia este extremo
        self.link.wq.wake_all()


class Listener(FileOps):
    seekable = False

    def __init__(self, registry, name, pid):
        self.registry = registry
        self.name = name
        self.pid = pid
        self.cred = None                         # 3.0: credenciales del que escucha
        self.backlog = deque()
        self.open = True
        self.wq = WaitQueue(registry.waker, "chan-listen:" + name)

    def accept(self, of, p):
        if not self.backlog:
            if of.flags & O_NONBLOCK:
                raise KError(EAGAIN)
            if p.pending_signals:
                raise KError(EINTR)
            raise Block(self.wq)
        return self.backlog.popleft()

    def poll(self, of):
        return bool(self.backlog), False, self.wq

    def close(self, of):
        self.open = False
        self.registry.unregister(self)
        while self.backlog:                       # conexiones nunca aceptadas: el cliente ve EOF
            self.backlog.popleft().close(None)


class ChannelRegistry(object):
    """`waker`: objeto con `wake(p)` para las colas de espera."""

    def __init__(self, waker):
        self.waker = waker
        self.names = {}
        self.total = 0
        self.by_pid = {}                     # pid emisor -> bytes en cola
        self._sender_wqs = {}

    def charge(self, pid, size):
        self.total += size
        self.by_pid[pid] = self.by_pid.get(pid, 0) + size

    def refund(self, pid, size):
        self.total -= size
        left = self.by_pid.get(pid, 0) - size
        if left > 0:
            self.by_pid[pid] = left
        else:
            self.by_pid.pop(pid, None)
        wq = self._sender_wqs.get(pid)
        if wq is not None:
            wq.wake_all()
            if not wq.waiters:
                del self._sender_wqs[pid]

    def sender_wq(self, pid):
        """Cola en la que espera un emisor que ha llegado a SENDER_MAX_BYTES."""
        wq = self._sender_wqs.get(pid)
        if wq is None:
            wq = self._sender_wqs[pid] = WaitQueue(self.waker, "chan-mem")
        return wq

    def listen(self, name, pid):
        check_name(name)
        if name in self.names:
            raise KError(EADDRINUSE, "el canal '%s' ya está registrado" % name)
        lst = Listener(self, name, pid)
        self.names[name] = lst
        return lst

    def unregister(self, lst):
        if self.names.get(lst.name) is lst:
            del self.names[lst.name]

    def connect(self, name, pid, cred=None):
        lst = self.names.get(check_name(name))
        if lst is None:
            raise KError(ENOENT, "no hay ningún servicio en el canal '%s'" % name)
        if len(lst.backlog) >= BACKLOG_MAX:
            raise KError(EAGAIN, "el canal '%s' tiene demasiadas conexiones pendientes" % name)
        link = _Link(self, name)
        link.pids = [pid, lst.pid]
        link.creds = [cred, lst.cred]
        client, server = Endpoint(link, 0), Endpoint(link, 1)
        lst.backlog.append(server)
        lst.wq.wake_all()
        return client

    def listing(self):
        return [(name, lst.pid, len(lst.backlog)) for name, lst in sorted(self.names.items())]


def endpoint_of(of):
    if not isinstance(of.ops, Endpoint):
        raise KError(EBADF, "no es un canal")
    return of.ops


def listener_of(of):
    if not isinstance(of.ops, Listener):
        raise KError(EBADF, "no es un canal en escucha")
    return of.ops
