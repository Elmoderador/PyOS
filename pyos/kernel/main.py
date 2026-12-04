"""Kernel de PyOS: un solo hilo, procesos sobre la CPU virtual PVM."""
import traceback
from collections import deque

from . import anchors, caps, syscalls
from .update.manager import UpdateManager
from .crypto.jobs import CryptoJobs
from .drivers.chardevs import DiskDevice, NullDevice, RandomDevice, ZeroDevice
from .drivers.devices import DeviceManager
from .drivers.ps2kbd import PS2Keyboard
from .drivers.tty import TTY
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


class Kernel(object):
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
                self.log("Reiniciando...", "warn")
                return 1
            self.m.power_off()
            return 0
        except KernelPanic as e:
            return self._panic_screen(str(e))
        except Exception:
            return self._panic_screen("excepción en el kernel:\n" + traceback.format_exc())

    def _boot(self):
        m = self.m
        self.log = KernelLog(self._screen, self.clock, quiet="quiet" in self.args)
        log = self.log
        info = m.info()
        log("PyOS %s - kernel en Python, procesos sobre CPU virtual PVM" % VERSION)
        log("plataforma: %s" % info.get("platform"))
        log("cpu: %s" % info.get("cpu"))
        log("cmdline: %s" % self.bi.cmdline)
        bad = hal_contract.check(m)
        if bad:
            raise KernelPanic("la HAL no cumple el contrato v%d: falta %s"
                              % (hal_contract.HAL_CONTRACT_VERSION, ", ".join(bad)))
        log("hal: contrato v%d; opcionales: %s" % (hal_contract.HAL_CONTRACT_VERSION,
                                                    ", ".join(hal_contract.capabilities(m)) or "ninguno"))
        log("kernel: %d bytes sha256=%s" % (self.bi.kernel_size, self.bi.kernel_sha256[:16]))

        self.pmm = FrameAllocator(m.ram)
        log("mm: %d marcos de 4 KiB (%d KiB), %d reservados, bitmap en %#x"
            % (self.pmm.nframes, m.ram.size // 1024, self.pmm.reserved, 0x1000))

        self.idt = IDT()
        self.intc = InterruptController(self.idt, log)
        self.idt.set_gate(VEC_PAGE_FAULT, self._page_fault, "page-fault")
        self.idt.set_gate(VEC_SYSCALL, self._syscall_gate, "syscall")

        self.sched = Scheduler(int(self.args.get("quantum", 5)))
        self.waits = WaitManager(self.sched, self.clock)
        self.ipc = ChannelRegistry(self)
        log("sched: round-robin apropiativo, quantum=%d ticks, rodaja adaptativa (>= %d instrucciones)"
            % (self.sched.quantum, SLICE_MIN))

        self.entropy = EntropyPool(self.clock)
        self.entropy.add(m.random_bytes(64), "hal")
        self.entropy.hw_fn = getattr(m, "hw_random", None)       # 3.0: RDRAND / EFI_RNG
        if self.entropy.from_hardware(64) is not None:
            log("entropía: fuente de hardware %s" % self.entropy.hardware)
        else:
            why = getattr(m, "hw_random_note", None)
            log("entropía: SIN fuente de hardware (%s): no se podrá cifrar el volumen de datos"
                % (why or "ni RDRAND ni EFI_RNG_PROTOCOL"))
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
                    RandomDevice(self.entropy.random_bytes, "depósito de entropía del kernel"),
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
            log("net: sin tarjeta de red (%s); solo loopback 127.0.0.1" % (
                getattr(m, "nic_error", "") or ("desactivada con net=off" if nic is not None
                                                 else "no hay tarjeta soportada")))
            nic = NullNIC()
        self.net = KernelNet(self, nic, self.args)
        self.intc.request_irq(10, self._entropy_irq(10, self.net.interrupt), "net0",
                                  self.net.irq_pending)
        self.linux = LinuxSubsystem(self, getattr(m, "linux", None))
        if self.linux.bridge is not None:
            self.intc.request_irq(11, self.linux.interrupt, "linux-bridge", self.linux.poll)
            li = self.linux.available()
            log("linux: subsistema disponible (%s, %s)" % (li.get("distro"), li.get("kernel")))
        else:
            log("linux: subsistema no disponible (sin kernel Linux debajo)")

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
                raise KernelPanic("cifrado del volumen de datos: %s" % e)
            self.bcache = BufferCache(self.datadisk, 0, BLOCK, nb)
        else:                       # máquinas de prueba sin formato v2 (solo pruebas unitarias)
            nblocks = (self.disk.sectors - self.bi.fs_lba) * 512 // BLOCK
            self.bcache = BufferCache(self.disk, self.bi.fs_lba, BLOCK, nblocks)
        self.rootfs = PyFS(self.bcache, m.wall)
        if not self.rootfs.was_clean:
            log("pyfs: el volumen no se desmontó limpiamente, ejecutando fsck", "warn")
            log("fsck: %s" % self.rootfs.fsck(repair=True), "warn")
        self._next_writeback = self.m.clock() + WRITEBACK_S
        st = self.rootfs.statfs()
        log("pyfs: datos montados en / (%d/%d bloques libres)" % (st["free_blocks"], st["blocks"]))
        self.vfs = VFS()
        # 3.0: sucesos de seguridad; las denegaciones de permisos de ficheros también van aquí
        self.audit = Audit(self.clock, lambda msg: self.log(msg))
        self.vfs.on_deny = lambda cred, what: self.audit.record("denegado", cred, what)
        self.sysfs = None
        self.file_caps = {}
        if boot.get("sys"):
            sv = boot["sys"]
            self.sysdisk = VerityDisk(self.disk, sv["lba"], sv["nblocks"], sv["tree_lba"], sv["root"])
            self.syscache = BufferCache(self.sysdisk, 0, BLOCK, sv["nblocks"])
            self.sysfs = PyFS(self.syscache, m.wall, readonly=True)
            mount_v2(self.vfs, self.rootfs, self.sysfs)
            log("sistema: conjunto %s, PyOS %s (%s), solo lectura, verity %s..."
                % (boot.get("set_name"), boot.get("version"), boot.get("channel"),
                   sv["root"].hex()[:16]))
            if boot.get("trial"):
                log("sistema: ARRANQUE DE PRUEBA de una actualización; lo confirma init (D17)", "warn")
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
        self._seed_load()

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
                                  "anterior)» en el menú o reinstala PyOS" % e.args[1])
            raise
        log("init: lanzado %s (pid 1)" % init)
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
                        self.log("halt: %d procesos no terminaron a tiempo" % len(alive), "warn")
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
            self.log("oom: memoria agotada, matando pid %d (%s)" % (p.pid, p.name), "err")
            self.send_signal(p, SIGKILL)
            return -ENOMEM
        except MapError:
            return -ENOMEM
        except (TypeError, ValueError, OverflowError):
            return -syscalls.EINVAL
        except Exception:
            self.log("Oops en syscall %s (pid %d):\n%s" % (entry[0], p.pid, traceback.format_exc()), "err")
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
            self.log("pyfs: no se pudo escribir la caché: %s" % (e,), "err")
            return 0
        return n

    def _power_irq(self):
        self.power_button()

    def power_button(self):
        if self.halt_cmd:
            self.log("acpi: segunda pulsación, apagado inmediato", "warn")
            self.halt_deadline = 0
            return
        self.log("acpi: botón de encendido pulsado", "warn")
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
            self.log("teclado: Ctrl+Alt+Supr sin pantalla segura (%s): reinicio" % (e,), "warn")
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
            log("pvmcode: el sistema no trae código precompilado; se compilará al abrir", "warn")
        except (ValueError, UnicodeDecodeError) as e:
            log("pvmcode: no se usa (%s); se compilará al abrir" % e, "warn")
        else:
            log("pvmcode: %d programas precompilados (ABI %d)"
                % (len(self.loader.prebuilt.index), pvmcache.PVMC_ABI))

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
        self.log("halt: solicitado '%s', terminando procesos" % cmd, "warn")
        for p in list(self.procs.values()):
            self.send_signal(p, SIGKILL)

    # ================================================================ entropía
    def _entropy_irq(self, tag, handler):
        ev = self.entropy.event

        def irq():
            ev(tag)
            return handler()
        return irq

    def _seed_load(self):
        """Mezcla la semilla guardada y la sustituye en el acto (nunca se usa dos veces)."""
        try:
            of = self.vfs.open(SEED_FILE, O_RDONLY)
            try:
                self.entropy.add(of.read(4096), "semilla")
            finally:
                of.close()
        except KError:
            self.log("entropía: sin semilla guardada (primer arranque)")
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
            self.log("entropía: no se pudo guardar la semilla: %s" % (e,), "warn")

    def _shutdown(self):
        self._seed_save()
        self.log("halt: sincronizando y desmontando sistemas de archivos", "warn")
        self.rootfs.unmount()
        self.m.disk.flush()
        self.intc.cli()
        if self.halt_cmd == "reboot":
            self.log("Reiniciando...", "warn")
            return 1
        self.log("Sistema detenido.", "warn")
        return 0

    def _panic_screen(self, msg):
        try:
            self.intc.cli()
        except Exception:
            pass
        trial = bool((getattr(self.bi, "boot", None) or {}).get("trial"))
        text = "\n*** KERNEL PANIC: %s\n*** %s\n" % (
            msg, "Arranque de prueba de una actualización: reiniciando (el bootloader volverá a "
                 "la versión anterior si no se confirma)." if trial else "Sistema detenido.")
        try:
            self.log.buf.append(text.strip())
        except AttributeError:
            pass
        self._screen(text.encode("utf-8", "replace"))
        return 1 if trial else 2        # 1 = EXIT_REBOOT: sin nadie delante, sigue sola (UC-50)

    # ================================================================ /proc
    def proc_meminfo(self):
        pmm = self.pmm
        live = [p for p in self.procs.values() if p.aspace is not None]
        user = sum(p.aspace.rss for p in live) * PAGE_SIZE
        pts = sum(p.aspace.pt_pages for p in live) * PAGE_SIZE
        rows = [("MemTotal", pmm.total_bytes), ("MemFree", pmm.free_bytes),
                ("MemUsed", pmm.total_bytes - pmm.free_bytes), ("Reserved", pmm.reserved * PAGE_SIZE),
                ("UserPages", user), ("PageTables", pts),
                ("BufferCache", len(self.bcache._c) * BLOCK), ("Dirty", self.bcache.dirty_count * BLOCK)]
        return "".join("%-14s%10d kB\n" % (k + ":", v // 1024) for k, v in rows) + \
            "%-14s%10d\n%-14s%10d\n" % ("FrameAllocs:", pmm.allocs, "FrameFrees:", pmm.frees)

    def proc_uptime(self):
        return "%.2f %.2f\n" % (self.sched.ticks / float(self.hz), self.sched.idle_ticks / float(self.hz))

    def proc_interrupts(self):
        lines = ["%4s %10s  %s" % ("VEC", "COUNT", "NAME")]
        for vec, name, count in self.intc.stats():
            lines.append("%4d %10d  %s" % (vec, count, name))
        lines.append("sondeos: %d" % self.intc.polls)
        return "\n".join(lines) + "\n"

    def proc_mounts(self):
        return "".join("%s %s %s %s 0 0\n" % (getattr(fs, "tag", fs.name), mp, fs.name,
                                              "ro" if getattr(fs, "readonly", False) else "rw")
                       for mp, fs in sorted(self.vfs.mounts.items()))

    def proc_devices(self):
        return "".join("%3d,%-3d %-8s %s\n" % (d.major, d.minor, d.name, d.description) for d in self.devices.all())

    def proc_version(self):
        import sys
        return "PyOS %s (CPython %s, %s) kernel-sha256 %s\n" % (
            VERSION, sys.version.split()[0], self.m.kind, self.bi.kernel_sha256[:16])

    def proc_cmdline(self):
        return self.bi.cmdline + "\n"

    def proc_filesystems(self):
        return "pyfs\nnodev devfs\nnodev procfs\n"

    def proc_stat(self):
        insns = sum(p.vm.icount for p in self.procs.values() if p.vm is not None)
        return ("ctxt %d\nticks %d\nprocesses %d\nsyscalls %d\npagefaults %d\n"
                "pvm_instructions %d\ncode_cache %d/%d\ncompile_ms %d\n" % (
                    self.sched.switches, self.sched.ticks, self.forks, self.idt.counts[VEC_SYSCALL],
                    self.idt.counts[VEC_PAGE_FAULT], insns, self.loader.hits, self.loader.misses,
                    self.loader.compile_ms) + self._pvmcode_stat())

    def _pvmcode_stat(self):
        pb = self.loader.prebuilt
        if pb is None:
            return "pvmcode 0/0\npvmcode_ms 0\n"
        return "pvmcode %d/%d\npvmcode_ms %d\n" % (pb.hits, pb.hits + len(pb.index), pb.decode_ms)

    def proc_cpuinfo(self):
        info = self.m.info()
        keys = ("platform", "cpu", "timer", "firmware", "kbd", "uart")
        out = "".join("%-10s: %s\n" % (k, info[k]) for k in keys if k in info)
        return out + "pvm       : CPU virtual de PyOS, ISA de pila, apropiación por instrucciones\n"

    def proc_net(self):
        return self.net.proc_text()

    def proc_gfx(self):
        return self.gfx.proc_text()

    def proc_linux(self):
        return self.linux.listing()

    def proc_latency(self):
        """Huecos entre sondeos de interrupciones (us): el máximo desde que arrancó el bucle
        del kernel y el de cada segundo reciente. Más el paso de compilación más largo."""
        lines = ["max_gap_us %d" % int(self._gap_max * 1e6),
                 self.gcpolicy.text(),
                 "compile_max_step_us %d" % int(self.compiler.max_step_s * 1e6),
                 "compile_jobs %d completed %d cancelled %d inflight_bytes %d" % (
                     len(self.compiler.jobs), self.compiler.completed, self.compiler.cancelled,
                     self.compiler.inflight)]
        slow = sorted(self._slow_sys.items(), key=lambda kv: -kv[1])[:8]
        if self.kdiag:
            lines.append("slow_syscalls " + " ".join("%s=%d" % (n, int(t * 1e6)) for n, t in slow))
        for what, (t, pid, name, n) in sorted(self.executor.slow.items()):
            lines.append("slow_%s_us %d pid %d %s insns %d" % (what, int(t * 1e6), pid, name, n))
        for sec, gap in list(self._gaps) + [(self._gap_sec, self._gap_sec_max)]:
            if sec >= 0:
                lines.append("s %d %d" % (sec, int(gap * 1e6)))
        return "\n".join(lines) + "\n"

    def proc_channels(self):
        return "".join("%-24s %6d %4d\n" % row for row in self.ipc.listing())

    def proc_pci(self):
        return "".join(line + "\n" for line in self.m.info().get("pci", [])) or "(sin bus PCI)\n"

    def proc_process_file(self, p, what):
        a = p.aspace
        if what == "status":
            rss = a.rss * 4 if a else 0
            pts = a.pt_pages * 4 if a else 0
            insns = p.vm.icount if p.vm is not None else 0
            acct = p.vm.mem if p.vm is not None else None
            cpu = p.rlimits.get("cpu")
            return ("Name:\t%s\nPid:\t%d\nPPid:\t%d\nUid:\t%d\nState:\t%s\nWChan:\t%s\nCpuTicks:\t%d\n"
                    "Instructions:\t%d\nSyscalls:\t%d\nVmRSS:\t%d kB\nVmPTE:\t%d kB\nFaults:\t%d\n"
                    "VmHeap:\t%d kB\nVmHeapPeak:\t%d kB\nMemQuota:\t%d kB\nCpuLimit:\t%s\n"
                    "Cwd:\t%s\nSignals:\t%s\nPgid:\t%d\nSid:\t%d\nNice:\t%d\nCaps:\t%s\n" % (
                        p.name, p.pid, p.ppid, p.uid, p.state, p.wait_channel or "-", p.cpu_ticks, insns,
                        p.syscalls, rss, pts, a.faults if a else 0,
                        (acct.used >> 10) if acct else 0, (acct.peak >> 10) if acct else 0,
                        (p.rlimits.get("mem") or 0) >> 10, "%d s" % cpu if cpu else "sin límite",
                        p.cwd, ",".join(str(s) for s in sorted(p.sighandlers)) or "-",
                        p.pgid, p.sid, p.nice, ",".join(sorted(p.caps)) or "-"))
        if what == "maps":
            return a.maps() if a else ""
        if what == "cmdline":
            return " ".join(p.argv) + "\n"
        if what == "fd":
            return "".join("%d %s\n" % (fd, of.path) for fd, of in sorted(p.fds.items()))
        if what == "stack":
            if p.vm is None:
                return ""
            out = []
            for f in p.vm.frames:
                pc = max(f.pc - 1, 0)
                line = f.code.lines[pc] if f.code.lines else 0
                out.append("%s:%d %s" % (f.code.filename, line, f.code.name))
            return "\n".join(reversed(out)) + "\n"
        raise KError(ENOEXEC)


def kernel_main(bootinfo):
    return Kernel(bootinfo).run()
