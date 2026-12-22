# /lib/look/cc.py — PyOS Control Center (4.0.0, fase 4). Lo carga LOOK la primera vez que se
# abre (include diferido: no alarga el arranque del escritorio).
#
# Secciones: Panel (estado del sistema), Actualizaciones (Update Manager) y Registros y
# diagnóstico. Cada indicador sale de una fuente real que se nombra en su sección: /proc,
# statfs, svcd (canal svc), ucd (contrato v1, canal uc), klog_read. Si una fuente no responde,
# la tarjeta lo dice («?» y el motivo): nunca se inventa un valor.
#
# Teclado: / busca (filtra secciones y, en Registros, las líneas); ↑/↓ cambian de sección;
# → o Intro entran en la sección; ← o Esc vuelven a la lista; Tab recorre los botones.
# Las acciones que cambian el sistema (instalar, volver a la versión anterior) piden
# confirmación y pasan por elevar (pantalla de confianza de authd): el CC no tiene privilegios.
include("/lib/look/kit.py")
include("/lib/log.py")
include("/lib/fwrules.py")

CC_NAV_W = 200
CC_REFRESH_MS = 2000


def cc_read(path):
    try:
        return read_file(path).decode("utf-8", "replace")
    except OSError:
        return None


def cc_kcfs():
    """{"oops_irq", "oops_syscall", "panico"} de /proc/kcfs (None si no está)."""
    text = cc_read("/proc/kcfs")
    if text is None:
        return None
    out = {}
    for line in text.splitlines():
        k, sep, v = line.partition(": ")
        if sep and k in ("oops_irq", "oops_syscall", "panico"):
            out[k] = v.strip()
    return out


class CCSection:
    title = ""
    icon = "app"
    keywords = ""

    def __init__(self, cc):
        self.cc = cc

    def matches(self, q):
        q = q.lower()
        return not q or q in self.title.lower() or q in self.keywords.lower()

    def enter(self):
        pass

    def tick(self, now):
        return False

    def draw(self, g, x, y, w, h):
        pass

    def on_key(self, k):
        return False

    def on_mouse(self, kind, x, y, b):
        pass

    def button(self, x, y, label, action, primary=False):
        """Botón en coordenadas del cuerpo de la sección."""
        w = max(96, text_w(label) + 24)
        return self.cc.add_button(CC_NAV_W + 12 + x, 8 + y, w, 28, label, action, primary), w


class CCJob:
    """Una orden en segundo plano con su estado de carga y de error."""

    def __init__(self, title, path, argv):
        self.title = title
        self.run = AsyncRun(path, argv)
        self.argv = argv

    def done(self):
        return self.run.poll()

    def lines(self):
        return self.run.text().splitlines()


# ================================================================== Ajustes (5.0.0, D5-3)
class CCSettings(CCSection):
    """Una pestaña de los antiguos Ajustes como sección del Control Center. Todas comparten un
    SettingsPane (apps.py), que dibuja el cuerpo y pone sus botones en el CC."""
    KEYWORDS = (tr("tema colores fondo escritorio galería ventanas mover espacios"),
                tr("language idioma traducción lengua"),
                tr("accesibilidad zoom tamaño puntero contraste daltonismo lectura fácil espaciado "
                   "movimiento avisos concentración teclas fijas doble clic"),
                tr("teclado distribución keyboard layout"),
                tr("servicios svc iniciar detener arranque"),
                tr("sistema información memoria disco red pantalla cpu linux"),
                tr("reloj hora zona horaria"))

    def __init__(self, cc, tab):
        CCSection.__init__(self, cc)
        self.tab = tab
        self.title = cc.pane.tabs()[tab]
        self.icon = SETTINGS_TAB_ICONS[tab]                 # noqa: F821 (apps.py)
        self.keywords = self.KEYWORDS[tab] + " " + tr("ajustes settings")

    def enter(self):
        self.cc.pane.set_tab(self.tab)

    def draw(self, g, x, y, w, h):
        self.cc.pane.sync_host()                           # el CC puede haberse añadido al WM después
        self.cc.pane.draw_body(g, x - CC_NAV_W - 12, y, w + CC_NAV_W + 24, h + 8)

    def on_key(self, k):
        self.cc.pane.sync_host()
        return self.cc.pane.on_key(k)

    def on_mouse(self, kind, x, y, b):
        self.cc.pane.sync_host()
        self.cc.pane.on_mouse(kind, x + CC_NAV_W + 12, y, b)


# ================================================================== Perfiles (5.0.0, función 13)
def profile_dir():
    return home_dir() + "/.pyos/perfiles"


def profile_ok(name):
    return 0 < len(name) <= 24 and all(c.isalnum() or c in " _-" for c in name) and \
        not name.startswith((".", " "))


