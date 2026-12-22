"""Kernel de PyOS: un solo hilo, procesos sobre la CPU virtual PVM."""
import sys
import traceback
from collections import deque

from . import anchors, caps, syscalls
from .update.manager import UpdateManager
from .crypto.jobs import CryptoJobs
from .drivers.chardevs import DiskDevice, NullDevice, RandomDevice, ZeroDevice
from .drivers.devices import DeviceManager
from .drivers.ps2kbd import PS2Keyboard
from .drivers.tty import TTY
from .kcfs import Kcfs
from .procinfo import ProcInfo
from .errors import KError, KernelPanic, EAGAIN, EIO, ENOEXEC, ENOMEM, ESRCH
from .fs.buffercache import BufferCache
from .fs.cryptvol import BootConsole, CryptVolume, PowerOffRequest
from .crypto.volcrypt import CryptDisk, CryptError
from .fs.devfs import DevFS
from .fs.procfs import ProcFS
from .fs.verity import VerityDisk
from .fs.volumes import mount_v2
from .fs.pyfs import BLOCK, PyFS
from .fs.vfs import O_CREAT, O_RDONLY, O_RDWR, O_TRUNC, O_WRONLY, VFS
from .ipc.channels import ChannelRegistry
from .interrupts import IDT, VEC_PAGE_FAULT, VEC_SYSCALL, InterruptController
from .klog import KernelLog
from .audit import Audit
from . import hal_contract
from .crypto.entropy import SEED_BYTES, SEED_FILE, EntropyPool
from .linuxsub import LinuxSubsystem
from .drivers.gfx import Gfx
from .net.kernelnet import KernelNet, NullNIC
from .mm.pmm import PAGE_SIZE, FrameAllocator, OutOfMemory
from .mm.vmm import MapError, SegmentationFault
from .proc.image import ImageLoader
from .proc.loader import Loader, build_builtins
from .proc.executor import SLICE_MIN, Executor
from .proc.manager import ProcessManager
from .proc.signals import SignalDelivery
from .proc.waits import WaitManager
from .proc.table import ProcessTable

from .proc.accounting import Accounting, alloc_signal
from .proc.process import RUNNING, SIGKILL, SIGSEGV, ZOMBIE, Block, ProcessExit, Yield
from .proc.compilejobs import CompileJobs
from .cpu import pvmcache
from .gcpolicy import GCPolicy

LAT_WINDOW = 120             # segundos de historia en /proc/latency
from .proc.scheduler import Scheduler
from .version import VERSION

HALT_TIMEOUT = 5.0
# 3.0: lo que se escribe en el volumen de datos llega al disco como mucho WRITEBACK_S segundos
# después aunque nadie haga sync (antes se quedaba en la caché hasta el apagado o hasta que se
# llenaba: un corte de luz se llevaba, p. ej., la primera cuenta recién creada)
WRITEBACK_S = 5.0
# 3.0: tecla de atención segura. La marca solo la puede poner el kernel en la entrada de quien
# tiene la consola en modo seguro (authd o la pantalla segura): ningún otro proceso la lee.
SAK_PATH = "/sbin/sak.py"
SAK_MARK = b"\x1b[SAK]"


def parse_cmdline(cmdline):
    out = {}
    for tok in cmdline.split():
        k, sep, v = tok.partition("=")
        out[k] = v if sep else True
    return out


class IoDisk(object):
    """El disco de la máquina visto por el kernel: cuenta las operaciones físicas para que el
    ejecutor sondee las IRQ tras una syscall que tocó el disco (pueden tardar: una lectura de
    64 KiB de la FAT en UEFI bajo emulación, ~0,25 s)."""

    def __init__(self, disk):
        self._d = disk
        self.sectors = disk.sectors
        self.ops = 0

    def read(self, lba, n):
        self.ops += 1
        return self._d.read(lba, n)

    def write(self, lba, data):
        self.ops += 1
        return self._d.write(lba, data)

    def flush(self):
        self.ops += 1
        return self._d.flush()

    def __getattr__(self, name):
        return getattr(self._d, name)


