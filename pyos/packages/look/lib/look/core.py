# /lib/look/core.py — PyOS LOOK: gestor de ventanas, escritorio y kit de interfaz.
# Se carga con include(). Todo se dibuja con órdenes gfx_draw que ejecuta el kernel.

FW, FH = 8, 19                  # fuente del kernel (la misma de la consola UEFI)
TITLE_H = 26
BORDER = 1
SHADOW = 4
TASK_H = 34
DESKS = 4
ICON_GRID = 88
ICON_COL = 96            # 5.0.0: columnas algo más anchas que altas: «Calculadora» cabe entera
DOUBLE_MS = 450
CONF = "/etc/look.conf"
VERSION = "5.0.0"           # LOOK forma parte del sistema desde la 2.0 y lleva su versión
# Versión de la API para aplicaciones de terceros (Window, LOOK_APPS, órdenes de dibujo,
# eventos). Sube solo cuando un cambio rompe plugins existentes; ver CHANGELOG.md.
LOOK_API = 2

THEMES = {
    "azul": {
        "name": tr("Azul"), "desk1": 0x10203F, "desk2": 0x3D6AA8, "logo": 0x4A77B4,
        "win": 0xF3F4F6, "text": 0x111827, "muted": 0x5B6270, "line": 0xD1D5DB,
        "title1": 0x2F6FDB, "title2": 0x1D4ED8, "title_text": 0xFFFFFF,
        "title_off1": 0xB8BEC8, "title_off2": 0x9CA3AF, "title_off_text": 0x2F3640,
        "task": 0x0F172A, "task_btn": 0x1E293B, "task_on": 0x334155, "task_text": 0xE5E7EB,
        "accent": 0x2563EB, "accent_text": 0xFFFFFF, "sel": 0xDBEAFE, "sel_text": 0x1E3A8A,
        "btn": 0xE5E7EB, "btn_edge": 0x9CA3AF, "field": 0xFFFFFF, "danger": 0xC81E1E,
        "term_bg": 0x0B1220, "term_fg": 0xD1FAE5, "start": 0x10B981, "menu": 0xFFFFFF,
        "shadow": 0x0A0F1C,
    },
    "grafito": {
        "name": tr("Grafito"), "desk1": 0x111111, "desk2": 0x3A3A3A, "logo": 0x4A4A4A,
        "win": 0x262626, "text": 0xE5E5E5, "muted": 0xA3A3A3, "line": 0x404040,
        "title1": 0x525252, "title2": 0x404040, "title_text": 0xFAFAFA,
        "title_off1": 0x2E2E2E, "title_off2": 0x262626, "title_off_text": 0x9CA3AF,
        "task": 0x0A0A0A, "task_btn": 0x1F1F1F, "task_on": 0x3F3F46, "task_text": 0xE5E5E5,
        "accent": 0xF59E0B, "accent_text": 0x111111, "sel": 0x3F3F46, "sel_text": 0xFDE68A,
        "btn": 0x3A3A3A, "btn_edge": 0x5A5A5A, "field": 0x171717, "danger": 0xF87171,
        "term_bg": 0x050505, "term_fg": 0xF5F5F5, "start": 0xF59E0B, "menu": 0x262626,
        "shadow": 0x000000,
    },
    "bosque": {
        "name": tr("Bosque"), "desk1": 0x0B2B1F, "desk2": 0x3F7A5C, "logo": 0x4E8A6A,
        "win": 0xF4F7F2, "text": 0x14261C, "muted": 0x5F7466, "line": 0xCBD8CC,
        "title1": 0x2F855A, "title2": 0x276749, "title_text": 0xFFFFFF,
        "title_off1": 0xB7C4BA, "title_off2": 0xA0AFA4, "title_off_text": 0x24342A,
        "task": 0x0F1F17, "task_btn": 0x1C3327, "task_on": 0x2D4F3C, "task_text": 0xE6F2EA,
        "accent": 0x2F855A, "accent_text": 0xFFFFFF, "sel": 0xD5EFDF, "sel_text": 0x1C4532,
        "btn": 0xE3EBE4, "btn_edge": 0x93A89A, "field": 0xFFFFFF, "danger": 0xC53030,
        "term_bg": 0x0A1610, "term_fg": 0xC6F6D5, "start": 0xF6AD55, "menu": 0xFFFFFF,
        "shadow": 0x06120C,
    },
    "contraste": {
        # alto contraste: negro, blanco y amarillo; bordes gruesos y nada de grises tenues
        "name": tr("Contraste"), "desk1": 0x000000, "desk2": 0x000000, "logo": 0x3A3A00,
        "win": 0x000000, "text": 0xFFFFFF, "muted": 0xE5E5E5, "line": 0xFFFFFF,
        "title1": 0xFFD400, "title2": 0xFFD400, "title_text": 0x000000,
        "title_off1": 0x3A3A3A, "title_off2": 0x3A3A3A, "title_off_text": 0xFFFFFF,
        "task": 0x000000, "task_btn": 0x1A1A1A, "task_on": 0x3A3A3A, "task_text": 0xFFFFFF,
        "accent": 0xFFD400, "accent_text": 0x000000, "sel": 0xFFD400, "sel_text": 0x000000,
        "btn": 0x000000, "btn_edge": 0xFFFFFF, "field": 0x000000, "danger": 0xFF6B6B,
        "term_bg": 0x000000, "term_fg": 0xFFFFFF, "start": 0xFFD400, "menu": 0x000000,
        "shadow": 0x3A3A3A,
    },
}
THEMES["calma"] = {
    # colores suaves: sin blanco puro que deslumbre ni negro puro, poca saturación
    "name": tr("Calma"), "desk1": 0x2F3B3E, "desk2": 0x5E7A7B, "logo": 0x6F8B8C,
    "win": 0xF2EEE6, "text": 0x2E3436, "muted": 0x5C6264, "line": 0xD6D1C7,
    "title1": 0x4F6F72, "title2": 0x46666A, "title_text": 0xFBF9F5,
    "title_off1": 0xC9C4BA, "title_off2": 0xBDB8AE, "title_off_text": 0x343B3D,
    "task": 0x2B3436, "task_btn": 0x3A4648, "task_on": 0x4E5D5F, "task_text": 0xEDE9E1,
    "accent": 0x45707A, "accent_text": 0xFBF9F5, "sel": 0xDCE6E2, "sel_text": 0x24484D,
    "btn": 0xE7E2D8, "btn_edge": 0xA7A398, "field": 0xFAF8F3, "danger": 0x99442E,
    "term_bg": 0x263032, "term_fg": 0xE4EDE6, "start": 0x8DAA91, "menu": 0xF2EEE6,
    "shadow": 0x1E2628,
}
# 4.0: todos los pares texto/fondo de cada tema cumplen WCAG 2.1 AA (4,5:1; el de contraste,
# AAA 7:1). Lo comprueba tests/test_look4.py; los colores que no llegaban se oscurecieron.
ACCESS_THEMES = ("contraste", "calma")     # se eligen en Accesibilidad, no en Apariencia

# 5.0.0 (función 12): temas en fichero. /usr/share/look/temas/*.tema (del sistema o de un paquete)
# y ~/.pyos/temas/*.tema (de cada cuenta): «nombre = Texto» y «clave = #RRGGBB» por línea, con
# las claves de THEMES["azul"]; lo que falte sale de Azul. Un tema que no da contraste suficiente
# (WCAG AA, 4,5:1) en sus pares de texto no se carga: lo dice THEME_PROBLEMS.
THEME_DIRS = ("/usr/share/look/temas", "/usr/local/share/look/temas")
THEME_PAIRS = (("text", "win"), ("muted", "win"), ("title_text", "title1"), ("accent_text", "accent"),
               ("task_text", "task"), ("sel_text", "sel"), ("text", "field"), ("text", "btn"),
               ("term_fg", "term_bg"))
THEME_PROBLEMS = []


def _lum(c):
    out = []
    for v in ((c >> 16) & 255, (c >> 8) & 255, c & 255):
        v = v / 255.0
        out.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
    return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]


def contrast(a, b):
    la, lb = _lum(a), _lum(b)
    if la < lb:
        la, lb = lb, la
    return (la + 0.05) / (lb + 0.05)


def theme_parse(text):
    """Un .tema -> (dict de tema, None) o (None, motivo)."""
    th = dict(THEMES["azul"])
    th["name"] = ""
    for n, line in enumerate(text.splitlines()):
        line = line.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue                                    # comentario («#RRGGBB» va tras el «=»)
        k, sep, v = line.partition("=")
        k, v = k.strip(), v.strip()
        if not sep:
            return None, tr("línea %d: falta «=»") % (n + 1)
        if k == "nombre":
            th["name"] = v[:24]
            continue
        if k not in THEMES["azul"] or k == "name":
            return None, tr("línea %d: clave desconocida «%s»") % (n + 1, k[:20])
        hx = v[1:] if v.startswith("#") else v
        if len(hx) != 6 or any(ch not in "0123456789abcdefABCDEF" for ch in hx):
            return None, tr("línea %d: color no válido «%s»") % (n + 1, v[:12])
        th[k] = int(hx, 16)
    if not th["name"]:
        return None, tr("falta «nombre = ...»")
    for a, b in THEME_PAIRS:
        if contrast(th[a], th[b]) < 4.5:
            return None, tr("poco contraste entre %s y %s (%.1f:1; hace falta 4,5:1)") % (
                a, b, contrast(th[a], th[b]))
    return th, None


THEME_FILES = [False]                   # ¿ya se leyeron los .tema? (se leen al hacer falta)


def ensure_theme_files():
    """Lee los .tema solo cuando hacen falta (Apariencia, el menú de temas o un tema «f:»
    guardado): comprobar el contraste cuesta y la mayoría de los arranques no los usa."""
    if not THEME_FILES[0]:
        THEME_FILES[0] = True
        load_theme_files()


def load_theme_files():
    """Carga los .tema en THEMES con la clave «f:<fichero>» (nunca pisan los de fábrica)."""
    del THEME_PROBLEMS[:]
    for d in THEME_DIRS + (home_dir() + "/.pyos/temas",):
        try:
            names = sorted(n for n, t in listdir(d) if n.endswith(".tema"))
        except OSError:
            continue
        for n in names[:20]:
            try:
                th, why = theme_parse(read_file(d + "/" + n).decode("utf-8")[:4096])
            except (OSError, UnicodeDecodeError) as e:
                th, why = None, str(e)
            if th is None:
                THEME_PROBLEMS.append("%s/%s: %s" % (d, n, why))
            else:
                THEMES["f:" + n[:-5]] = th
T = dict(THEMES["azul"])
SETTINGS = {"theme": "azul", "tz": "0"}
# Accesibilidad (Ajustes > Accesibilidad). Se guardan en /etc/look.conf con el resto.
A11Y = {"zoom": "1", "cursor": "1", "contraste": "no", "daltonismo": "no", "foco": "no",
        "espaciado": "no", "guia": "no", "movimiento": "no", "avisos_tranquilos": "no",
        "avisos_fijos": "no", "concentracion": "no", "calma": "no", "doble": "normal",
        "un_clic": "no"}
DOUBLE = {"normal": 450, "lenta": 800, "muy_lenta": 1300}


def acc(key):
    """¿Está activada la opción de accesibilidad `key` (las de sí/no)?"""
    return SETTINGS.get(key, A11Y.get(key, "no")) == "si"


def double_ms():
    return DOUBLE.get(SETTINGS.get("doble", "normal"), 450)


