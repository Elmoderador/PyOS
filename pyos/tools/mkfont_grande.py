"""Genera las fuentes grandes de LOOK (texto grande y muy grande) a partir de los PSF de
consola derivados de Terminus Font (SIL OFL 1.1, ver licenses/Terminus-Font-OFL-1.1.txt).

    python3 -m pyos.tools.mkfont_grande

Entrada: pyos/tools/fonts/Uni2-Terminus24x12.psf.gz y Uni2-Terminus32x16.psf.gz (paquete
console-setup). Salida: pyos/kernel/drivers/font12x24.py y font16x32.py, con los mismos
caracteres que la fuente 8x19 del firmware más los signos que esta no tiene (œ, comillas
tipográficas, guiones, €...). Cada glifo: bytes, ROWBYTES por fila, bit alto = izquierda.
"""
import gzip
import struct
from pathlib import Path

HERE = Path(__file__).resolve().parent
DRIVERS = HERE.parent / "kernel" / "drivers"
EXTRA = [0x0152, 0x0153, 0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x2022, 0x2026,
         0x20AC, 0x2212, 0x2190, 0x2191, 0x2192, 0x2193, 0x00B7]


def load_psf(path):
    b = gzip.open(path).read()
    magic, ver, hsize, flags, n, csize, h, w = struct.unpack("<8I", b[:32])
    if magic != 0x864AB572:
        raise ValueError("no es PSF2: %s" % path)
    glyphs = [b[hsize + i * csize:hsize + (i + 1) * csize] for i in range(n)]
    table = b[hsize + n * csize:]
    cmap, g, i = {}, 0, 0
    while i < len(table) and g < n:
        c = table[i]
        if c == 0xFF:
            g += 1
            i += 1
            continue
        if c == 0xFE:                       # secuencia combinada: se ignora
            i += 1
            continue
        ln = 1 if c < 0x80 else 2 if c < 0xE0 else 3 if c < 0xF0 else 4
        cp = ord(table[i:i + ln].decode("utf-8"))
        i += ln
        cmap.setdefault(cp, g)
    return w, h, glyphs, cmap


def main():
    from ..kernel.drivers import font8x19
    want = sorted(set(font8x19.GLYPHS) | set(EXTRA))
    for src, name in (("Uni2-Terminus24x12.psf.gz", "font12x24"),
                      ("Uni2-Terminus32x16.psf.gz", "font16x32")):
        w, h, glyphs, cmap = load_psf(HERE / "fonts" / src)
        rb = (w + 7) // 8
        missing = [cp for cp in want if cp not in cmap]
        lines = ['"""Fuente %dx%d para el texto grande de LOOK. Versión modificada (formato y' % (w, h),
                 'selección de glifos) de Terminus Font, (c) 2010-2014 Dimitar Toshkov Zhekov,',
                 'SIL Open Font License 1.1: licenses/Terminus-Font-OFL-1.1.txt.',
                 'Generado por pyos/tools/mkfont_grande.py; no editar a mano."""',
                 "WIDTH, HEIGHT, ROWBYTES = %d, %d, %d" % (w, h, rb), "GLYPHS = {"]
        for cp in want:
            if cp in cmap:
                lines.append("    0x%04x: %r," % (cp, glyphs[cmap[cp]]))
        lines.append("}")
        (DRIVERS / (name + ".py")).write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("%s: %d glifos (%dx%d), sin glifo: %s" % (name, len(want) - len(missing), w, h,
                                                         " ".join("%04x" % c for c in missing) or "-"))


if __name__ == "__main__":
    main()