class Kernel(ProcInfo):
    def __init__(self, bootinfo):
        self.bi = bootinfo
        self.m = bootinfo.machine
        self.m.kernel = self            # referencia para depuración y pruebas
        self.args = parse_cmdline(bootinfo.cmdline)
        self.ptable = ProcessTable()
        self.procs = self.ptable.procs      # el mismo dict: syscalls, procfs y drivers lo leen
        self.signals = SignalDelivery(self.wake, self._exit)
        self.procman = None                 # se crea en _boot(), cuando existen vfs, pmm e idt
        self.waits = None                   # se crea en _boot(), con el planificador
        self.executor = None
        self.update = None                  # UpdateManager (UC); se crea en _boot()
        self.current = None
        self.halt_cmd = None
        self.halt_deadline = None
        self.loader = Loader(clock=self.clock)
        self.builtins = build_builtins()
        self.sys_table = syscalls.build_table()
        self.sys_caps = syscalls.required_caps()
        self.hz = int(self.args.get("hz", 100))
        # cuota de memoria por proceso (MB); un proceso puede bajarla con setrlimit, no subirla
        self.acct = Accounting(self.args.get("memquota", Accounting.default_quota_mb()),
                               (self.builtins,) + tuple(self.builtins.values()), self.hz,
                               lambda p: self.send_signal(p, SIGKILL), lambda *a: self.log(*a))
        self.t0 = self.m.clock()
        self.kcfs = Kcfs()                  # 4.0: antes que nada que pueda fallar en _boot

    def clock(self):
        return self.m.clock() - self.t0

    def _screen(self, data):
        self.m.console.write(data.replace(b"\n", b"\r\n"))

    # ================================================================ arranque
    def run(self):
        try:
            self._boot()
            self.gcpolicy.install()
            try:
                return self._main_loop()
            finally:
                self.gcpolicy.uninstall()       # en modo alojado, el proceso sigue después
        except PowerOffRequest as e:
            if e.args and e.args[0] == "reboot":
                self.log("Rebooting...", "warn")
                return 1
            self.m.power_off()
            return 0
        except Exception as e:              # KernelPanic incluido: KCFS (kernel/kcfs.py)
            return self.kcfs.panic(self, e)

    def _boot(self):
        m = self.m
        self.log = KernelLog(self._screen, self.clock, quiet="quiet" in self.args)
        log = self.log
        info = m.info()
        log("PyOS %s - Python kernel, processes on the PVM virtual CPU" % VERSION)
        log("platform: %s" % info.get("platform"))
        log("cpu: %s" % info.get("cpu"))
        log("cmdline: %s" % self.bi.cmdline)
        bad = hal_contract.check(m)
        if bad:
            raise KernelPanic("la HAL no cumple el contrato v%d: falta %s"
                              % (hal_contract.HAL_CONTRACT_VERSION, ", ".join(bad)), "hal")
        log("hal: contract v%d; optional: %s" % (hal_contract.HAL_CONTRACT_VERSION,
                                                    ", ".join(hal_contract.capabilities(m)) or "none"))
        log("kernel: %d bytes sha256=%s" % (self.bi.kernel_size, self.bi.kernel_sha256[:16]))

        self.pmm = FrameAllocator(m.ram)
        log("mm: %d 4 KiB frames (%d KiB), %d reserved, bitmap at %#x"
            % (self.pmm.nframes, m.ram.size // 1024, self.pmm.reserved, 0x1000))

        self.idt = IDT()
        self.intc = InterruptController(self.idt, log)
        self.intc.on_oops = lambda irq, name, e: self.kcfs.oops("irq", "irq %d (%s)" % (irq, name), e,
                                                                0, self.clock())
        self.idt.set_gate(VEC_PAGE_FAULT, self._page_fault, "page-fault")
        self.idt.set_gate(VEC_SYSCALL, self._syscall_gate, "syscall")

        self.sched = Scheduler(int(self.args.get("quantum", 5)))
        self.waits = WaitManager(self.sched, self.clock)
        self.ipc = ChannelRegistry(self)
        log("sched: preemptive round-robin, quantum=%d ticks, adaptive slice (>= %d instructions)"
            % (self.sched.quantum, SLICE_MIN))

        self.entropy = EntropyPool(self.clock)
        self.entropy.add(m.random_bytes(64), "hal")
        self.entropy.hw_fn = getattr(m, "hw_random", None)       # 3.0: RDRAND / EFI_RNG
        if self.entropy.from_hardware(64) is not None:
            log("entropy: hardware source %s" % self.entropy.hardware)
        else:
            why = getattr(m, "hw_random_note", None)
            log("entropy: NO hardware source (%s): the data volume cannot be encrypted"
                % (why or "neither RDRAND nor EFI_RNG_PROTOCOL"))
        self.devices = DeviceManager(log)
        self.disk = IoDisk(m.disk)
        self.tty = TTY(self, m.console, getattr(m, "uart", None))
        self.devices.register(self.tty)
        self.kbd = None
        if getattr(m, "kbd", None) is not None and m.kbd.present:
            self.kbd = PS2Keyboard(m.kbd, self.tty.feed, self._ctrl_alt_del,
                                   layout=str(self.args.get("kbd", "es")))
            self.kbd.clock = self.m.clock
            self.devices.register(self.kbd)
        for dev in (NullDevice(), ZeroDevice(),
                    RandomDevice(self.entropy.random_bytes, "kernel entropy pool"),
                    DiskDevice(self.disk, self)):
            self.devices.register(dev)

        self.period = 1.0 / self.hz
        self.next_tick = self.m.clock() + self.period
        self._next_writeback = float("inf")     # hasta que se monta el volumen de datos
        # /proc/latency: hueco más largo entre dos sondeos de interrupciones (el tiempo que el
        # kernel pasa sin atender a nadie), total y por segundo de los últimos LAT_WINDOW
        self._last_poll = self.next_tick - self.period
        self._gap_max = 0.0
        self._gap_sec, self._gap_sec_max = -1, 0.0
        self._gaps = deque(maxlen=LAT_WINDOW)
        self._slow_sys = {}                 # nombre -> duración máxima de una llamada (s)
        self.kdiag = False                  # kdiag=1 en la línea del kernel: ver proc_latency
        log("timer: %s, %d Hz" % (info.get("timer"), self.hz))
        self.intc.request_irq(0, self._timer_irq, "timer", self._timer_pending)
        if self.kbd is not None:
            self.intc.request_irq(1, self._entropy_irq(1, self.kbd.interrupt), "keyboard", lambda: True)
        if self.tty.uart is not None:
            self.intc.request_irq(4, self._entropy_irq(4, self.tty.uart_interrupt), "uart",
                                  self.tty.uart.has_data)
        self.intc.request_irq(9, self._power_irq, "acpi-power", m.power_button_pressed)
        self.gfx = Gfx(self, m)
        self.intc.request_irq(12, self._entropy_irq(12, self.gfx.interrupt), "ps2-mouse",
                              self.gfx.irq_pending)
        self.tty.on_raw_input = self.gfx.notify
        nic = getattr(m, "nic", None)
        if nic is None or self.args.get("net", "dhcp") == "off":
            log("net: no network card (%s); loopback 127.0.0.1 only" % (
                getattr(m, "nic_error", "") or ("disabled with net=off" if nic is not None
                                                 else "no supported card")))
            nic = NullNIC()
        self.net = KernelNet(self, nic, self.args)
        self.intc.request_irq(10, self._entropy_irq(10, self.net.interrupt), "net0",
                                  self.net.irq_pending)
        self.linux = LinuxSubsystem(self, getattr(m, "linux", None))
        if self.linux.bridge is not None:
            self.intc.request_irq(11, self.linux.interrupt, "linux-bridge", self.linux.poll)
            li = self.linux.available()
            log("linux: subsystem available (%s, %s)" % (li.get("distro"), li.get("kernel")))
        else:
            log("linux: subsystem not available (no Linux kernel underneath)")

        boot = getattr(self.bi, "boot", None) or {}
        self.boot = boot
        self.crypt = None
        if boot.get("data"):
            data = boot["data"]
            nb = data["sectors"] * 512 // BLOCK
            # 3.0: el volumen de datos pasa por CryptDisk (sin cifrar mientras no haya cabecera)
            self.datadisk = CryptDisk(self.disk, data["lba"], nb)
            self.crypt = CryptVolume(self, getattr(m, "esp", None), self.datadisk, log)
            try:
                self.crypt.open(BootConsole(self))
            except CryptError as e:
                raise KernelPanic("cifrado del volumen de datos: %s" % e, "almacenamiento")
            self.bcache = BufferCache(self.datadisk, 0, BLOCK, nb)
        else:                       # máquinas de prueba sin formato v2 (solo pruebas unitarias)
            nblocks = (self.disk.sectors - self.bi.fs_lba) * 512 // BLOCK
            self.bcache = BufferCache(self.disk, self.bi.fs_lba, BLOCK, nblocks)
        self.rootfs = PyFS(self.bcache, m.wall)
        if not self.rootfs.was_clean:
            log("pyfs: the volume was not unmounted cleanly, running fsck", "warn")
            log("fsck: %s" % self.rootfs.fsck(repair=True), "warn")
        self._next_writeback = self.m.clock() + WRITEBACK_S
        st = self.rootfs.statfs()
        log("pyfs: data mounted on / (%d/%d blocks free)" % (st["free_blocks"], st["blocks"]))
        self.vfs = VFS()
        # 3.0: sucesos de seguridad; las denegaciones de permisos de ficheros también van aquí
        self.audit = Audit(self.clock, lambda msg: self.log(msg))
        self.vfs.on_deny = lambda cred, what: self.audit.record("denegado", cred, what)
        self.sysfs = None
        self.file_caps = {}
        self.app_policy, self._app_policy_key = {}, None
        if boot.get("sys"):
            sv = boot["sys"]
            self.sysdisk = VerityDisk(self.disk, sv["lba"], sv["nblocks"], sv["tree_lba"], sv["root"])
            self.syscache = BufferCache(self.sysdisk, 0, BLOCK, sv["nblocks"])
            self.sysfs = PyFS(self.syscache, m.wall, readonly=True)
            mount_v2(self.vfs, self.rootfs, self.sysfs)
            log("system: set %s, PyOS %s (%s), read-only, verity %s..."
                % (boot.get("set_name"), boot.get("version"), boot.get("channel"),
                   sv["root"].hex()[:16]))
            if boot.get("trial"):
                log("system: TRIAL BOOT of an update; init confirms it (D17)", "warn")
            self._load_pvmcode(log)
            try:
                self.file_caps = caps.parse_filecaps(
                    self.vfs.open("/lib/pyos/filecaps", O_RDONLY).read(16384).decode("utf-8"))
            except (KError, UnicodeDecodeError):
                self.file_caps = {}
        else:
            self.vfs.mount("/", self.rootfs)
        self.vfs.mount("/dev", DevFS(self.devices))
        self.vfs.mount("/proc", ProcFS(self))
        self._load_quotas()
        try:
            self.kcfs.load_previous(self)               # 4.0: informe del pánico anterior (ESP)
        except Exception as e:                          # la ESP no es imprescindible para arrancar
            log("kcfs: could not read the previous report: %s" % e, "warn")
        self._seed_load()
        self._sync_boot_lang()

        self.image_loader = ImageLoader(self.vfs, self.pmm, self.loader, self.builtins, self.idt,
                                        self._new_account, self._nested_syscall, self.log)
        self.procman = ProcessManager(self.ptable, self.sched, self.image_loader, self.signals,
                                      self, lambda: bool(self.halt_cmd))
        self.compiler = CompileJobs(self, self.loader, self.clock)
        self.cryptojobs = CryptoJobs(self.clock)
        self.gcpolicy = GCPolicy(self.m.clock)
        self.procman.release_hooks.extend((self.tty.fg.discard, self.gfx.release,
                                           self.tty.release, self.linux.release,
                                           self.compiler.release, self.cryptojobs.release))
        self.update = UpdateManager(self, self.disk, boot, anchors, self.clock, m.wall)
        self.procman.file_caps = self._file_caps
        self.procman.app_ceiling = self._app_ceiling
        self.procman.exited_hooks.append(self.update.process_exited)
        self.procman.exited_hooks.append(self._forget_current)
        self.procman.exited_hooks.append(self.net.process_exited)
        self.executor = Executor(self.sched, self.intc, self.idt, self.waits, self.signals,
                                 self.procman, self.acct.check, alloc_signal,
                                 lambda: bool(self.halt_cmd))
        self.executor.io = self.disk
        self.kdiag = str(self.args.get("kdiag", "0")) == "1"
        if self.kdiag:           # diagnóstico de /proc/latency (lee el reloj en cada syscall)
            self.executor.clock = self.m.clock

        self.intc.sti()
        console = self.vfs.open("/dev/tty", O_RDWR)
        fds = {0: console, 1: console.dup(), 2: console.dup()}
        init = self.args.get("init", "/sbin/init.py")
        try:
            self.spawn(None, init, [init], fds)
        except KError as e:
            if e.args[0] == EIO and self.sysfs is not None:
                raise KernelPanic("el volumen de sistema está dañado (%s). Arranca «PyOS (versión "
                                  "anterior)» en el menú o reinstala PyOS" % e.args[1],
                                  "almacenamiento")
            raise
        log("init: started %s (pid 1)" % init)
        try:
            wd = float(self.args.get("uc.watchdog", 600))
        except ValueError:
            wd = 600.0
        self.update.start_watchdog(wd)

    # ================================================================ bucle principal
    def _main_loop(self):
        sched = self.sched
        self._last_poll = self.m.clock()       # el arranque no cuenta como hueco
        self._gap_max = 0.0
        while True:
            self.intc.service()
            if self.halt_cmd:
                alive = [p for p in self.procs.values() if p.state != ZOMBIE]
                if not alive or self.clock() > self.halt_deadline:
                    if alive:
                        self.log("halt: %d processes did not exit in time" % len(alive), "warn")
                    return self._shutdown()
            p = sched.pick()
            if p is None:
                self.current = None
                sched.current = None
                self.gcpolicy.idle()               # colección completa en reposo (2.0)
                self.m.idle()
                continue
            self.current = p
            p.state = RUNNING
            self.executor.run(p)
            if p.state == RUNNING:
                sched.add(p)

    def _syscall_gate(self, p, args):
        if not args:
            return -syscalls.ENOSYS
        num, rest = args[0], args[1:]
        entry = self.sys_table.get(num) if type(num) is int else None
        if entry is None:
            return -syscalls.ENOSYS
        need = self.sys_caps.get(num)
        if need is not None and (need not in p.caps or (need == caps.UPDATE_COMMIT and p.pid != 1)):
            self.audit.record("denegado", p, "syscall %s sin la capacidad %s" % (entry[0], need))
            return -syscalls.EPERM
        t0 = self.m.clock() if self.kdiag else 0.0
        try:
            return entry[1](self, p, *rest)
        except (Block, Yield, ProcessExit, KernelPanic):
            raise
        except KError as e:
            return -e.errno
        except SegmentationFault as e:
            self.log("segfault: pid %d (%s): %s" % (p.pid, p.name, e), "warn")
            self.send_signal(p, SIGSEGV)
            return -syscalls.EFAULT
        except OutOfMemory:
            self.log("oom: out of memory, killing pid %d (%s)" % (p.pid, p.name), "err")
            self.send_signal(p, SIGKILL)
            return -ENOMEM
        except MapError:
            return -ENOMEM
        except (TypeError, ValueError, OverflowError):
            return -syscalls.EINVAL
        except Exception:
            self.log("Oops in syscall %s (pid %d):\n%s" % (entry[0], p.pid, traceback.format_exc()), "err")
            self.kcfs.oops("syscall", entry[0], sys.exc_info()[1], p.pid, self.clock())
            self.send_signal(p, SIGKILL)
            return -syscalls.EFAULT
        finally:
            if self.kdiag:
                dt = self.m.clock() - t0
                if dt > self._slow_sys.get(entry[0], 0.0):     # la más lenta de cada syscall
                    self._slow_sys[entry[0]] = dt

    # ================================================================ esperas y señales
    @property
    def sleep_wq(self):
        return self.waits.sleep_wq

    @property
    def timed(self):
        return self.waits.timed

    def _block(self, p, wq, deadline=None, extra=()):
        self.waits.block(p, wq, deadline, extra)

    def wake(self, p):
        self.waits.wake(p)

    def sleep(self, p, ms):
        return self.waits.sleep(p, ms)

    def send_signal(self, p, sig):
        self.signals.send(p, sig)

    def _deliver_signals(self, p):
        """True si el proceso ha muerto."""
        return self.signals.deliver(p)

    # ================================================================ interrupciones
    def _timer_pending(self):
        now = self.m.clock()
        gap = now - self._last_poll
        self._last_poll = now
        if gap > self._gap_max:
            self._gap_max = gap
        sec = int(now - self.t0)
        if sec != self._gap_sec:            # máximo por segundo, últimos LAT_WINDOW segundos
            self._gaps.append((self._gap_sec, self._gap_sec_max))
            self._gap_sec, self._gap_sec_max = sec, gap
        elif gap > self._gap_sec_max:
            self._gap_sec_max = gap
        return now >= self.next_tick

    def _timer_irq(self):
        now = self.m.clock()
        self.entropy.event(0)
        self.executor.adapt_slice()
        if now >= self.next_tick:
            # todos los ticks que pasaron, también tras una syscall larga (antes: como mucho 50,
            # y el resto se perdía para uptime y para el límite de CPU del proceso)
            n = int((now - self.next_tick) / self.period) + 1
            self.sched.tick(n)
            self.next_tick += n * self.period
        if self.net is not None:
            self.net.timer()
        self.waits.expire()
        self.gcpolicy.tick()
        if self.update is not None:
            self.update.timer()
        if self.crypt is not None:
            self.crypt.timer(now)
        if now >= self._next_writeback:
            self._next_writeback = now + WRITEBACK_S
            self.writeback()

    def writeback(self):
        """Escritura periódica de la caché del volumen de datos (como el commit de ext4)."""
        if not self.bcache.dirty_count:
            return 0
        n = self.bcache.dirty_count
        try:
            self.rootfs.sync()
        except (KError, OSError) as e:
            self.log("pyfs: could not write the cache: %s" % (e,), "err")
            return 0
        return n

    def _power_irq(self):
        self.power_button()

    def power_button(self):
        if self.halt_cmd:
            self.log("acpi: second press, immediate power off", "warn")
            self.halt_deadline = 0
            return
        self.log("acpi: power button pressed", "warn")
        self.request_halt("poweroff")

    def _ctrl_alt_del(self):
        """3.0: Ctrl+Alt+Supr es la tecla de atención segura (SAK). Ningún programa la recibe:
        - si authd (o la pantalla segura) ya tiene la consola, se le avisa dentro de su propia
          entrada, que nadie más puede leer: authd marca su petición como auténtica;
        - si no, el kernel lanza la pantalla segura (/sbin/sak.py, del volumen de sistema) y le da
          el teclado y la pantalla ANTES de que corra nada más: lo que hubiera en pantalla (una
          petición de contraseña falsa, por ejemplo) deja de poder leer y escribir.
        Si no se puede lanzar (arranque temprano, sistema dañado), reinicia como antes."""
        tty = self.tty
        if tty.secure_pid is not None and tty.secure_pid in self.procs:
            tty.rawbuf += SAK_MARK
            tty.wq.wake_all()
            self.audit.record("sak", None, "tecla segura durante una petición de confianza", uid=0)
            return
        init = self.procs.get(1)
        try:
            if init is None or self.halt_cmd:
                raise KError(ESRCH, "sin init")
            console = self.vfs.open("/dev/tty", O_RDWR)
            fds = {0: console, 1: console.dup(), 2: console.dup()}
            sid = tty.sid or 0
            leader = self.procs.get(sid) if sid else None
            who = [str(sid), str(leader.uid if leader is not None else -1)]
            p = self.spawn(init, SAK_PATH, [SAK_PATH] + who, fds, uid=0, newsid=True,
                           caps=[caps.AUTH, caps.PROC_ADMIN, caps.POWER, caps.DISPLAY])
        except KError as e:
            self.log("keyboard: Ctrl+Alt+Del without a secure screen (%s): reboot" % (e,), "warn")
            self.request_halt("reboot")
            return
        tty.secure_begin(p.pid)
        try:
            self.gfx.secure_begin(p)
        except KError:
            pass                                    # sin LOOK: basta con la consola
        self.audit.record("sak", p, "tecla segura: pantalla segura (pid %d)" % p.pid, uid=0)

    def _page_fault(self, aspace, pf):
        aspace.handle_fault(pf)

    # ================================================================ procesos
    @property
    def forks(self):
        return self.ptable.forks

    @property
    def next_pid(self):
        return self.ptable.next_pid

    @property
    def mem_quota(self):
        return self.acct.mem_quota

    def _new_account(self, p):
        return self.acct.new_account(p)

    def _nested_syscall(self, p):
        """Syscalls desde código de usuario invocado por el host (sin poder bloquear)."""
        def handler(args):
            saved = p.deadline            # no puede bloquear: su plazo no debe sobrevivirle
            try:
                return self.idt.dispatch(VEC_SYSCALL, p, args)
            except (Block, Yield):         # no puede esperar: EAGAIN (un trabajo a medias,
                return -EAGAIN             # como compilar, avanza en cada intento)
            finally:
                p.deadline = saved
        return handler

    def _load_pvmcode(self, log):
        """Código PVM precompilado del sistema (2.1). Se lee del volumen verificado, nunca por
        una ruta del VFS (que podría resolver a otro sitio). Si falta o no vale, se compila."""
        parts = pvmcache.PATH.strip("/").split("/")
        try:
            ino = self.sysfs.inode_of(parts)
            size = self.sysfs.iget(ino).size
            fs = self.sysfs
            self.loader.prebuilt = pvmcache.Prebuilt.parse(
                lambda off, n: fs.read(ino, off, n), size)
        except KError:
            log("pvmcode: the system has no precompiled code; programs compile on open", "warn")
        except (ValueError, UnicodeDecodeError) as e:
            log("pvmcode: not used (%s); programs compile on open" % e, "warn")
        else:
            log("pvmcode: %d precompiled programs (ABI %d)"
                % (len(self.loader.prebuilt.index), pvmcache.PVMC_ABI))

    QUOTAS = "/etc/pyos/quotas"
    PKGKEYS = "/etc/pyos/pkgkeys"

    def pkg_keyring(self):
        """4.0.0, PyPackage: anillo de claves de terceros (/etc/pyos/pkgkeys). Separado del del
        sistema: solo lo usa pkg_verify3, y UC no lo mira nunca. Como las políticas, solo vale
        si es de root y nadie más puede escribirlo. Se relee si cambia."""
        from .crypto.manifest import parse_pkgkeys
        try:
            st = self.vfs.stat(self.PKGKEYS)
        except KError:
            return {}
        key = (st.get("mtime"), st.get("ctime"), st.get("size"), st.get("ino"), st.get("uid"), st.get("perm"))
        if key == getattr(self, "_pkgkeys_key", None):
            return self._pkgkeys
        self._pkgkeys_key, self._pkgkeys = key, {}
        if st.get("uid", 0) != 0 or st.get("perm", 0) & 0o022:
            self.log("packages: %s is not root-only; no third-party key is trusted"
                     % self.PKGKEYS, "warn")
            return {}
        try:
            of = self.vfs.open(self.PKGKEYS, O_RDONLY)
            try:
                self._pkgkeys = parse_pkgkeys(of.read(65536).decode("utf-8"))[0]
            finally:
                of.close()
        except (KError, UnicodeDecodeError) as e:
            self.log("packages: could not read %s: %s" % (self.PKGKEYS, e), "warn")
        return self._pkgkeys

    def parse_quotas(self, text):
        """«<uid> <MiB>» por línea -> {uid: bloques}."""
        out = {}
        for line in text.splitlines():
            w = line.split("#", 1)[0].split()
            if len(w) == 2 and w[0].isdigit() and w[1].isdigit() and int(w[0]) < 65536:
                out[int(w[0])] = int(w[1]) * (1 << 20) // BLOCK
        return out

    def _load_quotas(self):
        """4.0.0, PyStorage: cuotas por uid del volumen de datos (/etc/pyos/quotas, de root)."""
        try:
            st = self.vfs.stat(self.QUOTAS)
        except KError:
            return
        if st.get("uid", 0) != 0 or st.get("perm", 0) & 0o022:
            self.log("storage: %s is not root-only; quotas ignored" % self.QUOTAS, "warn")
            return
        try:
            of = self.vfs.open(self.QUOTAS, O_RDONLY)
            try:
                q = self.parse_quotas(of.read(65536).decode("utf-8"))
            finally:
                of.close()
            self.rootfs.set_quotas(q)
            self.log("storage: %d per-user quotas" % len(q))
        except (KError, UnicodeDecodeError) as e:
            self.log("storage: could not read %s: %s" % (self.QUOTAS, e), "warn")

    def _app_ceiling(self, path, cwd):
        """4.0.0: techo de capacidades del programa según /etc/pyos/apps.policy (o None). Se
        relee cuando cambia el fichero. Solo vale si es de root y nadie más puede escribirlo; si
        no, se ignora entero y se avisa (una vez por versión del fichero)."""
        try:
            st = self.vfs.stat(caps.APP_POLICY)
        except KError:
            self.app_policy, self._app_policy_key = {}, None
            return None
        key = (st.get("mtime"), st.get("ctime"), st.get("size"), st.get("ino"), st.get("uid"), st.get("perm"))
        if key != self._app_policy_key:
            self._app_policy_key = key
            self.app_policy = {}
            if st.get("uid", 0) != 0 or st.get("perm", 0) & 0o022:
                self.log("security: %s is not root-only; per-app policies ignored"
                         % caps.APP_POLICY, "warn")
            else:
                try:
                    of = self.vfs.open(caps.APP_POLICY, O_RDONLY)
                    try:
                        text = of.read(65536).decode("utf-8")
                    finally:
                        of.close()
                    warns = []
                    self.app_policy = caps.parse_apppolicy(text, warns)
                    self.log("security: %d per-app policies" % len(self.app_policy))
                    for n, why in warns[:20]:
                        self.log("security: %s, line %d: %s" % (caps.APP_POLICY, n, why), "warn")
                except (KError, UnicodeDecodeError) as e:
                    self.log("security: could not read %s: %s" % (caps.APP_POLICY, e), "warn")
        if not self.app_policy:
            return None
        try:
            _, _, p = self.vfs.resolve(path, cwd)
        except KError:
            return None
        return self.app_policy.get(p)

    def _file_caps(self, path, cwd):
        """Capacidades de fichero: solo si la ruta es del volumen de sistema verificado."""
        if not self.file_caps:
            return None
        try:
            fs, parts, p = self.vfs.resolve(path, cwd)
            if getattr(fs, "tag", None) != "system":
                return None
            fs.stat(parts)              # que exista en el sistema (no por la ruta de respaldo)
        except KError:
            return None
        return self.file_caps.get(p)

    def spawn(self, parent, path, argv, fds, cwd="/", pgid=None, image=None, lib=None, caps=None,
              uid=None, newsid=False, groups=None, limits=None):
        return self.procman.spawn(parent, path, argv, fds, cwd, pgid, image, lib, caps, uid, newsid,
                                  groups, limits)

    def fork(self, parent):
        return self.procman.fork(parent)

    def exec(self, p, path, argv, image=None, lib=None):
        return self.procman.exec(p, path, argv, image, lib)

    def _report_crash(self, p, ge):
        self.procman.report_crash(p, ge)

    def _exit(self, p, status):
        self.procman.exit(p, status)

    def _forget_current(self, p):
        if p is self.current:
            self.current = None

    def reap(self, parent, pid, nohang):
        return self.procman.reap(parent, pid, nohang)

    # ================================================================ apagado
    def request_halt(self, cmd):
        if self.halt_cmd:
            return
        self.halt_cmd = cmd
        self.halt_deadline = self.clock() + HALT_TIMEOUT
        self.log("halt: '%s' requested, terminating processes" % cmd, "warn")
        for p in list(self.procs.values()):
            self.send_signal(p, SIGKILL)

    # ================================================================ entropía
    def _entropy_irq(self, tag, handler):
        ev = self.entropy.event

        def irq():
            ev(tag)
            return handler()
        return irq

    BOOT_LANGS = ("es-ES", "es-419", "en-US", "en-GB", "pt-PT", "pt-BR", "ca", "ca-AD",
                  "ca-valencia", "eu", "gl", "de", "fr", "it")

    def _sync_boot_lang(self):
        """5.0.0: deja en la ESP (state/lang) el idioma del sistema (sys.idioma de /etc/pyos.conf;
        sin él, es-ES, como libpy) para que la BIOS (selector y etapa 1) salga en ese idioma
        en el próximo arranque. Solo escribe si ha cambiado; sin ESP no hace nada."""
        esp = getattr(self.m, "esp", None)
        lang, sec = "en-US", ""
        try:
            of = self.vfs.open("/etc/pyos.conf", O_RDONLY)
            try:
                text = of.read(65536).decode("utf-8", "replace")
            finally:
                of.close()
            for line in text.splitlines():
                line = line.split("#", 1)[0].strip()
                if line.startswith("[") and line.endswith("]"):
                    sec = line[1:-1].strip()
                elif "=" in line and sec == "sys" and line.split("=", 1)[0].strip() == "idioma":
                    lang = line.split("=", 1)[1].strip()
        except KError:
            pass
        if lang not in self.BOOT_LANGS:
            lang = "en-US"                          # 5.0.0: el idioma por defecto (libpy)
        self.boot_lang = lang                       # la pantalla de pánico (KCFS) sale en él
        if esp is None:
            return
        try:
            old = esp.read("state/lang")
            if old is None or old.strip() != lang.encode():
                esp.write("state/lang", lang.encode() + b"\n")
                self.log("boot: firmware language set to %s" % lang)
        except Exception as e:                      # la ESP no es imprescindible para arrancar
            self.log("boot: could not save the firmware language: %s" % e, "warn")

    def _seed_load(self):
        """Mezcla la semilla guardada y la sustituye en el acto (nunca se usa dos veces)."""
        try:
            of = self.vfs.open(SEED_FILE, O_RDONLY)
            try:
                self.entropy.add(of.read(4096), "semilla")
            finally:
                of.close()
        except KError:
            self.log("entropy: no saved seed (first boot)")
        self._seed_save()

    def _seed_save(self):
        try:
            for d in ("/var", "/var/lib"):
                try:
                    self.vfs.mkdir(d)
                except KError:
                    pass
            of = self.vfs.open(SEED_FILE, O_WRONLY | O_CREAT | O_TRUNC)
            try:
                of.write(self.entropy.random_bytes(SEED_BYTES))
            finally:
                of.close()
        except KError as e:
            self.log("entropy: could not save the seed: %s" % (e,), "warn")

    def _shutdown(self):
        self._seed_save()
        self._sync_boot_lang()                      # un cambio de idioma se ve ya en el próximo arranque
        self.log("halt: syncing and unmounting file systems", "warn")
        self.rootfs.unmount()
        self.m.disk.flush()
        self.intc.cli()
        if self.halt_cmd == "reboot":
            self.log("Rebooting...", "warn")
            return 1
        self.log("System halted.", "warn")
        return 0

    def _panic_screen(self, msg):
        """Compatibilidad con la 3.x: un pánico con este mensaje, por KCFS."""
        return self.kcfs.panic(self, KernelPanic(msg))


def kernel_main(bootinfo):
    return Kernel(bootinfo).run()
