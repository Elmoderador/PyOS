"""Comprueba los enlaces de los Markdown del repositorio, sin red.

- Enlaces e imágenes relativos ([texto](ruta), ![alt](ruta), <img src="ruta">): el fichero o
  la carpeta tiene que existir.
- Anclas (#seccion), en el mismo fichero o en otro .md: tiene que existir un título que dé ese
  ancla con las reglas de GitHub (minúsculas, sin signos de puntuación, espacios -> guiones).
- Los enlaces http(s) no se comprueban (dependen de la red); se cuentan.

    python3 .github/scripts/check_links.py [carpeta]      # 0 si todo está bien
"""
import os
import re
import sys
import unicodedata

LINK = re.compile(r"!?\[(?:[^\[\]]|\[[^\]]*\])*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
IMG = re.compile(r"<(?:img|source)\b[^>]*?\b(?:src|srcset)=\"([^\"]+)\"", re.I)
HREF = re.compile(r"<a\b[^>]*?\bhref=\"([^\"]+)\"", re.I)
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
SKIP_DIRS = {".git", "node_modules", "build"}


def slug(title):
    t = re.sub(r"<[^>]+>", "", title)                     # etiquetas HTML
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)       # enlaces -> su texto
    t = t.replace("`", "").replace("*", "").replace("~", "")
    t = t.strip().lower()
    out = []
    for ch in t:
        cat = unicodedata.category(ch)
        if ch in " -":
            out.append("-" if ch == " " else ch)
        elif ch == "_" or cat[0] in "LN" or cat == "Mn":
            out.append(ch)
    return "".join(out)


def anchors(path, cache={}):
    if path not in cache:
        seen, out, fence = {}, set(), False
        with open(path, encoding="utf-8") as f:
            for line in f:
                if FENCE.match(line):
                    fence = not fence
                    continue
                if fence:
                    continue
                m = HEADING.match(line)
                if m:
                    s = slug(m.group(2))
                    n = seen.get(s, 0)
                    seen[s] = n + 1
                    out.add(s if n == 0 else "%s-%d" % (s, n))
                for a in re.findall(r"<a\s+(?:name|id)=\"([^\"]+)\"", line):
                    out.add(a)
        cache[path] = out
    return cache[path]


def targets(text):
    fence = False
    for n, line in enumerate(text.splitlines(), 1):
        if FENCE.match(line):
            fence = not fence
            continue
        if fence:
            continue
        line = re.sub(r"`[^`]*`", "", line)                   # código en línea
        for rx in (LINK, IMG, HREF):
            for m in rx.finditer(line):
                for t in m.group(1).split(","):
                    yield n, t.strip().split(" ")[0]


def check(root):
    errors, external, count = [], 0, 0
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for name in files:
            if not name.endswith(".md"):
                continue
            path = os.path.join(d, name)
            with open(path, encoding="utf-8") as f:
                text = f.read()
            for line, t in targets(text):
                count += 1
                if re.match(r"^[a-z][a-z0-9+.-]*:", t, re.I):     # http:, https:, mailto:...
                    external += 1
                    continue
                target, _, frag = t.partition("#")
                target = target.split("?")[0]
                where = "%s:%d" % (os.path.relpath(path, root), line)
                if target.startswith("/"):
                    dest = os.path.join(root, target.lstrip("/"))
                elif target:
                    dest = os.path.normpath(os.path.join(d, target))
                else:
                    dest = path
                if target.startswith("../../") and os.path.relpath(dest, root).startswith(".."):
                    external += 1                                # ../../releases, ../../issues...
                    continue
                if not os.path.exists(dest):
                    errors.append("%s: no existe %s" % (where, t))
                    continue
                if frag and dest.endswith(".md") and frag not in anchors(dest):
                    errors.append("%s: no hay ancla #%s en %s" % (where, frag, os.path.relpath(dest, root)))
    return errors, external, count


def main(argv):
    root = os.path.abspath(argv[0] if argv else ".")
    errors, external, count = check(root)
    for e in errors:
        print("ERROR " + e)
    print("%d enlaces: %d internos comprobados, %d externos sin comprobar, %d errores"
          % (count, count - external, external, len(errors)))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
