"""Análisis sintáctico por trozos (2.0): ast.parse no se puede expropiar, así que el texto se
parte en trozos de sentencias completas que se analizan por separado.

Resultado: el MISMO árbol que ast.parse del fichero entero (tipos, valores y posiciones,
lineno/col_offset y, en 3.8+, end_lineno/end_col_offset); lo comprueban los tests.

Cómo:
- Fronteras candidatas: líneas con la sangría exacta de la región que empiezan una sentencia
  (no comentario, no continuación `else/elif/except/finally`, no tras una línea acabada en
  barra invertida). Una candidata puede estar dentro de una cadena o de un paréntesis: por
  eso una frontera solo es real si el trozo anterior se analiza ENTERO sin error. Un trozo
  que acaba dentro de una cadena, un paréntesis o un decorador falla, y se une al siguiente.
- Regiones anidadas: si una sentencia es grande y es `def`/`class`, se analiza su cabecera
  con un cuerpo `pass` provisional y su cuerpo como otra región. Las regiones sangradas se
  analizan envueltas en `if 1:`, sin tocar el texto (las cadenas no cambian).
- Números de línea: se anteponen líneas en blanco para que el trozo caiga en su sitio (el
  tokenizador de C las salta: ~13 ns cada una; renumerar el árbol en Python costaba 2,4 veces
  el propio análisis). Con más de PAD_MAX líneas delante se renumera, por pasos.

Tope: lo que no se puede partir (una sola sentencia, o una cabecera, mayor que `max_atomic`)
se rechaza con TooBig: es lo que acota el tiempo que el sistema pasa sin atender a nadie.

Casos que se analizan enteros, como antes (sin partir): ficheros pequeños, con bytes nulos
(fallan sin analizar nada) o con `barry_as_FLUFL` (cambia la gramática de lo que sigue).

Errores de sintaxis: si un trozo falla por algo que no es "falta texto" (fin de fichero,
paréntesis o cadena sin cerrar, bloque vacío) y el error está antes de su última línea, el
error es real y se informa. Si falla por falta de texto, se amplía.
"""
import ast
import re
from itertools import accumulate

CHUNK_TARGET = 2048         # bytes por trozo analizado de una vez (objetivo)
MAX_ATOMIC = 16384          # lo máximo que se analiza de una vez; más es TooBig
STEP_LINES = 512            # líneas recorridas entre cesiones del control
STEP_NODES = 1024           # nodos renumerados entre cesiones del control
PAD_MAX = 32768             # líneas en blanco antepuestas como mucho (más: se renumera)

_CONT = ("else", "elif", "except", "finally")
_EOFISH = ("EOF", "never closed", "unterminated", "expected an indented block",
           "expected 'except' or 'finally'")


class TooBig(Exception):
    """Una parte que no se puede analizar por trozos supera max_atomic."""

    def __init__(self, lineno, size, limit, cause=None):
        msg = "sentencia de más de %d bytes (lo máximo que se analiza de una vez)" % limit
        if cause is not None:       # lo más probable: un error que deja algo abierto
            msg += ", o error de sintaxis en la línea %s: %s" % (cause.lineno, cause.msg)
        Exception.__init__(self, msg)
        self.lineno, self.size, self.limit, self.msg = lineno, size, limit, msg


class _Fail(Exception):
    """Una región anidada no se pudo partir: la sentencia que la contiene se trata entera."""


def gparse(source, filename="<unknown>", target=CHUNK_TARGET, max_atomic=MAX_ATOMIC):
    """Generador: cede el control entre trozos y devuelve el ast.Module. SyntaxError y
    ValueError, como ast.parse; TooBig si algo indivisible supera max_atomic."""
    if len(source) <= target or "\0" in source or "barry_as_FLUFL" in source:
        if len(source) > max_atomic and "\0" not in source:
            raise TooBig(1, len(source), max_atomic)
        tree = ast.parse(source, filename)
        yield
        return tree
    text = source.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    p = _Parser(lines, filename, target, max_atomic)
    try:
        body = yield from p.region(0, len(lines), "", top=True)
    except SyntaxError as e:
        # El mensaje exacto de ast.parse puede depender del resto del fichero (en 3.10+, ante
        # un error genérico, el analizador tokeniza lo que queda para buscar uno anterior). Si
        # lo que queda desde la última frontera válida cabe en el tope, se analiza para dar el
        # mismo error; si no, vale el error del trozo (el programa falla igual).
        t = p.last_good
        rest = "\n".join(lines[t:]) + "\n"
        if len(rest) <= max_atomic:
            text, shift = _place(rest, t, "")
            try:
                ast.parse(text, filename)
            except SyntaxError as e2:
                _shift_error(e2, shift)
                raise e2
        raise e
    tree = ast.parse("", filename)          # Module vacío con los campos de esta versión
    tree.body = body
    return tree


