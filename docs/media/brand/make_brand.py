"""Genera la identidad visual de PyOS para el repositorio (docs/media/brand/).

Todo sale de lo que PyOS ya dibuja:
  - el logotipo es el mapa de bits LOGO de PyOS LOOK (pyos/packages/look/lib/look/core.py),
    el mismo que aparece en la esquina del escritorio;
  - los colores son los del tema «Azul» de LOOK (desk1, desk2, logo, accent, start, sel).

    python3 docs/media/brand/make_brand.py          # escribe los .svg
    python3 docs/media/brand/make_brand.py --png    # y además los .png (necesita rsvg-convert)

Sin dependencias fuera de la biblioteca estándar (los .png usan rsvg-convert si está).
"""
import base64
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MEDIA = os.path.dirname(HERE)

# LOOK, core.py: LOGO (26 x 8)
LOGO = [
    "####...........###....####",
    "#...#.........#...#..#....",
    "#...#.#...#...#...#..#....",
    "####..#...#...#...#...###.",
    "#.....#...#...#...#......#",
    "#......####...#...#......#",
    "#.........#....###...####.",
    ".......###................",
]

# LOOK, core.py: THEMES["azul"]
DESK1 = "#10203F"
DESK2 = "#3D6AA8"
LOGO_C = "#4A77B4"
ACCENT = "#2563EB"
START = "#10B981"
SEL = "#DBEAFE"
TASK = "#0F172A"
MONO = "'DejaVu Sans Mono', 'Cascadia Mono', Consolas, 'Liberation Mono', Menlo, monospace"

TEXT = {
    "en": {
        "tag": "An operating system written in Python",
        "sub": "Boots on bare UEFI firmware. No Linux underneath.",
        "chain": "UEFI  →  Python.efi  →  PyOS kernel  →  PVM processes",
        "feat": "Own virtual CPU · PyFS · TCP/IP · LOOK desktop · signed A/B updates",
    },
    "es": {
        "tag": "Un sistema operativo escrito en Python",
        "sub": "Arranca sobre el firmware UEFI. Sin Linux debajo.",
        "chain": "UEFI  →  Python.efi  →  kernel PyOS  →  procesos PVM",
        "feat": "CPU virtual propia · PyFS · TCP/IP · escritorio LOOK · actualizaciones A/B firmadas",
    },
}


def pixels(x0, y0, px, color, shadow=None):
    out = []
    for dy, row in enumerate(LOGO):
        for dx, c in enumerate(row):
            if c == "#":
                if shadow:
                    out.append('<rect x="%d" y="%d" width="%d" height="%d" fill="%s"/>'
                               % (x0 + dx * px + px // 4, y0 + dy * px + px // 4, px, px, shadow))
    for dy, row in enumerate(LOGO):
        for dx, c in enumerate(row):
            if c == "#":
                out.append('<rect x="%d" y="%d" width="%d" height="%d" fill="%s"/>'
                           % (x0 + dx * px, y0 + dy * px, px, px, color))
    return "\n  ".join(out)


def logo_svg(color, title):
    px = 10
    w, h = len(LOGO[0]) * px, len(LOGO) * px
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
            'role="img" aria-label="%s">\n  <title>%s</title>\n  %s\n</svg>\n'
            % (w, h, w, h, title, title, pixels(0, 0, px, color)))


def background(w, h):
    return ('<defs>\n    <linearGradient id="desk" x1="0" y1="0" x2="0" y2="1">\n'
            '      <stop offset="0" stop-color="%s"/>\n      <stop offset="1" stop-color="%s"/>\n'
            '    </linearGradient>\n  </defs>\n  <rect width="%d" height="%d" fill="url(#desk)"/>'
            % (DESK1, DESK2, w, h))


def banner_svg(lang):
    t = TEXT[lang]
    w, h, px = 1280, 320, 11
    lx, ly = 56, 60
    tx = lx + len(LOGO[0]) * px + 56
    taskbar = ('<rect x="0" y="%d" width="%d" height="22" fill="%s"/>\n'
               '  <rect x="0" y="%d" width="70" height="22" fill="%s"/>\n'
               '  <text x="12" y="%d" font-family="%s" font-size="14" fill="%s">PyOS</text>'
               % (h - 22, w, TASK, h - 22, START, h - 6, MONO, "#0F172A"))
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
            'role="img" aria-label="PyOS: %s">\n  <title>PyOS — %s</title>\n  %s\n  %s\n'
            '  <text x="%d" y="104" font-family="%s" font-size="%d" font-weight="bold" fill="#FFFFFF">%s</text>\n'
            '  <text x="%d" y="150" font-family="%s" font-size="25" fill="%s">%s</text>\n'
            '  <rect x="%d" y="174" width="72" height="5" fill="%s"/>\n'
            '  <text x="%d" y="224" font-family="%s" font-size="24" fill="#FFFFFF">%s</text>\n'
            '  %s\n</svg>\n'
            % (w, h, w, h, t["tag"], t["tag"], background(w, h),
               pixels(lx, ly + 24, px, SEL, shadow=DESK1),
               tx, MONO, fit(t["tag"], w - tx - 48, 40), esc(t["tag"]),
               tx, MONO, SEL, esc(t["sub"]),
               tx, START,
               tx, MONO, esc(t["chain"]),
               taskbar))


