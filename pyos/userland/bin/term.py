# term — Term 2.0: varias sesiones de shell en la consola de texto (G1, docs/spec/FASE5.md).
#   term            abre el multiplexor con una sesión
#   Alt+1..9  cambia de sesión     Alt+N  sesión nueva     Alt+X  cierra la sesión activa
#   Alt+Q     sale (cierra todas)  Ctrl+C solo a la orden en marcha de la sesión activa
# Cada sesión es un `sh` propio (su sesión de procesos y sus trabajos), conectado por tuberías
# como las terminales de LOOK; term pinta en pantalla la sesión activa y guarda las demás.
MAX_SESSIONS = 9
HIST = 200


class VT:
    """Terminal mínima: texto, \\r \\n \\b \\t y las secuencias CSI que usan los programas de
    PyOS (A B C D H J K m). Lo que no entiende lo ignora."""

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        self.grid = [[" "] * cols for _ in range(rows)]
        self.r = self.c = 0
        self.state = 0
        self.params = ""
        self.pend = b""

    def scroll(self):
        del self.grid[0]
        self.grid.append([" "] * self.cols)

    def put(self, ch):
        if self.c >= self.cols:
            self.c = 0
            self.newline()
        self.grid[self.r][self.c] = ch
        self.c += 1

    def newline(self):
        if self.r == self.rows - 1:
            self.scroll()
        else:
            self.r += 1

    def csi(self, final):
        ps = [int(x) if x.isdigit() else 0 for x in self.params.split(";")] if self.params else []
        n = (ps[0] if ps and ps[0] else 1)
        if final == "A":
            self.r = max(0, self.r - n)
        elif final == "B":
            self.r = min(self.rows - 1, self.r + n)
        elif final == "C":
            self.c = min(self.cols - 1, self.c + n)
        elif final == "D":
            self.c = max(0, self.c - n)
        elif final == "H":
            self.r = min(self.rows - 1, max(0, (ps[0] if ps else 1) - 1))
            self.c = min(self.cols - 1, max(0, (ps[1] if len(ps) > 1 else 1) - 1))
        elif final == "J":
            if (ps[0] if ps else 0) == 2:
                self.grid = [[" "] * self.cols for _ in range(self.rows)]
                self.r = self.c = 0
            else:
                for j in range(self.c, self.cols):
                    self.grid[self.r][j] = " "
                for i in range(self.r + 1, self.rows):
                    self.grid[i] = [" "] * self.cols
        elif final == "K":
            for j in range(self.c, self.cols):
                self.grid[self.r][j] = " "

    def feed(self, data):
        text = (self.pend + data).decode("utf-8", "replace") if not self.pend else \
            (self.pend + data).decode("utf-8", "replace")
        self.pend = b""
        for ch in text:
            if self.state == 1:
                self.state = 2 if ch == "[" else 0
                self.params = ""
                continue
            if self.state == 2:
                if ch.isdigit() or ch in ";?":
                    self.params += ch
                    continue
                self.state = 0
                self.csi(ch)
                continue
            if ch == "\x1b":
                self.state = 1
            elif ch == "\n":
                self.c = 0
                self.newline()
            elif ch == "\r":
                self.c = 0
            elif ch == "\b":
                self.c = max(0, self.c - 1)
            elif ch == "\t":
                for _ in range(8 - self.c % 8):
                    self.put(" ")
            elif ch >= " ":
                self.put(ch)

    def text(self, i):
        return "".join(self.grid[i]).rstrip()


class Session:
    def __init__(self, num, cols, rows):
        self.num = num
        self.vt = VT(cols, rows)
        self.line = ""
        self.dead = None
        rin, win = pipe()
        rout, wout = pipe()
        ttyctl("winsize", (cols, rows))
        try:
            self.pid = spawn("/bin/sh.py", ["sh"], {0: rin, 1: wout, 2: wout}, getcwd())
        finally:
            ttyctl("winsize", None)
            close(rin)
            close(wout)
        self.fd_in, self.fd_out = win, rout
        set_nonblock(rout)

    def pump(self):
        got = 0
        while self.fd_out is not None and got < 32768:
            try:
                d = read(self.fd_out, 4096)
            except OSError as e:
                if e.errno == EAGAIN:
                    break
                d = b""
            if not d:
                close(self.fd_out)
                self.fd_out = None
                break
            self.vt.feed(d)
            got += len(d)
        if self.dead is None:
            try:
                p, st = waitpid(self.pid, True)
            except OSError:
                p, st = self.pid, 0
            if p == self.pid and self.fd_out is None:
                self.dead = st
                self.vt.feed(b"\n[sesion terminada] Alt+X la cierra\n")
                got += 1
        return got

    def send(self, text):
        if self.fd_in is not None:
            try:
                write(self.fd_in, text)
            except OSError:
                pass

    def key(self, k):
        if self.dead is not None:
            return
        if k == "\r" or k == "\n":
            self.vt.feed(b"\n")
            self.send(self.line + "\n")
            self.line = ""
        elif k in ("\x7f", "\b"):
            if self.line:
                self.line = self.line[:-1]
                self.vt.feed(b"\b \b")
        elif k == "\x04":
            if not self.line and self.fd_in is not None:
                close(self.fd_in)
                self.fd_in = None
        elif k == "\x03":
            self.interrupt()
        elif k >= " ":
            self.line += k
            self.vt.feed(k.encode("utf-8"))

    def interrupt(self):
        """SIGINT al grupo en primer plano lanzado por el sh de ESTA sesión (como LOOK)."""
        self.vt.feed(b"^C")
        try:
            fg = ttyctl("fg")
        except OSError:
            fg = []
        hit = False
        for pid in fg:
            st = proc_status(pid)
            if st.get("PPid") == str(self.pid):
                pg = st.get("Pgid", "")
                try:
                    kill(-int(pg) if pg.isdigit() and int(pg) > 1 else pid, SIGINT)
                    hit = True
                except OSError:
                    pass
        if not hit:
            self.vt.feed(b"\n")
            self.line = ""
            self.send("\n")

    def close(self):
        if self.dead is None:
            for sig in (SIGTERM, SIGKILL):
                try:
                    kill(self.pid, sig)
                except OSError:
                    pass
        for fd in (self.fd_in, self.fd_out):
            if fd is not None:
                try:
                    close(fd)
                except OSError:
                    pass
        try:
            waitpid(self.pid, True)
        except OSError:
            pass


