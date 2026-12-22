# /lib/secureui.py — formularios para pedir contraseñas (PyOS 3.0).  include("/lib/secureui.py")
#
# authd los usa dentro de una petición de confianza (secure_begin: el kernel le da el teclado y,
# con LOOK, la pantalla encima del escritorio); login, para iniciar sesión.
#   ui.ask(título, líneas, [(clave, etiqueta, oculta), ...]) -> {clave: texto} o None (Esc)
#   ui.ask(..., acciones=[("f2", etiqueta, valor), ...]) -> además {"_accion": valor} si se
#       pulsa esa tecla (3.1.0: «F2 · Entrar como invitado» en login). Sin acciones, como antes.
#   ui.notice(texto)
# 5.0.0 (aditivo):
#   ui.ask(..., values={clave: texto}) -> campos con un valor inicial; lo primero que se teclea en
#       un campo así lo sustituye (Intro lo acepta tal cual). login: el último usuario.
#   ui.ask(..., reveal=True) -> F3 muestra u oculta los campos ocultos (nunca empiezan visibles).
#   ui.choose(título, líneas, [etiqueta, ...], sel) -> índice elegido, o None (Esc). Flechas
#       arriba/abajo, número (1-9) e Intro.
# Solo teclado: Intro acepta (o pasa al campo siguiente), Tab cambia de campo, Esc cancela.
FIELD_MAX = 64
# 3.0: el kernel pone esta marca en la entrada de quien tiene la consola en modo seguro cuando se
# pulsa Ctrl+Alt+Supr. Ningún otro proceso puede leer ni escribir esa entrada.
SAK_MARK = "\x1b[SAK]"


def _sak_ok():
    return tr("Comprobado con Ctrl+Alt+Supr: esta petición es de PyOS.")


def _sak_hint():
    return tr("¿Dudas? Ctrl+Alt+Supr comprueba que es de PyOS.")


# 3.1.0: teclas de función (las mismas secuencias que manda el kernel: kernel/drivers/ps2kbd.py)
_FKEYS = {"OP": "f1", "OQ": "f2", "OR": "f3", "OS": "f4"}


def _keys_text(data):
    """Bytes de teclado -> lista de teclas: "enter", "tab", "esc", "bs", "f1".."f4", "up",
    "down" (5.0.0) o un carácter. Las demás secuencias se ignoran."""
    out = []
    s = data.decode("utf-8", "replace")
    i = 0
    while i < len(s):
        c = s[i]
        if s.startswith(SAK_MARK, i):                  # Ctrl+Alt+Supr (solo lo pone el kernel)
            out.append("sak")
            i += len(SAK_MARK)
            continue
        if c == "\x1b":
            if s[i + 1:i + 3] in _FKEYS:                # F1-F4 (ESC O P..S)
                out.append(_FKEYS[s[i + 1:i + 3]])
                i += 3
                continue
            if i + 1 < len(s) and s[i + 1] == "[":      # flechas y demás
                j = i + 2
                while j < len(s) and not ("@" <= s[j] <= "~"):
                    j += 1
                if j == i + 2 and j < len(s) and s[j] in "AB":
                    out.append("up" if s[j] == "A" else "down")   # 5.0.0: para choose()
                i = j + 1
                continue
            out.append("esc")
        elif c in "\r\n":
            out.append("enter")
        elif c == "\t":
            out.append("tab")
        elif c in "\x08\x7f":
            out.append("bs")
        elif c == "\x03":
            out.append("esc")
        elif c >= " ":
            out.append(c)
        i += 1
    return out


