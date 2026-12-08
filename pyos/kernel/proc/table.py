"""Tabla de procesos: PID, límite de procesos vivos y contador de creaciones.

No conoce al kernel: es una estructura de datos con sus reglas.
"""
from ..errors import KError, EAGAIN
from .process import ZOMBIE

MAX_PROCS = 64
# 4.0.0 (auditoría, A13): las cuentas de personas (uid >= USER_UID_MIN) no pueden llenar la
# tabla: cada una tiene como mucho UID_MAX_PROCS procesos vivos y, entre todas, quedan siempre
# SYSTEM_RESERVE huecos para los servicios, login y authd.
USER_UID_MIN = 1000
UID_MAX_PROCS = 32
SYSTEM_RESERVE = 12


class ProcessTable(object):
    def __init__(self, max_procs=MAX_PROCS):
        self.max_procs = max_procs
        self.procs = {}            # pid -> Process. Mismo objeto durante toda la vida del kernel.
        self.next_pid = 1
        self.forks = 0             # procesos creados (spawn + fork), para /proc/stat

    def alive_count(self):
        return len([q for q in self.procs.values() if q.state != ZOMBIE])

    def check_capacity(self, msg=None, uid=None):
        """KError(EAGAIN) si ya hay `max_procs` procesos vivos (los zombis no cuentan) o, para
        un proceso de persona (uid), si ese uid o todas las personas juntas llegan a su límite."""
        alive = [q for q in self.procs.values() if q.state != ZOMBIE]
        full = len(alive) >= self.max_procs
        if not full and uid is not None and uid >= USER_UID_MIN:
            users = [q for q in alive if getattr(q, "uid", 0) >= USER_UID_MIN]
            full = (sum(1 for q in users if q.uid == uid) >= UID_MAX_PROCS
                    or len(users) >= self.max_procs - SYSTEM_RESERVE)
        if full:
            raise KError(EAGAIN, msg) if msg is not None else KError(EAGAIN)

    def peek_pid(self):
        return self.next_pid

    def alloc_pid(self):
        pid = self.next_pid
        self.next_pid += 1
        return pid

    def insert(self, p):
        self.procs[p.pid] = p
        self.forks += 1

    def get(self, pid):
        return self.procs.get(pid)

    def group(self, pgid, sid=None):
        """Procesos vivos del grupo `pgid` (de la sesión `sid`, si se da)."""
        return [q for q in self.procs.values() if q.pgid == pgid and q.state != ZOMBIE
                and (sid is None or q.sid == sid)]

    def discard(self, pid):
        self.procs.pop(pid, None)
