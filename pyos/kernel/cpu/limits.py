"""Límites de recursos de la PVM: coste acotado por instrucción y cuota de memoria por proceso.

El planificador solo puede expulsar a un proceso ENTRE instrucciones de la PVM. Una
instrucción que ejecuta C del anfitrión (`10 ** 10 ** 8`, `sum(range(10 ** 12))`,
`bytes(1 << 33)`, `round(5, -10 ** 8)`) o código de usuario anidado bajo una llamada de C
(`sorted(key=...)`, `__hash__`, un generador consumido por `sum()`) podía congelar el
kernel entero. Aquí se acota el coste de cada una de esas puertas:

- enteros de como mucho MAX_INT_BITS bits (y `pow` con módulo con un modelo de coste);
- las builtins de C recorren como mucho MAX_ITEMS elementos por llamada;
- anchos y precisiones de formato de como mucho MAX_WIDTH;
- el código de usuario anidado comparte un presupuesto de instrucciones por rodaja;
- toda reserva grande se comprueba contra la cuota de memoria ANTES de reservar.

La memoria que se acumula poco a poco (objetos pequeños en un bucle) la mide MemAccount,
que recorre el heap del proceso por partes entre rodaja y rodaja.
"""
import itertools
import operator
import re
import sys

MAX_INT_BITS = 1 << 17          # 131 072 bits (~39 500 dígitos): mul ~2 ms, str() ~22 ms en 3.6
MAX_ITEMS = 1000000             # elementos que una builtin de C recorre en una instrucción
MAX_LAZY_ITEMS = 200000         # ...si vienen de un iterador perezoso (coste por elemento
                                # desconocido: map/iter(callable) pueden llamar a Python)
MAX_WIDTH = 1 << 20             # ancho/precisión de formato
POW_MOD_COST = 6000000          # unidades del modelo de coste de pow(a, b, m) (~50 ms en 3.6)
NESTED_BUDGET = 250000          # instrucciones de usuario anidadas por rodaja (~0,1 s en 3.6)
NESTED_ENTRY = 20               # coste fijo de entrar en código anidado (en instrucciones)
DEFAULT_MEM_QUOTA = 64 << 20    # cuota de memoria por proceso por defecto
SYNC_STEP = 1000                # objetos que mide una reserva denegada antes de negarse

# Python >= 3.11 trae su propio límite (4300 dígitos) para int <-> str; 3.6 (UEFI) no. Los
# enteros de la PVM tienen como mucho MAX_INT_BITS (39 457 dígitos): mismo comportamiento en ambos.
if hasattr(sys, "set_int_max_str_digits"):
    sys.set_int_max_str_digits(40000)

_ctx = []                       # MemAccount del proceso en ejecución (pila: lo empuja la PVM)
_nested = [NESTED_BUDGET]       # presupuesto anidado restante en la rodaja actual


class LimitError(Exception):
    pass


def _fail_int():
    raise OverflowError("entero demasiado grande para la PVM (máximo %d bits)" % MAX_INT_BITS)


def _items_error(n, limit=None):
    raise OverflowError("demasiados elementos para una sola operación (%d, máximo %d): "
                        "recórrelos con un bucle" % (n, limit or (MAX_ITEMS if n > MAX_LAZY_ITEMS + 1 else MAX_LAZY_ITEMS)))


# ------------------------------------------------------------------ memoria
def need(nbytes):
    """Comprueba que el proceso actual puede reservar nbytes más. Lanza MemoryError."""
    if not _ctx:
        return
    acct = _ctx[-1]
    if acct is None:
        return
    acct.reserve(nbytes)


def _size_of_seq(s):
    t = type(s)
    if t is str:
        return sys.getsizeof(s)
    if t in (bytes, bytearray):
        return len(s)
    if t in (list, tuple):
        return 8 * len(s)
    return 0


# ------------------------------------------------------------------ recorridos acotados
_SIZED = (list, tuple, str, bytes, bytearray, dict, set, frozenset, range,
          type({}.keys()), type({}.values()), type({}.items()))