def letter_space():
    """Espacio extra entre letras (espaciado amplio, para la dislexia) en las vistas de texto."""
    return 2 if acc("espaciado") else 0


def line_h():
    """Alto de línea de las vistas de texto (más aire con el espaciado amplio)."""
    return FH + 9 if acc("espaciado") else FH


def text_w(s):
    return FW * len(s)


def clip_sp(s, maxw, sp):
    """clip_text para texto con espaciado entre letras."""
    n = max(0, maxw // (FW + sp))
    return s if len(s) <= n else (s[:max(0, n - 1)] + "~" if n else "")


def d_read(g, x, y, s, col, sp=None):
    """Texto de una vista de lectura: con el espaciado amplio si está activado."""
    sp = letter_space() if sp is None else sp
    g.append(("text", x, y, s, col, None, sp) if sp else ("text", x, y, s, col, None))


def wrap_text(s, maxw):
    """Parte un texto en líneas de como mucho maxw píxeles, por palabras."""
    out = []
    for para in s.split("\n"):
        cur = ""
        for word in para.split(" "):
            while text_w(word) > maxw and maxw >= FW:        # palabra más larga que la línea
                n = max(1, maxw // FW)
                if cur:
                    out.append(cur)
                    cur = ""
                out.append(word[:n])
                word = word[n:]
            t = word if not cur else cur + " " + word
            if text_w(t) <= maxw:
                cur = t
            else:
                out.append(cur)
                cur = word
        out.append(cur)
    return out
# Aplicaciones de terceros: cada .py de APPS_DIR se carga al arrancar y añade aquí
# (nombre, icono, constructor). Ver docs/LOOK.md, "Crear aplicaciones para LOOK".
APPS_DIR = "/usr/share/look/apps"
REAP = []                             # hijos ya abandonados que hay que recoger (sin zombis)


def reap_later(pid):
    if pid is not None and pid not in REAP:
        REAP.append(pid)


CLIPBOARD = [""]                      # portapapeles de LOOK (texto), compartido por todas las apps


def clip_set(text):
    CLIPBOARD[0] = text


def clip_get():
    return CLIPBOARD[0]
LOOK_APPS = []
PLUGIN_ERRORS = []


def user_conf():
    """3.0: los ajustes de LOOK son de cada cuenta (~/.look.conf). /etc/look.conf (2.x) da los
    valores de partida a quien aún no tiene los suyos."""
    return home_dir() + "/.look.conf"


def look_log():
    return home_dir() + "/.look.log"


def load_settings():
    THEME_FILES[0] = False                  # los .tema se vuelven a leer cuando hagan falta
    path = user_conf()
    if not exists(path):
        path = CONF
    try:
        for line in read_file(path).decode().splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                SETTINGS[k.strip()] = v.strip()
    except OSError:
        pass
    apply_theme(SETTINGS.get("theme", "azul"))


# 4.0: atajos configurables. Por defecto, los de siempre (y Alt+C para el Control Center); cada
# cuenta los cambia en ~/.look.conf con «atajo.<acción>=<tecla>[,<tecla>]» (p. ej.
# atajo.buscar=alt-b). Una tecla que ya usa otra acción se queda en la primera (no se pisan).
SHORTCUTS = (("menu", "super,f1,alt-m"), ("ventanas", "alt-tab"), ("buscar", "alt-l"),
             ("avisos", "alt-n"), ("cerrar", "alt-w,f4"), ("terminal", "alt-t"), ("control", "alt-c"),
             ("apps", "alt-a"))                   # 5.0.0: panel con todas las apps


def shortcut_map():
    """{tecla: acción} con lo de ~/.look.conf encima de lo de fábrica."""
    out = {}
    for action, default in SHORTCUTS:
        keys = SETTINGS.get("atajo." + action, default)
        for k in keys.replace(" ", "").split(","):
            if k and k not in out and (k.startswith(("alt-", "f", "super")) or k == "alt-tab"):
                out[k] = action
    return out


def save_settings():
    write_file(user_conf(), "".join("%s=%s\n" % (k, SETTINGS[k]) for k in sorted(SETTINGS)))
    sync()


def apply_theme(name):
    """Tema elegido en Apariencia; el alto contraste o los colores suaves de Accesibilidad
    mandan sobre él mientras estén activados, y el modo daltonismo ajusta los colores."""
    if name not in THEMES and name.startswith("f:"):
        ensure_theme_files()
    if name not in THEMES:
        name = "azul"
    SETTINGS["theme"] = name
    shown = "contraste" if acc("contraste") else ("calma" if acc("calma") else name)
    T.clear()
    T.update(THEMES[shown])
    if acc("daltonismo"):
        # paleta de Okabe e Ito: el rojo de peligro pasa a bermellón (se distingue sin ver el
        # rojo) y el verde del botón PyOS a azul; nada depende solo del color
        if shown != "contraste":
            T["danger"] = 0xD55E00
            T["start"] = 0x0072B2


# ------------------------------------------------------------------ rectángulos
def rinter(a, b):
    x0 = max(a[0], b[0])
    y0 = max(a[1], b[1])
    x1 = min(a[0] + a[2], b[0] + b[2])
    y1 = min(a[1] + a[3], b[1] + b[3])
    if x1 <= x0 or y1 <= y0:
        return None
    return (x0, y0, x1 - x0, y1 - y0)


def runion(a, b):
    x0 = min(a[0], b[0])
    y0 = min(a[1], b[1])
    x1 = max(a[0] + a[2], b[0] + b[2])
    y1 = max(a[1] + a[3], b[1] + b[3])
    return (x0, y0, x1 - x0, y1 - y0)


def rsub(a, b):
    """a menos b: hasta 4 rectángulos que cubren lo de a que no está en b."""
    i = rinter(a, b)
    if i is None:
        return [a]
    ax, ay, aw, ah = a
    ix, iy, iw, ih = i
    out = []
    if iy > ay:
        out.append((ax, ay, aw, iy - ay))                               # arriba
    if iy + ih < ay + ah:
        out.append((ax, iy + ih, aw, ay + ah - iy - ih))                # abajo
    if ix > ax:
        out.append((ax, iy, ix - ax, ih))                               # izquierda
    if ix + iw < ax + aw:
        out.append((ix + iw, iy, ax + aw - ix - iw, ih))                # derecha
    return out


def rin(r, x, y):
    return r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3]


def clip_text(s, maxw):
    n = maxw // FW
    if n <= 0:
        return ""
    if len(s) <= n:
        return s
    return s[:max(0, n - 2)] + ".." if n > 2 else s[:n]


def latched_label(m):
    return {"mayus": tr("Mayús"), "ctrl": "Ctrl", "alt": "Alt"}.get(m, m)


def icon_label_lines(label, maxw):
    """Etiqueta de un icono del escritorio en una o dos líneas que no invaden el icono de al
    lado (en otros idiomas los nombres son más largos: «Aplikazioak», «Einstellungen»...)."""
    n = max(1, maxw // FW)
    if len(label) <= n:
        return [label]
    words, lines, cur = label.split(), [], ""
    for wd in words:
        if not cur:
            cur = wd
        elif len(cur) + 1 + len(wd) <= n:
            cur += " " + wd
        else:
            lines.append(cur)
            cur = wd
    lines.append(cur)
    if len(lines) == 1 and len(lines[0]) > n:            # una sola palabra larga: con guion
        w = lines[0]
        lines = [w[:n - 1] + "-", w[n - 1:]]
    out = [clip_text(l, maxw) for l in lines[:2]]
    if len(lines) > 2 and not out[1].endswith(".."):
        out[1] = clip_text(out[1] + " " + lines[2], maxw)
        if not out[1].endswith(".."):
            out[1] = out[1][:max(0, n - 2)] + ".."
    return out


def fmt_size(n):
    if n < 1024:
        return "%d B" % n
    if n < 1024 * 1024:
        return tr("%.1f KiB") % (n / 1024.0)
    return tr("%.1f MiB") % (n / 1048576.0)


# ------------------------------------------------------------------ teclado
SEQS = {"[A": "up", "[B": "down", "[C": "right", "[D": "left", "[H": "home", "[F": "end",
        "[3~": "delete", "[5~": "pgup", "[6~": "pgdn", "[2~": "insert", "[29~": "super",
        "OP": "f1", "OQ": "f2", "OR": "f3", "OS": "f4", "[15~": "f5", "[17~": "f6",
        "[18~": "f7", "[19~": "f8", "[20~": "f9", "[21~": "f10", "[23~": "f11", "[24~": "f12",
        "[Z": "shift-tab"}
MOD_NAMES = ((8, "super-"), (4, "ctrl-"), (2, "alt-"), (1, "shift-"))


def seq_name(seq):
    """Nombre de una secuencia ESC [ ... (sin el ESC). 5.0.0: con modificador (driver PS/2 con la
    pantalla gráfica, como xterm): «[1;5C» -> "ctrl-right", «[3;2~» -> "shift-delete",
    «[1;9D» -> "super-left"."""
    name = SEQS.get(seq)
    if name is not None:
        return name
    if seq[:1] == "[" and ";" in seq:
        head, mod = seq[1:-1].split(";", 1)
        base = SEQS.get("[" + seq[-1]) if head == "1" else SEQS.get("[" + head + "~") if seq[-1] == "~" else None
        if base is not None and mod.isdigit() and 2 <= int(mod) <= 16:
            m = int(mod) - 1
            return "".join(p for bit, p in MOD_NAMES if m & bit) + base
    return "?"


def plain_key(k):
    """"ctrl-shift-left" -> "left": para las ventanas que no piden las teclas con modificador
    (mod_keys), que siguen recibiendo lo de antes de la 5.0.0."""
    base = k
    while base[:6] in ("super-", "shift-") or base[:5] == "ctrl-" or base[:4] == "alt-":
        base = base[base.index("-") + 1:]
    return base if base != k and base in NAV_KEYS else k


NAV_KEYS = ("up", "down", "left", "right", "home", "end", "delete", "pgup", "pgdn", "insert")



def update_note(d):
    """3.0: la línea del aviso de versión nueva en el centro de avisos. Si trae arreglos de
    seguridad (S, sola o con U/P) se dice ahí mismo: con avisos tranquilos es lo único que se ve."""
    text = tr("Hay una versión nueva de PyOS: %s") % d.get("version", "?")
    if "S" in str(d.get("tipo") or "").split("+"):
        text += " " + tr("(trae arreglos de seguridad)")
    return text

def note_source(topic):
    """5.0.0 (función 11): de quién es un aviso, para silenciarlo: «uc», «sys.service» o
    «notify.<app>» (notify --app <app> "texto"; «notify.user» sin app)."""
    if topic.startswith("uc."):
        return "uc"
    if topic.startswith("sys.service"):
        return "sys.service"
    return ".".join(topic.split(".")[:2])


def silenced_sources():
    return [x for x in SETTINGS.get("avisos_silenciados", "").split(",") if x]


class KeyParser:
    def __init__(self):
        self.pending = b""

    def feed(self, data):
        data = self.pending + data
        self.pending = b""
        out = []
        i = 0
        n = len(data)
        while i < n:
            b = data[i]
            if b == 0x1B:
                if i + 1 >= n:
                    out.append("esc")
                    i += 1
                    continue
                nb = data[i + 1]
                if nb == 0x5B or nb == 0x4F:
                    j = i + 2
                    while j < n and not (0x40 <= data[j] <= 0x7E and (nb == 0x4F or data[j] != 0x5B)):
                        j += 1
                    if j >= n:
                        self.pending = data[i:]
                        break
                    seq = data[i + 1:j + 1].decode("ascii", "replace")
                    out.append(seq_name(seq))
                    i = j + 1
                    continue
                if nb == 0x09:
                    out.append("alt-tab")
                    i += 2
                    continue
                if 0x61 <= nb <= 0x7A or 0x31 <= nb <= 0x39:
                    out.append("alt-" + chr(nb))
                    i += 2
                    continue
                out.append("esc")
                i += 1
                continue
            if b in (0x0D, 0x0A):
                out.append("enter")
            elif b == 0x09:
                out.append("tab")
            elif b in (0x7F, 0x08):
                out.append("backspace")
            elif b < 0x20:
                out.append("ctrl-" + chr(b + 96))
            elif b < 0x80:
                out.append(chr(b))
            else:
                ln = 2 if b < 0xE0 else (3 if b < 0xF0 else 4)
                if i + ln > n:
                    self.pending = data[i:]
                    break
                out.append(data[i:i + ln].decode("utf-8", "replace"))
                i += ln
                continue
            i += 1
        return out


def printable(k):
    return len(k) == 1 and k >= " "


# ------------------------------------------------------------------ dibujo
def d_button(g, x, y, w, h, label, pressed=False, primary=False, enabled=True, hover=False):
    bg = T["accent"] if primary else T["btn"]
    fg = T["accent_text"] if primary else T["text"]
    if not enabled:
        fg = T["muted"]
    if pressed:
        bg = T["sel"]
        fg = T["sel_text"]
    elif hover and enabled and not primary:
        bg = T["sel"]
        fg = T["sel_text"]
    g.append(("rect", x, y, w, h, bg))
    edge = T["accent"] if primary or (hover and enabled) else T["btn_edge"]
    g.append(("frame", x, y, w, h, edge, 2 if hover and enabled and primary else 1))
    s = clip_text(label, w - 8)
    g.append(("text", x + (w - FW * len(s)) // 2, y + (h - FH) // 2, s, fg, None))


def d_focus(g, x, y, w, h):
    """Marca del foco del teclado: doble anillo (oscuro y claro) que se ve sobre cualquier
    color; con "foco muy visible", más grueso y amarillo."""
    if acc("foco"):
        g.append(("frame", x - 4, y - 4, w + 8, h + 8, 0x000000, 2))
        g.append(("frame", x - 2, y - 2, w + 4, h + 4, 0xFFD400, 3))
    else:
        g.append(("frame", x - 3, y - 3, w + 6, h + 6, T["accent"], 2))
        g.append(("frame", x - 1, y - 1, w + 2, h + 2, T["win"], 1))


def d_field(g, x, y, w, h, text, focused, cursor=None):
    g.append(("rect", x, y, w, h, T["field"]))
    g.append(("frame", x, y, w, h, T["accent"] if focused else T["btn_edge"], 1))
    vis = (w - 8) // FW
    start = 0
    if cursor is not None and cursor > vis - 1:
        start = cursor - vis + 1
    s = text[start:start + vis]
    g.append(("text", x + 4, y + (h - FH) // 2, s, T["text"], None))
    if focused and cursor is not None:
        g.append(("rect", x + 4 + (cursor - start) * FW, y + 4, 2, h - 8, T["accent"]))


def d_scrollbar(g, x, y, h, total, visible, first):
    g.append(("rect", x, y, 10, h, T["line"]))
    if total <= visible:
        return
    th = max(16, h * visible // total)
    ty = y + (h - th) * first // max(1, total - visible)
    g.append(("rect", x + 1, ty, 8, th, T["muted"]))


class Btn:
    def __init__(self, x, y, w, h, label, action, primary=False):
        self.r = (x, y, w, h)
        self.label = label
        self.action = action
        self.primary = primary
        self.enabled = True
        self.down = False


# ------------------------------------------------------------------ ventana base
class Window:
    resizable = True
    min_w = 260
    min_h = 160
    icon = "app"
    kind = "app"
    snapped = None                    # "left"/"right" si está encajada en un borde
    kbd_buttons = True                # Tab recorre los botones (no en las que escriben tabuladores)
    mod_keys = False                  # 5.0.0: True = recibe "ctrl-left", "shift-down"... tal cual
    capture_keys = False              # 5.0.0: True = recibe todas las teclas, también los atajos
    placed = False                    # 5.0.0: la persona la movió o le cambió el tamaño
    rect0 = None                      # 5.0.0: dónde la puso el gestor al abrirla
    w0 = h0 = 0                       # 5.0.0: tamaño de fábrica (clave del sitio recordado)
    btn_focus = -1                    # botón con el foco del teclado (-1: ninguno)

    def __init__(self, title, w, h):
        self.title = title
        self.w = w
        self.h = h
        self.x = 0
        self.y = 0
        self.wm = None
        self.minimized = False
        self.maximized = False
        self.saved = None
        self.buttons = []
        self.focus_field = None

    # geometría
    def rect(self):
        return (self.x, self.y, self.w, self.h)

    def outer(self):
        return (self.x, self.y, self.w + SHADOW, self.h + SHADOW)

    def content(self):
        return (self.x + BORDER, self.y + TITLE_H, self.w - 2 * BORDER, self.h - TITLE_H - BORDER)

    def title_btns(self):
        bx = self.x + self.w - 26
        y = self.y + 3
        r = [("close", (bx, y, 22, 20))]
        if self.resizable:
            r.append(("max", (bx - 24, y, 22, 20)))
        r.append(("min", (bx - (48 if self.resizable else 24), y, 22, 20)))
        return r

    def grip(self):
        return (self.x + self.w - 14, self.y + self.h - 14, 14, 14)

    # utilidades para las apps
    def redraw(self):
        if self.wm is not None and not self.minimized:
            self.wm.damage(self.rect())

    def add_button(self, x, y, w, h, label, action, primary=False):
        b = Btn(x, y, w, h, label, action, primary)
        self.buttons.append(b)
        return b

    def right_of_buttons(self, gap=12):
        """x a la derecha del último botón (para lo que va detrás de una fila de botones)."""
        return max([b.r[0] + b.r[2] for b in self.buttons] + [0]) + gap

    def button_row(self, x, y, items, h=30, gap=6, minw=64, maxw=None):
        """Botones en fila con el ancho de su texto (así caben en cualquier idioma); si no
        caben en maxw, siguen en la línea de abajo. items: (texto, acción[, seleccionado]).
        Devuelve la y de debajo de la última fila."""
        x0 = x
        limit = x0 + (maxw if maxw is not None else 10000)
        for it in items:
            label, action = it[0], it[1]
            sel = len(it) > 2 and it[2]
            w = max(minw, text_w(label) + 24)
            if x > x0 and x + w > limit:
                x = x0
                y += h + gap
            self.add_button(x, y, w, h, label, action, sel)
            x += w + gap
        return y + h

    def focus_step(self, d):
        """Tab / Mayús+Tab: el foco del teclado pasa al botón siguiente o anterior."""
        n = len(self.buttons)
        if not n:
            return False
        i = self.btn_focus
        for _ in range(n):
            i = (i + d) % n if i >= 0 else (0 if d > 0 else n - 1)
            if self.buttons[i].enabled:
                self.btn_focus = i
                self.redraw()
                return True
        return False
    # dibujo
    def draw(self, g, active):
        x, y, w, h = self.rect()
        g.append(("rect", x + SHADOW, y + h, w, SHADOW, T["shadow"]))
        g.append(("rect", x + w, y + SHADOW, SHADOW, h - SHADOW, T["shadow"]))
        g.append(("frame", x, y, w, h, T["title2"] if active else T["btn_edge"], 1))
        g.append(("vgrad", x + 1, y + 1, w - 2, TITLE_H - 1,
                  T["title1"] if active else T["title_off1"], T["title2"] if active else T["title_off2"]))
        tcol = T["title_text"] if active else T["title_off_text"]
        g.append(("bitmap", x + 6, y + 5, ICONS.get(self.icon, ICONS["app"])[0],
                  ICONS.get(self.icon, ICONS["app"])[1], 1))
        g.append(("text", x + 26, y + 4, clip_text(self.title, w - 110), tcol, None))
        for kind, r in self.title_btns():
            bx, by, bw, bh = r
            if kind == "close":
                g.append(("rect", bx, by, bw, bh, T["danger"] if active else T["title_off2"]))
                g.append(("text", bx + 7, by + 1, "x", 0xFFFFFF, None))
            elif kind == "max":
                g.append(("frame", bx + 6, by + 5, 10, 9, tcol, 1))
                g.append(("rect", bx + 6, by + 5, 10, 2, tcol))
            else:
                g.append(("rect", bx + 6, by + 13, 10, 2, tcol))
        cx, cy, cw, ch = self.content()
        g.append(("rect", cx, cy, cw, ch, T["win"]))
        g.append(("clip_push", cx, cy, cw, ch))
        self.draw_content(g, cx, cy, cw, ch)
        hv = self.wm.hover if self.wm is not None else None
        for i, b in enumerate(self.buttons):
            bx, by, bw, bh = b.r
            d_button(g, cx + bx, cy + by, bw, bh, b.label, b.down, b.primary, b.enabled,
                     hv is not None and hv[0] is self and hv[1] is b)
            if i == self.btn_focus and active:
                d_focus(g, cx + bx, cy + by, bw, bh)
        g.append(("clip_pop",))
        if self.resizable and not self.maximized:
            gx, gy, gw, gh = self.grip()
            for i in range(3):
                g.append(("rect", gx + 4 + 3 * i, gy + 10 - 3 * i, 8 - 3 * i, 1, T["muted"]))

    def draw_content(self, g, x, y, w, h):
        pass

    # eventos (coordenadas locales al contenido)
    def mouse(self, kind, x, y, buttons):
        if kind == "down":
            for b in self.buttons:
                if b.enabled and rin(b.r, x, y):
                    b.down = True
                    self.redraw()
                    return
        elif kind == "up":
            hit = None
            for b in self.buttons:
                if b.down:
                    b.down = False
                    self.redraw()
                    if rin(b.r, x, y):
                        hit = b
            if hit is not None:
                hit.action()
                return
        self.on_mouse(kind, x, y, buttons)

    def on_mouse(self, kind, x, y, buttons):
        pass

    def on_key(self, k):
        pass

    def tick(self, now):
        pass

    def on_resize(self):
        pass

    def on_close(self):
        return True

    def unsaved(self):
        """True si cerrar la ventana perdería trabajo (Notas, Paint)."""
        return False

    def close(self):
        if self.wm is not None:
            self.wm.close(self)


# ------------------------------------------------------------------ diálogos
class Prompt(Window):
    resizable = False
    icon = "notes"

    def __init__(self, title, question, value, callback):
        Window.__init__(self, title, 420, 150)
        self.question = question
        self.value = value
        self.cur = len(value)
        self.callback = callback
        ok, cancel = tr("Aceptar"), tr("Cancelar")
        w1, w2 = max(90, text_w(ok) + 24), max(90, text_w(cancel) + 24)
        self.add_button(408 - w2 - 8 - w1, 82, w1, 28, ok, self.ok, True)
        self.add_button(408 - w2, 82, w2, 28, cancel, self.close)

    def draw_content(self, g, x, y, w, h):
        g.append(("text", x + 12, y + 12, clip_text(self.question, w - 24), T["text"], None))
        d_field(g, x + 12, y + 40, w - 24, 28, self.value, True, self.cur)

    def ok(self):
        v = self.value
        self.close()
        self.callback(v)

    def on_key(self, k):
        if k == "enter":
            self.ok()
        elif k == "esc":
            self.close()
        elif k == "backspace" and self.cur > 0:
            self.value = self.value[:self.cur - 1] + self.value[self.cur:]
            self.cur -= 1
        elif k == "delete":
            self.value = self.value[:self.cur] + self.value[self.cur + 1:]
        elif k == "left":
            self.cur = max(0, self.cur - 1)
        elif k == "right":
            self.cur = min(len(self.value), self.cur + 1)
        elif k == "home":
            self.cur = 0
        elif k == "end":
            self.cur = len(self.value)
        elif k == "ctrl-v":
            t = clip_get().split("\n")[0]
            self.value = self.value[:self.cur] + t + self.value[self.cur:]
            self.cur += len(t)
        elif k == "ctrl-c":
            clip_set(self.value)
        elif printable(k):
            self.value = self.value[:self.cur] + k + self.value[self.cur:]
            self.cur += 1
        else:
            return
        self.redraw()


class Message(Window):
    resizable = False
    icon = "info"
    kbd_buttons = False               # lleva su propio foco (focus_i): Tab y flechas

    def __init__(self, title, text, buttons=None):
        lines = []
        for l in text.split("\n"):
            while len(l) > 84:                  # líneas largas (p. ej. un repr de error): partir
                lines.append(l[:84])
                l = "  " + l[84:]
            lines.append(l)
        opts = buttons or [(tr("Aceptar"), None)]
        widths = [max(100, text_w(label) + 24) for label, fn in opts]   # el texto siempre cabe
        w = max(320, min(720, 40 + FW * max(len(l) for l in lines)), sum(widths) + 8 * len(opts) + 24)
        Window.__init__(self, title, w, 110 + FH * len(lines))
        self.lines = lines
        x = w - 12 - sum(widths) - 8 * len(opts)
        for (label, fn), bw in zip(opts, widths):
            self.add_button(x, self.h - TITLE_H - 44, bw, 28, label, self._mk(fn), fn is not None)
            x += bw + 8

    def _mk(self, fn):
        def act():
            self.close()
            if fn is not None:
                fn()
        return act

    focus_i = 0

    def draw(self, g, active):
        Window.draw(self, g, active)
        if active and self.buttons:
            bx, by, bw, bh = self.buttons[self.focus_i % len(self.buttons)].r
            cx, cy, cw, ch = self.content()
            d_focus(g, cx + bx, cy + by, bw, bh)

    def draw_content(self, g, x, y, w, h):
        for i, line in enumerate(self.lines):
            g.append(("text", x + 16, y + 14 + i * FH, line, T["text"], None))

    def on_key(self, k):
        n = len(self.buttons)
        if k in ("tab", "right") and n:
            self.focus_i = (self.focus_i + 1) % n          # Tab y flechas mueven el foco
            self.redraw()
        elif k == "left" and n:
            self.focus_i = (self.focus_i - 1) % n
            self.redraw()
        elif k in ("enter", " ") and n:
            self.buttons[self.focus_i % n].action()       # Intro/espacio: el botón con foco
        elif k in ("enter", "esc"):
            self.close()


# ------------------------------------------------------------------ menú emergente
class Menu:
    ITEM_H = 26

    def __init__(self, items, x, y, on_pick=None):
        self.items = items                     # [(etiqueta, icono, acción)] o None (separador)
        self.w = 8 + 26 + FW * max(len(i[0]) for i in items if i) + 24
        self.h = 8 + sum(self.ITEM_H if i else 9 for i in items)
        self.x = x
        self.y = y - self.h if y - self.h >= 0 else y
        self.sel = -1

    def rect(self):
        return (self.x, self.y, self.w + SHADOW, self.h + SHADOW)

    def body(self):
        return (self.x, self.y, self.w, self.h)

    def item_at(self, mx, my):
        y = self.y + 4
        for i, it in enumerate(self.items):
            hh = self.ITEM_H if it else 9
            if it and self.x <= mx < self.x + self.w and y <= my < y + hh:
                return i
            y += hh
        return -1

    def draw(self, g):
        x, y, w, h = self.x, self.y, self.w, self.h
        g.append(("rect", x + SHADOW, y + h, w, SHADOW, T["shadow"]))
        g.append(("rect", x + w, y + SHADOW, SHADOW, h - SHADOW, T["shadow"]))
        g.append(("rect", x, y, w, h, T["menu"]))
        g.append(("frame", x, y, w, h, T["btn_edge"], 1))
        yy = y + 4
        for i, it in enumerate(self.items):
            if it is None:
                g.append(("rect", x + 8, yy + 4, w - 16, 1, T["line"]))
                yy += 9
                continue
            label, icon, act = it
            if i == self.sel:
                g.append(("rect", x + 3, yy, w - 6, self.ITEM_H, T["accent"]))
            col = T["accent_text"] if i == self.sel else T["text"]
            if icon:
                g.append(("bitmap", x + 8, yy + 5, ICONS[icon][0], ICONS[icon][1], 1))
            g.append(("text", x + 32, yy + 3, label, col, None))
            yy += self.ITEM_H

    def move_sel(self, d):
        n = len(self.items)
        i = self.sel
        for _ in range(n):
            i = (i + d) % n
            if self.items[i]:
                self.sel = i
                return


# ------------------------------------------------------------------ gestor de ventanas
class WM:
    def __init__(self, info):
        self.W = info["width"]
        self.H = info["height"]
        self.info = info
        self.wins = []
        self.dmg = []
        self.running = True
        self.exit_code = 0
        self.menu = None
        self.drag = None                     # (modo, ventana, dx, dy, rect inicial)
        self.snap = None                     # zona de encaje durante un arrastre
        self.ghost = None                    # contorno de la ventana que se mueve (modo contorno)
        self.task_more = None                # botón "+N" de la barra: (rect, ventanas que no caben)
        self.broken = []                     # ventanas que fallaron: (ventana, excepción, dónde)
        self.wall = None
        self.wall_band = None                # 5.0.0: franja del día del fondo «según la hora»
        self.anim = []                       # 5.0.0: contornos que faltan de una animación
        self.anim_at = 0
        self.mx = self.W // 2
        self.my = self.H // 2
        self.buttons = 0
        self.keys = KeyParser()
        self.last_click = (0, None)
        self.desk_sel = -1
        self.icons = []
        self.clock_text = ""
        self.task_rects = []
        self.focus_icons = False
        self.notice = ""
        self.toasts = []                     # [texto, hasta_ms]
        self.load_wallpaper()
        self.ev_time = 0
        self.last_up = -10000
        # 2.0 (G5): escritorios virtuales. self.wins es siempre la lista del escritorio activo.
        self.desks = [[] for _ in range(DESKS)]
        self.desk = 0
        self.wins = self.desks[0]
        self.desk_rects = []
        self.server = None                   # DesktopServer (LOOK_API 2), lo crea look.py
        self.bus = None                      # avisos del bus de eventos (G6)
        self.notes = []                      # [(tema, texto)] de esta sesión
        self.unread = 0                      # avisos sin mirar (avisos tranquilos)
        self.latched = []                    # teclas fijas enganchadas (Ctrl, Alt, Mayús)
        self.kbd_poll_at = 0                 # próxima consulta a kbdopts (0: ya; None: no hay PS/2)
        self.update_data = None              # última versión nueva anunciada (uc.update.available)
        self.badge_rect = None

    # ---------------------------------------------------------- ventanas
    def place_key(self, win):
        return "ventana.%s.%dx%d" % (win.icon, win.w0, win.h0)

    def remember_place(self, win):
        """5.0.0: al cerrar una ventana que la persona movió o cambió de tamaño, su sitio se guarda
        por tipo de ventana (icono y tamaño de fábrica) y la próxima se abre ahí."""
        if not win.placed or win.maximized or win.snapped or SETTINGS.get("recordar_sitio") == "no":
            return
        SETTINGS[self.place_key(win)] = "%d,%d,%d,%d" % (win.x, win.y, win.w, win.h)
        save_settings()

    def add(self, win, x=None, y=None):
        win.wm = self
        win.w0, win.h0 = win.w, win.h
        n = len(self.wins)
        win.w = min(win.w, self.W - 20)
        win.h = min(win.h, self.H - TASK_H - 20)
        # en cascada alrededor del centro; si apenas cabe, centrada (en 800x600 no se pega a la esquina)
        shift = 24 * (n % 6) - 60
        room_x, room_y = self.W - win.w, self.H - TASK_H - win.h
        if x is None:
            x = room_x // 2 if room_x < 160 else max(0, min(room_x - 10, room_x // 2 + shift))
        if y is None:
            y = room_y // 2 if room_y < 160 else max(0, min(room_y - 10, room_y // 2 + shift))
        win.x, win.y = max(0, x), max(0, y)
        saved = SETTINGS.get(self.place_key(win)) if SETTINGS.get("recordar_sitio") != "no" else None
        if saved:
            try:
                px, py, pw, ph = [int(v) for v in saved.split(",")]
                if win.resizable:
                    win.w = max(win.min_w, min(pw, self.W - 20))
                    win.h = max(win.min_h, min(ph, self.H - TASK_H - 20))
                win.x = max(0, min(px, self.W - win.w))
                win.y = max(0, min(py, self.H - TASK_H - win.h))
            except ValueError:
                pass
        win.rect0 = win.rect()
        self.animate(self.small_rect(win.rect()), win.rect())
        self.wins.append(win)
        self.damage_box(win.rect())
        self.damage(self.taskbar_rect())
        win.on_resize()
        return win

    def all_wins(self):
        out = []
        for d in self.desks:
            out.extend(d)
        return out

    def close_any(self, win):
        """Cierra una ventana aunque esté en otro escritorio."""
        for d in self.desks:
            if win in d and d is not self.wins:
                if win.on_close():
                    d.remove(win)
                return
        self.close(win)

    def switch_desk(self, n):
        if not 0 <= n < DESKS or n == self.desk:
            return
        self.close_menu()
        self.drag = None
        self.desk = n
        self.wins = self.desks[n]
        SETTINGS["desk"] = str(n)
        self.damage_all()

    def move_to_desk(self, win, n):
        if win in self.wins and 0 <= n < DESKS and n != self.desk:
            self.wins.remove(win)
            self.desks[n].append(win)
            self.damage_box(win.rect())
            self.damage(self.taskbar_rect())

    def show_notes(self):
        p = None
        for w in self.all_wins():
            if isinstance(w, NotifyPanel):
                p = w
        if p is None or p not in self.wins:
            self.add(NotifyPanel())
        else:
            self.focus(p)

    def open_launcher(self):
        for w in self.wins:
            if isinstance(w, Launcher):
                self.focus(w)
                return
        self.add(Launcher())

    def note(self, topic, text):
        self.notes.append((topic, text))
        del self.notes[:-100]
        if note_source(topic) in silenced_sources():
            pass                                # 5.0.0: silenciado: queda en el panel, sin más
        elif acc("avisos_tranquilos"):
            self.unread += 1                    # nada salta encima: solo la marca de la barra
            self.damage(self.taskbar_rect())
        else:
            self.toast(text, 5000)
        for w in self.wins:
            if isinstance(w, NotifyPanel):
                w.redraw()

    def poll_bus(self):
        if self.bus is None:
            return False
        got = False
        while True:
            try:
                ev = chan_recv(self.bus)
            except EOFError:
                close(self.bus)
                self.bus = None
                return got
            except OSError:
                return got
            got = True
            if type(ev) is dict and ev.get("topic") == "uc.update.available":
                d = ev.get("data") if type(ev.get("data")) is dict else {}
                self.update_data = d
                self.notes.append((ev["topic"], update_note(d)))
                if acc("avisos_tranquilos"):
                    self.unread += 1            # se ve en la barra; nada salta encima
                    self.damage(self.taskbar_rect())
                else:
                    show_update(self, d)        # aviso grande con botones
                continue
            if type(ev) is dict and "topic" in ev:
                d = ev.get("data")
                text = d.get("text") if type(d) is dict and "text" in d else None
                if text is None:
                    t = ev["topic"]
                    dd = d if type(d) is dict else {}
                    text = {"uc.reboot.required": tr("PyOS %s preparado: reinicia para usarlo") % dd.get("version", "?"),
                            "uc.update.failed": tr("La actualización no se confirmó: se volvió a la versión anterior"),
                            "sys.service.failed": tr("El servicio %s ha fallado") % dd.get("name", "?")
                            }.get(t, "%s: %s" % (t, d))
                self.note(ev["topic"], str(text))

    def close(self, win):
        if win not in self.wins or not win.on_close():
            return
        self.remember_place(win)
        self.animate(win.rect(), self.small_rect(win.rect()))
        self.wins.remove(win)
        self.damage_box(win.rect())
        self.damage(self.taskbar_rect())
        if self.drag and self.drag[1] is win:
            self.drag = None
        top = self.top()
        if top is not None:
            self.damage(top.rect())

    def top(self):
        for w in reversed(self.wins):
            if not w.minimized:
                return w
        return None

    def focus(self, win):
        old = self.top()
        if win in self.wins:
            self.wins.remove(win)
            self.wins.append(win)
        win.minimized = False
        if old is not None and old is not win:
            self.damage(old.rect())
        self.damage_box(win.rect())
        self.damage(self.taskbar_rect())

    # 5.0.0 (función 19): animaciones cortas al abrir, cerrar y minimizar: un contorno que crece o
    # se encoge en 4 pasos (unos 120 ms). Cuestan lo que el contorno al mover (cuatro tiras por
    # paso) y no salen con «Reducir movimiento» ni con animaciones=no.
    ANIM_STEPS = 4
    ANIM_MS = 30

    def animations(self):
        return SETTINGS.get("animaciones", "si") != "no" and not acc("movimiento")

    def animate(self, a, b):
        if not self.animations() or self.drag is not None:
            return
        n = self.ANIM_STEPS
        self.anim = [tuple(a[k] + (b[k] - a[k]) * i // n for k in range(4)) for i in range(1, n + 1)]
        self.anim_at = 0

    def stop_anim(self):
        if self.anim:
            self.anim = []
            self.set_ghost(None)

    def anim_step(self, now):
        if not self.anim or now < self.anim_at or self.drag is not None:
            return bool(self.anim)
        r = self.anim.pop(0)
        self.set_ghost(r if self.anim else None)
        self.anim_at = now + self.ANIM_MS
        return True

    def small_rect(self, r):
        x, y, w, h = r
        return (x + w // 2 - w // 8, y + h // 2 - h // 8, max(8, w // 4), max(8, h // 4))

    def minimize(self, win):
        self.animate(win.rect(), (self.W // 2 - 40, self.H - TASK_H - 8, 80, 8))
        win.minimized = True
        self.damage_box(win.rect())
        self.damage(self.taskbar_rect())
        top = self.top()
        if top is not None:
            self.damage(top.rect())

    def apply_display(self):
        """Aplica la escala de la interfaz y el tamaño del cursor (Accesibilidad) sin salir de
        LOOK. Devuelve None o el motivo por el que no se pudo."""
        opts = {"zoom": SETTINGS.get("zoom", "1"), "cursor": int(SETTINGS.get("cursor", "1"))}
        try:
            info = gfx_open(opts)
        except OSError as e:
            return str(e)
        self.info = info
        self.W, self.H = info["width"], info["height"]
        for d in self.desks:
            for w in d:
                if w.maximized:
                    w.x, w.y, w.w, w.h = 0, 0, self.W - SHADOW, self.H - TASK_H - SHADOW
                else:
                    w.w = max(min(w.min_w, self.W - 20), min(w.w, self.W - 20))
                    w.h = max(min(w.min_h, self.H - TASK_H - 20), min(w.h, self.H - TASK_H - 20))
                    w.x = max(0, min(w.x, self.W - w.w))
                    w.y = max(0, min(w.y, self.H - TASK_H - w.h))
                w.on_resize()
        self.mx, self.my = min(self.mx, self.W - 1), min(self.my, self.H - 1)
        self.icons = desktop_icons(self)
        self.load_wallpaper()
        self.damage_all()
        return None

    def toggle_max(self, win):
        self.damage_box(win.rect())
        if win.maximized:
            win.x, win.y, win.w, win.h = win.saved
            win.maximized = False
        else:
            win.saved = win.rect()
            win.x, win.y, win.w, win.h = 0, 0, self.W - SHADOW, self.H - TASK_H - SHADOW
            win.maximized = True
        win.on_resize()
        self.damage_box(win.rect())

    def find(self, cls):
        for w in self.wins:
            if isinstance(w, cls):
                return w
        return None

    def message(self, title, text, buttons=None, default=0):
        """default: botón con el foco al abrir (Intro lo pulsa). En avisos que pueden hacer
        perder trabajo conviene que sea el seguro (Cancelar)."""
        m = Message(title, text, buttons)
        m.focus_i = default
        return self.add(m)

    # ---------------------------------------------------------- daños y dibujo
    def damage(self, r):
        r = rinter(r, (0, 0, self.W, self.H))
        if r is not None:
            self.dmg.append(r)

    def damage_box(self, r):
        """Daña un rectángulo opaco con sombra como 3 piezas: el cuerpo (que tapa todo lo de
        debajo y permite saltarse el escritorio y las ventanas inferiores) y las dos tiras de sombra."""
        x, y, w, h = r
        self.damage((x, y, w, h))
        self.damage((x + w, y, SHADOW, h + SHADOW))
        self.damage((x, y + h, w, SHADOW))

    def damage_move(self, old, new):
        """Una ventana pasa de `old` a `new`: se daña la nueva (la ventana tapa lo de debajo)
        y solo lo que queda al descubierto de la vieja, con su sombra."""
        self.damage_box(new)
        ox, oy, ow, oh = old
        for piece in rsub((ox, oy, ow + SHADOW, oh + SHADOW), new):
            self.damage(piece)

    def damage_all(self):
        self.dmg = [(0, 0, self.W, self.H)]

    def taskbar_rect(self):
        return (0, self.H - TASK_H, self.W, TASK_H)

    def _regions(self):
        rs = self.dmg
        self.dmg = []
        if not rs:
            return []
        rs.sort(key=lambda r: r[2] * r[3], reverse=True)
        out = []
        for r in rs:
            # Se funden solo si la unión no añade mucha superficie que no estaba dañada:
            # el menú y la barra de tareas se tocan, pero su unión es medio escritorio.
            changed = True
            while changed:
                changed = False
                for i in range(len(out)):
                    o = out[i]
                    u = runion(o, r)
                    it = rinter(o, r)
                    if it is not None and it[2] * it[3] * 2 >= min(o[2] * o[3], r[2] * r[3]):
                        r = u
                        out.pop(i)
                        changed = True
                        break
                    if u[2] * u[3] == o[2] * o[3]:       # ya contenida
                        r = o
                        out.pop(i)
                        changed = True
                        break
            out.append(r)
            if len(out) > 12:
                big = out[0]
                for o in out[1:]:
                    big = runion(big, o)
                out = [big]
        return out

    def flush(self):
        regions = self._regions()
        if not regions:
            return
        g = []
        for reg in regions:
            n = len(g)
            g.append(("clip",) + reg)
            self.draw_region(g, reg)
            # 5.0.0: una ventana con imagen (Paint, Imágenes, un fondo) la manda entera en cada
            # región dañada. Con muchas tiras (contorno, animaciones) eso eran varias copias de la
            # imagen a la vez en memoria; si esta región lleva imagen se envía ya. Cada región
            # empieza con su «clip»: enviarla aparte pinta lo mismo.
            for k in range(n, len(g)):
                if g[k][0] == "image":
                    g.append(("noclip",))
                    gfx_draw(resolve_clips(g))
                    g = []
                    break
        if g:
            g.append(("noclip",))
            gfx_draw(resolve_clips(g))

    def draw_region(self, g, reg):
        top = self.top()
        tb = self.taskbar_rect()
        only_bar = reg[1] >= tb[1]                  # la barra tapa a todo lo demás
        # oclusión: la ventana más alta que cubre toda la región tapa al escritorio y a las de debajo
        first = -1
        if self.menu is not None and not only_bar:
            mx, my, mw, mh = self.menu.body()
            if mx <= reg[0] and my <= reg[1] and mx + mw >= reg[0] + reg[2] and my + mh >= reg[1] + reg[3]:
                self.menu.draw(g)                  # el menú tapa toda la región
                return
        if not only_bar:
            i = len(self.wins) - 1
            while i >= 0 and first < 0:
                w = self.wins[i]
                if not w.minimized:
                    x, y, ww, hh = w.rect()
                    if x <= reg[0] and y <= reg[1] and x + ww >= reg[0] + reg[2] and y + hh >= reg[1] + reg[3]:
                        first = i
                i -= 1
            if first < 0:
                first = 0
                self.draw_desktop(g, reg)
        shown = self.wins[first:]
        if acc("concentracion") and top is not None:
            shown = [top] if top in shown else []     # modo concentración: solo la ventana activa
        for w in ([] if only_bar else shown):
            if not w.minimized and rinter(w.outer(), reg) is not None:
                n = len(g)
                try:
                    w.draw(g, w is top)
                except Exception as e:
                    del g[n:]                   # lo que dibujó a medias, fuera
                    self.broken.append((w, e, tr("al dibujar")))
        if rinter(self.taskbar_rect(), reg) is not None:
            self.draw_taskbar(g)
        if self.menu is not None and rinter(self.menu.rect(), reg) is not None:
            self.menu.draw(g)
        if self.toasts:
            self.draw_toasts(g, reg)
        if self.snap is not None:
            g.append(("frame",) + self.snap_inner(self.snap) + (T["accent"], 3))
        if self.ghost is not None:
            g.append(("frame",) + self.ghost + (T["accent"], 3))

    def load_wallpaper(self):
        """Fondo de imagen: se escala por un entero hasta cubrir el escritorio y se centra."""
        self.wall = None
        self.wall_band = None
        p = SETTINGS.get("wallpaper", "")
        if not p:
            return
        if p.startswith("dinamico:"):              # 5.0.0: según la hora del día
            name = dinamico_de_ajuste(p)
            if not name:
                self.notice = tr("fondo de escritorio: %s") % p
                return
            self.wall_band = franja(local_hour())
            H = self.H - TASK_H
            r = FONDOS_RES
            w, h, px = capas_render(DINAMICOS[name][1][self.wall_band], -(-self.W // r), -(-H // r))
            self.wall = (0, 0, w, h, bytes(px), r)
            return
        if p.startswith("fondo:"):                 # 3.1.0: uno de los fondos incluidos
            n = fondo_de_ajuste(p)
            if not n:
                self.notice = tr("fondo de escritorio: %s") % p
                return
            H = self.H - TASK_H
            r = FONDOS_RES
            w, h, px = fondo_render(n, -(-self.W // r), -(-H // r))
            self.wall = (0, 0, w, h, bytes(px), r)
            return
        try:
            w, h, px = load(p)
        except (OSError, ValueError) as e:
            self.notice = tr("fondo de escritorio: %s") % e
            return
        H = self.H - TASK_H
        k = 1
        while w // k > 2 * self.W or h // k > 2 * H:
            k += 1
        if k > 1:
            w, h, px = shrink(w, h, px, k)
        s = min(16, max(1, -(-self.W // w), -(-H // h)))
        self.wall = ((self.W - w * s) // 2, (H - h * s) // 2, w, h, bytes(px), s)

    def set_wallpaper(self, path):
        SETTINGS["wallpaper"] = path
        save_settings()
        self.load_wallpaper()
        self.damage_all()

    def draw_desktop(self, g, reg):
        H = self.H - TASK_H
        if self.wall is not None:
            g.append(("clip_push", 0, 0, self.W, H))
            g.append(("image",) + self.wall)
            g.append(("clip_pop",))
        else:
            g.append(("vgrad", reg[0], 0, reg[2], H, T["desk1"], T["desk2"]))
        if acc("concentracion"):
            return                              # escritorio limpio: ni iconos ni logotipo
        lw = 6 * len(LOGO[0])
        lx = self.W - lw - 40
        ly = H - 6 * len(LOGO) - 50
        if rinter((lx, ly, lw, 6 * len(LOGO) + 30), reg) is not None:
            g.append(("bitmap", lx, ly, LOGO, {"#": T["logo"]}, 6))
            vs = tr("LOOK  v") + uname()[2]     # 3.0: la versión del sistema que corre
            g.append(("text", lx + lw - text_w(vs), ly + 6 * len(LOGO) + 8, vs, T["logo"], None))
        for i, (label, icon, fn) in enumerate(self.icons):
            r = self.icon_rect(i)
            if rinter(r, reg) is None:
                continue
            x, y, w, h = r
            if i == self.desk_sel:
                g.append(("rect", x + 2, y + 2, w - 4, h - 4, T["accent"]))
            g.append(("bitmap", x + (w - 32) // 2, y + 8, ICONS[icon][0], ICONS[icon][1], 2))
            for j, s in enumerate(icon_label_lines(label, ICON_COL - 4)):
                ty = y + 46 + j * (FH - 2)
                g.append(("text", x + (w - FW * len(s)) // 2 + 1, ty + 1, s, 0x000000, None))
                g.append(("text", x + (w - FW * len(s)) // 2, ty, s, 0xFFFFFF, None))

    def icon_rect(self, i):
        per_col = max(1, (self.H - TASK_H - 16) // ICON_GRID)
        return (12 + (i // per_col) * ICON_COL, 12 + (i % per_col) * ICON_GRID, ICON_COL - 8, ICON_GRID - 8)

    def draw_taskbar(self, g):
        y = self.H - TASK_H
        g.append(("rect", 0, y, self.W, TASK_H, T["task"]))
        g.append(("rect", 0, y, self.W, 1, T["task_on"]))
        on = self.menu is not None and self.menu.kind == "start"
        g.append(("rect", 4, y + 4, 92, TASK_H - 8, T["task_on"] if on else T["start"]))
        g.append(("bitmap", 10, y + 9, ICONS["pyos"][0], ICONS["pyos"][1], 1))
        g.append(("text", 32, y + 7, "PyOS", 0xFFFFFF if not on else T["task_text"], None))
        x = 104
        top = self.top()
        self.task_rects = []
        avail = self.W - x - 110
        n = max(1, len(self.wins))
        bw = max(60, min(200, avail // n - 4))
        fit = len(self.wins) if n * (bw + 4) <= avail + 4 else max(0, (avail - 48) // (bw + 4))
        self.task_more = None
        for k, w in enumerate(self.wins):
            if k >= fit:
                # las que no caben: un botón "+N" que abre su lista
                r = (x, y + 4, 44, TASK_H - 8)
                self.task_more = (r, self.wins[k:])
                g.append(("rect", r[0], r[1], r[2], r[3], T["task_btn"]))
                s = "+%d" % (len(self.wins) - k)
                g.append(("text", x + (44 - FW * len(s)) // 2, y + 7, s, T["task_text"], None))
                break
            r = (x, y + 4, bw, TASK_H - 8)
            self.task_rects.append((r, w))
            g.append(("rect", r[0], r[1], r[2], r[3], T["task_on"] if w is top else T["task_btn"]))
            if w is top:
                g.append(("rect", r[0], r[1] + r[3] - 2, r[2], 2, T["start"]))
            g.append(("bitmap", x + 6, y + 9, ICONS.get(w.icon, ICONS["app"])[0], ICONS.get(w.icon, ICONS["app"])[1], 1))
            g.append(("text", x + 26, y + 7, clip_text(w.title, bw - 30),
                      T["task_text"] if not w.minimized else T["muted"], None))
            x += bw + 4
        self.clock_text = clock_str()
        g.append(("text", self.W - 8 - FW * len(self.clock_text), y + 7, self.clock_text, T["task_text"], None))
        # avisos tranquilos: marca con el número de avisos sin mirar (clic: abre el panel)
        self.badge_rect = None
        if self.unread:
            s = trn(self.unread, "%d aviso", "%d avisos") % self.unread
            bw = text_w(s) + 16
            bx = self.W - 20 - FW * len(self.clock_text) - bw
            self.badge_rect = (bx, y + 4, bw, TASK_H - 8)
            g.append(("rect", bx, y + 4, bw, TASK_H - 8, T["accent"]))
            g.append(("text", bx + 8, y + 7, s, T["accent_text"], None))
        # teclas fijas: qué modificadores esperan a la próxima tecla (si no, no se ve nada)
        if self.latched:
            s = " + ".join(latched_label(m) for m in self.latched) + " +"
            bw = text_w(s) + 16
            right = self.badge_rect[0] if self.badge_rect else self.W - 12 - FW * len(self.clock_text)
            bx = right - 8 - bw
            g.append(("rect", bx, y + 4, bw, TASK_H - 8, T["start"]))
            g.append(("text", bx + 8, y + 7, s, 0xFFFFFF, None))
        # escritorios virtuales (G5): cuatro marcas dentro del botón PyOS (la del activo, rellena);
        # un clic en una marca cambia de escritorio. Alt+1..4 también.
        self.desk_rects = []
        for i in range(DESKS):
            r = (64 + i * 8, y + 4, 8, TASK_H - 8)
            self.desk_rects.append(r)
            g.append(("rect", 65 + i * 8, y + TASK_H - 11, 5, 5,
                      0xFFFFFF if i == self.desk else T["task_btn"]))
        if self.notice:
            g.append(("text", self.W - 16 - FW * (len(self.clock_text) + len(self.notice)), y + 7,
                      self.notice, T["start"], None))

    # ---------------------------------------------------------- avisos
    def toast_rect(self, i):
        w = 340
        return (self.W - w - 10, self.H - TASK_H - 10 - (i + 1) * 50, w, 44)

    def toast(self, text, ms=3500):
        """Aviso breve abajo a la derecha (como una notificación)."""
        if len(self.toasts) >= 4:
            self.damage(self.toast_rect(0))
            self.toasts.pop(0)
            for i in range(len(self.toasts) + 1):
                self.damage(self.toast_rect(i))
        # con "los avisos no desaparecen solos" se quedan hasta que se pulsan
        self.toasts.append([text, uptime_ms() + (10 ** 12 if acc("avisos_fijos") else ms)])
        self.damage(self.toast_rect(len(self.toasts) - 1))

    def draw_toasts(self, g, reg):
        for i, (text, until) in enumerate(self.toasts):
            r = self.toast_rect(i)
            if rinter(r, reg) is None:
                continue
            x, y, w, h = r
            g.append(("rect", x + SHADOW, y + SHADOW, w, h, T["shadow"]))
            g.append(("rect", x, y, w, h, T["win"]))
            g.append(("rect", x, y, 4, h, T["accent"]))
            g.append(("frame", x, y, w, h, T["btn_edge"], 1))
            lines = text.split("\n")
            for j, l in enumerate(lines[:2]):
                g.append(("text", x + 14, y + 4 + j * FH if len(lines) > 1 else y + 12, clip_text(l, w - 34),
                          T["text"], None))
            if acc("avisos_fijos"):             # se cierra con un clic: que se vea dónde
                g.append(("text", x + w - 16, y + 4, "x", T["muted"], None))

    def toast_at(self, x, y):
        for i in range(len(self.toasts)):
            if rin(self.toast_rect(i), x, y):
                return i
        return -1

    def dismiss_toast(self, i):
        for j in range(len(self.toasts)):
            self.damage(self.toast_rect(j))
        del self.toasts[i]

    # ---------------------------------------------------------- entrada
    def open_menu(self, menu, kind):
        self.close_menu()
        menu.kind = kind
        self.menu = menu
        self.damage_box(menu.body())
        self.damage(self.taskbar_rect())

    def task_menu(self, w, x, y):
        def act(f):
            def g():
                f(w)
            return g
        items = [(tr("Restaurar") if w.minimized else tr("Minimizar"), "app",
                  act(self.focus if w.minimized else self.minimize))]
        if w.resizable:
            items.append((tr("Restaurar tamaño") if w.maximized else tr("Maximizar"), "app", act(self.toggle_max)))
        def mover(n):
            def g():
                self.move_to_desk(w, n)
            return g
        items += [(tr("Mover al escritorio %d") % (n + 1), "app", mover(n))
                  for n in range(DESKS) if n != self.desk]
        items += [None, (tr("Cerrar"), "power", act(self.close))]
        m = Menu(items, x, self.H - TASK_H)
        m.x = min(x, self.W - m.w - SHADOW)
        self.open_menu(m, "ctx")

    def popup(self, items, x, y):
        """Menú contextual bajo el puntero (o encima si no cabe)."""
        m = Menu(items, x, y)
        H = self.H - TASK_H
        m.y = y if y + m.h <= H else max(0, y - m.h)
        m.x = min(x, self.W - m.w - SHADOW)
        self.open_menu(m, "ctx")

    def close_menu(self):
        if self.menu is not None:
            self.damage_box(self.menu.body())
            self.damage(self.taskbar_rect())
            self.menu = None

    def handle_mouse(self, evs):
        for ev in evs:
            x, y, b = ev[0], ev[1], ev[2]
            # el doble clic se mide con la hora del kernel (cuando llegó el paquete del ratón),
            # no con la de proceso: así no depende de lo cargado que vaya LOOK
            self.ev_time = ev[3] if len(ev) > 3 else uptime_ms()
            prev = self.buttons
            self.mx, self.my = x, y
            dz = ev[4] if len(ev) > 4 else 0
            if dz:
                self.on_wheel(x, y, dz)
                if b == prev:
                    continue                    # solo rueda: no es un movimiento (no toca el hover)
            if b & 1 and not prev & 1:
                self.on_down(x, y, b)
            elif prev & 1 and not b & 1:
                self.on_up(x, y, b)
            elif b & 1:
                self.on_drag(x, y, b)
            elif self.menu is not None:
                i = self.menu.item_at(x, y)
                if i != self.menu.sel:
                    self.menu.sel = i
                    self.damage_box(self.menu.body())
            else:
                self.update_hover(x, y)
            if b & 2 and not prev & 2:
                self.on_right(x, y)
            self.buttons = b

    def on_wheel(self, x, y, dz):
        if self.menu is not None:
            self.menu.move_sel(1 if dz > 0 else -1)
            self.damage_box(self.menu.body())
            return
        w = self.win_at(x, y)
        if w is None:
            return
        cx, cy, cw, ch = w.content()
        if rin((cx, cy, cw, ch), x, y):
            w.mouse("wheel", x - cx, y - cy, dz)

    hover = None                       # (ventana, botón) bajo el puntero

    def update_hover(self, x, y):
        h = None
        w = self.win_at(x, y)
        if acc("movimiento"):
            w = None                            # reducir movimiento: nada cambia al pasar el ratón
        if w is not None and w.buttons:
            cx, cy, cw, ch = w.content()
            for b in w.buttons:
                if b.enabled and rin(b.r, x - cx, y - cy):
                    h = (w, b)
                    break
        old = self.hover
        if (old is None) != (h is None) or (old is not None and (old[0] is not h[0] or old[1] is not h[1])):
            self.hover = h
            for it in (old, h):
                if it is not None and it[0] in self.wins:
                    cx, cy, cw, ch = it[0].content()
                    bx, by, bw, bh = it[1].r
                    self.damage((cx + bx, cy + by, bw, bh))

    def win_at(self, x, y):
        for w in reversed(self.wins):
            if not w.minimized and rin(w.rect(), x, y):
                return w
        return None

    def on_down(self, x, y, b):
        now = self.ev_time
        if self.menu is not None:
            if rin(self.menu.rect(), x, y):
                return
            self.close_menu()
            if y >= self.H - TASK_H and x < 100:
                return                          # el clic en PyOS cerraba el menú
        if y >= self.H - TASK_H:
            if self.badge_rect is not None and rin(self.badge_rect, x, y):
                self.unread = 0
                self.damage(self.taskbar_rect())
                self.show_notes()
                return
            self.on_taskbar(x, y)
            return
        ti = self.toast_at(x, y) if self.toasts else -1
        if ti >= 0:
            self.dismiss_toast(ti)
            return
        w = self.win_at(x, y)
        if w is None:
            i = -1
            for j in range(len(self.icons)):
                if rin(self.icon_rect(j), x, y):
                    i = j
            if i != self.desk_sel:
                if self.desk_sel >= 0:
                    self.damage(self.icon_rect(self.desk_sel))
                self.desk_sel = i
                if i >= 0:
                    self.damage(self.icon_rect(i))
            last_t, last_o = self.last_click
            if i >= 0 and (acc("un_clic") or (last_o == ("icon", i) and now - self.last_up < double_ms())):
                self.last_click = (0, None)
                self.icons[i][2]()
            else:
                self.last_click = (now, ("icon", i))
            return
        if w is not self.top():
            self.focus(w)
        for kind, r in w.title_btns():
            if rin(r, x, y):
                self.drag = ("button", w, kind, 0, None)
                return
        if y < w.y + TITLE_H:
            last_t, last_o = self.last_click
            if last_o == ("title", w) and now - self.last_up < double_ms() and w.resizable:
                self.last_click = (0, None)
                self.toggle_max(w)
                return
            self.last_click = (now, ("title", w))
            if not w.maximized:
                self.stop_anim()
                self.drag = ("move", w, x - w.x, y - w.y, None)
                self.snap = None
            return
        if w.resizable and not w.maximized and rin(w.grip(), x, y):
            self.stop_anim()
            self.drag = ("resize", w, x - w.w, y - w.h, None)
            return
        cx, cy, cw, ch = w.content()
        self.drag = ("content", w, 0, 0, None)
        w.mouse("down", x - cx, y - cy, b)
        last_t, last_o = self.last_click
        if last_o == ("content", w) and now - self.last_up < double_ms():
            self.last_click = (0, None)
            w.mouse("double", x - cx, y - cy, b)
        else:
            self.last_click = (now, ("content", w))

    def on_drag(self, x, y, b):
        if self.drag is None:
            return
        mode, w = self.drag[0], self.drag[1]
        if mode == "move":
            if w.snapped and w.saved is not None:
                # al arrastrar una ventana encajada recupera su tamaño, bajo el puntero
                self.damage_box(w.rect())
                ow = w.w
                w.w, w.h = w.saved[2], w.saved[3]
                w.snapped = None
                fx = self.drag[2] * w.w // max(1, ow)
                self.drag = ("move", w, fx, self.drag[3], None)
                w.on_resize()
            zone = self.snap_zone(x, y) if w.resizable else None
            if zone != self.snap:
                if self.snap is not None:
                    self.damage_frame(self.snap_inner(self.snap), 3)
                self.snap = zone
                if zone is not None:
                    self.damage_frame(self.snap_inner(zone), 3)
            nx = min(max(x - self.drag[2], -w.w + 80), self.W - 80)
            ny = min(max(y - self.drag[3], 0), self.H - TASK_H - TITLE_H)
            if self.outline():
                self.set_ghost((nx, ny, w.w, w.h))
            elif (nx, ny) != (w.x, w.y):
                old = w.rect()
                w.x, w.y = nx, ny
                self.damage_move(old, w.rect())
        elif mode == "resize":
            nw = min(max(x - self.drag[2], w.min_w), self.W - w.x)
            nh = min(max(y - self.drag[3], w.min_h), self.H - TASK_H - w.y)
            if self.outline():
                self.set_ghost((w.x, w.y, nw, nh))
            elif (nw, nh) != (w.w, w.h):
                old = w.rect()
                w.w, w.h = nw, nh
                w.on_resize()
                self.damage_move(old, w.rect())
        elif mode == "content":
            cx, cy, cw, ch = w.content()
            w.mouse("drag", x - cx, y - cy, b)

    def on_up(self, x, y, b):
        self.last_up = self.ev_time
        d = self.drag
        self.drag = None
        if self.menu is not None and rin(self.menu.rect(), x, y):
            i = self.menu.item_at(x, y)
            if i >= 0:
                act = self.menu.items[i][2]
                self.close_menu()
                act()
            return
        if d is None:
            return
        mode, w = d[0], d[1]
        if self.ghost is not None and mode in ("move", "resize"):
            # modo contorno: la ventana se coloca al soltar, una sola vez
            gx, gy, gw, gh = self.ghost
            self.set_ghost(None)
            if (gx, gy, gw, gh) != w.rect():
                old = w.rect()
                resized = (gw, gh) != (w.w, w.h)
                w.x, w.y, w.w, w.h = gx, gy, gw, gh
                if resized:
                    w.on_resize()
                self.damage_move(old, w.rect())
        if mode in ("move", "resize") and w.rect() != w.rect0:
            w.placed = True                     # 5.0.0: la ha colocado la persona: se recuerda
        if mode == "button":
            for kind, r in w.title_btns():
                if kind == d[2] and rin(r, x, y):
                    if kind == "close":
                        self.close(w)
                    elif kind == "max":
                        self.toggle_max(w)
                    else:
                        self.minimize(w)
        elif mode == "content":
            cx, cy, cw, ch = w.content()
            w.mouse("up", x - cx, y - cy, b)
        elif mode == "move" and self.snap is not None:
            zone = self.snap
            self.damage_frame(self.snap_inner(zone), 3)
            self.snap = None
            if zone == "max":
                self.toggle_max(w)
            else:
                self.damage_box(w.rect())
                if not w.snapped:
                    w.saved = w.rect()
                w.x, w.y, w.w, w.h = self.snap_rect(zone)
                w.w -= SHADOW
                w.h -= SHADOW
                w.snapped = zone
                w.on_resize()
                self.damage_box(w.rect())

    # movimiento con contorno
    def outline(self):
        """Contorno al mover/redimensionar: en un framebuffer real (UEFI) mover el contenido
        obliga a volver a pintar la ventana entera en cada paso; el contorno cuesta 4 tiras."""
        m = SETTINGS.get("mover", "auto")
        if acc("movimiento"):
            return True
        if m == "auto":
            return self.info.get("adapter", "") != "framebuffer en memoria"
        return m == "contorno"

    def damage_frame(self, r, t):
        x, y, w, h = r
        self.damage((x, y, w, t))
        self.damage((x, y + h - t, w, t))
        self.damage((x, y + t, t, h - 2 * t))
        self.damage((x + w - t, y + t, t, h - 2 * t))

    def set_ghost(self, r):
        if r == self.ghost:
            return
        if self.ghost is not None:
            self.damage_frame(self.ghost, 3)
        self.ghost = r
        if r is not None:
            self.damage_frame(r, 3)

    def snap_inner(self, zone):
        sx, sy, sw, sh = self.snap_rect(zone)
        return (sx + 4, sy + 4, sw - 8, sh - 8)

    # encaje de ventanas en los bordes
    def snap_zone(self, x, y):
        if y <= 1:
            return "max"
        if x <= 1 or x >= self.W - 2:
            side = "l" if x <= 1 else "r"
            H = self.H - TASK_H
            c = min(40, H // 12)                        # 5.0.0: esquinas -> cuartos (solo la
            if y < c:                                   # esquina de verdad, como en Windows: el
                return "t" + side                       # resto del borde sigue siendo media)
            if y > H - c:
                return "b" + side
            return "left" if side == "l" else "right"
        return None

    def snap_rect(self, zone):
        H = self.H - TASK_H
        half = self.W // 2
        hh = H // 2
        if zone == "left":
            return (0, 0, half, H)
        if zone == "right":
            return (half, 0, self.W - half, H)
        if zone in ("tl", "tr", "bl", "br"):            # 5.0.0: cuartos
            x = 0 if zone[1] == "l" else half
            y = 0 if zone[0] == "t" else hh
            return (x, y, half if zone[1] == "l" else self.W - half, hh if zone[0] == "t" else H - hh)
        return (0, 0, self.W, H)

    # 5.0.0: Super+flechas. De una mitad a un cuarto y vuelta; Super+abajo desde la ventana normal
    # la minimiza; Super+arriba, maximiza. Las ventanas sin tamaño variable no se encajan.
    SNAP_KEYS = {"left": {None: "left", "max": "left", "right": None, "tr": "tl", "br": "bl"},
                 "right": {None: "right", "max": "right", "left": None, "tl": "tr", "bl": "br"},
                 "up": {None: "max", "left": "tl", "right": "tr", "bl": "left", "br": "right"},
                 "down": {"max": None, None: "min", "left": "bl", "right": "br", "tl": "left", "tr": "right"}}

    def snap_key(self, win, d):
        cur = "max" if win.maximized else win.snapped
        nxt = self.SNAP_KEYS[d].get(cur, cur)
        if nxt == cur:
            return
        if nxt == "min":
            self.minimize(win)
            return
        if not win.resizable and nxt is not None:
            return
        self.set_zone(win, nxt)

    def set_zone(self, win, zone):
        self.damage_box(win.rect())
        if win.maximized:
            self.toggle_max(win)                          # vuelve a su tamaño (y a saved)
            self.damage_box(win.rect())
        if zone is None:
            if win.snapped and win.saved is not None:
                win.x, win.y, win.w, win.h = win.saved
            win.snapped = None
        elif zone == "max":
            if win.snapped and win.saved is not None:
                win.x, win.y, win.w, win.h = win.saved
                win.snapped = None
            self.toggle_max(win)
        else:
            if not win.snapped:
                win.saved = win.rect()
            win.x, win.y, win.w, win.h = self.snap_rect(zone)
            win.w -= SHADOW
            win.h -= SHADOW
            win.snapped = zone
        win.on_resize()
        self.damage_box(win.rect())

    def on_right(self, x, y):
        if y >= self.H - TASK_H:
            for r, w in self.task_rects:
                if rin(r, x, y):
                    self.task_menu(w, x, y)
            return
        w = self.win_at(x, y)
        if w is None:
            self.open_menu(Menu(desktop_menu_items(self), x, y + Menu.ITEM_H * 6), "ctx")
            return
        if w is not self.top():
            self.focus(w)
        cx, cy, cw, ch = w.content()
        if rin((cx, cy, cw, ch), x, y):
            w.mouse("right", x - cx, y - cy, 2)

    def on_taskbar(self, x, y):
        for i, r in enumerate(self.desk_rects):
            if rin(r, x, y):
                self.switch_desk(i)
                return
        if x < 100:
            self.open_menu(Menu(start_menu_items(self), 4, self.H - TASK_H), "start")
            return
        if x >= self.W - 120:
            c = self.find(Calendar)
            if c is not None and c is self.top():
                self.close(c)
            elif c is not None:
                self.focus(c)
            else:
                c = Calendar()
                self.add(c, self.W - c.w - 8, self.H - TASK_H - c.h - 6)
            return
        for r, w in self.task_rects:
            if rin(r, x, y):
                if w is self.top():
                    self.minimize(w)
                else:
                    self.focus(w)
                return
        if self.task_more is not None and rin(self.task_more[0], x, y):
            def pick(w):
                def f():
                    self.focus(w)
                return f
            items = [(clip_text(w.title, 300), w.icon if w.icon in ICONS else "app", pick(w))
                     for w in self.task_more[1]]
            m = Menu(items, x, self.H - TASK_H)
            m.x = min(x, self.W - m.w - SHADOW)
            self.open_menu(m, "ctx")
            return

    def handle_keys(self, data):
        for k in self.keys.feed(data):
            self.on_key(k)

    def on_key(self, k):
        t = self.top()
        if t is not None and t.capture_keys and self.menu is None:
            t.on_key(k)                         # 5.0.0: una ventana que espera una tecla (atajos)
            return
        if k in ("super-left", "super-right", "super-up", "super-down"):
            t = self.top()                      # 5.0.0: encajar con el teclado (también cuartos)
            if t is not None and self.menu is None:
                self.snap_key(t, k[6:])
            return
        if self.menu is not None:
            k = plain_key(k)
            m = self.menu
            if k == "esc":
                self.close_menu()
            elif k == "down":
                m.move_sel(1)
                self.damage_box(m.body())
            elif k == "up":
                m.move_sel(-1)
                self.damage_box(m.body())
            elif k == "enter" and m.sel >= 0:
                act = m.items[m.sel][2]
                self.close_menu()
                act()
            elif printable(k):
                # una letra salta a la siguiente opción que empieza por ella
                n = len(m.items)
                for d in range(1, n + 1):
                    it = m.items[(m.sel + d) % n]
                    if it and it[0][:1].lower() == k.lower():
                        m.sel = (m.sel + d) % n
                        self.damage_box(m.body())
                        break
            return
        act = shortcut_map().get(k)
        if act == "menu":
            self.open_menu(Menu(start_menu_items(self), 4, self.H - TASK_H), "start")
            self.menu.move_sel(1)
            return
        if act == "control":
            open_control_center(self)()
            return
        if act == "apps":
            open_app_panel(self)()
            return
        if act == "ventanas":
            vis = [w for w in self.wins]
            if len(vis) > 1:
                self.focus(vis[0])
            elif vis and vis[0].minimized:
                self.focus(vis[0])
            return
        if k in ("alt-1", "alt-2", "alt-3", "alt-4"):
            self.switch_desk(int(k[-1]) - 1)
            return
        if act == "buscar":
            self.open_launcher()
            return
        if act == "avisos":
            self.show_notes()
            return
        if act == "cerrar":
            t = self.top()
            if t is not None:
                self.close(t)
            return
        if act == "terminal":
            self.icons[0][2]()
            return
        t = self.top()
        if t is not None and not t.mod_keys:
            k = plain_key(k)                    # 5.0.0: Mayús+flecha llega como flecha, como antes
        if t is not None:
            if t.kbd_buttons and t.buttons:
                if k in ("tab", "shift-tab"):
                    t.focus_step(1 if k == "tab" else -1)
                    return
                if t.btn_focus >= 0:
                    if k in ("enter", " "):
                        if t.btn_focus < len(t.buttons) and t.buttons[t.btn_focus].enabled:
                            t.buttons[t.btn_focus].action()
                        return
                    if k in ("esc", "left", "right", "up", "down") or printable(k):
                        t.btn_focus = -1        # el teclado vuelve a la ventana
                        t.redraw()
            t.on_key(k)
            return
        n = len(self.icons)
        if k in ("down", "right", "tab") and n:
            self.select_icon((self.desk_sel + 1) % n)
        elif k in ("up", "left") and n:
            self.select_icon((self.desk_sel - 1) % n)
        elif k == "enter" and self.desk_sel >= 0:
            self.icons[self.desk_sel][2]()

    def select_icon(self, i):
        if self.desk_sel >= 0:
            self.damage(self.icon_rect(self.desk_sel))
        self.desk_sel = i
        self.damage(self.icon_rect(i))

    # ---------------------------------------------------------- bucle
    def poll_latched(self, now):
        """Teclas fijas: el núcleo dice qué modificadores están enganchados; si cambia, se
        redibuja la barra. Se consulta a menudo solo con las teclas fijas activas."""
        try:
            st = kbdopts()
        except OSError:
            self.kbd_poll_at = None           # sin teclado PS/2 (consola serie, máquina emulada)
            return
        got = list(st.get("enganchadas", [])) if st.get("fijas") else []
        self.kbd_poll_at = now + (150 if st.get("fijas") else 2000)
        if got != self.latched:
            self.latched = got
            self.damage(self.taskbar_rect())

    def tick(self):
        now = uptime_ms()
        busy = False
        for pid in list(REAP):
            try:
                got, st = waitpid(pid, True)
            except OSError:
                got = pid                      # ya no existe
            if got == pid:
                REAP.remove(pid)
        if REAP:
            busy = True
        for w in self.all_wins():
            try:
                if w.tick(now):
                    busy = True
            except Exception as e:
                self.broken.append((w, e, tr("en segundo plano")))
        if self.server is not None:
            try:
                if self.server.poll():
                    busy = True
            except Exception as e:
                self.broken.append((None, e, tr("en el servidor de ventanas")))
        if self.poll_bus():
            busy = True
        if self.kbd_poll_at is not None and now >= self.kbd_poll_at:
            self.poll_latched(now)
        if self.anim and self.anim_step(now):
            busy = True
        if self.toasts and now >= self.toasts[0][1]:
            for i in range(len(self.toasts)):
                self.damage(self.toast_rect(i))
            self.toasts = [t for t in self.toasts if t[1] > now]
        if self.toasts:
            busy = True
        c = clock_str()
        if c != self.clock_text:
            self.damage((self.W - 120, self.H - TASK_H, 120, TASK_H))
            if self.wall_band is not None and franja(local_hour()) != self.wall_band:
                self.load_wallpaper()           # 5.0.0: otra franja del día: otro cielo
                self.damage((0, 0, self.W, self.H - TASK_H))
        return busy

    t_start = None
    t_loaded = None

    def run(self):
        self.damage_all()
        busy = False
        first = True
        while self.running:
            self.flush()
            if first:
                first = False
                if self.t_start is not None:
                    now = uptime_ms()
                    try:
                        klog("look: desktop ready in %d ms (load and compile %d ms, first draw %d ms)" % (
                            now - self.t_start, self.t_loaded - self.t_start, now - self.t_loaded))
                    except OSError:
                        pass
            self.reap_broken()
            ev = gfx_poll(40 if busy or self.drag else
                          (100 if (self.server is not None and self.server.active()) or self.bus is not None
                           else 1000))
            if ev.get("expose"):
                self.damage_all()               # 3.0: authd dibujó encima (petición de confianza)
            try:
                if ev["mouse"]:
                    self.handle_mouse(ev["mouse"])
                if ev["keys"]:
                    self.handle_keys(ev["keys"])
            except Exception as e:
                # un fallo en una aplicación no tumba el escritorio
                self.drag = None
                self.report(self.top(), e, tr("al atender el ratón o el teclado"), False)
            busy = self.tick()
            self.reap_broken()
        return self.exit_code

    def report(self, w, e, where, closed, name=None):
        name = w.title if w is not None else (name or "LOOK")
        text = "%s %s:\n%s" % (name, where, repr(e))
        tb = exc_traceback(e)
        place = ""
        if tb:
            f, line, fn = tb[0]
            place = "%s:%d en %s()" % (f.rsplit("/", 1)[-1], line, fn)
            text += "\n" + place
        try:
            log = "[%d] %s\n" % (uptime_ms(), text.replace("\n", " "))
            for f, line, fn in tb:
                log += "      %s:%d %s\n" % (f, line, fn)
            write_file(look_log(), log.encode(), True)
        except OSError:
            pass
        if closed:
            text += tr("\n\nLa ventana se ha cerrado. El resto del escritorio sigue funcionando.")
        self.message(tr("Error en una aplicación"), text + tr("\n(registro: %s)") % look_log())

    def reap_broken(self):
        while self.broken:
            w, e, where = self.broken.pop(0)
            if w is None:
                self.report(None, e, where, False)
                continue
            if w not in self.wins and w in self.all_wins():
                self.close_any(w)
                self.report(w, e, where, True)
                continue
            if w in self.wins:
                self.damage_box(w.rect())
                self.wins.remove(w)
                try:
                    w.on_close()
                except Exception:
                    pass
                self.damage(self.taskbar_rect())
                self.report(w, e, where, True)


def resolve_clips(g):
    """Convierte clip_push/clip_pop (recorte de contenido de ventana) en 'clip' absolutos,
    intersecados con la región de daño en curso."""
    out = []
    region = None
    stack = []
    for c in g:
        op = c[0]
        if op == "clip":
            region = (c[1], c[2], c[3], c[4])
            stack = []
            out.append(c)
        elif op == "clip_push":
            cur = stack[-1] if stack else region
            r = rinter(cur, (c[1], c[2], c[3], c[4])) if cur is not None else (c[1], c[2], c[3], c[4])
            if r is None:
                r = (0, 0, 0, 0)
            stack.append(r)
            out.append(("clip",) + r)
        elif op == "clip_pop":
            if stack:
                stack.pop()
            cur = stack[-1] if stack else region
            if cur is None:
                out.append(("noclip",))
            else:
                out.append(("clip",) + cur)
        else:
            out.append(c)
    return out


def local_hour():
    try:
        off = int(SETTINGS.get("tz", "0"))
    except ValueError:
        off = 0
    return ((int(time()) + off * 3600) % 86400) // 3600


def clock_str():
    # El reloj del firmware (RTC) suele ir en hora local; "tz" corrige en horas si no.
    try:
        off = int(SETTINGS.get("tz", "0"))
    except ValueError:
        off = 0
    s = (int(time()) + off * 3600) % 86400
    return "%02d:%02d" % (s // 3600, (s // 60) % 60)


# Logo "PyOS" en píxeles (letras de 5x7).
LOGO = [
    "####...........###....####",
    "#...#.........#...#..#....",
    "#...#.#...#...#...#..#....",
    "####..#...#...#...#...###.",
    "#.....#...#...#...#......#",
    "#......####...#...#......#",
    "#.........#....###...####.",
    ".......###................",
]
