"""Contratos de los subsistemas de procesos extraídos de main.py (sin arrancar la máquina)."""
import pytest

from pyos.kernel.errors import KError, KernelPanic, EAGAIN, ECHILD, EINTR
from pyos.kernel.proc.manager import EXECED, ProcessManager
from pyos.kernel.proc.process import (BLOCKED, READY, SIGCHLD, SIGINT, SIGKILL, SIGTERM, ZOMBIE,
                                      Block, Process)
from pyos.kernel.proc.signals import SignalDelivery
from pyos.kernel.proc.table import ProcessTable


# ---------------------------------------------------------------- dobles de prueba
class FakeSched(object):
    def __init__(self):
        self.runq, self.ticks, self.log = [], 7, []

    def add(self, p):
        p.state = READY
        self.log.append(("add", p.pid))
        if p not in self.runq:
            self.runq.append(p)

    def remove(self, p):
        self.log.append(("remove", p.pid))
        if p in self.runq:
            self.runq.remove(p)


class FakeImage(object):
    def __init__(self, fail=None):
        self.fail = fail
        self.loaded = []

    def load(self, p, path, argv):
        if self.fail is not None:
            raise self.fail
        self.loaded.append((p.pid, path))
        p.name, p.argv = path.rsplit("/", 1)[-1], list(argv)


class FakeFile(object):
    def __init__(self):
        self.closed = 0
        self.written = b""

    def close(self):
        self.closed += 1

    def write(self, data):
        self.written += data


class FakeAspace(object):
    destroyed = False

    def destroy(self):
        self.destroyed = True


class Env(object):
    """Kernel mínimo: mismas piezas que conecta Kernel._boot()."""

    def __init__(self, halting=False, image=None):
        self.halting = halting
        self.table = ProcessTable(max_procs=3)
        self.sched = FakeSched()
        self.image = image or FakeImage()
        self.woken = []
        self.signals = SignalDelivery(self.wake, lambda p, s: self.pm.exit(p, s))
        self.pm = ProcessManager(self.table, self.sched, self.image, self.signals, self,
                                 lambda: self.halting)
        self.released, self.exited = [], []
        self.pm.release_hooks.extend((lambda pid: self.released.append(("a", pid)),
                                      lambda pid: self.released.append(("b", pid))))
        self.pm.exited_hooks.append(self.exited.append)

    def wake(self, p):
        self.woken.append(p.pid)
        if p.state == BLOCKED:
            p.state = READY

    def spawn(self, parent=None, path="/bin/x.py"):
        return self.pm.spawn(parent, path, [path], {})


# ---------------------------------------------------------------- ProcessTable
def test_tabla_pids_crecientes_y_limite_de_vivos():
    t = ProcessTable(max_procs=2)
    assert (t.alloc_pid(), t.alloc_pid(), t.peek_pid()) == (1, 2, 3)
    a, b = Process(1, None, "a"), Process(2, None, "b")
    t.insert(a)
    t.insert(b)
    assert t.forks == 2 and t.get(1) is a
    with pytest.raises(KError) as e:
        t.check_capacity("demasiados procesos")
    assert e.value.errno == EAGAIN and e.value.args[1] == "demasiados procesos"
    b.state = ZOMBIE                     # los zombis no cuentan
    t.check_capacity()
    t.discard(2)
    t.discard(99)                        # no existe: sin error
    assert list(t.procs) == [1]


# ---------------------------------------------------------------- SignalDelivery
def _proc(pid=5, state=READY):
    p = Process(pid, None, "p")
    p.state = state
    return p


