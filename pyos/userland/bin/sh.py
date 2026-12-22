# /bin/sh — shell de PyOS: tuberías, redirecciones (<, >, >>), '&', comillas.
# PyOS 2.0: cada orden (con toda su tubería) va en su propio grupo de procesos; la de primer
# plano es el grupo en primer plano de la consola, así que Ctrl+C llega también a los
# procesos que lance la orden.
include("/lib/jobs.py")
include("/lib/events.py")

PATH = ["/bin", "/sbin"]
BUILTINS = ["cd", "pwd", "exit", "help", "jobs", "ulimit", "history"]
HISTFILE = "/root/.sh_history"          # 2.x; 3.0: hist_file()
HIST_MAX = 500
history = []
jobs = []


def tokenize(line):
    toks, cur, quote, i, have = [], "", None, 0, False
    while i < len(line):
        c = line[i]
        if quote:
            if c == quote:
                quote = None
            else:
                cur += c
        elif c in "'\"":
            quote, have = c, True
        elif c == "#" and not cur and not have:
            break
        elif c in " \t":
            if cur or have:
                toks.append(cur)
            cur, have = "", False
        elif c in "|<&":
            if cur or have:
                toks.append(cur)
            toks.append(("op", c))
            cur, have = "", False
        elif c == ">":
            if cur or have:
                toks.append(cur)
            if line[i + 1:i + 2] == ">":
                toks.append(("op", ">>"))
                i += 1
            else:
                toks.append(("op", ">"))
            cur, have = "", False
        else:
            cur += c
        i += 1
    if quote:
        raise ValueError(tr("comillas sin cerrar"))
    if cur or have:
        toks.append(cur)
    return toks


def parse(toks):
    cmds, cur, bg = [], {"argv": [], "in": None, "out": None, "append": False}, False
    i = 0
    while i < len(toks):
        t = toks[i]
        if isinstance(t, tuple):
            op = t[1]
            if op == "|":
                if not cur["argv"]:
                    raise ValueError(tr("tubería vacía"))
                cmds.append(cur)
                cur = {"argv": [], "in": None, "out": None, "append": False}
            elif op == "&":
                if i != len(toks) - 1:
                    raise ValueError(tr("'&' solo al final"))
                bg = True
            else:
                if i + 1 >= len(toks) or isinstance(toks[i + 1], tuple):
                    raise ValueError(tr("falta fichero tras ") + op)
                i += 1
                if op == "<":
                    cur["in"] = toks[i]
                else:
                    cur["out"], cur["append"] = toks[i], op == ">>"
        else:
            cur["argv"].append(t)
        i += 1
    if cur["argv"]:
        cmds.append(cur)
    elif cmds:
        raise ValueError(tr("tubería vacía"))
    return cmds, bg


def find_program(name):
    if "/" in name:
        cands = [name, name + ".py"]
    else:
        cands = [d + "/" + name + ".py" for d in PATH] + [d + "/" + name for d in PATH]
    for c in cands:
        try:
            if stat(c)["type"] == "file":
                return c
        except OSError:
            pass
    return None


def builtin(argv):
    cmd = argv[0]
    if cmd == "cd":
        chdir(argv[1] if len(argv) > 1 else home_dir())
    elif cmd == "pwd":
        print(getcwd())
    elif cmd == "exit":
        exit(int(argv[1]) if len(argv) > 1 else 0)
    elif cmd == "jobs":
        reap_jobs()
        for pid, name in jobs:
            print("[" + str(pid) + "] " + name)
    elif cmd == "ulimit":
        ulimit(argv[1:])
    elif cmd == "history":
        n = int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else len(history)
        first = max(0, len(history) - n)
        for i in range(first, len(history)):
            print("%5d  %s" % (i + 1, history[i]))
    elif cmd == "help":
        print(tr("órdenes internas:") + " " + " ".join(BUILTINS) + tr("      (prueba también: python)"))
        print(tr("programas:") + " " + " ".join(sorted(n[:-3] for n, t in listdir("/bin") if n.endswith(".py"))))
        print("  turbo: " + tr("Baja 1ms"))
        print(tr("administración:") + " " + " ".join(sorted(n[:-3] for n, t in listdir("/sbin") if n.endswith(".py") and n != "init.py")))
        print(tr("sintaxis: cmd args | cmd2 < in > out >> app &      Ctrl-C interrumpe, Ctrl-D sale"))


