"""Verificación RSA (RFC 8017): PKCS#1 v1.5 (certificados X.509) y PSS (CertificateVerify de
TLS 1.3, rsa_pss_rsae_*). Solo verifica; claves de 2048 a 4096 bits y e pequeño."""
import hashlib

DIGEST_INFO = {   # prefijos DER de DigestInfo (RFC 8017 §9.2 nota 1)
    "sha256": bytes.fromhex("3031300d060960864801650304020105000420"),
    "sha384": bytes.fromhex("3041300d060960864801650304020205000430"),
    "sha512": bytes.fromhex("3051300d060960864801650304020305000440"),
}
MIN_BITS, MAX_BITS = 2048, 4096


def _check_key(n, e):
    return MIN_BITS <= n.bit_length() <= MAX_BITS and 3 <= e < (1 << 32) and e % 2 == 1


def _em(n, e, sig):
    k = (n.bit_length() + 7) // 8
    if len(sig) != k:
        return None
    s = int.from_bytes(sig, "big")
    if s >= n:
        return None
    return pow(s, e, n).to_bytes(k, "big")


def verify_pkcs1(n, e, sig, digest, alg):
    if not _check_key(n, e) or alg not in DIGEST_INFO:
        return False
    em = _em(n, e, sig)
    if em is None:
        return False
    t = DIGEST_INFO[alg] + digest
    k = len(em)
    expected = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return len(t) + 11 <= k and em == expected


def _mgf1(seed, length, h):
    out, c = b"", 0
    while len(out) < length:
        out += hashlib.new(h, seed + c.to_bytes(4, "big")).digest()
        c += 1
    return out[:length]


def verify_pss(n, e, sig, mhash, alg, salt_len=None):
    """EMSA-PSS-VERIFY con MGF1 del mismo hash. salt_len=None: la longitud del hash (TLS 1.3)."""
    if not _check_key(n, e) or alg not in DIGEST_INFO:
        return False
    em = _em(n, e, sig)
    if em is None:
        return False
    hlen = hashlib.new(alg).digest_size
    slen = hlen if salt_len is None else salt_len
    embits = n.bit_length() - 1
    emlen = (embits + 7) // 8
    em = em[len(em) - emlen:] if len(em) > emlen else em
    if emlen < hlen + slen + 2 or em[-1] != 0xBC:
        return False
    masked, hh = em[:emlen - hlen - 1], em[emlen - hlen - 1:-1]
    zbits = 8 * emlen - embits
    if masked[0] >> (8 - zbits) if zbits else 0:
        return False
    db = bytes(a ^ b for a, b in zip(masked, _mgf1(hh, emlen - hlen - 1, alg)))
    db = bytes([db[0] & (0xFF >> zbits)]) + db[1:]
    ps_len = emlen - hlen - slen - 2
    if db[:ps_len] != b"\x00" * ps_len or db[ps_len] != 1:
        return False
    salt = db[ps_len + 1:]
    return hashlib.new(alg, b"\x00" * 8 + mhash + salt).digest() == hh
