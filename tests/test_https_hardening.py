"""/lib/https.py frente a un servidor hostil (2.0.1). Se ejecuta fuera de PyOS con un TLS falso
que entrega lo que el "servidor" quiera, para probar solo el análisis HTTP.

Fallos que había en 2.0.0 y que estas pruebas cierran:
- chunked: tamaño negativo o "0x.." aceptado (int(x, 16)), y un trozo enorme se acumulaba en
  memoria antes de mirar el límite (agotaba la memoria del proceso);
- redirección relativa sin "/" o a http:// construía una URL de otro host o fallaba con
  ValueError; perdía el puerto;
- URL con espacios o saltos de línea: inyección de cabeceras en la petición;
- reanudar con Range: un 200 completo se AÑADÍA al fichero a medias antes de empezar de
  nuevo, y un 206 que empieza en otro byte se aceptaba.
"""
import random
from pathlib import Path

import pytest

LIB = Path(__file__).resolve().parent.parent / "pyos" / "userland" / "lib" / "https.py"


class FakeTLS(object):
    def __init__(self, script, log):
        self.script = list(script)
        self.log = log

    def send(self, data):
        self.log.append(data)

    def recv(self, n):
        return self.script.pop(0) if self.script else b""

    def close(self):
        pass


def lib(responses, files=None):
    """responses: lista (una por conexión) de listas de trozos que devuelve el servidor."""
    files = {} if files is None else files
    log, conns = [], []
    ns = {"tr": lambda s: s, "include": lambda p: None, "O_WRONLY": 1, "O_CREAT": 2,
          "O_APPEND": 4, "O_TRUNC": 8}
    queue = list(responses)

    def tls_connect(host, port, roots=None):
        conns.append((host, port))
        return FakeTLS(queue.pop(0) if queue else [], log)
    fds = {}

    def open_(path, flags):
        if flags & 8 or path not in files:
            files[path] = b""
        fds[len(fds) + 3] = path
        return len(fds) + 2

    def write(fd, data):
        files[fds[fd]] += bytes(data)
    ns.update(tls_connect=tls_connect, open=open_, write=write, close=lambda fd: None)
    exec(compile(LIB.read_text("utf-8"), str(LIB), "exec"), ns)
    return ns, log, conns, files


def resp(status, body=b"", headers=None):
    h = "".join("%s: %s\r\n" % kv for kv in (headers or {}).items())
    return [("HTTP/1.1 %s X\r\n%s\r\n" % (status, h)).encode() + body]


