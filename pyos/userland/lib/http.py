# /lib/http.py — cliente HTTP/1.0 mínimo. include("/lib/http.py")
#
#   http_get(url, limit, progress)            -> (estado, cabeceras, cuerpo, url final)
#   http_stream(url, sink, limit, progress)   -> (estado, cabeceras, bytes, url final)
#
# 3.0: el cuerpo se entrega por trozos (sink) y nunca se junta entero en memoria salvo en
# http_get. Así wget baja ficheros grandes: una sola operación de la PVM no puede tocar más de
# un millón de elementos (limits.MAX_ITEMS) y un .ucb de varios MiB pasaba de ahí.
HTTP_HEAD_MAX = 32 * 1024
PIECE = 16384


def parse_url(url):
    if "://" in url:
        scheme, rest = url.split("://", 1)
    else:
        scheme, rest = "http", url
    if scheme != "http":
        raise OSError(93, tr("solo http:// aquí (para https:// usa /lib/https.py)"))
    for c in rest:                          # nada de espacios ni controles en la petición
        if ord(c) <= 32 or ord(c) == 127:
            raise OSError(22, tr("URL no válida"))
    host, _, path = rest.partition("/")
    path = "/" + path
    port = 80
    if ":" in host:
        host, p = host.split(":", 1)
        if not p.isdigit() or not 0 < int(p) < 65536:
            raise OSError(22, tr("URL no válida"))
        port = int(p)
    return host, port, path


def _head(fd):
    """Lee hasta el final de las cabeceras. Devuelve (estado, cabeceras, resto del cuerpo)."""
    buf = b""
    while b"\r\n\r\n" not in buf:
        if len(buf) > HTTP_HEAD_MAX:
            raise OSError(71, tr("cabeceras HTTP demasiado largas"))
        chunk = read(fd, PIECE)
        if not chunk:
            raise OSError(71, tr("respuesta HTTP inválida"))
        buf += chunk
    head, _, rest = buf.partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    try:
        status = int(lines[0].split()[1])
    except (IndexError, ValueError):
        raise OSError(71, tr("respuesta HTTP inválida"))
    hdrs = {}
    for l in lines[1:]:
        if ":" in l:
            k, v = l.split(":", 1)
            hdrs[k.strip().lower()] = v.strip()
    return status, hdrs, rest


def http_stream(url, sink, limit=64 * 1024 * 1024, progress=None, redirects=3):
    """Pasa el cuerpo a `sink(trozo)` según llega. Devuelve (estado, cabeceras, bytes, url)."""
    for _ in range(redirects + 1):
        host, port, path = parse_url(url)
        fd = socket("tcp")
        try:
            connect(fd, host, port)
            req = "GET %s HTTP/1.0\r\nHost: %s\r\nUser-Agent: PyOS/3 (Python)\r\nConnection: close\r\n\r\n" % (path, host)
            send_all(fd, req)
            status, hdrs, rest = _head(fd)
            if status in (301, 302, 303, 307, 308) and "location" in hdrs:
                loc = hdrs["location"]
                if loc.startswith("/"):
                    loc = "http://%s%s%s" % (host, ":%d" % port if port != 80 else "", loc)
                url = loc
                continue
            cl = hdrs.get("content-length", "")
            left = int(cl) if cl.isdigit() else None
            if left is not None and left > limit:
                raise OSError(27, tr("el fichero es demasiado grande (%d bytes; máximo %d)") % (left, limit))
            total = 0
            chunk = rest
            while True:
                if chunk:
                    if left is not None:
                        chunk = chunk[:left - total]
                    total += len(chunk)
                    if total > limit:
                        raise OSError(27, tr("el fichero es demasiado grande (máximo %d bytes)") % limit)
                    sink(chunk)
                    if progress is not None:
                        progress(total)
                if left is not None and total >= left:
                    break
                chunk = read(fd, PIECE)
                if not chunk:
                    if left is not None and total < left:
                        raise OSError(71, tr("descarga cortada: %d de %d bytes") % (total, left))
                    break
            return status, hdrs, total, url
        finally:
            close(fd)
    raise OSError(31, tr("demasiadas redirecciones"))


def http_get(url, limit=1024 * 1024, progress=None, redirects=3):
    """Devuelve (estado, cabeceras dict, cuerpo bytes, url final). Para cuerpos pequeños (por
    defecto, hasta 1 MiB); lo grande, con http_stream."""
    parts = []
    status, hdrs, n, final = http_stream(url, parts.append, limit, progress, redirects)
    return status, hdrs, b"".join(parts), final
