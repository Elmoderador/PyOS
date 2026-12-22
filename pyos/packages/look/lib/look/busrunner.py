# /lib/look/busrunner.py — BUS RUNNER (PyOS 5.0.0): eres un paquete de datos que corre por el bus
# de PyOS. Tres carriles; ← → cambian de carril, ↑ salta (los procesos zombi), ↓ se agacha (las
# interrupciones). El cortafuegos y los pánicos de KCFS solo se esquivan cambiando de carril.
# Recoges bytes (cada 4 KiB, premio) y mejoras: elevar (inmune un rato), caché (imán de bytes) y
# sync (una vida más). Se compila la primera vez que se abre (games.py), no al arrancar LOOK.
#
# Huevo de pascua: escribir «panic» durante la partida enseña una pantalla con el diseño de la de
# pánico de KCFS y el código EASTER EGG. La dibuja el juego dentro de su ventana: el kernel no se
# entera, no se escribe ningún informe y una tecla devuelve a la partida (en pausa).

BUS_LANES, BUS_ROWS, BUS_LW, BUS_RH = 3, 15, 88, 30
BUS_PR = BUS_ROWS - 2                    # fila del jugador
BUS_TOP = 34
BUS_SIDE = 158
BUS_EGG = "panic"
BUS_COL = {"fondo": 0x0A0F1E, "linea": 0x1E293B, "punto": 0x334155, "yo": 0x39FF88, "yo2": 0x0B3D24,
           "zombi": 0x6B7280, "irq": 0xFACC15, "fw": 0xF97316, "kcfs": 0xEF4444, "byte": 0x22D3EE,
           "elevar": 0xA855F7, "cache": 0x3B82F6, "sync": 0x22C55E, "sombra": 0x020617}
BUS_LABEL = {"zombi": "Z", "irq": "IRQ", "kcfs": "KCFS", "elevar": "E", "cache": "C", "sync": "S"}
# lo que se salta (↑), lo que se pasa agachado (↓) y lo que hay que esquivar sí o sí
BUS_LOW, BUS_HIGH, BUS_WALL = ("zombi",), ("irq",), ("fw", "kcfs")
BUS_POWER = ("elevar", "cache", "sync")


def bus_wrap(text, n):
    out, line = [], ""
    for w in text.split(" "):
        if line and len(line) + 1 + len(w) > n:
            out.append(line)
            line = w
        else:
            line = (line + " " + w) if line else w
    out.append(line)
    return out


