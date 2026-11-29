"""Banco de ataques de la 2.0.1: los MISMOS ataques contra un árbol de PyOS 2.0.0 y uno 2.0.1.

    python3 tests/secbench201.py <árbol de PyOS> > resultado.json

Cada ataque se ejecuta con el código de ese árbol (las bibliotecas de /lib cargadas fuera de
PyOS con lo mínimo de libpy, y la pila de red y X.509 del propio árbol) y dice si el ataque
funcionó. «bloqueado» = el código lo detecta o lo corta sin efecto; «funciona» = el atacante
consigue lo que buscaba (o el programa cae con una excepción que no esperaba).
"""
import json
import os
import struct
import sys
import time
import traceback

TREE = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")
sys.path.insert(0, TREE)
LIB = os.path.join(TREE, "pyos", "userland", "lib")


def load(name, extra=None):
    ns = {"tr": lambda s: s, "include": lambda p: None, "O_WRONLY": 1, "O_CREAT": 2,
          "O_APPEND": 4, "O_TRUNC": 8}
    ns.update(extra or {})
    with open(os.path.join(LIB, name), encoding="utf-8") as f:
        exec(compile(f.read(), name, "exec"), ns)
    return ns


class FakeTLS(object):
    def __init__(self, script, log, peak):
        self.script, self.log, self.peak = list(script), log, peak

    def send(self, d):
        self.log.append(d)

    def recv(self, n):
        return self.script.pop(0) if self.script else b""

    def close(self):
        pass


def https(responses, files=None):
    files = {} if files is None else files
    log, peak = [], [0]
    q = list(responses)
    fds = {}

    def open_(path, flags):
        if flags & 8 or path not in files:
            files[path] = b""
        fds[len(fds) + 3] = path
        return len(fds) + 2

    def write(fd, data):
        files[fds[fd]] += bytes(data)
    L = load("https.py", {"tls_connect": lambda h, p, r=None: FakeTLS(q.pop(0) if q else [], log, peak),
                          "open": open_, "write": write, "close": lambda fd: None})
    orig = L["_Resp"].more

    def more(self):
        r = orig(self)
        peak[0] = max(peak[0], len(self.buf))
        return r
    L["_Resp"].more = more
    return L, log, files, peak


def resp(st, body=b"", hdrs=None):
    h = "".join("%s: %s\r\n" % kv for kv in (hdrs or {}).items())
    return [("HTTP/1.1 %s X\r\n%s\r\n" % (st, h)).encode() + body]


def run(fn):
    t0 = time.time()
    try:
        ok, detail = fn()
        res = "funciona" if ok else "bloqueado"
    except Exception as e:                           # el código cae: el ataque "funciona"
        res, detail = "funciona", "excepción no esperada: %s: %s" % (type(e).__name__, str(e)[:80])
    return {"resultado": res, "detalle": detail, "ms": round((time.time() - t0) * 1000, 1)}


