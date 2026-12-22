"""Driver gráfico del kernel: pantalla, ratón y eventos para PyOS LOOK.

Un único proceso puede ser dueño de la pantalla (gfx_open). Mientras lo es:
  * la consola de texto deja de pintar en pantalla (sigue saliendo por la UART);
  * el ratón PS/2 se activa; el kernel mueve el cursor él mismo en la interrupción,
    así responde aunque el proceso dueño vaya lento;
  * el proceso pinta con listas de órdenes (gfx_draw) que el kernel ejecuta con recorte;
  * gfx_poll entrega eventos de ratón y teclado (la consola en modo crudo), bloqueando
    hasta que haya alguno o venza el plazo.
Si el dueño muere, el kernel devuelve la pantalla a la consola de texto.
"""
from ..errors import KError, EBUSY, EINVAL, EPERM, EINTR
from ..proc.process import Block
from . import font8x19

ENODEV = 19
BLACK4 = b"\x00\x00\x00\x00"
WHITE4 = b"\xff\xff\xff\x00"
MAX_CMDS = 50000

# Cursor: X borde negro, o relleno blanco, espacio transparente.
CURSOR = [
    "X           ",
    "XX          ",
    "XoX         ",
    "XooX        ",
    "XoooX       ",
    "XooooX      ",
    "XoooooX     ",
    "XooooooX    ",
    "XoooooooX   ",
    "XooooooooX  ",
    "XoooooooooX ",
    "XooooooXXXXX",
    "XoooXooX    ",
    "XooXXooX    ",
    "XoX  XooX   ",
    "XX   XooX   ",
    "X     XooX  ",
    "      XooX  ",
    "       XX   ",
]
CUR_W, CUR_H = 12, len(CURSOR)
# columnas que la flecha cubre en cada fila [a, b): solo esas se guardan, pintan y restauran
CUR_SPAN = [(len(r) - len(r.lstrip()), len(r.rstrip())) for r in CURSOR]


def _build_glyph_runs():
    runs = {}
    for cp, rows in font8x19.GLYPHS.items():
        r = []
        for dy, bits in enumerate(rows):
            dx = 0
            while dx < 8:
                if bits & (0x80 >> dx):
                    s = dx
                    while dx < 8 and bits & (0x80 >> dx):
                        dx += 1
                    r.append((dy, s, dx - s))
                else:
                    dx += 1
        runs[cp] = r
    return runs


GLYPH_RUNS = _build_glyph_runs()
# Signos tipográficos que la fuente del firmware no trae: se dibujan con su equivalente.
for _cp, _sub in ((0x2014, "-"), (0x2013, "-"), (0x2018, "'"), (0x2019, "'"), (0x201C, '"'),
                  (0x201D, '"'), (0x2022, "\u00b7"), (0x2026, "."), (0x20AC, "E"), (0x2212, "-")):
    GLYPH_RUNS.setdefault(_cp, GLYPH_RUNS.get(ord(_sub), []))
FALLBACK = GLYPH_RUNS.get(0x2591) or GLYPH_RUNS[ord("?")]
GW, GH = font8x19.WIDTH, font8x19.HEIGHT

# Escala de la interfaz (accesibilidad, PyOS 2.0): LOOK sigue dibujando en coordenadas
# "lógicas" con la fuente de 8x19 y el kernel lo lleva a la pantalla al 150 % o al 200 %.
# El texto no se agranda píxel a píxel: se dibuja con una fuente más grande (font12x24 al
# 150 %, font16x32 al 200 %), así se lee nítido.
ZOOMS = {"1": (1, 1), "1.5": (3, 2), "2": (2, 1)}
MIN_LOGICAL = (800, 500)                # por debajo, LOOK no cabe: se rechaza la escala
BIG_FONTS = {(3, 2): "font12x24", (2, 1): "font16x32"}
_BIG_CACHE = {}


def big_font(zoom):
    """(ancho, alto, {código: [(fila, x, n)]}) de la fuente grande para esa escala."""
    f = _BIG_CACHE.get(zoom)
    if f is None:
        import importlib
        mod = importlib.import_module("." + BIG_FONTS[zoom], __package__)
        runs = {}
        for cp, data in mod.GLYPHS.items():
            r = []
            for dy in range(mod.HEIGHT):
                bits = int.from_bytes(data[dy * mod.ROWBYTES:(dy + 1) * mod.ROWBYTES], "big")
                top = 1 << (mod.ROWBYTES * 8 - 1)
                dx = 0
                while dx < mod.WIDTH:
                    if bits & (top >> dx):
                        s0 = dx
                        while dx < mod.WIDTH and bits & (top >> dx):
                            dx += 1
                        r.append((dy, s0, dx - s0))
                    else:
                        dx += 1
            runs[cp] = r
        f = _BIG_CACHE[zoom] = (mod.WIDTH, mod.HEIGHT, runs)
    return f


