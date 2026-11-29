"""Etapa 1 de PyOS 2.0 (D13: fija; nunca la actualiza UC, se corrige reinstalando).

Elige una de las dos copias del bootloader de la ESP y le cede la máquina:

    \\pyos\\boot\\A\\bootloader.zip   \\pyos\\boot\\B\\bootloader.zip
    \\pyos\\state\\boot.0             \\pyos\\state\\boot.1     (fichero de estado, dos copias)

- Usa la copia válida del estado con mayor secuencia (UC-51) y escribe siempre la otra.
- Comprueba el SHA-256 de la copia elegida contra el estado ANTES de importarla (UC-53); si no
  coincide o falla al importarse, prueba la otra.
- Si hay una copia en prueba (actualización del bootloader), le descuenta un intento antes de
  arrancarla; sin intentos, vuelve a la vigente (SPEC_UC §8.4).

No verifica firmas a propósito: el hash lo escribió el kernel después de verificar la firma del
manifiesto, y así este código, que no se puede corregir desde UC, no lleva criptografía propia
(solo hashlib, en C). Es corto para poder revisarlo entero.
"""
import hashlib
import importlib.abc
import importlib.util
import io
import sys
import zipfile

STATE_MAGIC = "PYOSBLSTATE 1"
COPIES = ("A", "B")
FW_PACKAGE = "pyosfw"
EXIT_NOBOOT = 3