# ------------------------------------------------------------------ HTTPS
def a_chunked_memoria():
    big = [b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n7fffffff\r\n"] + [b"a" * 65536] * 40
    L, _, _, peak = https([big])
    try:
        L["https_get"]("https://h/x")
    except L["HTTPError"]:
        pass
    return peak[0] > 1 << 20, "el cliente acumuló %d KiB de un trozo de 2 GiB" % (peak[0] // 1024)


def a_chunked_negativo():
    L, _, _, _ = https([[b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n-2\r\nabc\r\n0\r\n\r\n"]])
    try:
        body = L["https_get"]("https://h/x")[2]
    except L["HTTPError"]:
        return False, "rechazado"
    return True, "aceptó un tamaño negativo: cuerpo %r" % body[:20]


def a_inyeccion_cabeceras():
    L, log, _, _ = https([resp(200, b"ok", {"Content-Length": "2"})])
    try:
        L["https_get"]("https://h/a\r\nX-Inyectada: 1")
    except L["HTTPError"]:
        return False, "URL rechazada"
    return b"\r\nX-Inyectada: 1" in b"".join(log), "petición enviada con la cabecera inyectada"


def a_redireccion_rara():
    L, log, _, _ = https([resp(302, b"", {"Location": "evil.test/x"}), resp(200, b"ok", {"Content-Length": "2"})])
    try:
        L["https_get"]("https://api.test/x")
    except L["HTTPError"]:
        return False, "redirección rechazada"
    hosts = [l.split(b"Host: ")[1].split(b"\r\n")[0] for l in log]
    return hosts[-1] != b"api.test", "segunda petición a %r" % hosts[-1]


def a_range_otro_trozo():
    files = {"/c/f": b"abc"}
    L, _, files, _ = https([resp(206, b"XYZdef", {"Content-Length": "6", "Content-Range": "bytes 0-5/6"})], files)
    try:
        L["https_download"]("https://h/f", "/c/f", 3, limit=6)
    except L["HTTPError"]:
        return False, "206 de otro trozo rechazado"
    return files["/c/f"] != b"abc", "el fichero quedó %r" % files["/c/f"]


def a_range_200_ensucia():
    files = {"/c/f": b"abc"}
    seen = []
    L, _, files, _ = https([resp(200, b"abcdef", {"Content-Length": "6"}),
                            resp(200, b"abcdef", {"Content-Length": "6"})], files)
    orig = L["write"]

    def write(fd, data):
        orig(fd, data)
        seen.append(len(files["/c/f"]))
    L["write"] = write
    L["https_download"]("https://h/f", "/c/f", 3, limit=6)
    return max(seen) > 6, "el fichero llegó a %d bytes (esperado 6) antes de empezar de nuevo" % max(seen)


def a_digitos_unicode():
    L, _, _, _ = https([[b"HTTP/1.1 \xb300 X\r\n\r\n"]])
    try:
        L["https_get"]("https://h/x")
    except L["HTTPError"]:
        return False, "HTTPError"
    return True, "aceptó el estado"


def a_retry_after_eterno():
    U = load("ucnet.py", {"time": time.time, "UC_DIR": "/x", "https_get": None, "HTTPError": Exception,
                          "_num": load("https.py").get("_num", lambda s: s.isdigit())})
    w = U["_rate_wait"]({"retry-after": "99999999999"})
    return w > 7 * 86400, "Update Center bloqueado %d días" % (w // 86400)


# ------------------------------------------------------------------ X.509 / TLS
def a_nameconstraints_ignoradas():
    import datetime
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ca limitada")])
    now = datetime.datetime(2026, 1, 1)
    der = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
           .serial_number(1).not_valid_before(now).not_valid_after(now + datetime.timedelta(days=9))
           .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
           .add_extension(x509.NameConstraints(permitted_subtrees=[x509.DNSName("solo-esto.test")],
                                               excluded_subtrees=None), critical=True)
           .sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.DER))
    X = load("x509.py")
    try:
        c = X["parse_cert"](der)
    except X["X509Error"]:
        return False, "certificado rechazado"
    return c["ext"]["ca"], "CA con nameConstraints críticas aceptada como CA sin límites"


def a_json_utf8():
    J = load("json.py")
    try:
        J["json_loads"](b'{"a": "\xff"}')
    except J["JsonError"]:
        return False, "JsonError"
    return True, "aceptado"


def a_tls_post_handshake_16mb():
    T = load("tls.py", {"crypto": None})
    t = T["TLS"].__new__(T["TLS"])
    t.hsbuf = b""
    try:
        t._post_handshake(b"\x04\xff\xff\xff" + b"x" * 100)
    except T["TLSError"]:
        return False, "rechazado al ver la longitud"
    return True, "espera a juntar 16 MiB en memoria"


# ------------------------------------------------------------------ DNS (pila del kernel)
def a_dns_suplantado():
    from tests.test_netsec import ME, OTHER, frame_ip, stack
    from pyos.kernel.net.pkt import udp
    st, clk = stack()
    q = st.resolve_start("api.github.test")
    qid = [k for k, v in st.dns_q.items() if v is q][0]
    name = b"".join(bytes([len(lb)]) + lb for lb in (b"otra", b"cosa")) + b"\x00"
    pkt = struct.pack("!HHHHHH", qid, 0x8180, 1, 1, 0, 0) + name + b"\x00\x01\x00\x01"
    pkt += b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, 3600, 4) + b"\x06\x06\x06\x06"
    evil = bytes([10, 0, 2, 99])
    st.input(frame_ip(17, udp(evil, ME, 53, q["port"], pkt), src=evil))
    return q["done"] and q["result"] == [b"\x06\x06\x06\x06"], \
        "respuesta de 10.0.2.99 con otra pregunta: %s" % ("aceptada" if q["done"] else "descartada")


# ------------------------------------------------------------------ Update Center
def a_congelacion():
    if not os.path.exists(os.path.join(LIB, "uctime.py")):
        return True, "no hay sello de tiempo: la lista sin la versión nueva se cree"
    import random
    from pyos.kernel.crypto import ed25519
    from pyos.tools import ed25519sign
    U = load("uctime.py", {"ed25519_verify": ed25519.verify, "read_file": lambda p: (_ for _ in ()).throw(OSError())})
    seed = ed25519sign.new_seed()
    pub = ed25519sign.public_key(seed)
    body = (b"UCTIME 1\nchannel: stable\nversion: 2.0.2\nmanifest: " + b"a" * 64 +
            b"\nissued: 2026-11-24T00:00:00Z\nexpires: 2026-12-29T00:00:00Z\nkey_id: t\nend\n")
    ts = U["verify_timestamp"](body, ed25519sign.ucsig("t", seed, body), {"t": (pub, ["stable"])}, "stable")
    estado, why = U["judge"](ts, "2026-11-25T00:00:00Z", "", {}, (2, 0, 1))
    return estado != "oculta", why


def a_ucb_registros():
    U = load("ucb.py")
    import io
    n = 2000
    data = b"PYOSUCB 1\n" + b"".join(b"keyrec-%d 4\nxxxx" % i for i in range(n)) + b"end\n"
    buf = io.BytesIO(data)
    U.update(read=lambda fd, k: buf.read(k), syscall=None, _check=None)
    try:
        U["ucb_scan"](0)
    except ValueError as e:
        if "demasiados" in str(e):
            return False, "cortado: %s" % e
        return True, "leyó los %d registros antes de fallar por otra cosa (%s)" % (n, e)
    return True, "aceptado"


def a_pkg_cabecera():
    P = {}
    src = open(os.path.join(TREE, "pyos", "userland", "sbin", "pkg.py"), encoding="utf-8").read()
    ns = {"tr": lambda s: s, "include": lambda p: None}
    exec(compile(src.split("def main(")[0], "pkg.py", "exec"), ns)
    try:
        ns["parse_pkg"](b"PYOSPKG 1\nname: x\nversion: 1\nfile /usr/local/a +1\na\nend\n")
    except ns["BadPackage"]:
        return False, "BadPackage"
    return True, "aceptó un tamaño '+1'"


ATTACKS = [
    ("congelacion", "UC: el servidor esconde la versión nueva (congelación)", a_congelacion),
    ("chunked_memoria", "HTTPS: trozo chunked de 2 GiB acumulado en memoria", a_chunked_memoria),
    ("inyeccion_cabeceras", "HTTPS: inyección de cabeceras por la URL", a_inyeccion_cabeceras),
    ("redireccion_rara", "HTTPS: redirección relativa a otro host", a_redireccion_rara),
    ("range_otro_trozo", "HTTPS: al reanudar, 206 de otro trozo", a_range_otro_trozo),
    ("range_200_ensucia", "HTTPS: al reanudar, 200 completo añadido al fichero", a_range_200_ensucia),
    ("digitos_unicode", "HTTPS: estado con cifras no ASCII ('³00')", a_digitos_unicode),
    ("retry_after", "UC: Retry-After de años", a_retry_after_eterno),
    ("nameconstraints", "X.509: CA con nameConstraints críticas", a_nameconstraints_ignoradas),
    ("tls_16mb", "TLS: mensaje post-handshake de 16 MiB", a_tls_post_handshake_16mb),
    ("json_utf8", "JSON: UTF-8 no válido", a_json_utf8),
    ("dns_suplantado", "DNS: respuesta de otra IP y con otra pregunta", a_dns_suplantado),
    ("ucb_registros", "UCB: 2000 registros de claves", a_ucb_registros),
    ("pkg_cabecera", "pkg: tamaño '+1' en la cabecera", a_pkg_cabecera),
]


def main():
    out = {"arbol": TREE, "version": open(os.path.join(TREE, "pyos", "kernel", "version.py")).read().split('"')[1],
           "ataques": {}}
    for key, title, fn in ATTACKS:
        r = run(fn)
        r["titulo"] = title
        out["ataques"][key] = r
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
