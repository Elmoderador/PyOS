"""Planificador round-robin apropiativo sobre la PVM.

Cada proceso ejecuta rodajas de instrucciones; entre rodaja y rodaja el kernel
atiende las interrupciones (fronteras de instrucción). El temporizador (IRQ0)
descuenta el quantum del proceso actual; al agotarse, se expulsa de la CPU.

Prioridad (2.0): el quantum de cada turno se escala con `nice` (0..19): nice 0 recibe el
quantum entero y nice 19 un solo tick, así que su parte de CPU es proporcional y nadie se
queda sin turno.
"""
NICE_MAX = 19
from collections import deque

from .process import READY


class Scheduler(object):
    def __init__(self, quantum):
        self.quantum = quantum
        self.runq = deque()
        self.current = None
        self.need_resched = False
        self.slice_left = quantum
        self.switches = 0
        self.ticks = 0
        self.idle_ticks = 0

    def add(self, proc):
        proc.state = READY
        if proc not in self.runq:
            self.runq.append(proc)

    def remove(self, proc):
        try:
            self.runq.remove(proc)
        except ValueError:
            pass

    def tick(self, n=1):
        """Pasaron `n` ticks. Se cargan al proceso en curso (o a la CPU ociosa): tras una
        syscall larga del kernel son todos suyos, y cuentan para su límite de CPU."""
        self.ticks += n
        cur = self.current
        if cur is None:
            self.idle_ticks += n
            return
        cur.cpu_ticks += n
        self.slice_left -= n
        if self.slice_left <= 0:
            self.need_resched = True

    def quantum_for(self, p):
        return max(1, self.quantum * (NICE_MAX + 1 - p.nice) // (NICE_MAX + 1))

    def pick(self):
        """Siguiente proceso listo (round-robin) o None (CPU ociosa)."""
        if not self.runq:
            return None
        p = self.runq.popleft()
        if p is not self.current:
            self.switches += 1
            self.slice_left = self.quantum_for(p)
        self.need_resched = False
        self.current = p
        return p