def chunked(*parts):
    return [b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n" + b"".join(parts)]


def test_chunked_correcto():
    L, _, _, _ = lib([chunked(b"3\r\nabc\r\n4;ext=1\r\ndefg\r\n0\r\n\r\n")])
    assert L["https_get"]("https://h/x")[2] == b"abcdefg"


@pytest.mark.parametrize("body", [
    b"-5\r\nabc\r\n0\r\n\r\n",                 # negativo
    b"0x3\r\nabc\r\n0\r\n\r\n",                # prefijo que int(x, 16) aceptaba
    b"3\r\nabcXY0\r\n\r\n",                     # sin CRLF tras el trozo
    b"zz\r\nabc\r\n0\r\n\r\n",
    b"123456789\r\nabc",                        # más de 8 cifras
    b"7fffffff\r\n" + b"a" * 1000,              # 2 GiB: se corta antes de leer
    b"a" * 200,                                 # línea de tamaño sin fin
])
def test_chunked_hostil_se_rechaza_con_httperror(body):
    L, _, _, _ = lib([chunked(body)])
    with pytest.raises(L["HTTPError"]):
        L["https_get"]("https://h/x")


def test_chunked_enorme_no_acumula_memoria():
    """El servidor promete un trozo de 3 MiB (> límite de 2 MiB) y lo va mandando: se corta al
    leer la línea de tamaño, sin pedir ni un byte del cuerpo."""
    big = [b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n300000\r\n"] + [b"a" * 65536] * 60
    L, _, _, _ = lib([big])
    fake = []
    orig = L["_Resp"].more

    def more(self):
        fake.append(len(self.buf))
        return orig(self)
    L["_Resp"].more = more
    with pytest.raises(L["HTTPError"], match="demasiado grande"):
        L["https_get"]("https://h/x")
    assert max(fake) < 200


@pytest.mark.parametrize("url", ["https://h/a b", "https://h/a\r\nX-Inyectada: 1",
                                 "https://h/\x00", "https://h:99999/", "https://h:x/",
                                 "https://u@h/", "http://h/", "https://hé/"])
def test_url_no_valida(url):
    L, log, _, _ = lib([resp(200, b"ok", {"Content-Length": "2"})])
    with pytest.raises(L["HTTPError"]):
        L["https_get"](url)
    assert log == []                            # no se llegó a enviar nada


def test_redirecciones():
    L, log, conns, _ = lib([resp(302, b"", {"Location": "/otra"}),
                            resp(301, b"", {"Location": "https://cdn.test/f"}),
                            resp(200, b"ok", {"Content-Length": "2"})])
    assert L["https_get"]("https://h:8443/x")[2] == b"ok"
    assert conns == [("h", 8443), ("h", 8443), ("cdn.test", 443)]       # conserva el puerto


@pytest.mark.parametrize("loc", ["http://h/x", "otra", "//evil.test/x", "ftp://x/",
                                 "https://h/a b"])
def test_redireccion_no_valida(loc):
    L, _, conns, _ = lib([resp(302, b"", {"Location": loc}), resp(200, b"ok", {"Content-Length": "2"})])
    with pytest.raises(L["HTTPError"]):
        L["https_get"]("https://h/x")
    assert len(conns) == 1


def test_reanudar_con_200_no_ensucia_el_fichero():
    files = {"/c/f": b"abc"}
    L, log, _, files = lib([resp(200, b"abcdef", {"Content-Length": "6"}),
                            resp(200, b"abcdef", {"Content-Length": "6"})], files)
    st, _, _ = L["https_download"]("https://h/f", "/c/f", 3, limit=6)
    assert st == 200 and files["/c/f"] == b"abcdef"
    assert b"Range: bytes=3-" in log[0] and b"Range" not in log[1]


def test_reanudar_con_206_de_otro_trozo_se_rechaza():
    files = {"/c/f": b"abc"}
    L, _, _, files = lib([resp(206, b"XYZdef", {"Content-Length": "6",
                                                 "Content-Range": "bytes 0-5/6"})], files)
    with pytest.raises(L["HTTPError"], match="otro trozo"):
        L["https_download"]("https://h/f", "/c/f", 3, limit=6)
    assert files["/c/f"] == b"abc"


def test_reanudar_bien():
    files = {"/c/f": b"abc"}
    L, _, _, files = lib([resp(206, b"def", {"Content-Length": "3",
                                              "Content-Range": "bytes 3-5/6"})], files)
    assert L["https_download"]("https://h/f", "/c/f", 3, limit=6)[0] == 206
    assert files["/c/f"] == b"abcdef"


def test_404_no_escribe_el_cuerpo():
    L, _, _, files = lib([resp(404, b"<html>no</html>", {"Content-Length": "15"})])
    assert L["https_download"]("https://h/f", "/c/f")[0] == 404
    assert files["/c/f"] == b""


def test_fuzz_respuestas_solo_httperror():
    rnd = random.Random(2001)
    good = (b"HTTP/1.1 200 OK\r\nContent-Type: x\r\nTransfer-Encoding: chunked\r\n\r\n"
            b"5\r\nhello\r\n3;a=b\r\nabc\r\n0\r\n\r\n")
    for _ in range(3000):
        b = bytearray(good)
        for _ in range(rnd.randint(1, 5)):
            i = rnd.randrange(len(b))
            r = rnd.random()
            if r < 0.4:
                b[i] = rnd.randrange(256)
            elif r < 0.7:
                del b[i]
            else:
                b.insert(i, rnd.choice(b"\r\n0123456789abcdefxX-; :"))
        L, _, _, _ = lib([[bytes(b)]])
        try:
            L["https_get"]("https://h/x")
        except L["HTTPError"]:
            pass


# ------------------------------------------------------------------ Retry-After (ucnet)
def _rate_wait():
    import time
    ns = {"tr": lambda s: s, "include": lambda p: None, "time": time.time, "UC_DIR": "/x",
          "https_get": None, "HTTPError": Exception, "O_WRONLY": 1, "O_CREAT": 2,
          "O_APPEND": 4, "O_TRUNC": 8}
    exec(compile(LIB.read_text(encoding="utf-8"), "https.py", "exec"), ns)
    src = LIB.with_name("ucnet.py").read_text(encoding="utf-8")
    exec(compile(src, "ucnet.py", "exec"), ns)
    return ns["_rate_wait"], ns["RATE_MAX"]


@pytest.mark.parametrize("hdrs,want", [
    ({"retry-after": "1200"}, 1200),
    ({"retry-after": "99999999999"}, 24 * 3600),       # 2.0.0: bloqueaba UC 1 157 407 días
    ({"retry-after": "0"}, 1),
    ({"retry-after": "³00"}, 3600),                    # cifras no ASCII: se ignora
    ({"x-ratelimit-reset": "99999999999"}, 24 * 3600),
    ({}, 3600),
])
def test_retry_after_acotado(hdrs, want):
    wait, top = _rate_wait()
    assert top == 24 * 3600
    assert wait(hdrs) == want