class TtyUI:
    deadline = None                  # 4.0.0 (A12): también si se crea sin __init__ (pruebas, otros)

    def __init__(self, raw=False):
        """raw=True (login): pone la consola en modo crudo para que no repita lo tecleado. En una
        petición de confianza (authd) ya lo hace el kernel."""
        self.fd = open("/dev/tty", O_RDWR)
        self.raw = raw
        self.deadline = None         # 4.0.0 (A12): uptime_ms() a partir del cual ask() se rinde
        self.hint = not raw          # en las peticiones de authd (login usa raw=True)
        if raw:
            ttyctl("raw", "nosig")

    def close(self):
        if self.raw:
            ttyctl("raw", False)
        close(self.fd)

    def _w(self, s):
        data = s.encode("utf-8")
        off = 0
        while off < len(data):
            off += write(self.fd, data[off:])

    def _drain(self):
        """4.0.0: descarta lo tecleado ANTES de que aparezca la petición. Lo que llega antes de
        verla no va dirigido a ella (p. ej. lo que se tecleaba para la petición anterior)."""
        while True:
            r = poll([self.fd], [], 0)
            if not r[0] or not read(self.fd, 64):
                break

    def ask(self, title, lines, fields, acciones=None, values=None, reveal=False):
        acts = dict((k, v) for k, label, v in (acciones or []))
        values = values or {}
        show = False
        self._drain()
        self._w("\r\n=== %s ===\r\n" % title)
        for l in lines:
            self._w("  %s\r\n" % l)
        for k, label, v in acciones or []:
            self._w("  >> %s <<\r\n" % label)
        if self.hint:
            self._w("  (%s)\r\n" % _sak_hint())
        if reveal and any(sec for _, _, sec in fields):
            self._w("  (%s)\r\n" % tr("F3: ver u ocultar la contraseña"))
        got = {}
        pending = []                 # 4.0.0: teclas leídas tras un Intro (p. ej. «ana⏎clave⏎» de golpe)
        for key, label, secret in fields:
            initial = values.get(key) or ""
            if initial:
                self._w("  %s\r\n" % (tr("Intro: %s") % initial))
            self._w("  %s: " % label)
            text = ""
            done = False
            while not done:
                if not pending:
                    if self.deadline is not None:
                        left = self.deadline - uptime_ms()
                        r = poll([self.fd], [], left) if left > 0 else ([], [])
                        if not r[0]:
                            self._w("\r\n  " + tr("Tiempo agotado.") + "\r\n")
                            return None
                    data = read(self.fd, 64)
                    if not data:
                        return None
                    pending = _keys_text(data)
                while pending:
                    k = pending.pop(0)
                    if k == "sak":
                        self._w("\r\n  [OK] " + _sak_ok() + "\r\n  %s: %s" % (label, ("*" * len(text)) if secret else text))
                        continue
                    if k == "esc":
                        self._w("\r\n  " + tr("Cancelado.") + "\r\n")
                        return None
                    if k in acts:
                        self._w("\r\n")
                        return {"_accion": acts[k]}
                    if k == "f3" and reveal and secret:
                        show = not show
                        self._w("\r\x1b[K  %s: %s" % (label, text if show else "*" * len(text)))
                        continue
                    if len(k) > 1 and k not in ("enter", "tab", "bs"):
                        continue                        # otra tecla de función: nada
                    if k in ("enter", "tab"):
                        if not text and initial:
                            text = initial
                        done = True
                        break
                    if k == "bs":
                        if text:
                            text = text[:-1]
                            self._w("\b \b")
                    elif len(text) < FIELD_MAX:
                        text += k
                        self._w("*" if secret and not show else k)
            self._w("\r\n")
            got[key] = text
        return got

    def choose(self, title, lines, options, sel=0):
        """5.0.0: una opción de una lista, por número. Intro solo: la marcada (sel)."""
        self._drain()
        self._w("\r\n=== %s ===\r\n" % title)
        for l in lines:
            self._w("  %s\r\n" % l)
        for i, o in enumerate(options):
            self._w("  %s%2d. %s\r\n" % ("> " if i == sel else "  ", i + 1, o))
        self._w("  %s " % (tr("Número (Intro: %d):") % (sel + 1)))
        text = ""
        while True:
            data = read(self.fd, 64)
            if not data:
                return None
            for k in _keys_text(data):
                if k == "esc":
                    self._w("\r\n")
                    return None
                if k == "enter":
                    self._w("\r\n")
                    if not text:
                        return sel
                    n = int(text)
                    if 1 <= n <= len(options):
                        return n - 1
                    text = ""
                    self._w("  %s " % (tr("Número (Intro: %d):") % (sel + 1)))
                elif k == "bs" and text:
                    text = text[:-1]
                    self._w("\b \b")
                elif len(k) == 1 and k.isdigit() and len(text) < 2:
                    text += k
                    self._w(k)

    def notice(self, msg):
        self._w("  %s\r\n" % msg)


