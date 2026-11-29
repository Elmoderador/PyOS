# /lib/tls.py — cliente TLS 1.3 (RFC 8446) para UC en línea (D3). include("/lib/tls.py")
#
#   t = tls_connect("api.github.com", 443)      # handshake completo, cadena y nombre validados
#   t.send(b"GET / HTTP/1.1\r\n...")
#   data = t.recv(65536)                         # b"" al cerrar
#   t.close()
#
# Solo TLS 1.3, TLS_CHACHA20_POLY1305_SHA256 y X25519; firmas ECDSA P-256/P-384 y RSA-PSS /
# PKCS#1 en los certificados. Lo pesado (X25519, verificaciones, cifrado de registros) lo hace
# el kernel por pasos acotados (syscall crypto); la máquina de estados va aquí, en la PVM.
# Límite honesto: sin AES-GCM, un servidor que no admita ChaCha20-Poly1305 no conecta.
include("/lib/x509.py")

TLS_SUITE = 0x1303
GROUP_X25519 = 0x001D
SIG_ALGS = (0x0403, 0x0503, 0x0804, 0x0805, 0x0806, 0x0401, 0x0501)
REC_MAX = 16384
HS_MAX = 65536
CT_CCS, CT_ALERT, CT_HS, CT_APP = 20, 21, 22, 23


class TLSEOF(Exception):
    pass


class TLSError(Exception):
    pass


def _u8(n):
    return bytes([n])


def _u16(n):
    return bytes([(n >> 8) & 255, n & 255])


def _u24(n):
    return bytes([(n >> 16) & 255, (n >> 8) & 255, n & 255])


def _vec8(b):
    return _u8(len(b)) + b


def _vec16(b):
    return _u16(len(b)) + b


def _rd16(b, i):
    return (b[i] << 8) | b[i + 1]


def hmac256(key, data):
    return crypto("hmac", ["sha256", key, data])


def sha256(data):
    return crypto("hash", ["sha256", data])


def hkdf_extract(salt, ikm):
    return hmac256(salt, ikm)


def hkdf_expand(prk, info, length):
    out, t, i = b"", b"", 1
    while len(out) < length:
        t = hmac256(prk, t + info + _u8(i))
        out += t
        i += 1
    return out[:length]


def expand_label(secret, label, context, length):
    lab = b"tls13 " + label
    return hkdf_expand(secret, _u16(length) + _vec8(lab) + _vec8(context), length)


def _random(n):
    fd = open("/dev/random")
    try:
        return read(fd, n)
    finally:
        close(fd)


