# /lib/x509.py — DER/ASN.1 mínimo y validación de cadenas X.509 para TLS 1.3 (UC en línea, D3).
# include("/lib/x509.py"). Las firmas las verifica el kernel (syscall crypto); aquí solo se
# analiza (con límites) y se decide la cadena. Almacén de raíces: /usr/share/pyos/roots/*.der
# (del sistema) y /etc/pyos/roots/*.der (las que añada el administrador).
SYS_CRYPTO = 112
ROOT_DIRS = ("/usr/share/pyos/roots", "/etc/pyos/roots")
CERT_MAX = 16384
CHAIN_MAX = 6

OID_ECPUB = "1.2.840.10045.2.1"
OID_RSA = "1.2.840.113549.1.1.1"
CURVE_OIDS = {"1.2.840.10045.3.1.7": "p256", "1.3.132.0.34": "p384"}
SIG_OIDS = {"1.2.840.10045.4.3.2": ("ecdsa", "sha256"), "1.2.840.10045.4.3.3": ("ecdsa", "sha384"),
            "1.2.840.113549.1.1.11": ("rsa", "sha256"), "1.2.840.113549.1.1.12": ("rsa", "sha384"),
            "1.2.840.113549.1.1.13": ("rsa", "sha512")}
OID_SAN, OID_BC, OID_KU, OID_EKU = "2.5.29.17", "2.5.29.19", "2.5.29.15", "2.5.29.37"
OID_SERVER_AUTH = "1.3.6.1.5.5.7.3.1"
# 2.0.1: extensiones críticas que se entienden. Una crítica que no está aquí (p. ej.
# nameConstraints, 2.5.29.30) invalida el certificado (RFC 5280 §4.2): si se ignorase, una CA
# intermedia limitada a un dominio podría firmar para cualquier otro.
CRITICAL_OK = (OID_SAN, OID_BC, OID_KU, OID_EKU, "2.5.29.14", "2.5.29.35", "2.5.29.32")


class X509Error(Exception):
    pass


def crypto(op, args):
    return _check(syscall(SYS_CRYPTO, op, args))


# ------------------------------------------------------------------ DER
def der_read(data, pos):
    """(etiqueta, inicio del contenido, fin del contenido)."""
    if pos + 2 > len(data):
        raise X509Error(tr("DER truncado"))
    tag = data[pos]
    ln = data[pos + 1]
    pos += 2
    if ln & 0x80:
        n = ln & 0x7F
        if n == 0 or n > 3 or pos + n > len(data):
            raise X509Error(tr("longitud DER no válida"))
        ln = int.from_bytes(data[pos:pos + n], "big")
        pos += n
    if pos + ln > len(data):
        raise X509Error(tr("DER truncado"))
    return tag, pos, pos + ln


def der_items(data, start, end, limit=64):
    out, pos = [], start
    while pos < end:
        tag, a, b = der_read(data, pos)
        if b > end:
            raise X509Error(tr("DER fuera de su contenedor"))
        out.append((tag, a, b, pos))
        pos = b
        if len(out) > limit:
            raise X509Error(tr("demasiados elementos DER"))
    return out


