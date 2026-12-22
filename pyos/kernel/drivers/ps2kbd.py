"""Driver de teclado PS/2 (scancode set 1) con distribuciones es, latam, us, gb, de, fr, it,
pt y br.

Recibe scancodes crudos del controlador i8042 y produce bytes UTF-8 hacia la
TTY. Soporta Mayús, Bloq Mayús, Ctrl, Alt, AltGr, teclas muertas (´ ` ¨ ^) y
la combinación Ctrl+Alt+Supr.
"""
from .devices import CharDevice

# (normal, mayús, altgr) por scancode; None = sin carácter
_COMMON = {
    0x01: ("\x1b", "\x1b", None), 0x0E: ("\x7f", "\x7f", None), 0x0F: ("\t", "\x1b[Z", None),
    0x1C: ("\r", "\r", None), 0x39: (" ", " ", None),
}
_LETTERS = {0x10: "q", 0x11: "w", 0x12: "e", 0x13: "r", 0x14: "t", 0x15: "y", 0x16: "u",
            0x17: "i", 0x18: "o", 0x19: "p", 0x1E: "a", 0x1F: "s", 0x20: "d", 0x21: "f",
            0x22: "g", 0x23: "h", 0x24: "j", 0x25: "k", 0x26: "l", 0x2C: "z", 0x2D: "x",
            0x2E: "c", 0x2F: "v", 0x30: "b", 0x31: "n", 0x32: "m"}

