"""Herramientas de idiomas de PyOS (en el anfitrión).

    python3 -m pyos.tools.i18n candidatos FICHERO...   textos que parecen de la interfaz
    python3 -m pyos.tools.i18n envolver FICHERO...     los envuelve en tr("...") (in situ)
    python3 -m pyos.tools.i18n extraer                 pyos/locale/plantilla/<dominio>.json
    python3 -m pyos.tools.i18n comprobar               catálogos: marcadores, glifos, sobrantes
    python3 -m pyos.tools.i18n estado                  cuánto falta por traducir en cada idioma

Modelo (gettext sin gettext): el texto original en español es la clave. Las traducciones viven
en pyos/locale/<código>/<dominio>.json ({original: traducción}) y mkimage las convierte en
/usr/share/locale/<código>/<dominio>.cat, el formato que lee tr() en /lib/libpy.py.

Dominios: "look" (todo lo de pyos/packages/look), "facil" (lectura fácil: textos alternativos,
más simples, para los mismos originales) y "sistema" (el resto del espacio de usuario).
"""
import ast
import hashlib
import io
import json
import re
import sys
import tokenize
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
LOCALE_SRC = PKG / "locale"
SOURCES = [PKG / "userland", PKG / "packages"]
DOMAINS = ("sistema", "look", "facil")
# Directorio de catálogo -> qué es. "base" = traducción completa; "variante" = solo lo que
# cambia respecto a su base (en-GB sobre en, pt-BR sobre pt, ca-AD y ca-valencia sobre ca,
# es-419 sobre el original). es-ES solo tiene catálogo de lectura fácil.
CATALOGS = {
    "es-ES": "original", "es-419": "variante", "en": "base", "en-GB": "variante",
    "pt": "base", "pt-BR": "variante", "ca": "base", "ca-AD": "variante",
    "ca-valencia": "variante", "eu": "base", "gl": "base", "de": "base", "fr": "base",
    "it": "base",
}
BASE_OF = {"es-419": "es-ES", "en-GB": "en", "pt-BR": "pt", "ca-AD": "ca", "ca-valencia": "ca"}
HEADER = "#PYOS-CAT 1"
# Formato 2 (2.1.0), para los catálogos completos de "sistema" y "look": los textos originales
# van UNA vez en /usr/share/locale/<dominio>.ids y cada idioma guarda solo sus traducciones, una
# por línea y en el mismo orden (línea vacía = sin traducir). Ocupa ~45 % menos. La etiqueta
# (sha-256 de la lista) va en las dos cabeceras: si no coinciden, el catálogo se ignora en vez
# de traducir con las líneas desplazadas.
HEADER2 = "#PYOS-CAT 2"
IDS_HEADER = "#PYOS-IDS 1"
SHARED_DOMAINS = ("sistema", "look")

# Llamadas cuyos argumentos de texto NO son de la interfaz (claves, rutas, protocolos...).
NOT_UI_CALLS = {
    "split", "rsplit", "replace", "startswith", "endswith", "find", "rfind", "index", "rindex",
    "partition", "rpartition", "strip", "lstrip", "rstrip", "join", "count", "encode", "decode",
    "read_file", "write_file", "open", "listdir", "stat", "exists", "spawn", "exec", "execv",
    "run_capture", "include", "syscall", "klog", "chan_listen", "chan_connect", "conf_get",
    "conf_set", "ev_subscribe", "int", "float", "bytes", "bytearray", "isinstance", "getattr",
    "program_path", "mkdir", "unlink", "rename", "rmdir", "chdir", "spawn_caps", "cap_get",
    "cap_drop", "cap_keep", "kbdlayout", "pycompile", "ttyctl", "gfx_draw", "fdctl",
    "https_get", "https_download", "resolve", "connect", "json_loads", "history_add",
    "setrlimit", "getrlimit", "tr", "trn", "ord", "chr", "fromhex", "hex", "unhexlify",
    "sha256", "check_output", "parse_version", "is_reserved", "copy_tree", "remove_tree",
    "field", "proc_field", "send_all",
}
# notify(topic, data) / ev_publish(bus, topic, data): el tema es un identificador
TOPIC_ARG = {"notify": 0, "ev_publish": 1}
WORD = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]{3,}")
IDENT = re.compile(r"^[\w.\-/:@=+,*?\[\]<>|&%$#~^!]*$")


