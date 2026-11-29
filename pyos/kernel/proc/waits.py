"""Esperas: bloquear un proceso en una cola, despertarlo y plazos (sleep, esperas con tiempo)."""
from ..errors import KError, EINTR
from .process import BLOCKED, Block, WaitQueue


class WaitManager(object):
    """`sched`: planificador (`add`, `remove`). `clock()`: segundos desde el arranque."""

    def __init__(self, sched, clock):
        self.sched = sched
        self.clock = clock
        self.sleep_wq = WaitQueue(self, "sleep")
        self.timed = set()                  # bloqueados con plazo en una cola que no es sleep_wq

    def block(self, p, wq, deadline=None, extra=()):
        p.state = BLOCKED
        p.wq = wq
        p.wait_channel = wq.name
        p.deadline = deadline if deadline is not None else p.deadline
        if deadline is not None and wq is not self.sleep_wq:
            self.timed.add(p)                   # espera con plazo en otra cola (p. ej. ping)
        wq.add(p)
        p.extra_wqs = tuple(q for q in extra if q is not wq)
        for q in p.extra_wqs:                   # poll(): despierta la primera que avise
            q.add(p)
        self.sched.remove(p)

    def wake(self, p):
        if p.state == BLOCKED:
            if p.wq is not None:
                p.wq.remove(p)
            for q in p.extra_wqs:
                q.remove(p)
            p.extra_wqs = ()
            p.wq = None
            p.wait_channel = ""
            self.sched.add(p)

    def sleep(self, p, ms):
        """Duerme `ms` milisegundos. La syscall se reintenta tras cada despertar (Block);
        una señal pendiente la corta con EINTR."""
        now = self.clock()
        if p.deadline is None:
            p.deadline = now + ms / 1000.0
        if now >= p.deadline:
            p.deadline = None
            return 0
        if p.pending_signals:
            p.deadline = None
            raise KError(EINTR)
        raise Block(self.sleep_wq, p.deadline)

    def expire(self):
        """Despierta a quien haya cumplido su plazo. Lo llama la IRQ del temporizador."""
        if self.sleep_wq.waiters or self.timed:
            t = self.clock()
            for p in list(self.sleep_wq.waiters):
                if p.deadline is not None and p.deadline <= t:
                    self.wake(p)
            for p in list(self.timed):
                if p.state != BLOCKED or p.deadline is None:
                    self.timed.discard(p)
                elif p.deadline <= t:
                    self.timed.discard(p)
                    self.wake(p)