class EspDir(object):
    """Ficheros de la ESP (o de un directorio del anfitrión que hace de ESP). En UEFI, Python.efi
    escribe en la FAT con open(); la HAL emulada usa <imagen>.esp/."""

    def __init__(self, base, sep="/"):
        self.base, self.sep = base, sep
        self.writes = 0
        self.cut_at = None              # pruebas: corte de luz en la escritura n

    def path(self, rel):
        return self.base + self.sep + rel.replace("/", self.sep)

    def read(self, rel):
        try:
            with open(self.path(rel), "rb") as f:
                return f.read()
        except (OSError, IOError):
            return None

    def write(self, rel, data):
        self.writes += 1
        if self.cut_at is not None and self.writes >= self.cut_at:
            with open(self.path(rel), "r+b" if self.read(rel) is not None else "wb") as f:
                f.write(data[:len(data) // 2])          # la escritura queda a medias
            raise KeyboardInterrupt("corte de luz (ESP)")
        with open(self.path(rel), "wb") as f:
            f.write(data)
            f.flush()


def _state_text(st):
    body = "%s\nseq: %d\ncurrent: %s\ntrial: %s\ntries: %d\nsha_A: %s\nsha_B: %s\n" % (
        STATE_MAGIC, st["seq"], st["current"], st["trial"] or "-", st["tries"],
        st["sha"]["A"] or "-", st["sha"]["B"] or "-")
    return (body + "sum: " + hashlib.sha256(body.encode("ascii")).hexdigest() + "\nend\n").encode()


def parse_state(data):
    if not data or len(data) > 1024:
        return None
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        return None
    if not text.endswith("\nend\n"):
        return None
    body, sep, tail = text[:-4].rpartition("sum: ")
    if not sep or tail.strip() != hashlib.sha256(body.encode("ascii")).hexdigest():
        return None
    lines = body.splitlines()
    if not lines or lines[0] != STATE_MAGIC:
        return None
    f = dict(l.split(": ", 1) for l in lines[1:] if ": " in l)
    try:
        st = {"seq": int(f["seq"]), "current": f["current"], "trial": f["trial"],
              "tries": int(f["tries"]),
              "sha": {"A": f["sha_A"], "B": f["sha_B"]}}
    except (KeyError, ValueError):
        return None
    if st["current"] not in COPIES or st["trial"] not in COPIES + ("-",):
        return None
    st["trial"] = None if st["trial"] == "-" else st["trial"]
    for c in COPIES:
        if st["sha"][c] == "-":
            st["sha"][c] = None
    return st


def read_state(esp):
    """(estado válido de mayor secuencia, índice de esa copia) o (None, None)."""
    best, which = None, None
    for i in (0, 1):
        st = parse_state(esp.read("state/boot.%d" % i))
        if st is not None and (best is None or st["seq"] > best["seq"]):
            best, which = st, i
    return best, which


def write_state(esp, st, current_copy):
    """Escribe en la copia del estado que NO es la vigente (UC-51)."""
    st = dict(st, sha=dict(st["sha"]))
    st["seq"] += 1
    target = 1 - current_copy if current_copy is not None else 0
    esp.write("state/boot.%d" % target, _state_text(st))
    return st, target


class ZipImporter(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Importa el paquete `pyosfw` desde los bytes ya verificados del zip (sin tocar disco)."""

    def __init__(self, data, package):
        self.package = package
        zf = zipfile.ZipFile(io.BytesIO(data))
        try:
            self.files = dict((n, zf.read(n)) for n in zf.namelist() if n.endswith(".py"))
        finally:
            zf.close()
        self._paths = {}

    def find_spec(self, fullname, path=None, target=None):
        if fullname != self.package and not fullname.startswith(self.package + "."):
            return None
        rel = fullname.replace(".", "/")
        for cand in (rel + "/__init__.py", rel + ".py"):
            if cand in self.files:
                spec = importlib.util.spec_from_loader(fullname, self,
                                                       is_package=cand.endswith("__init__.py"))
                spec.origin = "pyos-esp:/" + cand
                self._paths[fullname] = cand
                return spec
        return None

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        cand = self._paths[module.__name__]
        module.__file__ = module.__spec__.origin
        exec(compile(self.files[cand].decode("utf-8"), module.__file__, "exec"), module.__dict__)

    def install(self):
        for name in [m for m in sys.modules if m == self.package or m.startswith(self.package + ".")]:
            del sys.modules[name]
        sys.meta_path[:] = [f for f in sys.meta_path if not isinstance(f, ZipImporter)]
        sys.meta_path.insert(0, self)


def candidates(esp, say):
    """Aplica el estado (descuenta un intento a la copia en prueba) y devuelve las copias que
    coinciden con su hash, en orden de preferencia: ([(copia, bytes)], estado, índice, prueba)."""
    st, which = read_state(esp)
    if st is None:
        return None, None, None, None
    order = [st["current"]]
    trial = st["trial"]
    if trial is not None and trial != st["current"]:
        if st["tries"] > 0:
            st2 = dict(st, tries=st["tries"] - 1)
            st, which = write_state(esp, st2, which)
            order = [trial, st["current"]]
        else:
            say("etapa 1: el bootloader %s no se confirmó; vuelvo al %s\n" % (trial, st["current"]))
            st, which = write_state(esp, dict(st, trial=None, tries=0), which)
            trial = None
    out = []
    for copy in order + [c for c in COPIES if c not in order]:
        data = esp.read("boot/%s/bootloader.zip" % copy)
        want = st["sha"].get(copy)
        if data is None or want is None or hashlib.sha256(data).hexdigest() != want:
            say("etapa 1: la copia %s del bootloader no coincide con su hash\n" % copy)
            continue
        out.append((copy, data))
    return out, st, which, trial


def load_firmware(esp, say):
    """Elige, comprueba e importa una copia. Devuelve (módulo firmware, info) o (None, motivo)."""
    cands, st, which, trial = candidates(esp, say)
    if cands is None:
        return None, "sin fichero de estado del bootloader válido"
    for copy, data in cands:
        try:
            ZipImporter(data, FW_PACKAGE).install()
            fw = importlib.import_module(FW_PACKAGE + ".boot.firmware")
        except Exception as e:          # copia rota: probar la otra
            say("etapa 1: no se pudo cargar el bootloader %s: %s\n" % (copy, e))
            continue
        return fw, {"copy": copy, "trial": copy == trial, "state": st, "state_copy": which}
    return None, "ninguna copia del bootloader es válida"


def boot(machine, esp, mode=None, say=None):
    """Arranca la máquina con el bootloader de la ESP. Devuelve el código de salida."""
    if say is None:
        def say(text):
            machine.console.write(text.replace("\n", "\r\n").encode("utf-8"))
    machine.esp = esp
    try:
        fw, info = load_firmware(esp, say)
    except KeyboardInterrupt:
        say("\n[corte de corriente]\n")
        return 4
    if fw is None:
        say("No bootable device: %s\n" % info)
        return EXIT_NOBOOT
    machine.boot_copy = info
    return fw.power_on(machine, mode)