def _tail(it):
    """Cola de bounded(): si al iterador le quedaba algo tras MAX_LAZY_ITEMS, era demasiado."""
    for _ in it:
        _items_error(MAX_LAZY_ITEMS + 1)
    return
    yield


def bounded(it):
    """Devuelve `it` si su tamaño es conocido y aceptable, o un iterador perezoso que corta a
    los MAX_ITEMS elementos. Así ninguna builtin de C recorre sin límite, y any()/all()
    siguen cortocircuitando."""
    if type(it) in _SIZED:
        n = len(it)
        if n > MAX_ITEMS:
            _items_error(n)
        return it
    it = iter(it)
    # los primeros a velocidad de C (islice); la cola solo mira si sobra alguno
    return itertools.chain(itertools.islice(it, MAX_LAZY_ITEMS), _tail(it))


def materialize(it):
    """Como bounded(), pero siempre con tamaño conocido (para join, extend...)."""
    b = bounded(it)
    if type(b) in _SIZED:
        return b
    out = list(b)
    need(8 * len(out))
    return out


# ------------------------------------------------------------------ operadores
def _int_bits(v):
    return v.bit_length() if isinstance(v, int) else 0


def _is_int(v):
    return isinstance(v, int)


_SEQ = (str, bytes, bytearray, list, tuple)


def _index(v):
    """Convierte a entero, una sola vez, lo que C convertiría con __index__.

    Las guardas comprueban tamaños sobre enteros; un objeto con __index__ (clase de
    usuario) no es int y se saltaba la comprobación, pero C sí lo convertía después:
    `[0] * A()` reservaba lo que A.__index__ quisiera sin pasar por la cuota.
    Se llama al gancho aquí y a C se le pasa el int resultante (nunca dos llamadas:
    un gancho con estado podría devolver un valor pequeño y luego uno enorme)."""
    if isinstance(v, int):
        return v
    try:
        return operator.index(v)
    except TypeError:
        if hasattr(type(v), "__index__"):
            raise               # el gancho existe y ha fallado: C no debe volver a llamarlo
        return v                # sin __index__: C no lo convertirá (TypeError o __rmul__)


def g_mul(a, b):
    if _is_int(a) and _is_int(b):
        if _int_bits(a) + _int_bits(b) > MAX_INT_BITS:
            _fail_int()
    elif type(a) in _SEQ:
        b = _index(b)
        if _is_int(b) and b > 0:
            need(_size_of_seq(a) * b)
    elif type(b) in _SEQ:
        a = _index(a)
        if _is_int(a) and a > 0:
            need(_size_of_seq(b) * a)
    return a * b


def g_pow(a, b):
    if _is_int(a) and _is_int(b) and b > 0 and abs(a) > 1:
        if (a.bit_length() - 1) * b > MAX_INT_BITS or b > MAX_INT_BITS:
            _fail_int()
    return a ** b


def g_lshift(a, b):
    if _is_int(a) and _is_int(b) and a and b > 0 and a.bit_length() + b > MAX_INT_BITS:
        _fail_int()
    return a << b


def g_add(a, b):
    ta = type(a)
    if ta is type(b) and ta in (str, bytes, bytearray, list, tuple):
        need(_size_of_seq(a) + _size_of_seq(b))
    return a + b


_PCT = re.compile(r"%(?:\([^)]*\))?[-#0 +]*(\*|\d+)?(?:\.(\*|\d+))?[hlL]?[a-zA-Z%]")
_SPEC_NUM = re.compile(r"\d+")
_SEVEN = re.compile(r"\d{7}")


def check_spec(spec):
    """Ancho y precisión de una especificación de formato ('{:>1000000000}', f'{x:.9999999f}')."""
    if type(spec) is str and spec and _SEVEN.search(spec):
        for m in _SPEC_NUM.findall(spec):
            if len(m) > 7 or int(m) > MAX_WIDTH:
                raise ValueError("ancho o precisión de formato demasiado grande (máximo %d)" % MAX_WIDTH)


