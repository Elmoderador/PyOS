"""Ciclo de vida de los procesos: crear (spawn), fork, exec, terminar y recoger (wait).

Colaboradores (se pasan al construirlo; este módulo no importa `main` ni `syscalls`):

- `table`: `ProcessTable`;
- `sched`: planificador (`add`, `remove`, `ticks`);
- `image`: `ImageLoader` (carga de programas, cuentas de memoria, fallos de página);
- `signals`: `SignalDelivery` (para SIGCHLD);
- `waker`: objeto con `wake(p)`, el que despierta a quien espera en una `WaitQueue`;
- `is_halting()`: True si el sistema se está apagando.

Ganchos que registra la raíz de composición:

- `release_hooks`: `f(pid)` para liberar lo que un proceso tenga en otros subsistemas
  (terminal, gráficos, subsistema Linux). Se llaman en orden de registro;
- `exited_hooks`: `f(p)` al final de la salida, antes de la comprobación de `init`.
"""
from ..cpu.vm import SyscallGate, fork_state
from ..errors import KError, KernelPanic, EAGAIN, ECHILD, EINTR, ENOMEM, EPERM
from ..mm.pmm import OutOfMemory
from .process import SIGCHLD, ZOMBIE, Block, Process, WaitQueue

EXECED = object()      # valor de retorno de exec(): la PVM ya es otra, no hay que reanudarla


