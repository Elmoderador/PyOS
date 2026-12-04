"""Capturas de LOOK para revisar idiomas y accesibilidad a ojo (no es una prueba automática).

    python3 -m tests.i18n_shots SALIDA [--idioma de] [--pseudo] [--zoom 1.5] [--size 1280x800]
            [--acc clave=valor,...] [--ventanas Settings,Help] [--teclas "pestañas"] [--aviso]

--pseudo: catálogo falso para el idioma pedido («texto~~~» alargado un 35 %): lo que salga sin
«» no está traducido; lo que se corte o se salga de su sitio no cabría en otro idioma.
--aviso: simula que el Update Center ha encontrado PyOS 2.0.1 (LOOK lo avisa al abrir).
--teclas: guion de teclas tras abrir (p. ej. "down,down,shot:acc,tab,enter,shot:acc2").
"""
import json
import sys
import tempfile
from pathlib import Path

from pyos.tools import i18n, mkimage
from tests.lookdriver import LookSession
from tests.sysfuzz import add_files

KEYS = {"down": b"\x1b[B", "up": b"\x1b[A", "tab": b"\t", "stab": b"\x1b[Z", "enter": b"\r",
        "esc": b"\x1b", "right": b"\x1b[C", "left": b"\x1b[D", "f1": b"\x1bOP",
        "altw": b"\x1bw", "altl": b"\x1bl", "altn": b"\x1bn", "altt": b"\x1bt"}


def pseudo(s):
    """Texto alargado un 35 % (como el alemán) y marcado; respeta %s y saltos de línea."""
    if not s.strip():
        return s
    pad = "~" * max(1, len(s) * 35 // 100)
    lines = s.split("\n")
    lines[0] = lines[0] + pad
    return "\n".join("«" + l + "»" if l.strip() else l for l in lines)


def parse(argv):
    out = Path(argv[0])
    opts, i = {}, 1
    while i < len(argv):
        k = argv[i]
        if k in ("--pseudo", "--aviso"):
            opts[k] = True
            i += 1
        else:
            opts[k] = argv[i + 1]
            i += 2
    return out, opts


def main(argv):
    out, opts = parse(argv)
    out.mkdir(parents=True, exist_ok=True)
    lang = opts.get("--idioma")
    size = tuple(int(v) for v in opts.get("--size", "1280x800").split("x"))
    tmp = Path(tempfile.mkdtemp())
    if opts.get("--pseudo"):
        src = tmp / "locale"
        doms = i18n.extract_all()
        code = i18n_code(lang or "de")
        (src / code).mkdir(parents=True)
        for d in ("sistema", "look"):
            (src / code / (d + ".json")).write_text(json.dumps({k: pseudo(k) for k in doms[d]},
                                                               ensure_ascii=False), "utf-8")
        i18n.LOCALE_SRC = src
        lang = lang or "de"
    img = str(tmp / "p.img")
    mkimage.build(img, size_mb=16)
    acc = dict(kv.split("=") for kv in opts.get("--acc", "").split(",") if kv)
    sysacc = {k: v for k, v in acc.items() if k in ("lectura_facil", "teclas_fijas", "teclado_lento")}
    conf = ("[sys]\nidioma = %s\n" % lang if lang else "")
    if sysacc:
        conf += "[acc]\n" + "".join("%s = %s\n" % kv for kv in sysacc.items())
    look = {k: v for k, v in acc.items() if k not in sysacc}
    if "--zoom" in opts:
        look["zoom"] = opts["--zoom"]
    wins = [w for w in opts.get("--ventanas", "").split(",") if w]
    files = {}
    if wins:
        look["espacio"] = "si"
        files["/root/.look.workspace"] = "".join("0 %s 40 30 720 480 -\n" % w for w in wins).encode()
    if conf:
        files["/etc/pyos.conf"] = conf.encode()
    if look:
        files["/etc/look.conf"] = "".join("%s=%s\n" % kv for kv in look.items()).encode()
    if opts.get("--aviso"):
        files["/var/lib/uc/online"] = b"available: v2.0.1\nlast: 0\n"
        files["/var/lib/uc/cache/v2.0.1/manifest"] = b"UCMANIFEST 1\nversion: 2.0.1\ntype: P\n"
        files["/var/lib/uc/cache/v2.0.1/changelog"] = (
            "## 2.0.1\n- Arregla el arranque en algunos equipos.\n- Mejora la velocidad de LOOK.\n").encode()
    if files:
        add_files(img, files)
    S = LookSession(img, size=size, timeout=300)
    steps = [k for k in opts.get("--teclas", "").split(",") if k]

    def script(s):
        s.shot("inicio", 2.0)
        for k in steps:
            if k.startswith("shot:"):
                s.shot(k[5:], 1.0)
            elif k.startswith("click:"):
                x, y = k[6:].split("/")
                s.click(int(x), int(y))
            else:
                s.keys(KEYS.get(k, k.encode()), 0.6)
        s.shot("fin", 1.0)
    t = S.run(script)
    for n in S.shots:
        (out / (n + ".png")).write_bytes(S.png(n))
    print("errores:", S.errors)
    print("\n".join(l for l in t.splitlines() if "look" in l.lower() or "error" in l.lower())[-2000:])


def i18n_code(lang):
    return {"en-US": "en", "en-GB": "en", "pt-PT": "pt", "pt-BR": "pt"}.get(lang, lang)


if __name__ == "__main__":
    main(sys.argv[1:])
