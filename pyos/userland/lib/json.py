# /lib/json.py — analizador JSON (RFC 8259) con límites, para la API de GitHub (UC en línea).
# include("/lib/json.py");  v = json_loads(texto)   -> dict, list, str, int, float, bool, None
# Lanza JsonError con la posición. Límites: 2 MiB de texto, profundidad 32, 100 000 valores.
JSON_MAX = 2 * 1024 * 1024
JSON_DEPTH = 32
JSON_VALUES = 100000


class JsonError(ValueError):
    pass


class _J:
    def __init__(self, s):
        self.s = s
        self.i = 0
        self.n = 0

    def err(self, msg):
        raise JsonError(tr("JSON: %s en la posición %d") % (msg, self.i))

    def ws(self):
        s, i = self.s, self.i
        while i < len(s) and s[i] in " \t\r\n":
            i += 1
        self.i = i

    def value(self, depth):
        self.n += 1
        if self.n > JSON_VALUES:
            self.err(tr("demasiados valores"))
        if depth > JSON_DEPTH:
            self.err(tr("demasiada profundidad"))
        self.ws()
        if self.i >= len(self.s):
            self.err(tr("fin inesperado"))
        c = self.s[self.i]
        if c == "{":
            return self.obj(depth)
        if c == "[":
            return self.arr(depth)
        if c == '"':
            return self.string()
        for lit, v in (("true", True), ("false", False), ("null", None)):
            if self.s.startswith(lit, self.i):
                self.i += len(lit)
                return v
        return self.number()

    def obj(self, depth):
        self.i += 1
        out = {}
        self.ws()
        if self.s[self.i:self.i + 1] == "}":
            self.i += 1
            return out
        while True:
            self.ws()
            if self.s[self.i:self.i + 1] != '"':
                self.err(tr("se esperaba una clave"))
            k = self.string()
            self.ws()
            if self.s[self.i:self.i + 1] != ":":
                self.err(tr("se esperaba ':'"))
            self.i += 1
            out[k] = self.value(depth + 1)
            self.ws()
            c = self.s[self.i:self.i + 1]
            self.i += 1
            if c == "}":
                return out
            if c != ",":
                self.err(tr("se esperaba ',' o '}'"))

    def arr(self, depth):
        self.i += 1
        out = []
        self.ws()
        if self.s[self.i:self.i + 1] == "]":
            self.i += 1
            return out
        while True:
            out.append(self.value(depth + 1))
            self.ws()
            c = self.s[self.i:self.i + 1]
            self.i += 1
            if c == "]":
                return out
            if c != ",":
                self.err(tr("se esperaba ',' o ']'"))

    def string(self):
        self.i += 1
        s = self.s
        parts = []
        start = self.i
        while True:
            j = self.i
            while j < len(s) and s[j] != '"' and s[j] != "\\" and s[j] >= " ":
                j += 1
            if j >= len(s):
                self.err(tr("cadena sin cerrar"))
            parts.append(s[self.i:j])
            c = s[j]
            if c == '"':
                self.i = j + 1
                return "".join(parts)
            if c < " ":
                self.i = j
                self.err(tr("carácter de control en una cadena"))
            e = s[j + 1:j + 2]
            if e == "u":
                h = s[j + 2:j + 6]
                if len(h) != 4 or any(x not in "0123456789abcdefABCDEF" for x in h):
                    self.i = j
                    self.err(tr("escape \\u no válido"))
                cp = int(h, 16)
                self.i = j + 6
                h2 = s[self.i + 2:self.i + 6]
                if 0xD800 <= cp < 0xDC00 and s[self.i:self.i + 2] == "\\u" and len(h2) == 4 and \
                        all(x in "0123456789abcdefABCDEF" for x in h2):
                    lo = int(h2, 16)
                    if 0xDC00 <= lo < 0xE000:
                        cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00)
                        self.i += 6
                parts.append(chr(cp))
                continue
            m = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}.get(e)
            if m is None:
                self.i = j
                self.err(tr("escape no válido"))
            parts.append(m)
            self.i = j + 2

    def number(self):
        s, i = self.s, self.i
        j = i
        if s[j:j + 1] == "-":
            j += 1
        while j < len(s) and s[j] in "0123456789.eE+-":
            j += 1
        text = s[i:j]
        if not _num_ok(text):
            self.err(tr("valor no válido"))
        if len(text) > 64:
            self.err(tr("número demasiado largo"))
        self.i = j
        try:
            return float(text) if any(c in text for c in ".eE") else int(text)
        except ValueError:
            self.err(tr("número no válido"))


def _digits(t, k):
    n = k
    while n < len(t) and t[n] in "0123456789":
        n += 1
    return n


def _num_ok(t):
    """Gramática de número de RFC 8259: -?(0|[1-9]d*)(.d+)?([eE][+-]?d+)?"""
    k = 1 if t[:1] == "-" else 0
    if t[k:k + 1] == "0":
        k += 1
    elif t[k:k + 1] in ("1", "2", "3", "4", "5", "6", "7", "8", "9"):
        k = _digits(t, k)
    else:
        return False
    if t[k:k + 1] == ".":
        n = _digits(t, k + 1)
        if n == k + 1:
            return False
        k = n
    if t[k:k + 1] in ("e", "E"):
        k += 1
        if t[k:k + 1] in ("+", "-"):
            k += 1
        n = _digits(t, k)
        if n == k:
            return False
        k = n
    return k == len(t)


def json_loads(text):
    if isinstance(text, bytes):
        if len(text) > JSON_MAX:
            raise JsonError(tr("JSON demasiado grande"))
        try:
            text = text.decode("utf-8")
        except UnicodeDecodeError:                  # 2.0.1: también es un JSON no válido
            raise JsonError(tr("JSON con UTF-8 no válido"))
    if len(text) > JSON_MAX:
        raise JsonError(tr("JSON demasiado grande"))
    p = _J(text)
    v = p.value(0)
    p.ws()
    if p.i != len(text):
        p.err(tr("texto de más tras el valor"))
    return v