def social_svg(screenshot_png):
    t = TEXT["en"]
    w, h, px = 1280, 640, 10
    with open(screenshot_png, "rb") as f:
        shot = base64.b64encode(f.read()).decode("ascii")
    sx, sy, sw, sh = 640, 150, 576, 360           # 960x600 al 60 %
    return ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            'width="%d" height="%d" viewBox="0 0 %d %d">\n  %s\n  %s\n'
            '  <text x="64" y="236" font-family="%s" font-size="32" font-weight="bold" fill="#FFFFFF">'
            '<tspan x="64">An operating system</tspan><tspan x="64" dy="40">written in Python</tspan></text>\n'
            '  <text x="64" y="306" font-family="%s" font-size="16" fill="%s">%s</text>\n'
            '  <rect x="64" y="326" width="64" height="4" fill="%s"/>\n'
            '  <text x="64" y="356" font-family="%s" font-size="15" fill="#FFFFFF">UEFI → Python.efi → PyOS kernel → PVM</text>\n'
            '  <text x="64" y="388" font-family="%s" font-size="15" fill="%s">Own virtual CPU · PyFS · TCP/IP</text>\n'
            '  <text x="64" y="414" font-family="%s" font-size="15" fill="%s">LOOK desktop · signed A/B updates</text>\n'
            '  <text x="64" y="560" font-family="%s" font-size="18" fill="%s">github.com/Elmoderador/PyOS</text>\n'
            '  <rect x="%d" y="%d" width="%d" height="%d" fill="%s"/>\n'
            '  <image x="%d" y="%d" width="%d" height="%d" xlink:href="data:image/png;base64,%s"/>\n'
            '  <rect x="%d" y="%d" width="%d" height="%d" fill="none" stroke="%s" stroke-width="2"/>\n'
            '</svg>\n'
            % (w, h, w, h, background(w, h), pixels(64, 96, px, SEL, shadow=DESK1),
               MONO, MONO, SEL, esc(t["sub"]), START,
               MONO, MONO, SEL, MONO, SEL, MONO, SEL,
               sx + 8, sy + 8, sw, sh, DESK1,
               sx, sy, sw, sh, shot,
               sx, sy, sw, sh, SEL))


def fit(text, width, size):
    """Tamaño de letra para que una línea monoespaciada quepa en width px. Se calcula con un
    ancho de glifo de 0,62 em, algo más ancho que DejaVu Sans Mono, Consolas o Menlo (~0,6), porque
    el SVG lo dibuja el navegador de quien visita con sus fuentes."""
    return min(size, int(width / (0.62 * len(text))))


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def write(name, data):
    path = os.path.join(HERE, name)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(data)
    return path


def main(argv):
    out = [
        write("pyos-logo.svg", logo_svg(ACCENT, "PyOS")),
        write("pyos-logo-light.svg", logo_svg(SEL, "PyOS")),
        write("pyos-banner.svg", banner_svg("en")),
        write("pyos-banner.es.svg", banner_svg("es")),
    ]
    shot = os.path.join(MEDIA, "pyos-look-monitor.png")
    social = None
    if "--png" in argv and os.path.exists(shot):
        # intermedio (lleva la captura dentro, en base64): no se guarda en el repositorio
        social = os.path.join(tempfile.mkdtemp(), "pyos-social-preview.svg")
        with open(social, "w", encoding="utf-8") as f:
            f.write(social_svg(shot))
    if "--png" in argv:
        if not shutil.which("rsvg-convert"):
            raise SystemExit("falta rsvg-convert para los .png")
        for svg, png, w in ((social, "pyos-social-preview.png", 1280),
                            (out[0], "pyos-logo.png", 520)):
            if svg:
                subprocess.run(["rsvg-convert", "-w", str(w), "-o", os.path.join(HERE, png), svg], check=True)
    for p in out:
        print(os.path.relpath(p, MEDIA))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