class CCProfiles(CCSection):
    """Conjuntos de ajustes de LOOK de esta cuenta (lo de ~/.look.conf: tema, fondo, accesibilidad
    de LOOK, atajos, iconos...) guardados con nombre en ~/.pyos/perfiles/<nombre>.conf. El idioma
    y lo de /etc/pyos.conf (lectura fácil, teclado) son del sistema: no entran."""
    icon = "app"

    def __init__(self, cc):
        CCSection.__init__(self, cc)
        self.title = tr("Perfiles")
        self.keywords = tr("ajustes perfiles guardar cambiar conjunto configuración profile")
        self.names, self.sel, self.msg = [], 0, ""

    def load(self):
        try:
            self.names = sorted(n[:-5] for n, t in listdir(profile_dir()) if n.endswith(".conf"))
        except OSError:
            self.names = []
        self.sel = max(0, min(self.sel, len(self.names) - 1))

    def enter(self):
        self.load()
        x = 0
        for label, fn in ((tr("Guardar los ajustes actuales..."), self.save),
                          (tr("Aplicar"), self.apply), (tr("Borrar"), self.delete)):
            b, w = self.button(x, 92, label, fn, x == 0)
            b.enabled = x == 0 or bool(self.names)
            x += w + 8

    def draw(self, g, x, y, w, h):
        yy = y + 8
        for line in wrap_text(tr("Un perfil guarda tus ajustes de LOOK (tema, fondo, tamaño, colores, "
                                 "atajos, iconos...) para volver a ellos de una vez. El idioma y la "
                                 "lectura fácil son del sistema y no cambian."), w):
            g.append(("text", x, yy, line, T["muted"], None))
            yy += FH
        if not self.names:
            k_state(g, x, y + 136, w, 60, "vacio", tr("Aún no hay perfiles: guarda el primero."))
        else:
            k_list(g, x, y + 136, w, h - 176, [n for n in self.names], self.sel, 0,
                   self.cc.zone == "body")
        if self.msg:
            g.append(("text", x, y + h - 26, clip_text(self.msg, w), T["accent"], None))

    def on_key(self, k):
        if k in ("down", "up") and self.names:
            self.sel = (self.sel + (1 if k == "down" else -1)) % len(self.names)
            self.cc.redraw()
            return True
        return False

    def on_mouse(self, kind, x, y, b):
        if kind == "down" and y >= 140 and self.names:
            i = (y - 140) // line_h()
            if 0 <= i < len(self.names):
                self.sel = i
                self.cc.redraw()

    def save(self):
        def done(name):
            name = (name or "").strip()
            if not profile_ok(name):
                self.msg = tr("Nombre no válido: letras, números, espacios, «-» o «_» (máximo 24).")
            else:
                try:
                    for d in (home_dir() + "/.pyos", profile_dir()):
                        if not exists(d):
                            mkdir(d)
                    write_file(profile_dir() + "/" + name + ".conf",
                               "".join("%s=%s\n" % (k, SETTINGS[k]) for k in sorted(SETTINGS)))
                    self.msg = tr("Perfil «%s» guardado.") % name
                except OSError as e:
                    self.msg = tr("No se pudo guardar: %s") % e
            self.cc.select(self.cc.sel)
        self.cc.wm.add(Prompt(tr("Guardar perfil"), tr("Nombre del perfil:"), "", done))

    def apply(self):
        if not self.names:
            return
        name = self.names[self.sel]

        def go():
            try:
                text = read_file(profile_dir() + "/" + name + ".conf").decode("utf-8")
            except (OSError, UnicodeDecodeError) as e:
                self.msg = tr("No se pudo leer: %s") % e
                self.cc.redraw()
                return
            SETTINGS.clear()
            SETTINGS.update({"theme": "azul", "tz": "0"})
            for line in text.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    SETTINGS[k.strip()] = v.strip()
            apply_theme(SETTINGS.get("theme", "azul"))
            save_settings()
            wm = self.cc.wm
            err = wm.apply_display()                      # tamaño, puntero, iconos y fondo
            self.msg = (tr("Perfil «%s» aplicado.") % name) if err is None else \
                (tr("Perfil aplicado, salvo el tamaño: %s") % err)
            wm.damage_all()
            self.cc.select(self.cc.sel)
        k_confirm(self.cc.wm, tr("Aplicar perfil"),
                  tr("Tus ajustes de LOOK de ahora se sustituyen por los de «%s». Si quieres poder "
                     "volver a ellos, guárdalos antes como perfil.") % name, go)

    def delete(self):
        if not self.names:
            return
        name = self.names[self.sel]

        def go():
            try:
                unlink(profile_dir() + "/" + name + ".conf")
                self.msg = tr("Perfil «%s» borrado.") % name
            except OSError as e:
                self.msg = tr("No se pudo borrar: %s") % e
            self.cc.select(self.cc.sel)
        k_confirm(self.cc.wm, tr("Borrar perfil"), tr("¿Borrar el perfil «%s»?") % name, go)


