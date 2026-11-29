"""Subsistema Linux (modo alojado): propiedad de los procesos y topes de recursos."""
import pytest

from pyos.kernel import linuxsub as lx
from pyos.kernel.errors import KError, EAGAIN, EBADF, EPERM
from pyos.kernel.proc.process import Block, Process


class _Bridge(object):
    def __init__(self):
        self.n = 0
        self.alive = {}
        self.killed = []
        self.out = {}

    def info(self):
        return {"distro": "test"}

    def spawn(self, argv):
        self.n += 1
        self.alive[self.n] = None
        self.out[self.n] = [b"", False]
        return self.n

    def host_pid(self, h):
        return 1000 + h

    def argv(self, h):
        return ["x"]

    def read(self, h, n):
        data, eof = self.out[h]
        self.out[h] = [b"", eof]
        return data, eof

    def write(self, h, data):
        return len(data)

    def close_stdin(self, h):
        pass

    def status(self, h):
        return self.alive.get(h)

    def forget(self, h):
        self.alive.pop(h, None)

    def kill(self, h):
        self.killed.append(h)
        self.alive[h] = -9

    def poll(self):
        return False


class _K(object):
    def __init__(self):
        self.logs = []

    def log(self, msg, level="info"):
        self.logs.append(msg)

    def wake(self, p):
        pass


def _sub():
    return lx.LinuxSubsystem(_K(), _Bridge())


def test_sin_kernel_linux_no_disponible():
    sub = lx.LinuxSubsystem(_K(), None)
    assert sub.available()["available"] is False
    with pytest.raises(KError):
        sub.spawn(Process(1, None, "a"), ["true"])
    assert "no disponible" in sub.listing()


def test_solo_el_dueno_y_sus_descendientes_usan_el_handle():
    sub = _sub()
    a = Process(10, None, "a")
    child = Process(11, a, "hijo")
    other = Process(12, None, "otro")
    h = sub.spawn(a, ["cat"])
    assert sub.write(child, h, b"hola") == 4
    with pytest.raises(KError) as e:
        sub.write(other, h, b"x")
    assert e.value.errno == EPERM
    with pytest.raises(KError) as e:
        sub.read(a, 999, 10)
    assert e.value.errno == EBADF


def test_lectura_bloquea_y_eof():
    sub = _sub()
    a = Process(10, None, "a")
    h = sub.spawn(a, ["cat"])
    with pytest.raises(Block):
        sub.read(a, h, 10)
    sub.bridge.out[h] = [b"datos", False]
    assert sub.read(a, h, 10) == b"datos"
    sub.bridge.out[h] = [b"", True]
    assert sub.read(a, h, 10) == b""


def test_wait_y_release():
    sub = _sub()
    a = Process(10, None, "a")
    h = sub.spawn(a, ["sleep", "9"])
    assert sub.wait(a, h, nohang=True) == -1
    a.pending_signals.append(2)
    with pytest.raises(KError):
        sub.wait(a, h)
    h2 = sub.spawn(a, ["sleep", "9"])
    sub.release(10)
    assert set(sub.bridge.killed) == {h, h2} and sub.owner == {}


def test_topes_por_proceso_y_globales():
    sub = _sub()
    a = Process(10, None, "a")
    for _ in range(lx.LX_PER_PROC):
        sub.spawn(a, ["true"])
    with pytest.raises(KError) as e:
        sub.spawn(a, ["true"])
    assert e.value.errno == EAGAIN
    pid = 100
    while len(sub.owner) < lx.LX_MAX:
        sub.spawn(Process(pid, None, "p"), ["true"])
        pid += 1
    with pytest.raises(KError) as e:
        sub.spawn(Process(pid + 1, None, "nuevo"), ["true"])
    assert e.value.errno == EAGAIN
    assert sub.bridge.n == lx.LX_MAX                 # ninguno de más llegó al anfitrión
    # al recoger uno, vuelve a haber sitio
    h = next(iter(sub.owner))
    sub.bridge.alive[h] = 0
    owner = sub.owner[h]
    proc = Process(owner, None, "dueño")
    assert sub.wait(proc, h) == 0
    sub.spawn(Process(pid + 2, None, "otro"), ["true"])


def test_listado():
    sub = _sub()
    a = Process(10, None, "a")
    sub.spawn(a, ["cat"])
    assert "HANDLE" in sub.listing() and "vivo" in sub.listing()