def ulimit(args):
    """ulimit [-m MB] [-t SEGUNDOS]: baja los límites de la shell (y de lo que lance)."""
    try:
        while args:
            opt = args.pop(0)
            if opt not in ("-m", "-t") or not args:
                print(tr("uso: ulimit [-m MB] [-t SEGUNDOS]"))
                return
            v = int(args.pop(0))
            if opt == "-m":
                setrlimit("mem", v << 20)
            else:
                setrlimit("cpu", v)
        mem, used = getrlimit("mem")
        cpu, spent = getrlimit("cpu")
        print(tr("memoria: %d MB (en uso %d KB)") % (mem >> 20, used >> 10))
        print(tr("cpu:     %s (consumidos %d s)") % ("%d s" % cpu if cpu else tr("sin límite"), spent))
    except (OSError, ValueError) as e:
        print(tr("ulimit: %s") % e)


def reap_jobs():
    while True:
        try:
            pid, status = waitpid(-1, True)
        except OSError:
            return
        if pid == 0:
            return
        for j in jobs:
            if j[0] == pid:
                jobs.remove(j)
                print("[" + str(pid) + tr("] terminado (") + status_text(status) + ") " + j[1])


def run(cmds, bg):
    if len(cmds) == 1 and cmds[0]["argv"][0] in BUILTINS:
        builtin(cmds[0]["argv"])
        return 0
    pids, opened, prev = [], [], None
    try:
        for idx, c in enumerate(cmds):
            path = find_program(c["argv"][0])
            if path is None:
                msg = c["argv"][0] + tr(": orden no encontrada")
                near = similar_command(c["argv"][0])
                if near:                        # 5.0.0: «¿quisiste decir…?»
                    msg += " " + tr("(¿quisiste decir «%s»?)") % near
                raise OSError(2, msg)
            fds = {0: 0, 1: 1, 2: 2}
            if prev is not None:
                fds[0] = prev
            nxt = None
            if idx < len(cmds) - 1:
                r, w = pipe()
                opened += [r, w]
                fds[1], nxt = w, r
            if c["in"]:
                fd = open(c["in"])
                opened.append(fd)
                fds[0] = fd
            if c["out"]:
                fd = open(c["out"], O_WRONLY | O_CREAT | (O_APPEND if c["append"] else O_TRUNC))
                opened.append(fd)
                fds[1] = fd
            pids.append(spawn_pg(path, c["argv"], fds, None, pids[0] if pids else 0))
            prev = nxt
    finally:
        for fd in opened:
            close(fd)
    if bg:
        name = " | ".join(" ".join(c["argv"]) for c in cmds)
        jobs.append((pids[-1], name))
        print("[" + str(pids[-1]) + "]")
        return 0
    setfg(pids)
    prev = tty_getpgrp()
    try:
        tty_setpgrp(pids[0])
    except OSError:
        pass                            # la orden ya terminó: su grupo ya no existe
    status = 0
    try:
        for pid in pids:
            p, status = waitpid(pid)
    finally:
        setfg([])
        try:
            tty_setpgrp(prev)
        except OSError:
            tty_setpgrp(0)              # el grupo anterior ya no existe
    if status > 128:
        print(status_text(status))
    return status


# ------------------------------------------------------------------ historial (2.0)
def hist_file():
    """3.0: cada cuenta, en su carpeta (HISTFILE era el de /root)."""
    return home_dir() + "/.sh_history"


def hist_load():
    try:
        lines = read_file(hist_file()).decode("utf-8", "replace").splitlines()
    except OSError:
        return
    history.extend(l for l in lines[-HIST_MAX:] if l)


def hist_add(line):
    if not line or (history and history[-1] == line):
        return
    history.append(line)
    if len(history) > HIST_MAX:
        del history[:len(history) - HIST_MAX]
    try:
        if len(history) == HIST_MAX:            # recorta el fichero de vez en cuando
            write_file(hist_file(), "\n".join(history) + "\n")
        else:
            write_file(hist_file(), line + "\n", append=True)
    except OSError:
        pass