LAYOUTS = {
    "us": {
        0x02: ("1", "!", None), 0x03: ("2", "@", None), 0x04: ("3", "#", None),
        0x05: ("4", "$", None), 0x06: ("5", "%", None), 0x07: ("6", "^", None),
        0x08: ("7", "&", None), 0x09: ("8", "*", None), 0x0A: ("9", "(", None),
        0x0B: ("0", ")", None), 0x0C: ("-", "_", None), 0x0D: ("=", "+", None),
        0x1A: ("[", "{", None), 0x1B: ("]", "}", None), 0x27: (";", ":", None),
        0x28: ("'", '"', None), 0x29: ("`", "~", None), 0x2B: ("\\", "|", None),
        0x33: (",", "<", None), 0x34: (".", ">", None), 0x35: ("/", "?", None),
        0x56: ("\\", "|", None),
    },
    "es": {
        0x02: ("1", "!", "|"), 0x03: ("2", '"', "@"), 0x04: ("3", "·", "#"),
        0x05: ("4", "$", "~"), 0x06: ("5", "%", "€"), 0x07: ("6", "&", "¬"),
        0x08: ("7", "/", None), 0x09: ("8", "(", None), 0x0A: ("9", ")", None),
        0x0B: ("0", "=", None), 0x0C: ("'", "?", "\\"), 0x0D: ("¡", "¿", None),
        0x1A: ("DEAD`", "DEAD^", "["), 0x1B: ("+", "*", "]"), 0x27: ("ñ", "Ñ", None),
        0x28: ("DEAD´", "DEAD¨", "{"), 0x29: ("º", "ª", "\\"), 0x2B: ("ç", "Ç", "}"),
        0x33: (",", ";", None), 0x34: (".", ":", None), 0x35: ("-", "_", None),
        0x56: ("<", ">", None),
    },
}
LAYOUTS.update({
    "latam": {
        0x29: ("|", "°", "¬"), 0x02: ("1", "!", None), 0x03: ("2", '"', None), 0x04: ("3", "#", None),
        0x05: ("4", "$", None), 0x06: ("5", "%", None), 0x07: ("6", "&", None), 0x08: ("7", "/", None),
        0x09: ("8", "(", None), 0x0A: ("9", ")", None), 0x0B: ("0", "=", None), 0x0C: ("'", "?", "\\"),
        0x0D: ("¿", "¡", None), 0x1A: ("DEAD´", "DEAD¨", None), 0x1B: ("+", "*", "~"),
        0x27: ("ñ", "Ñ", None), 0x28: ("{", "[", "DEAD^"), 0x2B: ("}", "]", "DEAD`"),
        0x33: (",", ";", None), 0x34: (".", ":", None), 0x35: ("-", "_", None), 0x56: ("<", ">", None),
        "_altgr_letters": {0x10: "@"},
    },
    "gb": {
        0x29: ("`", "¬", "¦"), 0x02: ("1", "!", None), 0x03: ("2", '"', None), 0x04: ("3", "£", None),
        0x05: ("4", "$", "€"), 0x06: ("5", "%", None), 0x07: ("6", "^", None), 0x08: ("7", "&", None),
        0x09: ("8", "*", None), 0x0A: ("9", "(", None), 0x0B: ("0", ")", None), 0x0C: ("-", "_", None),
        0x0D: ("=", "+", None), 0x1A: ("[", "{", None), 0x1B: ("]", "}", None), 0x27: (";", ":", None),
        0x28: ("'", "@", None), 0x2B: ("#", "~", None), 0x33: (",", "<", None), 0x34: (".", ">", None),
        0x35: ("/", "?", None), 0x56: ("\\", "|", None),
    },
    "de": {
        0x29: ("DEAD^", "°", None), 0x02: ("1", "!", None), 0x03: ("2", '"', "²"), 0x04: ("3", "§", "³"),
        0x05: ("4", "$", None), 0x06: ("5", "%", None), 0x07: ("6", "&", None), 0x08: ("7", "/", "{"),
        0x09: ("8", "(", "["), 0x0A: ("9", ")", "]"), 0x0B: ("0", "=", "}"), 0x0C: ("ß", "?", "\\"),
        0x0D: ("DEAD´", "DEAD`", None), 0x1A: ("ü", "Ü", None), 0x1B: ("+", "*", "~"),
        0x27: ("ö", "Ö", None), 0x28: ("ä", "Ä", None), 0x2B: ("#", "'", None), 0x33: (",", ";", None),
        0x34: (".", ":", None), 0x35: ("-", "_", None), 0x56: ("<", ">", "|"),
        "_letters": {0x15: "z", 0x2C: "y"}, "_altgr_letters": {0x10: "@", 0x12: "€", 0x32: "µ"},
    },
    "fr": {
        0x29: ("²", None, None), 0x02: ("&", "1", None), 0x03: ("é", "2", "~"), 0x04: ('"', "3", "#"),
        0x05: ("'", "4", "{"), 0x06: ("(", "5", "["), 0x07: ("-", "6", "|"), 0x08: ("è", "7", "`"),
        0x09: ("_", "8", "\\"), 0x0A: ("ç", "9", "^"), 0x0B: ("à", "0", "@"), 0x0C: (")", "°", "]"),
        0x0D: ("=", "+", "}"), 0x1A: ("DEAD^", "DEAD¨", None), 0x1B: ("$", "£", "¤"),
        0x28: ("ù", "%", None), 0x2B: ("*", "µ", None), 0x32: (",", "?", None), 0x33: (";", ".", None),
        0x34: (":", "/", None), 0x35: ("!", "§", None), 0x56: ("<", ">", None),
        "_letters": {0x10: "a", 0x1E: "q", 0x11: "z", 0x2C: "w", 0x27: "m", 0x32: None},
        "_altgr_letters": {0x12: "€"},
    },
    "it": {
        0x29: ("\\", "|", None), 0x02: ("1", "!", None), 0x03: ("2", '"', None), 0x04: ("3", "£", None),
        0x05: ("4", "$", None), 0x06: ("5", "%", "€"), 0x07: ("6", "&", None), 0x08: ("7", "/", None),
        0x09: ("8", "(", None), 0x0A: ("9", ")", None), 0x0B: ("0", "=", None), 0x0C: ("'", "?", None),
        0x0D: ("ì", "^", None), 0x1A: ("è", "é", "["), 0x1B: ("+", "*", "]"), 0x27: ("ò", "ç", "@"),
        0x28: ("à", "°", "#"), 0x2B: ("ù", "§", None), 0x33: (",", ";", None), 0x34: (".", ":", None),
        0x35: ("-", "_", None), 0x56: ("<", ">", None), "_altgr_letters": {0x12: "€"},
    },
    "pt": {
        0x29: ("\\", "|", None), 0x02: ("1", "!", None), 0x03: ("2", '"', "@"), 0x04: ("3", "#", "£"),
        0x05: ("4", "$", "§"), 0x06: ("5", "%", "€"), 0x07: ("6", "&", None), 0x08: ("7", "/", "{"),
        0x09: ("8", "(", "["), 0x0A: ("9", ")", "]"), 0x0B: ("0", "=", "}"), 0x0C: ("'", "?", None),
        0x0D: ("«", "»", None), 0x1A: ("+", "*", "DEAD¨"), 0x1B: ("DEAD´", "DEAD`", None),
        0x27: ("ç", "Ç", None), 0x28: ("º", "ª", None), 0x2B: ("DEAD~", "DEAD^", None),
        0x33: (",", ";", None), 0x34: (".", ":", None), 0x35: ("-", "_", None), 0x56: ("<", ">", None),
        "_altgr_letters": {0x12: "€"},
    },
    "br": {
        0x29: ("'", '"', None), 0x02: ("1", "!", "¹"), 0x03: ("2", "@", "²"), 0x04: ("3", "#", "³"),
        0x05: ("4", "$", "£"), 0x06: ("5", "%", "¢"), 0x07: ("6", "DEAD¨", "¬"), 0x08: ("7", "&", None),
        0x09: ("8", "*", None), 0x0A: ("9", "(", None), 0x0B: ("0", ")", None), 0x0C: ("-", "_", None),
        0x0D: ("=", "+", "§"), 0x1A: ("DEAD´", "DEAD`", None), 0x1B: ("[", "{", "ª"),
        0x27: ("ç", "Ç", None), 0x28: ("DEAD~", "DEAD^", None), 0x2B: ("]", "}", "º"),
        0x33: (",", "<", None), 0x34: (".", ">", None), 0x35: (";", ":", None),
        0x56: ("\\", "|", None), 0x73: ("/", "?", "°"),
    },
})
_DEAD = {
    "´": {"a": "á", "e": "é", "i": "í", "o": "ó", "u": "ú", "A": "Á", "E": "É", "I": "Í", "O": "Ó", "U": "Ú"},
    "`": {"a": "à", "e": "è", "i": "ì", "o": "ò", "u": "ù", "A": "À", "E": "È", "I": "Ì", "O": "Ò", "U": "Ù"},
    "¨": {"a": "ä", "e": "ë", "i": "ï", "o": "ö", "u": "ü", "A": "Ä", "E": "Ë", "I": "Ï", "O": "Ö", "U": "Ü"},
    "^": {"a": "â", "e": "ê", "i": "î", "o": "ô", "u": "û", "A": "Â", "E": "Ê", "I": "Î", "O": "Ô", "U": "Û"},
    "~": {"a": "ã", "o": "õ", "n": "ñ", "A": "Ã", "O": "Õ", "N": "Ñ"},
}
_DEAD["´"].update({"c": "ç", "C": "Ç"})
# Teclas extendidas (prefijo E0) -> secuencias VT100
_E0 = {0x48: "\x1b[A", 0x50: "\x1b[B", 0x4D: "\x1b[C", 0x4B: "\x1b[D", 0x1C: "\r",
       0x35: "/", 0x47: "\x1b[H", 0x4F: "\x1b[F", 0x53: "\x1b[3~",
       0x49: "\x1b[5~", 0x51: "\x1b[6~", 0x52: "\x1b[2~",
       0x5B: "\x1b[29~", 0x5C: "\x1b[29~"}          # tecla Windows/Super -> menú de LOOK