class _Parser(object):
    def __init__(self, lines, filename, target, max_atomic):
        self.lines = lines
        self.filename = filename
        self.target = target
        self.max_atomic = max_atomic
        self.last_good = 0          # línea donde empieza lo aún no validado (nivel superior)
        self.prefix = [0]
        self.prefix.extend(accumulate(map(len, lines)))     # en C: sin un bucle largo aquí

    # ----------------------------------------------------------- fronteras
    def _candidates(self, a, b, indent):
        """Inicios de sentencia posibles en [a, b) con la sangría exacta `indent`."""
        lines = self.lines
        n = len(indent)
        out = [a]
        for i in range(a + 1, b):
            line = lines[i]
            if len(line) > n and line.startswith(indent):
                c = line[n]
                if c in " \t\x0c#":
                    continue
                if lines[i - 1].endswith("\\"):
                    continue
                if c in "eEf" and _starts_cont(line, n):
                    continue
                out.append(i)
            if i & 511 == 0:
                yield
        return out

    def _size(self, a, b):
        return self.prefix[b] - self.prefix[a] + (b - a)          # + los saltos de línea

    # ----------------------------------------------------------- análisis de un trozo
    def _parse(self, a, b, indent):
        """ast de las líneas [a, b): lista de sentencias y el desplazamiento de líneas que
        falta aplicarles (0 casi siempre). SyntaxError con el lineno real si falla."""
        text, shift = _place("\n".join(self.lines[a:b]) + "\n", a, indent)
        try:
            tree = ast.parse(text, self.filename)
        except SyntaxError as e:
            _shift_error(e, shift)
            raise
        stmts = tree.body[0].body if indent else tree.body
        return stmts, shift

    def _last_code_line(self, a, b):
        for i in range(b - 1, a - 1, -1):
            s = self.lines[i].strip()
            if s and not s.startswith("#"):
                return i
        return a

    def _eofish(self, e, a, b):
        """True si el fallo puede deberse a que el trozo se cortó demasiado pronto."""
        msg = str(getattr(e, "msg", "") or "")
        if any(k in msg for k in _EOFISH):
            return True
        return e.lineno is None or e.lineno - 1 >= self._last_code_line(a, b)

    # ----------------------------------------------------------- regiones
    def region(self, a, b, indent, top=False):
        """Sentencias de las líneas [a, b) (todas en el bloque de sangría `indent`)."""
        starts = yield from self._candidates(a, b, indent)
        starts.append(b)
        out = []
        k = 0                       # índice en starts del inicio del trozo actual
        nst = len(starts) - 1
        while k < nst:
            s = starts[k]
            if top:
                self.last_good = s
            j = k + 1               # el trozo es starts[k] .. starts[j]
            size = self._size(s, starts[j])
            if size > self.target and self._splittable(s, starts[j], indent):
                try:
                    node = yield from self._split_def(s, starts[j], indent)
                    out.append(node)
                    k = j
                    continue
                except _Fail:
                    pass
            while j < nst and size + self._size(starts[j], starts[j + 1]) <= self.target:
                size += self._size(starts[j], starts[j + 1])
                j += 1
            last_err = None
            while True:
                if size > self.max_atomic:
                    raise TooBig(s + 1, size, self.max_atomic, last_err)
                try:
                    stmts, shift = self._parse(s, starts[j], indent)
                    break
                except SyntaxError as e:
                    if j >= nst or not self._eofish(e, s, starts[j]):
                        if top or not self._eofish(e, s, starts[j]):
                            raise
                        raise _Fail()           # región anidada: que la trate el padre
                    # se cortó antes de tiempo: se amplía (al doble, como poco una sentencia)
                    last_err = e
                    want = size * 2
                    j += 1
                    size = self._size(s, starts[j])
                    while j < nst and size < want:
                        j += 1
                        size = self._size(s, starts[j])
                    yield
            yield
            if shift:
                yield from _gshift(stmts, shift)
            out.extend(stmts)
            k = j
        return out

    def _splittable(self, a, b, indent):
        n = len(indent)
        for i in range(a, min(b, a + 64)):
            line = self.lines[i]
            if len(line) <= n:
                continue
            rest = line[n:]
            if rest.startswith("@"):
                continue
            return rest.startswith("def ") or rest.startswith("class ")
        return False

    def _split_def(self, a, b, indent):
        """def/class grande: cabecera con un cuerpo provisional y el cuerpo como región."""
        lines = self.lines
        n = len(indent)
        for h in range(a, min(b - 1, a + 64)):
            if self._size(a, h + 1) > self.max_atomic:
                break
            first = None                     # primera línea de código del cuerpo
            for i in range(h + 1, b):
                s = lines[i].strip()
                if s and not s.startswith("#"):
                    first = i
                    break
            if first is None:
                raise _Fail()
            body_line = lines[first]
            body_indent = body_line[:len(body_line) - len(body_line.lstrip(" \t"))]
            if len(body_indent) <= n or not body_indent.startswith(indent):
                continue
            head = "\n".join(lines[a:h + 1]) + "\n" + body_indent + "pass\n"
            text, shift = _place(head, a, indent)
            try:
                tree = ast.parse(text, self.filename)
            except SyntaxError:
                continue
            stmts = tree.body[0].body if indent else tree.body
            if len(stmts) != 1 or stmts[0].__class__ not in (ast.FunctionDef, ast.ClassDef):
                raise _Fail()
            node = stmts[0]
            dummy_line = h + 2 - shift           # la línea del "pass" provisional
            if len(node.body) != 1 or node.body[0].__class__ is not ast.Pass \
                    or node.body[0].lineno != dummy_line:
                raise _Fail()
            yield
            node.body = []
            if shift:
                yield from _gshift([node], shift)
            body = yield from self.region(h + 1, b, body_indent)
            if not body:
                raise _Fail()
            node.body = body
            last = body[-1]
            if hasattr(last, "end_lineno"):
                node.end_lineno = last.end_lineno
                node.end_col_offset = last.end_col_offset
            return node
        raise _Fail()


