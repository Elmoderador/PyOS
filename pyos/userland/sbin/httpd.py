# /sbin/httpd [puerto] — servidor web: sirve /var/www y genera /estado con datos del sistema
ROOT = "/var/www"
TYPES = {"html": "text/html; charset=utf-8", "txt": "text/plain; charset=utf-8",
         "css": "text/css", "js": "application/javascript", "png": "image/png", "py": "text/plain"}


def status_page():
    u = uname()
    rows = []
    for name, t in listdir("/proc"):
        if name.isdigit():
            try:
                rows.append("<tr><td>%s</td><td>%s</td></tr>" % (
                    name, read_file("/proc/%s/cmdline" % name).decode().strip()))
            except OSError:
                pass
    return (tr("<html><head><title>PyOS</title></head><body style='font-family:monospace'>"
            "<h1>%s %s</h1><p>Encendido: %d s</p><pre>%s</pre><h2>Procesos</h2>"
            "<table border=1>%s</table></body></html>") % (
                u[0], u[2], uptime_ms() // 1000, read_file("/proc/meminfo").decode(), "".join(rows))).encode()


READ_TIMEOUT_MS = 10000      # cabeceras completas en 10 s o se corta
WRITE_TIMEOUT_MS = 20000     # y la respuesta tiene que salir en 20 s (clientes que no leen)
MAX_CONNS = 32               # conexiones a la vez; al llenarse, sale la más antigua a medias
MAX_REQ = 8192


def esc(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def clean(path):
    return "".join(c if " " < c < "\x7f" else "?" for c in path[:200])


def respond(req):
    """Petición completa -> (respuesta, código, ruta)."""
    line = req.split(b"\r\n", 1)[0].decode("latin-1", "replace").split()
    path = line[1] if len(line) > 1 else "/"
    code, ctype = 200, "text/html; charset=utf-8"
    if path == "/estado":
        body = status_page()
    else:
        p = ROOT + ("/index.html" if path == "/" else path.split("?")[0])
        if not path.startswith("/") or ".." in p.split("/"):
            code, body = 403, b"prohibido"
        else:
            try:
                body = read_file(p)
                ctype = TYPES.get(p.rsplit(".", 1)[-1], "application/octet-stream")
            except OSError:
                # escapada: la ruta la escribe el cliente (antes, XSS reflejado)
                code, body = 404, (tr("<h1>404</h1><p>no existe: %s</p>") % esc(path)).encode("utf-8", "replace")
    hdr = "HTTP/1.0 %d %s\r\nServer: PyOS-httpd\r\nContent-Type: %s\r\nContent-Length: %d\r\n\r\n" % (
        code, {200: "OK", 403: "Forbidden", 404: "Not Found"}[code], ctype, len(body))
    return hdr.encode() + body, code, path


class Conn:
    def __init__(self, fd, ip, now):
        self.fd, self.ip = fd, ip
        self.req = bytearray()
        self.out = None              # respuesta pendiente (bytes) cuando ya se está enviando
        self.off = 0
        self.born = now
        self.deadline = now + READ_TIMEOUT_MS


class Server:
    """Bucle de eventos: un solo proceso atiende todas las conexiones a la vez, así que un
    cliente lento (o que no envía nada) no retrasa a los demás. Los conjuntos de lectura y
    escritura se mantienen al día (no se recorren todas las conexiones en cada vuelta) y los
    plazos se revisan una vez por segundo."""

    def __init__(self, srv):
        self.srv = srv
        self.conns = {}
        self.reading = set()
        self.writing = set()

    def drop(self, c, why=None):
        if why:
            print(tr("httpd: %s %s, cerrada") % (c.ip, why))
        del self.conns[c.fd]
        self.reading.discard(c.fd)
        self.writing.discard(c.fd)
        close(c.fd)

    def readable(self, c, now):
        try:
            d = read(c.fd, 4096)
        except OSError as e:
            if e.errno != EAGAIN:
                self.drop(c)
            return
        if d:
            c.req += d
        if b"\r\n\r\n" in c.req or len(c.req) >= MAX_REQ or not d:
            if not c.req:
                self.drop(c)
                return
            c.out, code, path = respond(bytes(c.req))
            c.deadline = now + WRITE_TIMEOUT_MS
            self.reading.discard(c.fd)
            self.writing.add(c.fd)
            print(tr("httpd: %s %s %d") % (c.ip, clean(path), code))
            self.writable(c)

    def writable(self, c):
        try:
            c.off += write(c.fd, c.out[c.off:])
        except OSError as e:
            if e.errno != EAGAIN:
                self.drop(c)
            return
        if c.off >= len(c.out):
            self.drop(c)

    def accept_all(self, now):
        """Acepta todo lo que espera. Lleno: echa a la conexión más antigua que aún no ha
        terminado de enviar su petición (las de un Slowloris), no a la nueva."""
        while True:
            try:
                fd, ip, rport = accept(self.srv)
            except OSError:
                return
            if len(self.conns) >= MAX_CONNS:
                if not self.reading:
                    close(fd)
                    continue
                oldest = min(self.reading, key=lambda f: self.conns[f].born)
                self.drop(self.conns[oldest], tr("expulsada para hacer sitio"))
            set_nonblock(fd)
            self.conns[fd] = Conn(fd, ip, now)
            self.reading.add(fd)

    def sweep(self, now):
        for c in [c for c in self.conns.values() if now >= c.deadline]:
            self.drop(c, tr("sin petición a tiempo") if c.out is None else tr("no lee la respuesta"))

    def run(self):
        set_nonblock(self.srv)
        srv, conns = self.srv, self.conns
        next_sweep = uptime_ms() + 1000
        while True:
            wait = max(0, next_sweep - uptime_ms()) if conns else None
            try:
                rd, wr = poll([srv] + list(self.reading), list(self.writing), wait)
            except OSError as e:
                if e.errno == EINTR:
                    continue
                raise
            now = uptime_ms()
            for fd in rd:
                if fd == srv:
                    self.accept_all(now)
                else:
                    c = conns.get(fd)
                    if c is not None:
                        self.readable(c, now)
            for fd in wr:
                c = conns.get(fd)
                if c is not None:
                    self.writable(c)
            if now >= next_sweep:
                self.sweep(now)
                next_sweep = now + 1000


def main(argv):
    port = int(argv[1]) if len(argv) > 1 else 80
    srv = socket("tcp")
    bind(srv, port)
    listen(srv, 16)
    print(tr("httpd: escuchando en el puerto %d") % port)
    Server(srv).run()
