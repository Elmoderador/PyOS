"""Servidor TLS 1.3 de prueba sobre la red simulada (tests/netsim.py), con la biblioteca `ssl`
del anfitrión (OpenSSL) y una PKI de prueba generada con `cryptography`. Imita lo justo de la
API de GitHub Releases para probar UC en línea (SPEC_UC T-UC-12, 31, 33)."""
import datetime
import ssl
import tempfile
import os

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from pyos.kernel.net.stack import Socket
from tests.netsim import Router, RouterNIC

NAMES = ["pyos.test", "api.github.test", "objects.github.test"]


def _name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def _cert(subject, issuer, pub, signer, ca, sans=None, days=(-1, 365), hashalg=None):
    now = datetime.datetime.now(datetime.timezone.utc)
    b = (x509.CertificateBuilder().subject_name(_name(subject)).issuer_name(_name(issuer))
         .public_key(pub).serial_number(x509.random_serial_number())
         .not_valid_before(now + datetime.timedelta(days=days[0]))
         .not_valid_after(now + datetime.timedelta(days=days[1]))
         .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True))
    if ca:
        b = b.add_extension(x509.KeyUsage(True, False, False, False, False, True, True, False, False), True)
    if sans:
        b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in sans]), False)
        b = b.add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
    if hashalg is None:
        hashalg = hashes.SHA384() if isinstance(signer, ec.EllipticCurvePrivateKey) and \
            isinstance(signer.curve, ec.SECP384R1) else hashes.SHA256()
    return b.sign(signer, hashalg)


class PKI(object):
    """Raíz e intermedia (P-384 o RSA) y hoja (P-256 o RSA), como la cadena de GitHub."""

    def __init__(self, kind="ec", names=NAMES, leaf_days=(-1, 365)):
        if kind == "ec":
            self.root_key = ec.generate_private_key(ec.SECP384R1())
            self.int_key = ec.generate_private_key(ec.SECP384R1())
            self.leaf_key = ec.generate_private_key(ec.SECP256R1())
        else:
            self.root_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            self.int_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            self.leaf_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.root = _cert("PyOS Test Root", "PyOS Test Root", self.root_key.public_key(), self.root_key, True)
        self.inter = _cert("PyOS Test CA", "PyOS Test Root", self.int_key.public_key(), self.root_key, True)
        self.leaf = _cert(names[0], "PyOS Test CA", self.leaf_key.public_key(), self.int_key, False,
                          names, leaf_days)
        self.dir = tempfile.mkdtemp(prefix="pki-")
        self.chain_pem = os.path.join(self.dir, "chain.pem")
        self.key_pem = os.path.join(self.dir, "key.pem")
        with open(self.chain_pem, "wb") as f:
            f.write(self.leaf.public_bytes(serialization.Encoding.PEM))
            f.write(self.inter.public_bytes(serialization.Encoding.PEM))
        with open(self.key_pem, "wb") as f:
            f.write(self.leaf_key.private_bytes(serialization.Encoding.PEM,
                                                serialization.PrivateFormat.PKCS8,
                                                serialization.NoEncryption()))

    def leaf_der(self):
        return self.leaf.public_bytes(serialization.Encoding.DER)

    def root_der(self):
        return self.root.public_bytes(serialization.Encoding.DER)

    def context(self):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        if hasattr(ssl, "TLSVersion"):
            ctx.minimum_version = ssl.TLSVersion.TLSv1_3
        else:                                   # CPython 3.6: solo TLS 1.3 por opciones
            ctx.options |= ssl.OP_NO_TLSv1 | ssl.OP_NO_TLSv1_1 | ssl.OP_NO_TLSv1_2
        ctx.load_cert_chain(self.chain_pem, self.key_pem)
        return ctx


class TLSConn(object):
    def __init__(self, ctx, sock, handler):
        self.sock = sock
        self.inc = ssl.MemoryBIO()
        self.out = ssl.MemoryBIO()
        self.obj = ctx.wrap_bio(self.inc, self.out, server_side=True)
        self.handler = handler
        self.req = b""
        self.resp = b""
        self.done = False
        self.handshaken = False
        self.error = None