def looks_ui(s):
    """¿Parece texto para personas? (frase, etiqueta con mayúscula, mensaje)."""
    t = s.strip()
    if re.fullmatch(r"[A-ZÁÉÍÓÚÑ][a-záéíóúüñ]{1,2}[.:!?]?", t):
        return True                     # "Sí", "No", "Ir", "Ver"
    if not s or not WORD.search(s):
        return False
    if t.startswith(("/", "./", "http://", "https://", "#!")) and " " not in t:
        return False
    if re.fullmatch(r"[\s%sdifr.0-9x\-:/,()\[\]|*+=]*", t):
        return False
    if " " not in t and "\n" not in t:
        if re.fullmatch(r"[A-ZÁÉÍÓÚÑ][a-záéíóúüñ]+(\.\.\.|…|:)?", t):
            return True                 # etiqueta: "Aceptar", "Archivo", "Guardar..."
        if re.fullmatch(r"[A-ZÁÉÍÓÚÑ][a-záéíóúüñ]+[a-záéíóúüñ ]*[.:!?]", t):
            return True
        return False
    if IDENT.match(t) and not re.search(r"[áéíóúñ]", t):
        # sin espacios de verdad: "a b" sí; "uc.auto=no" no
        return " " in t and len(WORD.findall(t)) >= 1 and not re.fullmatch(r"[\w.\-]+ [\w.\-]+", t) \
            or len(WORD.findall(t)) >= 2
    return True



class _Constants(ast.NodeTransformer):
    """CPython 3.6/3.7 dan Str/Num/Bytes/NameConstant en vez de Constant (que es lo que usa este
    módulo): se convierten para que la extracción dé lo mismo en el 3.6 del arranque UEFI."""
    def _c(self, node, value):
        return ast.copy_location(ast.Constant(value=value), node)

    def visit_Str(self, node):
        return self._c(node, node.s)

    def visit_Bytes(self, node):
        return self._c(node, node.s)

    def visit_Num(self, node):
        return self._c(node, node.n)

    def visit_NameConstant(self, node):
        return self._c(node, node.value)


def parse(src):
    tree = ast.parse(src)
    if sys.version_info < (3, 8):
        tree = _Constants().visit(tree)
    return tree

class Finder(ast.NodeVisitor):
    """Encuentra constantes de texto que parecen de la interfaz y no están en un contexto de
    clave/comparación. Devuelve [(nodo, motivo)] y el conjunto de textos usados como clave."""

    def __init__(self):
        self.found = []
        self.keyish = set()
        self.skip = set()

    def mark_skip(self, node):
        for n in ast.walk(node):
            if isinstance(n, ast.Constant) and isinstance(n.value, str):
                self.skip.add(id(n))
                self.keyish.add(n.value)

    def visit_Expr(self, node):
        if isinstance(node.value, ast.Constant):        # docstring o texto suelto
            self.skip.add(id(node.value))
        self.generic_visit(node)

    def visit_Compare(self, node):
        for n in [node.left] + node.comparators:
            if isinstance(n, (ast.Constant, ast.Tuple, ast.List, ast.Set)):
                self.mark_skip(n)
        self.generic_visit(node)

    def visit_Subscript(self, node):
        sl = node.slice
        if isinstance(sl, ast.Constant):
            self.mark_skip(sl)
        self.generic_visit(node)

    def visit_Dict(self, node):
        for k in node.keys:
            if k is not None:
                self.mark_skip(k)
        self.generic_visit(node)

    def visit_keyword(self, node):
        self.generic_visit(node)

    def visit_Call(self, node):
        f = node.func
        name = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else "")
        if name in NOT_UI_CALLS:
            for a in node.args:
                self.mark_skip(a)
            if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Constant):
                self.mark_skip(f.value)         # ", ".join(...), "x".split
        elif name in TOPIC_ARG and len(node.args) > TOPIC_ARG[name]:
            self.mark_skip(node.args[TOPIC_ARG[name]])
        elif name == "get" and node.args:
            self.mark_skip(node.args[0])        # d.get("clave", "texto por defecto")
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Constant) and f.attr in (
                "join", "split", "replace", "strip", "startswith", "endswith", "count"):
            self.mark_skip(f.value)
        self.generic_visit(node)

    def visit_Constant(self, node):
        if isinstance(node.value, str) and id(node) not in self.skip and looks_ui(node.value):
            self.found.append(node)


def _parents(tree):
    par = {}
    for n in ast.walk(tree):
        for c in ast.iter_child_nodes(n):
            par[id(c)] = n
    return par


def candidates(src):
    tree = parse(src)
    f = Finder()
    f.visit(tree)
    par = _parents(tree)
    out = []
    for node in f.found:
        if id(node) in f.skip:
            continue
        p = par.get(id(node))
        # ya envuelto
        if isinstance(p, ast.Call) and isinstance(p.func, ast.Name) and p.func.id in ("tr", "trn"):
            continue
        out.append(node)
    return out, f.keyish


def _offsets(src):
    starts, pos = [0], 0
    for line in src.splitlines(True):
        pos += len(line)
        starts.append(pos)
    return starts