def test_senales_reglas_de_envio():
    woken, sd = [], None
    sd = SignalDelivery(woken.append, lambda p, s: None)
    p = _proc()
    sd.send(p, SIGCHLD)                  # ignorada por defecto: ni se encola
    assert p.pending_signals == []
    sd.send(p, SIGTERM)
    sd.send(p, SIGTERM)                  # sin duplicados
    assert p.pending_signals == [SIGTERM] and woken == []
    p.sighandlers[SIGINT] = "ignore"
    sd.send(p, SIGINT)
    p.sighandlers[SIGKILL] = "ignore"    # SIGKILL no se puede ignorar
    sd.send(p, SIGKILL)
    assert p.pending_signals == [SIGTERM, SIGKILL]
    b = _proc(6, BLOCKED)
    sd.send(b, SIGTERM)                  # un proceso bloqueado se despierta
    assert woken == [b]
    for q in (_proc(0), _proc(7, ZOMBIE)):   # pid 0 y zombis: nada
        sd.send(q, SIGTERM)
        assert q.pending_signals == []


def test_senales_entrega_sigkill_primero_y_estado_128_mas_senal():
    dead = []
    sd = SignalDelivery(lambda p: None, lambda p, s: dead.append((p.pid, s)))
    p = _proc()
    p.pending_signals = [SIGTERM, SIGKILL]
    assert sd.deliver(p) is True
    assert dead == [(5, 128 + SIGKILL)] and p.pending_signals == [SIGTERM]


def test_senales_entrega_a_manejador_e_ignoradas():
    frames = []

    class VM(object):
        def __init__(self):
            self.frames = frames

        def make_frame(self, h, args, kw):
            if h == "roto":
                raise TypeError("aridad")
            return type("F", (), {"h": h, "args": args})()

    dead = []
    sd = SignalDelivery(lambda p: None, lambda p, s: dead.append(s))
    p = _proc()
    p.vm = VM()
    p.sighandlers = {SIGTERM: "manejador", SIGINT: "ignore"}
    p.pending_signals = [SIGINT, SIGTERM]
    assert sd.deliver(p) is False
    assert len(frames) == 1 and frames[0].args == [SIGTERM] and frames[0].mode == "signal"
    p.sighandlers[SIGTERM] = "roto"      # el manejador no admite la señal: muere
    p.pending_signals = [SIGTERM]
    assert sd.deliver(p) is True and dead == [128 + SIGTERM]


# ---------------------------------------------------------------- ProcessManager
def test_spawn_registra_planifica_y_cuelga_del_padre():
    env = Env()
    parent = env.spawn()
    child = env.spawn(parent, "/bin/hijo.py")
    assert (parent.pid, child.pid) == (1, 2)
    assert child in parent.children and child.parent is parent
    assert env.table.get(2) is child and env.table.forks == 2
    assert child.state == READY and child.start_tick == 7
    assert child.child_wq.kernel is env              # las colas despiertan vía el waker


def test_spawn_fallido_no_consume_pid_ni_deja_rastro():
    env = Env(image=FakeImage(fail=KError(2, "no existe")))
    with pytest.raises(KError):
        env.spawn()
    assert env.table.peek_pid() == 1 and env.table.procs == {} and env.sched.runq == []


def test_spawn_rechazado_al_apagar_y_por_limite():
    env = Env(halting=True)
    with pytest.raises(KError) as e:
        env.spawn()
    assert e.value.errno == EAGAIN and "apagando" in e.value.args[1]
    env = Env()
    for _ in range(3):
        env.spawn()
    with pytest.raises(KError) as e:
        env.spawn()
    assert e.value.errno == EAGAIN


def test_exec_devuelve_el_marcador():
    env = Env()
    p = env.spawn()
    assert env.pm.exec(p, "/bin/otro.py", ["otro"]) is EXECED and p.name == "otro.py"


def test_exit_libera_reparenta_y_avisa_al_padre():
    env = Env()
    init = env.spawn()
    padre = env.spawn(init)
    nieto = env.spawn(padre)
    f = FakeFile()
    padre.fds = {0: f, 1: f}
    padre.aspace = FakeAspace()
    aspace = padre.aspace
    env.pm.exit(padre, 3)
    assert padre.state == ZOMBIE and padre.exit_status == 3
    assert f.closed == 2 and padre.fds == {} and aspace.destroyed and padre.vm is None
    assert env.released == [("a", padre.pid), ("b", padre.pid)]    # en orden de registro
    assert env.exited == [padre]
    assert nieto.parent is init and nieto.ppid == 1 and nieto in init.children
    assert SIGCHLD not in init.pending_signals       # SIGCHLD se ignora por defecto
    assert env.table.get(padre.pid) is padre        # sigue en la tabla hasta el wait
    env.pm.exit(padre, 9)                            # segunda vez: no hace nada
    assert padre.exit_status == 3 and len(env.exited) == 1


