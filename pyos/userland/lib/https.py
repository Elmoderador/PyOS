# /lib/https.py — HTTP/1.1 sobre TLS 1.3 para UC en línea. include("/lib/https.py")
#   st, hdrs, body = https_get("https://api.github.com/repos/x/y/releases?per_page=30")
#   https_download(url, path, offset=0, on_chunk=None)    -> (estado, cabeceras, bytes escritos)
# Sigue redirecciones (301/302/303/307/308, como mucho 5, solo a https://). Cuerpo con
# Content-Length o chunked. Límite de cuerpo en memoria: 2 MiB (https_get).
include("/lib/tls.py")

HTTP_BODY_MAX = 2 * 1024 * 1024
HTTP_HEAD_MAX = 32 * 1024
CHUNK_LINE_MAX = 64                     # "<hex>[;ext]" de un trozo chunked
UA = "PyOS-UC/2.0"
_HEXDIG = "0123456789abcdefABCDEF"


def _num(s):
    """Solo cifras ASCII (str.isdigit() acepta '²' o '٣', e int() falla o los convierte)."""
    if not s or len(s) > 18:
        return False
    for c in s:
        if c not in "0123456789":
            return False
    return True


class HTTPError(Exception):
    pass


def split_url(url):
    if type(url) is not str or not url.startswith("https://"):
        raise HTTPError(tr("solo se admite https:// (%s)") % str(url)[:40])
    for c in url:                         # 2.0.1: nada de espacios ni controles (inyección
        if ord(c) <= 32 or ord(c) >= 127:  # de cabeceras en la petición)
            raise HTTPError(tr("URL no válida"))
    rest = url[8:]
    host, sep, path = rest.partition("/")
    port = 443
    if ":" in host:
        host, p = host.split(":", 1)
        if not _num(p) or len(p) > 5 or not 1 <= int(p) <= 65535:
            raise HTTPError(tr("URL no válida"))
        port = int(p)
    if not host or any(c in host for c in "@\\?#"):
        raise HTTPError(tr("URL no válida"))
    return host.lower(), port, "/" + path


class _Resp:
    def __init__(self, t):
        self.t = t
        self.buf = b""
        self.eof = False

    def more(self):
        d = self.t.recv(65536)
        if not d:
            self.eof = True
        self.buf += d
        return bool(d)

    def head(self):
        while b"\r\n\r\n" not in self.buf:
            if len(self.buf) > HTTP_HEAD_MAX or not self.more():
                raise HTTPError(tr("cabeceras HTTP incompletas"))
        raw, self.buf = self.buf.split(b"\r\n\r\n", 1)
        lines = raw.decode("latin-1").split("\r\n")
        parts = lines[0].split(" ", 2)
        if len(parts) < 2 or not parts[0].startswith("HTTP/1.") or not _num(parts[1]) \
                or len(parts[1]) != 3:
            raise HTTPError(tr("respuesta HTTP no válida"))
        hdrs = {}
        for l in lines[1:]:
            k, sep, v = l.partition(":")
            if sep:
                hdrs[k.strip().lower()] = v.strip()
        return int(parts[1]), hdrs

    def body(self, hdrs, sink, limit):
        total = 0
        if hdrs.get("transfer-encoding", "").lower() == "chunked":
            while True:
                while b"\r\n" not in self.buf:
                    if len(self.buf) > CHUNK_LINE_MAX:
                        raise HTTPError(tr("cuerpo chunked no válido"))
                    if not self.more():
                        raise HTTPError(tr("cuerpo chunked truncado"))
                line, self.buf = self.buf.split(b"\r\n", 1)
                digits = line.split(b";")[0].strip().decode("latin-1")
                if not digits or len(digits) > 8 or any(c not in _HEXDIG for c in digits):
                    raise HTTPError(tr("cuerpo chunked no válido"))
                size = int(digits, 16)
                if size == 0:
                    return total
                if total + size > limit:          # antes de leerlo: nada de acumular sin tope
                    raise HTTPError(tr("cuerpo demasiado grande"))
                left = size                         # 3.0: el trozo se entrega según llega (un
                while left > 0:                     # trozo de varios MiB no cabe de una vez)
                    if not self.buf and not self.more():
                        raise HTTPError(tr("cuerpo chunked truncado"))
                    piece = self.buf[:left]
                    self.buf = self.buf[len(piece):]
                    left -= len(piece)
                    sink(piece)
                total += size
                while len(self.buf) < 2:
                    if not self.more():
                        raise HTTPError(tr("cuerpo chunked truncado"))
                if self.buf[:2] != b"\r\n":
                    raise HTTPError(tr("cuerpo chunked no válido"))
                self.buf = self.buf[2:]
        n = hdrs.get("content-length")
        left = int(n) if n is not None and _num(n) else None
        if left is not None and left > limit:
            raise HTTPError(tr("cuerpo demasiado grande"))
        while left is None or left > 0:
            if not self.buf and not self.more():
                if left:
                    raise HTTPError(tr("cuerpo truncado (faltan %d bytes)") % left)
                return total
            chunk = self.buf if left is None else self.buf[:left]
            self.buf = self.buf[len(chunk):]
            total += len(chunk)
            if left is not None:
                left -= len(chunk)
            if total > limit:
                raise HTTPError(tr("cuerpo demasiado grande"))
            sink(chunk)
        return total


