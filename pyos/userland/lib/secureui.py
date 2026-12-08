# /lib/secureui.py — formularios para pedir contraseñas (PyOS 3.0).  include("/lib/secureui.py")
#
# authd los usa dentro de una petición de confianza (secure_begin: el kernel le da el teclado y,
# con LOOK, la pantalla encima del escritorio); login, para iniciar sesión.
#   ui.ask(título, líneas, [(clave, etiqueta, oculta), ...]) -> {clave: texto} o None (Esc)
#   ui.ask(..., acciones=[("f2", etiqueta, valor), ...]) -> además {"_accion": valor} si se
#       pulsa esa tecla (3.1.0: «F2 · Entrar como invitado» en login). Sin acciones, como antes.
#   ui.notice(texto)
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
    """Bytes de teclado -> lista de teclas: "enter", "tab", "esc", "bs", "f1".."f4" o un
    carácter. Las demás secuencias (flechas...) se ignoran."""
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
            if i + 1 < len(s) and s[i + 1] == "[":      # flechas y demás: se ignoran
                i += 2
                while i < len(s) and not ("@" <= s[i] <= "~"):
                    i += 1
                i += 1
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

    def ask(self, title, lines, fields, acciones=None):
        acts = dict((k, v) for k, label, v in (acciones or []))
        self._drain()
        self._w("\r\n=== %s ===\r\n" % title)
        for l in lines:
            self._w("  %s\r\n" % l)
        for k, label, v in acciones or []:
            self._w("  >> %s <<\r\n" % label)
        if self.hint:
            self._w("  (%s)\r\n" % _sak_hint())
        got = {}
        pending = []                 # 4.0.0: teclas leídas tras un Intro (p. ej. «ana⏎clave⏎» de golpe)
        for key, label, secret in fields:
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
                    if len(k) > 1 and k not in ("enter", "tab", "bs"):
                        continue                        # otra tecla de función: nada
                    if k in ("enter", "tab"):
                        done = True
                        break
                    if k == "bs":
                        if text:
                            text = text[:-1]
                            self._w("\b \b")
                    elif len(text) < FIELD_MAX:
                        text += k
                        self._w("*" if secret else k)
            self._w("\r\n")
            got[key] = text
        return got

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

    def _draw(self, title, lines, fields, values, focus, acciones=()):
        fw, fh = self.fw, self.fh
        foot = tr("Intro: aceptar · Tab: siguiente · Esc: cancelar")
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
            shown = ("*" * len(v)) if secret else v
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

    def ask(self, title, lines, fields, acciones=None):
        acciones = acciones or []
        acts = dict((k, v) for k, label, v in acciones)
        values = ["" for _ in fields]
        focus = 0
        while True:
            if self.deadline is not None and uptime_ms() >= self.deadline:
                self.msg = ""
                return None
            self._draw(title, lines, fields, values, focus, acciones)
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
                if len(k) > 1 and k not in ("tab", "enter", "bs"):
                    continue                            # otra tecla de función: nada
                if k == "tab":
                    focus = (focus + 1) % len(fields)
                elif k == "enter":
                    if focus == len(fields) - 1:
                        self.msg = ""
                        return dict((fields[i][0], values[i]) for i in range(len(fields)))
                    focus += 1
                elif k == "bs":
                    values[focus] = values[focus][:-1]
                elif len(values[focus]) < FIELD_MAX:
                    values[focus] += k

    def notice(self, msg):
        self.msg = msg
