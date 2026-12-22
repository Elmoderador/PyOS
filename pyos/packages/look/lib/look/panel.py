# /lib/look/panel.py — 5.0.0 (función 5): panel con todas las aplicaciones, por categorías:
# las de PyOS, las del sistema, los juegos del registro y las de terceros (LOOK_APPS). Lo carga
# LOOK la primera vez que se abre (Alt+A o «Todas las apps» en el menú): no alarga el arranque.
#
# Teclado: escribir filtra por nombre; flechas eligen; Intro abre; Esc borra el filtro o cierra.
# Ratón: un clic elige, doble clic abre (un clic si está puesto «Abrir con un solo clic»).


def app_panel_items(wm):
    """[(categoría, [(nombre, icono, acción)])], sin categorías vacías."""
    pyos = [it for it in start_menu_items(wm)[:8] if it is not None]
    pyos += [(tr("Ayuda"), "info", launch(wm, Help)), (tr("Acerca de"), "info", launch(wm, About))]
    system = [it for it in system_apps(wm) if it[0] != tr("Buscar  (Alt+L)")]
    system += [(tr("Aplicaciones"), "apps", launch(wm, AppCenter)), (tr("Ajustes"), "settings", open_settings(wm))]
    games = []
    try:
        games_api()
        for g in game_list():
            games.append((tr(g["nombre"]), g["icono"] if g["icono"] in ICONS else "games", play_fn(wm, g)))
    except Exception:
        games = [(tr("Juegos"), "games", launch(wm, GameCenter))]
    games.sort(key=lambda it: it[0].lower())
    third = [(name, icon if icon in ICONS else "app", launch_app(wm, name, ctor)) for name, icon, ctor in LOOK_APPS]
    out = []
    for title, items in ((tr("PyOS"), pyos), (tr("Sistema"), system), (tr("Juegos"), games),
                         (tr("De terceros"), third)):
        if items:
            out.append((title, items))
    return out


def play_fn(wm, g):
    def f():
        play_game(wm, g)
    return f


