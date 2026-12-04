"""Código PVM precompilado del sistema (2.1): `/lib/pyos/pvmcode`, en el volumen verificado.

Compilar es lo que más tarda en abrir un programa (LOOK: ~8,7 s de ~9,5 s en QEMU). El código
del sistema no cambia entre arranques, así que mkimage lo compila al construir la imagen y lo
mete en el volumen de sistema, protegido por verity y firmado en el manifiesto: lo que lee el
kernel es exactamente lo que se construyó.

Reglas:
- La clave es el sha256 de la fuente, la misma que la caché del cargador. Solo se usa el código
  de una fuente idéntica byte a byte; cualquier otro fichero se compila como siempre.
- Cada entrada es un `marshal` (versión 2, la lee el CPython 3.6 de UEFI) de tuplas, listas y
  valores simples, comprimido con zlib (1,4 MB -> 0,4 MB en 2.1). marshal no es seguro ante datos maliciosos, y por eso solo se lee del volumen
  de sistema: quien pudiera falsificarlo tendría la clave que firma también el kernel. Además el
  kernel comprueba la estructura de cada Code (tipos de los campos, longitudes, opcodes y
  referencias entre códigos) antes de usarlo.
- `PVMC_ABI` cambia si cambia el compilador o el ISA. Si el fichero no es de este ABI, o algo no
  cuadra, se ignora y se compila: la caché solo acelera, nunca decide.

Este módulo corre en el kernel (CPython 3.6 en UEFI) y en el host al construir la imagen.
"""
import hashlib
import marshal
import zlib

from .isa import Code, NUM_OPS

# Súbelo al cambiar compiler.py, chunkparse.py o isa.py (lo vigila tests/test_pvmcache.py).
PVMC_ABI = 1
MAGIC = b"PYOS-PVMC"
PATH = "/lib/pyos/pvmcode"
MARSHAL_VERSION = 2     # sin referencias (FLAG_REF, versión >= 3): la salida de la 3/4 depende de
                        # los contadores de referencias del anfitrión y en CPython 3.6 dos builds
                        # seguidas no daban los mismos bytes. La 2 es reproducible (y más pequeña).
MAX_ENTRY = 8 * 1024 * 1024             # tope de una entrada descomprimida

_KINDS = ("module", "function", "class")
_SCALARS = (type(None), bool, int, float, str, bytes)
_NFIELDS = 20


class Unsupported(Exception):
    """Algo que el formato no representa: ese fichero se queda sin precompilar."""


# ------------------------------------------------------------------ codificar (host)
def _plain(v):
    """Comprueba que `v` solo lleva lo que el formato admite (y ningún Code)."""
    t = type(v)
    if t in _SCALARS:
        return
    if t is tuple or t is list:
        for x in v:
            _plain(x)
        return
    raise Unsupported(t.__name__)


def _flatten(code, out):
    """Code -> índice en `out`; los hijos van antes que el padre (orden posterior)."""
    patches = []
    args = []
    for i, a in enumerate(code.args):
        if type(a) is tuple and any(type(x) is Code for x in a):
            parts = list(a)
            for j, x in enumerate(parts):
                if type(x) is Code:
                    patches.append((i, j, _flatten(x, out)))
                    parts[j] = None
            a = tuple(parts)
        _plain(a)
        args.append(a)
    for v in (code.consts, code.cell_of_arg):
        _plain(v)
    if any(op >= NUM_OPS for op in code.ops):
        raise Unsupported("opcode")
    out.append((code.name, code.filename, code.kind, bytes(code.ops), args, list(code.lines),
                list(code.consts), code.nlocals, list(code.varnames), list(code.cellvars),
                list(code.freevars), code.argcount, list(code.kwonly), code.vararg, code.kwarg,
                code.is_gen, list(code.cell_of_arg), code.firstline, code.simple,
                tuple(patches)))
    return len(out) - 1


def encode(code):
    if type(code) is not Code:
        raise Unsupported("no es Code")
    out = []
    _flatten(code, out)
    return zlib.compress(marshal.dumps((PVMC_ABI, out), MARSHAL_VERSION), 9)


def build(sources, compile_fn):
    """{ruta: bytes de fuente} -> bytes de `pvmcode`. Las fuentes que no compilan o que usan
    algo que el formato no representa se quedan fuera (el kernel las compilará)."""
    blobs = {}
    for path in sorted(sources):
        src = sources[path]
        key = hashlib.sha256(src).hexdigest()
        if key in blobs:
            continue
        try:
            blobs[key] = encode(compile_fn(src.decode("utf-8"), path))
        except Exception:                       # noqa: BLE001 - sin caché para ese fichero
            continue
    index, data, off = [], [], 0
    for key in sorted(blobs):
        b = blobs[key]
        index.append("%s %d %d\n" % (key, off, len(b)))
        data.append(b)
        off += len(b)
    head = ("%s %d\n%d\n" % (MAGIC.decode("ascii"), PVMC_ABI, len(index))).encode("ascii")
    return head + "".join(index).encode("ascii") + b"".join(data)


# ------------------------------------------------------------------ decodificar (kernel)
def _strs(v):
    if type(v) is not list:
        raise ValueError("lista de nombres")
    for x in v:
        if type(x) is not str:
            raise ValueError("nombre")
    return v


def _opt_str(v):
    if v is not None and type(v) is not str:
        raise ValueError("nombre")
    return v


def _bool(v):
    if type(v) is not bool:
        raise ValueError("bool")
    return v


def _uint(v):
    if type(v) is not int or v < 0:
        raise ValueError("entero")
    return v