def _check_pct(fmt, args):
    if not isinstance(fmt, (str, bytes)):
        return
    f = fmt.decode("latin-1") if isinstance(fmt, bytes) else fmt
    # salida rápida: sin '*' y sin 7 dígitos seguidos, ningún ancho puede pasar de MAX_WIDTH
    if "%" not in f or ("*" not in f and not _SEVEN.search(f)):
        return
    stars = 0
    for m in _PCT.finditer(f):
        for g in m.groups():
            if g is None:
                continue
            if g == "*":
                stars += 1
            elif len(g) > 7 or int(g) > MAX_WIDTH:
                raise ValueError("ancho o precisión de formato demasiado grande (máximo %d)" % MAX_WIDTH)
    if stars:
        vals = args if type(args) is tuple else (args,)
        for v in vals:
            if _is_int(v) and abs(v) > MAX_WIDTH:
                raise ValueError("ancho o precisión de formato demasiado grande (máximo %d)" % MAX_WIDTH)


def g_mod(a, b):
    if type(a) in (str, bytes, bytearray):
        _check_pct(a, b)
    return a % b


def g_imul(a, b):
    if type(a) in (list, bytearray):
        b = _index(b)
        if _is_int(b) and b > 0:
            need(_size_of_seq(a) * b)
        a *= b
        return a
    return g_mul(a, b)


def g_iadd(a, b):
    if type(a) is list:
        b = materialize(b)
        need(8 * len(b))
        a += b
        return a
    if type(a) is bytearray and type(b) in (bytes, bytearray):
        need(len(b))
        a += b
        return a
    return g_add(a, b)


def guarded_binops(binops, inplace):
    """Tablas de operadores de la ISA con las operaciones caras protegidas."""
    from .isa import BINOP_INDEX
    b = list(binops)
    i = list(inplace)
    b[BINOP_INDEX["Mult"]] = g_mul
    b[BINOP_INDEX["Pow"]] = g_pow
    b[BINOP_INDEX["LShift"]] = g_lshift
    b[BINOP_INDEX["Add"]] = g_add
    b[BINOP_INDEX["Mod"]] = g_mod
    i[BINOP_INDEX["Mult"]] = g_imul
    i[BINOP_INDEX["Pow"]] = g_pow
    i[BINOP_INDEX["LShift"]] = g_lshift
    i[BINOP_INDEX["Add"]] = g_iadd
    i[BINOP_INDEX["Mod"]] = g_mod
    return b, i


# ------------------------------------------------------------------ builtins
def _wrap_iter_consumer(fn, name):
    def w(it, *a, **k):
        if "key" in k and k["key"] is not None:
            k["key"] = guard_callable(k["key"])
        return fn(bounded(it), *a, **k)
    w.__name__ = name
    return w


def _minmax(fn, name):
    def w(*a, **k):
        if "key" in k and k["key"] is not None:
            k["key"] = guard_callable(k["key"])
        if len(a) == 1:
            return fn(bounded(a[0]), **k)
        return fn(*a, **k)
    w.__name__ = name
    return w


def b_pow(a, b, m=None):
    if m is None:
        return g_pow(a, b)
    if _is_int(a) and _is_int(b) and _is_int(m):
        if m.bit_length() > MAX_INT_BITS:
            _fail_int()
        if b > 0 and b.bit_length() * (m.bit_length() / 30.0 + 1) ** 1.585 > POW_MOD_COST:
            raise OverflowError("pow() con módulo demasiado caro para una sola operación")
    return pow(a, b, m)


def b_round(x, n=None):
    if n is None:
        return round(x)
    n = _index(n)
    # round(5, -10**8) calcula 10**(10**8): si -n supera los dígitos de x, el resultado es 0
    if _is_int(x) and _is_int(n) and n < 0 and -n > x.bit_length() * 0.30103 + 2:
        return type(x)(0) if type(x) is not bool else 0
    return round(x, n)


