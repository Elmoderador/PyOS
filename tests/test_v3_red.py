"""PyOS 3.0, red: wget baja ficheros grandes por HTTPS sin juntarlos en memoria (antes, más
de 1 MiB chocaba con limits.MAX_ITEMS), los escribe según llegan, trocea bien los cuerpos
chunked grandes, no deja un fichero a medias con el nombre final si la descarga se corta y lo
que baja es exactamente lo que se sirvió (hash del contenido)."""
import hashlib
import os

import pytest

pytest.importorskip("cryptography")

from tests.tlssim import PKI, http_response, run_tls_machine  # noqa: E402

BIG = os.urandom(3 * 1024 * 1024 + 12345)          # > 3 MiB: el .ucb que fallaba era de 3,8 MiB

HASHF = b'''
include("/lib/uclib.py")
def main(argv):
    h = hash_open("sha256")
    fd = open(argv[1])
    n = 0
    while True:
        d = read(fd, 65536)
        if not d:
            break
        write(h, d)
        n += len(d)
    close(fd)
    print("HASH", n, read(h, 64).decode())
'''


def chunked(body, size=700000):
    """Respuesta chunked con trozos más grandes que lo que llega en cada lectura."""
    out = [b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n"]
    for i in range(0, len(body), size):
        part = body[i:i + size]
        out.append(b"%x\r\n" % len(part) + part + b"\r\n")
    out.append(b"0\r\n\r\n")
    return b"".join(out)


def handler(host, method, path, hdrs):
    if path == "/grande.bin":
        return http_response(200, BIG)
    if path == "/trozos.bin":
        return chunked(BIG)
    if path == "/corto.bin":                          # anuncia más de lo que manda
        return http_response(200, BIG[:1000], {"Content-Length": str(len(BIG))})
    return http_response(404, b"no")


def test_wget_https_grande_por_trozos_y_cortado():
    pki = PKI("ec")
    files = {"/bin/hashf.py": HASHF, "/etc/pyos/roots/test.der": pki.root_der()}
    cmds = ["ifconfig", "wget -q https://pyos.test/grande.bin", "hashf grande.bin",
            "wget https://pyos.test/trozos.bin -O t.bin", "hashf t.bin",
            "wget https://pyos.test/corto.bin", "ls /root"]
    tr, log = run_tls_machine(files, cmds, pki, handler, timeout=600, size_mb=24)
    want = "HASH %d %s" % (len(BIG), hashlib.sha256(BIG).hexdigest())
    assert tr.count(want) == 2, tr[-3000:]
    assert "HTTP 200 — %d bytes" % len(BIG) in tr                # sin -q: el resumen
    assert "wget:" in tr.split("wget https://pyos.test/corto.bin", 1)[1]
    listing = tr.split("# ls /root", 1)[1]
    assert "corto.bin" not in listing                            # ni a medias ni .parte
    assert "MAX_ITEMS" not in tr and "Traceback" not in tr
