"""KCFS (Kernel Crash Failure System), 4.0.0: qué hace el kernel cuando falla él mismo.

Dos gravedades:
  - oops: un manejador de IRQ o una syscall lanzó una excepción inesperada. El kernel ya lo
    contenía (la IRQ sigue, el proceso de la syscall muere); KCFS solo lo cuenta y guarda un
    resumen corto en un anillo de tamaño fijo. Se ve en /proc/kcfs.
  - pánico: el kernel no puede seguir (KernelPanic o una excepción que llega a Kernel.run).
    KCFS clasifica el fallo, captura un informe acotado, lo escribe en la consola de texto
    (devolviéndosela a LOOK si la tenía) y devuelve el código de salida de siempre.

Lo que KCFS NO hace durante un pánico, a propósito: no escribe en disco ni sincroniza la caché
(el fallo puede estar en el sistema de archivos o en el disco, y PyFS no tiene diario: escribir
con su estado a medias puede dañar lo que hoy está bien), no avisa a procesos ni servicios, no
espera a nadie y no reserva memoria grande. Cada paso de la captura va por separado: si uno
falla, se anota como fallo secundario y se sigue con el resto. Si KCFS vuelve a entrar en
sí mismo, solo escribe una línea fija y termina.

Nadie fuera del kernel puede crear un informe: solo se crean desde Kernel.run y desde las rutas
de Oops del kernel. Las líneas que escriben los programas con la syscall klog llevan el
subsistema «user:<programa>» y el nivel «info», nunca «kcfs»/«err».
"""
import hashlib
import traceback

from .errors import EIO, NAMES

PANIC, OOPS = "panico", "oops"

# clase -> descripción (la clase es un dato estable: no se traduce)
KINDS = {
    "hal": "la máquina no cumple el contrato de la HAL",
    "memoria": "estado imposible del gestor de memoria física o RAM insuficiente",
    "init": "init (pid 1) terminó",
    "almacenamiento": "el volumen de sistema o de datos no se puede usar",
    "interrupcion": "interrupción sin manejador",
    "recursos": "el intérprete se quedó sin memoria o sin pila (MemoryError, RecursionError)",
    "excepcion": "excepción inesperada en el código del kernel",
    "kernel": "pánico del kernel sin clase",
}
OOPS_KINDS = ("irq", "syscall")

MAX_MSG = 400           # caracteres del mensaje en pantalla
MAX_FRAMES = 12         # marcos de pila (los más recientes)
MAX_TAIL = 8            # últimas líneas del registro del kernel
MAX_TAIL_LINE = 160
MAX_SECONDARY = 4       # fallos secundarios que se anotan (el resto solo se cuenta)
MAX_SCREEN = 4096       # bytes del informe en pantalla, como mucho
OOPS_KEEP = 8           # resúmenes de Oops que se guardan

FAIL = object()         # lo que devuelve un paso de la captura que falló

_FALLBACK = b"\r\n*** KERNEL PANIC (KCFS: fallo al gestionar el panico)\r\n*** Sistema detenido.\r\n"


def cut(text, n):
    """Texto de una línea, sin caracteres de control, de como mucho n caracteres."""
    out = []
    for ch in text[:n + 1]:
        o = ord(ch)
        out.append(" " if ch in "\r\n\t" else ("?" if o < 0x20 or o == 0x7F or 0x80 <= o < 0xA0
                                                     or 0xD800 <= o <= 0xDFFF else ch))
    s = "".join(out)
    return s if len(s) <= n else s[:n - 1] + "…"


def safe_str(x, n=MAX_MSG):
    try:
        return cut(str(x), n)
    except Exception as e:      # un __str__ que falla no puede llevarse el informe
        return "<str() falló: %s>" % type(e).__name__


def describe(exc):
    """Mensaje del informe: el de la excepción; para un KError, «EIO: texto»."""
    if type(exc).__name__ == "KError" and len(getattr(exc, "args", ())) >= 2:
        return safe_str("%s: %s" % (NAMES.get(exc.args[0], exc.args[0]), safe_str(exc.args[1])))
    return safe_str(exc)