def b_format(v, spec=""):
    check_spec(spec)
    return format(v, spec)


def b_iter(*a):
    if len(a) == 2:
        return iter(guard_callable(a[0]), a[1])
    return iter(*a)


def b_map(fn, *its):
    return map(guard_callable(fn), *its)


def b_filter(fn, it):
    return filter(guard_callable(fn) if fn is not None else None, it)


# Tipos que se pueden llamar directamente (no se pueden sustituir sin romper isinstance):
# se comprueban en la llamada, en la PVM (y aquí, cuando los llama C a través de map/key).
def _ctor_seq(t):
    def guard(args, kwargs):
        if args:
            v = args[0]
            if t in (bytes, bytearray) and _is_int(v):
                need(v)
                return None
            if t in (bytes, bytearray) and isinstance(v, str):
                need(4 * len(v))
                return None
            if t is int and isinstance(v, (str, bytes, bytearray)):
                if len(v) > 40000:
                    raise ValueError("cadena demasiado larga para int() (máximo 40000 caracteres)")
                return None
            if t is int:
                return None
            if t is str:
                return None
            b = bounded(v)
            if b is not v:
                return (b,) + tuple(args[1:])
            need(8 * len(v))
        return None
    return guard


CALL_GUARDS = {}
for _t in (list, tuple, set, frozenset, dict, bytes, bytearray, int):
    CALL_GUARDS[_t] = _ctor_seq(_t)


def guarded_call(fn, args, kwargs):
    """Aplica la guarda de un constructor de la lista (si la hay). Devuelve args (quizá nuevos)."""
    g = CALL_GUARDS.get(fn)
    if g is None:
        return args
    r = g(args, kwargs)
    return r if r is not None else args


def guard_callable(fn):
    """Si C va a llamar a `fn` (map, key=, iter(callable, sentinel)), que pase por las guardas."""
    try:
        g = CALL_GUARDS.get(fn)
    except TypeError:
        return fn
    if g is None:
        if fn in _WRAPPED_BY_ORIG:
            return _WRAPPED_BY_ORIG[fn]
        return fn

    def w(*a, **k):
        a = guarded_call(fn, a, k)
        return fn(*a, **k)
    return w


_WRAPPED_BY_ORIG = {}


def guard_builtins(b):
    """Sustituye en el diccionario de builtins de la PVM las funciones caras por versiones con
    límites. Los tipos (list, int, bytes...) se quedan: se protegen en el punto de llamada."""
    repl = {
        "sum": _wrap_iter_consumer(sum, "sum"),
        "sorted": _wrap_iter_consumer(sorted, "sorted"),
        "any": _wrap_iter_consumer(any, "any"),
        "all": _wrap_iter_consumer(all, "all"),
        "min": _minmax(min, "min"),
        "max": _minmax(max, "max"),
        "pow": b_pow,
        "round": b_round,
        "format": b_format,
        "iter": b_iter,
        "map": b_map,
        "filter": b_filter,
    }
    for name, fn in repl.items():
        if name in b:
            _WRAPPED_BY_ORIG[b[name]] = fn
            b[name] = fn
    return b


# ------------------------------------------------------------------ métodos
def _m_pad(o, name):
    meth = getattr(o, name)

    def w(width, *a):
        width = _index(width)
        if _is_int(width) and width > len(o):
            need(width * (4 if type(o) is str else 1))
        return meth(width, *a)
    return w


def _m_expandtabs(o, name):
    meth = getattr(o, name)

    def w(tabsize=8):
        tabsize = _index(tabsize)
        if _is_int(tabsize) and tabsize > 0:
            need(o.count("\t" if type(o) is str else b"\t") * tabsize + len(o))
        return meth(tabsize)
    return w