def test_exit_sin_padre_sale_de_la_tabla():
    env = Env()
    env.spawn()
    huerfano = env.spawn()
    env.pm.exit(huerfano, 0)
    assert env.table.get(huerfano.pid) is None


def test_exit_de_init_es_panico_salvo_al_apagar():
    env = Env()
    init = env.spawn()
    with pytest.raises(KernelPanic):
        env.pm.exit(init, 1)
    env = Env()
    init = env.spawn()
    env.halting = True
    env.pm.exit(init, 0)
    assert init.state == ZOMBIE


def test_reap_casos():
    env = Env()
    init = env.spawn()
    with pytest.raises(KError) as e:
        env.pm.reap(init, -1, False)
    assert e.value.errno == ECHILD
    hijo = env.spawn(init)
    assert env.pm.reap(init, -1, True) == (0, 0)                 # WNOHANG, sigue vivo
    with pytest.raises(Block) as b:
        env.pm.reap(init, hijo.pid, False)
    assert b.value.wq is init.child_wq
    init.pending_signals.append(SIGTERM)
    with pytest.raises(KError) as e:
        env.pm.reap(init, -1, False)
    assert e.value.errno == EINTR
    env.pm.exit(hijo, 4)
    assert env.pm.reap(init, hijo.pid, False) == (hijo.pid, 4)
    assert hijo not in init.children and env.table.get(hijo.pid) is None


def test_report_crash_escribe_en_stderr():
    p = _proc()
    err = FakeFile()
    p.fds = {2: err}
    ge = type("GE", (), {"tb": [("/bin/x.py", 3, "main")], "exc": ValueError("malo")})()
    ProcessManager.report_crash(p, ge)
    assert err.written.decode() == ('Traceback (most recent call last):\n'
                                    '  File "/bin/x.py", line 3, in main\nValueError: malo\n')


# ---------------------------------------------------------------- WaitManager
from pyos.kernel.proc.process import WaitQueue      # noqa: E402
from pyos.kernel.proc.waits import WaitManager      # noqa: E402


def _waits(now):
    sched = FakeSched()
    return WaitManager(sched, lambda: now[0]), sched


def test_bloquear_y_despertar_con_varias_colas():
    now = [0.0]
    w, sched = _waits(now)
    p = _proc()
    sched.add(p)
    a, b = WaitQueue(w, "a"), WaitQueue(w, "b")
    w.block(p, a, extra=(a, b))              # poll() en a y b; a no se duplica
    assert p.state == BLOCKED and p.wait_channel == "a" and p not in sched.runq
    assert a.waiters == [p] and b.waiters == [p] and p.extra_wqs == (b,)
    b.wake_all()                             # avisa la segunda cola: sale de las dos
    assert p.state == READY and a.waiters == [] and p.wq is None and p.wait_channel == ""
    w.wake(p)                                # despertar a quien no está bloqueado: nada
    assert sched.runq.count(p) == 1


def test_sleep_plazo_reintento_y_eintr():
    now = [10.0]
    w, sched = _waits(now)
    p = _proc()
    with pytest.raises(Block) as e:
        w.sleep(p, 500)
    assert e.value.wq is w.sleep_wq and p.deadline == 10.5
    w.block(p, e.value.wq, e.value.deadline)
    now[0] = 10.4
    w.expire()
    assert p.state == BLOCKED                # aún no
    now[0] = 10.5
    w.expire()
    assert p.state == READY
    assert w.sleep(p, 500) == 0 and p.deadline is None     # el reintento termina
    q = _proc(6)
    with pytest.raises(Block):
        w.sleep(q, 1000)
    q.pending_signals.append(SIGTERM)
    with pytest.raises(KError) as e:
        w.sleep(q, 1000)
    assert e.value.errno == EINTR and q.deadline is None