def _char_col(lines, lineno, col):
    """ast da columnas en bytes UTF-8; aquí hacen falta caracteres."""
    return len(lines[lineno - 1].encode("utf-8")[:col].decode("utf-8"))


def wrap_source(src):
    """Envuelve en tr() las constantes candidatas. Devuelve (nuevo texto, [envueltas], [dudosas])."""
    nodes, keyish = candidates(src)
    starts = _offsets(src)
    lines = src.splitlines(True)
    edits, wrapped, doubtful = [], [], []
    for n in nodes:
        a = starts[n.lineno - 1] + _char_col(lines, n.lineno, n.col_offset)
        b = starts[n.end_lineno - 1] + _char_col(lines, n.end_lineno, n.end_col_offset)
        text = src[a:b]
        if not (text.startswith(("'", '"')) or text[:2] in ("u'", 'u"')):
            continue
        if n.value in keyish:
            doubtful.append((n.lineno, n.value))  # el mismo texto se usa como clave: revisar
        edits.append((a, b, "tr(%s)" % text))
        wrapped.append((n.lineno, n.value))
    for a, b, rep in sorted(edits, reverse=True):
        src = src[:a] + rep + src[b:]
    return src, wrapped, doubtful


# ------------------------------------------------------------------ extracción
def domain_of(path):
    rel = Path(path).resolve().relative_to(PKG).as_posix()
    return "look" if rel.startswith("packages/look/") else "sistema"