def _m_replace(o, name):
    meth = getattr(o, name)

    def w(old, new, count=-1):
        count = _index(count)
        try:
            n = (len(o) + 1) if not old else o.count(old)
            if _is_int(count) and count >= 0:
                n = min(n, count)
            grow = len(new) - len(old)
            if grow > 0:
                need(len(o) + n * grow)
        except TypeError:
            pass
        return meth(old, new, count)
    return w


def _m_join(o, name):
    meth = getattr(o, name)

    def w(it):
        it = materialize(it)
        need(sum(len(x) for x in it if hasattr(x, "__len__")) + 8 * len(it))
        return meth(it)
    return w


def _m_split(o, name):
    meth = getattr(o, name)

    def w(*a, **k):
        need(8 * (len(o) + 1))
        return meth(*a, **k)
    return w


def _m_grow(factor):
    def mk(o, name):
        meth = getattr(o, name)

        def w(*a, **k):
            need(factor * len(o))
            return meth(*a, **k)
        return w
    return mk


def _m_extend(o, name):
    meth = getattr(o, name)

    def w(*its):
        out = []
        for it in its:
            it = materialize(it)
            need(8 * len(it))
            out.append(it)
        return meth(*out)
    return w


def _m_sort(o, name):
    meth = getattr(o, name)

    def w(*a, **k):
        if len(o) > MAX_ITEMS:
            _items_error(len(o))
        if k.get("key") is not None:
            k["key"] = guard_callable(k["key"])
        return meth(*a, **k)
    return w


def _m_from_bytes(o, name):
    meth = getattr(o, name)

    def w(data, *a, **k):
        if hasattr(data, "__len__") and len(data) * 8 > MAX_INT_BITS:
            _fail_int()
        return meth(data, *a, **k)
    return w


def _m_to_bytes(o, name):
    meth = getattr(o, name)

    def w(length, *a, **k):
        length = _index(length)
        if _is_int(length):
            need(length)
        return meth(length, *a, **k)
    return w


def _m_fromkeys(o, name):
    meth = getattr(o, name)

    def w(it, *a):
        it = materialize(it)
        need(100 * len(it))
        return meth(it, *a)
    return w


_STRLIKE = (str, bytes, bytearray)
METHOD_GUARDS = {}
for _t in _STRLIKE:
    for _n in ("center", "ljust", "rjust", "zfill"):
        METHOD_GUARDS[(_t, _n)] = _m_pad
    METHOD_GUARDS[(_t, "expandtabs")] = _m_expandtabs
    METHOD_GUARDS[(_t, "replace")] = _m_replace
    METHOD_GUARDS[(_t, "join")] = _m_join
    for _n in ("split", "rsplit", "splitlines"):
        METHOD_GUARDS[(_t, _n)] = _m_split
METHOD_GUARDS[(str, "encode")] = _m_grow(4)
METHOD_GUARDS[(bytes, "decode")] = _m_grow(4)
METHOD_GUARDS[(bytearray, "decode")] = _m_grow(4)
METHOD_GUARDS[(bytes, "hex")] = _m_grow(2)
METHOD_GUARDS[(bytearray, "hex")] = _m_grow(2)
METHOD_GUARDS[(list, "extend")] = _m_extend
METHOD_GUARDS[(bytearray, "extend")] = _m_extend
METHOD_GUARDS[(set, "update")] = _m_extend
METHOD_GUARDS[(list, "sort")] = _m_sort
METHOD_GUARDS[(int, "from_bytes")] = _m_from_bytes
METHOD_GUARDS[(int, "to_bytes")] = _m_to_bytes
METHOD_GUARDS[(dict, "fromkeys")] = _m_fromkeys


def guard_method(o, name, value):
    """Sustituye un método caro de un objeto del anfitrión por su versión con límites."""
    t = o if isinstance(o, type) else type(o)
    mk = METHOD_GUARDS.get((t, name))
    if mk is None:
        return value
    if isinstance(o, type) and name not in ("from_bytes", "fromkeys"):
        def unbound(self, *a, **k):           # str.join(sep, it): sin vincular
            if not isinstance(self, o):
                return value(self, *a, **k)
            return mk(self, name)(*a, **k)
        return unbound
    return mk(o, name)