def hist_expand(line):
    """!! = la última orden; !n = la orden número n. Devuelve la línea (o None si no existe)."""
    if not line.startswith("!") or len(line) < 2:
        return line
    if line.startswith("!!"):
        return (history[-1] + line[2:]) if history else None
    num = ""
    for c in line[1:]:
        if not c.isdigit():
            break
        num += c
    if not num:
        return line
    i = int(num)
    if not 1 <= i <= len(history):
        return None
    return history[i - 1] + line[1 + len(num):]


# ------------------------------------------------------------------ editor de línea (2.0)
# Solo si la entrada es la consola (/dev/tty) y no un script ni una tubería. La consola va
# en modo crudo ("edit") SOLO mientras se escribe la línea; al ejecutar la orden vuelve al
# modo canónico, así Ctrl+C llega a la orden como señal. Escribir al final de la línea solo
# devuelve el carácter (igual que el eco canónico); las ediciones usan ANSI (K y C/D).
#   ← →  Inicio Fin (Ctrl+A Ctrl+E)  ↑ ↓ historial  Retroceso Supr  Ctrl+U  Ctrl+L  Ctrl+C  Ctrl+D
ED_KEYS = {b"[D": "left", b"[C": "right", b"[A": "up", b"[B": "down", b"[H": "home",
           b"[F": "end", b"OH": "home", b"OF": "end", b"[1~": "home", b"[4~": "end",
           b"[3~": "del"}


def console_input():
    try:
        for line in read_file("/proc/%d/fd" % getpid()).decode().splitlines():
            if line.startswith("0 "):
                return line[2:] == "/dev/tty"
    except OSError:
        pass
    return False


def command_names():
    names = set(BUILTINS)
    for d in ("/bin", "/sbin", "/usr/local/bin"):
        try:
            for n, t in listdir(d):
                if n.endswith(".py") and n != "init.py":
                    names.add(n[:-3])
        except OSError:
            pass
    return names


