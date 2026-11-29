"""TLS 1.3 de /lib/tls.py (D3) contra un servidor OpenSSL real (ssl del anfitrión) en la red
simulada: cadenas EC y RSA, nombre incorrecto, raíz no fiable, certificado caducado y
registro manipulado. Y /lib/https.py: chunked, redirecciones y descargas con Range."""
import pytest

pytest.importorskip("cryptography")

from tests.tlssim import PKI, http_response, run_tls_machine

TLSGET = b'''
include("/lib/tls.py")
def main(argv):
    roots = [] if len(argv) > 2 and argv[2] == "noroots" else None
    try:
        t = tls_connect(argv[1], 443, roots)
        t.send(b"GET /x HTTP/1.1\\r\\nHost: " + argv[1].encode() + b"\\r\\n\\r\\n")
        data = b""
        while True:
            d = t.recv()
            if not d:
                break
            data += d
        t.close()
    except (TLSError, OSError) as e:
        print("TLS-ERROR", e)
        return 1
    print("RESP", data.split(b"\\r\\n\\r\\n", 1)[1].decode())
'''


def hello(host, method, path, hdrs):
    return http_response(200, ("hola %s" % host).encode())


def _out(tr, cmd):
    return tr.split("# " + cmd, 1)[1].split("\n# ", 1)[0]


def test_tls_ec_chain_wrong_host_untrusted_tampered():
    pki = PKI("ec", names=["pyos.test", "objects.github.test"])
    state = {"n": 0}

    def tamper(r, data):
        # Solo en la conexión de "objects.github.test" y tras el handshake: altera un byte.
        if any(e[0] == "req" and e[1] == "objects.github.test" for e in r.log) and data and \
                not state["n"]:
            state["n"] += 1
            data = data[:-3] + bytes([data[-3] ^ 1]) + data[-2:]
        return data
    files = {"/bin/tlsget.py": TLSGET, "/etc/pyos/roots/test.der": pki.root_der()}
    cmds = ["ifconfig", "tlsget pyos.test", "tlsget api.github.test",
            "tlsget pyos.test noroots", "tlsget objects.github.test"]
    tr, log = run_tls_machine(files, cmds, pki, hello, tamper=tamper)
    assert "RESP hola pyos.test" in _out(tr, "tlsget pyos.test")
    assert ("handshake", "TLS_CHACHA20_POLY1305_SHA256", "TLSv1.3") in log
    assert "no es de api.github.test" in _out(tr, "tlsget api.github.test")
    assert "certificado rechazado" in _out(tr, "tlsget pyos.test noroots")
    out = _out(tr, "tlsget objects.github.test")
    assert "MAC incorrecto" in out and "RESP" not in out
    assert state["n"] == 1


def test_tls_rsa_chain():
    pki = PKI("rsa")
    files = {"/bin/tlsget.py": TLSGET, "/etc/pyos/roots/test.der": pki.root_der()}
    tr, log = run_tls_machine(files, ["ifconfig", "tlsget api.github.test"], pki, hello)
    assert "RESP hola api.github.test" in tr


def test_tls_expired_leaf():
    pki = PKI("ec", leaf_days=(-10, -1))
    files = {"/bin/tlsget.py": TLSGET, "/etc/pyos/roots/test.der": pki.root_der()}
    tr, log = run_tls_machine(files, ["ifconfig", "tlsget pyos.test"], pki, hello)
    assert "fuera de su validez" in tr and "RESP" not in tr


HGET = b'''
include("/lib/https.py")
include("/lib/json.py")
def main(argv):
    try:
        if argv[1] == "get":
            st, h, body = https_get(argv[2])
            v = json_loads(body)
            print("GET", st, v["tag"], len(v["assets"]))
        else:
            fd = open("/tmp/dl", O_WRONLY | O_CREAT | O_TRUNC)
            write(fd, b"0123456789")
            close(fd)
            st, h, n = https_download(argv[2], "/tmp/dl", offset=10)
            print("DL", st, n, read_file("/tmp/dl").decode())
    except (HTTPError, TLSError, JsonError, OSError) as e:
        print("H-ERROR", e)
'''
BIG = b"0123456789abcdefghijklmnopqrstuvwxyz" * 50


def api(host, method, path, hdrs):
    if path == "/redir":
        return http_response(302, b"", {"Location": "https://objects.github.test/rel.json"}, "Found")
    if path == "/rel.json":                                       # cuerpo chunked
        body = b'{"tag": "v2.0.0", "assets": [{"n": "a\\u00f1o"}, {"n": 2}]}'
        chunks = b"".join(b"%x\r\n%s\r\n" % (len(body[i:i + 7]), body[i:i + 7])
                          for i in range(0, len(body), 7))
        return (b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n" +
                chunks + b"0\r\n\r\n")
    if path == "/blob":
        start = int(hdrs.get("range", "bytes=0-")[6:].rstrip("-"))
        return http_response(206, BIG[start:], {"Content-Range": "bytes %d-%d/%d" %
                                                (start, len(BIG) - 1, len(BIG))}, "Partial Content")
    return http_response(404, b"no", reason="Not Found")


