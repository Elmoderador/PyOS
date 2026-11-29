"""Convierte las traducciones escritas en orden (pyos/locale/fuentes/<idioma>_<dominio>.py, con
una lista T alineada con claves_<dominio>.json) en los catálogos pyos/locale/<idioma>/<dominio>.json.

    python3 -m pyos.tools.i18n_import            todas
    python3 -m pyos.tools.i18n_import de look    una

Comprueba que la lista tiene tantos textos como la plantilla y que cada traducción conserva
los marcadores (%s, %d...) del original. Lo que vale None se deja sin traducir.
"""
import json
import runpy
import sys
from pathlib import Path

from .i18n import LOCALE_SRC, placeholders

SRC = LOCALE_SRC / "fuentes"


def convert(lang, domain):
    keys = json.loads((SRC / ("claves_%s.json" % domain)).read_text("utf-8"))
    T = runpy.run_path(str(SRC / ("%s_%s.py" % (lang.replace("-", "_"), domain))))["T"]
    if len(T) != len(keys):
        raise SystemExit("%s/%s: %d traducciones para %d textos" % (lang, domain, len(T), len(keys)))
    out, bad = {}, []
    for k, v in zip(keys, T):
        if v is None:
            continue
        if placeholders(k) != placeholders(v):
            bad.append((k, v))
        out[k] = v
    if bad:
        for k, v in bad:
            print("MARCADORES %s/%s: %r -> %r" % (lang, domain, k, v))
        raise SystemExit(1)
    d = LOCALE_SRC / lang
    d.mkdir(parents=True, exist_ok=True)
    p = d / (domain + ".json")
    old = json.loads(p.read_text("utf-8")) if p.exists() else {}
    old.update(out)
    p.write_text(json.dumps({k: old[k] for k in sorted(old)}, ensure_ascii=False, indent=1) + "\n", "utf-8")
    print("%s/%s: %d textos" % (lang, domain, len(out)))


def main(argv):
    if argv:
        convert(argv[0], argv[1])
        return 0
    for f in sorted(SRC.glob("*_*.py")):
        lang, domain = f.stem.rsplit("_", 1)
        convert(lang.replace("_", "-"), domain)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