GUARDED_NAMES = frozenset(n for (_t, n) in METHOD_GUARDS)


# ------------------------------------------------------------------ contabilidad de memoria
class MemAccount(object):
    """Memoria de un proceso de la PVM.

    `reserve()` se llama antes de cada reserva grande: comprueba la cuota con lo medido más
    lo reservado desde la última medida. `scan()` mide de verdad: recorre por partes todo lo
    alcanzable desde los marcos del proceso (los objetos compartidos se cuentan una vez).
    """
    __slots__ = ("quota", "used", "pending", "peak", "passes", "kills", "_st", "_seen", "_acc",
                 "_excl", "_since", "roots")

    def __init__(self, quota=DEFAULT_MEM_QUOTA, exclude=()):
        self.quota = quota
        self.used = 0              # última medida completa (bytes)
        self.pending = 0           # reservado desde entonces (estimación)
        self.peak = 0
        self.passes = 0
        self.kills = 0
        self._st = None
        self._seen = None
        self._acc = 0
        self._excl = frozenset(id(x) for x in exclude)
        self._since = 0            # instrucciones desde la última medida
        self.roots = None          # función que devuelve las raíces del proceso (para medir)

    def reserve(self, nbytes):
        if nbytes <= 0:
            return
        if nbytes <= self.quota and self.used + self.pending + nbytes > self.quota \
                and self.roots is not None:
            # `used`/`pending` pueden estar desfasados (no ven lo que se ha liberado): antes de
            # negar la reserva se avanza la medida un poco (SYNC_STEP objetos, ~0,5 ms en 3.6).
            # Un heap pequeño se mide entero aquí; uno grande se termina de medir a lo largo
            # de varias denegaciones o de las rodajas siguientes. Ninguna congela.
            if not self.scanning:
                self.start(self.roots())
            self.step(SYNC_STEP)
        if nbytes > self.quota or self.used + self.pending + nbytes > self.quota:
            raise MemoryError("cuota de memoria del proceso agotada (%d MB): se pedían %d bytes"
                              % (self.quota >> 20, nbytes))
        self.pending += nbytes

    def tick(self, executed):
        self._since += executed

    def charge(self, nbytes):
        """Variación estimada fuera de las guardas (objetos pequeños creados o liberados)."""
        self.pending = max(0, self.pending + nbytes)

    @property
    def estimate(self):
        return self.used + self.pending

    @property
    def scanning(self):
        return self._st is not None

    def start(self, roots):
        self._st = [iter([roots])]
        self._seen = set()
        self._acc = 0

    def step(self, budget):
        """Avanza la medida unos `budget` objetos. Devuelve True si el proceso supera la cuota.

        Trabaja por bloques de CHUNK objetos y casi todo el trabajo lo hace C (map, compress,
        chain): tamaños, contadores de referencias y tipos de un bloque entero de una vez. Un
        objeto con un solo dueño (refcount 3: su contenedor, el bloque y el argumento) solo
        puede alcanzarse por un camino y se cuenta directamente; los compartidos, que son
        pocos, pasan por el conjunto `seen` para contarse una sola vez."""
        st = self._st
        if st is None:
            return False
        seen, excl = self._seen, self._excl
        acc = self._acc
        getsize, grc = sys.getsizeof, sys.getrefcount
        quota = self.quota
        islice, compress, chain = itertools.islice, itertools.compress, itertools.chain
        n = 0
        while st and n < budget:
            try:
                chunk = list(islice(st[-1], CHUNK))
            except RuntimeError:                 # dict/set modificado mientras se medía
                st.pop()
                continue
            if not chunk:
                st.pop()
                continue
            n += len(chunk)
            uniq = list(map(_le, map(grc, chunk), _rep(UNIQUE_REFS)))
            types = list(map(type, chunk))
            kinds = set(types)
            acc += sum(compress(map(getsize, chunk), uniq))
            # hijos de los contenedores con un solo dueño, sin bucle de Python (solo las
            # máscaras de los tipos que hay en el bloque)
            if kinds & _SEQS:
                seqs = list(compress(chunk, map(_and, uniq, map(_SEQS.__contains__, types))))
                if seqs:
                    st.append(chain.from_iterable(seqs))
            if dict in kinds:
                dicts = list(compress(chunk, map(_and, uniq, map(_DICTS.__contains__, types))))
                if dicts:
                    st.append(chain.from_iterable(map(dict.values, dicts)))
                    st.append(chain.from_iterable(map(dict.keys, dicts)))
            if not kinds <= _FAST:
                # objetos internos de la PVM, instancias de clases de usuario...: uno a uno
                for o in compress(chunk, map(_and, uniq, map(_not, map(_FAST.__contains__, types)))):
                    ch = _children(o)
                    if ch is not None:
                        st.append(ch)
            if all(uniq):
                if acc > quota:
                    break
                continue
            # compartidos: una sola vez cada uno
            shared = list(compress(chunk, map(_not, uniq)))
            for i, o in dict(zip(map(id, shared), shared)).items():
                if i in seen or i in excl:
                    continue
                seen.add(i)
                try:
                    acc += getsize(o)
                except TypeError:
                    acc += 64
                ch = _children(o)
                if ch is not None:
                    st.append(ch)
            if acc > quota:
                break
        self._acc = acc
        if acc > quota:
            self._finish(acc)
            return True
        if not st:
            self._finish(acc)
        return False

    def _finish(self, acc):
        self.used = acc
        self.pending = 0
        self.peak = max(self.peak, acc)
        self.passes += 1
        self._since = 0
        self._st = self._seen = None

    def measure(self, roots, budget=10 ** 7):
        """Medida completa de una vez (tests y `ps`)."""
        self.start(roots)
        while self._st is not None:
            if self.step(budget):
                break
        return self.used


