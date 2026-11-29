"""Envío y entrega de señales a procesos de la PVM."""
from .process import BLOCKED, IGNORED_BY_DEFAULT, SIGKILL, ZOMBIE


class SignalDelivery(object):
    """`wake(p)` despierta un proceso bloqueado; `terminate(p, status)` lo termina."""

    def __init__(self, wake, terminate):
        self.wake = wake
        self.terminate = terminate

    def send(self, p, sig):
        if p.state == ZOMBIE or p.pid == 0:
            return
        h = p.sighandlers.get(sig)
        if sig != SIGKILL and (h == "ignore" or (h is None and sig in IGNORED_BY_DEFAULT)):
            return
        if sig not in p.pending_signals:
            p.pending_signals.append(sig)
        if p.state == BLOCKED:
            self.wake(p)

    def deliver(self, p):
        """Entrega las señales pendientes. True si el proceso ha muerto."""
        while p.pending_signals:
            sig = SIGKILL if SIGKILL in p.pending_signals else p.pending_signals[0]
            p.pending_signals.remove(sig)
            h = p.sighandlers.get(sig)
            if sig == SIGKILL or h is None:
                if sig in IGNORED_BY_DEFAULT:
                    continue
                self.terminate(p, 128 + sig)
                return True
            if h == "ignore":
                continue
            try:
                f = p.vm.make_frame(h, [sig], {})
            except TypeError:
                self.terminate(p, 128 + sig)
                return True
            f.mode = "signal"
            p.vm.frames.append(f)
        return False