def classify(exc):
    """(gravedad, clase) de una excepción que llegó a Kernel.run."""
    kind = getattr(exc, "kcfs_kind", None)
    if kind in KINDS:
        return PANIC, kind
    if isinstance(exc, (MemoryError, RecursionError)):
        return PANIC, "recursos"
    if type(exc).__name__ == "KError" and getattr(exc, "errno", None) == EIO:
        return PANIC, "almacenamiento"      # un error de E/S que nadie atendió en el arranque
    if type(exc).__name__ == "KernelPanic":
        return PANIC, "kernel"
    return PANIC, "excepcion"


def short_path(path):
    """«pyos-image:/fs/verity.py» (kernel cargado de la imagen) -> «kernel/fs/verity.py»;
    una ruta del anfitrión -> desde «pyos/». Sin directorios del equipo en el informe."""
    path = str(path).replace("\\", "/")
    if path.startswith("pyos-image:/"):
        return "kernel/" + path[len("pyos-image:/"):]
    i = path.rfind("pyos/")
    return path[i:] if i >= 0 else path.rsplit("/", 1)[-1]


def frames(tb, n=MAX_FRAMES):
    """Los n marcos más recientes como «ruta:línea función» (sin variables locales)."""
    out = []
    for fs in traceback.extract_tb(tb, -n):         # solo los n últimos (no lee el resto)
        out.append("%s:%d %s" % (short_path(fs.filename), fs.lineno or 0, cut(fs.name or "?", 40)))
    return out