def _const_str(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def extract_file(path):
    """{msgid: [ubicaciones]} de tr("...") y trn(n, "...", "...") de un fichero."""
    src = Path(path).read_text(encoding="utf-8")
    out = {}
    for n in ast.walk(parse(src)):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
            args = []
            if n.func.id == "tr" and n.args:
                args = [n.args[0]]
            elif n.func.id in ("trn", "plural") and len(n.args) >= 3:
                args = n.args[1:3]
            for a in args:
                s = _const_str(a)
                if s is not None:
                    out.setdefault(s, []).append("%s:%d" % (Path(path).relative_to(PKG).as_posix(),
                                                            n.lineno))
    return out


def source_files():
    for root in SOURCES:
        for p in sorted(root.rglob("*.py")):
            if "__pycache__" not in p.parts:
                yield p


def data_msgids():
    """Textos que no están en el código sino en ficheros de datos que se muestran traducidos:
    descripciones de servicios (/etc/svc/*.svc) y de paquetes (PKGINFO)."""
    out = {}
    files = sorted((PKG / "userland" / "etc" / "svc").glob("*.svc"))
    files += sorted((PKG / "packages").glob("*/PKGINFO"))
    for f in files:
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.startswith("description:"):
                d = line.split(":", 1)[1].strip()
                if d:
                    out.setdefault(d, []).append(f.relative_to(PKG).as_posix())
    return out


def extract_all():
    doms = {"sistema": {}, "look": {}}
    for p in source_files():
        for k, locs in extract_file(p).items():
            doms[domain_of(p)].setdefault(k, []).extend(locs)
    for k, locs in data_msgids().items():
        doms["sistema"].setdefault(k, []).extend(locs)
    return doms


PLACEHOLDER = re.compile(r"%(?:\([a-z_]+\))?[-#0 +]*\d*(?:\.\d+)?[sdifrxXc%]")


def placeholders(s):
    """Marcadores de formato en orden: con %-formato posicional, el orden importa
    (cambiarlo intercambia los valores o rompe el formato). Los nombrados no dependen del orden."""
    ms = [m for m in PLACEHOLDER.findall(s) if m != "%%"]
    return sorted(ms) if any(m.startswith("%(") for m in ms) else ms


def load_catalog(code, domain):
    p = LOCALE_SRC / code / (domain + ".json")
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def escape_line(s):
    return s.replace("\n", "\\n")


def build_cat(code, domain, msgids=None):
    """Bytes del .cat de un catálogo (solo entradas con traducción y, si se da, aún en uso)."""
    cat = load_catalog(code, domain)
    lines = [HEADER + " %s %s" % (code, domain)]
    for k in sorted(cat):
        v = cat[k]
        if not isinstance(v, str) or not v or (msgids is not None and k not in msgids):
            continue
        lines.append(escape_line(k))
        lines.append(escape_line(v))
    return ("\n".join(lines) + "\n").encode("utf-8")


def ids_list(msgids):
    """(etiqueta, [msgid escapado]) de la lista compartida de un dominio."""
    ids = sorted(escape_line(m) for m in msgids)
    tag = hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest()[:16]
    return tag, ids


def build_ids(domain, msgids):
    tag, ids = ids_list(msgids)
    return ("\n".join(["%s %s %s" % (IDS_HEADER, domain, tag)] + ids) + "\n").encode("utf-8")


def build_cat2(code, domain, msgids):
    """Catálogo en formato 2: una traducción por cada texto de la lista compartida."""
    cat = load_catalog(code, domain)
    esc = {escape_line(k): v for k, v in cat.items() if isinstance(v, str) and v}
    tag, ids = ids_list(msgids)
    lines = ["%s %s %s %s" % (HEADER2, code, domain, tag)]
    lines += [escape_line(esc[i]) if i in esc else "" for i in ids]
    return ("\n".join(lines) + "\n").encode("utf-8")


def image_files():
    """Ruta en la imagen -> bytes, para mkimage.system_files()."""
    files = {}
    doms = extract_all()
    every = set(doms["sistema"]) | set(doms["look"])
    for domain in SHARED_DOMAINS:
        files["/usr/share/locale/%s.ids" % domain] = build_ids(domain, doms[domain])
    for code in CATALOGS:
        for domain in DOMAINS:
            if not (LOCALE_SRC / code / (domain + ".json")).exists():
                continue
            ids = every if domain == "facil" else set(doms[domain])
            path = "/usr/share/locale/%s/%s.cat" % (code, domain)
            if CATALOGS[code] == "base" and domain in SHARED_DOMAINS:
                files[path] = build_cat2(code, domain, ids)
            else:
                files[path] = build_cat(code, domain, ids)
    return files


def glyphs_available():
    from ..kernel.drivers import font8x19
    return set(font8x19.GLYPHS)


# Sustituciones que el dibujo de texto del kernel ya hace (gfx.py) y que la consola del
# firmware no necesita: se consideran disponibles.
SUBSTITUTED = {0x2014, 0x2013, 0x2018, 0x2019, 0x201C, 0x201D, 0x2022, 0x2026, 0x20AC, 0x2212}


def check():
    """Problemas de los catálogos: [(código, dominio, texto original, problema)]."""
    doms = extract_all()
    have = glyphs_available() | SUBSTITUTED | set(range(32))
    probs = []
    for code in CATALOGS:
        for domain in DOMAINS:
            cat = load_catalog(code, domain)
            ids = (set(doms["sistema"]) | set(doms["look"])) if domain == "facil" else set(doms.get(domain, {}))
            for k, v in cat.items():
                if k not in ids:
                    probs.append((code, domain, k, "sobra: el original ya no está en el código"))
                    continue
                if not isinstance(v, str) or not v:
                    continue
                if placeholders(k) != placeholders(v):
                    probs.append((code, domain, k, "marcadores distintos: %s / %s"
                                  % (placeholders(k), placeholders(v))))
                bad = sorted({c for c in v if ord(c) not in have})
                if bad:
                    probs.append((code, domain, k, "caracteres sin glifo: %s" % "".join(bad)))
                if k.endswith("\n") != v.endswith("\n"):
                    probs.append((code, domain, k, "salto de línea final distinto"))
    return probs


def status():
    doms = extract_all()
    rows = []
    for code, kind in CATALOGS.items():
        if kind != "base":
            continue
        for domain in ("sistema", "look"):
            cat = load_catalog(code, domain)
            ids = set(doms[domain])
            done = sum(1 for k in ids if cat.get(k))
            rows.append((code, domain, done, len(ids)))
    return rows


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd, args = argv[0], argv[1:]
    if cmd == "candidatos":
        for p in args:
            nodes, keyish = candidates(Path(p).read_text(encoding="utf-8"))
            for n in nodes:
                mark = "  ¿CLAVE?" if n.value in keyish else ""
                print("%s:%d: %r%s" % (p, n.lineno, n.value, mark))
        return 0
    if cmd == "envolver":
        total = 0
        for p in args:
            src = Path(p).read_text(encoding="utf-8")
            new, wrapped, doubtful = wrap_source(src)
            compile(new, p, "exec")
            Path(p).write_text(new, encoding="utf-8")
            total += len(wrapped)
            print("%s: %d textos" % (p, len(wrapped)))
            for ln, s in doubtful:
                print("   REVISAR %s:%d también se usa como clave: %r" % (p, ln, s))
        print("total: %d" % total)
        return 0
    if cmd == "extraer":
        doms = extract_all()
        out = LOCALE_SRC / "plantilla"
        out.mkdir(parents=True, exist_ok=True)
        for d, m in doms.items():
            (out / (d + ".json")).write_text(
                json.dumps({k: m[k] for k in sorted(m)}, ensure_ascii=False, indent=1) + "\n",
                encoding="utf-8")
            print("%s: %d textos" % (d, len(m)))
        return 0
    if cmd == "comprobar":
        probs = check()
        for p in probs:
            print("%s/%s: %r: %s" % p)
        print("%d problemas" % len(probs))
        return 1 if probs else 0
    if cmd == "estado":
        for code, domain, done, total in status():
            print("%-6s %-8s %5d / %5d" % (code, domain, done, total))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