def _children(o):
    t = type(o)
    if t in (list, tuple, set, frozenset):
        return iter(o) if o else None
    if t is dict:
        return itertools.chain.from_iterable(o.items()) if o else None
    if t in _ATOMS:
        return None
    s = _SLOT_KIDS.get(t)
    if s is not None:
        return iter([getattr(o, a, None) for a in s])
    if isinstance(o, type):
        if o.__dict__.get("_pvm_class"):
            return iter(list(o.__dict__.values()))
        return None
    if getattr(t, "_pvm_class", False) or isinstance(o, BaseException):
        d = getattr(o, "__dict__", None)
        kids = [d] if d else []
        if isinstance(o, BaseException):
            kids.append(o.args)
        return iter(kids) if kids else None
    return None


_ATOMS = frozenset([int, float, complex, bool, str, bytes, bytearray, type(None), range])
_SLOT_KIDS = {}
_SEQS = frozenset([list, tuple, set, frozenset])
_DICTS = frozenset([dict])
CHUNK = 512
UNIQUE_REFS = 3            # contenedor + bloque + argumento de getrefcount: un solo dueño
_le, _and, _not = operator.le, operator.and_, operator.not_
_rep = itertools.repeat
_FAST = _ATOMS | _SEQS | _DICTS


def register_pvm_types(**types):
    """La PVM declara qué campos de sus objetos internos pertenecen al proceso."""
    for t, attrs in types.values():
        _SLOT_KIDS[t] = attrs


# ------------------------------------------------------------------ presupuesto anidado
def nested_reset():
    _nested[0] = NESTED_BUDGET


def nested_left():
    return _nested[0]


def nested_spend(n):
    _nested[0] -= n + NESTED_ENTRY


def nested_exhausted():
    raise TimeoutError("código de usuario llamado desde una operación del sistema (sorted, "
                       "sum, __hash__...) superó su tiempo: más de %d instrucciones sin "
                       "devolver el control al planificador" % NESTED_BUDGET)