class Kcfs(object):
    def __init__(self):
        self.depth = 0
        self.report = None          # el informe del pánico de este arranque (o None)
        self.secondary = []         # [(paso, tipo de excepción)]
        self.secondary_count = 0
        self.oops_count = dict((k, 0) for k in OOPS_KINDS)
        self.oops_last = []         # como mucho OOPS_KEEP: (t, clase, dónde, tipo, pid)
        self.capture_s = None       # lo que tardó la última captura (medida del propio KCFS)

    # ------------------------------------------------------------ oops
    def oops(self, kind, where, exc, pid=0, t=0.0):
        """Anota un fallo que el kernel ya contuvo. No lanza nunca."""
        try:
            kind = kind if kind in OOPS_KINDS else "syscall"
            self.oops_count[kind] += 1
            self.oops_last.append((t, kind, cut(str(where), 60), type(exc).__name__[:40], int(pid)))
            if len(self.oops_last) > OOPS_KEEP:
                del self.oops_last[0]
        except Exception:
            pass

    # ------------------------------------------------------------ pánico
    def _step(self, name, fn, *a):
        """Un paso de la captura: su resultado, o FAIL (anotado como fallo secundario)."""
        try:
            return fn(*a)
        except Exception as e:
            self.secondary_count += 1
            if len(self.secondary) < MAX_SECONDARY:
                self.secondary.append((name, type(e).__name__[:40]))
            return FAIL

    def _get(self, name, fn, *a):
        v = self._step(name, fn, *a)
        return None if v is FAIL else v

    def panic(self, k, exc):
        """Gestiona un pánico. Devuelve el código de salida del kernel (2, o 1 si era un
        arranque de prueba de una actualización: así el firmware reinicia y el cargador vuelve
        a la versión anterior). No lanza nunca (salvo KeyboardInterrupt: corte de corriente)."""
        self.depth += 1
        if self.depth > 1:
            return self._reentered(k)
        t0 = self._get("reloj", _host_clock, k)
        self._step("interrupciones", lambda: k.intc.cli())
        trial = bool(self._get("arranque", lambda: (getattr(k.bi, "boot", None) or {}).get("trial")))
        rep = self._get("informe", self._build, k, exc, trial) or {
            "severity": PANIC, "kind": "kernel", "msg": "(no se pudo construir el informe)",
            "exc": "?", "frames": [], "trial": trial, "t": None, "pid": None, "proc": None,
            "version": None, "kernel": None}
        self.report = rep
        self._step("registro", self._record, k, rep)
        self._step("consola de texto", _restore_text_console, k)
        text = self._get("texto", self._render, k, rep)
        if text is None:
            text = "\n*** KERNEL PANIC: %s\n*** Sistema detenido.\n" % rep.get("msg", "?")
        data = text.encode("utf-8", "replace")
        if self._step("pantalla", k._screen, data) is FAIL:
            self._step("uart", _uart_write, k, data)
        self._step("registro", _keep_text, k, text)
        self._step("esp", self.persist, k, rep)
        self._step("pantalla gráfica", _gfx_screen, k, rep, self.persisted is not None, t0)
        t1 = self._get("reloj", _host_clock, k)
        if t0 is not None and t1 is not None:
            self.capture_s = t1 - t0
        return 1 if rep.get("trial") else 2

    def _reentered(self, k):
        try:
            k.m.console.write(_FALLBACK)
        except Exception:
            pass
        self.depth -= 1
        return 2

    def _build(self, k, exc, trial):
        sev, kind = classify(exc)
        rep = {"severity": sev, "kind": kind, "exc": type(exc).__name__[:60],
               "msg": describe(exc), "frames": [], "trial": trial,
               "t": None, "pid": None, "proc": None, "version": None, "kernel": None}
        rep["frames"] = self._get("pila", frames, getattr(exc, "__traceback__", None)) or []
        rep["t"] = self._get("hora", k.clock)
        cur = getattr(k, "current", None)
        if cur is not None:
            rep["pid"] = self._get("proceso", lambda: int(cur.pid))
            rep["proc"] = self._get("proceso", lambda: cut(str(cur.name), 32))
        rep["version"] = self._get("versión", _version)
        rep["kernel"] = self._get("versión", lambda: str(k.bi.kernel_sha256)[:16])
        return rep

    def _record(self, k, rep):
        k.log("kcfs: pánico (%s): %s" % (rep["kind"], rep["msg"]), "err", "kcfs", 0, echo=False)

    def _render(self, k, rep):
        lines = ["", "*** KERNEL PANIC: %s" % rep["msg"],
                 "*** " + ("Arranque de prueba de una actualización: reiniciando (el bootloader "
                           "volverá a la versión anterior si no se confirma)." if rep["trial"]
                           else "Sistema detenido.")]
        where = ""
        if rep.get("pid") is not None:
            where = " · pid %d (%s)" % (rep["pid"], rep.get("proc") or "?")
        t = rep.get("t")
        lines.append("*** KCFS: clase %s (%s) · %s%s%s" % (
            rep["kind"], KINDS.get(rep["kind"], "?"), rep["exc"],
            " · t=%.3f s" % t if isinstance(t, float) else "", where))
        if rep.get("version") or rep.get("kernel"):
            lines.append("*** PyOS %s · kernel %s" % (rep.get("version") or "?", rep.get("kernel") or "?"))
        if rep["frames"]:
            lines.append("*** Pila del kernel (la más reciente al final):")
            lines += ["***   " + f for f in rep["frames"]]
        tail = self._get("registro", _tail, k)
        if tail:
            lines.append("*** Últimas líneas del registro del kernel:")
            lines += ["***   " + cut(x, MAX_TAIL_LINE) for x in tail]
        if self.secondary_count:
            lines.append("*** Fallos durante la captura: %d (%s)" % (
                self.secondary_count, ", ".join("%s: %s" % s for s in self.secondary)))
        text = "\n".join(lines) + "\n"
        if len(text.encode("utf-8", "replace")) > MAX_SCREEN:
            text = text.encode("utf-8", "replace")[:MAX_SCREEN - 40].decode("utf-8", "ignore") + \
                "\n*** (informe recortado)\n"
        return text

    # ------------------------------------------------------------ persistencia en la ESP (4.0)
    # Dos ranuras alternas, state/kcfs.0 y state/kcfs.1, como state/boot.N del cargador: se
    # escribe en la que no tiene el último informe, con secuencia y SHA-256. Una escritura cortada
    # deja esa ranura inválida y la otra intacta. No se toca PyFS ni el formato del disco: la
    # escritura la hace el driver FAT del firmware (en UEFI) o el anfitrión (emulada). Solo datos
    # no sensibles (la ESP no va cifrada): clase, tipo, mensaje si es del kernel, pila, versión.
    persisted = None            # ranura escrita en este pánico
    previous = None             # informe válido más reciente que había al arrancar

    def persist(self, k, rep):
        esp = getattr(k.m, "esp", None)
        if esp is None:
            return
        last = read_reports(esp)
        seq = (last[0]["seq"] + 1) if last else 1
        slot = 1 - last[1] if last else 0
        body = ["severity: %s" % rep["severity"], "kind: %s" % rep["kind"], "exc: %s" % rep["exc"],
                "msg: %s" % (rep["msg"] if rep["exc"] in ("KernelPanic", "KError") else "-"),
                "t: %s" % rep.get("t"), "version: %s" % rep.get("version"), "kernel: %s" % rep.get("kernel"),
                "trial: %s" % ("si" if rep.get("trial") else "no"), "secondary: %d" % self.secondary_count]
        body += ["frame: %s" % f for f in rep["frames"]]
        esp.write("state/kcfs.%d" % slot, report_bytes(seq, "\n".join(body)))
        self.persisted = slot

    def load_previous(self, k):
        """Al arrancar: el último informe guardado. Avisa en el registro una sola vez por informe
        (state/kcfs.visto guarda la secuencia ya avisada)."""
        esp = getattr(k.m, "esp", None)
        if esp is None:
            return None
        last = read_reports(esp)
        if not last:
            return None
        self.previous = last[0]
        seen = esp.read("state/kcfs.visto")
        if seen is None or seen.strip() != str(last[0]["seq"]).encode():
            k.log("kcfs: el arranque anterior terminó con un pánico (%s, %s): %s · cat /proc/kcfs" % (
                last[0].get("kind"), last[0].get("exc"), last[0].get("msg")), "warn", "kcfs")
            esp.write("state/kcfs.visto", str(last[0]["seq"]).encode())
        return last[0]

    # ------------------------------------------------------------ /proc/kcfs
    def proc_text(self):
        out = ["oops_irq: %d" % self.oops_count["irq"], "oops_syscall: %d" % self.oops_count["syscall"]]
        for t, kind, where, etype, pid in self.oops_last:
            out.append("oops: t=%.3f %s %s %s pid=%d" % (t, kind, where, etype, pid))
        rep = self.report
        out.append("panico: %s" % ("no" if rep is None else rep["kind"]))
        prev = self.previous
        if prev is None:
            out.append("panico_anterior: no")
        else:
            out.append("panico_anterior: %s (informe %d)" % (prev.get("kind"), prev["seq"]))
            for key in ("exc", "msg", "version", "kernel", "trial", "t"):
                out.append("  %s: %s" % (key, prev.get(key)))
            out += ["  pila: %s" % f for f in prev.get("frames", [])]
        return "\n".join(out) + "\n"