def _now_iso():
    t = time()
    if t < 1704067200:                        # antes de 2024: reloj del firmware sin poner
        return None
    days, s = divmod(int(t), 86400)
    z = days + 719468
    era = z // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + 3 if mp < 10 else mp - 9
    y = yoe + era * 400 + (m <= 2)
    return "%04d-%02d-%02dT%02d:%02d:%02dZ" % (y, m, d, s // 3600, s // 60 % 60, s % 60)


class _Keys:
    def __init__(self, secret):
        self.secret = secret
        self.key = expand_label(secret, b"key", b"", 32)
        self.iv = expand_label(secret, b"iv", b"", 12)
        self.seq = 0

    def nonce(self):
        s = self.seq.to_bytes(12, "big")
        self.seq += 1
        return bytes(a ^ b for a, b in zip(self.iv, s))


class TLS:
    def __init__(self, sock, hostname, roots=None, now_iso="auto"):
        self.sock = sock
        self.host = hostname
        self.roots = roots
        self.now = _now_iso() if now_iso == "auto" else now_iso
        self.inbuf = b""
        self.hsbuf = b""
        self.appbuf = b""
        self.transcript = b""
        self.rkeys = self.wkeys = None
        self.closed = False
        self.peer_cert = None

    # ---------------------------------------------------------- registros
    def _raw_send(self, data):
        send_all(self.sock, data)

    def _send_record(self, ct, payload):
        if self.wkeys is None:
            self._raw_send(_u8(ct) + b"\x03\x03" + _vec16(payload))
            return
        inner = payload + _u8(ct)
        hdr = b"\x17\x03\x03" + _u16(len(inner) + 16)
        sealed = crypto("aead_seal", [self.wkeys.key, self.wkeys.nonce(), hdr, inner])
        self._raw_send(hdr + sealed)

    def _fill(self, n):
        while len(self.inbuf) < n:
            d = read(self.sock, 65536)
            if not d:
                if not self.inbuf:
                    raise TLSEOF()
                raise TLSError(tr("la conexión se cerró a mitad de un registro"))
            self.inbuf += d

    def _read_record(self):
        self._fill(5)
        ct, ln = self.inbuf[0], _rd16(self.inbuf, 3)
        if ln > REC_MAX + 256:
            raise TLSError(tr("registro demasiado grande"))
        self._fill(5 + ln)
        hdr, body = self.inbuf[:5], self.inbuf[5:5 + ln]
        self.inbuf = self.inbuf[5 + ln:]
        if ct == CT_CCS:
            return CT_CCS, body
        if ct == CT_APP and self.rkeys is not None:
            pt = crypto("aead_open", [self.rkeys.key, self.rkeys.nonce(), hdr, body])
            if pt is None:
                self._alert(20)
                raise TLSError(tr("registro con MAC incorrecto"))
            i = len(pt) - 1
            while i >= 0 and pt[i] == 0:
                i -= 1
            if i < 0:
                raise TLSError(tr("registro sin tipo"))
            return pt[i], pt[:i]
        if ct in (CT_HS, CT_ALERT) and self.rkeys is None:
            return ct, body
        raise TLSError(tr("registro inesperado (tipo %d)") % ct)

    def _alert(self, desc):
        try:
            self._send_record(CT_ALERT, b"\x02" + _u8(desc))
        except OSError:
            pass

    def _next_hs(self):
        """Siguiente mensaje de handshake (tipo, cuerpo, bytes completos)."""
        while True:
            if len(self.hsbuf) >= 4:
                ln = (self.hsbuf[1] << 16) | (self.hsbuf[2] << 8) | self.hsbuf[3]
                if ln > HS_MAX:
                    raise TLSError(tr("mensaje de handshake demasiado grande"))
                if len(self.hsbuf) >= 4 + ln:
                    msg = self.hsbuf[:4 + ln]
                    self.hsbuf = self.hsbuf[4 + ln:]
                    return msg[0], msg[4:], msg
            try:
                ct, body = self._read_record()
            except TLSEOF:
                raise TLSError(tr("el servidor cerró la conexión durante el handshake"))
            if ct == CT_CCS:
                continue
            if ct == CT_ALERT:
                raise TLSError(tr("el servidor envió la alerta %d") % (body[1] if len(body) > 1 else -1))
            if ct != CT_HS:
                raise TLSError(tr("se esperaba handshake"))
            self.hsbuf += body

    # ---------------------------------------------------------- handshake
    def handshake(self):
        priv = _random(32)
        pub = crypto("x25519", [priv, (9).to_bytes(32, "little")])
        sni = self.host.encode("ascii")
        ext = b""
        ext += _u16(0) + _vec16(_vec16(b"\x00" + _vec16(sni)))                       # server_name
        ext += _u16(10) + _vec16(_vec16(_u16(GROUP_X25519)))                         # grupos
        ext += _u16(13) + _vec16(_vec16(b"".join(_u16(a) for a in SIG_ALGS)))        # firmas
        ext += _u16(43) + _vec16(_vec8(b"\x03\x04"))                                 # TLS 1.3
        ext += _u16(51) + _vec16(_vec16(_u16(GROUP_X25519) + _vec16(pub)))           # key_share
        ext += _u16(16) + _vec16(_vec16(_vec8(b"http/1.1")))                         # ALPN
        body = b"\x03\x03" + _random(32) + _vec8(_random(32)) + _vec16(_u16(TLS_SUITE)) + b"\x01\x00" + _vec16(ext)
        ch = _u8(1) + _u24(len(body)) + body
        self.transcript = ch
        self._raw_send(b"\x16\x03\x01" + _vec16(ch))
        t, sh, raw = self._next_hs()
        if t != 2:
            raise TLSError(tr("se esperaba ServerHello"))
        if sh[2:34] == bytes.fromhex("cf21ad74e59a6111be1d8c021e65b891c2a211167abb8c5e079e09e2c8a8339c"):
            raise TLSError(tr("el servidor pide otro grupo de claves (solo se ofrece X25519)"))
        self.transcript += raw
        sid_len = sh[34]
        pos = 35 + sid_len
        if _rd16(sh, pos) != TLS_SUITE:
            raise TLSError(tr("el servidor eligió otro cifrado"))
        pos += 3
        exts = sh[pos + 2:pos + 2 + _rd16(sh, pos)]
        srv_pub, ver = None, None
        i = 0
        while i + 4 <= len(exts):
            et, el = _rd16(exts, i), _rd16(exts, i + 2)
            ed = exts[i + 4:i + 4 + el]
            if et == 43:
                ver = _rd16(ed, 0)
            elif et == 51 and _rd16(ed, 0) == GROUP_X25519:
                srv_pub = ed[4:4 + _rd16(ed, 2)]
            i += 4 + el
        if ver != 0x0304 or srv_pub is None or len(srv_pub) != 32:
            raise TLSError(tr("el servidor no negoció TLS 1.3 con X25519"))
        shared = crypto("x25519", [priv, srv_pub])
        if shared == bytes(32):
            raise TLSError(tr("clave compartida nula"))
        zero = bytes(32)
        early = hkdf_extract(zero, zero)
        hs_secret = hkdf_extract(expand_label(early, b"derived", sha256(b""), 32), shared)
        th = sha256(self.transcript)
        c_hs = expand_label(hs_secret, b"c hs traffic", th, 32)
        s_hs = expand_label(hs_secret, b"s hs traffic", th, 32)
        self.rkeys, self.wkeys_pending = _Keys(s_hs), _Keys(c_hs)
        certs, cv_done, ee = None, False, False
        while True:
            t, body, raw = self._next_hs()
            # 2.0.1: orden estricto (RFC 8446 §4): EncryptedExtensions, Certificate,
            # CertificateVerify y Finished, cada uno una sola vez.
            if t != 8 and not ee:
                raise TLSError(tr("se esperaba EncryptedExtensions"))
            if t == 8:                                                     # EncryptedExtensions
                if ee:
                    raise TLSError(tr("EncryptedExtensions repetido"))
                ee = True
                self.transcript += raw
            elif t == 11:                                                  # Certificate
                if certs is not None:
                    raise TLSError(tr("Certificate repetido"))
                certs = self._certificate(body)
                self.transcript += raw
            elif t == 15:                                                  # CertificateVerify
                if certs is None or cv_done:
                    raise TLSError(tr("CertificateVerify fuera de orden"))
                self._cert_verify(body, sha256(self.transcript))
                self.transcript += raw
                cv_done = True
            elif t == 20:                                                  # Finished
                if not cv_done:
                    raise TLSError(tr("Finished sin autenticar al servidor"))
                fk = expand_label(s_hs, b"finished", b"", 32)
                if hmac256(fk, sha256(self.transcript)) != body:
                    raise TLSError(tr("Finished del servidor incorrecto"))
                self.transcript += raw
                break
            elif t == 13:
                raise TLSError(tr("el servidor pide certificado de cliente"))
            else:
                raise TLSError(tr("mensaje de handshake inesperado (%d)") % t)
        th_fin = sha256(self.transcript)
        master = hkdf_extract(expand_label(hs_secret, b"derived", sha256(b""), 32), zero)
        c_ap = expand_label(master, b"c ap traffic", th_fin, 32)
        s_ap = expand_label(master, b"s ap traffic", th_fin, 32)
        self._raw_send(b"\x14\x03\x03\x00\x01\x01")                       # CCS (compatibilidad)
        self.wkeys = self.wkeys_pending
        cfk = expand_label(c_hs, b"finished", b"", 32)
        fin = hmac256(cfk, th_fin)
        self._send_record(CT_HS, _u8(20) + _u24(len(fin)) + fin)
        self.rkeys, self.wkeys = _Keys(s_ap), _Keys(c_ap)

    def _certificate(self, body):
        ctx = body[0]
        pos = 1 + ctx
        total = (body[pos] << 16) | (body[pos + 1] << 8) | body[pos + 2]
        pos += 3
        end = pos + total
        ders = []
        while pos < end:
            ln = (body[pos] << 16) | (body[pos + 1] << 8) | body[pos + 2]
            ders.append(body[pos + 3:pos + 3 + ln])
            pos += 3 + ln
            pos += 2 + _rd16(body, pos)                                    # extensiones
            if len(ders) > CHAIN_MAX:
                raise TLSError(tr("demasiados certificados"))
        try:
            self.peer_cert = validate_chain(ders, self.host, self.now, self.roots)
        except (X509Error, ValueError, IndexError) as e:
            self._alert(42)
            raise TLSError(tr("certificado rechazado: %s") % e)
        return ders

    def _cert_verify(self, body, th):
        alg = _rd16(body, 0)
        sig = body[4:4 + _rd16(body, 2)]
        content = b"\x20" * 64 + b"TLS 1.3, server CertificateVerify\x00" + th
        k = self.peer_cert["key"]
        ok = False
        if alg in (0x0403, 0x0503) and k["type"] == "ec":
            h = "sha256" if alg == 0x0403 else "sha384"
            if (k["curve"], h) in (("p256", "sha256"), ("p384", "sha384")):
                rs = ecdsa_sig(sig)
                ok = rs is not None and crypto("ecdsa_verify", [k["curve"], k["point"],
                                                                crypto("hash", [h, content]), rs[0], rs[1]])
        elif alg in (0x0804, 0x0805, 0x0806) and k["type"] == "rsa":
            h = {0x0804: "sha256", 0x0805: "sha384", 0x0806: "sha512"}[alg]
            ok = crypto("rsa_verify", [k["n"], k["e"], sig, crypto("hash", [h, content]), h, "pss"])
        if not ok:
            self._alert(51)
            raise TLSError(tr("CertificateVerify no válido (algoritmo 0x%04x)") % alg)

    # ---------------------------------------------------------- datos
    def send(self, data):
        for i in range(0, len(data), REC_MAX):
            self._send_record(CT_APP, data[i:i + REC_MAX])
        return len(data)

    def recv(self, n=65536):
        while not self.appbuf and not self.closed:
            try:
                ct, body = self._read_record()
            except TLSEOF:
                self.closed = True      # cierre sin close_notify entre registros (HTTP valida la longitud)
                self.eof_unclean = True
                break
            if ct == CT_APP:
                self.appbuf += body
            elif ct == CT_ALERT:
                self.closed = True
            elif ct == CT_HS:
                self._post_handshake(body)
        out, self.appbuf = self.appbuf[:n], self.appbuf[n:]
        return out

    def _post_handshake(self, body):
        self.hsbuf += body
        while len(self.hsbuf) >= 4:
            ln = (self.hsbuf[1] << 16) | (self.hsbuf[2] << 8) | self.hsbuf[3]
            if ln > HS_MAX:                       # 2.0.1: antes de esperar a juntarlo entero
                raise TLSError(tr("mensaje de handshake demasiado grande"))
            if len(self.hsbuf) < 4 + ln:
                return
            t, msg = self.hsbuf[0], self.hsbuf[4:4 + ln]
            self.hsbuf = self.hsbuf[4 + ln:]
            if t == 24:                                                    # KeyUpdate
                self.rkeys = _Keys(expand_label(self.rkeys.secret, b"traffic upd", b"", 32))
                if msg[:1] == b"\x01":
                    self._send_record(CT_HS, b"\x18\x00\x00\x01\x00")
                    self.wkeys = _Keys(expand_label(self.wkeys.secret, b"traffic upd", b"", 32))
            # NewSessionTicket (4) y otros: se ignoran (no se reanudan sesiones)

    def close(self):
        if not self.closed and self.wkeys is not None:
            try:
                self._send_record(CT_ALERT, b"\x01\x00")                  # close_notify
            except OSError:
                pass
        self.closed = True
        try:
            close(self.sock)
        except OSError:
            pass


def tls_connect(host, port=443, roots=None, now_iso="auto", ip=None):
    s = socket("tcp")
    try:
        connect(s, ip or host, port)
        t = TLS(s, host, roots, now_iso)
        try:
            t.handshake()
        except (IndexError, ValueError, KeyError) as e:   # 2.0.1: mensaje corto o mal formado
            raise TLSError(tr("handshake mal formado: %s") % type(e).__name__)
        return t
    except Exception:
        try:
            close(s)
        except OSError:
            pass
        raise
