"""Cuotas por proceso: memoria (medida del heap de la PVM) y CPU (setrlimit "cpu").

Se comprueban entre rodaja y rodaja (`check`), llamado por el Executor.
"""
import gc as _gc
import sys as _sys

from ..cpu.limits import DEFAULT_MEM_QUOTA, MemAccount

MEM_SCAN_EVERY = 2000000   # instrucciones entre medidas del heap de un proceso (si no reserva)
MEM_SCAN_MIN = 200         # objetos medidos por rodaja como mínimo mientras dura una medida


def _has_pymalloc():
    try:
        return _sys.getallocatedblocks() > 0
    except AttributeError:
        return False


# Señal barata de "este proceso está creando memoria" entre rodajas. Con pymalloc, los bloques
# del asignador de objetos pequeños (~48 bytes cada uno). El CPython de edk2 (UEFI) se compila
# SIN pymalloc (getallocatedblocks() es siempre 0): ahí se usan los contadores del recolector
# de basura (contenedores creados menos destruidos, ~120 bytes cada uno con su contenido).
USE_BLOCKS = _has_pymalloc()


def alloc_signal():
    """Estimación monótona (bytes) de la memoria creada; la diferencia entre dos lecturas es lo
    que creó (o liberó) el proceso que corrió entre ellas."""
    if USE_BLOCKS:
        return _sys.getallocatedblocks() * 48
    c0, c1, c2 = _gc.get_count()
    t0, t1, _ = _gc.get_threshold()
    return (c0 + c1 * t0 + c2 * t0 * t1) * 120


class Accounting(object):
    """`quota_mb`: cuota de memoria por defecto (cmdline memquota=). `exclude`: objetos
    compartidos que no cuentan (builtins). `hz`: ticks por segundo (límite de CPU).
    `kill(p)`: mata al proceso (SIGKILL). `log(msg, nivel)`."""

    def __init__(self, quota_mb, exclude, hz, kill, log):
        self.mem_quota = max(1, int(quota_mb)) << 20
        self.exclude = exclude
        self.hz = hz
        self.kill = kill
        self.log = log
        self.mem_kills = self.cpu_kills = 0

    @staticmethod
    def default_quota_mb():
        return DEFAULT_MEM_QUOTA >> 20

    def new_account(self, p):
        if p.rlimits.get("mem") is None:
            p.rlimits["mem"] = self.mem_quota
        acct = MemAccount(p.rlimits["mem"], exclude=self.exclude)
        acct.roots = lambda: (p.vm.frames, p.globals)
        return acct

    def check(self, p, executed, created):
        """Cuota de memoria y de CPU, entre rodaja y rodaja. True si el proceso muere."""
        lim = p.rlimits.get("cpu")
        if lim is not None and p.cpu_ticks >= lim * self.hz:
            self.cpu_kills += 1
            self.log("cpu: pid %d (%s) agotó su límite de CPU (%d s); se le mata"
                     % (p.pid, p.name, lim), "warn")
            self.kill(p)
            return True
        acct = p.vm.mem if p.vm is not None else None
        if acct is None:
            return False
        acct.tick(executed)
        acct.charge(created)                         # objetos pequeños creados (o liberados)
        if not acct.scanning and (acct.pending > (acct.quota >> 3) or acct._since >= MEM_SCAN_EVERY):
            acct.start((p.vm.frames, p.globals))
        # medida por partes: a la mitad del ritmo de ejecución, y x8 si la estimación ya
        # supera la cuota (que un proceso que reserva deprisa no se pase mucho antes de verse)
        budget = max(MEM_SCAN_MIN, executed >> 1)
        if acct.estimate > acct.quota:
            budget <<= 3
        if acct.scanning and acct.step(budget):
            acct.kills += 1
            self.mem_kills += 1
            self.log("memoria: pid %d (%s) supera su cuota de %d MB (medidos %d MB); se le mata"
                     % (p.pid, p.name, acct.quota >> 20, acct.used >> 20), "warn")
            self.kill(p)
            return True
        return False