# 5.0.0 (D5-5): con la pantalla gráfica (LOOK), las teclas de movimiento con Mayús/Alt/Ctrl/Super
# llevan el modificador, como xterm: ESC [ 1 ; m X y ESC [ n ; m ~, con m = 1 + Mayús(1) + Alt(2)
# + Ctrl(4) + Super(8). Sin modificador, o en la consola de texto, las secuencias de siempre.
_E0_MOD_LETTER = {0x48: "A", 0x50: "B", 0x4D: "C", 0x4B: "D", 0x47: "H", 0x4F: "F"}
_E0_MOD_TILDE = {0x53: 3, 0x49: 5, 0x51: 6, 0x52: 2}
# Bloque numérico sin prefijo E0: (con Bloq Num, sin Bloq Num)
_KEYPAD = {0x47: ("7", "\x1b[H"), 0x48: ("8", "\x1b[A"), 0x49: ("9", "\x1b[5~"),
           0x4B: ("4", "\x1b[D"), 0x4C: ("5", None), 0x4D: ("6", "\x1b[C"),
           0x4F: ("1", "\x1b[F"), 0x50: ("2", "\x1b[B"), 0x51: ("3", "\x1b[6~"),
           0x52: ("0", "\x1b[2~"), 0x53: (".", "\x1b[3~")}
