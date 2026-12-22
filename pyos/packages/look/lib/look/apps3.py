# /lib/look/apps3.py — aplicaciones de LOOK de PyOS 2.0 (docs/spec/FASE5.md, G2–G8) y el
# servidor de ventanas de otros procesos (LOOK_API 2, G5).


# ================================================================== Monitor (G2)
class Monitor(Window):
    icon = "procs"
    min_w = 560
    min_h = 320
    ROW = 20

    def __init__(self):
        Window.__init__(self, tr("Monitor"), 760, 520)
        self.prev = None
        self.snap = None
        self.sel = 0
        self.next = 0
        self.body_y = 9999
        self.button_row(8, 8, [(tr("Terminar"), self.term_sel, True), (tr("Actualizar"), self.refresh)],
                        h=28, minw=100)
        self.refresh()

    def refresh(self):
        try:
            self.snap = snapshot(self.prev)
        except OSError:
            return
        self.prev = self.snap
        self.sel = min(self.sel, max(0, len(self.snap["procs"]) - 1))
        self.next = uptime_ms() + 1000
        self.redraw()

    def tick(self, now):
        if now >= self.next and not self.minimized:
            self.refresh()
        return False

    def draw_content(self, g, x, y, w, h):
        if self.snap is None:
            return
        lines = render(self.snap, (w - 24) // FW)
        head = [l for l in lines if not l[:5].strip().isdigit()]
        body = [l for l in lines if l[:5].strip().isdigit()]
        yy = y + 44
        for l in head:
            g.append(("text", x + 10, yy, l, T["text"], None))
            yy += FH + 2
        lx, ly, lw, lh = x + 8, yy + 4, w - 16, y + h - yy - 12
        g.append(("rect", lx, ly, lw, lh, T["field"]))
        g.append(("frame", lx, ly, lw, lh, T["line"], 1))
        n = max(1, (lh - 4) // self.ROW)
        for i, l in enumerate(body[:n]):
            ry = ly + 2 + i * self.ROW
            if i == self.sel:
                g.append(("rect", lx + 2, ry, lw - 4, self.ROW, T["sel"]))
            g.append(("text", lx + 6, ry + 1, clip_text(l, lw - 12),
                      T["sel_text"] if i == self.sel else T["text"], None))
        self.body_y = ly - y

    def on_key(self, k):
        n = len(self.snap["procs"]) if self.snap else 0
        if k == "down":
            self.sel = min(n - 1, self.sel + 1)
        elif k == "up":
            self.sel = max(0, self.sel - 1)
        elif k == "delete":
            self.term_sel()
            return
        else:
            return
        self.redraw()

    def on_mouse(self, kind, x, y, b):
        if kind == "down" and self.snap is not None and y >= self.body_y + 2:
            j = (y - self.body_y - 2) // self.ROW
            if 0 <= j < len(self.snap["procs"]):
                self.sel = j
                self.redraw()

    def term_sel(self):
        if not self.snap or not self.snap["procs"]:
            return
        pid = self.snap["procs"][self.sel]["pid"]
        if pid in (1, getpid()):
            self.wm.message(tr("Monitor"), tr("No se puede terminar %s.") % ("init" if pid == 1 else "LOOK"))
            return
        try:
            kill(pid, SIGTERM)
        except OSError as e:
            self.wm.message(tr("Monitor"), tr("kill %d: %s") % (pid, e))
        self.refresh()


# ================================================================== informe de texto
class TextReport(Window):
    """Salida de una orden del sistema, con desplazamiento y "Guardar"."""
    icon = "info"
    min_w = 480
    min_h = 260

    def __init__(self, title, path, argv, save_name):
        Window.__init__(self, title, 720, 500)
        self.path, self.argv, self.save_name = path, argv, save_name
        self.lines = []
        self.top_i = 0
        self.status = 0
        self.button_row(8, 8, [(tr("Repetir"), self.run, True), (tr("Guardar"), self.save)], h=28, minw=100)
        self.run()

    def run(self):
        st, out = run_capture(self.path, self.argv)
        self.status = st
        self.lines = out.splitlines() or [tr("(sin salida)")]
        self.top_i = 0
        self.redraw()

    def save(self):
        def done(v):
            if v:
                try:
                    write_file(v, "\n".join(self.lines) + "\n")
                    self.wm.toast(tr("Informe guardado en ") + v)
                except OSError as e:
                    self.wm.message(self.title, tr("No se pudo guardar:\n%s") % e)
        self.wm.add(Prompt(tr("Guardar informe"), tr("Fichero:"), self.save_name, done))

    guide = -1

    def draw_content(self, g, x, y, w, h):
        lx, ly, lw, lh = x + 8, y + 44, w - 16, h - 44 - 30
        g.append(("rect", lx, ly, lw, lh, T["field"]))
        g.append(("frame", lx, ly, lw, lh, T["line"], 1))
        rh = line_h()
        sp = letter_space()
        n = max(1, (lh - 8) // rh)
        self.top_i = max(0, min(self.top_i, max(0, len(self.lines) - n)))
        bad = (tr("PROBLEMAS"), tr("MAL"), "PROBLEMAS", "MAL")
        for i, l in enumerate(self.lines[self.top_i:self.top_i + n]):
            yy = ly + 4 + i * rh
            marked = acc("guia") and self.top_i + i == self.guide
            if marked:
                g.append(("rect", lx + 2, yy - (rh - FH) // 2 - 1, lw - 16, rh + 2, T["sel"]))
            col = T["sel_text"] if marked else (T["danger"] if any(b in l for b in bad) else T["text"])
            d_read(g, lx + 6, yy, clip_sp(l, lw - 24, sp), col, sp)
        d_scrollbar(g, lx + lw - 12, ly + 2, lh - 4, len(self.lines), n, self.top_i)
        g.append(("text", x + 8, y + h - 24, tr("estado %s") % status_text(self.status), T["muted"], None))

    def visible(self):
        cx, cy, cw, ch = self.content()
        return max(1, (ch - 44 - 30 - 8) // line_h())

    def on_mouse(self, kind, x, y, b):
        if kind == "wheel":
            self.top_i = max(0, self.top_i + 3 * b)
            self.redraw()
        elif kind == "down" and acc("guia") and y >= 48:
            self.guide = self.top_i + (y - 48) // line_h()
            self.redraw()

    def on_key(self, k):
        if acc("guia") and k in ("down", "up"):
            self.guide = max(0, min(len(self.lines) - 1, self.guide + (1 if k == "down" else -1)))
            n = self.visible()
            if self.guide < self.top_i:
                self.top_i = self.guide
            elif self.guide >= self.top_i + n:
                self.top_i = self.guide - n + 1
            self.redraw()
            return
        d = {"down": 1, "up": -1, "pgdn": 15, "pgup": -15}.get(k)
        if d:
            self.top_i = max(0, self.top_i + d)
            self.redraw()


class Diagnostics(TextReport):
    def __init__(self):
        TextReport.__init__(self, tr("Diagnóstico"), "/bin/diag.py", ["diag"], home_dir() + "/diagnostico.txt")


class Security(TextReport):
    """3.0: PySecurity en LOOK (estado, alertas y sucesos de seguridad de la cuenta)."""
    icon = "info"

    def __init__(self):
        TextReport.__init__(self, tr("Seguridad"), "/bin/pysecurity.py", ["pysecurity"],
                            home_dir() + "/seguridad.txt")
        self.button_row(self.right_of_buttons(6), 8, [(tr("Sucesos"), self.events),
                                                      (tr("Cuentas"), self.accounts)], h=28, minw=90)

    def events(self):
        self.wm.add(TextReport(tr("Sucesos de seguridad"), "/bin/pysecurity.py", ["pysecurity", "sucesos", "100"],
                               home_dir() + "/sucesos.txt"))

    def accounts(self):
        self.wm.add(TextReport(tr("Cuentas"), "/bin/usuarios.py", ["usuarios"], home_dir() + "/cuentas.txt"))


# ================================================================== Actualizaciones (UC en LOOK)
class Updates(TextReport):
    icon = "settings"

    def __init__(self):
        TextReport.__init__(self, tr("Actualizaciones"), "/bin/uc.py", ["uc", "estado"], home_dir() + "/uc.txt")
        self.button_row(self.right_of_buttons(6), 8, [(tr("Importar"), self.import_pkg),
                                                      (tr("Volver"), self.rollback),
                                                      (tr("Historial"), self.history)], h=28, minw=90)

    def import_pkg(self):
        def done(v):
            if v:
                st, out = run_capture("/bin/elevar.py", ["elevar", "-c", "update.stage,fs.admin", "uc", "importar", v])
                self.wm.message(tr("Actualizaciones"), out.strip() or status_text(st))
                self.run()
        self.wm.add(Prompt(tr("Importar actualización"), tr("Paquete .ucb:"), home_dir() + "/", done))

    def rollback(self):
        st, out = run_capture("/bin/elevar.py", ["elevar", "-c", "update.stage", "uc", "volver"])
        self.wm.message(tr("Actualizaciones"), out.strip())
        self.run()

    def history(self):
        self.wm.add(TextReport(tr("Historial de UC"), "/bin/uc.py", ["uc", "historial"], home_dir() + "/uc-historial.txt"))


# ================================================================== Aviso de actualización
class AsyncRun:
    """Un programa en segundo plano: LOOK sigue respondiendo mientras dura (tick lo vigila)."""

    def __init__(self, path, argv):
        self.out = []
        self.status = None
        r, w = pipe()
        try:
            self.pid = spawn(path, argv, {1: w, 2: w}, "/")
        except OSError as e:
            close(r)
            close(w)
            self.pid, self.fd, self.status = None, None, 127
            self.out.append(str(e))
            return
        close(w)
        self.fd = r
        set_nonblock(r)

    def poll(self):
        """True cuando ha terminado."""
        if self.fd is not None:
            while True:
                try:
                    d = read(self.fd, 4096)
                except OSError:
                    break                       # nada nuevo por ahora
                if not d:
                    close(self.fd)
                    self.fd = None
                    break
                self.out.append(d.decode("utf-8", "replace"))
        if self.pid is not None and self.status is None and self.fd is None:
            got, st = waitpid(self.pid, True)
            if got == self.pid:
                self.status = st
        return self.status is not None

    def text(self):
        return "".join(self.out)


class UpdateNotice(Window):
    """Aviso grande y claro de que hay una versión nueva: qué es, qué pasa al instalarla y
    botones para instalar, dejarlo para luego o ver qué trae. Se maneja también con el
    teclado (Tab, Intro, Esc) y no se cierra solo."""
    icon = "update"
    resizable = False
    log = ""                                    # salida de la instalación (Detalles)

    def __init__(self, data):
        Window.__init__(self, tr("Actualización disponible"), 600, 330)
        self.data = data if type(data) is dict else {}
        self.state = "aviso"                    # aviso | instalando | lista | error
        self.job = None
        self.detail = ""
        self.build()

    def lines(self):
        d = self.data
        ver, cur = d.get("version", "?"), d.get("actual") or ""
        out = []
        if self.state == "aviso":
            out.append(tr("Versión nueva: %s") % ver + ((" " + tr("(ahora tienes la %s)") % cur) if cur else ""))
            kinds = (d.get("tipo") or "").split("+")     # 3.0: varios a la vez ("P+S")
            for k, text in (("S", tr("Trae arreglos de seguridad: conviene instalarla pronto.")),
                            ("P", tr("Trae arreglos de fallos.")),
                            ("U", tr("Trae funciones nuevas o cambios en cómo funciona."))):
                if k in kinds:
                    out.append(text)
            if d.get("estado") == "descargada":
                out.append(tr("Ya está descargada."))
            elif d.get("estado") == "confirmar":
                out.append(tr("Es un cambio grande: tú decides cuándo instalarla."))
            out.append(tr("Tu versión de ahora se guarda. Si la nueva no arranca bien, PyOS vuelve "
                          "sola a la de ahora."))
        elif self.state == "instalando":
            out.append(tr("Instalando la versión %s...") % ver)
            out.append(tr("Puedes seguir usando el ordenador mientras tanto."))
        elif self.state == "lista":
            out.append(tr("La versión %s está lista.") % ver)
            out.append(tr("Se empieza a usar cuando reinicias el ordenador."))
            out.append(tr("Guarda tu trabajo antes de reiniciar."))
        else:
            out.append(tr("No se ha podido instalar la versión %s.") % ver)
            out.append(tr("Tu sistema sigue igual que antes: no se ha cambiado nada."))
            if self.detail:
                out.append(self.detail)
        return [l for l in out if l]

    def heading(self):
        return {"aviso": tr("Hay una versión nueva de PyOS"), "instalando": tr("Instalando"),
                "lista": tr("Lista para usar"), "error": tr("No se ha podido instalar")}[self.state]

    def build(self):
        self.buttons = []
        y = self.h - TITLE_H - 48
        if self.state == "aviso":
            items = [(tr("Instalar"), self.install, True), (tr("Más tarde"), self.close),
                     (tr("Qué trae"), self.whats_new)]
        elif self.state == "instalando":
            items = [(tr("Esperar en segundo plano"), self.close)]
        elif self.state == "lista":
            items = [(tr("Reiniciar ahora"), self.reboot_now, True), (tr("Más tarde"), self.close)]
        else:
            items = [(tr("Cerrar"), self.close, True), (tr("Ver detalles"), self.details)]
        self.button_row(16, y, items, h=32)
        self.btn_focus = 0                      # Intro pulsa el primero (el recomendado)
        self.redraw()

    def draw_content(self, g, x, y, w, h):
        g.append(("bitmap", x + 18, y + 20, ICONS["update"][0], ICONS["update"][1], 3))
        tx = x + 86
        tw = w - 86 - 16
        head = self.heading()
        g.append(("text", tx, y + 22, clip_text(head, tw), T["accent"], None))
        g.append(("text", tx + 1, y + 22, clip_text(head, tw), T["accent"], None))   # negrita
        yy = y + 22 + FH + 12
        lh = line_h()
        for l in self.lines():
            for part in wrap_text(l, tw * FW // (FW + letter_space())):
                if yy + lh > y + h - 56:
                    break
                d_read(g, tx, yy, part, T["text"])
                yy += lh
            yy += 6

    def on_key(self, k):
        if k == "esc" and self.state != "instalando":
            self.close()

    def tick(self, now):
        if self.job is not None and self.job.poll():
            out = self.job.text().strip().splitlines()
            st = self.job.status
            self.job = None
            if st == 0:
                self.state = "lista"
            else:
                self.state = "error"
                self.detail = out[-1] if out else status_text(st)
                self.log = "\n".join(out)
            self.build()

    def install(self):
        self.state = "instalando"
        self.job = AsyncRun("/bin/elevar.py", ["elevar", "-c", "update.stage,fs.admin", "uc", "instalar"])
        self.build()

    def reboot_now(self):
        power(self.wm, "reboot")()

    def whats_new(self):
        tag = self.data.get("tag") or ("v" + self.data.get("version", ""))
        path = "/var/lib/uc/cache/%s/changelog" % tag
        if exists(path):
            self.wm.add(TextReport(tr("Qué trae PyOS %s") % self.data.get("version", "?"),
                                   "/bin/cat.py", ["cat", path], home_dir() + "/novedades.txt"))
        else:
            self.wm.add(TextReport(tr("Qué trae PyOS %s") % self.data.get("version", "?"),
                                   "/bin/uc.py", ["uc", "buscar"], home_dir() + "/novedades.txt"))

    def details(self):
        # 5.0.0: getattr no existe en la PVM (el botón «Detalles» se caía con NameError)
        self.wm.message(tr("Detalles"), self.log or self.detail or "-")


def show_update(wm, data):
    """Abre (o trae delante) el aviso de actualización."""
    for w in wm.all_wins():
        if isinstance(w, UpdateNotice):
            if w.state == "aviso":
                w.data = data
                w.build()
            if w in wm.wins:
                wm.focus(w)
            return
    wm.add(UpdateNotice(data))


# ================================================================== Avisos (G6)
class NotifyPanel(Window):
    icon = "info"
    min_w = 420
    min_h = 220

    def __init__(self, lines=None):
        Window.__init__(self, tr("Avisos"), 600, 420)
        self.sel = 0
        self.on_resize()

    def on_resize(self):
        self.buttons = []
        items = [(tr("Limpiar"), self.clear), (tr("Silenciar este tipo"), self.toggle_silence)]
        if silenced_sources():
            items.append((tr("Quitar silencios (%d)") % len(silenced_sources()), self.unsilence))
        if self.wm is not None and self.wm.update_data is not None:
            items.insert(0, (tr("Ver la actualización"), self.open_update, True))
        self.button_row(8, 8, items, h=28)

    def notes(self):
        return list(reversed(self.wm.notes)) if self.wm is not None else []

    def toggle_silence(self):
        """5.0.0 (función 11): los avisos de esta fuente (una app, las actualizaciones, los
        servicios) dejan de saltar; siguen apuntándose aquí."""
        notes = self.notes()
        if not notes:
            return
        src = note_source(notes[min(self.sel, len(notes) - 1)][0])
        cur = silenced_sources()
        cur = [x for x in cur if x != src] if src in cur else cur + [src]
        SETTINGS["avisos_silenciados"] = ",".join(cur)
        save_settings()
        self.on_resize()
        self.redraw()

    def unsilence(self):
        SETTINGS.pop("avisos_silenciados", None)
        save_settings()
        self.on_resize()
        self.redraw()

    def on_key(self, k):
        n = len(self.notes())
        if k in ("down", "up") and n:
            self.sel = max(0, min(n - 1, self.sel + (1 if k == "down" else -1)))
            self.redraw()

    def on_mouse(self, kind, x, y, b):
        if kind == "down" and y >= 48:
            i = (y - 48) // (line_h() * 2 + 6)
            if 0 <= i < len(self.notes()):
                self.sel = i
                self.redraw()

    def open_update(self):
        if self.wm.update_data is not None:
            show_update(self.wm, self.wm.update_data)

    def clear(self):
        if self.wm is not None:
            self.wm.notes = []
            self.wm.unread = 0
            self.wm.damage(self.wm.taskbar_rect())
            self.redraw()

    def kind(self, topic):
        """El tema del aviso, en palabras."""
        if topic.startswith("uc."):
            return tr("Actualizaciones")
        if topic.startswith("sys.service"):
            return tr("Servicios")
        src = note_source(topic)
        if src.startswith("notify.") and src != "notify.user":
            return src[7:]                      # notify --app <app>: el nombre de la app
        return tr("Aviso")

    def draw_content(self, g, x, y, w, h):
        if self.wm is not None and self.wm.unread:
            self.wm.unread = 0                  # el panel abierto: ya están vistos
            self.wm.damage(self.wm.taskbar_rect())
        notes = self.notes()
        silent = silenced_sources()
        lx, ly, lw, lh = x + 8, y + 44, w - 16, h - 52
        g.append(("rect", lx, ly, lw, lh, T["field"]))
        g.append(("frame", lx, ly, lw, lh, T["line"], 1))
        if not notes:
            g.append(("text", lx + 10, ly + 10, tr("Sin avisos"), T["muted"], None))
        rh = line_h()
        n = max(1, (lh - 8) // (rh * 2 + 6))
        for i, (topic, text) in enumerate(notes[:n]):
            yy = ly + 4 + i * (rh * 2 + 6)
            if i == self.sel:
                g.append(("rect", lx + 2, yy - 2, lw - 4, rh * 2 + 4, T["sel"]))
            kind = self.kind(topic)
            if note_source(topic) in silent:
                kind += "  " + tr("(silenciado)")
            g.append(("text", lx + 8, yy, clip_text(kind, lw - 16), T["accent"], None))
            d_read(g, lx + 8, yy + rh, clip_sp(text, lw - 16, letter_space()), T["text"])


# ================================================================== editor con resaltado (G7)
PY_KEYWORDS = set(("False None True and as assert break class continue def del elif else "
                   "except finally for from global if import in is lambda nonlocal not or pass "
                   "raise return try while with yield include").split())


def py_tokens(line):
    """[(texto, tipo)] de una línea: kw, str, com, num o txt (resaltado sencillo)."""
    out, i, n = [], 0, len(line)
    while i < n:
        ch = line[i]
        if ch == "#":
            out.append((line[i:], "com"))
            break
        if ch in "'\"":
            j = i + 1
            while j < n and line[j] != ch:
                j += 2 if line[j] == "\\" else 1
            out.append((line[i:j + 1], "str"))
            i = j + 1
            continue
        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (line[j].isalnum() or line[j] == "_"):
                j += 1
            w = line[i:j]
            out.append((w, "kw" if w in PY_KEYWORDS else "txt"))
            i = j
            continue
        if ch.isdigit():
            j = i
            while j < n and (line[j].isalnum() or line[j] == "."):
                j += 1
            out.append((line[i:j], "num"))
            i = j
            continue
        out.append((ch, "txt"))
        i += 1
    return out


class CodeEditor(Notes):
    COLORS = {"kw": "accent", "com": "muted", "str": 0x2E8B57, "num": 0xB5651D, "txt": "text"}

    def update_title(self):
        Notes.update_title(self)
        self.title = self.title.replace("Notas", "Editor", 1)

    def draw_seg(self, g, x, y, seg, j):
        line = self.lines[j]
        col0, pos = self.left, 0
        end = self.left + len(seg)
        for text, kind in py_tokens(line):
            a, b = pos, pos + len(text)
            pos = b
            if b <= col0 or a >= end:
                continue
            part = text[max(0, col0 - a):len(text) - max(0, b - end)]
            c = self.COLORS[kind]
            g.append(("text", x + (max(a, col0) - col0) * FW, y, part, T[c] if isinstance(c, str) else c, None))


# ================================================================== Explorador (G7)
class Explorer(Files):
    icon = "folder"
    min_w = 760
    min_h = 420
    TREE_W = 190
    PREVIEW_H = 110

    def __init__(self, path=None):
        path = path or home_dir()
        self.tabs = [path]
        self.tab = 0
        self.search = None                 # (texto, [rutas]) en modo búsqueda
        self.tree = []
        self.tab_rects = []
        Files.__init__(self, path)
        self.w, self.h = 920, 600
        self.button_row(self.right_of_buttons(6), 8, [(tr("Pestaña"), self.new_tab),
                                                      (tr("Buscar"), self.ask_search),
                                                      (tr("Propiedades"), self.properties)], h=28, minw=76)

    # ---------------------------------------------------------- modelo
    def load(self):
        self.search = None
        Files.load(self)
        self.tabs[self.tab] = self.path
        self.title = tr("Explorador - ") + self.path
        self.load_tree()

    def load_tree(self):
        parts = [p for p in self.path.split("/") if p]
        chain = ["/"] + ["/" + "/".join(parts[:i + 1]) for i in range(len(parts))]
        tree = [("/", 0)]
        for depth, d in enumerate(chain):
            try:
                subs = sorted(n for n, t in listdir(d) if t == "dir")
            except OSError:
                continue
            nxt = chain[depth + 1] if depth + 1 < len(chain) else None
            for n in subs:
                full = (d.rstrip("/") + "/" + n)
                tree.append((full, depth + 1))
                if full == nxt:
                    break
        self.tree = tree[:300]

    def full(self, name):
        if self.search is not None:
            return name
        return Files.full(self, name)

    def new_tab(self):
        self.tabs.append(self.path)
        self.tab = len(self.tabs) - 1
        self.load()

    def switch_tab(self, i):
        self.tab = i
        self.path = self.tabs[i]
        self.sel = 0
        self.load()

    def close_tab(self):
        if len(self.tabs) > 1:
            del self.tabs[self.tab]
            self.switch_tab(max(0, self.tab - 1))

    def ask_search(self):
        def done(v):
            if v:
                self.do_search(v)
        self.wm.add(Prompt(tr("Buscar"), tr("Nombre (o parte) a buscar en %s:") % self.path, "", done))

    def do_search(self, text):
        found, seen, stack = [], 0, [self.path]
        low = text.lower()
        while stack and seen < 2000 and len(found) < 500:
            d = stack.pop()
            try:
                items = listdir(d)
            except OSError:
                continue
            for n, t in items:
                seen += 1
                p = (d.rstrip("/") + "/" + n)
                if t == "dir" and p not in ("/proc", "/dev"):
                    stack.append(p)
                if low in n.lower():
                    found.append((p, t))
        found.sort()
        self.search = (text, [p for p, t in found])
        self.entries = [(p, t, 0) for p, t in found]
        self.sel = 0
        self.top_i = 0
        self.status = tr("%s para «%s»%s") % (plural(len(found), "%d resultado", "%d resultados"), text,
                                         tr(" (búsqueda acotada)") if seen >= 2000 else "")
        self.title = tr("Explorador - búsqueda: ") + text
        self.redraw()

    def properties(self):
        e = self.current()
        p = self.full(e[0]) if e else self.path
        try:
            st = stat(p)
        except OSError as err:
            self.wm.message(tr("Propiedades"), "%s:\n%s" % (p, err))
            return
        try:
            vol = statfs_path(p)
        except OSError:
            vol = {}
        lines = [tr("Ruta: ") + p, tr("Tipo: ") + ("carpeta" if st.get("type") == "dir" else "fichero")]
        if st.get("type") == "dir":
            n, size = tree_stats(p)
            lines.append(tr("Contiene: %s, %s") % (plural(n, "%d elemento", "%d elementos"), fmt_size(size)))
        else:
            lines.append(tr("Tamaño: %s (%d bytes)") % (fmt_size(st.get("size", 0)), st.get("size", 0)))
        if vol:
            lines.append(tr("Volumen: %s%s") % ({"system": "sistema", "data": "datos"}.get(
                vol.get("volume"), vol.get("volume")), tr(" (solo lectura)") if vol.get("readonly") else ""))
        self.wm.message(tr("Propiedades"), "\n".join(lines))

    def open_sel(self):
        e = self.current()
        if e is None:
            return
        name, typ, size = e
        if self.search is not None and typ == "dir":
            self.path = name
            self.sel = 0
            self.load()
            return
        if typ != "dir" and name.endswith(".py") and not name.startswith(("/bin/", "/sbin/")) \
                and not self.path.startswith(("/bin", "/sbin")):
            self.wm.add(CodeEditor(self.full(name)))
            return
        Files.open_sel(self)

    def preview(self):
        e = self.current()
        if e is None or e[1] == "dir":
            return []
        try:
            data = read_file(self.full(e[0]))[:2048]
        except OSError as err:
            return ["(%s)" % err]
        if b"\x00" in data:
            return [tr("(fichero binario)")]
        return data.decode("utf-8", "replace").splitlines()[:6]

    # ---------------------------------------------------------- geometría
    def list_area(self, x, y, w, h):
        return x + 8 + self.TREE_W + 6, y + 104, w - 16 - self.TREE_W - 6, h - 104 - 30 - self.PREVIEW_H - 6

    def visible(self):
        cx, cy, cw, ch = self.content()
        return max(1, (self.list_area(0, 0, cw, ch)[3] - 4) // self.ROW)

    def row_at(self, x, y):
        cx, cy, cw, ch = self.content()
        lx, ly, lw, lh = self.list_area(0, 0, cw, ch)
        if not (lx <= x < lx + lw and ly <= y < ly + lh):
            return -1
        j = self.top_i + (y - ly - 2) // self.ROW
        return j if 0 <= j < len(self.entries) else -1

    def draw_content(self, g, x, y, w, h):
        tx = x + 8                                            # pestañas
        self.tab_rects = []
        for i, p in enumerate(self.tabs):
            label = clip_text(p.rstrip("/").rsplit("/", 1)[-1] or "/", 120)
            tw = FW * len(label) + 20
            on = i == self.tab
            g.append(("rect", tx, y + 44, tw, 24, T["sel"] if on else T["btn"]))
            g.append(("text", tx + 10, y + 47, label, T["sel_text"] if on else T["text"], None))
            self.tab_rects.append((tx - x, 44, tw, 24))
            tx += tw + 4
        d_field(g, x + 8, y + 72, w - 16, 26, self.search and ("búsqueda: " + self.search[0]) or self.path, False)
        # árbol
        ax, ay, aw, ah = x + 8, y + 104, self.TREE_W, h - 104 - 30
        g.append(("rect", ax, ay, aw, ah, T["field"]))
        g.append(("frame", ax, ay, aw, ah, T["line"], 1))
        nrows = max(1, (ah - 4) // FH)
        for i, (p, depth) in enumerate(self.tree[:nrows]):
            name = p.rsplit("/", 1)[-1] or "/"
            on = p == self.path
            if on:
                g.append(("rect", ax + 2, ay + 2 + i * FH, aw - 4, FH, T["sel"]))
            g.append(("text", ax + 4 + depth * 10, ay + 2 + i * FH, clip_text(name, aw - 8 - depth * 10),
                      T["sel_text"] if on else T["text"], None))
        # lista (reutiliza el dibujo de Archivos desplazado)
        lx, ly, lw, lh = self.list_area(x, y, w, h)
        g.append(("rect", lx, ly, lw, lh, T["field"]))
        g.append(("frame", lx, ly, lw, lh, T["line"], 1))
        n = self.visible()
        if self.sel < self.top_i:
            self.top_i = self.sel
        if self.sel >= self.top_i + n:
            self.top_i = self.sel - n + 1
        for i in range(n):
            j = self.top_i + i
            if j >= len(self.entries):
                break
            name, typ, size = self.entries[j]
            ry = ly + 2 + i * self.ROW
            if j == self.sel:
                g.append(("rect", lx + 2, ry, lw - 16, self.ROW, T["sel"]))
            ic = ICONS["folder" if typ == "dir" else "file"]
            g.append(("bitmap", lx + 6, ry + 3, ic[0], ic[1], 1))
            g.append(("text", lx + 28, ry + 2, clip_text(name, lw - 120),
                      T["sel_text"] if j == self.sel else T["text"], None))
            if typ != "dir" and self.search is None:
                s = fmt_size(size)
                g.append(("text", lx + lw - 30 - FW * len(s), ry + 2, s, T["muted"], None))
        d_scrollbar(g, lx + lw - 12, ly + 2, lh - 4, len(self.entries), n, self.top_i)
        # vista previa
        py_ = ly + lh + 6
        g.append(("rect", lx, py_, lw, self.PREVIEW_H, T["win"]))
        g.append(("frame", lx, py_, lw, self.PREVIEW_H, T["line"], 1))
        for i, l in enumerate(self.preview()):
            g.append(("text", lx + 6, py_ + 4 + i * FH, clip_text(l, lw - 12), T["muted"], None))
        info = self.status or plural(len(self.entries), "%d elemento", "%d elementos")
        g.append(("text", x + 8, y + h - 24, clip_text(info + tr("   (%d pestañas)") % len(self.tabs), w - 16),
                  T["muted"], None))

    def on_mouse(self, kind, x, y, b):
        if kind == "down" and 44 <= y < 68:
            for i, r in enumerate(self.tab_rects):
                if rin(r, x, y):
                    self.switch_tab(i)
                    return
            return
        if kind == "down" and 72 <= y < 98:
            self.ask_go()
            return
        cx, cy, cw, ch = self.content()
        if kind in ("down", "double") and 8 <= x < 8 + self.TREE_W and y >= 104:
            i = (y - 106) // FH
            if 0 <= i < len(self.tree):
                self.path = self.tree[i][0]
                self.sel = 0
                self.load()
            return
        if kind in ("down", "double", "right") and y < 104:
            return
        Files.on_mouse(self, kind, x, y, b)

    def on_key(self, k):
        if k == "ctrl-t":
            self.new_tab()
        elif k == "ctrl-w":
            self.close_tab()
        elif k == "ctrl-f":
            self.ask_search()
        else:
            Files.on_key(self, k)
            return
        self.redraw()


def statfs_path(p):
    return _check(syscall(26, p))


# ================================================================== Lanzador y búsqueda (G8)
def kind_label(kind):
    """Lo que es cada resultado de Buscar y lanzar, en el idioma del usuario."""
    return {"app": tr("Aplicación"), "orden": tr("Orden"), "fichero": tr("Archivo")}.get(kind, kind)


class Launcher(Window):
    icon = "apps"
    resizable = False
    MAX = 12

    def __init__(self):
        Window.__init__(self, tr("Buscar y lanzar"), 560, 380)
        self.query = ""
        self.results = []
        self.sel = 0
        self.items = None

    def on_resize(self):
        if self.items is None and self.wm is not None:
            self.items = [it for it in start_menu_items(self.wm) if it is not None]
            self.search()

    def search(self):
        q = self.query.lower()
        res = []
        for name, icon, act in (self.items or []) + system_apps(self.wm):
            if not q or q in name.lower():
                res.append((name, "app", act))
        if q:                                   # 4.0: secciones del Control Center
            for title, words in CC_INDEX:
                if q in title.lower() or q in words.lower():
                    res.append(("Control Center › " + title, "app", open_control_center(self.wm, title)))
        if q:
            for d in ("/bin", "/usr/local/bin"):
                try:
                    for n, t in listdir(d):
                        if n.endswith(".py") and q in n.lower():
                            res.append((n[:-3], "orden", self._cmd(n[:-3])))
                except OSError:
                    pass
            n_seen = 0
            for root in (home_dir(), "/etc"):
                stack = [root]
                while stack and n_seen < 600:
                    d = stack.pop()
                    try:
                        items = listdir(d)
                    except OSError:
                        continue
                    for n, t in items:
                        n_seen += 1
                        p = d.rstrip("/") + "/" + n
                        if t == "dir":
                            stack.append(p)
                        elif q in n.lower():
                            res.append((p, "fichero", self._file(p)))
        self.results = res[:200]
        self.sel = 0
        self.redraw()

    def _cmd(self, name):
        def f():
            self.wm.add(Terminal([name]))
        return f

    def _file(self, p):
        def f():
            self.wm.add(CodeEditor(p) if p.endswith(".py") else Notes(p))
        return f

    def draw_content(self, g, x, y, w, h):
        d_field(g, x + 8, y + 10, w - 16, 28, self.query, True, len(self.query))
        for i, (name, kind, act) in enumerate(self.results[:self.MAX]):
            yy = y + 48 + i * (FH + 6)
            if i == self.sel:
                g.append(("rect", x + 8, yy - 2, w - 16, FH + 4, T["sel"]))
            col = T["sel_text"] if i == self.sel else T["text"]
            g.append(("text", x + 14, yy, clip_text(name, w - 140), col, None))
            g.append(("text", x + w - 100, yy, clip_text(kind_label(kind), 92), T["muted"], None))
        if not self.results:
            g.append(("text", x + 14, y + 52, tr("Nada encontrado"), T["muted"], None))

    def on_key(self, k):
        if k == "enter":
            if self.results:
                act = self.results[self.sel][2]
                self.close()
                act()
            return
        if k == "esc":
            self.close()
            return
        if k == "down":
            self.sel = min(len(self.results[:self.MAX]) - 1, self.sel + 1)
            self.redraw()
            return
        if k == "up":
            self.sel = max(0, self.sel - 1)
            self.redraw()
            return
        if k == "backspace":
            self.query = self.query[:-1]
        elif printable(k):
            self.query += k
        else:
            return
        self.search()

    def on_mouse(self, kind, x, y, b):
        if kind in ("down", "double") and y >= 46:
            i = (y - 46) // (FH + 6)
            if 0 <= i < len(self.results[:self.MAX]):
                self.sel = i
                if kind == "double":
                    self.on_key("enter")
                else:
                    self.redraw()


# ================================================================== ventanas de otros procesos (G5)
REMOTE_OPS = ("rect", "frame", "text", "vgrad")
REMOTE_MAX_CMDS = 2000


def clean_cmds(cmds, w, h):
    """Valida las órdenes de dibujo de un cliente (coordenadas locales al contenido)."""
    if type(cmds) is not list or len(cmds) > REMOTE_MAX_CMDS:
        return None
    out = []
    for c in cmds:
        if type(c) not in (list, tuple) or not c or c[0] not in REMOTE_OPS:
            return None
        op = c[0]
        try:
            if op == "rect" and len(c) == 6:
                out.append(("rect", int(c[1]), int(c[2]), int(c[3]), int(c[4]), int(c[5]) & 0xFFFFFF))
            elif op == "frame" and len(c) == 7:
                out.append(("frame", int(c[1]), int(c[2]), int(c[3]), int(c[4]), int(c[5]) & 0xFFFFFF,
                            max(1, min(8, int(c[6])))))
            elif op == "text" and len(c) in (5, 6):
                bg = c[5] if len(c) == 6 else None
                out.append(("text", int(c[1]), int(c[2]), str(c[3])[:256], int(c[4]) & 0xFFFFFF,
                            None if bg is None else int(bg) & 0xFFFFFF))
            elif op == "vgrad" and len(c) == 7:
                out.append(("vgrad", int(c[1]), int(c[2]), int(c[3]), int(c[4]),
                            int(c[5]) & 0xFFFFFF, int(c[6]) & 0xFFFFFF))
            else:
                return None
        except (TypeError, ValueError):
            return None
    return out


class RemoteWindow(Window):
    """Ventana de otro proceso (LOOK_API 2): LOOK la dibuja con lo que manda el cliente y le
    reenvía los eventos. Un cliente que no responde no bloquea a LOOK."""
    kind = "remote"

    def __init__(self, server, conn, wid, title, w, h, pid):
        Window.__init__(self, clip_text(str(title), 300) or tr("Aplicación"), w, h)
        self.server, self.conn, self.wid, self.pid = server, conn, wid, pid
        self.cmds = []
        self.dead = False
        self.icon = "app"

    def draw_content(self, g, x, y, w, h):
        for c in self.cmds:
            if c[0] == "frame":
                g.append(("frame", x + c[1], y + c[2], c[3], c[4], c[5], c[6]))
            elif c[0] == "text":
                g.append(("text", x + c[1], y + c[2], c[3], c[4], c[5]))
            else:
                g.append((c[0], x + c[1], y + c[2]) + tuple(c[3:]))

    def send(self, msg):
        msg["id"] = self.wid
        self.server.send(self.conn, msg)

    def on_key(self, k):
        self.send({"op": "key", "key": k})

    def on_mouse(self, kind, x, y, b):
        self.send({"op": "mouse", "kind": kind, "x": x, "y": y, "b": b})

    def on_resize(self):
        cx, cy, cw, ch = self.content()
        self.send({"op": "resize", "w": cw, "h": ch})

    def on_close(self):
        if not self.dead:
            self.send({"op": "close"})
        self.server.forget(self)
        return True


class DesktopServer:
    """Canal reservado "desktop" (capacidad de fichero de /bin/look.py)."""
    MAX_CONNS = 16
    MAX_WINS = 32

    def __init__(self, wm):
        self.wm = wm
        self.conns = {}                       # fd -> pid
        self.wins = {}                        # (fd, wid) -> RemoteWindow
        self.next_id = 1
        self.error = None
        try:
            self.lst = chan_listen("desktop")
            set_nonblock(self.lst)
        except OSError as e:
            self.lst = None
            self.error = str(e)

    def active(self):
        return bool(self.conns)

    def send(self, fd, msg):
        try:
            chan_send(fd, msg)
        except OSError:
            pass                               # cola llena o cliente que se fue

    def forget(self, win):
        self.wins.pop((win.conn, win.wid), None)

    def drop(self, fd):
        for key in [k for k in self.wins if k[0] == fd]:
            w = self.wins.pop(key)
            w.dead = True
            if w in self.wm.all_wins():
                self.wm.close_any(w)
        self.conns.pop(fd, None)
        try:
            close(fd)
        except OSError:
            pass

    def poll(self):
        if self.lst is None:
            return False
        busy = False
        while len(self.conns) < self.MAX_CONNS:
            try:
                fd, pid = chan_accept(self.lst)
            except OSError:
                break
            set_nonblock(fd)
            self.conns[fd] = pid
            busy = True
        for fd in list(self.conns):
            n = 0
            while n < 32:
                try:
                    msg = chan_recv(fd)
                except EOFError:
                    self.drop(fd)
                    break
                except OSError:
                    break
                n += 1
                busy = True
                self.handle(fd, msg)
        return busy

    def handle(self, fd, msg):
        if type(msg) is not dict:
            return
        op = msg.get("op")
        if op == "open":
            if len(self.wins) >= self.MAX_WINS:
                self.send(fd, {"op": "error", "error": tr("demasiadas ventanas")})
                return
            w = max(160, min(1600, int(msg.get("w", 400)) if type(msg.get("w")) is int else 400))
            h = max(100, min(1200, int(msg.get("h", 300)) if type(msg.get("h")) is int else 300))
            wid = self.next_id
            self.next_id += 1
            win = RemoteWindow(self, fd, wid, msg.get("title", ""), w + 2 * BORDER,
                               h + TITLE_H + BORDER, self.conns.get(fd))
            self.wins[(fd, wid)] = win
            self.send(fd, {"op": "opened", "id": wid, "w": w, "h": h})   # antes que ningún evento
            self.wm.add(win)
            return
        win = self.wins.get((fd, msg.get("id")))
        if win is None:
            return
        if op == "draw":
            cx, cy, cw, ch = win.content()
            cmds = clean_cmds(msg.get("cmds"), cw, ch)
            if cmds is None:
                self.send(fd, {"op": "error", "id": win.wid, "error": tr("órdenes de dibujo no válidas")})
                return
            win.cmds = cmds
            win.redraw()
        elif op == "title" and type(msg.get("title")) is str:
            win.title = clip_text(msg["title"], 300)
            win.redraw()
            self.wm.damage(self.wm.taskbar_rect())
        elif op == "close":
            win.dead = True
            self.wm.close_any(win)


# ================================================================== registro de las apps 2.0
# Secciones del CC para el buscador global (Alt+L) sin cargar cc.py: (título, palabras).
CC_INDEX = ((tr("Panel"), tr("estado resumen cpu memoria disco servicios sistema kcfs actualizaciones red")),
            # 5.0.0 (D5-3): las pestañas de Ajustes son secciones del CC
            (tr("Apariencia"), tr("ajustes tema colores fondo escritorio galería ventanas mover espacios")),
            (tr("Iconos"), tr("ajustes iconos escritorio dibujo cambiar icon")),
            (tr("Perfiles"), tr("ajustes perfiles guardar cambiar conjunto configuración profile")),
            (tr("Idioma"), tr("ajustes language idioma traducción lengua")),
            (tr("Accesibilidad"), tr("ajustes accesibilidad zoom tamaño puntero contraste daltonismo lectura fácil espaciado movimiento avisos concentración teclas fijas doble clic")),
            (tr("Teclado"), tr("ajustes teclado distribución keyboard layout")),
            (tr("Atajos de teclado"), tr("ajustes atajos teclado shortcuts teclas combinaciones alt super")),
            (tr("Reloj"), tr("ajustes reloj hora zona horaria")),
            (tr("Servicios"), tr("ajustes servicios svc iniciar detener arranque")),
            (tr("Actualizaciones"), tr("update center uc buscar descargar instalar volver historial versión")),
            (tr("Seguridad"), tr("security pysecurity cuentas usuarios grupos elevaciones auditoría sucesos políticas capacidades integridad")),
            (tr("Red y cortafuegos"), tr("network red ip dns gateway cortafuegos firewall reglas puertos diagnóstico")),
            (tr("Almacenamiento"), tr("storage disco volumen espacio cuotas cifrado inodos caché fsck")),
            (tr("Desarrollo y paquetes"), tr("developer sdk paquetes pkg claves editor firmar instalar historial repositorios")),
            (tr("Monitor"), tr("monitor procesos cpu memoria historial gráfica rendimiento matar")),
            (tr("Registros y diagnóstico"), tr("logs dmesg kernel errores avisos diagnóstico kcfs oops guardar")),
            (tr("Sistema"), tr("ajustes sistema información memoria disco red pantalla cpu linux")))


def control_center_class():
    try:
        return ControlCenter                        # noqa: F821 (lo define cc.py)
    except NameError:
        include("/lib/look/cc.py")
        return ControlCenter                        # noqa: F821


def open_app_panel(wm):
    """5.0.0 (función 5): el panel con todas las apps; panel.py se compila la primera vez."""
    def f():
        try:
            cls = AppPanel                          # noqa: F821 (lo define panel.py)
        except NameError:
            include("/lib/look/panel.py")
            cls = AppPanel                          # noqa: F821
        w = wm.find(cls)
        if w is None:
            wm.add(cls())
        else:
            wm.focus(w)
    return f


def open_settings(wm, tab=0):
    """5.0.0 (D5-3): «Ajustes» abre el Control Center en la pestaña de Ajustes que toque."""
    def f():
        t0 = uptime_ms()
        cls = control_center_class()
        w = wm.find(cls)
        if w is None:
            w = cls()
            w.t_open = t0
            w.goto_settings(tab)
            wm.add(w)
        else:
            wm.focus(w)
            w.goto_settings(tab)
    return f


def open_control_center(wm, section=None):
    """4.0: el Control Center se compila la primera vez que se abre (no alarga el arranque).
    section: título de la sección con la que abrir (desde el buscador)."""
    def f():
        t0 = uptime_ms()                            # la apertura se mide desde aquí
        cls = control_center_class()
        w = wm.find(cls)
        if w is None:
            w = cls()
            w.t_open = t0
            wm.add(w)
        else:
            wm.focus(w)
        if section is not None:
            w.goto(section)
    return f


def system_apps(wm):
    return [
        (tr("Control Center"), "settings", open_control_center(wm)),
        (tr("Explorador"), "folder", launch(wm, Explorer)),
        (tr("Monitor"), "procs", launch(wm, Monitor)),
        (tr("Diagnóstico"), "info", launch(wm, Diagnostics)),
        (tr("Actualizaciones"), "settings", launch(wm, Updates)),
        (tr("Avisos"), "info", lambda: wm.show_notes()),
        (tr("Buscar  (Alt+L)"), "apps", lambda: wm.open_launcher()),
        (tr("Seguridad"), "info", launch(wm, Security)),
    ]


def system_menu_items(wm):
    """Una sola entrada en el menú PyOS (cabe en 800x600): abre el submenú del sistema."""
    def sub():
        items = system_apps(wm)
        wm.popup(items, 100, wm.H - TASK_H - len(items) * 26)
    return [(tr("Sistema..."), "settings", sub)]


RESTORABLE = {"Terminal": Terminal, "Files": Files, "Explorer": Explorer, "Notes": Notes,
              "Monitor": Monitor, "Procs": Procs, "Calculator": Calculator, "Diagnostics": Diagnostics,
              "Updates": Updates, "Settings": Settings, "Security": Security}