def decode(blob):
    """bytes de una entrada -> Code del módulo, o ValueError."""
    try:
        d = zlib.decompressobj()
        raw = d.decompress(blob, MAX_ENTRY)
        if d.unconsumed_tail or not d.eof or d.unused_data:
            raise ValueError("zlib: entrada incompleta o demasiado grande")
        top = marshal.loads(raw)
    except zlib.error as e:
        raise ValueError("zlib: %s" % e)
    except (EOFError, TypeError) as e:
        raise ValueError("marshal: %s" % e)
    if type(top) is not tuple or len(top) != 2 or top[0] != PVMC_ABI or type(top[1]) is not list:
        raise ValueError("cabecera")
    built = []
    for rec in top[1]:
        if type(rec) is not tuple or len(rec) != _NFIELDS:
            raise ValueError("registro")
        (name, filename, kind, ops, args, lines, consts, nlocals, varnames, cellvars, freevars,
         argcount, kwonly, vararg, kwarg, is_gen, coa, firstline, simple, patches) = rec
        if type(name) is not str or type(filename) is not str or kind not in _KINDS:
            raise ValueError("cabecera de código")
        if type(ops) is not bytes or type(args) is not list or type(lines) is not list:
            raise ValueError("instrucciones")
        n = len(ops)
        if len(args) != n or len(lines) != n:
            raise ValueError("longitudes")
        if n and max(ops) >= NUM_OPS:
            raise ValueError("opcode")
        if type(consts) is not list or type(coa) is not list or type(patches) is not tuple:
            raise ValueError("campos")
        c = Code(name, filename, kind)
        c.ops = list(ops)
        c.lines = lines
        c.consts = consts
        c.nlocals = _uint(nlocals)
        c.varnames = _strs(varnames)
        c.cellvars = _strs(cellvars)
        c.freevars = _strs(freevars)
        c.argcount = _uint(argcount)
        c.kwonly = _strs(kwonly)
        c.vararg = _opt_str(vararg)
        c.kwarg = _opt_str(kwarg)
        c.is_gen = _bool(is_gen)
        for t in coa:
            if type(t) is not tuple or len(t) != 2 or type(t[0]) is not int or \
                    type(t[1]) is not int:
                raise ValueError("cell_of_arg")
        c.cell_of_arg = coa
        c.firstline = _uint(firstline)
        c.simple = _bool(simple)
        if c.nlocals < len(c.varnames) or c.argcount > len(c.varnames):
            raise ValueError("locales")
        for p in patches:
            if type(p) is not tuple or len(p) != 3:
                raise ValueError("referencia")
            i, j, k = p
            if (type(i) is not int or type(j) is not int or type(k) is not int or
                    not 0 <= i < n or not 0 <= k < len(built)):
                raise ValueError("referencia")
            a = args[i]
            if type(a) is not tuple or not 0 <= j < len(a) or a[j] is not None:
                raise ValueError("referencia")
            args[i] = a[:j] + (built[k],) + a[j + 1:]
        c.args = args
        built.append(c)
    if not built or built[-1].kind != "module":
        raise ValueError("no es un módulo")
    return built[-1]


# ------------------------------------------------------------------ el fichero en el kernel
class Prebuilt(object):
    """Índice de `pvmcode` y lectura bajo demanda. `read(off, n)` lee del fichero; solo se
    guarda en memoria el índice (110 entradas en 2.1), no el código."""

    def __init__(self, read, size):
        self.read = read
        self.index = {}
        self.base = 0
        self.size = size
        self.hits = self.rejected = 0
        self.decode_ms = 0.0

    @classmethod
    def parse(cls, read, size):
        """El índice o ValueError (formato, ABI u offsets que no cuadran)."""
        self = cls(read, size)
        head = read(0, min(size, 64 * 1024))
        nl1 = head.find(b"\n")
        nl2 = head.find(b"\n", nl1 + 1)
        if nl1 < 0 or nl2 < 0:
            raise ValueError("cabecera")
        magic = head[:nl1].split(b" ")
        if len(magic) != 2 or magic[0] != MAGIC:
            raise ValueError("no es pvmcode")
        if magic[1] != str(PVMC_ABI).encode("ascii"):
            raise ValueError("ABI %s (el kernel usa %d)" % (magic[1].decode("ascii", "replace"),
                                                             PVMC_ABI))
        count = int(head[nl1 + 1:nl2])
        need = nl2 + 1 + count * 90                      # 64 + espacio + números + \n
        if need > len(head):
            head = read(0, min(size, need))
        pos = nl2 + 1
        for _ in range(count):
            nl = head.find(b"\n", pos)
            if nl < 0:
                raise ValueError("índice")
            key, off, n = head[pos:nl].decode("ascii").split(" ")
            if len(key) != 64:
                raise ValueError("clave")
            self.index[key] = (int(off), int(n))
            pos = nl + 1
        self.base = pos
        for off, n in self.index.values():
            if off < 0 or n <= 0 or self.base + off + n > size:
                raise ValueError("entrada fuera del fichero")
        return self

    def get(self, key, clock=None):
        """Code del sha256 `key` o None (no está, o no se pudo decodificar: se compila)."""
        ent = self.index.get(key)
        if ent is None:
            return None
        t0 = clock() if clock is not None else None
        try:
            off, n = ent
            blob = self.read(self.base + off, n)
            if len(blob) != n:
                raise ValueError("lectura corta")
            code = decode(blob)
        except (ValueError, UnicodeDecodeError, IndexError, TypeError):
            self.rejected += 1
            self.index.pop(key, None)                   # no se vuelve a intentar
            return None
        finally:
            if t0 is not None:
                self.decode_ms += (clock() - t0) * 1000.0
        self.hits += 1
        return code


__all__ = ["PVMC_ABI", "PATH", "Prebuilt", "Unsupported", "build", "decode", "encode"]
