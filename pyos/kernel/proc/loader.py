"""Cargador de programas: fuente Python -> código PVM, con caché por SHA-256.

Los programas de usuario se ejecutan en la PVM, no en el intérprete del host:
el aislamiento lo da la propia CPU virtual (atributos internos opacos, sin
import, builtins mínimos, syscalls como única salida).
"""
import builtins
import hashlib

from ..cpu.compiler import CompileError, compile_source
from ..cpu.limits import guard_builtins
from ..errors import KError, EFBIG, ENOEXEC

# Compilar no se puede expropiar: todo el sistema espera. En QEMU (TCG) compilar 64 KiB son
# ~6 s y 256 KiB ~23 s. Este tope acota el peor caso (antes: exec de un fichero de hasta ~4 MiB,
# minutos parado). El fichero más grande del sistema tiene 67 KB.
COMPILE_MAX = 256 * 1024

SAFE_BUILTINS = [
    "abs", "all", "any", "ascii", "bin", "bool", "bytearray", "bytes", "callable", "chr",
    "dict", "divmod", "enumerate", "filter", "float", "format", "frozenset", "hash", "hex",
    "int", "isinstance", "issubclass", "iter", "len", "list", "map", "max", "min", "next",
    "oct", "ord", "pow", "range", "repr", "reversed", "round", "set", "slice", "sorted",
    "str", "sum", "tuple", "type", "zip", "True", "False", "None", "NotImplemented", "Ellipsis",
    "Exception", "ArithmeticError", "AssertionError", "AttributeError", "EOFError",
    "IndexError", "KeyError", "LookupError", "MemoryError", "NameError", "NotImplementedError",
    "OSError", "OverflowError", "RecursionError", "RuntimeError", "StopIteration",
    "TypeError", "UnicodeDecodeError", "UnicodeEncodeError", "ValueError", "ZeroDivisionError",
    "BrokenPipeError", "FileNotFoundError", "FileExistsError", "IsADirectoryError",
    "NotADirectoryError", "PermissionError", "InterruptedError", "ProcessLookupError",
    "ChildProcessError", "UnboundLocalError", "KeyboardInterrupt", "SyntaxError", "TimeoutError",
]


def build_builtins():
    b = {}
    for name in SAFE_BUILTINS:
        if hasattr(builtins, name):
            b[name] = getattr(builtins, name)
    return guard_builtins(b)


class Loader(object):
    def __init__(self, limit=64, clock=None):
        self._cache = {}
        self.limit = limit
        self.hits = self.misses = 0
        self.clock = clock
        self.compile_ms = 0.0          # tiempo total compilando (fallos de caché), para /proc/stat
        self.prebuilt = None           # cpu.pvmcache.Prebuilt del volumen de sistema (2.1)

    def lookup(self, key):
        """Code en caché para el sha256 (hex) de la fuente, o None (cuenta como acierto/fallo).
        Busca primero en memoria y después en el código precompilado del sistema."""
        code = self._cache.get(key)
        if code is None and self.prebuilt is not None:
            code = self.prebuilt.get(key, self.clock)
            if code is not None:
                self.store(key, code)
        if code is not None:
            self.hits += 1
        else:
            self.misses += 1
        return code

    def store(self, key, code):
        if len(self._cache) >= self.limit:
            self._cache.pop(next(iter(self._cache)))
        self._cache[key] = code

    @staticmethod
    def check_size(source, path):
        if len(source) > COMPILE_MAX:
            raise KError(EFBIG, "%s: %d bytes; se compilan como mucho %d" % (path, len(source), COMPILE_MAX))

    def load(self, source, path):
        self.check_size(source, path)
        key = hashlib.sha256(source).hexdigest()
        code = self.lookup(key)
        if code is not None:
            return code
        try:
            text = source.decode("utf-8")
        except UnicodeDecodeError as e:
            raise KError(ENOEXEC, "%s: %s" % (path, e))
        t0 = self.clock() if self.clock is not None else None
        try:
            code = compile_source(text, path)
        except CompileError as e:
            raise KError(ENOEXEC, str(e))
        finally:
            if t0 is not None:
                self.compile_ms += (self.clock() - t0) * 1000.0
        self.store(key, code)
        return code
