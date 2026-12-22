# /lib/look/fondos.py — PyOS LOOK: los 101 fondos de escritorio incluidos (3.1.0).
# Se carga con include() desde core.py. Todos son opcionales: el fondo por defecto sigue siendo
# el degradado del tema. Ajustes > Apariencia > «Fondos de PyOS».
#
# No hay ficheros de imagen: cada fondo es una receta de capas que se dibuja al elegirlo, a la
# resolución que haga falta. Ocupan unos pocos KB en total en vez de varios MB de BMP.
#
# Rendimiento: la PVM va de 50 a 100 veces más lenta que CPython, así que nada se dibuja píxel a
# píxel. Cada capa trabaja por filas (un color o un trozo de fila que se repite) con rebanadas
# de bytes, que hace el intérprete anfitrión. Una capa cuesta del orden de una vuelta de bucle
# por fila. Sin import, sin float y sin ** (la PVM no los necesita así).
#
# Coordenadas: en milésimas del ancho (x) y del alto (y) del escritorio, para que el mismo fondo
# sirva para 1024x768 y para 1920x1080. Los radios y tamaños van en milésimas del alto.
#
# Formato de una capa (tupla):
#   ("v", y0, y1, [colores])           degradado vertical entre y0 e y1 con paradas a igual paso
#   ("h", [colores])                   degradado horizontal en todo el alto
#   ("franjas", y0, y1, [colores])     franjas horizontales iguales entre y0 e y1
#   ("cols", [colores])                franjas verticales iguales
#   ("diag", [colores], paso, sube)    rayas diagonales de paso (milésimas del alto); sube=1: /
#   ("zigzag", [colores], paso, alto)  chevrones horizontales
#   ("disco", cx, cy, r, color)        círculo relleno
#   ("anillo", cx, cy, r, grosor, color)
#   ("anillos", cx, cy, paso, [colores])  círculos concéntricos hasta cubrir la pantalla
#   ("monte", cx, cima, semibase, color[, nieve])  triángulo con la base abajo; nieve = color
#   ("rect", x0, y0, x1, y1, color)
#   ("cuadros", c1, c2, lado)          tablero
#   ("rejilla", color, paso, grosor[, y0])  líneas horizontales y verticales (desde y0)
#   ("lunares", color, paso, lado)     puntos cuadrados al tresbolillo
#   ("estrellas", color, n, semilla, y1)  puntos de 1-2 px en la parte de arriba (hasta y1)
#   ("corazon", cx, cy, tam, [colores]) corazón con franjas horizontales
#   ("horiz", y, color, grosor)        línea horizontal

FONDOS_RES = 4      # se dibuja a 1/4 de la pantalla y el kernel lo amplía (órdenes "image")


def _c3(c):
    return bytes(((c >> 16) & 0xFF, (c >> 8) & 0xFF, c & 0xFF))