_KEYPAD_OPS = {0x37: "*", 0x4A: "-", 0x4E: "+"}
# Teclas de función (secuencias xterm)
_FKEYS = {0x3B: "\x1bOP", 0x3C: "\x1bOQ", 0x3D: "\x1bOR", 0x3E: "\x1bOS", 0x3F: "\x1b[15~",
          0x40: "\x1b[17~", 0x41: "\x1b[18~", 0x42: "\x1b[19~", 0x43: "\x1b[20~",
          0x44: "\x1b[21~", 0x57: "\x1b[23~", 0x58: "\x1b[24~"}


class PS2Keyboard(CharDevice):
    name, major, minor = "kbd", 13, 0
    description = "PS/2 keyboard (i8042, scancode set 1)"

    def __init__(self, hw, sink, on_ctrl_alt_del, layout="es"):
        self.hw = hw
        self.sink = sink                  # función(bytes) -> TTY
        self.on_cad = on_ctrl_alt_del
        self.layout_name = layout if layout in LAYOUTS else "es"
        self._build(self.layout_name)
        self.shift = self.ctrl = self.alt = self.altgr = self.caps = False
        self.e0 = False
        self.e1 = 0                       # bytes pendientes de la secuencia Pausa (E1 xx yy)
        self.numlock = True               # el firmware suele dejarlo activo; Bloq Num lo alterna
        self.dead = None
        self.scancodes = 0
        self.irq = 1
        # Accesibilidad (2.0): teclas fijas y teclado lento (kbdopts)
        self.sticky = False               # Ctrl/Alt/Mayús pulsadas solas quedan "enganchadas"
        self.latched = set()              # modificadores enganchados para la próxima tecla
        self.mod_alone = None             # modificador pulsado sin otra tecla después
        self.slow = False                 # repetición lenta y sin pulsaciones dobles
        self.clock = None                 # función -> segundos (la pone el kernel)
        self.down = {}                    # scancode -> (instante de la pulsación, última emisión)
        self.last_up = {}                 # scancode -> instante en que se soltó
        # 5.0.0: secuencias con modificador (solo con la pantalla gráfica; lo pone gfx)
        self.mods = False
        self.super = False                # tecla Windows/Super pulsada
        self.super_alone = False          # ...y sin otra tecla después (al soltarla: menú)

    SLOW_DELAY, SLOW_EVERY, BOUNCE = 1.0, 0.5, 0.3

    def options(self):
        return {"fijas": self.sticky, "lento": self.slow,
                "enganchadas": sorted(self.latched)}

    def set_options(self, opts):
        if "fijas" in opts:
            self.sticky = bool(opts["fijas"])
            if not self.sticky:
                self.latched.clear()
        if "lento" in opts:
            self.slow = bool(opts["lento"])
        return self.options()

    def _build(self, name):
        lay = LAYOUTS[name]
        self.table = dict(_COMMON)
        self.table.update((k, v) for k, v in lay.items() if not isinstance(k, str))
        self.letters = dict(_LETTERS)
        for code, ch in lay.get("_letters", {}).items():   # QWERTZ, AZERTY
            if ch is None:
                self.letters.pop(code, None)
            else:
                self.letters[code] = ch
        self.altgr_letters = dict(lay.get("_altgr_letters", {}))

    def set_layout(self, name):
        if name not in LAYOUTS:
            raise ValueError(name)
        self.layout_name = name
        self._build(name)
        self.dead = None

    def open(self, flags):
        from ..errors import KError, EPERM
        raise KError(EPERM, "el teclado se lee a través de /dev/tty")

    def interrupt(self):
        while True:
            sc = self.hw.read_scancode()
            if sc is None:
                return
            self.scancodes += 1
            self._scancode(sc)

    def _scancode(self, sc):
        if self.e1:                       # Pausa: E1 1D 45 / E1 9D C5, sin efecto
            self.e1 -= 1
            return
        if sc == 0xE1:
            self.e1 = 2
            self.e0 = False
            return
        if sc == 0xE0:
            self.e0 = True
            return
        release = bool(sc & 0x80)
        code = sc & 0x7F
        e0, self.e0 = self.e0, False
        mod = None
        if code in (0x2A, 0x36) and not e0:
            mod = "mayus"
        elif code == 0x1D:
            mod = "ctrl"
        elif code == 0x38 and not e0:
            mod = "alt"
        if mod is not None and self.sticky:
            if not release and self.mod_alone is None:
                self.mod_alone = mod
            elif release and self.mod_alone == mod:
                # pulsado y soltado solo: se engancha (o se suelta si ya lo estaba)
                if mod in self.latched:
                    self.latched.discard(mod)
                else:
                    self.latched.add(mod)
                self.mod_alone = None
            elif release:
                self.mod_alone = None
        if code in (0x2A, 0x36):
            if not e0:                    # E0 2A / E0 AA: Mayús "falso" de las teclas grises
                self.shift = not release
            return
        if code == 0x1D:
            self.ctrl = not release
            return
        if code == 0x38:
            if e0:
                self.altgr = not release
            else:
                self.alt = not release
            return
        if e0 and code in (0x5B, 0x5C):   # Super
            if release:
                if self.mods and self.super_alone:
                    self.sink(b"\x1b[29~")  # sola: el menú, al soltarla (Super+flecha no lo abre)
                self.super = self.super_alone = False
            elif not self.super:          # (la repetición automática no cuenta)
                self.super = self.super_alone = True
                if not self.mods:
                    self.sink(b"\x1b[29~")  # consola: como siempre, al pulsarla
            return
        key = (e0, code)
        if release:
            self.down.pop(key, None)
            if self.clock is not None:
                self.last_up[key] = self.clock()
            return
        self.mod_alone = None
        self.super_alone = False
        if self.slow and self.clock is not None and not self._slow_ok(key):
            return
        if self.latched:
            saved = (self.shift, self.ctrl, self.alt)
            self.shift = self.shift or "mayus" in self.latched
            self.ctrl = self.ctrl or "ctrl" in self.latched
            self.alt = self.alt or "alt" in self.latched
            self.latched.clear()
            try:
                self._key(code, e0)
            finally:
                self.shift, self.ctrl, self.alt = saved
            return
        self._key(code, e0)

    def _slow_ok(self, key):
        """Teclado lento: una tecla mantenida tarda SLOW_DELAY en repetirse y luego repite cada
        SLOW_EVERY; una pulsación nueva de la misma tecla antes de BOUNCE se ignora (temblor)."""
        now = self.clock()
        d = self.down.get(key)
        if d is None:                     # pulsación nueva
            if now - self.last_up.get(key, -10.0) < self.BOUNCE:
                return False
            self.down[key] = (now, now)
            return True
        first, last = d                   # repetición automática del teclado
        if now - first < self.SLOW_DELAY or now - last < self.SLOW_EVERY:
            return False
        self.down[key] = (first, now)
        return True

    def _key(self, code, e0):
        if code == 0x3A:
            self.caps = not self.caps
            return
        if code == 0x45 and not e0:
            self.numlock = not self.numlock
            return
        if e0:
            if code == 0x53 and self.ctrl and self.alt:
                self.on_cad()
                return
            m = 1 + (1 if self.shift else 0) + (2 if self.alt else 0) + (4 if self.ctrl else 0) + \
                (8 if self.super else 0)
            if self.mods and m > 1 and code in _E0_MOD_LETTER:
                self.sink(("\x1b[1;%d%s" % (m, _E0_MOD_LETTER[code])).encode())
                return
            if self.mods and m > 1 and code in _E0_MOD_TILDE:
                self.sink(("\x1b[%d;%d~" % (_E0_MOD_TILDE[code], m)).encode())
                return
            seq = _E0.get(code)
            if seq:
                self.sink(seq.encode())
            return
        if code == 0x53 and self.ctrl and self.alt:   # Supr del bloque numérico
            self.on_cad()
            return
        if code in _FKEYS:
            self.sink(_FKEYS[code].encode())
            return
        if code in _KEYPAD:
            digit, nav = _KEYPAD[code]
            if self.numlock and not self.shift:
                self._emit(digit)
            elif nav:
                self.sink(nav.encode())
            return
        if code in _KEYPAD_OPS:
            self._emit(_KEYPAD_OPS[code])
            return
        if self.alt and not self.altgr and not self.ctrl:
            # Alt+tecla -> ESC + tecla (convenio xterm "meta"); Alt+Tab -> ESC TAB
            if code == 0x0F:
                self.sink(b"\x1b\t")
                return
            if code in self.letters:
                self.sink(b"\x1b" + self.letters[code].encode())
                return
            if 0x02 <= code <= 0x0B:      # Alt+1..0 (escritorios de LOOK): igual en cualquier distribución
                self.sink(b"\x1b" + b"1234567890"[code - 0x02:code - 0x01])
                return
        if code in self.altgr_letters and (self.altgr or (self.ctrl and self.alt)):
            self._emit(self.altgr_letters[code])            # AltGr+Q = @, AltGr+E = €...
            return
        if code in self.letters:
            ch = self.letters[code]
            if self.ctrl:
                self.sink(bytes([ord(ch) - 96]))
                return
            if self.shift != self.caps:
                ch = ch.upper()
            self._emit(ch)
            return
        entry = self.table.get(code)
        if entry is None:
            return
        normal, shifted, altgr = entry
        ch = altgr if (self.altgr or (self.ctrl and self.alt)) and altgr else (shifted if self.shift else normal)
        if ch is None:
            return
        if self.caps and not self.altgr and len(ch) == 1 and normal.isalpha() and shifted == normal.upper():
            ch = shifted if ch == normal else normal      # Bloq Mayús también en ñ, ç
        if self.ctrl and ch in ("]", "+") :
            self.sink(b"\x1d")
            return
        self._emit(ch)

    def _emit(self, ch):
        if ch.startswith("DEAD"):
            mark = ch[4:]
            if self.dead is not None:          # dos muertas seguidas: escribe la marca
                self.sink(self.dead.encode("utf-8"))
                self.dead = None
                return
            self.dead = mark
            return
        if self.dead is not None:
            combo = _DEAD.get(self.dead, {}).get(ch)
            out = combo if combo else (self.dead + ch if ch != " " else self.dead)
            self.dead = None
            self.sink(out.encode("utf-8"))
            return
        self.sink(ch.encode("utf-8"))