def oid_str(raw):
    if not raw:
        raise X509Error(tr("OID vacío"))
    parts = [raw[0] // 40, raw[0] % 40]
    v = 0
    for b in raw[1:]:
        v = (v << 7) | (b & 0x7F)
        if not b & 0x80:
            parts.append(v)
            v = 0
    return ".".join(str(x) for x in parts)


def der_time(tag, raw):
    n = 13 if tag == 0x17 else 15                   # UTCTime AAMMDDhhmmssZ / GeneralizedTime
    if len(raw) != n or raw[n - 1:] != b"Z" or any(c < 0x30 or c > 0x39 for c in raw[:n - 1]):
        raise X509Error(tr("fecha no válida"))
    s = raw.decode("ascii")
    if tag == 0x17:
        s = ("19" if int(s[:2]) >= 50 else "20") + s
    return "%s-%s-%sT%s:%s:%sZ" % (s[:4], s[4:6], s[6:8], s[8:10], s[10:12], s[12:14])


# ------------------------------------------------------------------ certificados
def parse_cert(der):
    if len(der) > CERT_MAX:
        raise X509Error(tr("certificado demasiado grande"))
    tag, a, b = der_read(der, 0)
    if tag != 0x30 or b != len(der):
        raise X509Error(tr("no es un certificado"))
    top = der_items(der, a, b, 3)
    if len(top) != 3:
        raise X509Error(tr("certificado mal formado"))
    tbs_tag, ta, tb, tstart = top[0]
    tbs_raw = der[tstart:tb]
    sigalg = der_items(der, top[1][1], top[1][2], 4)
    sig_oid = oid_str(der[sigalg[0][1]:sigalg[0][2]])
    if top[2][0] != 0x03 or der[top[2][1]] != 0:
        raise X509Error(tr("firma del certificado mal formada"))
    sig = der[top[2][1] + 1:top[2][2]]
    f = der_items(der, ta, tb, 16)
    i = 1 if f[0][0] == 0xA0 else 0                # [0] version
    issuer = der[f[i + 2][3]:f[i + 2][2]]
    val = der_items(der, f[i + 3][1], f[i + 3][2], 2)
    nb = der_time(val[0][0], der[val[0][1]:val[0][2]])
    na = der_time(val[1][0], der[val[1][1]:val[1][2]])
    subject = der[f[i + 4][3]:f[i + 4][2]]
    spki = der_items(der, f[i + 5][1], f[i + 5][2], 2)
    alg = der_items(der, spki[0][1], spki[0][2], 2)
    key_oid = oid_str(der[alg[0][1]:alg[0][2]])
    bits = der[spki[1][1] + 1:spki[1][2]]
    key = {"type": None}
    if key_oid == OID_ECPUB:
        curve = CURVE_OIDS.get(oid_str(der[alg[1][1]:alg[1][2]]))
        if curve is None:
            raise X509Error(tr("curva no admitida"))
        key = {"type": "ec", "curve": curve, "point": bits}
    elif key_oid == OID_RSA:
        rs = der_read(bits, 0)
        nn = der_items(bits, rs[1], rs[2], 2)
        key = {"type": "rsa", "n": int.from_bytes(bits[nn[0][1]:nn[0][2]], "big"),
               "e": int.from_bytes(bits[nn[1][1]:nn[1][2]], "big")}
    else:
        raise X509Error(tr("tipo de clave no admitido: ") + key_oid)
    ext = {"ca": False, "pathlen": None, "san": [], "eku": None, "ku_cert_sign": None}
    for tag2, ea, eb, st in f[i + 6:]:
        if tag2 != 0xA3:
            continue
        seq = der_read(der, ea)
        for _, xa, xb, _s in der_items(der, seq[1], seq[2], 32):
            parts = der_items(der, xa, xb, 3)
            oid = oid_str(der[parts[0][1]:parts[0][2]])
            val = parts[-1]
            if len(parts) == 3 and parts[1][0] == 0x01 and der[parts[1][1]:parts[1][2]] != b"\x00" \
                    and oid not in CRITICAL_OK:
                raise X509Error(tr("extensión crítica no admitida: ") + oid)
            if oid == OID_BC:
                inner = der_read(der, val[1])
                items = der_items(der, inner[1], inner[2], 2)
                for t, a2, b2, _x in items:
                    if t == 0x01:
                        ext["ca"] = der[a2:b2] != b"\x00"
                    elif t == 0x02:
                        ext["pathlen"] = int.from_bytes(der[a2:b2], "big")
            elif oid == OID_SAN:
                inner = der_read(der, val[1])
                for t, a2, b2, _x in der_items(der, inner[1], inner[2], 128):
                    if t == 0x82:
                        ext["san"].append(der[a2:b2].decode("ascii", "replace").lower())
            elif oid == OID_EKU:
                inner = der_read(der, val[1])
                ext["eku"] = [oid_str(der[a2:b2]) for t, a2, b2, _x in der_items(der, inner[1], inner[2], 16)]
            elif oid == OID_KU:
                inner = der_read(der, val[1])
                kb = der[inner[1] + 1:inner[2]]
                ext["ku_cert_sign"] = bool(kb and kb[0] & 0x04)
    return {"tbs": tbs_raw, "sig_oid": sig_oid, "sig": sig, "issuer": issuer, "subject": subject,
            "not_before": nb, "not_after": na, "key": key, "ext": ext, "der": der}


def verify_signed_by(child, issuer_key):
    alg = SIG_OIDS.get(child["sig_oid"])
    if alg is None:
        raise X509Error(tr("algoritmo de firma no admitido: ") + child["sig_oid"])
    kind, h = alg
    digest = crypto("hash", [h, child["tbs"]])
    if kind == "ecdsa":
        if issuer_key["type"] != "ec":
            return False
        rs = ecdsa_sig(child["sig"])
        return rs is not None and crypto("ecdsa_verify", [issuer_key["curve"], issuer_key["point"],
                                                          digest, rs[0], rs[1]])
    if issuer_key["type"] != "rsa":
        return False
    return crypto("rsa_verify", [issuer_key["n"], issuer_key["e"], child["sig"], digest, h, "pkcs1"])


def ecdsa_sig(sig):
    try:
        tag, a, b = der_read(sig, 0)
        items = der_items(sig, a, b, 2)
        if tag != 0x30 or len(items) != 2 or b != len(sig):
            return None
        return (int.from_bytes(sig[items[0][1]:items[0][2]], "big"),
                int.from_bytes(sig[items[1][1]:items[1][2]], "big"))
    except X509Error:
        return None


def load_roots():
    roots = []
    for d in ROOT_DIRS:
        try:
            names = sorted(n for n, t in listdir(d) if n.endswith(".der"))
        except OSError:
            continue
        for n in names[:200]:
            try:
                st = stat(d + "/" + n)
                # 3.0: una raíz que no es del sistema o que otros pueden cambiar no cuenta
                if st.get("uid", 0) != 0 or st.get("perm", 0o644) & 0o022:
                    continue
                roots.append(parse_cert(read_file(d + "/" + n)))
            except (X509Error, OSError, ValueError, IndexError):
                pass
    return roots


def host_matches(name, san):
    name = name.lower().rstrip(".")
    for pat in san:
        if pat == name:
            return True
        if pat.startswith("*.") and "." in name and name.split(".", 1)[1] == pat[2:] \
                and "*" not in pat[2:]:
            return True
    return False


def validate_chain(ders, hostname, now_iso, roots=None):
    """Devuelve el certificado hoja analizado o lanza X509Error con el motivo.
    now_iso: fecha actual "AAAA-MM-DDThh:mm:ssZ" o None si el reloj no es fiable."""
    if not ders or len(ders) > CHAIN_MAX:
        raise X509Error(tr("cadena de certificados vacía o demasiado larga"))
    chain = [parse_cert(d) for d in ders]
    roots = load_roots() if roots is None else roots
    leaf = chain[0]
    if not host_matches(hostname, leaf["ext"]["san"]):
        raise X509Error(tr("el certificado no es de %s") % hostname)
    if leaf["ext"]["eku"] is not None and OID_SERVER_AUTH not in leaf["ext"]["eku"]:
        raise X509Error(tr("el certificado no sirve para servidores TLS"))
    for c in chain:
        if now_iso is not None and not (c["not_before"] <= now_iso <= c["not_after"]):
            raise X509Error(tr("certificado fuera de su validez (%s .. %s)") % (c["not_before"], c["not_after"]))
    for i in range(len(chain)):
        cert = chain[i]
        for r in roots:                                  # ¿lo firma directamente una raíz?
            if r["subject"] == cert["issuer"] and verify_signed_by(cert, r["key"]):
                return leaf
            if r["der"] == cert["der"]:
                return leaf
        if i + 1 >= len(chain):
            break
        up = chain[i + 1]
        if up["subject"] != cert["issuer"] or not up["ext"]["ca"] or up["ext"]["ku_cert_sign"] is False:
            raise X509Error(tr("cadena rota en el certificado %d") % (i + 1))
        if up["ext"]["pathlen"] is not None and up["ext"]["pathlen"] < i:
            raise X509Error(tr("pathLenConstraint superado"))
        if not verify_signed_by(cert, up["key"]):
            raise X509Error(tr("firma no válida en el certificado %d") % i)
    raise X509Error(tr("ninguna raíz de confianza firma la cadena"))