# ================================================================== Iconos (5.0.0, función 14)
class CCIcons(CCSection):
    """El icono de cada entrada del escritorio (~/.look.conf: icono.<de fábrica>=<elegido>)."""
    icon = "image"

    def __init__(self, cc):
        CCSection.__init__(self, cc)
        self.title = tr("Iconos")
        self.keywords = tr("ajustes iconos escritorio dibujo cambiar icon")
        self.items, self.sel, self.msg = [], 0, ""
        self.names = sorted(ICONS)

    def enter(self):
        try:
            self.items = [(label, icon) for label, icon, fn in desktop_icons_raw(self.cc.wm)]   # noqa: F821
        except Exception:
            self.items = []
        self.sel = max(0, min(self.sel, len(self.items) - 1))
        x = 0
        for label, fn in ((tr("Icono anterior"), self.step(-1)), (tr("Icono siguiente"), self.step(1)),
                          (tr("El de fábrica"), self.reset)):
            b, w = self.button(x, 40, label, fn)
            x += w + 8

    def chosen(self, key):
        return icon_for(key)                              # noqa: F821 (apps.py)

    def set_icon(self, key, value):
        if value == key:
            SETTINGS.pop("icono." + key, None)
        else:
            SETTINGS["icono." + key] = value
        save_settings()
        wm = self.cc.wm
        wm.icons = desktop_icons(wm)                       # noqa: F821
        wm.damage_all()
        self.cc.redraw()

    def step(self, d):
        def f():
            if not self.items:
                return
            label, key = self.items[self.sel]
            cur = self.chosen(key)
            i = self.names.index(cur) if cur in self.names else 0
            self.set_icon(key, self.names[(i + d) % len(self.names)])
        return f

    def reset(self):
        if self.items:
            self.set_icon(self.items[self.sel][1], self.items[self.sel][1])

    def draw(self, g, x, y, w, h):
        g.append(("text", x, y + 8, clip_text(tr("Elige una entrada (↑↓) y su icono (→ o un clic)."), w), T["muted"], None))
        rh = max(26, line_h() + 6)
        top = y + 84
        for i, (label, key) in enumerate(self.items):
            ry = top + i * rh
            if ry + rh > y + h - 120:
                break
            if i == self.sel:
                g.append(("rect", x, ry, min(w, 360), rh - 2, T["sel"]))
            pair = ICONS.get(self.chosen(key), ICONS["app"])
            g.append(("bitmap", x + 6, ry + (rh - 16) // 2, pair[0], pair[1], 1))
            col = T["sel_text"] if i == self.sel else T["text"]
            g.append(("text", x + 32, ry + (rh - FH) // 2, clip_text(label, 200), col, None))
            if self.chosen(key) != key:
                g.append(("text", x + 240, ry + (rh - FH) // 2, tr("(cambiado)"), T["muted"], None))
        # todos los iconos disponibles, el elegido marcado; un clic lo pone
        gy = y + h - 110
        g.append(("text", x, gy, tr("Iconos disponibles (clic para elegir):"), T["muted"], None))
        cur = self.chosen(self.items[self.sel][1]) if self.items else None
        for j, n in enumerate(self.names):
            cx, cy = x + (j % 16) * 36, gy + FH + 6 + (j // 16) * 36
            if n == cur:
                g.append(("frame", cx - 2, cy - 2, 36, 36, T["accent"], 2))
            pair = ICONS[n]
            g.append(("bitmap", cx, cy, pair[0], pair[1], 2))

    def on_key(self, k):
        if k in ("down", "up") and self.items:
            self.sel = (self.sel + (1 if k == "down" else -1)) % len(self.items)
            self.cc.redraw()
            return True
        if k == "right":
            self.step(1)()
            return True
        return False

    def on_mouse(self, kind, x, y, b):
        if kind != "down" or not self.items:
            return
        h = self.cc.h - TITLE_H - BORDER - 8
        rh = max(26, line_h() + 6)
        gy = h - 110 + FH + 6
        if y >= gy:
            j = (y - gy) // 36 * 16 + x // 36
            if 0 <= x < 16 * 36 and 0 <= j < len(self.names):
                self.set_icon(self.items[self.sel][1], self.names[j])
            return
        i = (y - 84) // rh
        if 0 <= i < len(self.items) and y >= 84:
            self.sel = i
            self.cc.redraw()


# ================================================================== Atajos (5.0.0, función 6)
SHORTCUT_NAMES = (("menu", tr("Abrir el menú PyOS")), ("apps", tr("Todas las apps")),
                  ("buscar", tr("Buscar")), ("ventanas", tr("Cambiar de ventana")),
                  ("cerrar", tr("Cerrar la ventana")), ("terminal", tr("Nueva terminal")),
                  ("control", tr("Control Center")), ("avisos", tr("Avisos")))
RESERVED_KEYS = ("alt-1", "alt-2", "alt-3", "alt-4", "alt-tab", "super-left", "super-right",
                 "super-up", "super-down")


def key_label(k):
    """"alt-l" -> "Alt+L", "super" -> "Super", "f4" -> "F4"."""
    parts = k.split("-")
    out = []
    for p in parts:
        out.append({"alt": "Alt", "ctrl": "Ctrl", "shift": tr("Mayús"), "super": "Super",
                    "tab": "Tab", "left": "←", "right": "→", "up": "↑", "down": "↓"}.get(p, p.upper()))
    return "+".join(out)


def shortcut_ok(k):
    """Las teclas que LOOK atiende como atajo (shortcut_map) y que no son de otra cosa."""
    if k in RESERVED_KEYS:
        return False
    if k == "super":
        return True
    if k.startswith("alt-") and len(k) == 5 and (k[4].isalpha() or k[4].isdigit()):
        return True
    return len(k) in (2, 3) and k[0] == "f" and k[1:].isdigit() and 1 <= int(k[1:]) <= 12


class CCShortcuts(CCSection):
    """Ver y cambiar los atajos de LOOK (~/.look.conf: atajo.<acción>=<teclas>)."""
    icon = "terminal"

    def __init__(self, cc):
        CCSection.__init__(self, cc)
        self.title = tr("Atajos de teclado")
        self.keywords = tr("ajustes atajos teclado shortcuts teclas combinaciones alt super")
        self.sel, self.msg, self.waiting = 0, "", False

    def current(self, action):
        for a, default in SHORTCUTS:
            if a == action:
                return SETTINGS.get("atajo." + a, default)
        return ""

    def enter(self):
        self.waiting = False
        self.cc.capture_keys = False
        x = 0
        for label, fn in ((tr("Cambiar..."), self.change), (tr("El de fábrica"), self.reset)):
            b, w = self.button(x, 40, label, fn, x == 0)
            x += w + 8

    def draw(self, g, x, y, w, h):
        g.append(("text", x, y + 8, clip_text(tr("Elige una acción (↑↓) y pulsa «Cambiar...»: la "
                                                 "siguiente tecla queda como atajo."), w), T["muted"], None))
        rh = max(26, line_h() + 6)
        top = y + 84
        for i, (a, label) in enumerate(SHORTCUT_NAMES):
            ry = top + i * rh
            if i == self.sel:
                g.append(("rect", x, ry, w, rh - 2, T["sel"]))
            col = T["sel_text"] if i == self.sel else T["text"]
            g.append(("text", x + 8, ry + (rh - FH) // 2, clip_text(label, w // 2 - 16), col, None))
            keys = ", ".join(key_label(k) for k in self.current(a).replace(" ", "").split(",") if k)
            if self.waiting and i == self.sel:
                keys = tr("Pulsa la tecla nueva (Esc: dejarlo)")
            g.append(("text", x + w // 2, ry + (rh - FH) // 2, clip_text(keys or "-", w // 2 - 8), col, None))
        yy = top + len(SHORTCUT_NAMES) * rh + 12
        for line in wrap_text(tr("Fijos: Super+flechas encaja la ventana (mitades y cuartos) · "
                                 "Alt+1-4, escritorios · Ctrl+Alt+Supr, pantalla segura."), w):
            g.append(("text", x, yy, line, T["muted"], None))
            yy += FH
        if self.msg:
            g.append(("text", x, y + h - 26, clip_text(self.msg, w), T["accent"], None))

    def change(self):
        self.waiting = True
        self.cc.capture_keys = True
        self.msg = ""
        self.cc.redraw()

    def reset(self):
        a = SHORTCUT_NAMES[self.sel][0]
        SETTINGS.pop("atajo." + a, None)
        save_settings()
        self.msg = tr("«%s» vuelve a su atajo de fábrica.") % SHORTCUT_NAMES[self.sel][1]
        self.cc.redraw()

    def on_key(self, k):
        if self.waiting:
            self.waiting = False
            self.cc.capture_keys = False
            if k == "esc":
                self.msg = ""
            elif not shortcut_ok(k):
                self.msg = tr("%s no puede ser un atajo (usa Alt+letra o número, F1…F12 o Super).") % key_label(k)
            else:
                a = SHORTCUT_NAMES[self.sel][0]
                other = shortcut_map().get(k)
                if other is not None and other != a:
                    names = dict(SHORTCUT_NAMES)
                    self.msg = tr("%s ya es el atajo de «%s».") % (key_label(k), names.get(other, other))
                else:
                    SETTINGS["atajo." + a] = k
                    save_settings()
                    self.msg = tr("Atajo de «%s»: %s") % (SHORTCUT_NAMES[self.sel][1], key_label(k))
            self.cc.redraw()
            return True
        if k in ("down", "up"):
            self.sel = (self.sel + (1 if k == "down" else -1)) % len(SHORTCUT_NAMES)
            self.cc.redraw()
            return True
        return False

    def on_mouse(self, kind, x, y, b):
        rh = max(26, line_h() + 6)
        i = (y - 84) // rh
        if kind == "down" and y >= 84 and 0 <= i < len(SHORTCUT_NAMES):
            self.sel = i
            self.cc.redraw()


# ================================================================== Panel
class CCDashboard(CCSection):
    icon = "info"

    def __init__(self, cc):
        CCSection.__init__(self, cc)
        self.title = tr("Panel")
        self.keywords = tr("estado resumen cpu memoria disco servicios sistema kcfs actualizaciones red")
        self.cards = []
        self.prev = None
        self.next = 0

    def enter(self):
        self.button(0, 0, tr("Actualizar"), self.refresh, True)
        self.next = 0

    def tick(self, now):
        if now >= self.next:
            self.refresh()
            return True
        return False

    def refresh(self):
        self.next = uptime_ms() + CC_REFRESH_MS
        cards = []
        measured = self.prev is not None         # el % de CPU necesita dos lecturas
        try:
            snap = snapshot(self.prev)
            self.prev = snap
        except OSError as e:
            snap = None
            cards.append((tr("Procesos"), "?", str(e), "?"))
        ver = (cc_read("/proc/version") or "?").split(" (")[0]
        up = cc_read("/proc/uptime")
        upt = "?"
        if up:
            s = int(up.split()[0].split(".")[0])
            upt = tr("encendido hace %d h %02d min") % (s // 3600, (s // 60) % 60)
        cards.append((tr("Sistema"), ver, upt, "ok" if up else "?"))
        if snap is not None:
            cpu = min(100, sum(p.get("cpu", 0) for p in snap["procs"]))
            if measured:
                cards.append((tr("Procesador"), "%d %%" % cpu, tr("%d procesos") % len(snap["procs"]),
                              "aviso" if cpu >= 90 else "ok"))
            else:
                cards.append((tr("Procesador"), "...", tr("midiendo (hacen falta dos lecturas)"), "?"))
            m = snap["mem"]
            tot, used = m.get("MemTotal", 0), m.get("MemUsed", 0)
            pct = used * 100 // tot if tot else 0
            cards.append((tr("Memoria"), "%d / %d MiB (%d %%)" % (used // 1024, tot // 1024, pct),
                          "/proc/meminfo", "mal" if pct >= 95 else ("aviso" if pct >= 85 else "ok")))
            for v in snap["vols"]:
                if v["path"] == "/":
                    pf = v["free"] * 100 // max(1, v["blocks"])
                    cards.append((tr("Disco (datos)"), tr("%d %% libre") % pf,
                                  tr("%d MiB libres") % (v["free"] * v["bsize"] >> 20),
                                  "mal" if pf < 5 else ("aviso" if pf < 15 else "ok")))
            sv = snap["svcs"]
            if sv is None:
                cards.append((tr("Servicios"), "?", tr("svcd no contesta"), "?"))
            else:
                bad = [s["name"] for s in sv if s["state"] in ("fallido", "reinicio")]
                on = len([s for s in sv if s["state"].startswith("activo")])
                cards.append((tr("Servicios"), tr("%d en marcha") % on,
                              (tr("con problemas: ") + ", ".join(bad)) if bad else tr("ninguno con problemas"),
                              "mal" if bad else "ok"))
        info, err = k_ask("uc", "estado")
        if info is None:
            cards.append((tr("Actualizaciones"), "?", err, "?"))
        else:
            i = info.get("info") or {}
            trial = i.get("trial")
            cards.append((tr("Actualizaciones"), "PyOS %s (%s)" % (i.get("version") or "?", i.get("channel") or "?"),
                          tr("arranque de prueba sin confirmar") if trial else
                          tr("conjunto activo %s") % (i.get("active") or "?"), "aviso" if trial else "ok"))
        kc = cc_kcfs()
        if kc is None:
            cards.append(("KCFS", "?", tr("/proc/kcfs no está"), "?"))
        else:
            n = int(kc.get("oops_irq", "0")) + int(kc.get("oops_syscall", "0"))
            cards.append(("KCFS", tr("%d fallos contenidos (oops)") % n,
                          tr("desde el arranque · ver Registros"), "aviso" if n else "ok"))
        self.cards = cards
        self.cc.redraw()

    def draw(self, g, x, y, w, h):
        cols = 2 if w >= 520 else 1
        cw = (w - 12 * (cols - 1)) // cols
        ch = 3 * FH + 26
        yy = y + 44
        for i, (title, value, sub, state) in enumerate(self.cards):
            cx = x + (i % cols) * (cw + 12)
            cy = yy + (i // cols) * (ch + 10)
            if cy + ch > y + h:
                break
            k_card(g, cx, cy, cw, ch, title, value, sub, state)
        if not self.cards:
            k_state(g, x, yy, w, 80, "cargando", tr("Leyendo el estado del sistema..."))


# ================================================================== Actualizaciones
class CCUpdates(CCSection):
    icon = "settings"

    def __init__(self, cc):
        CCSection.__init__(self, cc)
        self.title = tr("Actualizaciones")
        self.keywords = tr("update center uc buscar descargar instalar volver historial versión")
        self.info = None
        self.error = None
        self.history = []
        self.job = None
        self.result = None
        self.top = 0

    def enter(self):
        x = 0
        for label, fn, prim in ((tr("Buscar"), self.search, True), (tr("Descargar"), self.download, False),
                                (tr("Instalar"), self.install, False),
                                (tr("Volver a la anterior"), self.rollback, False)):
            b, w = self.button(x, 0, label, fn, prim)
            x += w + 6
        self.load()

    def load(self):
        rep, err = k_ask("uc", "estado")
        self.error = err
        if rep is not None:
            self.info = rep.get("info") or {}
            self.history = rep.get("history") or []
        self.cc.redraw()

    def start(self, title, path, argv):
        if self.job is not None:
            self.cc.wm.toast(tr("Ya hay una operación en curso"))
            return
        self.job = CCJob(title, path, argv)
        self.result = None
        self.cc.redraw()

    def search(self):
        self.start(tr("Buscando actualizaciones"), "/bin/uc.py", ["uc", "buscar"])

    def download(self):
        self.start(tr("Descargando"), "/bin/uc.py", ["uc", "descargar"])

    def install(self):
        k_confirm(self.cc.wm, tr("Instalar actualización"),
                  tr("Se instalará la versión descargada y el próximo arranque será de prueba.\n"
                     "Hace falta la contraseña de un administrador."),
                  lambda: self.start(tr("Instalando"), "/bin/elevar.py",
                                     ["elevar", "-c", "update.stage", "uc", "instalar"]))

    def rollback(self):
        k_confirm(self.cc.wm, tr("Volver a la versión anterior"),
                  tr("El próximo arranque usará la otra versión instalada.\n"
                     "Hace falta la contraseña de un administrador."),
                  lambda: self.start(tr("Volviendo a la versión anterior"), "/bin/elevar.py",
                                     ["elevar", "-c", "update.stage", "uc", "volver"]))

    def tick(self, now):
        if self.job is not None and self.job.done():
            self.result = (self.job.title, self.job.run.status, self.job.lines())
            self.job = None
            self.load()
            return True
        return self.job is not None

    def draw(self, g, x, y, w, h):
        yy = y + 44
        if self.error:
            k_state(g, x, yy, w, 60, "error", self.error)
            yy += 70
        elif self.info is not None:
            i = self.info
            rows = [tr("Versión: PyOS %s · canal %s") % (i.get("version") or "?", i.get("channel") or "?"),
                    tr("Conjunto activo: %s · arranque de prueba: %s") % (
                        i.get("active") or "?", tr("sí") if i.get("trial") else tr("no"))]
            tx = i.get("transaction")
            if tx:
                rows.append(tr("Transacción: %s %s (%s)") % (tx.get("version"), tx.get("state"), tx.get("owner")))
            for r in rows:
                g.append(("text", x, yy, clip_text(r, w), T["text"], None))
                yy += FH + 4
        yy += 6
        if self.job is not None:
            tail = self.job.lines()[-4:]
            k_state(g, x, yy, w, 30 + FH * (1 + len(tail)), "cargando",
                    self.job.title + "...\n" + "\n".join(tail))
            yy += 40 + FH * (1 + len(tail))
        elif self.result is not None:
            title, st, lines = self.result
            kind = "vacio" if st == 0 else "error"
            text = "%s: %s\n%s" % (title, status_text(st), "\n".join(lines[-5:]))
            k_state(g, x, yy, w, 30 + FH * 6, kind, text)
            yy += 40 + FH * 6
        g.append(("text", x, yy, tr("Historial (ucd)"), T["muted"], None))
        yy += FH + 4
        rows = list(reversed(self.history)) or [tr("(sin actualizaciones todavía)")]
        k_list(g, x, yy, w, y + h - yy - 6, rows, -1, self.top, False)

    def on_key(self, k):
        d = {"down": 1, "up": -1}.get(k)
        if d:
            self.top = max(0, self.top + d)
            self.cc.redraw()
            return True
        return False


# ================================================================== Registros y diagnóstico
CC_LEVELS = ((tr("todos"), ("debug", "info", "warn", "err")), (tr("avisos"), ("warn", "err")), (tr("errores"), ("err",)))


class CCLogs(CCSection):
    icon = "procs"

    def __init__(self, cc):
        CCSection.__init__(self, cc)
        self.title = tr("Registros y diagnóstico")
        self.keywords = tr("logs dmesg kernel errores avisos diagnóstico kcfs oops guardar")
        self.recs = []
        self.since = 0
        self.lost = 0
        self.level = 0
        self.mode = "klog"           # klog | diag | kcfs
        self.extra = []
        self.job = None
        self.sel = 0
        self.top = 0
        self.next = 0
        self.error = None

    def enter(self):
        x = 0
        for label, fn, prim in ((tr("Nivel: ") + CC_LEVELS[self.level][0], self.cycle_level, False),
                                (tr("Diagnóstico completo"), self.diag, False), ("KCFS", self.kcfs, False),
                                (tr("Guardar"), self.save, False)):
            b, w = self.button(x, 0, label, fn, prim)
            x += w + 6
        self.level_btn = self.cc.buttons[0]
        self.next = 0

    def fetch(self):
        try:
            recs, last, lost = klog_read(self.since, 512)
        except OSError as e:
            self.error = str(e)
            return
        self.error = None
        self.recs.extend(recs)
        if len(self.recs) > 2000:
            del self.recs[:len(self.recs) - 2000]
        self.since = last
        self.lost += lost

    def tick(self, now):
        changed = False
        if now >= self.next:
            self.next = now + 1000
            n = len(self.recs)
            self.fetch()
            changed = len(self.recs) != n
        if self.job is not None and self.job.done():
            self.extra = self.job.lines() + ["", tr("(estado %s)") % status_text(self.job.run.status)]
            self.job = None
            changed = True
        if changed:
            self.cc.redraw()
        return changed

    def rows(self):
        q = self.cc.query.lower()
        if self.mode != "klog":
            return [l for l in self.extra if not q or q in l.lower()]
        levels = CC_LEVELS[self.level][1]
        out = []
        for r in self.recs:
            if r["level"] not in levels:
                continue
            line = "%9.3f %-5s %-8s %s" % (r["t"], r["level"], r["sub"][:8], r["msg"])
            if q and q not in line.lower():
                continue
            out.append((line, T["danger"] if r["level"] == "err" else
                        (0xB45309 if r["level"] == "warn" and not acc("contraste") else T["text"])))
        return out

    def cycle_level(self):
        self.mode = "klog"
        self.level = (self.level + 1) % len(CC_LEVELS)
        self.level_btn.label = tr("Nivel: ") + CC_LEVELS[self.level][0]
        self.sel = self.top = 0
        self.cc.redraw()

    def diag(self):
        if self.job is None:
            self.mode = "diag"
            self.extra = []
            self.job = CCJob(tr("Diagnóstico"), "/bin/diag.py", ["diag"])
            self.sel = self.top = 0
            self.cc.redraw()

    def kcfs(self):
        self.mode = "kcfs"
        self.extra = (cc_read("/proc/kcfs") or tr("/proc/kcfs no está")).splitlines()
        self.sel = self.top = 0
        self.cc.redraw()

    def save(self):
        lines = [r if type(r) is str else r[0] for r in self.rows()]

        def done(v):
            if v:
                try:
                    write_file(v, "\n".join(lines) + "\n")
                    self.cc.wm.toast(tr("Guardado en ") + v)
                except OSError as e:
                    self.cc.wm.message(self.title, tr("No se pudo guardar:\n%s") % e)
        self.cc.wm.add(Prompt(tr("Guardar registro"), tr("Fichero:"), home_dir() + "/registro.txt", done))

    def draw(self, g, x, y, w, h):
        yy = y + 44
        head = {"klog": tr("Registro del kernel (klog_read) · %d líneas") % len(self.recs),
                "diag": tr("Diagnóstico (/bin/diag)"), "kcfs": tr("KCFS (/proc/kcfs)")}[self.mode]
        if self.lost:
            head += tr(" · %d perdidas por el anillo") % self.lost
        g.append(("text", x, yy, clip_text(head, w), T["muted"], None))
        yy += FH + 6
        if self.error:
            k_state(g, x, yy, w, 60, "error", self.error)
            return
        if self.job is not None:
            k_state(g, x, yy, w, 60, "cargando", tr("Ejecutando el diagnóstico..."))
            return
        rows = self.rows()
        if not rows:
            k_state(g, x, yy, w, 60, "vacio", tr("Nada que mostrar con este filtro."))
            return
        self.sel = min(self.sel, len(rows) - 1)
        self.vis = k_list(g, x, yy, w, y + h - yy - 6, rows, self.sel, self.top, self.cc.zone == "body")

    vis = 10

    def on_key(self, k):
        n = len(self.rows())
        d = {"down": 1, "up": -1, "pgdn": 15, "pgup": -15}.get(k)
        if k == "end":
            d = n
        elif k == "home":
            d = -n
        if not d:
            return False
        self.sel = max(0, min(n - 1, self.sel + d))
        if self.sel < self.top:
            self.top = self.sel
        elif self.sel >= self.top + self.vis:
            self.top = self.sel - self.vis + 1
        self.cc.redraw()
        return True

    def on_mouse(self, kind, x, y, b):
        if kind == "wheel":
            self.top = max(0, self.top + 3 * b)
            self.cc.redraw()


# ================================================================== Seguridad (fase 5)
class CCSecurity(CCSection):
    """Security Center: el estado lo calcula /bin/pysecurity (lee el kernel: update_info,
    audit_read); las cuentas, /bin/usuarios (authd); las políticas por aplicación, el fichero
    que aplica el kernel. Todo de solo lectura: cambiar algo se hace con elevar."""
    icon = "info"

    def __init__(self, cc):
        CCSection.__init__(self, cc)
        self.title = tr("Seguridad")
        self.keywords = tr("security pysecurity cuentas usuarios grupos elevaciones auditoría sucesos políticas capacidades integridad")
        self.view = None
        self.lines = []
        self.job = None
        self.sel = self.top = 0
        self.vis = 10

    def enter(self):
        x = 0
        for label, fn, prim in ((tr("Estado"), self.status, True), (tr("Sucesos"), self.events, False),
                                (tr("Cuentas y grupos"), self.accounts, False),
                                (tr("Políticas"), self.policies, False)):
            b, w = self.button(x, 0, label, fn, prim)
            x += w + 6
        if self.view is None:
            self.status()

    def run(self, view, path, argv):
        if self.job is not None:
            return
        self.view, self.lines, self.sel, self.top = view, [], 0, 0
        self.job = CCJob(view, path, argv)
        self.cc.redraw()

    def status(self):
        self.run(tr("Estado de seguridad (pysecurity)"), "/bin/pysecurity.py", ["pysecurity"])

    def events(self):
        self.run(tr("Sucesos de seguridad (pysecurity sucesos)"), "/bin/pysecurity.py", ["pysecurity", "sucesos", "100"])

    def accounts(self):
        self.run(tr("Cuentas y grupos (usuarios)"), "/bin/usuarios.py", ["usuarios"])

    def policies(self):
        self.view = tr("Políticas por aplicación (/etc/pyos/apps.policy)")
        text = cc_read("/etc/pyos/apps.policy")
        self.lines = (text.splitlines() if text is not None else
                      [tr("(no hay políticas: ningún programa tiene un techo de capacidades)")])
        self.lines += ["", tr("Formato: <programa> max=<cap,cap> o max=-   (lo aplica el kernel al ejecutar;"),
                       tr("el fichero tiene que ser de root y nadie más puede escribirlo; /sbin no se limita)")]
        self.sel = self.top = 0
        self.cc.redraw()

    def tick(self, now):
        if self.job is not None and self.job.done():
            self.lines = self.job.lines() + ["", tr("(estado %s)") % status_text(self.job.run.status)]
            self.job = None
            self.cc.redraw()
            return True
        return self.job is not None

    def rows(self):
        q = self.cc.query.lower()
        bad = (tr("MAL"), tr("ALERTA"), "MAL", "ALERTA", tr("denegado"), tr("rechazada"))
        return [(l, T["danger"] if any(b in l for b in bad) else T["text"])
                for l in self.lines if not q or q in l.lower()]

    def draw(self, g, x, y, w, h):
        yy = y + 44
        g.append(("text", x, yy, clip_text(self.view or "", w), T["muted"], None))
        yy += FH + 6
        if self.job is not None:
            k_state(g, x, yy, w, 60, "cargando", tr("Comprobando..."))
            return
        rows = self.rows()
        if not rows:
            k_state(g, x, yy, w, 60, "vacio", tr("Nada que mostrar con este filtro."))
            return
        self.vis = k_list(g, x, yy, w, y + h - yy - 6, rows, self.sel, self.top, self.cc.zone == "body")

    on_key = CCLogs.on_key
    on_mouse = CCLogs.on_mouse


# ================================================================== Red (fase 6)
class CCNetwork(CCSection):
    """Network Manager y cortafuegos: todo lo dice netd (contrato v1, canal net); cambiar
    reglas pasa por `elevar -c net.admin cortafuegos ...` (netd exige net.admin)."""
    icon = "app"

    def __init__(self, cc):
        CCSection.__init__(self, cc)
        self.title = tr("Red y cortafuegos")
        self.keywords = tr("network red ip dns gateway cortafuegos firewall reglas puertos diagnóstico")
        self.state = None
        self.rules = None
        self.error = None
        self.checks = None
        self.job = None
        self.sel = self.top = 0
        self.vis = 10

    def enter(self):
        x = 0
        for label, fn, prim in ((tr("Actualizar"), self.load, True), (tr("Diagnóstico"), self.diag, False),
                                (tr("Añadir regla"), self.add_rule, False), (tr("Borrar regla"), self.del_rule, False)):
            b, w = self.button(x, 0, label, fn, prim)
            x += w + 6
        self.load()

    def load(self):
        st, err = k_ask("net", "estado")
        rl, err2 = k_ask("net", "reglas")
        self.state, self.rules, self.error = st, rl, err or err2
        self.cc.redraw()

    def diag(self):
        self.checks = None
        rep, err = k_ask("net", "diagnostico", None, 5000)
        self.checks = rep["checks"] if rep else [{"check": "netd", "ok": False, "detail": err}]
        self.cc.redraw()

    def elevated(self, words):
        if self.job is None:
            self.job = CCJob(tr("Cortafuegos"), "/bin/elevar.py",
                             ["elevar", "-c", "net.admin", "cortafuegos"] + words)
            self.cc.redraw()

    def add_rule(self):
        def done(v):
            if v and v.split():
                self.elevated(["añadir"] + v.split())
        self.cc.wm.add(Prompt(tr("Añadir regla"), tr("Regla (p. ej. entrada bloquear tcp puerto=22):"),
                              "entrada bloquear tcp puerto=", done))

    def del_rule(self):
        if not self.rules or not self.rules.get("rules"):
            return
        n = self.sel + 1
        if 0 < n <= len(self.rules["rules"]):
            k_confirm(self.cc.wm, tr("Borrar regla"), tr("¿Quitar la regla %d?") % n,
                      lambda: self.elevated(["borrar", str(n)]))

    def tick(self, now):
        if self.job is not None and self.job.done():
            out = self.job.lines()
            self.job = None
            if out:
                self.cc.wm.toast(out[-1])
            self.load()
            return True
        return self.job is not None

    def lines(self):
        if not self.rules:
            return []
        out = []
        for i, r in enumerate(self.rules.get("rules", [])):
            out.append("%3d  %s  (%d)" % (i + 1, fw_describe(r), r.get("hits", 0)))
        return out or [tr("(sin reglas: todo permitido, como en la 3.x)")]

    def draw(self, g, x, y, w, h):
        yy = y + 44
        if self.error:
            k_state(g, x, yy, w, 60, "error", self.error)
            return
        if self.state is None:
            k_state(g, x, yy, w, 60, "cargando", tr("Preguntando a netd..."))
            return
        n = self.state.get("net") or {}
        if not n.get("available", True):
            rows = [tr("Sin tarjeta de red: %s") % n.get("reason", "?")]
        else:
            rows = ["%s %s/%s · %s %s · DNS %s · %s" % (tr("IP"), n.get("ip"), n.get("mask"), tr("puerta"), n.get("gw"),
                                                        n.get("dns"), n.get("method")),
                    tr("Tarjeta: %s · enlace %s · MAC %s") % (n.get("driver", "?"),
                                                               tr("sí") if n.get("link") else tr("no"), n.get("mac", "?"))]
        c = self.state.get("counts") or {}
        rows.append(tr("Cortafuegos: entrada %s, salida %s · bloqueados %d / %d") % (
            self.state.get("default_in"), self.state.get("default_out"), c.get("in_deny", 0), c.get("out_deny", 0)))
        for r in rows:
            g.append(("text", x, yy, clip_text(r, w), T["text"], None))
            yy += FH + 4
        if self.checks is not None:
            for ch in self.checks:
                g.append(("text", x, yy, clip_text("%s %s: %s" % ("OK" if ch["ok"] else "X", ch["check"], ch["detail"]), w),
                          T["text"] if ch["ok"] else T["danger"], None))
                yy += FH + 2
        if self.job is not None:
            k_state(g, x, yy + 4, w, 40, "cargando", tr("Aplicando (pantalla de confianza)..."))
            return
        self.vis = k_list(g, x, yy + 6, w, y + h - yy - 12, self.lines(), self.sel, self.top, self.cc.zone == "body")

    def rows(self):
        return self.lines()

    on_key = CCLogs.on_key


# ================================================================== Almacenamiento (fase 7)
class CCStorage(CCSecurity):
    """Volúmenes, caché, cifrado y cuotas: /bin/almacenamiento (statfs, quota_get, vol_info).
    Poner una cuota pasa por `elevar -c fs.admin almacenamiento cuota <uid> <MiB>`."""
    icon = "folder"

    def __init__(self, cc):
        CCSecurity.__init__(self, cc)
        self.title = tr("Almacenamiento")
        self.keywords = tr("storage disco volumen espacio cuotas cifrado inodos caché fsck")

    def enter(self):
        b, w = self.button(0, 0, tr("Actualizar"), self.status, True)
        self.button(w + 6, 0, tr("Poner cuota"), self.quota)
        if self.view is None:
            self.status()

    def status(self):
        self.run(tr("Almacenamiento (almacenamiento)"), "/bin/almacenamiento.py", ["almacenamiento"])

    def quota(self):
        def done(v):
            w = v.split() if v else []
            if len(w) == 2 and w[0].isdigit() and (w[1].isdigit() or w[1] == "quitar"):
                self.run(tr("Cuota"), "/bin/elevar.py", ["elevar", "-c", "fs.admin", "almacenamiento", "cuota"] + w)
        self.cc.wm.add(Prompt(tr("Poner cuota"), tr("uid y MiB (o «quitar»):"), "1000 ", done))


# ================================================================== Desarrollo (fase 8)
CC_SDK_HELP = [
    "SDK (en tu ordenador, con el código de PyOS):",
    "  python3 -m pyos.tools.sdk nuevo miapp [texto|ventana]   crea el proyecto",
    "  python3 -m pyos.tools.sdk clave mi.editor mi.key        crea TU clave de editor",
    "  python3 -m pyos.tools.sdk firmar3 miapp mi.key          PYOSPKG 3 firmado",
    "PKGINFO: name, version, description, depends, conflicts, caps (las que pedirá), issuer.",
    "Quien instale tu paquete tiene que añadir antes tu clave (Añadir clave).",
]


class CCDeveloper(CCSecurity):
    """Developer Center: paquetes instalados, claves de terceros e historial (/sbin/pkg), y la
    guía del SDK. Instalar o confiar en una clave pasa por elevar (fs.admin)."""
    icon = "apps"

    def __init__(self, cc):
        CCSecurity.__init__(self, cc)
        self.title = tr("Desarrollo y paquetes")
        self.keywords = tr("developer sdk paquetes pkg claves editor firmar instalar historial repositorios")

    def enter(self):
        x = 0
        for label, fn, prim in ((tr("Paquetes"), self.status, True), (tr("Claves"), self.keys, False),
                                (tr("Historial"), self.history, False), ("SDK", self.sdk, False),
                                (tr("Instalar..."), self.install, False), (tr("Añadir clave..."), self.add_key, False)):
            b, w = self.button(x, 0, label, fn, prim)
            x += w + 6
        if self.view is None:
            self.status()

    def status(self):
        self.run(tr("Paquetes instalados (pkg list)"), "/sbin/pkg.py", ["pkg", "list"])

    def keys(self):
        self.run(tr("Claves de terceros (pkg claves)"), "/sbin/pkg.py", ["pkg", "claves"])

    def history(self):
        self.run(tr("Historial de paquetes (pkg historial)"), "/sbin/pkg.py", ["pkg", "historial"])

    def sdk(self):
        self.view = "SDK"
        self.lines = [tr(l) for l in CC_SDK_HELP]
        self.sel = self.top = 0
        self.cc.redraw()

    def install(self):
        def done(v):
            if v and v.strip():
                self.run(tr("Instalando"), "/bin/elevar.py", ["elevar", "-c", "fs.admin", "pkg", "install", v.strip()])
        self.cc.wm.add(Prompt(tr("Instalar paquete"), tr("Paquete (.pkg o nombre):"), home_dir() + "/", done))

    def add_key(self):
        def done(v):
            w = v.split() if v else []
            if len(w) >= 2:
                self.run(tr("Clave de terceros"), "/bin/elevar.py",
                         ["elevar", "-c", "fs.admin", "pkg", "clave", "añadir"] + w)
        self.cc.wm.add(Prompt(tr("Añadir clave de editor"), tr("id pubkey-hex [nombre del editor]:"), "", done))


# ================================================================== Monitor (fase 9)
CC_HIST = 120                    # muestras (una por segundo: dos minutos)


def k_graph(g, x, y, w, h, values, top, color, label):
    """Gráfica de barras de una serie (0..top), la más nueva a la derecha. Lleva su texto: la
    información no depende solo del color."""
    g.append(("rect", x, y, w, h, T["field"]))
    g.append(("frame", x, y, w, h, T["line"], 1))
    n = len(values)
    if n:
        bw = max(1, (w - 4) // CC_HIST)
        x0 = x + w - 2 - n * bw
        for i, v in enumerate(values):
            bh = min(h - 4, (h - 4) * v // max(1, top))
            if bh > 0:
                g.append(("rect", x0 + i * bw, y + h - 2 - bh, bw, bh, color))
    g.append(("text", x + 6, y + 4, label, T["text"], None))


class CCMonitor(CCSection):
    """PyMonitor dentro del CC: CPU y memoria de los dos últimos minutos (/proc, una muestra por
    segundo) y los procesos que más gastan. Terminar un proceso usa kill (el kernel decide: sin
    proc.admin, solo los tuyos)."""
    icon = "procs"

    def __init__(self, cc):
        CCSection.__init__(self, cc)
        self.title = tr("Monitor")
        self.keywords = tr("monitor procesos cpu memoria historial gráfica rendimiento matar")
        self.cpu, self.mem = [], []
        self.prev = None
        self.snap = None
        self.next = 0
        self.sel = self.top = 0
        self.vis = 10

    def enter(self):
        self.button(0, 0, tr("Terminar proceso"), self.term)
        self.next = 0

    def sample(self):
        try:
            s = snapshot(self.prev)
        except OSError:
            return
        if self.prev is not None:
            self.cpu.append(min(100, sum(p.get("cpu", 0) for p in s["procs"])))
            m = s["mem"]
            self.mem.append(m.get("MemUsed", 0) * 100 // max(1, m.get("MemTotal", 1)))
            del self.cpu[:-CC_HIST]
            del self.mem[:-CC_HIST]
        self.prev = self.snap = s

    def tick(self, now):
        # solo se muestrea mientras la sección está a la vista: cerrada no gasta CPU
        if now >= self.next:
            self.next = now + 1000
            self.sample()
            self.cc.redraw()
            return True
        return False

    def procs(self):
        if not self.snap:
            return []
        return sorted(self.snap["procs"], key=lambda p: (-p.get("cpu", 0), p["pid"]))

    def rows(self):
        return ["%5d %3d%% %7d kB  %s" % (p["pid"], p.get("cpu", 0), p.get("rss_kb", 0), p.get("name", "?"))
                for p in self.procs()]

    def term(self):
        ps = self.procs()
        if not ps or self.sel >= len(ps):
            return
        pid = ps[self.sel]["pid"]
        if pid in (1, getpid()):
            self.cc.wm.message(self.title, tr("No se puede terminar %s.") % ("init" if pid == 1 else "LOOK"))
            return

        def go():
            try:
                kill(pid, SIGTERM)
            except OSError as e:
                self.cc.wm.message(self.title, tr("kill %d: %s") % (pid, e))
        k_confirm(self.cc.wm, tr("Terminar proceso"), tr("¿Terminar el proceso %d (%s)?") % (pid, ps[self.sel].get("name", "?")), go)

    def draw(self, g, x, y, w, h):
        yy = y + 44
        gh = 70
        cur_c = self.cpu[-1] if self.cpu else 0
        cur_m = self.mem[-1] if self.mem else 0
        k_graph(g, x, yy, w, gh, self.cpu, 100, T["accent"], tr("CPU: %d %% (2 min)") % cur_c)
        yy += gh + 8
        k_graph(g, x, yy, w, gh, self.mem, 100, 0x15803D if not acc("contraste") else 0xFFFFFF,
                tr("Memoria: %d %% (2 min)") % cur_m)
        yy += gh + 10
        g.append(("text", x, yy, tr("  PID  CPU     RSS    NOMBRE"), T["muted"], None))
        yy += FH + 2
        rows = self.rows()
        if not rows:
            k_state(g, x, yy, w, 50, "cargando", tr("Midiendo..."))
            return
        self.sel = min(self.sel, len(rows) - 1)
        self.vis = k_list(g, x, yy, w, y + h - yy - 6, rows, self.sel, self.top, self.cc.zone == "body")

    on_key = CCLogs.on_key


# ================================================================== la ventana
class ControlCenter(Window):
    icon = "settings"
    capture_keys = False                  # 5.0.0: True = cada tecla va a la sección (Atajos)
    min_w = 720
    min_h = 460

    def __init__(self):
        self.t_open = uptime_ms()
        Window.__init__(self, tr("Control Center"), 900, 600)
        # 5.0.0 (D5-3): las pestañas de Ajustes son secciones del CC (lo de uso diario, arriba)
        self.pane = SettingsPane(0, self)                   # noqa: F821 (apps.py)
        st = [CCSettings(self, i) for i in range(7)]
        self.sections = ([CCDashboard(self), st[0], CCIcons(self), CCProfiles(self)] + st[1:4] +
                         [CCShortcuts(self), st[6], st[4], CCUpdates(self), CCSecurity(self),
                         CCNetwork(self), CCStorage(self), CCDeveloper(self), CCMonitor(self), CCLogs(self),
                         st[5]])
        self.query = ""
        self.searching = False
        self.zone = "nav"
        self.sel = 0
        self.opened_ms = None
        self.select(0)

    def goto_settings(self, tab):
        """Abre la pestaña `tab` (0-6) de los antiguos Ajustes."""
        self.query, self.searching, self.zone = "", False, "nav"
        for i, s in enumerate(self.visible()):
            if isinstance(s, CCSettings) and s.tab == tab:
                self.select(i)
                return

    def on_resize(self):
        self.select(self.sel)

    def goto(self, title):
        """Abre la sección con ese título (buscador global)."""
        self.query, self.searching, self.zone = "", False, "body"
        for i, s in enumerate(self.visible()):
            if s.title == title:
                self.select(i)
                return

    def visible(self):
        return [s for s in self.sections if s.matches(self.query) or
                (self.query and isinstance(s, (CCLogs, CCSecurity)) and not isinstance(s, (CCStorage, CCDeveloper)))]

    def nav_first(self):
        return k_sidebar_first(self.h - TITLE_H - BORDER - 44, len(self.visible()), self.sel)

    def current(self):
        vis = self.visible()
        return vis[min(self.sel, len(vis) - 1)] if vis else None

    def select(self, i):
        vis = self.visible()
        if not vis:
            return
        self.sel = max(0, min(len(vis) - 1, i))
        self.buttons = []
        self.btn_focus = -1
        vis[self.sel].enter()
        self.redraw()

    def tick(self, now):
        s = self.current()
        busy = s.tick(now) if s is not None and not self.minimized else False
        return busy

    def draw_content(self, g, x, y, w, h):
        k_search(g, x + 8, y + 8, CC_NAV_W - 16, 28, self.query, self.searching)
        vis = self.visible()
        k_sidebar(g, x, y + 44, CC_NAV_W, h - 44, [(s.title, s.icon) for s in vis], self.sel,
                  self.zone == "nav" and not self.searching)
        s = self.current()
        bx = x + CC_NAV_W + 12
        if s is None:
            k_state(g, bx, y + 44, w - CC_NAV_W - 24, 60, "vacio", tr("Ninguna sección coincide con la búsqueda."))
        else:
            s.draw(g, bx, y, w - CC_NAV_W - 24, h - 8)
        if self.opened_ms is None:
            self.opened_ms = uptime_ms() - self.t_open
            klog("look: Control Center opened in %d ms" % self.opened_ms)

    def on_key(self, k):
        if self.capture_keys:                               # 5.0.0: Atajos espera una tecla
            s = self.current()
            if s is not None:
                s.on_key(k)
            return
        if self.searching:
            if k == "esc":
                self.searching, self.query = False, ""
            elif k == "enter":
                self.searching = False
                self.zone = "nav"
            elif k == "backspace":
                self.query = self.query[:-1]
            elif printable(k) and len(self.query) < 40:
                self.query += k
            else:
                return
            self.select(0)
            return
        if k == "/":
            self.searching = True
            self.redraw()
            return
        if self.zone == "nav":
            if k in ("down", "up"):
                self.select(self.sel + (1 if k == "down" else -1))
            elif k in ("right", "enter"):
                self.zone = "body"
                self.redraw()
            return
        if k in ("left", "esc"):
            self.zone = "nav"
            self.redraw()
            return
        s = self.current()
        if s is not None:
            s.on_key(k)

    def on_mouse(self, kind, x, y, b):
        if kind == "down" and x < CC_NAV_W:
            if y < 44:
                self.searching = True
                self.redraw()
                return
            i = k_sidebar_hit(44, y, len(self.visible()), self.nav_first())
            if i is not None:
                self.searching = False
                self.zone = "nav"
                self.select(i)
            return
        s = self.current()
        if s is not None and x >= CC_NAV_W:
            if kind == "down":
                self.zone = "body"
            s.on_mouse(kind, x - CC_NAV_W - 12, y, b)
