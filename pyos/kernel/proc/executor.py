"""Ejecución de procesos en la CPU: rodajas de la PVM, syscalls, fases del programa y rodaja
adaptativa. Es el camino crítico del kernel: cada cambio aquí se mide.

Colaboradores:

- `sched`, `intc` (atiende interrupciones entre rodajas), `idt` (despacho de syscalls);
- `waits`: `WaitManager`; `signals`: `SignalDelivery`; `procman`: `ProcessManager`;
- `account(p, ejecutadas, creadas)`: cuotas de memoria y CPU; True si el proceso muere;
- `alloc_signal()`: estimación monótona de memoria creada (ver `main._alloc_signal`);
- `is_halting()`.
"""
from ..cpu.vm import GuestError, VMFunction, R_BUDGET, R_EXIT, R_ERROR, R_SYSCALL
from ..interrupts import VEC_SYSCALL
from .manager import EXECED
from .process import ZOMBIE, Block, ProcessExit, Yield

SLICE_MIN = 300           # instrucciones PVM entre comprobaciones de interrupciones (mínimo)
POLLS_PER_TICK = 4        # objetivo: sondear el hardware ~4 veces por tick del reloj
SYSCALL_COST = 32         # una syscall rápida cuenta como 32 instrucciones para la rodaja


class Executor(object):
    def __init__(self, sched, intc, idt, waits, signals, procman, account, alloc_signal,
                 is_halting):
        self.sched = sched
        self.intc = intc
        self.idt = idt
        self.waits = waits
        self.signals = signals
        self.procman = procman
        self.account = account
        self.alloc_signal = alloc_signal
        self.is_halting = is_halting
        self.slice = SLICE_MIN
        self.insns_at_tick = 0
        self.clock = None                   # lo pone el kernel con kdiag=1 (/proc/latency)
        self.io = None                      # disco del kernel (IoDisk): cuenta operaciones
        self.slow = {}                      # "slice" / "account" -> (s, pid, nombre, instr.)

    def adapt_slice(self):
        """En cada IRQ del temporizador: ajusta la rodaja para sondear el hardware unas
        POLLS_PER_TICK veces por tick, según lo ejecutado desde el tick anterior."""
        if self.sched.current is not None and self.insns_at_tick:
            target = max(SLICE_MIN, self.insns_at_tick // POLLS_PER_TICK)
            self.slice = (self.slice * 3 + target) // 4
        self.insns_at_tick = 0

    def run(self, p):
        """Ejecuta `p` hasta que agote el quantum, se bloquee, muera o haya que replanificar."""
        deliver = self.signals.deliver
        # 1) reintento de una syscall bloqueada (puede devolver EINTR)
        if p.pending_syscall is not None:
            if not self.do_syscall(p, p.pending_syscall):
                return
        # 2) señales pendientes
        if p.pending_signals and deliver(p):
            return
        # 3) ejecución hasta agotar el quantum
        sched = self.sched
        signal = self.alloc_signal
        account = self.account
        clock = self.clock
        slow = self.slow
        burst = 0                          # instrucciones + syscalls desde el último sondeo
        io = self.io
        while True:
            i0, b0 = p.vm.icount, signal()
            t0 = clock() if clock is not None else 0.0
            code, val = p.vm.run(self.slice)
            self.insns_at_tick += self.slice if code == R_BUDGET else 0
            if clock is not None:
                t1 = clock()
                if t1 - t0 > slow.get("slice", (0.0,))[0]:
                    slow["slice"] = (t1 - t0, p.pid, p.name, p.vm.icount - i0)
            if code in (R_BUDGET, R_SYSCALL) and account(p, p.vm.icount - i0, signal() - b0):
                deliver(p)
                return
            if clock is not None:
                t2 = clock()
                if t2 - t1 > slow.get("account", (0.0,))[0]:
                    slow["account"] = (t2 - t1, p.pid, p.name, 0)
            if code == R_BUDGET:
                burst = 0
                self.intc.service()
                if p.pending_signals and deliver(p):
                    return
                if sched.need_resched or self.is_halting():
                    return
                continue
            if code == R_SYSCALL:
                io_ops = io.ops if io is not None else 0
                if not self.do_syscall(p, val):
                    return
                # Una syscall cuenta como SYSCALL_COST instrucciones para el presupuesto de la
                # rodaja, y si tocó el disco se sondea en seguida (puede haber tardado): un
                # proceso que solo encadenaba syscalls no agotaba nunca el presupuesto y el
                # ejecutor no sondeaba las IRQ (ni temporizador ni expropiación) mientras
                # siguiera: 4,7 s con un bucle de getpid(). Sondear tras CADA syscall lo
                # arreglaba pero cuadruplicaba el arranque de LOOK en UEFI (cada sondeo toca el
                # temporizador ACPI, el i8042, la UART y la NIC).
                burst += p.vm.icount - i0 + SYSCALL_COST
                if burst >= self.slice or (io is not None and io.ops != io_ops):
                    self.insns_at_tick += burst
                    burst = 0
                    self.intc.service()
                if p.pending_signals and deliver(p):
                    return
                if sched.need_resched or self.is_halting():
                    return
                continue
            if code == R_EXIT:
                if self.next_phase(p, val):
                    continue
                return
            if code == R_ERROR:
                self.procman.report_crash(p, val)
                self.procman.exit(p, 1)
                return

    def next_phase(self, p, value):
        """Módulo de libpy -> módulo del programa -> main(argv) -> exit."""
        if p.phase == "module":
            p.phase = "main"
            main = p.globals.get("main")
            if isinstance(main, VMFunction):
                try:
                    p.vm.frames.append(p.vm.make_frame(main, [list(p.argv)], {}))
                except TypeError as e:
                    self.procman.report_crash(p, GuestError(e, []))
                    self.procman.exit(p, 1)
                    return False
                return True
            value = 0
        status = value if isinstance(value, int) and not isinstance(value, bool) else 0
        self.procman.exit(p, status & 0xFF)
        return False

    def do_syscall(self, p, args):
        """Ejecuta la syscall atrapada. True = el proceso puede seguir corriendo."""
        p.pending_syscall = None
        p.syscalls += 1
        try:
            ret = self.idt.dispatch(VEC_SYSCALL, p, args)
        except Block as b:
            p.pending_syscall = args
            self.waits.block(p, b.wq, b.deadline, b.extra)
            return False
        except Yield:
            # sigue pendiente y el proceso sigue listo (vuelve a la cola): el kernel atiende
            # antes a las interrupciones y a los demás. El límite de CPU se mira también aquí.
            p.pending_syscall = args
            if self.account(p, 0, 0):
                self.signals.deliver(p)
            return False
        except ProcessExit as e:
            self.procman.exit(p, e.status)
            return False
        p.deadline = None             # la syscall terminó: su plazo no pasa a la siguiente
        if p.state == ZOMBIE:
            return False
        if ret is EXECED:
            return True
        p.vm.resume_with(ret)
        return True