class TLSRouter(Router):
    """El enrutador simulado de netsim con un servidor HTTPS en el puerto 443 (todos los
    nombres de NAMES resuelven a él). handler(nombre_sni, método, ruta, cabeceras) -> respuesta."""

    def __init__(self, clock, pki, handler):
        names = dict((n, self.IP) for n in NAMES)
        Router.__init__(self, clock, names)
        self.tls_lst = Socket(self.st, "tcp")
        self.st.tcp_listen(self.tls_lst, 443, 8)
        self.ctx = pki.context()
        self.handler = handler
        self.tls_conns = []
        self.log = []

    def step(self):
        Router.step(self)
        while self.tls_lst.backlog:
            self.tls_conns.append(TLSConn(self.ctx, self.tls_lst.backlog.pop(0), self.handler))
        for c in self.tls_conns:
            if c.done:
                continue
            s = c.sock
            if s.rcvbuf:
                c.inc.write(bytes(s.rcvbuf))
                del s.rcvbuf[:]
            try:
                if not c.handshaken:
                    c.obj.do_handshake()
                    c.handshaken = True
                    self.log.append(("handshake", c.obj.cipher()[0], c.obj.version()))
                while True:
                    d = c.obj.read(65536)
                    if not d:
                        break
                    c.req += d
            except ssl.SSLWantReadError:
                pass
            except ssl.SSLError as e:
                c.error = str(e)
                self.log.append(("error", str(e)))
                c.done = True
            if c.handshaken and b"\r\n\r\n" in c.req and not c.resp:
                head = c.req.split(b"\r\n\r\n", 1)[0].decode("latin-1").split("\r\n")
                method, path = head[0].split(" ")[:2]
                hdrs = dict((l.split(":", 1)[0].strip().lower(), l.split(":", 1)[1].strip())
                            for l in head[1:] if ":" in l)
                self.log.append(("req", hdrs.get("host"), method, path, hdrs.get("range")))
                c.resp = self.handler(hdrs.get("host", ""), method, path, hdrs)
                c.obj.write(c.resp)
            pend = c.out.read()
            if pend:
                c.wbuf = getattr(c, "wbuf", b"") + pend
            wb = getattr(c, "wbuf", b"")
            if wb and s.state in ("ESTABLISHED", "CLOSE_WAIT"):
                n = self.st.tcp_send(s, wb)
                c.wbuf = wb[n:]
            if c.resp and not getattr(c, "wbuf", b"") and not c.done:
                self.st.tcp_close(s)
                c.done = True


class TLSRouterNIC(RouterNIC):
    def __init__(self, clock, pki, handler):
        from tests.netsim import SimNIC, wire
        SimNIC.__init__(self, b"\x52\x54\x00\x12\x34\x56")
        self.router = TLSRouter(clock, pki, handler)
        wire(self, self.router.nic)


def http_response(code, body=b"", headers=None, reason="OK"):
    h = {"Content-Length": str(len(body)), "Connection": "close"}
    h.update(headers or {})
    return ("HTTP/1.1 %d %s\r\n" % (code, reason)).encode() + \
        "".join("%s: %s\r\n" % kv for kv in h.items()).encode() + b"\r\n" + body


def run_tls_machine(files, commands, pki, handler, timeout=180, size_mb=8, tamper=None,
                    img=None, reboots=1):
    """Arranca PyOS (imagen nueva con `files`) con el enrutador TLS y ejecuta `commands`.
    tamper(router, datos) -> datos permite alterar lo que el servidor envía.
    Devuelve (transcripción, registro del enrutador)."""
    import tempfile as _tf
    from pyos.tools import mkimage
    from pyos.hal import emulated
    from pyos.hal.emulated import ScriptConsole
    from pyos.__main__ import run_machine
    from tests.sysfuzz import add_files
    if img is None:
        img = os.path.join(_tf.mkdtemp(), "t.img")
        mkimage.build(img, size_mb=size_mb)
    add_files(img, files)
    orig = emulated.Machine.__init__
    box = {}

    def init(m, *a, **k):
        orig(m, *a, **k)
        m.nic = TLSRouterNIC(m.clock, pki, handler)
        r = m.nic.router
        if "r" in box:                     # un enrutador por arranque: se conserva el registro
            r.log = box["r"].log
        box["r"] = r
        if tamper is not None:
            send = r.st.tcp_send
            r.st.tcp_send = lambda s, data: send(s, tamper(r, data))
    emulated.Machine.__init__ = init
    try:
        con = ScriptConsole(list(commands) + ["halt"], timeout=timeout, prompt=b"/root# ")
        run_machine(img, 16 << 20, lambda: con, max_reboots=reboots)
    finally:
        emulated.Machine.__init__ = orig
    return con.transcript, box["r"].log