class ProcessManager(object):
    def __init__(self, table, sched, image, signals, waker, is_halting):
        self.table = table
        self.sched = sched
        self.image = image
        self.signals = signals
        self.waker = waker
        self.is_halting = is_halting
        self.release_hooks = []
        self.exited_hooks = []
        self.file_caps = None    # f(path) -> frozenset de capacidades de fichero (2.0, D2)
        self.app_ceiling = None  # f(path, cwd) -> techo de capacidades del programa (4.0) o None

    # ---------------------------------------------------------------- creación
    def spawn(self, parent, path, argv, fds, cwd="/", pgid=None, image=None, lib=None, caps=None,
              uid=None, newsid=False, groups=None, limits=None):
        """pgid: None = el grupo del padre; 0 = un grupo nuevo encabezado por el hijo;
        n > 0 = el grupo n, que debe existir en la sesión del padre.
        caps: None = las del padre; un conjunto = solo esas (subconjunto de las del padre).
        uid (3.0): el usuario del hijo (quien llama ya ha comprobado `auth`); newsid: el hijo
        encabeza una sesión nueva (y su grupo). groups (3.0): grupos adicionales del hijo; al
        cambiar de uid, el grupo propio pasa a ser el del usuario (gid = uid) y, sin `groups`,
        no hay adicionales. limits (3.0): {"mem": bytes, "cpu": s} que el hijo tiene desde el
        principio (solo más bajos que los del padre; lo comprueba quien llama)."""
        self.table.check_capacity("demasiados procesos",
                                  uid if uid is not None else (parent.uid if parent is not None else None))
        if self.is_halting():
            raise KError(EAGAIN, "el sistema se está apagando")
        if pgid and (parent is None or not self.table.group(pgid, parent.sid)):
            raise KError(EPERM, "el grupo %d no existe en esta sesión" % pgid)
        p = Process(self.table.peek_pid(), parent, path, argv, cwd)
        if caps is not None:
            if not frozenset(caps) <= p.caps:
                raise KError(EPERM, "no se pueden dar capacidades que no se tienen")
            p.caps = frozenset(caps)
        if uid is not None and uid != p.uid:
            p.uid = p.gid = uid
            p.groups = ()
        if groups is not None:
            p.groups = tuple(sorted(set(groups)))
        for k, v in (limits or {}).items():
            p.rlimits[k] = v
        if newsid:
            p.sid = p.pgid = p.pid
        elif pgid == 0:
            p.pgid = p.pid
        elif pgid:
            p.pgid = pgid
        self._load(p, path, argv, image, lib)
        self._apply_file_caps(p, path)
        self.table.alloc_pid()          # el PID solo se consume si la carga ha ido bien
        p.fds = fds
        p.child_wq = WaitQueue(self.waker, "wait")
        p.start_tick = self.sched.ticks
        if parent is not None:
            parent.children.append(p)
        self.table.insert(p)
        self.sched.add(p)
        return p

    def fork(self, parent):
        self.table.check_capacity(uid=parent.uid)
        pid = self.table.alloc_pid()
        child = Process(pid, parent, parent.name, parent.argv, parent.cwd)
        try:
            child.aspace = parent.aspace.clone()
        except OutOfMemory:
            raise KError(ENOMEM)
        gate = SyscallGate(pid)
        child.vm, extra = fork_state(parent.vm, gate, [parent.globals, parent.sighandlers])
        child.vm.syscall_handler = self.image.nested_syscall(child)
        child.vm.mem = self.image.new_account(child)
        child.globals, child.sighandlers = extra
        child.aspace.fault_handler = self.image.page_fault_handler(child.aspace)
        child.phase = parent.phase
        child.image = parent.image
        child.fds = dict((fd, of.dup()) for fd, of in parent.fds.items())
        child.caps = parent.caps if pid == 1 else child.caps
        child.child_wq = WaitQueue(self.waker, "wait")
        child.start_tick = self.sched.ticks
        child.vm.resume_with(0)                 # en el hijo, fork() devuelve 0
        parent.children.append(child)
        self.table.insert(child)
        self.sched.add(child)
        return pid

    def exec(self, p, path, argv, image=None, lib=None):
        self._load(p, path, argv, image, lib)
        self._apply_file_caps(p, path)
        return EXECED

    def _apply_file_caps(self, p, path):
        """Capacidades de fichero: solo de programas del volumen de sistema verificado."""
        if self.file_caps is not None:
            extra = self.file_caps(path, p.cwd)
            if extra:
                p.caps = frozenset(p.caps | extra)
        if self.app_ceiling is not None and p.pid != 1:
            top = self.app_ceiling(path, p.cwd)
            if top is not None:
                p.caps = frozenset(c for c in p.caps if c in top)

    def _load(self, p, path, argv, image, lib):
        """Contrato con el cargador: load(p, path, argv); los bytes ya leídos y compilados por
        la syscall (2.0) se pasan solo si los hay."""
        if image is None and lib is None:
            self.image.load(p, path, argv)
        else:
            self.image.load(p, path, argv, image=image, lib=lib)

    # ---------------------------------------------------------------- fallos
    @staticmethod
    def report_crash(p, ge):
        """Escribe el traceback de una excepción no capturada del proceso en su stderr."""
        lines = ["Traceback (most recent call last):"]
        for fname, line, name in ge.tb:
            lines.append('  File "%s", line %s, in %s' % (fname, line, name))
        exc = ge.exc
        lines.append("%s: %s" % (type(exc).__name__, exc) if str(exc) else type(exc).__name__)
        of = p.fds.get(2)
        try:
            if of is not None:
                of.write(("\n".join(lines) + "\n").encode("utf-8", "replace"))
        except Exception:
            pass

    # ---------------------------------------------------------------- terminación
    def exit(self, p, status):
        if p.state == ZOMBIE:
            return
        for of in list(p.fds.values()):
            try:
                of.close()
            except KError:
                pass
        p.fds.clear()
        if p.aspace is not None:
            p.aspace.destroy()
            p.aspace = None
        p.vm = None
        p.pending_syscall = None
        if p.wq is not None:
            p.wq.remove(p)
        for q in p.extra_wqs:
            q.remove(p)
        p.extra_wqs = ()
        self.sched.remove(p)
        for hook in self.release_hooks:
            hook(p.pid)
        p.exit_status = status
        p.state = ZOMBIE
        init = self.table.get(1)
        if p.children:
            for c in p.children:
                c.parent = init if init is not p else None
                c.ppid = 1 if c.parent else 0
                if c.parent is not None:
                    init.children.append(c)
            p.children = []
            if init is not None and init is not p:
                init.child_wq.wake_all()
        if p.parent is not None:
            p.parent.child_wq.wake_all()
            self.signals.send(p.parent, SIGCHLD)
        else:
            self.table.discard(p.pid)
        for hook in self.exited_hooks:
            hook(p)
        if p.pid == 1 and not self.is_halting():
            raise KernelPanic("init terminó inesperadamente (estado %d)" % status, "init")

    def reap(self, parent, pid, nohang):
        cands = [c for c in parent.children if pid == -1 or c.pid == pid]
        if not cands:
            raise KError(ECHILD)
        for c in cands:
            if c.state == ZOMBIE:
                parent.children.remove(c)
                self.table.discard(c.pid)
                return (c.pid, c.exit_status)
        if nohang:
            return (0, 0)
        if parent.pending_signals:
            raise KError(EINTR)
        raise Block(parent.child_wq)