def test_esperas_con_plazo_en_otra_cola():
    now = [0.0]
    w, sched = _waits(now)
    p, q = _proc(1), _proc(2)
    wq = WaitQueue(w, "ping")
    w.block(p, wq, deadline=1.0)
    w.block(q, wq, deadline=5.0)
    assert w.timed == {p, q}
    now[0] = 2.0
    w.expire()
    assert p.state == READY and q.state == BLOCKED and w.timed == {q}
    wq.wake_all()                            # despertado por la cola antes del plazo
    w.expire()
    assert w.timed == set()                  # se limpia en la siguiente expiración


# ---------------------------------------------------------------- Executor
from pyos.kernel.proc import executor as ex   # noqa: E402


class _Sched(object):
    def __init__(self, current=None):
        self.current = current
        self.need_resched = False


def _executor(**kw):
    calls = []

    class PM(object):
        def exit(self, p, st):
            calls.append(("exit", st))
            p.state = ZOMBIE

        def report_crash(self, p, ge):
            calls.append(("crash", type(ge.exc).__name__))

    base = dict(sched=_Sched(object()), intc=None, idt=None, waits=None, signals=None,
                procman=PM(), account=None, alloc_signal=None, is_halting=lambda: False)
    base.update(kw)
    return ex.Executor(**base), calls


def test_rodaja_adaptativa():
    e, _ = _executor()
    assert e.slice == ex.SLICE_MIN
    e.insns_at_tick = 40000                  # 4 sondeos por tick -> objetivo 10000
    e.adapt_slice()
    assert e.slice == (ex.SLICE_MIN * 3 + 10000) // 4 and e.insns_at_tick == 0
    e2, _ = _executor(sched=_Sched(None))    # CPU ociosa: no se toca
    e2.insns_at_tick = 40000
    e2.adapt_slice()
    assert e2.slice == ex.SLICE_MIN and e2.insns_at_tick == 0


def test_fases_modulo_main_y_estado_de_salida():
    e, calls = _executor()
    p = _proc()
    p.phase, p.globals = "module", {}        # sin main(): termina con 0
    assert e.next_phase(p, None) is False and calls == [("exit", 0)]
    calls[:] = []
    p = _proc()
    p.phase = "main"
    e.next_phase(p, 300)                     # estado & 0xFF
    q = _proc(6)
    q.phase = "main"
    e.next_phase(q, True)                    # un bool no es un estado
    assert calls == [("exit", 300 & 0xFF), ("exit", 0)]


def test_syscall_bloqueante_se_reintenta_y_exit():
    blocked = []

    class W(object):
        def block(self, p, wq, deadline, extra):
            blocked.append((wq, deadline, extra))

    class IDT(object):
        def __init__(self, exc=None, ret=None):
            self.exc, self.ret = exc, ret

        def dispatch(self, vec, p, args):
            if self.exc is not None:
                raise self.exc
            return self.ret

    wq = object()
    e, calls = _executor(idt=IDT(Block(wq, 3.0)), waits=W())
    p = _proc()
    assert e.do_syscall(p, (35, 1)) is False
    assert p.pending_syscall == (35, 1) and blocked == [(wq, 3.0, ())] and p.syscalls == 1
    e, calls = _executor(idt=IDT(ProcessExitFor(7)))
    assert e.do_syscall(_proc(), (0,)) is False and calls == [("exit", 7)]
    e, _ = _executor(idt=IDT(ret=EXECED))
    assert e.do_syscall(_proc(), (5,)) is True    # exec: la PVM ya es otra


def ProcessExitFor(status):
    from pyos.kernel.proc.process import ProcessExit
    return ProcessExit(status)