class AppPanel(Window):
    icon = "apps"
    min_w = 420
    min_h = 300
    CELL_W = 104
    CELL_H = 74

    def __init__(self):
        Window.__init__(self, tr("Todas las apps"), 760, 520)
        self.query = ""
        self.sel = 0
        self.scroll = 0
        self.cats = []
        self.flat = []                    # [(categoría, nombre, icono, acción)] visibles
        self.pos = []                     # (x, y) de cada elemento de flat, en el contenido
        self.heads = []                   # (y, título)
        self.last = (0, -1)               # (instante, índice) del último clic

    def on_resize(self):
        if self.wm is not None and not self.cats:
            self.cats = app_panel_items(self.wm)
        self.layout()

    def layout(self):
        q = self.query.lower()
        self.flat, self.pos, self.heads = [], [], []
        cols = max(1, (self.w - 2 * BORDER - 24) // self.CELL_W)
        y = 44
        for title, items in self.cats:
            shown = [it for it in items if q in it[0].lower()]
            if not shown:
                continue
            self.heads.append((y, title))
            y += FH + 10
            for i, (name, icon, act) in enumerate(shown):
                self.flat.append((title, name, icon, act))
                self.pos.append((12 + (i % cols) * self.CELL_W, y + (i // cols) * self.CELL_H))
            y += ((len(shown) + cols - 1) // cols) * self.CELL_H + 8
        self.sel = max(0, min(self.sel, len(self.flat) - 1))
        self.keep_visible()
        self.redraw()

    def view_h(self):
        return self.h - TITLE_H - BORDER

    def keep_visible(self):
        if not self.pos:
            self.scroll = 0
            return
        y = self.pos[self.sel][1]
        if y - self.scroll < 44 + FH + 10:
            self.scroll = max(0, y - 44 - FH - 10)
        elif y + self.CELL_H - self.scroll > self.view_h() - 8:
            self.scroll = y + self.CELL_H - self.view_h() + 8

    def draw_content(self, g, x, y, w, h):
        d_field(g, x + 12, y + 8, w - 24, 28,
                self.query if self.query else tr("Escribe para buscar · Intro abre"), True,
                len(self.query))
        g.append(("clip_push", x, y + 40, w, h - 40))
        for hy, title in self.heads:
            if 0 <= hy - self.scroll < h:
                g.append(("text", x + 12, y + hy - self.scroll, title, T["muted"], None))
                g.append(("rect", x + 12, y + hy - self.scroll + FH + 2, w - 24, 1, T["line"]))
        for i, (cat, name, icon, act) in enumerate(self.flat):
            cx, cy = self.pos[i]
            cy -= self.scroll
            if cy + self.CELL_H < 40 or cy > h:
                continue
            if i == self.sel:
                g.append(("rect", x + cx, y + cy, self.CELL_W - 8, self.CELL_H - 6, T["sel"]))
                g.append(("frame", x + cx, y + cy, self.CELL_W - 8, self.CELL_H - 6, T["accent"], 2))
            pair = ICONS.get(icon, ICONS["app"])
            g.append(("bitmap", x + cx + (self.CELL_W - 8 - 32) // 2, y + cy + 6, pair[0], pair[1], 2))
            col = T["sel_text"] if i == self.sel else T["text"]
            for j, line in enumerate(icon_label_lines(name, self.CELL_W - 12)[:2]):
                g.append(("text", x + cx + (self.CELL_W - 8 - text_w(line)) // 2, y + cy + 40 + j * FH,
                          line, col, None))
        if not self.flat:
            g.append(("text", x + 12, y + 52, tr("Ninguna aplicación se llama así."), T["muted"], None))
        g.append(("clip_pop",))

    def open_sel(self):
        if 0 <= self.sel < len(self.flat):
            act = self.flat[self.sel][3]
            wm = self.wm
            wm.close(self)
            act()

    def move(self, k):
        if not self.flat:
            return
        if k in ("left", "right"):
            self.sel = max(0, min(len(self.flat) - 1, self.sel + (1 if k == "right" else -1)))
        else:
            x0, y0 = self.pos[self.sel]
            rows = [p[1] for p in self.pos if (p[1] > y0 if k == "down" else p[1] < y0)]
            if rows:
                ty = min(rows) if k == "down" else max(rows)
                cand = [i for i, p in enumerate(self.pos) if p[1] == ty]
                self.sel = min(cand, key=lambda i: abs(self.pos[i][0] - x0))
        self.keep_visible()
        self.redraw()

    def on_key(self, k):
        if k in ("left", "right", "up", "down"):
            self.move(k)
        elif k == "home":
            self.sel = 0
            self.keep_visible()
            self.redraw()
        elif k == "end":
            self.sel = max(0, len(self.flat) - 1)
            self.keep_visible()
            self.redraw()
        elif k == "enter":
            self.open_sel()
        elif k == "esc":
            if self.query:
                self.query = ""
                self.sel = 0
                self.layout()
            elif self.wm is not None:
                self.wm.close(self)
        elif k == "backspace":
            self.query = self.query[:-1]
            self.sel = 0
            self.layout()
        elif printable(k) and len(self.query) < 30:
            self.query += k
            self.sel = 0
            self.layout()

    def on_mouse(self, kind, x, y, b):
        if kind == "wheel":
            self.scroll = max(0, self.scroll + (b if b else 0) * self.CELL_H // 2)
            self.redraw()
            return
        if kind != "down":
            return
        for i, (cx, cy) in enumerate(self.pos):
            cy -= self.scroll
            if cx <= x < cx + self.CELL_W - 8 and cy <= y < cy + self.CELL_H - 6 and y >= 40:
                now = uptime_ms()
                again = self.last[1] == i and now - self.last[0] < 500
                self.sel = i
                self.last = (now, i)
                self.redraw()
                if again or acc("un_clic"):
                    self.open_sel()
                return