class BusRunner(Window):
    icon = "busrunner"
    resizable = False

    def __init__(self):
        Window.__init__(self, "BUS RUNNER", 8 + BUS_LANES * BUS_LW + 10 + BUS_SIDE + 2,
                        BUS_TOP + BUS_ROWS * BUS_RH + 8 + TITLE_H + 1)
        self.rng = LRng()
        self.best = best_get("look-busrunner") or 0
        self.typed = ""
        self.reset()

    def reset(self):
        self.lane = 1
        self.objs = []                   # [tipo, carril, fila, carriles que ocupa]
        self.state = "ready"             # ready, run, pause, over, egg
        self.back = "pause"              # a qué vuelve el huevo de pascua
        self.rows = 0
        self.bytes = 0
        self.blocks = 0
        self.score = 0
        self.air = self.duck = 0
        self.shield = self.magnet = 0
        self.lives = 0
        self.gap = 0
        self.speed = 150
        self.next_t = 0
        self.flash = ""
        self.side = None
        self.redraw()

    # ---------------------------------------------------------- reglas
    def spawn(self):
        r = self.rng.below(100)
        lane = self.rng.below(BUS_LANES)
        if r < 22:
            self.objs.append(["zombi", lane, 0, 1])
        elif r < 42:
            self.objs.append(["irq", lane, 0, 1])
        elif r < 56:
            self.objs.append(["kcfs", lane, 0, 1])
        elif r < 70:
            first = self.rng.below(2)    # el cortafuegos tapa dos carriles: queda uno libre
            self.objs.append(["fw", first, 0, 2])
            lane = 2 if first == 0 else 0
            self.objs.append(["byte", lane, 0, 1])
            return
        elif r < 80:
            a = lane
            b = (lane + 1 + self.rng.below(2)) % BUS_LANES
            self.objs.append(["zombi", a, 0, 1])
            self.objs.append(["irq", b, 0, 1])
            return
        else:
            for i in range(BUS_LANES):
                if self.rng.below(3):
                    self.objs.append(["byte", i, 0, 1])
            if self.rng.below(5) == 0:
                self.objs.append([BUS_POWER[self.rng.below(3)], lane, 0, 1])
            return
        other = (lane + 1 + self.rng.below(2)) % BUS_LANES
        if self.rng.below(2):
            self.objs.append(["byte", other, 0, 1])

    def covers(self, o, lane):
        return o[1] <= lane < o[1] + o[3]

    def touch(self):
        """Lo que hay en la fila del jugador, en su carril (y los bytes con el imán)."""
        keep = []
        hit = False
        for o in self.objs:
            here = o[2] == BUS_PR
            mine = here and self.covers(o, self.lane)
            kind = o[0]
            if kind == "byte" and here and (mine or self.magnet > 0):
                self.bytes += 64
                if self.bytes // 4096 > self.blocks:
                    self.blocks = self.bytes // 4096
                    self.score += 100
                    self.flash = tr("¡Bloque de 4 KiB! +100")
                continue
            if mine and kind in BUS_POWER:
                if kind == "elevar":
                    self.shield = 30
                elif kind == "cache":
                    self.magnet = 45
                else:
                    self.lives += 1
                self.flash = {"elevar": tr("elevar: inmune un rato"), "cache": tr("caché: imán de bytes"),
                              "sync": tr("sync: una vida más")}[kind]
                continue
            if mine and self.shield <= 0:
                if (kind in BUS_LOW and self.air > 0) or (kind in BUS_HIGH and self.duck > 0):
                    pass
                elif kind in BUS_LOW or kind in BUS_HIGH or kind in BUS_WALL:
                    hit = True
            keep.append(o)
        self.objs = keep
        if hit:
            if self.lives > 0:
                self.lives -= 1
                self.shield = 12
                self.objs = [o for o in self.objs if o[2] < BUS_PR - 3 or o[0] == "byte"]
                self.flash = tr("sync: has vuelto al último punto guardado")
            else:
                self.state = "over"
                if self.score > self.best:
                    self.best = self.score
                    best_put("look-busrunner", self.score)

    def step(self):
        self.rows += 1
        self.score += 1
        for o in self.objs:
            o[2] += 1
        self.objs = [o for o in self.objs if o[2] < BUS_ROWS]
        self.air = max(0, self.air - 1)
        self.duck = max(0, self.duck - 1)
        self.shield = max(0, self.shield - 1)
        self.magnet = max(0, self.magnet - 1)
        self.gap -= 1
        if self.gap <= 0:
            self.spawn()
            self.gap = 3 + self.rng.below(3) if self.rows < 300 else 2 + self.rng.below(3)
        if self.rows % 25 == 0:
            self.speed = max(70, self.speed - 4)
        self.touch()

    def tick(self, now):
        if self.state != "run":
            return False
        if now < self.next_t:
            return True
        self.next_t = now + self.speed
        self.step()
        self.redraw_field()
        return self.state == "run"

    def redraw_field(self):
        """Cada paso: el bus y la línea de arriba (puntos). El panel lateral, solo si cambia.
        Como en la Serpiente, nada de repintar la ventana entera (en UEFI cuesta)."""
        if self.wm is None:
            return
        if self.state != "run":
            self.redraw()
            return
        cx, cy, cw, ch = self.content()
        self.wm.damage((cx, cy, cw, BUS_TOP))
        self.wm.damage((cx + 8, cy + BUS_TOP, BUS_LANES * BUS_LW, BUS_ROWS * BUS_RH))
        side = (self.bytes, self.blocks, self.shield, self.magnet, self.lives)
        if side != self.side:
            self.side = side
            self.wm.damage((cx + 8 + BUS_LANES * BUS_LW + 2, cy + BUS_TOP, BUS_SIDE + 10, BUS_ROWS * BUS_RH))

    def on_key(self, k):
        if self.state == "egg":
            self.state = self.back
            self.redraw()
            return
        if len(k) == 1 and k.isalpha():
            self.typed = (self.typed + k.lower())[-len(BUS_EGG):]
            if self.typed == BUS_EGG and self.state in ("run", "pause", "ready"):
                self.typed = ""
                self.back = "pause" if self.state != "ready" else "ready"
                self.state = "egg"
                self.redraw()
            return
        if k == "enter" and self.state == "over":
            self.reset()
            return
        if k == " ":
            if self.state == "run":
                self.state = "pause"
            elif self.state in ("pause", "ready"):
                self.state = "run"
            self.redraw()
            return
        if k not in ("left", "right", "up", "down") or self.state == "over":
            return
        if self.state in ("ready", "pause"):
            self.state = "run"
        if k == "left" and self.lane > 0:
            self.lane -= 1
        elif k == "right" and self.lane < BUS_LANES - 1:
            self.lane += 1
        elif k == "up":
            self.air, self.duck = 4, 0
        elif k == "down":
            self.duck, self.air = 4, 0
        self.touch()
        self.redraw()

    def on_mouse(self, kind, x, y, b):
        if kind == "down" and self.state == "egg":
            self.state = self.back
            self.redraw()
        elif kind == "down" and self.state == "over":
            self.reset()

    # ---------------------------------------------------------- dibujo
    def draw_content(self, g, x, y, w, h):
        if self.state == "egg":
            self.draw_egg(g, x, y, w, h)
            return
        msg = {"ready": tr("flechas para empezar"), "pause": tr("pausa (espacio)"),
               "over": tr("fin: Intro o clic para otra"), "run": self.flash}[self.state]
        g.append(("text", x + 8, y + 8, tr("Puntos: %d") % self.score, T["text"], None))
        if msg:
            g.append(("text", x + w - 8 - FW * len(msg), y + 8, msg, T["accent"], None))
        fx, fy = x + 8, y + BUS_TOP
        fw, fh = BUS_LANES * BUS_LW, BUS_ROWS * BUS_RH
        C = BUS_COL
        g.append(("rect", fx, fy, fw, fh, C["fondo"]))
        for i in range(1, BUS_LANES):
            lx = fx + i * BUS_LW
            g.append(("rect", lx, fy, 1, fh, C["linea"]))
            r = self.rows % 4
            while r < BUS_ROWS:
                g.append(("rect", lx - 1, fy + r * BUS_RH + 4, 3, 10, C["punto"]))
                r += 4
        for o in self.objs:
            self.draw_obj(g, fx, fy, o)
        self.draw_me(g, fx, fy)
        # panel lateral
        sx, sy = fx + fw + 10, fy
        lines = [(tr("Récord: %d") % self.best, T["text"]), (tr("Bytes: %d") % self.bytes, T["text"]),
                 (tr("Bloques de 4 KiB: %d") % self.blocks, T["text"]), ("", None)]
        if self.shield > 0:
            lines.append((tr("elevar: %d") % self.shield, C["elevar"]))
        if self.magnet > 0:
            lines.append((tr("caché: %d") % self.magnet, C["cache"]))
        if self.lives > 0:
            lines.append((tr("sync: %d") % self.lives, C["sync"]))
        lines += [("", None), (tr("← → carril"), T["muted"]), (tr("↑ saltar (Z)"), T["muted"]),
                  (tr("↓ agacharse (IRQ)"), T["muted"]), (tr("espacio: pausa"), T["muted"])]
        for text, col in lines:
            if text:
                g.append(("text", sx, sy, text[:BUS_SIDE // FW], col, None))
            sy += FH + 4

    def draw_obj(self, g, fx, fy, o):
        C = BUS_COL
        kind, lane, row, span = o
        ox, oy = fx + lane * BUS_LW, fy + row * BUS_RH
        if kind == "byte":
            g.append(("rect", ox + BUS_LW // 2 - 5, oy + BUS_RH // 2 - 5, 10, 10, C["byte"]))
            return
        if kind == "irq":
            g.append(("rect", ox + 6, oy + 6, BUS_LW - 12, FH, C["irq"]))
            g.append(("text", ox + BUS_LW // 2 - 12, oy + 6, "IRQ", 0x111827, None))
            return
        if kind == "fw":
            g.append(("rect", ox + 4, oy + 2, span * BUS_LW - 8, BUS_RH - 4, C["fw"]))
            label = tr("CORTAFUEGOS")
            g.append(("text", ox + span * BUS_LW // 2 - FW * len(label) // 2, oy + 6, label, 0x111827, None))
            return
        col = C[kind]
        pad = 10 if kind in BUS_POWER else 8
        g.append(("rect", ox + pad, oy + 2, BUS_LW - 2 * pad, BUS_RH - 4, col))
        label = BUS_LABEL[kind]
        g.append(("text", ox + BUS_LW // 2 - FW * len(label) // 2, oy + 6, label,
                  0xFFFFFF if kind != "zombi" else 0x111827, None))

    def draw_me(self, g, fx, fy):
        C = BUS_COL
        px, py = fx + self.lane * BUS_LW, fy + BUS_PR * BUS_RH
        if self.state == "over":
            col = 0x6B7280
        else:
            col = C["yo"]
        if self.air > 0:
            g.append(("rect", px + 18, py + 10, BUS_LW - 36, 14, C["sombra"]))
            g.append(("rect", px + 10, py - 8, BUS_LW - 20, 24, col))
            g.append(("text", px + BUS_LW // 2 - 12, py - 6, "</>", C["yo2"], None))
        elif self.duck > 0:
            g.append(("rect", px + 12, py + 14, BUS_LW - 24, 12, col))
        else:
            g.append(("rect", px + 14, py + 2, BUS_LW - 28, 24, col))
            g.append(("text", px + BUS_LW // 2 - 12, py + 4, "</>", C["yo2"], None))
        if self.shield > 0 and self.state != "over":
            g.append(("frame", px + 6, py - 10, BUS_LW - 12, BUS_RH + 12, C["elevar"], 2))

    def draw_egg(self, g, x, y, w, h):
        """La pantalla de pánico de KCFS (mismos colores y orden), con el código EASTER EGG."""
        BG, PANEL, EDGE, INK, SOFT, QUIET = 0x0B1426, 0x16233D, 0x39FF88, 0xFFFFFF, 0xD6DEEC, 0x9AA8C2
        g.append(("rect", x, y, w, h, BG))
        mx = 16
        cols = (w - 2 * mx) // FW
        yy = y + 18
        title = tr("PyOS se ha detenido")
        g.append(("text", x + mx, yy, title, INK, None))          # «negrita»: dos pasadas
        g.append(("text", x + mx + 1, yy, title, INK, None))
        yy += FH + 10
        g.append(("rect", x + mx, yy, min(w - 2 * mx, 36 * FW), 3, EDGE))
        yy += 12
        intro = tr("Ha ocurrido un error grave en el kernel y PyOS se ha parado para proteger tus datos.")
        for line in bus_wrap(intro, cols):
            g.append(("text", x + mx, yy, line, SOFT, None))
            yy += FH + 2
        yy += FH // 2
        for item in (tr("Para volver a la partida, pulsa una tecla."),
                     tr("No se ha guardado ningún informe: en realidad no ha pasado nada.")):
            for i, line in enumerate(bus_wrap(item, cols - 2)):
                g.append(("text", x + mx, yy, ("- " if i == 0 else "  ") + line, INK, None))
                yy += FH + 2
        yy += FH // 2
        det = [tr("Clase") + ": easter_egg · BusRunner", tr("Error") + ": EASTER EGG",
               "PyOS %s · BUS RUNNER" % VERSION, tr("Pila (la más reciente primero)") + ": bus_runner (busrunner.py)"]
        lines = []
        for d in det:
            lines += bus_wrap(d, cols - 4)[:2]
        box_h = (len(lines) + 1) * (FH + 2) + 16
        g.append(("rect", x + mx, yy, w - 2 * mx, box_h, PANEL))
        g.append(("rect", x + mx, yy, 4, box_h, EDGE))
        ly = yy + 8
        g.append(("text", x + mx + 2 * FW, ly, tr("Detalles técnicos (KCFS)"), QUIET, None))
        ly += FH + 2
        for line in lines:
            g.append(("text", x + mx + 2 * FW, ly, line, INK, None))
            ly += FH + 2
        yy += box_h + FH // 2
        g.append(("text", x + mx, yy, "KCFS · PyOS Kernel Crash Failure System", QUIET, None))