def edit_distance(a, b, limit):
    """Distancia de edición (con trasposiciones de dos letras), o limit+1 si la pasa."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > limit:
            return limit + 1
        prev2, prev = prev, cur
    return prev[-1]


def similar_command(name):
    """5.0.0: la orden instalada más parecida a `name` (una o dos letras de diferencia), o None."""
    if not name or "/" in name or len(name) > 32:
        return None
    limit = 1 if len(name) <= 4 else 2
    best, best_d = None, limit + 1
    for n in sorted(command_names()):
        d = edit_distance(name, n, limit)
        if d < best_d:
            best, best_d = n, d
    return best


def complete_candidates(word, first, dirs_only=False):
    """Candidatos para completar `word`: órdenes si es la primera palabra, rutas si no (solo
    carpetas si dirs_only: los argumentos de cd)."""
    if first and "/" not in word:
        return sorted(n + " " for n in command_names() if n.startswith(word))
    d, _, pre = word.rpartition("/")
    base = d if word.startswith("/") or d else "."
    if word.startswith("/") and not d:
        base = "/"
    try:
        entries = listdir(base)
    except OSError:
        return []
    out = []
    for n, t in entries:
        if dirs_only and t != "dir":
            continue
        if n.startswith(pre) and (pre.startswith(".") or not n.startswith(".")):
            out.append((d + "/" if d or word.startswith("/") else "") + n + ("/" if t == "dir" else " "))
    return sorted(out)


def common_prefix(items):
    p = items[0]
    for x in items[1:]:
        while not x.startswith(p):
            p = p[:-1]
    return p


class LineEditor:
    def __init__(self):
        self.pend = b""                          # bytes leídos y aún no procesados
        self.last_tab = False

    def _byte(self):
        while not self.pend:
            self.pend = read(STDIN, 256)
            if not self.pend:
                return None
        b = self.pend[0]
        self.pend = self.pend[1:]
        return b

    def _key(self):
        """Una tecla: un carácter (str), un nombre de tecla especial o un byte de control."""
        b = self._byte()
        if b is None:
            return "eof"
        if b == 0x1b:
            c = self._byte()
            if c is None:
                return None
            if c not in (0x5b, 0x4f):            # Esc suelto: la tecla siguiente no se pierde
                self.pend = bytes([c]) + self.pend
                return None
            seq = bytes([c])
            while len(seq) < 5:
                c = self._byte()
                if c is None:
                    return None
                seq += bytes([c])
                if seq in ED_KEYS:
                    return ED_KEYS[seq]
                if 0x40 <= c <= 0x7e:
                    return None                  # secuencia desconocida: se ignora
            return None
        if b < 0x20 or b == 0x7f:
            return b
        if b < 0x80:
            return chr(b)
        need = 1 if b < 0xe0 else (2 if b < 0xf0 else 3)   # UTF-8 de varios bytes
        raw = bytes([b])
        for _ in range(need):
            c = self._byte()
            if c is None:
                break
            raw += bytes([c])
        return raw.decode("utf-8", "replace")

    def _redraw(self, prompt, buf, pos, old_len):
        text = "".join(buf)
        out = "\r" + prompt + text
        if old_len > len(buf):
            out += "\x1b[K"
        if pos < len(buf):
            out += "\x1b[%dD" % (len(buf) - pos)
        write(STDOUT, out)

    def readline(self, prompt):
        """La línea con '\n' al final, o '' en EOF (Ctrl+D con la línea vacía)."""
        buf, pos, hist_i, saved = [], 0, len(history), None
        ttyctl("raw", "edit")
        # El prompt se escribe ya en modo crudo: lo que se teclee al verlo no lo repite el eco
        # del modo canónico (antes salía dos veces si llegaba entre el prompt y este ttyctl).
        write(STDOUT, prompt)
        try:
            while True:
                k = self._key()
                if k == "eof" or (k == 4 and not buf):
                    write(STDOUT, "\n")
                    return ""
                if k in (10, 13):
                    write(STDOUT, "\n")
                    if k == 13 and self.pend[:1] == b"\n":
                        self.pend = self.pend[1:]
                    return "".join(buf) + "\n"
                if k is None:
                    continue
                tab, self.last_tab = self.last_tab, False
                old = len(buf)
                if k == 9:                      # Tab: completar
                    text = "".join(buf[:pos])
                    start = max(text.rfind(" "), text.rfind("|"), text.rfind("<"), text.rfind(">")) + 1
                    word = text[start:]
                    before = text[:start].split()
                    # 5.0.0: tras «elevar» (y sus -c caps) va otra orden; cd solo quiere carpetas
                    first = not before or text[:start].rstrip()[-1:] == "|" or \
                        (before[0] == "elevar" and (len(before) == 1 or
                                                    (len(before) == 3 and before[1] == "-c")))
                    cands = complete_candidates(word, first, len(before) == 1 and before[0] == "cd")
                    if not cands:
                        continue
                    add = common_prefix(cands)[len(word):]
                    if add:
                        for ch in add:
                            buf.insert(pos, ch)
                            pos += 1
                        if pos == len(buf):
                            write(STDOUT, add)
                            continue
                    elif tab and len(cands) > 1:    # segundo Tab: lista las opciones
                        names = [c.rstrip().rstrip("/").rpartition("/")[2] + ("/" if c.endswith("/") else "")
                                 for c in cands[:60]]
                        write(STDOUT, "\n" + "  ".join(names) + "\n")
                        self._redraw(prompt, buf, pos, 0)
                        continue
                    else:
                        self.last_tab = True
                        continue
                if type(k) is str and k not in ("left", "right", "up", "down", "home", "end", "del"):
                    for ch in k:
                        buf.insert(pos, ch)
                        pos += 1
                    if pos == len(buf):
                        write(STDOUT, k)        # al final: como el eco canónico
                        continue
                elif k in (8, 127):
                    if pos == 0:
                        continue
                    pos -= 1
                    del buf[pos]
                    if pos == len(buf):
                        write(STDOUT, "\b \b")
                        continue
                elif k == "del" or k == 4:
                    if pos >= len(buf):
                        continue
                    del buf[pos]
                elif k == "left":
                    if pos:
                        pos -= 1
                        write(STDOUT, "\x1b[D")
                    continue
                elif k == "right":
                    if pos < len(buf):
                        pos += 1
                        write(STDOUT, "\x1b[C")
                    continue
                elif k in ("home", 1):
                    pos = 0
                elif k in ("end", 5):
                    pos = len(buf)
                elif k == 21:                   # Ctrl+U: borra hasta el principio
                    del buf[:pos]
                    pos = 0
                elif k == 3:                    # Ctrl+C: descarta la línea
                    write(STDOUT, "^C\n")
                    buf, pos, hist_i = [], 0, len(history)
                    write(STDOUT, prompt)
                    continue
                elif k == 12:                   # Ctrl+L: limpia la pantalla
                    write(STDOUT, "\x1b[2J\x1b[H")
                    self._redraw(prompt, buf, pos, 0)
                    continue
                elif k in ("up", "down"):
                    if k == "up" and hist_i > 0:
                        if hist_i == len(history):
                            saved = "".join(buf)
                        hist_i -= 1
                        buf = list(history[hist_i])
                    elif k == "down" and hist_i < len(history):
                        hist_i += 1
                        buf = list(history[hist_i]) if hist_i < len(history) else list(saved or "")
                    else:
                        continue
                    pos = len(buf)
                else:
                    continue                    # otras teclas de control: nada
                self._redraw(prompt, buf, pos, old)
        finally:
            ttyctl("raw", False)


# ------------------------------------------------------------------ avisos (2.0)
NOTICE_TOPICS = ["sys.service.failed", "uc."]


def notices_connect():
    """Suscripción a los avisos del sistema, si eventd está en marcha (si no, None)."""
    try:
        bus = ev_connect()
        set_nonblock(bus)
        ev_subscribe(bus, NOTICE_TOPICS)
        return bus
    except OSError:
        return None


def notices_show(bus):
    """Muestra los avisos pendientes sin bloquear. Devuelve el bus (None si eventd se fue)."""
    while True:
        try:
            ev = chan_recv(bus)
        except OSError:
            return bus                          # EAGAIN: no hay más
        except EOFError:
            close(bus)
            return None
        if type(ev) is not dict or "topic" not in ev:
            continue
        d = ev.get("data") if type(ev.get("data")) is dict else {}
        if ev["topic"] == "sys.service.failed":
            extra = tr(" (reintento en %d s)") % (d["retry_ms"] // 1000) if "retry_ms" in d else ""
            if "why" in d:
                print(tr("[aviso] el servicio %s %s") % (d.get("name", "?"), d["why"]))
            else:
                print(tr("[aviso] el servicio %s ha fallado (estado %s)%s") % (d.get("name", "?"), d.get("status", "?"), extra))
        elif ev["topic"] == "uc.reboot.required":
            print(tr("[UC] PyOS %s preparado: reinicia para usarlo (reboot)") % d.get("version", "?"))
        elif ev["topic"] == "uc.update.failed" and "detail" in d:
            print(tr("[UC] actualización rechazada: %s") % d["detail"])
        elif ev["topic"] == "uc.update.failed":
            print(tr("[UC] la última actualización no se confirmó y se volvió a la versión anterior"))
        elif ev["topic"] == "uc.update.available":
            update_box(d)
        else:
            print(tr("[aviso] %s: %s") % (ev["topic"], ev.get("data")))


def box(lines):
    """Recuadro de texto que destaca en la consola (solo ASCII: cualquier fuente lo tiene)."""
    w = max(len(l) for l in lines)
    print("+-" + "-" * w + "-+")
    for l in lines:
        print("| " + l + " " * (w - len(l)) + " |")
    print("+-" + "-" * w + "-+")


def update_box(d):
    """Aviso de versión nueva: qué es y qué hay que escribir, paso a paso."""
    lines = [tr("Hay una versión nueva de PyOS: %s") % d.get("version", "?")]
    # 3.0: "tipo" puede ser varios ("P+S"); la seguridad, siempre la primera y nunca oculta
    kinds = (d.get("tipo") or "").split("+")
    for k, text in (("S", tr("Trae arreglos de seguridad: conviene instalarla pronto.")),
                    ("P", tr("Trae arreglos de fallos.")),
                    ("U", tr("Trae funciones nuevas o cambios en cómo funciona."))):
        if k in kinds:
            lines.append(text)
    lines.append("")
    lines.append(tr("1. Para instalarla escribe:   uc instalar"))
    lines.append(tr("2. Después reinicia con:      reboot"))
    lines.append(tr("Si la nueva no arranca bien, PyOS vuelve sola a la de ahora."))
    box(lines)


def uc_login_notice():
    """Term 2.0: al entrar, el estado de UC que el usuario tiene que conocer (G1 AC5)."""
    try:
        info = syscall(101)
    except Exception:
        return
    if type(info) is not dict or not info.get("available"):
        return
    sets = info.get("sets") or {}
    if info.get("trial"):
        print(tr("[UC] arranque de PRUEBA de PyOS %s: se confirmará solo si los servicios esenciales "
              "siguen sanos") % info.get("version"))
        return
    other = [n for n in sets if n != info.get("booted")]
    if other and info.get("active") == other[0] and sets[other[0]]["state"] == "probando":
        print(tr("[UC] PyOS %s preparado: reinicia para probarlo (reboot)") % sets[other[0]]["version"])
    try:
        last = read_file("/var/lib/uc/history").decode().splitlines()[-1]
    except (OSError, IndexError):
        return
    if " vuelta-atras " in last:
        print(tr("[UC] la última actualización no se confirmó: se volvió a la versión anterior "
              "(uc historial)"))


def session_user():
    """Nombre de la cuenta de esta sesión (3.0). Lo pasa login (`sh --usuario NOMBRE`); si no,
    se pregunta a authd, que da la lista de cuentas a cualquiera."""
    uid = syscall(114)                      # getuid
    if type(uid) is not int:
        return "?"
    if uid == 0:
        return "root"
    try:
        fd = chan_connect("auth")
        try:
            chan_send(fd, {"op": "users"})
            for u in chan_recv(fd).get("users", []):
                if u["uid"] == uid:
                    return u["nombre"]
        finally:
            close(fd)
    except (OSError, EOFError, AttributeError):
        pass
    return "invitado" if uid >= 60000 else "uid%d" % uid


def main(argv):
    script = None
    user = None
    if len(argv) > 2 and argv[1] == "--usuario":
        user = argv[2]
        argv = argv[:1] + argv[3:]
    if len(argv) > 1:
        script = open(argv[1])
    src = script if script is not None else STDIN
    status = 0
    bus = None
    editor = None
    if script is None:
        if user is None:
            user = session_user()
        hist_load()
        uc_login_notice()
        bus = notices_connect()
        if console_input():
            editor = LineEditor()
    while True:
        reap_jobs()
        if script is None:
            if bus is not None:
                bus = notices_show(bus)
            prompt = user + "@pyos:" + getcwd() + "# "  # «# » siempre: guiones de la 2.x
            if status and editor is not None:
                prompt = "[%d] " % status + prompt     # 5.0.0: la última orden falló
            if editor is None:
                write(STDOUT, prompt)
        if editor is not None:
            line = editor.readline(prompt)
        else:
            line = readline(src)
        if not line:
            if script is None:
                print("exit")
            return status
        if script is None:
            text = line.strip()
            exp = hist_expand(text)
            if exp is None:
                eprint(tr("sh: %s: no está en el historial") % text)
                status = 1
                continue
            if exp != text:
                print(exp)
            hist_add(exp)
            line = exp
        try:
            toks = tokenize(line.strip())
            if not toks:
                continue
            cmds, bg = parse(toks)
            if cmds:
                status = run(cmds, bg)
                if toks[0] == "idioma":         # la shell sigue abierta: que cambie con él
                    i18n_init()
        except ValueError as e:
            eprint(tr("sh: error de sintaxis: ") + str(e))
            status = 2
        except OSError as e:
            msg = e.args[1] if len(e.args) > 1 else str(e)
            eprint("sh: " + msg)
            status = 127 if e.args and e.args[0] == 2 else 1