def _mix(a, b, t, n):
    """Color entre a y b, en el paso t de n (enteros)."""
    if n <= 0:
        return a
    ra, ga, ba = (a >> 16) & 0xFF, (a >> 8) & 0xFF, a & 0xFF
    rb, gb, bb = (b >> 16) & 0xFF, (b >> 8) & 0xFF, b & 0xFF
    return (((ra + (rb - ra) * t // n) << 16) | ((ga + (gb - ga) * t // n) << 8) |
            (ba + (bb - ba) * t // n))


def _ramp(stops, t, n):
    """Color en el paso t de n de un degradado con paradas a igual distancia."""
    k = len(stops) - 1
    if k <= 0:
        return stops[0]
    pos = t * k
    i = pos // n if n > 0 else 0
    if i >= k:
        return stops[k]
    return _mix(stops[i], stops[i + 1], pos - i * n, n)


def _span(px, w, j, x0, x1, c3):
    if x0 < 0:
        x0 = 0
    if x1 > w:
        x1 = w
    if x1 > x0:
        o = (j * w + x0) * 3
        px[o:o + (x1 - x0) * 3] = c3 * (x1 - x0)


def _rows(h, y0, y1):
    a = h * y0 // 1000
    b = h * y1 // 1000
    if a < 0:
        a = 0
    if b > h:
        b = h
    return a, b


def _isqrt_desde(v, x):
    """Raíz entera de v empezando por x (decreciente entre filas: casi siempre 0-2 pasos).
    Los círculos usan r*r + r - dy*dy (radio r + 1/2): sin el píxel suelto en la fila central."""
    if v <= 0:
        return 0
    while x * x > v:
        x -= 1
    while (x + 1) * (x + 1) <= v:
        x += 1
    return x


def _pattern_row(colors, period, total):
    """Fila de `total` px con franjas verticales de `period` px que se repiten."""
    seg = b""
    n = len(colors)
    for c in colors:
        seg += _c3(c) * period
    reps = total // (period * n) + 2
    return seg * reps, period * n


def _layer(px, w, h, L):
    k = L[0]
    if k == "v":
        a, b = _rows(h, L[1], L[2])
        n = b - a - 1
        for j in range(a, b):
            px[j * w * 3:(j + 1) * w * 3] = _c3(_ramp(L[3], j - a, n)) * w
    elif k == "h":
        row = bytearray(w * 3)
        for i in range(w):
            row[i * 3:i * 3 + 3] = _c3(_ramp(L[1], i, w - 1))
        row = bytes(row)
        for j in range(h):
            px[j * w * 3:(j + 1) * w * 3] = row
    elif k == "franjas":
        a, b = _rows(h, L[1], L[2])
        cols = L[3]
        n = len(cols)
        for s in range(n):
            ya = a + (b - a) * s // n
            yb = a + (b - a) * (s + 1) // n
            px[ya * w * 3:yb * w * 3] = _c3(cols[s]) * (w * (yb - ya))
    elif k == "cols":
        cols = L[1]
        n = len(cols)
        row = b""
        for s in range(n):
            row += _c3(cols[s]) * (w * (s + 1) // n - w * s // n)
        for j in range(h):
            px[j * w * 3:(j + 1) * w * 3] = row
    elif k == "diag":
        per = h * L[2] // 1000
        if per < 1:
            per = 1
        pat, cyc = _pattern_row(L[1], per, w + per * len(L[1]))
        for j in range(h):
            off = (j % cyc) if L[3] else (cyc - 1 - j % cyc)
            px[j * w * 3:(j + 1) * w * 3] = pat[off * 3:(off + w) * 3]
    elif k == "zigzag":
        per = h * L[2] // 1000
        amp = h * L[3] // 1000
        if per < 1:
            per = 1
        if amp < 1:
            amp = 1
        # La onda es triangular: en cada medio periodo (amp columnas) sube o baja con pendiente
        # 1, así que ese trozo de fila es una rebanada de la fila de rayas P (subida) o de su
        # reflejo R (bajada). Cada fila son dos rebanadas que se repiten: nada píxel a píxel.
        P, cyc = _pattern_row(L[1], per, 0)
        P = P * ((amp + 2) // cyc + 2)
        npx = len(P) // 3
        Rv = bytearray(len(P))
        for t in range(npx):
            Rv[t * 3:t * 3 + 3] = P[(npx - 1 - t) * 3:(npx - t) * 3]
        Rv = bytes(Rv)
        for j in range(h):
            o = j % cyc
            up = P[o * 3:(o + amp) * 3]
            dn = Rv[(npx - o - amp - 1) * 3:(npx - o - 1) * 3]
            row = (up + dn) * (w // (2 * amp) + 1)
            px[j * w * 3:(j + 1) * w * 3] = row[:w * 3]
    elif k == "disco" or k == "anillo":
        cx, cy, r = w * L[1] // 1000, h * L[2] // 1000, h * L[3] // 1000
        if k == "disco":
            c3, ri = _c3(L[4]), -1
        else:
            c3, ri = _c3(L[5]), r - h * L[4] // 1000
        x = r
        xi = ri if ri > 0 else 0
        for dy in range(0, r + 1):
            x = _isqrt_desde(r * r + r - dy * dy, x)
            inner = -1
            if ri > 0 and dy < ri:
                xi = _isqrt_desde(ri * ri + ri - dy * dy, xi)
                inner = xi
            filas = (cy,) if dy == 0 else (cy - dy, cy + dy)
            for j in filas:
                if 0 <= j < h:
                    if inner < 0:
                        _span(px, w, j, cx - x, cx + x + 1, c3)
                    else:
                        _span(px, w, j, cx - x, cx - inner, c3)
                        _span(px, w, j, cx + inner + 1, cx + x + 1, c3)
    elif k == "anillos":
        # Bandas entre radios k*paso; la banda que acaba en el radio k lleva cols[k % n].
        # Por fila: tramos entre los cortes de cada circunferencia (media fila derecha y su
        # reflejo); las filas cy-dy y cy+dy son iguales. Coste: filas/2 x circunferencias.
        cx, cy = w * L[1] // 1000, h * L[2] // 1000
        step = h * L[3] // 1000
        if step < 2:
            step = 2
        cols = L[4]
        n = len(cols)
        c3s = [_c3(c) for c in cols]
        far = 0
        for qx in (cx, w - cx):
            for qy in (cy, h - cy):
                d = _isqrt_desde(qx * qx + qy * qy, qx + qy)
                if d > far:
                    far = d
        K = far // step + 2
        xs = [k * step for k in range(K + 1)]
        right_w, left_w = w - cx, cx
        top = cy if cy > h - cy else h - cy
        for dy in range(0, top + 1):
            segs = []                  # trozos desde el centro (incluido) hacia fuera
            prev = -1
            for k in range(dy // step + 1, K + 1):      # solo las circunferencias que cortan la fila
                r = k * step
                x = _isqrt_desde(r * r - dy * dy, xs[k])
                xs[k] = x
                segs.append(c3s[k % n] * (x - prev))
                prev = x
                if x >= right_w and x >= left_w:
                    break
            rt = b"".join(segs)        # distancias 0..prev desde el centro
            segs.reverse()
            lf = b"".join(segs)        # distancias prev..0
            row = lf[len(lf) - (left_w + 1) * 3:len(lf) - 3] + rt[:right_w * 3]
            for j in ((cy,) if dy == 0 else (cy - dy, cy + dy)):
                if 0 <= j < h:
                    px[j * w * 3:(j + 1) * w * 3] = row
    elif k == "monte":
        cx, top = w * L[1] // 1000, h * L[2] // 1000
        half = h * L[3] // 1000
        c3 = _c3(L[4])
        snow = _c3(L[5]) if len(L) > 5 else None
        depth = h - top
        if depth < 1:
            depth = 1
        cap = top + depth // 5
        for j in range(top, h):
            d = half * (j - top) // depth
            _span(px, w, j, cx - d, cx + d + 1, snow if snow is not None and j < cap else c3)
    elif k == "rect":
        a, b = _rows(h, L[2], L[4])
        x0, x1 = w * L[1] // 1000, w * L[3] // 1000
        c3 = _c3(L[5])
        for j in range(a, b):
            _span(px, w, j, x0, x1, c3)
    elif k == "cuadros":
        side = h * L[3] // 1000
        if side < 1:
            side = 1
        pa, cyc = _pattern_row([L[1], L[2]], side, w + 2 * side)
        pb = pa[side * 3:]
        for j in range(h):
            row = pa if (j // side) % 2 == 0 else pb
            px[j * w * 3:(j + 1) * w * 3] = row[:w * 3]
    elif k == "rejilla":
        step = h * L[2] // 1000
        g = L[3]
        y0 = h * L[4] // 1000 if len(L) > 4 else 0
        if step < 2:
            step = 2
        c = L[1]
        c3 = _c3(c)
        # verticales: asignación con paso (una columna entera de cada canal de una vez)
        n = h - y0
        rgb = (bytes(((c >> 16) & 0xFF,)) * n, bytes(((c >> 8) & 0xFF,)) * n, bytes((c & 0xFF,)) * n)
        x = 0
        while x < w:
            for d in range(g):
                if x + d < w:
                    for ch in range(3):
                        o = (y0 * w + x + d) * 3 + ch
                        px[o:o + (n - 1) * w * 3 + 1:w * 3] = rgb[ch]
            x += step
        j = y0
        while j < h:
            for d in range(g):
                if j + d < h:
                    px[(j + d) * w * 3:(j + d + 1) * w * 3] = c3 * w
            j += step
    elif k == "lunares":
        step = h * L[2] // 1000
        side = h * L[3] // 1000
        if side < 1:
            side = 1
        if step <= side:
            step = side + 1
        c3 = _c3(L[1])
        for j in range(h):
            row_i = j // step
            if j % step < side:
                x = (step // 2) if row_i % 2 else 0
                while x < w:
                    _span(px, w, j, x, x + side, c3)
                    x += step
    elif k == "estrellas":
        c3 = _c3(L[1])
        n, s = L[2], L[3]
        ymax = h * L[4] // 1000
        if ymax < 1:
            ymax = 1
        for i in range(n):
            s = (s * 1103515245 + 12345) & 0x7FFFFFFF
            x = (s >> 8) % w
            s = (s * 1103515245 + 12345) & 0x7FFFFFFF
            y = (s >> 8) % ymax
            big = (s >> 4) % 5 == 0
            _span(px, w, y, x, x + (2 if big else 1), c3)
            if big and y + 1 < h:
                _span(px, w, y + 1, x, x + 2, c3)
    elif k == "corazon":
        # dos discos y un triángulo invertido; el color de cada fila sale de la lista de franjas
        cx, cy, size = w * L[1] // 1000, h * L[2] // 1000, h * L[3] // 1000
        cols = L[4]
        r = size * 3 // 10                     # radio de los lóbulos
        off = r * 85 // 100                    # separación de cada lóbulo respecto al centro
        lx, rx = cx - off, cx + off
        ly = cy - size // 6                    # altura de los centros de los lóbulos
        top = ly - r
        tip = ly + r * 23 // 10                # punta de abajo
        half = off + r                         # media anchura a la altura de los centros
        D = tip - ly
        n = len(cols)
        span_h = tip - top + 1
        x = r
        for j in range(top, tip + 1):
            if j < 0 or j >= h:
                continue
            c3 = _c3(cols[(j - top) * n // span_h])
            if j <= ly:
                dy = ly - j
                x = _isqrt_desde(r * r + r - dy * dy, x)
                if lx + x >= rx - x:           # los lóbulos ya se tocan: un solo tramo
                    _span(px, w, j, lx - x, rx + x + 1, c3)
                else:
                    _span(px, w, j, lx - x, lx + x + 1, c3)
                    _span(px, w, j, rx - x, rx + x + 1, c3)
            else:
                # costados abombados: media anchura = half * (1 - t^2), t de 0 (lóbulos) a 1
                d = j - ly
                hw = half * (D * D - d * d) // (D * D)
                _span(px, w, j, cx - hw, cx + hw + 1, c3)
    elif k == "horiz":
        y = h * L[1] // 1000
        g = L[3]
        c3 = _c3(L[2])
        for j in range(y, y + g):
            if 0 <= j < h:
                px[j * w * 3:(j + 1) * w * 3] = c3 * w


def fondo_render(n, w, h):
    """Dibuja el fondo n (1..101) a w x h. Devuelve (w, h, px) como image.load()."""
    return capas_render(FONDOS[n - 1][1], w, h)


def capas_render(capas, w, h):
    if w < 1 or h < 1:
        raise ValueError("w/h")
    px = bytearray(w * h * 3)
    for L in capas:
        _layer(px, w, h, L)
    return w, h, px


# ---------------------------------------------------------------- 5.0.0: fondo según la hora
# «wallpaper=dinamico:montes»: el mismo paisaje con el cielo de cada momento del día. Se dibuja
# al abrir LOOK y cuando cambia de franja (cinco al día); nada se mueve entre medias.
FRANJAS = ((0, "noche"), (6, "amanecer"), (9, "dia"), (18, "atardecer"), (21, "noche"))


def _montes(cielo, sol, m1, m2, m3, extra):
    return [("v", 0, 1000, cielo)] + extra + [sol] + [
        ("monte", 250, 320, 600, m1), ("monte", 760, 260, 640, m1),
        ("monte", 520, 500, 650, m2), ("monte", 110, 640, 450, m3), ("monte", 900, 610, 450, m3)]


DINAMICOS = {
    "montes": (tr("Montes según la hora"), {
        "amanecer": _montes([0x312E81, 0xF472B6, 0xFDBA74], ("disco", 500, 640, 70, 0xFEF3C7),
                            0x7C3AED, 0x5B21B6, 0x2E1065, []),
        "dia": _montes([0x38BDF8, 0xBAE6FD, 0xE0F2FE], ("disco", 760, 160, 60, 0xFEF9C3),
                       0x4D7C0F, 0x3F6212, 0x1A2E05, []),
        "atardecer": _montes([0x1E1B4B, 0xBE185D, 0xF97316, 0xFDE68A], ("disco", 300, 560, 90, 0xFDBA74),
                             0x7C2D12, 0x581C87, 0x1E1B4B, []),
        "noche": _montes([0x020617, 0x0F172A, 0x1E293B], ("disco", 780, 150, 45, 0xE2E8F0),
                         0x1E293B, 0x0F172A, 0x020617, [("estrellas", 0xE2E8F0, 120, 7, 450)]),
    }),
}


def franja(hora):
    """La franja del día (0-23 h)."""
    out = FRANJAS[0][1]
    for h0, name in FRANJAS:
        if hora >= h0:
            out = name
    return out


def dinamico_de_ajuste(valor):
    """«dinamico:montes» -> "montes"; cualquier otra cosa -> ""."""
    if valor.startswith("dinamico:") and valor[9:] in DINAMICOS:
        return valor[9:]
    return ""


def fondo_nombre(n):
    return FONDOS[n - 1][0]


def fondo_de_ajuste(valor):
    """«fondo:37» -> 37; cualquier otra cosa -> 0 (no es un fondo incluido)."""
    if not valor.startswith("fondo:"):
        return 0
    try:
        n = int(valor[6:])
    except ValueError:
        return 0
    return n if 1 <= n <= len(FONDOS) else 0


# ---------------------------------------------------------------- los 101 fondos
# Colores 0xRRGGBB. El orden es el de la galería; el número de cada fondo es su posición
# (se guarda en look.conf como «wallpaper=fondo:N»), así que no se reordenan: se añaden al final.
_ARCOIRIS = [0xE40303, 0xFF8C00, 0xFFED00, 0x008026, 0x004DFF, 0x750787]   # Gilbert Baker, 6 franjas
_TRANS = [0x5BCEFA, 0xF5A9B8, 0xFFFFFF, 0xF5A9B8, 0x5BCEFA]                # Monica Helms
_FEMBOY = [0xD260A5, 0xE4AFCD, 0xFEFEFE, 0x57CEF8, 0xFEFEFE, 0xE4AFCD, 0xD260A5]
_NOCHE = 0x020617

# Va en varias sentencias: la PVM analiza el código por trozos de 16 KB como máximo por
# sentencia (kernel/cpu/chunkparse.py) y una sola lista con los 101 no cabría. Los «]» de
# cierre van sangrados: una línea en la columna 0 es para chunkparse un posible inicio de
# sentencia, y un corte justo antes de «]» haría crecer el trozo hasta pasar del tope.
FONDOS = [
    # --- degradados (1-14)
    (tr("Amanecer"), [("v", 0, 1000, [0x1E1B4B, 0x7C3AED, 0xF472B6, 0xFDBA74])]),
    (tr("Atardecer"), [("v", 0, 1000, [0x0F172A, 0x9D174D, 0xF97316, 0xFDE68A])]),
    (tr("Océano"), [("v", 0, 1000, [0x0C4A6E, 0x0369A1, 0x22D3EE])]),
    (tr("Lavanda"), [("v", 0, 1000, [0xEDE9FE, 0xC4B5FD, 0x8B5CF6])]),
    (tr("Menta"), [("v", 0, 1000, [0xECFDF5, 0x6EE7B7, 0x059669])]),
    (tr("Fuego"), [("v", 0, 1000, [0x450A0A, 0xB91C1C, 0xF59E0B])]),
    (tr("Medianoche"), [("v", 0, 1000, [_NOCHE, 0x0F172A, 0x1E3A8A])]),
    (tr("Melocotón"), [("v", 0, 1000, [0xFFEDD5, 0xFDBA74, 0xFB7185])]),
    (tr("Bosque"), [("v", 0, 1000, [0x052E16, 0x166534, 0x4ADE80])]),
    (tr("Hielo"), [("v", 0, 1000, [0xF0F9FF, 0xBAE6FD, 0x38BDF8])]),
    (tr("Uva"), [("h", [0x3B0764, 0x7E22CE, 0xDB2777])]),
    (tr("Arena"), [("h", [0xFEF3C7, 0xD6A75C, 0x92400E])]),
    (tr("Bruma"), [("v", 0, 1000, [0xE2E8F0, 0x94A3B8, 0x475569])]),
    (tr("Crepúsculo"), [("h", [0x1E3A8A, 0x6D28D9, 0xBE185D, 0xF97316])]),
    ]
FONDOS += [
    # --- paisajes (15-34)
    (tr("Montañas al alba"), [
        ("v", 0, 1000, [0xFDE68A, 0xFCA5A5, 0x818CF8]),
        ("monte", 250, 300, 600, 0x6D28D9), ("monte", 750, 250, 650, 0x5B21B6),
        ("monte", 500, 480, 650, 0x3730A3), ("monte", 120, 620, 450, 0x1E1B4B),
        ("monte", 900, 600, 450, 0x1E1B4B)]),
    (tr("Cumbres nevadas"), [
        ("v", 0, 1000, [0x7DD3FC, 0xE0F2FE]),
        ("monte", 300, 200, 650, 0x64748B, 0xF8FAFC), ("monte", 720, 280, 600, 0x475569, 0xF1F5F9),
        ("monte", 520, 520, 600, 0x334155, 0xE2E8F0), ("rect", 0, 900, 1000, 1000, 0x1E293B)]),
    (tr("Puesta de sol en el mar"), [
        ("v", 0, 600, [0x7C2D12, 0xEA580C, 0xFDE047]),
        ("disco", 500, 600, 180, 0xFEF3C7),
        ("v", 600, 1000, [0x1E3A8A, 0x0C0A3E]),
        ("rect", 420, 650, 580, 658, 0xF59E0B), ("rect", 450, 720, 550, 727, 0xF59E0B),
        ("rect", 470, 800, 530, 806, 0xD97706)]),
    (tr("Luna llena"), [
        ("v", 0, 1000, [_NOCHE, 0x1E1B4B]), ("estrellas", 0xFFFFFF, 90, 7, 1000),
        ("disco", 750, 260, 120, 0xF1F5F9), ("disco", 720, 230, 25, 0xCBD5E1),
        ("disco", 790, 300, 18, 0xCBD5E1), ("disco", 760, 330, 12, 0xCBD5E1)]),
    (tr("Noche estrellada"), [
        ("v", 0, 1000, [0x000000, 0x0B1026, 0x1E1B4B]),
        ("estrellas", 0xFFFFFF, 170, 11, 1000), ("estrellas", 0xFDE68A, 35, 23, 1000)]),
    (tr("Desierto"), [
        ("v", 0, 1000, [0xFDE68A, 0xFB923C]), ("disco", 300, 330, 90, 0xFFFBEB),
        ("disco", 220, 1350, 650, 0xD97706), ("disco", 780, 1420, 720, 0xB45309)]),
    (tr("Colinas"), [
        ("v", 0, 1000, [0xBAE6FD, 0xE0F2FE]), ("disco", 820, 180, 70, 0xFEF08A),
        ("disco", 250, 1250, 600, 0x65A30D), ("disco", 800, 1300, 620, 0x4D7C0F),
        ("disco", 450, 1520, 660, 0x3F6212)]),
    (tr("Lago en calma"), [
        ("v", 0, 1000, [0xF9A8D4, 0xFDE68A]),
        ("monte", 300, 250, 520, 0x7C3AED), ("monte", 700, 320, 480, 0x6D28D9),
        ("v", 560, 1000, [0xA78BFA, 0xF9A8D4]),
        ("rect", 200, 620, 450, 626, 0xC4B5FD), ("rect", 560, 700, 820, 706, 0xC4B5FD)]),
    (tr("Volcán"), [
        ("v", 0, 1000, [0x1C1917, 0x7F1D1D]), ("estrellas", 0xFB923C, 70, 5, 420),
        ("monte", 500, 360, 750, 0x292524), ("rect", 440, 360, 560, 380, 0xF97316),
        ("disco", 500, 360, 30, 0xFDBA74)]),
    (tr("Pinar"), [
        ("v", 0, 1000, [0xCCFBF1, 0x5EEAD4]),
        ("monte", 80, 430, 90, 0x14532D), ("monte", 220, 360, 100, 0x14532D),
        ("monte", 340, 480, 80, 0x14532D), ("monte", 470, 390, 110, 0x14532D),
        ("monte", 610, 470, 85, 0x14532D), ("monte", 730, 350, 105, 0x14532D),
        ("monte", 860, 440, 95, 0x14532D), ("monte", 960, 520, 80, 0x14532D),
        ("monte", 150, 640, 90, 0x052E16), ("monte", 400, 600, 100, 0x052E16),
        ("monte", 660, 650, 90, 0x052E16), ("monte", 900, 610, 100, 0x052E16)]),
    (tr("Isla"), [
        ("v", 0, 500, [0x38BDF8, 0xBAE6FD]), ("v", 500, 1000, [0x06B6D4, 0x0E7490]),
        ("disco", 850, 170, 70, 0xFEF9C3),
        ("disco", 450, 690, 140, 0xFDE68A), ("disco", 470, 680, 95, 0x4ADE80),
        ("disco", 490, 670, 45, 0x16A34A)]),
    (tr("Ciudad de noche"), [
        ("v", 0, 1000, [0x0F172A, 0x312E81]), ("estrellas", 0xE2E8F0, 60, 3, 450),
        ("rect", 0, 600, 120, 1000, 0x020617), ("rect", 110, 450, 230, 1000, 0x0B1026),
        ("rect", 230, 550, 330, 1000, 0x020617), ("rect", 330, 350, 430, 1000, 0x0B1026),
        ("rect", 430, 520, 560, 1000, 0x020617), ("rect", 560, 300, 650, 1000, 0x0B1026),
        ("rect", 650, 480, 780, 1000, 0x020617), ("rect", 780, 400, 880, 1000, 0x0B1026),
        ("rect", 880, 580, 1000, 1000, 0x020617),
        ("rect", 140, 500, 160, 520, 0xFDE68A), ("rect", 360, 400, 380, 420, 0xFDE68A),
        ("rect", 390, 480, 410, 500, 0xFDE68A), ("rect", 580, 360, 600, 380, 0xFDE68A),
        ("rect", 600, 450, 620, 470, 0xFDE68A), ("rect", 800, 450, 820, 470, 0xFDE68A),
        ("rect", 830, 560, 850, 580, 0xFDE68A), ("rect", 470, 600, 490, 620, 0xFDE68A)]),
    (tr("Playa"), [
        ("v", 0, 450, [0x7DD3FC, 0xE0F2FE]), ("v", 450, 650, [0x0EA5E9, 0x22D3EE]),
        ("v", 650, 1000, [0xFDE68A, 0xFCD34D]), ("disco", 150, 150, 60, 0xFFFFFF),
        ("rect", 0, 650, 1000, 662, 0xF8FAFC)]),
    (tr("Nevada"), [
        ("v", 0, 1000, [0x64748B, 0xCBD5E1]),
        ("disco", 250, 1200, 450, 0xF8FAFC), ("disco", 750, 1250, 500, 0xF1F5F9),
        ("estrellas", 0xFFFFFF, 240, 31, 1000)]),
    (tr("Aurora boreal"), [
        ("v", 0, 1000, [_NOCHE, 0x022C22, 0x047857, 0x022C22, _NOCHE]),
        ("estrellas", 0xFFFFFF, 80, 13, 1000),
        ("monte", 200, 700, 400, 0x000000), ("monte", 650, 660, 500, 0x000000)]),
    (tr("Campo al amanecer"), [
        ("v", 0, 600, [0xFECACA, 0xFDE68A]), ("disco", 500, 600, 140, 0xFFFBEB),
        ("franjas", 600, 1000, [0x84CC16, 0x65A30D, 0x4D7C0F, 0x3F6212])]),
    (tr("Tormenta"), [
        ("diag", [0x374151, 0x374151, 0x374151, 0x4B5563], 10, 0),
        ("v", 0, 150, [0x111827, 0x374151])]),
    (tr("Fondo marino"), [
        ("v", 0, 1000, [0x0E7490, 0x164E63, 0x082F49]),
        ("anillo", 200, 300, 25, 5, 0x67E8F9), ("anillo", 260, 200, 15, 4, 0x67E8F9),
        ("anillo", 700, 400, 30, 6, 0x67E8F9), ("anillo", 760, 260, 18, 4, 0x67E8F9),
        ("monte", 120, 650, 60, 0x065F46), ("monte", 300, 720, 50, 0x047857),
        ("monte", 820, 600, 70, 0x065F46), ("monte", 930, 760, 50, 0x047857)]),
    (tr("Galaxia"), [
        ("v", 0, 1000, [0x000000, 0x2E1065, 0x000000]),
        ("disco", 500, 500, 320, 0x3B0764), ("disco", 500, 500, 200, 0x6D28D9),
        ("disco", 500, 500, 70, 0xC4B5FD), ("estrellas", 0xFFFFFF, 220, 17, 1000)]),
    (tr("Planeta"), [
        ("v", 0, 1000, [_NOCHE, 0x0F172A]), ("estrellas", 0xFFFFFF, 120, 19, 1000),
        ("disco", 650, 560, 270, 0xEA580C), ("disco", 640, 550, 220, 0xF59E0B),
        ("disco", 620, 520, 110, 0xFCD34D), ("disco", 230, 240, 45, 0xE2E8F0)]),
    ]
FONDOS += [
    # --- geométricos (35-62)
    (tr("Rayas diagonales"), [("diag", [0x1E293B, 0x334155], 60, 1)]),
    (tr("Caramelo"), [("diag", [0xFFFFFF, 0xEF4444], 50, 1)]),
    (tr("Precaución"), [("diag", [0xFACC15, 0x111111], 70, 1)]),
    (tr("Menta y nata"), [("diag", [0xD1FAE5, 0xFFFFFF], 40, 0)]),
    (tr("Chevrones"), [("zigzag", [0x0F766E, 0x14B8A6, 0x99F6E4], 50, 60)]),
    (tr("Zigzag retro"), [("zigzag", [0xF97316, 0xFDE68A, 0x0EA5E9, 0x1E3A8A], 40, 40)]),
    (tr("Ondas"), [("anillos", 500, 500, 40, [0x1E3A8A, 0x2563EB, 0x60A5FA])]),
    (tr("Diana"), [("anillos", 500, 500, 80, [0xEF4444, 0xFFFFFF])]),
    (tr("Hipnosis"), [("anillos", 500, 500, 40, [0x000000, 0xFFFFFF])]),
    (tr("Eco"), [("anillos", 0, 1000, 130, [0x312E81, 0x4338CA, 0x6366F1, 0x818CF8])]),
    (tr("Tablero"), [("cuadros", 0x111827, 0xF9FAFB, 100)]),
    (tr("Mantel de picnic"), [("cuadros", 0xFFFFFF, 0xDC2626, 80)]),
    (tr("Ajedrez verde"), [("cuadros", 0x14532D, 0xBBF7D0, 120)]),
    (tr("Rejilla"), [("v", 0, 1000, [0x0F172A, 0x1E293B]), ("rejilla", 0x334155, 60, 1)]),
    (tr("Plano"), [("v", 0, 1000, [0x1E3A8A]), ("rejilla", 0x3B82F6, 50, 1),
                   ("rejilla", 0x93C5FD, 250, 1)]),
    (tr("Cuaderno"), [("v", 0, 1000, [0xFFFFFF]), ("rejilla", 0xBFDBFE, 40, 1),
                      ("rect", 80, 0, 84, 1000, 0xFCA5A5)]),
    (tr("Lunares"), [("v", 0, 1000, [0xFDF2F8]), ("lunares", 0xEC4899, 60, 15)]),
    (tr("Confeti"), [("v", 0, 1000, [0x1E1B4B]), ("lunares", 0xF472B6, 90, 12),
                     ("estrellas", 0xFDE047, 120, 41, 1000), ("estrellas", 0x22D3EE, 120, 43, 1000)]),
    (tr("Lunares azules"), [("v", 0, 1000, [0x1E3A8A]), ("lunares", 0x93C5FD, 50, 10)]),
    (tr("Bauhaus"), [
        ("v", 0, 1000, [0xF5F0E1]), ("rect", 0, 0, 380, 1000, 0x1D4ED8),
        ("disco", 650, 350, 220, 0xEAB308), ("rect", 500, 620, 950, 1000, 0xDC2626),
        ("rect", 380, 0, 392, 1000, 0x111111)]),
    (tr("Mondrian"), [
        ("v", 0, 1000, [0xFAFAF9]), ("rect", 0, 0, 300, 450, 0xDC2626),
        ("rect", 700, 600, 1000, 1000, 0x1D4ED8), ("rect", 300, 855, 520, 1000, 0xFACC15),
        ("rect", 300, 0, 312, 1000, 0x111111), ("rect", 0, 450, 1000, 465, 0x111111),
        ("rect", 700, 465, 712, 1000, 0x111111), ("rect", 0, 840, 700, 855, 0x111111),
        ("rect", 520, 855, 532, 1000, 0x111111)]),
    (tr("Sintetizador"), [
        ("v", 0, 600, [0x1E1B4B, 0x86198F, 0xF472B6]), ("disco", 500, 600, 250, 0xFDE047),
        ("rect", 250, 470, 750, 480, 0xC026D3), ("rect", 250, 520, 750, 533, 0xC026D3),
        ("rect", 250, 565, 750, 582, 0xC026D3),
        ("v", 600, 1000, [0x0F0A1F, 0x1E1B4B]), ("rejilla", 0xF0ABFC, 70, 1, 600)]),
    (tr("Años setenta"), [("franjas", 0, 1000, [0x7C2D12, 0xC2410C, 0xEA580C, 0xF59E0B, 0xFDE68A])]),
    (tr("Código de barras"), [("cols", [0x111111, 0xFAFAFA, 0x111111, 0x111111, 0xFAFAFA, 0x111111,
                                         0xFAFAFA, 0xFAFAFA, 0x111111, 0xFAFAFA, 0x111111, 0x111111,
                                         0x111111, 0xFAFAFA, 0x111111, 0xFAFAFA, 0xFAFAFA, 0x111111,
                                         0xFAFAFA, 0x111111, 0x111111, 0xFAFAFA, 0x111111, 0xFAFAFA])]),
    (tr("Pastel"), [("cols", [0xFBCFE8, 0xDDD6FE, 0xBFDBFE, 0xBBF7D0, 0xFEF08A, 0xFED7AA])]),
    (tr("Neón"), [("v", 0, 1000, [0x0A0A0A]), ("horiz", 300, 0xF0ABFC, 2),
                  ("horiz", 500, 0x22D3EE, 2), ("horiz", 700, 0xA3E635, 2)]),
    (tr("Terminal"), [("v", 0, 1000, [0x0A0F0A]), ("rejilla", 0x0F2F0F, 40, 1),
                      ("rect", 60, 80, 80, 130, 0x22C55E)]),
    (tr("Píxeles"), [("cuadros", 0x312E81, 0x3730A3, 30)]),
    ]
FONDOS += [
    # --- PyOS (63-72)
    (tr("PyOS azul"), [("v", 0, 1000, [0x10203F, 0x3D6AA8]), ("rejilla", 0x1F3A68, 80, 1)]),
    (tr("PyOS grafito"), [("v", 0, 1000, [0x111111, 0x3A3A3A]), ("horiz", 900, 0xF59E0B, 1)]),
    (tr("Arranque"), [("v", 0, 1000, [0x000000]), ("rect", 300, 520, 700, 540, 0x1F2937),
                      ("rect", 300, 520, 620, 540, 0x2563EB)]),
    (tr("Núcleo"), [("anillos", 500, 500, 60, [0x0B1220, 0x0F1B33, 0x13254A]),
                    ("disco", 500, 500, 60, 0x2563EB), ("disco", 500, 500, 25, 0x93C5FD)]),
    (tr("Paginación"), [("cuadros", 0x0F172A, 0x1E293B, 60), ("rect", 420, 360, 480, 440, 0x2563EB),
                        ("rect", 540, 540, 600, 600, 0x2563EB)]),
    (tr("Paquetes de red"), [
        ("v", 0, 1000, [0x082F49]),
        ("horiz", 200, 0x0E7490, 1), ("horiz", 400, 0x0E7490, 1), ("horiz", 600, 0x0E7490, 1),
        ("horiz", 800, 0x0E7490, 1),
        ("rect", 100, 185, 160, 215, 0x38BDF8), ("rect", 600, 385, 660, 415, 0x38BDF8),
        ("rect", 300, 585, 360, 615, 0x38BDF8), ("rect", 800, 785, 860, 815, 0x38BDF8)]),
    (tr("Actualización A/B"), [("v", 0, 1000, [0x052E16, 0x14532D]),
                               ("anillo", 380, 500, 180, 30, 0x4ADE80),
                               ("anillo", 620, 500, 180, 30, 0x86EFAC)]),
    (tr("Firma"), [("zigzag", [0x1C1917, 0x1C1917, 0x1C1917, 0xD97706], 15, 30)]),
    (tr("Consola UEFI"), [("v", 0, 1000, [0x000000]), ("rejilla", 0x111111, 50, 1),
                          ("rect", 0, 0, 1000, 40, 0x1E3A8A)]),
    (tr("LOOK"), [("v", 0, 1000, [0x2F6FDB, 0x1D4ED8]), ("lunares", 0x3B82F6, 80, 20)]),
    ]
FONDOS += [
    # --- estaciones y naturaleza (73-84)
    (tr("Primavera"), [("v", 0, 1000, [0xFCE7F3, 0xFBCFE8]), ("lunares", 0xF9A8D4, 70, 12),
                       ("estrellas", 0xFFFFFF, 80, 47, 1000)]),
    (tr("Verano"), [("v", 0, 700, [0x0EA5E9, 0x7DD3FC]), ("disco", 800, 200, 120, 0xFDE047),
                    ("v", 700, 1000, [0xFDE68A])]),
    (tr("Otoño"), [("v", 0, 1000, [0x7C2D12, 0xEA580C, 0xFBBF24]),
                   ("estrellas", 0x92400E, 160, 53, 1000)]),
    (tr("Invierno"), [("v", 0, 1000, [0x1E3A8A, 0x93C5FD]), ("rect", 0, 880, 1000, 1000, 0xF8FAFC),
                      ("estrellas", 0xFFFFFF, 250, 59, 1000)]),
    (tr("Cerezo"), [("v", 0, 1000, [0xFFF1F2, 0xFECDD3]), ("disco", 200, 250, 120, 0xFDA4AF),
                    ("disco", 320, 180, 90, 0xFB7185), ("disco", 780, 700, 150, 0xFDA4AF),
                    ("disco", 880, 820, 90, 0xFB7185), ("estrellas", 0xFFFFFF, 90, 61, 1000)]),
    (tr("Lluvia"), [("diag", [0x475569, 0x475569, 0x475569, 0x94A3B8], 6, 0)]),
    (tr("Niebla"), [("v", 0, 1000, [0xF1F5F9, 0xCBD5E1, 0xF1F5F9])]),
    (tr("Brasas"), [("v", 0, 1000, [0x0C0A09, 0x431407]), ("estrellas", 0xF97316, 200, 67, 1000),
                    ("estrellas", 0xFDE047, 60, 71, 1000)]),
    (tr("Selva"), [("v", 0, 1000, [0x022C22, 0x14532D]),
                   ("monte", 100, 300, 160, 0x166534), ("monte", 300, 450, 150, 0x15803D),
                   ("monte", 520, 250, 170, 0x166534), ("monte", 720, 420, 160, 0x15803D),
                   ("monte", 920, 320, 160, 0x166534), ("monte", 200, 650, 180, 0x052E16),
                   ("monte", 620, 600, 200, 0x052E16), ("monte", 880, 700, 160, 0x052E16)]),
    (tr("Constelaciones"), [("v", 0, 1000, [0x0F172A]), ("estrellas", 0xE2E8F0, 110, 73, 1000),
                            ("estrellas", 0x93C5FD, 40, 79, 1000)]),
    (tr("Mar abierto"), [("zigzag", [0x0369A1, 0x0284C7, 0x0EA5E9, 0x38BDF8], 30, 25)]),
    (tr("Glaciar"), [("v", 0, 1000, [0xE0F2FE, 0x7DD3FC]),
                     ("monte", 250, 350, 500, 0xBAE6FD, 0xFFFFFF), ("monte", 700, 300, 550, 0x93C5FD, 0xFFFFFF),
                     ("rect", 0, 850, 1000, 1000, 0x0EA5E9)]),
    ]
FONDOS += [
    # --- colores lisos y tranquilos (85-99)
    (tr("Negro"), [("v", 0, 1000, [0x000000])]),
    (tr("Gris carbón"), [("v", 0, 1000, [0x1F2937])]),
    (tr("Azul marino"), [("v", 0, 1000, [0x0B1F3A])]),
    (tr("Verde oscuro"), [("v", 0, 1000, [0x0B2A1A])]),
    (tr("Burdeos"), [("v", 0, 1000, [0x3B0A16])]),
    (tr("Arena clara"), [("v", 0, 1000, [0xF5F0E1])]),
    (tr("Blanco roto"), [("v", 0, 1000, [0xF8FAFC])]),
    (tr("Calma"), [("v", 0, 1000, [0xE7ECEF, 0xD5DEE3])]),
    (tr("Sepia"), [("v", 0, 1000, [0x3B2A1A, 0x8B6B4A, 0xD8C3A5])]),
    (tr("Escala de grises"), [("diag", [0x262626, 0x404040, 0x525252, 0x404040], 80, 1)]),
    (tr("Vaporwave"), [("h", [0xFF71CE, 0xB967FF, 0x01CDFE])]),
    (tr("Neón rosa"), [("anillos", 500, 1000, 80, [0x0A0A0A, 0x0A0A0A, 0xEC4899])]),
    (tr("Cian"), [("v", 0, 1000, [0x083344, 0x06B6D4])]),
    (tr("Ámbar"), [("v", 0, 1000, [0x451A03, 0xF59E0B])]),
    (tr("Esmeralda"), [("v", 0, 1000, [0x022C22, 0x10B981])]),
    ]
FONDOS += [
    # --- 100 y 101
    # Orgullo: diseño propio (no la bandera Progress de Daniel Quasar, que es CC BY-NC-SA):
    # la bandera arcoíris de 6 franjas y, delante, un corazón con los colores de la bandera trans.
    (tr("Orgullo LGTBIQ+ y trans"), [
        ("franjas", 0, 1000, _ARCOIRIS),
        ("corazon", 500, 520, 700, [0xFFFFFF]),
        ("corazon", 500, 520, 620, _TRANS)]),
    (tr("Orgullo femboy"), [("franjas", 0, 1000, _FEMBOY)]),
    ]


# ---------------------------------------------------------------- galería (Ajustes > Apariencia)
class FondosGaleria(Window):
    """Los 101 fondos en miniatura, por páginas. Clic o Intro: se pone de fondo.
    Teclado: flechas (pasan de página), Re Pág / Av Pág, Inicio / Fin, Intro."""
    icon = "image"
    min_w = 420
    min_h = 360
    TW = 144                                   # miniatura en pantalla (se dibuja a la mitad y x2)
    GAP = 12
    LABEL_H = 22

    def __init__(self):
        Window.__init__(self, tr("Fondos de PyOS"), 720, 540)
        self.thumbs = {}
        self.sel = fondo_de_ajuste(SETTINGS.get("wallpaper", "")) or 1
        self.page = 0
        self.msg = ""
        self.cols, self.rows = 4, 3

    def th(self):
        W = self.wm.W if self.wm is not None else 1024
        H = (self.wm.H if self.wm is not None else 768) - TASK_H
        return self.TW * H // W

    def layout(self):
        cw, ch = self.content()[2], self.content()[3]
        self.cols = max(1, (cw - 2 * self.GAP) // (self.TW + self.GAP))
        self.rows = max(1, (ch - 40 - 50) // (self.th() + self.LABEL_H + self.GAP))
        self.page = (self.sel - 1) // self.per_page()
        self.buttons = []
        y = ch - 42
        self.button_row(12, y, [(tr("Anterior"), self.prev_page), (tr("Siguiente"), self.next_page),
                                (tr("Degradado del tema"), self.reset)], maxw=cw - 24)

    def per_page(self):
        return self.cols * self.rows

    def pages(self):
        return (len(FONDOS) + self.per_page() - 1) // self.per_page()

    def thumb(self, n):
        t = self.thumbs.get(n)
        if t is None:
            tw = self.TW // 2
            t = fondo_render(n, tw, self.th() // 2)
            t = (t[0], t[1], bytes(t[2]))
            self.thumbs[n] = t
        return t

    def cell(self, i):
        """Rectángulo (local al contenido) de la miniatura i de la página."""
        r, c = i // self.cols, i % self.cols
        return (self.GAP + c * (self.TW + self.GAP), 34 + r * (self.th() + self.LABEL_H + self.GAP),
                self.TW, self.th())

    def draw_content(self, g, x, y, w, h):
        if not self.buttons:                   # primer dibujo: ya se sabe el tamaño de la pantalla
            self.layout()
        g.append(("text", x + self.GAP, y + 8, clip_text(
            tr("Todos son opcionales. Página %d de %d") % (self.page + 1, self.pages()),
            w - 2 * self.GAP), T["muted"], None))
        first = self.page * self.per_page()
        for i in range(self.per_page()):
            n = first + i + 1
            if n > len(FONDOS):
                break
            cx, cy, cw, chh = self.cell(i)
            tw, thh, px = self.thumb(n)
            if n == self.sel:
                g.append(("frame", x + cx - 3, y + cy - 3, cw + 6, chh + 6, T["accent"], 3))
            g.append(("image", x + cx, y + cy, tw, thh, px, 2))
            g.append(("text", x + cx, y + cy + chh + 3, clip_text("%d  %s" % (n, fondo_nombre(n)), cw),
                      T["text"], None))
        line = self.msg or "%d · %s" % (self.sel, fondo_nombre(self.sel))
        g.append(("text", x + self.GAP, y + h - 42 - FH - 6, clip_text(line, w - 2 * self.GAP),
                  T["accent"], None))

    def on_resize(self):
        self.layout()

    def select(self, n, apply_it=False):
        self.sel = max(1, min(len(FONDOS), n))
        self.page = (self.sel - 1) // self.per_page()
        self.msg = ""
        if apply_it:
            self.wm.set_wallpaper("fondo:%d" % self.sel)
            self.msg = tr("Fondo de escritorio: %d · %s") % (self.sel, fondo_nombre(self.sel))
        self.redraw()

    def prev_page(self):
        self.select(self.sel - self.per_page())

    def next_page(self):
        self.select(self.sel + self.per_page())

    def reset(self):
        self.wm.set_wallpaper("")
        self.msg = tr("Fondo: %s") % tr("degradado del tema")
        self.redraw()

    def on_mouse(self, kind, x, y, b):
        if kind != "down":
            return
        first = self.page * self.per_page()
        for i in range(self.per_page()):
            if first + i + 1 > len(FONDOS):
                break
            if rin(self.cell(i), x, y):
                self.select(first + i + 1, True)
                return

    def on_key(self, k):
        if k == "left":
            self.select(self.sel - 1)
        elif k == "right":
            self.select(self.sel + 1)
        elif k == "up":
            self.select(self.sel - self.cols)
        elif k == "down":
            self.select(self.sel + self.cols)
        elif k == "pgup":
            self.prev_page()
        elif k == "pgdn":
            self.next_page()
        elif k == "home":
            self.select(1)
        elif k == "end":
            self.select(len(FONDOS))
        elif k == "enter":
            self.select(self.sel, True)