def _request(url, extra, sink, limit, roots=None, hops=5, accept=None):
    """`sink(trozo)` recibe el cuerpo. Con `accept(estado, cabeceras)`, solo si devuelve True."""
    for _ in range(hops + 1):
        host, port, path = split_url(url)
        t = tls_connect(host, port, roots)
        try:
            req = "GET %s HTTP/1.1\r\nHost: %s\r\nUser-Agent: %s\r\nAccept: */*\r\nConnection: close\r\n%s\r\n" % (
                path, host, UA, "".join("%s: %s\r\n" % kv for kv in extra.items()))
            t.send(req.encode("latin-1"))
            r = _Resp(t)
            st, hdrs = r.head()
            if st in (301, 302, 303, 307, 308) and "location" in hdrs:
                loc = hdrs["location"]
                if loc.startswith("/") and not loc.startswith("//"):
                    url = "https://%s%s%s" % (host, ":%d" % port if port != 443 else "", loc)
                elif loc.startswith("https://"):
                    url = loc
                else:
                    raise HTTPError(tr("redirección no válida"))
                continue
            take = accept(st, hdrs) if accept is not None else True
            n = r.body(hdrs, sink, limit) if take and st not in (204, 304) else 0
            return st, hdrs, n
        finally:
            t.close()
    raise HTTPError(tr("demasiadas redirecciones"))


def https_get(url, headers=None, roots=None):
    out = []
    st, hdrs, n = _request(url, headers or {}, out.append, HTTP_BODY_MAX, roots)
    return st, hdrs, b"".join(out)


def https_download(url, path, offset=0, on_chunk=None, roots=None, limit=64 * 1024 * 1024):
    """Descarga a `path` (añade desde `offset` con Range si offset > 0). Devuelve
    (estado, cabeceras, bytes nuevos escritos)."""
    extra = {"Range": "bytes=%d-" % offset} if offset else {}
    fd = open(path, O_WRONLY | O_CREAT | (O_APPEND if offset else O_TRUNC))
    try:
        def sink(chunk):
            write(fd, chunk)
            if on_chunk is not None:
                on_chunk(len(chunk))

        def accept(st, hdrs):
            """2.0.1: solo se escribe lo que se pidió. Sin Range, un 200; con Range, un 206
            que empieza justo en `offset`. Lo demás no toca el fichero."""
            if not offset:
                return st == 200
            if st != 206:
                return False
            cr = hdrs.get("content-range", "")
            first = cr[6:].split("-", 1)[0] if cr.startswith("bytes ") else ""
            if not _num(first) or int(first) != offset:
                raise HTTPError(tr("el servidor devolvió otro trozo (%s)") % cr[:40])
            return True
        st, hdrs, n = _request(url, extra, sink, limit - offset if offset else limit, roots,
                               accept=accept)
    finally:
        close(fd)
    if offset and st == 200:              # el servidor no admite Range: vuelve a empezar
        return https_download(url, path, 0, on_chunk, roots, limit)
    return st, hdrs, n