# ------------------------------------------------------------ pantalla de pánico (4.0.0)
# Encima del texto (que ya ha salido por la consola y la UART), una pantalla de PyOS con lo que
# ha pasado en palabras normales y los datos técnicos en un recuadro. Es un extra: si no hay
# framebuffer, si la copia es la lenta (píxel a píxel: tardaría minutos) o si algo falla, se
# queda el texto, que es lo que había hasta ahora. No escribe en disco ni llama a procesos.
PLAIN = {
    "hal": "La máquina (o la máquina virtual) no se comporta como PyOS necesita.",
    "memoria": "La memoria se ha agotado o está en un estado imposible.",
    "init": "El primer proceso del sistema (init) ha terminado.",
    "almacenamiento": "Un volumen del sistema o de datos está dañado o no se puede usar, y no es seguro seguir.",
    "interrupcion": "Ha llegado una interrupción del hardware que nadie sabe atender.",
    "recursos": "El kernel se ha quedado sin memoria o sin pila.",
    "excepcion": "El motivo es un fallo inesperado en el propio código del kernel.",
    "kernel": "El kernel no puede seguir funcionando.",
}
GFX_BG, GFX_PANEL, GFX_EDGE = 0x0B1426, 0x16233D, 0x39FF88
GFX_INK, GFX_SOFT, GFX_QUIET = 0xFFFFFF, 0xD6DEEC, 0x9AA8C2
GFX_BUDGET_S = 3.0
RESERVE_ROWS = 3                                 # filas de texto libres abajo (ver _park_cursor)