def proc_status(pid):
    out = {}
    try:
        for l in read_file("/proc/%d/status" % pid).decode().splitlines():
            k, _, v = l.partition(":")
            out[k.strip()] = v.strip()
    except OSError:
        pass
    return out


class Term:
    def __init__(self):
        cols, rows = ttyctl("size")
        self.cols, self.rows = max(20, cols), max(5, rows - 1)
        self.sessions = []
        self.active = 0
        self.drawn = [None] * (self.rows + 1)

    def new(self):
        if len(self.sessions) >= MAX_SESSIONS:
            return
        used = set(s.num for s in self.sessions)
        num = min(n for n in range(1, MAX_SESSIONS + 1) if n not in used)
        self.sessions.append(Session(num, self.cols, self.rows))
        self.sessions.sort(key=lambda s: s.num)
        self.active = [s.num for s in self.sessions].index(num)
        self.drawn = [None] * (self.rows + 1)

    def close_active(self):
        s = self.sessions.pop(self.active)
        s.close()
        self.active = max(0, min(self.active, len(self.sessions) - 1))
        self.drawn = [None] * (self.rows + 1)

    def status(self):
        parts = []
        for i, s in enumerate(self.sessions):
            mark = "[%d:sh%s]" if i == self.active else " %d:sh%s "
            parts.append(mark % (s.num, "*" if s.dead is not None else ""))
        return ("".join(parts) + tr("   Alt+N nueva · Alt+1..9 cambia · Alt+X cierra · Alt+Q sale"))[:self.cols]

    def paint(self):
        s = self.sessions[self.active]
        out = []
        for i in range(self.rows):
            t = s.vt.text(i)
            if t != self.drawn[i]:
                out.append("\x1b[%d;1H%s\x1b[K" % (i + 1, t))
                self.drawn[i] = t
        st = self.status()
        if st != self.drawn[self.rows]:
            out.append("\x1b[%d;1H\x1b[7m%s\x1b[K\x1b[0m" % (self.rows + 1, st.ljust(self.cols)))
            self.drawn[self.rows] = st
        if out:
            out.append("\x1b[%d;%dH" % (s.vt.r + 1, s.vt.c + 1))
            write(STDOUT, "".join(out))

    def run(self):
        ttyctl("raw", "nosig")
        write(STDOUT, "\x1b[2J")
        try:
            self.new()
            esc = False
            while self.sessions:
                busy = 0
                for s in self.sessions:
                    busy += s.pump()
                data = ttyctl("read", 256)
                for ch in data.decode("utf-8", "replace"):
                    if esc:
                        esc = False
                        if ch in "123456789":
                            nums = [x.num for x in self.sessions]
                            if int(ch) in nums:
                                self.active = nums.index(int(ch))
                                self.drawn = [None] * (self.rows + 1)
                            continue
                        if ch in "nN":
                            self.new()
                            continue
                        if ch in "xX":
                            self.close_active()
                            if not self.sessions:
                                break
                            continue
                        if ch in "qQ":
                            for s in self.sessions:
                                s.close()
                            self.sessions = []
                            break
                        self.sessions[self.active].key("\x1b")
                    if ch == "\x1b":
                        esc = True
                        continue
                    self.sessions[self.active].key(ch)
                if not self.sessions:
                    break
                self.paint()
                if not data and not busy:
                    sleep_ms(30)
        finally:
            ttyctl("raw", False)
            write(STDOUT, "\x1b[2J\x1b[1;1H")
        return 0


def main(argv):
    if len(argv) > 1:
        print(tr("uso: term     (Alt+N nueva sesión, Alt+1..9 cambia, Alt+X cierra, Alt+Q sale)"))
        return 0 if argv[1] in ("-h", "--help", "help") else 2
    return Term().run()