def _int(v, lo=-100000, hi=100000):
    if type(v) is bool or not isinstance(v, int) or not lo <= v <= hi:
        raise KError(EINVAL, "argumento gráfico inválido: %r" % (v,))
    return v


def _color(v):
    return _int(v, 0, 0xFFFFFF)


class Painter(object):
    """Primitivas con recorte sobre un framebuffer de la HAL."""

    def __init__(self, fb):
        self.fb = fb
        self.W, self.H = fb.width, fb.height
        self.clip = (0, 0, self.W, self.H)

    def set_clip(self, x, y, w, h):
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.W, x + w), min(self.H, y + h)
        self.clip = (x0, y0, max(x0, x1), max(y0, y1))

    def rect(self, x, y, w, h, c):
        cx0, cy0, cx1, cy1 = self.clip
        x0, y0 = max(x, cx0), max(y, cy0)
        x1, y1 = min(x + w, cx1), min(y + h, cy1)
        if x0 >= x1 or y0 >= y1:
            return
        n = x1 - x0
        span = self.fb.span
        for yy in range(y0, y1):
            span(x0, yy, n, c)

    def frame(self, x, y, w, h, c, t=1):
        self.rect(x, y, w, t, c)
        self.rect(x, y + h - t, w, t, c)
        self.rect(x, y + t, t, h - 2 * t, c)
        self.rect(x + w - t, y + t, t, h - 2 * t, c)

    def text(self, x, y, s, fg, bg=None, sp=0):
        """sp: píxeles de más entre letras (espaciado amplio de Accesibilidad)."""
        if bg is not None:
            self.rect(x, y, (GW + sp) * len(s), GH, bg)
        cx0, cy0, cx1, cy1 = self.clip
        if y >= cy1 or y + GH <= cy0:
            return
        inside_y = y >= cy0 and y + GH <= cy1
        span = self.fb.span
        for ch in s:
            if x >= cx1:
                break
            if x + GW > cx0 and ch != " ":
                runs = GLYPH_RUNS.get(ord(ch), FALLBACK)
                if inside_y and x >= cx0 and x + GW <= cx1:
                    for dy, dx, n in runs:
                        span(x + dx, y + dy, n, fg)
                else:
                    for dy, dx, n in runs:
                        yy = y + dy
                        if cy0 <= yy < cy1:
                            a, b = max(x + dx, cx0), min(x + dx + n, cx1)
                            if a < b:
                                span(a, yy, b - a, fg)
            x += GW + sp

    def text_zoom(self, x, y, s, fg, bg, zoom, sp=0):
        """Texto en coordenadas lógicas (x, y) con la fuente grande de la escala `zoom`."""
        zn, zd = zoom
        fw, fh, runs = big_font(zoom)
        cw = GW + sp
        X0, Y0 = x * zn // zd, y * zn // zd
        Y1 = (y + GH) * zn // zd
        if bg is not None:
            self.rect(X0, Y0, (x + cw * len(s)) * zn // zd - X0, Y1 - Y0, bg)
        cx0, cy0, cx1, cy1 = self.clip
        if Y0 >= cy1 or Y1 <= cy0:
            return
        oy = Y0 + (Y1 - Y0 - fh) // 2
        span = self.fb.span
        for i, ch in enumerate(s):
            X = (x + cw * i) * zn // zd
            if X >= cx1:
                break
            if ch == " " or X + fw <= cx0:
                continue
            r = runs.get(ord(ch))
            if r is None:                       # sin glifo grande: el de 8x19, ampliado
                for dy, dx, n in GLYPH_RUNS.get(ord(ch), FALLBACK):
                    a = (x + cw * i + dx) * zn // zd
                    self.rect(a, (y + dy) * zn // zd, (x + cw * i + dx + n) * zn // zd - a,
                              (y + dy + 1) * zn // zd - (y + dy) * zn // zd, fg)
                continue
            for dy, dx, n in r:
                yy = oy + dy
                if cy0 <= yy < cy1:
                    a, b = max(X + dx, cx0), min(X + dx + n, cx1)
                    if a < b:
                        span(a, yy, b - a, fg)

    def bitmap_zoom(self, x, y, rows, palette, scale, zoom):
        zn, zd = zoom
        cx0, cy0, cx1, cy1 = self.clip
        bycolor = {}
        for j, row in enumerate(rows):
            ya, yb = (y + j * scale) * zn // zd, (y + (j + 1) * scale) * zn // zd
            i, n = 0, len(row)
            while i < n:
                c = palette.get(row[i])
                if c is None:
                    i += 1
                    continue
                s0 = i
                while i < n and palette.get(row[i]) == c:
                    i += 1
                a = max((x + s0 * scale) * zn // zd, cx0)
                b = min((x + i * scale) * zn // zd, cx1)
                if a < b:
                    for yy in range(max(ya, cy0), min(yb, cy1)):
                        bycolor.setdefault(c, []).append((a, yy, b - a))
        for c, items in bycolor.items():
            self.fb.spans(items, c)

    def image_zoom(self, x, y, w, h, data, scale, zoom):
        """Imagen ampliada por vecino más cercano: cada píxel físico toma el de origen que le
        cae encima."""
        zn, zd = zoom
        cx0, cy0, cx1, cy1 = self.clip
        X0, X1 = max(x * zn // zd, cx0), min((x + w * scale) * zn // zd, cx1)
        Y0, Y1 = max(y * zn // zd, cy0), min((y + h * scale) * zn // zd, cy1)
        if X0 >= X1 or Y0 >= Y1:
            return
        cols = [min(w - 1, max(0, (X * zd // zn - x) // scale)) for X in range(X0, X1)]
        fb = self.fb
        last_j, last_px = None, None
        for Y in range(Y0, Y1):
            j = min(h - 1, max(0, (Y * zd // zn - y) // scale))
            if j != last_j:
                o = j * w * 3
                px = [data[o + 3 * c] << 16 | data[o + 3 * c + 1] << 8 | data[o + 3 * c + 2]
                      for c in cols]
                last_j, last_px = j, px
            fb.pixels(X0, Y, last_px)

    def vgradient(self, x, y, w, h, c1, c2):
        if h <= 0:
            return
        r1, g1, b1 = c1 >> 16, (c1 >> 8) & 255, c1 & 255
        r2, g2, b2 = c2 >> 16, (c2 >> 8) & 255, c2 & 255
        cx0, cy0, cx1, cy1 = self.clip
        x0, x1 = max(x, cx0), min(x + w, cx1)
        if x0 >= x1:
            return
        # filas agrupadas por color: el búfer de color de la HAL se rellena una vez por color
        bycolor = {}
        n = x1 - x0
        for i in range(max(0, cy0 - y), min(h, cy1 - y)):
            t = i * 256 // max(1, h - 1)
            c = (((r1 + (r2 - r1) * t // 256) << 16) | ((g1 + (g2 - g1) * t // 256) << 8)
                 | (b1 + (b2 - b1) * t // 256))
            items = bycolor.get(c)
            if items is None:
                bycolor[c] = [(x0, y + i, n)]
            else:
                items.append((x0, y + i, n))
        for c, items in bycolor.items():
            self.fb.spans(items, c)

    def bitmap(self, x, y, rows, palette, scale=1):
        """rows: cadenas; palette: carácter -> color. Los caracteres sin color son transparentes."""
        cx0, cy0, cx1, cy1 = self.clip
        bycolor = {}
        for j, row in enumerate(rows):
            i = 0
            n = len(row)
            while i < n:
                c = palette.get(row[i])
                if c is None:
                    i += 1
                    continue
                s = i
                while i < n and palette.get(row[i]) == c:
                    i += 1
                for k in range(scale):
                    yy = y + j * scale + k
                    a, b = max(x + s * scale, cx0), min(x + i * scale, cx1)
                    if cy0 <= yy < cy1 and a < b:
                        bycolor.setdefault(c, []).append((a, yy, b - a))
        for c, items in bycolor.items():
            self.fb.spans(items, c)


    def image(self, x, y, w, h, data, scale=1):
        """data: bytes RGB (3 por píxel), w*h píxeles. Solo se convierte lo que cae dentro del
        recorte. Los tramos de un mismo color van como un solo span (en UEFI, una sola llamada
        a writemem); lo demás, píxel a píxel."""
        cx0, cy0, cx1, cy1 = self.clip
        fb = self.fb
        j0 = max(0, (cy0 - y) // scale)
        j1 = min(h, (cy1 - y + scale - 1) // scale)
        s0 = max(0, (cx0 - x) // scale)                 # columnas de origen visibles
        s1 = min(w, (cx1 - x + scale - 1) // scale)
        if j0 >= j1 or s0 >= s1:
            return
        for j in range(j0, j1):
            o = (j * w + s0) * 3
            row = data[o:o + (s1 - s0) * 3]
            cols = [row[i] << 16 | row[i + 1] << 8 | row[i + 2] for i in range(0, len(row), 3)]
            if scale > 1:
                cols = [c for c in cols for _ in range(scale)]
            base = x + s0 * scale                     # x de pantalla de cols[0]
            a = max(0, cx0 - base)
            b = min(len(cols), cx1 - base)
            if a >= b:
                continue
            for k in range(scale):
                yy = y + j * scale + k
                if not cy0 <= yy < cy1:
                    continue
                i = a
                pend_x = 0
                pend = []
                while i < b:
                    c = cols[i]
                    e = i + 1
                    while e < b and cols[e] == c:
                        e += 1
                    if e - i >= 4:
                        if pend:
                            fb.pixels(base + pend_x, yy, pend)
                            pend = []
                        fb.span(base + i, yy, e - i, c)
                    else:
                        if not pend:
                            pend_x = i
                        pend.extend(cols[i:e])
                    i = e
                if pend:
                    fb.pixels(base + pend_x, yy, pend)


class Shadow(object):
    """Copia de la pantalla en memoria (doble búfer). Las órdenes de un gfx_draw se pintan
    aquí y solo al final se copian a la pantalla de verdad las filas que han cambiado: así no
    se ve nunca un fotograma a medias (el fondo de una ventana sin su contenido, una ventana
    borrada antes de pintarse en su sitio...), que en hardware lento se veía como parpadeo."""

    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.pitch = width * 4
        self.buf = bytearray(self.pitch * height)
        self.dirty = {}                 # fila -> [x0, x1) cambiada desde la última copia
        self._fill = (None, b"")

    def _mark(self, x, y, n):
        r = self.dirty.get(y)
        if r is None:
            self.dirty[y] = [x, x + n]
        else:
            if x < r[0]:
                r[0] = x
            if x + n > r[1]:
                r[1] = x + n

    def span(self, x, y, n, rgb):
        if n <= 0:
            return
        c, one = self._fill
        if c != rgb:
            one = (rgb & 0xFFFFFFFF).to_bytes(4, "little")
            self._fill = (rgb, one)
        o = y * self.pitch + 4 * x
        self.buf[o:o + 4 * n] = one * n
        self._mark(x, y, n)

    def spans(self, items, rgb):
        for x, y, n in items:
            self.span(x, y, n, rgb)

    def pixels(self, x, y, rgbs):
        n = len(rgbs)
        if not n:
            return
        o = y * self.pitch + 4 * x
        self.buf[o:o + 4 * n] = b"".join((c & 0xFFFFFFFF).to_bytes(4, "little") for c in rgbs)
        self._mark(x, y, n)

    def read(self, x, y, n):
        o = y * self.pitch + 4 * x
        b = self.buf[o:o + 4 * n]
        return [b[i] | (b[i + 1] << 8) | (b[i + 2] << 16) for i in range(0, 4 * n, 4)]

    def row(self, x, y, n):
        o = y * self.pitch + 4 * x
        return self.buf[o:o + 4 * n]

    def touch_all(self):
        self.dirty = {y: [0, self.width] for y in range(self.height)}


class Gfx(object):
    def __init__(self, kernel, machine):
        self.k = kernel
        self.m = machine
        self.owner = None
        self.fb = None
        self.p = None
        self.waiter = None
        self.mouse_ok = False
        self.mx = self.my = 0
        self.buttons = 0
        self.mevents = []
        self.packet = []
        self.sh = None                  # Shadow: lo que LOOK ha pintado (sin el cursor)
        self.cur_at = None              # (x, y) donde está pintado el cursor en la pantalla
        self.cursor_on = True
        self.frames = 0
        self.last_error = ""
        self.zoom = (1, 1)              # escala de la interfaz (ZOOMS)
        self.cur_scale = 1              # tamaño del cursor (1 normal, 2 grande, 3 muy grande)
        self.secure_pid = None          # 3.0: authd dibuja encima del dueño (petición de confianza)
        self.expose = False             # al acabar, el dueño debe redibujarlo todo
        self._cursor_shape(1)

    def _cursor_shape(self, k):
        """Cursor ampliado k veces (accesibilidad: cursor grande)."""
        self.cur_scale = k
        self.cursor_rows = [ "".join(ch * k for ch in row) for row in CURSOR for _ in range(k)]
        self.cur_w, self.cur_h = CUR_W * k, len(self.cursor_rows)
        self.cur_span = [(len(r) - len(r.lstrip()), len(r.rstrip())) for r in self.cursor_rows]

    # coordenadas lógicas (las de LOOK) <-> físicas (las de la pantalla)
    def X(self, v):
        return v * self.zoom[0] // self.zoom[1]

    def L(self, v):
        return v * self.zoom[1] // self.zoom[0]

    # ------------------------------------------------------------ propiedad
    def _check_owner(self, p):
        if self.secure_pid is not None:
            if p.pid == self.secure_pid:
                return
            if p.pid == self.owner:             # LOOK espera mientras authd pregunta
                raise Block(self.k.sleep_wq, self.k.clock() + 0.05)
        if self.owner != p.pid:
            raise KError(EPERM, "este proceso no tiene la pantalla (gfx_open)")

    def secure_begin(self, p):
        """3.0: authd toma la pantalla encima del dueño (LOOK), que queda en espera."""
        if self.owner is None or self.fb is None or self.owner not in self.k.procs:
            raise KError(ENODEV, "no hay pantalla gráfica en uso")
        if self.secure_pid is not None and self.secure_pid != p.pid:
            raise KError(EBUSY, "hay otra petición de confianza abierta")
        self.secure_pid = p.pid
        self.mevents = []
        return self.info()

    def secure_end(self, pid):
        if self.secure_pid != pid:
            return False
        self.secure_pid = None
        self.expose = True
        self.mevents = []
        return True

    def configure(self, opts):
        """Opciones de accesibilidad: {"zoom": "1"|"1.5"|"2", "cursor": 1|2|3}."""
        if not isinstance(opts, dict):
            raise KError(EINVAL)
        if "zoom" in opts:
            z = ZOOMS.get(opts["zoom"])
            if z is None:
                raise KError(EINVAL, "escala desconocida: %r" % (opts["zoom"],))
            if (self.fb.width * z[1] // z[0] < MIN_LOGICAL[0]
                    or self.fb.height * z[1] // z[0] < MIN_LOGICAL[1]):
                raise KError(EINVAL, "con esa escala la pantalla (%dx%d) se queda pequeña"
                             % (self.fb.width, self.fb.height))
            if z != self.zoom:
                self.zoom = z
                self.p.set_clip(0, 0, self.fb.width, self.fb.height)
                self.p.rect(0, 0, self.fb.width, self.fb.height, 0)
                self._present()
        if "cursor" in opts:
            k = _int(opts["cursor"], 1, 3)
            if k != self.cur_scale:
                self._cursor_hide()
                self._cursor_shape(k)
                self._cursor_show()
        return self.info()

    def open(self, p, opts=None):
        if self.owner == p.pid and self.fb is not None and opts is not None:
            return self.configure(opts)         # el dueño cambia la escala o el cursor
        if self.owner is not None and self.owner != p.pid and self.owner in self.k.procs:
            raise KError(EBUSY, "la pantalla ya la usa el proceso %d" % self.owner)
        fbget = getattr(self.m, "framebuffer", None)
        if fbget is None:
            raise KError(ENODEV, "esta máquina no tiene framebuffer")
        try:
            fb = fbget()
        except Exception as e:
            self.last_error = str(e)
            self.k.log("gfx: " + self.last_error, "warn")
            raise KError(ENODEV, self.last_error)
        fb.begin()
        self.fb = fb
        self.sh = Shadow(fb.width, fb.height)
        self.p = Painter(self.sh)
        self.owner = p.pid
        kbd = getattr(self.k, "kbd", None)
        if kbd is not None:
            kbd.mods = True                 # 5.0.0: Ctrl/Alt/Mayús/Super + flechas, con su secuencia
        con = getattr(self.m, "console", None)
        if con is not None:
            con.suspended = True
        mouse = getattr(self.m, "mouse", None)
        self.mouse_ok = bool(mouse is not None and mouse.mouse_enable(self.m.clock))
        self.mx, self.my = fb.width // 2, fb.height // 2
        self.buttons = 0
        self.mevents = []
        self.packet = []
        self.cur_at = None
        self.zoom = (1, 1)
        self._cursor_shape(1)
        self.k.log("gfx: screen for pid %d — %s %dx%d, copy %s, mouse %s" % (
            p.pid, getattr(fb, "desc", "?"), fb.width, fb.height,
            "fast" if getattr(fb, "fast", False) else
            "slow (%s)" % (getattr(fb, "why_slow", "") or "?"),
            self._mouse_desc() if self.mouse_ok else "not available"))
        if opts is not None:
            try:
                return self.configure(opts)
            except KError:
                pass                            # opciones imposibles: se abre al 100 %
        return self.info()

    def _mouse_desc(self):
        return "PS/2 with wheel" if getattr(self.m.mouse, "wheel", False) else "PS/2"

    def info(self):
        fb = self.fb
        d = dict(fb.info()) if hasattr(fb, "info") else {}
        d.update({"width": self.L(fb.width), "height": self.L(fb.height), "mouse": self.mouse_ok,
                  "wheel": bool(self.mouse_ok and getattr(self.m.mouse, "wheel", False)),
                  "font": (GW, GH), "physical": (fb.width, fb.height),
                  "zoom": [k for k, v in ZOOMS.items() if v == self.zoom][0],
                  "zooms": [k for k, v in sorted(ZOOMS.items(), key=lambda kv: kv[1][0] / kv[1][1])
                            if fb.width * v[1] // v[0] >= MIN_LOGICAL[0]
                            and fb.height * v[1] // v[0] >= MIN_LOGICAL[1]],
                  "cursor": self.cur_scale})
        return d

    def close(self, pid):
        if self.secure_pid == pid:
            self.secure_end(pid)
            return
        if self.owner != pid:
            return
        try:
            snap = getattr(self.fb, "snapshot", None)
            if snap is not None:
                snap()                          # solo framebuffers de pruebas
            self.cur_at = None
            self.p.set_clip(0, 0, self.fb.width, self.fb.height)
            self.p.rect(0, 0, self.fb.width, self.fb.height, 0)
            self._present()
        finally:
            self.fb.end()
            self.sh = None
            mouse = getattr(self.m, "mouse", None)
            if mouse is not None and self.mouse_ok:
                mouse.mouse_disable(self.m.clock)
            self.owner = None
            kbd = getattr(self.k, "kbd", None)
            if kbd is not None:
                kbd.mods = False            # en la consola de texto, las secuencias de siempre
            self.secure_pid = None
            self.expose = False
            self.waiter = None
            restore = getattr(self.m, "text_console_restore", None)
            if restore is not None:
                restore()
            self.k.log("gfx: screen returned to the text console")

    def release(self, pid):
        if self.secure_pid == pid:
            self.secure_end(pid)
        if self.owner == pid:
            self.close(pid)

    # ------------------------------------------------------------ cursor
    def _blit(self, x, y, data):
        """Copia bytes XRGB de una fila a la pantalla real."""
        blit = getattr(self.fb, "blit", None)
        if blit is not None:
            blit(x, y, bytes(data))
        else:
            self.fb.pixels(x, y, [data[i] | (data[i + 1] << 8) | (data[i + 2] << 16)
                                  for i in range(0, len(data), 4)])

    def _overlay(self, data, x0, y):
        """Pinta en `data` (fila y desde x0, bytearray) la parte del cursor que le toca."""
        cx, cy = self.cur_at
        j = y - cy
        if j < 0 or j >= self.cur_h:
            return
        a, b = self.cur_span[j]
        line = self.cursor_rows[j]
        n = len(data) // 4
        for i in range(max(a, x0 - cx), min(b, x0 + n - cx)):
            ch = line[i]
            if ch == "X" or ch == "o":
                o = 4 * (cx + i - x0)
                data[o:o + 4] = BLACK4 if ch == "X" else WHITE4

    def _cursor_rows(self, x, y):
        """Filas (x, y, n) que ocupa el cursor en (x, y), recortadas a la pantalla."""
        fb = self.fb
        out = []
        for j in range(self.cur_h):
            a, b = self.cur_span[j]
            b = min(b, fb.width - x)
            if y + j < fb.height and a < b:
                out.append((x + a, y + j, b - a))
        return out

    def _cursor_hide(self):
        if self.cur_at is None or self.sh is None:
            self.cur_at = None
            return
        x, y = self.cur_at
        self.cur_at = None
        for rx, ry, n in self._cursor_rows(x, y):
            self._blit(rx, ry, self.sh.row(rx, ry, n))

    def _cursor_show(self):
        if not self.cursor_on or self.cur_at is not None or self.sh is None:
            return
        self.cur_at = (self.mx, self.my)
        for rx, ry, n in self._cursor_rows(self.mx, self.my):
            data = bytearray(self.sh.row(rx, ry, n))
            self._overlay(data, rx, ry)
            self._blit(rx, ry, data)

    def _cursor_move(self):
        """Mueve el cursor de una vez: las filas de la posición vieja y de la nueva se
        escriben ya compuestas (sin un instante en que no esté en ningún sitio)."""
        if self.sh is None or not self.cursor_on:
            return
        old = self.cur_at
        self.cur_at = (self.mx, self.my)
        rows = {}
        for rx, ry, n in self._cursor_rows(self.mx, self.my) + (
                self._cursor_rows(old[0], old[1]) if old is not None else []):
            r = rows.get(ry)
            rows[ry] = [rx, rx + n] if r is None else [min(r[0], rx), max(r[1], rx + n)]
        for ry in sorted(rows):
            x0, x1 = rows[ry]
            data = bytearray(self.sh.row(x0, ry, x1 - x0))
            self._overlay(data, x0, ry)
            self._blit(x0, ry, data)

    def _present(self):
        """Lleva a la pantalla las filas cambiadas del doble búfer, con el cursor encima.
        Las filas enteras seguidas van en una sola copia si la pantalla no tiene relleno al
        final de cada fila (pitch == 4 * ancho), que es lo normal."""
        sh = self.sh
        if sh is None or not sh.dirty:
            return
        dirty, sh.dirty = sh.dirty, {}
        cur = self.cur_at
        W = sh.width
        contiguous = getattr(self.fb, "pitch", None) == sh.pitch and hasattr(self.fb, "blit")
        ys = sorted(dirty)
        i = 0
        while i < len(ys):
            y = ys[i]
            x0, x1 = dirty[y]
            if contiguous and x0 == 0 and x1 == W:
                j = i + 1
                while j < len(ys) and ys[j] == ys[j - 1] + 1 and dirty[ys[j]] == [0, W]:
                    j += 1
                y1 = ys[j - 1] + 1
                data = sh.buf[y * sh.pitch:y1 * sh.pitch]
                if cur is not None and cur[1] < y1 and y < cur[1] + self.cur_h:
                    data = bytearray(data)
                    for yy in range(max(y, cur[1]), min(y1, cur[1] + self.cur_h)):
                        o = (yy - y) * sh.pitch
                        row = data[o:o + sh.pitch]
                        self._overlay(row, 0, yy)
                        data[o:o + sh.pitch] = row
                self.fb.blit(0, y, bytes(data))
                i = j
                continue
            data = sh.row(x0, y, x1 - x0)
            if cur is not None and cur[1] <= y < cur[1] + self.cur_h:
                data = bytearray(data)
                self._overlay(data, x0, y)
            self._blit(x0, y, data)
            i += 1

    # ------------------------------------------------------------ dibujo
    def draw(self, p, cmds):
        self._check_owner(p)
        if not isinstance(cmds, (list, tuple)) or len(cmds) > MAX_CMDS:
            raise KError(EINVAL)
        P = self.p
        P.set_clip(0, 0, self.fb.width, self.fb.height)
        n = 0
        try:
            if self.zoom != (1, 1):
                return self._draw_zoom(cmds)
            for c in cmds:
                if not isinstance(c, (tuple, list)) or not c:
                    raise KError(EINVAL)
                op = c[0]
                if op == "rect":
                    P.rect(_int(c[1]), _int(c[2]), _int(c[3], 0), _int(c[4], 0), _color(c[5]))
                elif op == "text":
                    s = c[3]
                    if not isinstance(s, str) or len(s) > 4096:
                        raise KError(EINVAL)
                    P.text(_int(c[1]), _int(c[2]), s, _color(c[4]),
                           None if len(c) < 6 or c[5] is None else _color(c[5]),
                           _int(c[6], 0, 16) if len(c) > 6 else 0)
                elif op == "frame":
                    P.frame(_int(c[1]), _int(c[2]), _int(c[3], 0), _int(c[4], 0), _color(c[5]),
                            _int(c[6], 1, 64) if len(c) > 6 else 1)
                elif op == "clip":
                    P.set_clip(_int(c[1]), _int(c[2]), _int(c[3], 0), _int(c[4], 0))
                elif op == "noclip":
                    P.set_clip(0, 0, self.fb.width, self.fb.height)
                elif op == "vgrad":
                    P.vgradient(_int(c[1]), _int(c[2]), _int(c[3], 0), _int(c[4], 0),
                                _color(c[5]), _color(c[6]))
                elif op == "bitmap":
                    rows, pal = c[3], c[4]
                    if (not isinstance(rows, (list, tuple)) or len(rows) > 256
                            or not all(isinstance(r, str) and len(r) <= 256 for r in rows)
                            or not isinstance(pal, dict)):
                        raise KError(EINVAL)
                    palette = {}
                    for k, v in pal.items():
                        if not isinstance(k, str) or len(k) != 1:
                            raise KError(EINVAL)
                        palette[k] = _color(v)
                    P.bitmap(_int(c[1]), _int(c[2]), rows, palette,
                             _int(c[5], 1, 16) if len(c) > 5 else 1)
                elif op == "image":
                    w, h, data = _int(c[3], 0, 4096), _int(c[4], 0, 4096), c[5]
                    if not isinstance(data, (bytes, bytearray)) or len(data) != w * h * 3 \
                            or w * h > 2 * 1024 * 1024:
                        raise KError(EINVAL)
                    P.image(_int(c[1]), _int(c[2]), w, h, bytes(data),
                            _int(c[6], 1, 16) if len(c) > 6 else 1)
                else:
                    raise KError(EINVAL, "orden gráfica desconocida: %r" % (op,))
                n += 1
        finally:
            self._present()             # todo el fotograma de una vez (doble búfer)
            self._cursor_show()
        self.frames += 1
        return n

    def _draw_zoom(self, cmds):
        """Las mismas órdenes, con coordenadas lógicas llevadas a la pantalla (escala)."""
        P, X, z = self.p, self.X, self.zoom
        n = 0
        for c in cmds:
            if not isinstance(c, (tuple, list)) or not c:
                raise KError(EINVAL)
            op = c[0]
            if op in ("rect", "clip", "frame", "vgrad"):
                x, y, w, h = _int(c[1]), _int(c[2]), _int(c[3], 0), _int(c[4], 0)
                px, py = X(x), X(y)
                pw, ph = X(x + w) - px, X(y + h) - py
                if op == "rect":
                    P.rect(px, py, pw, ph, _color(c[5]))
                elif op == "clip":
                    P.set_clip(px, py, pw, ph)
                elif op == "frame":
                    t = _int(c[6], 1, 64) if len(c) > 6 else 1
                    P.frame(px, py, pw, ph, _color(c[5]), max(1, X(t)))
                else:
                    P.vgradient(px, py, pw, ph, _color(c[5]), _color(c[6]))
            elif op == "text":
                s = c[3]
                if not isinstance(s, str) or len(s) > 4096:
                    raise KError(EINVAL)
                P.text_zoom(_int(c[1]), _int(c[2]), s, _color(c[4]),
                            None if len(c) < 6 or c[5] is None else _color(c[5]), z,
                            _int(c[6], 0, 16) if len(c) > 6 else 0)
            elif op == "noclip":
                P.set_clip(0, 0, self.fb.width, self.fb.height)
            elif op == "bitmap":
                rows, pal = c[3], c[4]
                if (not isinstance(rows, (list, tuple)) or len(rows) > 256
                        or not all(isinstance(r, str) and len(r) <= 256 for r in rows)
                        or not isinstance(pal, dict)):
                    raise KError(EINVAL)
                palette = {}
                for k, v in pal.items():
                    if not isinstance(k, str) or len(k) != 1:
                        raise KError(EINVAL)
                    palette[k] = _color(v)
                P.bitmap_zoom(_int(c[1]), _int(c[2]), rows, palette,
                              _int(c[5], 1, 16) if len(c) > 5 else 1, z)
            elif op == "image":
                w, h, data = _int(c[3], 0, 4096), _int(c[4], 0, 4096), c[5]
                if not isinstance(data, (bytes, bytearray)) or len(data) != w * h * 3 \
                        or w * h > 2 * 1024 * 1024:
                    raise KError(EINVAL)
                P.image_zoom(_int(c[1]), _int(c[2]), w, h, bytes(data),
                             _int(c[6], 1, 16) if len(c) > 6 else 1, z)
            else:
                raise KError(EINVAL, "orden gráfica desconocida: %r" % (op,))
            n += 1
        self.frames += 1
        return n

    # ------------------------------------------------------------ ratón
    def irq_pending(self):
        if self.owner is None or not self.mouse_ok:
            return False
        data = self.m.mouse.mouse_bytes()
        if not data:
            return False
        moved = False
        psize = getattr(self.m.mouse, "packet_size", 3)
        for b in data:
            if not self.packet and not b & 0x08:
                continue                        # resincronización: el primer byte lleva el bit 3
            self.packet.append(b)
            if len(self.packet) == psize:
                b0, bx, by = self.packet[:3]
                dz = 0
                if psize == 4:
                    dz = self.packet[3] & 0x0F
                    if dz & 0x08:
                        dz -= 16                # 4 bits con signo
                self.packet = []
                if b0 & 0xC0:
                    continue                    # desbordamiento: paquete descartado
                dx = bx - 256 if b0 & 0x10 else bx
                dy = by - 256 if b0 & 0x20 else by
                if abs(dx) > 6:
                    dx *= 2
                if abs(dy) > 6:
                    dy *= 2
                nx = min(max(self.mx + dx, 0), self.fb.width - 1)
                ny = min(max(self.my - dy, 0), self.fb.height - 1)
                btn = b0 & 7
                if (nx, ny) != (self.mx, self.my):
                    moved = True
                self.mx, self.my = nx, ny
                ev = (self.L(nx), self.L(ny), btn, int(self.k.clock() * 1000), dz)   # lógicas
                if self.mevents and self.mevents[-1][2] == btn and btn == self.buttons \
                        and not dz and not self.mevents[-1][4]:
                    self.mevents[-1] = ev           # movimientos seguidos: solo el último
                else:
                    self.mevents.append(ev)
                self.buttons = btn
        if moved:
            self._cursor_move()
        return True

    def interrupt(self):
        self.notify()

    def notify(self):
        w = self.waiter
        if w is not None and w.pid in self.k.procs:
            self.waiter = None
            self.k.wake(w)

    # ------------------------------------------------------------ eventos
    def poll(self, p, timeout_ms):
        self._check_owner(p)
        tty = self.k.tty
        if self.expose and p.pid == self.owner and self.secure_pid is None:
            self.expose = False                 # 3.0: authd pintó encima: hay que redibujar
            p.deadline = None
            return {"mouse": [], "keys": b"", "expose": True,
                    "pos": (self.L(self.mx), self.L(self.my), self.buttons)}
        keys = tty.read_nowait(4096) if tty.raw_owner == p.pid else b""
        if self.mevents or keys or timeout_ms <= 0:
            p.deadline = None
            ev = {"mouse": self.mevents, "keys": keys, "pos": (self.L(self.mx), self.L(self.my), self.buttons)}
            self.mevents = []
            return ev
        now = self.k.clock()
        if p.deadline is None:
            p.deadline = now + timeout_ms / 1000.0
        if now >= p.deadline:
            p.deadline = None
            return {"mouse": [], "keys": b"", "pos": (self.L(self.mx), self.L(self.my), self.buttons)}
        if p.pending_signals:
            p.deadline = None
            raise KError(EINTR)
        self.waiter = p
        raise Block(self.k.sleep_wq, p.deadline)

    def set_cursor(self, p, visible=None, pos=None):
        self._check_owner(p)
        if pos is not None:
            self._cursor_hide()
            self.mx = min(max(self.X(_int(pos[0])), 0), self.fb.width - 1)
            self.my = min(max(self.X(_int(pos[1])), 0), self.fb.height - 1)
        if visible is not None:
            self.cursor_on = bool(visible)
            if not self.cursor_on:
                self._cursor_hide()
        self._cursor_show()
        return 0

    def text_width(self, s):
        return GW * len(s)

    def proc_text(self):
        if self.owner is None:
            return "gfx: libre (consola de texto)\n" + (
                "último error: %s\n" % self.last_error if self.last_error else "")
        i = self.info()
        return ("dueño: pid %d\nadaptador: %s\nresolución: %dx%d\ncopia: %s\nratón: %s\n"
                "fotogramas: %d\nllamadas al framebuffer: %d\n" % (
                    self.owner, i.get("adapter", "?"), i["width"], i["height"], i.get("copy", "?"),
                    self._mouse_desc() if self.mouse_ok else "no", self.frames, getattr(self.fb, "calls", 0)))