def _wrap(text, n):
    out, line = [], ""
    for w in text.split(" "):
        if line and len(line) + 1 + len(w) > n:
            out.append(line)
            line = w
        else:
            line = (line + " " + w) if line else w
    out.append(line)
    return [x[:n] for x in out]


def _gfx_screen(k, rep, saved, t0):
    gfx = getattr(k, "gfx", None)
    fb = getattr(gfx, "fb", None)
    if fb is None:
        fbget = getattr(k.m, "framebuffer", None)
        if fbget is None:
            return
        fb = fbget()
        fb.begin()
    if not getattr(fb, "fast", False):
        return                                   # píxel a píxel: tardaría demasiado
    from .drivers.gfx import Painter, GW, GH
    p = Painter(fb)
    W, H = fb.width, fb.height
    deadline = None if t0 is None else t0 + GFX_BUDGET_S

    def check():
        if deadline is not None and _host_clock(k) > deadline:
            raise RuntimeError("pantalla gráfica: sin tiempo")
    p.rect(0, 0, W, H, GFX_BG)
    check()
    mx = max(16, W // 12)
    cols = max(20, (W - 2 * mx) // GW)
    small = H < 600
    step = GH + (1 if small else 4)             # interlineado
    gap = GH // 2 if small else GH              # entre bloques
    y = max(16, H // (14 if small else 9))
    p.text_zoom(mx // 2, y // 2, "PyOS se ha detenido", GFX_INK, None, (2, 1))
    y += 2 * GH + (8 if small else 14)
    p.rect(mx, y, min(W - 2 * mx, 18 * GW * 2), 3, GFX_EDGE)
    y += 10 if small else 18
    intro = ("Ha ocurrido un error grave en el kernel y PyOS se ha parado para proteger tus "
             "datos. " + PLAIN.get(rep.get("kind"), PLAIN["kernel"]))
    for line in _wrap(intro, cols):
        p.text(mx, y, line, GFX_SOFT)
        y += step
    check()
    y += gap
    if rep.get("trial"):
        todo = ["Era el arranque de prueba de una actualización: el equipo se reiniciará y "
                "volverá solo a la versión anterior."]
    else:
        todo = ["Para reiniciar, pulsa una tecla (o apaga y enciende el equipo).",
                "Si vuelve a pasar y el selector de arranque ofrece «PyOS (versión anterior)», "
                "elígela."]
    todo.append("Se ha guardado un informe: al volver a arrancar, verás un aviso y los detalles "
                "con cat /proc/kcfs." if saved else "No se ha podido guardar el informe en el disco.")
    for item in todo:
        for i, line in enumerate(_wrap(item, cols - 2)):
            p.text(mx, y, ("- " if i == 0 else "  ") + line, GFX_INK)
            y += step
    check()
    y += gap
    det = ["Clase: %s · %s" % (rep.get("kind"), rep.get("exc")),
           "Error: " + str(rep.get("msg") or "?"),
           "PyOS %s · kernel %s" % (rep.get("version") or "?", rep.get("kernel") or "?")]
    fr = rep.get("frames") or []
    if fr:
        det.append("Pila (la más reciente primero): " + " · ".join(
            "%s (%s)" % (f.split(" ", 1)[-1], f.split(" ")[0].split("/")[-1]) for f in reversed(fr[-3:])))
    inner = cols - 4
    lines = []
    for d in det:
        lines += _wrap(cut(d, 300), inner)[:2]
    pad = 6 if small else 10
    limit = H - (RESERVE_ROWS + 1) * GH - gap    # abajo quedan filas para la consola de texto
    box_h = (len(lines) + 1) * step + 2 * pad
    box_h = min(box_h, max(0, limit - y - gap - GH))
    if box_h > 2 * GH:
        p.rect(mx, y, W - 2 * mx, box_h, GFX_PANEL)
        p.rect(mx, y, 4, box_h, GFX_EDGE)
        yy = y + pad
        p.text(mx + 2 * GW, yy, "Detalles técnicos (KCFS)", GFX_QUIET)
        yy += step
        for line in lines:
            if yy + GH > y + box_h - 2:
                break
            p.text(mx + 2 * GW, yy, line, GFX_INK)
            yy += step
        y += box_h
    check()
    p.text(mx, y + gap, "KCFS · Kernel Crash Failure System de PyOS", GFX_QUIET)
    _park_cursor(k)


def _park_cursor(k):
    """El arranque (etapa 1, fija) escribe después «La máquina PyOS se detuvo... Pulsa una
    tecla» por la consola del firmware: el cursor se deja en las últimas filas, que la pantalla
    no usa, para que esa línea no haga desplazar (ni tape) el dibujo."""
    con = getattr(k.m, "console", None)
    size, goto = getattr(con, "size", None), getattr(con, "goto", None)
    if size is not None and goto is not None:
        cols, rows = size()
        goto(rows - RESERVE_ROWS, 0)


def _host_clock(k):
    return k.m.clock()


def _version():
    from .version import VERSION
    return VERSION


def _tail(k):
    buf = list(k.log.buf)[-MAX_TAIL:]
    return [str(x) for x in buf]


def _restore_text_console(k):
    """Si LOOK tenía la pantalla, la consola de texto estaba suspendida (en UEFI solo salía por
    la UART): se le devuelve la pantalla sin llamar a nada del driver gráfico ni a procesos."""
    con = getattr(k.m, "console", None)
    if con is not None and getattr(con, "suspended", False):
        restore = getattr(k.m, "text_console_restore", None)
        if restore is not None:
            restore()
        con.suspended = False


def _keep_text(k, text):
    """Como en la 3.x: el texto del pánico queda también en el anillo de dmesg."""
    k.log.buf.append(text.strip())


def _uart_write(k, data):
    uart = getattr(k.m, "uart", None)
    if uart is not None and getattr(uart, "present", False):
        uart.write(data.replace(b"\n", b"\r\n"))


REPORT_MAGIC = b"PYOS-KCFS 1"
REPORT_MAX = 4096


def report_bytes(seq, body):
    b = body.encode("utf-8", "replace")[:REPORT_MAX - 128]
    return b"%s\nseq: %d\nsha256: %s\n%s\n" % (REPORT_MAGIC, seq, hashlib.sha256(b).hexdigest().encode(), b)


def parse_report(data):
    """Informe de una ranura, o None si falta, está cortado o no cuadra la suma."""
    if not data or len(data) > REPORT_MAX:
        return None
    try:
        magic, seq, sha, body = data.split(b"\n", 3)
        if magic != REPORT_MAGIC or not seq.startswith(b"seq: ") or not sha.startswith(b"sha256: "):
            return None
        body = body[:-1] if body.endswith(b"\n") else body
        if hashlib.sha256(body).hexdigest().encode() != sha[8:]:
            return None
        out = {"seq": int(seq[5:]), "frames": []}
        for line in body.decode("utf-8", "replace").splitlines():
            key, _, val = line.partition(": ")
            if key == "frame":
                out["frames"].append(val)
            elif key:
                out[key] = val
        return out
    except (ValueError, UnicodeDecodeError):
        return None


def read_reports(esp):
    """(informe más reciente válido, ranura) o None."""
    best = None
    for slot in (0, 1):
        r = parse_report(esp.read("state/kcfs.%d" % slot))
        if r is not None and (best is None or r["seq"] > best[0]["seq"]):
            best = (r, slot)
    return best