class FakeGitHub(object):
    """Imita lo justo de la API de Releases: /repos/<repo>/releases en api.github.test y los
    assets por redirección 302 a objects.github.test, con Range. `cut` = {asset: bytes} corta la
    PRIMERA descarga de ese asset tras ese número de bytes (Content-Length completo)."""

    def __init__(self, repo="Elmoderador/PyOS"):
        self.repo = repo
        self.releases = []
        self.blobs = {}
        self.cut = {}
        self.served = []
        self.status = None              # (código, cabeceras) para simular 403/429

    def add(self, tag, assets, draft=False, prerelease=False, corrupt=None, hidden=False):
        lst = []
        for name, data in sorted(assets.items()):
            self.blobs[(tag, name)] = data
            lst.append({"name": name, "size": len(data),
                        "browser_download_url": "https://api.github.test/dl/%s/%s" % (tag, name)})
        rel = {"tag_name": tag, "draft": draft, "prerelease": prerelease, "assets": lst}
        if hidden:                          # no sale en la lista (solo por /releases/tags/)
            rel["_hidden"] = True
        self.releases.append(rel)

    def __call__(self, host, method, path, hdrs):
        import json
        if host == "api.github.test" and path.startswith("/repos/%s/releases" % self.repo):
            if self.status:
                return http_response(self.status[0], b"{}", self.status[1], "Forbidden")
            self.served.append(("api", path))
            tags = "/repos/%s/releases/tags/" % self.repo
            if path.startswith(tags):               # una Release por su etiqueta
                for r in self.releases:
                    if r["tag_name"] == path[len(tags):]:
                        return http_response(200, json.dumps(r).encode(),
                                             {"Content-Type": "application/json"})
                return http_response(404, b"{}", reason="Not Found")
            listed = [r for r in self.releases if not r.get("_hidden")]
            return http_response(200, json.dumps(listed).encode(),
                                 {"Content-Type": "application/json"})
        if host == "api.github.test" and path.startswith("/dl/"):
            return http_response(302, b"", {"Location": "https://objects.github.test/" + path[4:]},
                                 "Found")
        if host == "objects.github.test":
            tag, _, name = path[1:].partition("/")
            data = self.blobs.get((tag, name))
            if data is None:
                return http_response(404, b"", reason="Not Found")
            start = int(hdrs["range"][6:].rstrip("-")) if "range" in hdrs else 0
            self.served.append((name, start))
            body = data[start:]
            code, reason, extra = (206, "Partial Content",
                                   {"Content-Range": "bytes %d-%d/%d" % (start, len(data) - 1, len(data))}) \
                if start else (200, "OK", {})
            resp = http_response(code, body, extra, reason)
            if name in self.cut:
                n = self.cut.pop(name)
                resp = resp[:len(resp) - len(body) + n]
            return resp
        return http_response(404, b"", reason="Not Found")


def github_assets(rel, chain):
    """Assets de una Release como los genera pyos.tools.release (sin escribir a disco)."""
    import tempfile as _tf
    from pyos.tools import release
    d = _tf.mkdtemp()
    out = {}
    rel.keys.chain = list(chain)
    for n in release.release_assets(rel, d):
        with open(os.path.join(d, n), "rb") as f:
            out[n] = f.read()
    with open(os.path.join(d, "SHA256SUMS"), "rb") as f:
        out["SHA256SUMS"] = f.read()
    return out