def test_https_chunked_redirect_range():
    pki = PKI("ec")
    files = {"/bin/hget.py": HGET, "/etc/pyos/roots/test.der": pki.root_der()}
    cmds = ["ifconfig", "hget get https://api.github.test/redir",
            "hget dl https://objects.github.test/blob", "hget get http://api.github.test/x"]
    tr, log = run_tls_machine(files, cmds, pki, api)
    assert "GET 200 v2.0.0 2" in tr
    assert ("req", "objects.github.test", "GET", "/blob", "bytes=10-") in log
    assert "DL 206 %d 0123456789%s" % (len(BIG) - 10, BIG[10:].decode()) in tr
    assert "solo se admite https://" in tr


ROOTS = b'''
include("/lib/x509.py")
def main(argv):
    rs = load_roots()
    print("RAICES", len(rs))
'''


def test_almacen_de_raices_del_sistema_se_analiza_entero():
    """Las seis raíces de /usr/share/pyos/roots (RSA 2048/4096, P-256 y P-384) las entiende
    el analizador X.509 de PyOS."""
    from tests.tlssim import run_tls_machine as _r
    pki = PKI("ec")
    tr, log = _r({"/bin/raices.py": ROOTS}, ["raices"], pki, hello)
    assert "RAICES 6" in tr


X509FUZZ = b'''
include("/lib/x509.py")
def main(argv):
    ok = bad = 0
    blob = read_file("/root/fz.bin")
    i = n = 0
    while i < len(blob):
        size = int.from_bytes(blob[i:i + 4], "big")
        data = blob[i + 4:i + 4 + size]
        i += 4 + size
        n += 1
        try:
            c = parse_cert(data)
            validate_chain([data], "pyos.test", "2026-06-01T00:00:00Z", [])
            ok += 1
        except X509Error:
            bad += 1
        except Exception as e:
            print("FALLO", n, type(e), e)
    print("FUZZ", ok, bad)
'''


def test_fuzz_x509_solo_x509error():
    """Certificados reales (EC y RSA) con mutaciones: el analizador solo puede rechazar con
    X509Error; nunca otra excepción (que en tls.py tumbaría el proceso o se colaría)."""
    import random
    r = random.Random(11)
    seeds = [PKI("ec").leaf_der(), PKI("rsa").leaf_der()]
    out = []
    for i in range(1500):
        d = bytearray(r.choice(seeds))
        for _ in range(r.randrange(1, 6)):
            k = r.randrange(4)
            p = r.randrange(len(d))
            if k == 0:
                d[p] ^= 1 << r.randrange(8)
            elif k == 1:
                d[p] = r.choice((0x00, 0x7F, 0x80, 0x81, 0x82, 0x84, 0xFF))
            elif k == 2:
                del d[p:p + r.randrange(1, 40)]
            else:
                d[p:p] = bytes(r.randrange(256) for _ in range(r.randrange(1, 8)))
        out.append(len(d).to_bytes(4, "big") + bytes(d))
    files = {"/bin/x509fuzz.py": X509FUZZ, "/root/fz.bin": b"".join(out)}
    tr, log = run_tls_machine(files, ["x509fuzz"], PKI("ec"), hello, timeout=900, size_mb=16)
    assert "FUZZ" in tr and "FALLO" not in tr, tr[-3000:]
    ok, bad = [int(x) for x in tr.split("FUZZ ", 1)[1].split()[:2]]
    assert ok + bad == 1500 and bad > 1000


def test_fuzz_handshake_del_servidor():
    """El primer vuelo del servidor (ServerHello..Finished) con un byte alterado en 40
    conexiones: tls.py debe acabar siempre en TLSError, nunca con otra excepción."""
    import random
    r = random.Random(5)
    pki = PKI("ec")
    seen = {"n": 0}

    def tamper(router, data):
        if data and seen["n"] < 40 and data[:1] == b"\x16":       # registro de handshake
            seen["n"] += 1
            d = bytearray(data)
            p = r.randrange(len(d))
            d[p] ^= 1 << r.randrange(8)
            return bytes(d)
        return data
    files = {"/bin/tlsget.py": TLSGET, "/etc/pyos/roots/test.der": pki.root_der()}
    tr, log = run_tls_machine(files, ["ifconfig"] + ["tlsget pyos.test"] * 40, pki, hello,
                              tamper=tamper, timeout=600)
    assert tr.count("TLS-ERROR") + tr.count("RESP hola") == 40, tr[-2000:]
    assert "Traceback" not in tr and "excepción no capturada" not in tr
    assert tr.count("TLS-ERROR") >= 35
