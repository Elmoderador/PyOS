"""Carga de programas en un proceso: espacio de direcciones nuevo y PVM nueva."""
from ..cpu.vm import PVM, Frame, SyscallGate
from ..errors import KError, EACCES, ENOEXEC, ENOMEM
from ..fs.vfs import O_RDONLY
from ..interrupts import VEC_PAGE_FAULT
from ..mm.pmm import OutOfMemory
from ..mm.vmm import PROT_EXEC, PROT_READ, TEXT_BASE, AddressSpace

LIBPY = "/lib/libpy.py"


class ImageLoader(object):
    """Colaboradores:

    - `vfs`, `pmm`, `loader` (compilador con caché), `builtins` e `idt` (fallos de página);
    - `new_account(p)`: cuenta de memoria de la PVM del proceso;
    - `nested_syscall(p)`: manejador de syscalls hechas desde código invocado por el host;
    - `log(msg, level)`.
    """

    def __init__(self, vfs, pmm, loader, builtins, idt, new_account, nested_syscall, log):
        self.vfs = vfs
        self.pmm = pmm
        self.loader = loader
        self.builtins = builtins
        self.idt = idt
        self.new_account = new_account
        self.nested_syscall = nested_syscall
        self.log = log

    def page_fault_handler(self, aspace):
        return lambda pf: self.idt.dispatch(VEC_PAGE_FAULT, aspace, pf)

    def read_file(self, path, cwd="/"):
        st = self.vfs.stat(path, cwd)
        if st["type"] != "file":
            raise KError(EACCES, "no es un fichero regular")
        of = self.vfs.open(path, O_RDONLY, cwd)
        try:
            chunks = []
            while True:
                c = of.read(65536)
                if not c:
                    break
                chunks.append(c)
            return b"".join(chunks)
        finally:
            of.close()

    @staticmethod
    def _load_segment(aspace, base, image, name):
        aspace.map(base, max(len(image), 1), PROT_READ | PROT_EXEC, name)
        aspace.write(base, image, force=True)
        return aspace.read(base, len(image))

    def load(self, p, path, argv, image=None, lib=None):
        """Carga `path` en `p`. Si falla, `p` queda como estaba. `image`/`lib`: los bytes ya
        leídos (y compilados por pasos) por la syscall: se usan esos y no se relee el disco,
        para no compilar de golpe otra versión si el fichero cambió entretanto."""
        abspath = self.vfs.normalize(path, p.cwd)
        if image is None:
            image = self.read_file(abspath)
        if lib is None:
            lib = self.read_file(LIBPY)
        aspace = AddressSpace(self.pmm)
        aspace.fault_handler = self.page_fault_handler(aspace)
        try:
            text = self._load_segment(aspace, TEXT_BASE, image, abspath)
            libtext = self._load_segment(aspace, aspace.find_free(len(lib) or 1), lib, LIBPY)
            lib_code = self.loader.load(libtext, LIBPY)
            code = self.loader.load(text, abspath)
        except OutOfMemory:
            aspace.destroy()
            raise KError(ENOMEM)
        except KError as e:
            aspace.destroy()
            if e.errno == ENOEXEC:
                self.log("exec: rechazado %s" % e.args[1], "warn")
            raise
        except Exception:
            aspace.destroy()
            raise
        if p.aspace is not None:
            p.aspace.destroy()
        p.aspace = aspace
        gate = SyscallGate(p.pid)
        g = {"__name__": "__main__", "syscall": gate}
        vm = PVM(self.builtins, gate, self.nested_syscall(p))
        vm.mem = self.new_account(p)
        vm.frames.append(Frame(code, g))
        vm.frames.append(Frame(lib_code, g))
        p.vm = vm
        p.globals = g
        p.phase = "module"
        p.name = abspath.rsplit("/", 1)[-1]
        p.image = abspath
        p.argv = list(argv)
        p.sighandlers = {}