class GfxUI:
    BG = 0x0B1426          # todo el fondo: la petición tapa el escritorio entero
    PANEL = 0xFFFFFF
    TITLE = 0x123A8C
    deadline = None        # 4.0.0 (A12): también si se crea sin __init__
    INK = 0x000000
    QUIET = 0x404040
    FIELD = 0xF2F2F2
    FOCUS = 0x1E5AD6
    BAD = 0xB00020

    def __init__(self, info, raw=False):
        self.w, self.h = info.get("width", 800), info.get("height", 600)
        fw, fh = info.get("font", (8, 19))
        self.fw, self.fh = fw, fh
        self.msg = ""
        self.raw = raw
        self.sak_ok = False
        self.deadline = None         # 4.0.0 (A12): uptime_ms() a partir del cual ask() se rinde
        if raw:
            ttyctl("raw", "nosig")

    def close(self):
        if self.raw:
            ttyctl("raw", False)

    def _draw(self, title, lines, fields, values, focus, acciones=(), reveal=False, show=False):
        fw, fh = self.fw, self.fh
        foot = tr("Intro: aceptar · Tab: siguiente · Esc: cancelar")
        if reveal and any(sec for _, _, sec in fields):
            foot = foot + " · " + (tr("F3: ocultar") if show else tr("F3: ver contraseña"))
        if not self.raw:
            lines = list(lines) + [_sak_ok() if self.sak_ok else _sak_hint()]
        labels = [label for _, label, _ in fields]
        width = max([len(title) + 4, len(foot) + 4] + [len(l) + 4 for l in lines] +
                    [len(l) + 4 for l in labels] + [len(a[1]) + 8 for a in acciones] +
                    [FIELD_MAX // 2 + 6, 40]) * fw
        width = min(width, self.w - 2 * fw)
        height = (6 + len(lines) + 3 * len(fields) + 2 * len(acciones)) * fh   # + una barra por acción
        x0 = (self.w - width) // 2
        y0 = max(0, (self.h - height) // 2)
        cols = width // fw - 4
        cmds = [("rect", 0, 0, self.w, self.h, self.BG),
                ("rect", x0, y0, width, height, self.PANEL),
                ("frame", x0, y0, width, height, self.FOCUS, 3),
                ("rect", x0, y0, width, 2 * fh, self.TITLE),
                ("text", x0 + 2 * fw, y0 + fh // 2, title[:cols], 0xFFFFFF, self.TITLE)]
        y = y0 + 3 * fh
        for l in lines:
            cmds.append(("text", x0 + 2 * fw, y, l[:cols], self.INK, self.PANEL))
            y += fh
        y += fh // 2
        for i, (key, label, secret) in enumerate(fields):
            cmds.append(("text", x0 + 2 * fw, y, label[:cols], self.INK, self.PANEL))
            y += fh
            v = values[i]
            shown = ("*" * len(v)) if secret and not show else v
            shown = shown[-(cols - 2):]
            cmds.append(("rect", x0 + 2 * fw, y, width - 4 * fw, fh + fh // 2, self.FIELD))
            cmds.append(("frame", x0 + 2 * fw, y, width - 4 * fw, fh + fh // 2,
                         self.FOCUS if i == focus else self.QUIET, 2 if i == focus else 1))
            cmds.append(("text", x0 + 3 * fw, y + fh // 4, shown + ("_" if i == focus else ""),
                         self.INK, self.FIELD))
            y += fh + fh // 2 + fh // 2
        for k, label, v in acciones:                    # 3.1.0: barra destacada con su tecla
            cmds.append(("rect", x0 + 2 * fw, y, width - 4 * fw, fh + fh // 2, self.FOCUS))
            cmds.append(("text", x0 + 3 * fw, y + fh // 4, label[:cols - 2], 0xFFFFFF, self.FOCUS))
            y += fh + fh // 2 + fh // 2
        if self.msg:
            cmds.append(("text", x0 + 2 * fw, y, self.msg[:cols], self.BAD, self.PANEL))
        y += fh
        cmds.append(("text", x0 + 2 * fw, y, foot[:cols], self.QUIET, self.PANEL))
        gfx_draw(cmds)

    def ask(self, title, lines, fields, acciones=None, values=None, reveal=False):
        acciones = acciones or []
        acts = dict((k, v) for k, label, v in acciones)
        init = values or {}
        values = [init.get(f[0]) or "" for f in fields]
        fresh = [bool(v) for v in values]        # 5.0.0: lo primero que se teclea lo sustituye
        show = False
        focus = 0
        while True:
            if self.deadline is not None and uptime_ms() >= self.deadline:
                self.msg = ""
                return None
            self._draw(title, lines, fields, values, focus, acciones, reveal, show)
            ev = gfx_poll(500)
            for k in _keys_text(ev.get("keys") or b""):
                if k == "sak":
                    self.sak_ok = True
                    continue
                if k == "esc":
                    self.msg = ""
                    return None
                if k in acts:
                    self.msg = ""
                    return {"_accion": acts[k]}
                if k == "f3" and reveal:
                    show = not show
                    continue
                if len(k) > 1 and k not in ("tab", "enter", "bs"):
                    continue                            # otra tecla de función: nada
                if k in ("tab", "enter"):
                    fresh[focus] = False
                if k == "tab":
                    focus = (focus + 1) % len(fields)
                elif k == "enter":
                    if focus == len(fields) - 1:
                        self.msg = ""
                        return dict((fields[i][0], values[i]) for i in range(len(fields)))
                    focus += 1
                elif k == "bs":
                    values[focus] = "" if fresh[focus] else values[focus][:-1]
                    fresh[focus] = False
                elif fresh[focus]:
                    values[focus], fresh[focus] = k, False
                elif len(values[focus]) < FIELD_MAX:
                    values[focus] += k

    def choose(self, title, lines, options, sel=0):
        """5.0.0: una opción de una lista con flechas, número (1-9) e Intro."""
        fw, fh = self.fw, self.fh
        foot = tr("Flechas: elegir · Intro: aceptar · Esc: cancelar")
        sel = max(0, min(sel, len(options) - 1))
        while True:
            width = max([len(title) + 4, len(foot) + 4] + [len(l) + 4 for l in lines] +
                        [len(o) + 10 for o in options] + [40]) * fw
            width = min(width, self.w - 2 * fw)
            height = (5 + len(lines) + len(options)) * fh
            x0 = (self.w - width) // 2
            y0 = max(0, (self.h - height) // 2)
            cols = width // fw - 4
            cmds = [("rect", 0, 0, self.w, self.h, self.BG),
                    ("rect", x0, y0, width, height, self.PANEL),
                    ("frame", x0, y0, width, height, self.FOCUS, 3),
                    ("rect", x0, y0, width, 2 * fh, self.TITLE),
                    ("text", x0 + 2 * fw, y0 + fh // 2, title[:cols], 0xFFFFFF, self.TITLE)]
            y = y0 + 3 * fh
            for l in lines:
                cmds.append(("text", x0 + 2 * fw, y, l[:cols], self.INK, self.PANEL))
                y += fh
            for i, o in enumerate(options):
                label = ("%2d. %s" % (i + 1, o))[:cols - 2]
                if i == sel:
                    cmds.append(("rect", x0 + 2 * fw, y, width - 4 * fw, fh, self.FOCUS))
                    cmds.append(("text", x0 + 3 * fw, y, label, 0xFFFFFF, self.FOCUS))
                else:
                    cmds.append(("text", x0 + 3 * fw, y, label, self.INK, self.PANEL))
                y += fh
            y += fh
            cmds.append(("text", x0 + 2 * fw, y, foot[:cols], self.QUIET, self.PANEL))
            gfx_draw(cmds)
            ev = gfx_poll(500)
            for k in _keys_text(ev.get("keys") or b""):
                if k == "esc":
                    return None
                if k == "enter":
                    return sel
                if k == "up":
                    sel = (sel - 1) % len(options)
                elif k == "down":
                    sel = (sel + 1) % len(options)
                elif len(k) == 1 and "1" <= k <= "9" and int(k) <= len(options):
                    sel = int(k) - 1

    def notice(self, msg):
        self.msg = msg