def _place(body, a, indent):
    """Texto a analizar para que la línea 0 de `body` sea la línea a+1 del fichero, y el
    desplazamiento que quede por aplicar (si el relleno superaría PAD_MAX)."""
    pad = a - 1 if indent else a
    head = "if 1:\n" if indent else ""
    if pad <= PAD_MAX:
        return "\n" * pad + head + body, 0
    return head + body, pad


_LINE_RE = re.compile(r"\bline (\d+)")


def _shift_error(e, shift):
    """Lleva un SyntaxError de un trozo a las líneas del fichero (también las que cita el
    mensaje: "detected at line N", "after 'if' statement on line N")."""
    if not shift:
        return
    if e.lineno is not None:
        e.lineno += shift
    if getattr(e, "end_lineno", None) is not None:
        e.end_lineno += shift
    if e.msg and "line " in e.msg:
        e.msg = _LINE_RE.sub(lambda m: "line %d" % (int(m.group(1)) + shift), e.msg)


def _starts_cont(line, n):
    for kw in _CONT:
        if line.startswith(kw, n):
            m = n + len(kw)
            if m == len(line) or not (line[m].isalnum() or line[m] == "_"):
                return True
    return False


_POS_CACHE = {}


def _gshift(nodes, shift):
    """Suma `shift` a lineno/end_lineno de los nodos y de todo lo que contienen."""
    AST = ast.AST
    stack = list(nodes)
    count = 0
    while stack:
        node = stack.pop()
        cls = node.__class__
        info = _POS_CACHE.get(cls)
        if info is None:
            attrs = getattr(cls, "_attributes", ())
            info = _POS_CACHE[cls] = ("lineno" in attrs, "end_lineno" in attrs, cls._fields)
        if info[0]:
            ln = getattr(node, "lineno", None)
            if ln is not None:
                node.lineno = ln + shift
            if info[1]:
                el = getattr(node, "end_lineno", None)
                if el is not None:
                    node.end_lineno = el + shift
        for name in info[2]:
            v = getattr(node, name, None)
            if v.__class__ is list:
                for x in v:
                    if isinstance(x, AST):
                        stack.append(x)
            elif isinstance(v, AST):
                stack.append(v)
        count += 1
        if count & (STEP_NODES - 1) == 0:
            yield
