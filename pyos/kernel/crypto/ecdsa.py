"""Verificación ECDSA en P-256 y P-384 (FIPS 186-4), para los certificados y CertificateVerify
de TLS 1.3 (D3). Solo verifica. Coordenadas jacobianas; la multiplicación doble (Straus) es
un generador que cede cada 8 bits."""


class Curve(object):
    def __init__(self, name, p, b, gx, gy, n, size):
        self.name, self.p, self.b, self.g, self.n, self.size = name, p, b, (gx, gy), n, size


P256 = Curve("p256", 2 ** 256 - 2 ** 224 + 2 ** 192 + 2 ** 96 - 1,
             0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b,
             0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296,
             0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5,
             0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551, 32)
P384 = Curve("p384", 2 ** 384 - 2 ** 128 - 2 ** 96 + 2 ** 32 - 1,
             0xb3312fa7e23ee7e4988e056be3f82d19181d9c6efe8141120314088f5013875ac656398d8a2ed19d2a85c8edd3ec2aef,
             0xaa87ca22be8b05378eb1c71ef320ad746e1d3b628ba79b9859f741e082542a385502f25dbf55296c3a545e3872760ab7,
             0x3617de4a96262c6f5d9e98bf9292dc29f8f41dbd289a147ce9da3113b5f0b8c00a60b1ce1d7e819d7a431d7c90ea0e5f,
             0xffffffffffffffffffffffffffffffffffffffffffffffffc7634d81f4372ddf581a0db248b0a77aecec196accc52973, 48)
CURVES = {"p256": P256, "p384": P384}


def on_curve(c, x, y):
    p = c.p
    return 0 <= x < p and 0 <= y < p and (y * y - (x * x * x - 3 * x + c.b)) % p == 0


def _dbl(c, P):
    X, Y, Z = P
    if Y == 0 or Z == 0:
        return (0, 1, 0)
    p = c.p
    YY = Y * Y % p
    S = 4 * X * YY % p
    ZZ = Z * Z % p
    M = 3 * (X - ZZ) * (X + ZZ) % p
    X3 = (M * M - 2 * S) % p
    Y3 = (M * (S - X3) - 8 * YY * YY) % p
    Z3 = 2 * Y * Z % p
    return (X3, Y3, Z3)


def _add(c, P, Q):
    if P[2] == 0:
        return Q
    if Q[2] == 0:
        return P
    p = c.p
    X1, Y1, Z1 = P
    X2, Y2, Z2 = Q
    Z1Z1 = Z1 * Z1 % p
    Z2Z2 = Z2 * Z2 % p
    U1 = X1 * Z2Z2 % p
    U2 = X2 * Z1Z1 % p
    S1 = Y1 * Z2 * Z2Z2 % p
    S2 = Y2 * Z1 * Z1Z1 % p
    if U1 == U2:
        return _dbl(c, P) if S1 == S2 else (0, 1, 0)
    H = (U2 - U1) % p
    R = (S2 - S1) % p
    HH = H * H % p
    HHH = H * HH % p
    V = U1 * HH % p
    X3 = (R * R - HHH - 2 * V) % p
    Y3 = (R * (V - X3) - S1 * HHH) % p
    Z3 = Z1 * Z2 * H % p
    return (X3, Y3, Z3)


def _affine_x(c, P):
    if P[2] == 0:
        return None
    zi = pow(P[2], c.p - 2, c.p)
    return P[0] * zi * zi % c.p


def decode_point(c, data):
    """Punto sin comprimir (0x04 || X || Y). None si no es válido o no está en la curva."""
    if type(data) is not bytes or len(data) != 1 + 2 * c.size or data[0] != 4:
        return None
    x = int.from_bytes(data[1:1 + c.size], "big")
    y = int.from_bytes(data[1 + c.size:], "big")
    return (x, y) if on_curve(c, x, y) else None


def verify_steps(curve, pub, digest, r, s, result):
    """pub: bytes del punto; digest: hash del mensaje (bytes); r, s: enteros."""
    c = CURVES[curve]
    q = decode_point(c, pub)
    if q is None or not (0 < r < c.n and 0 < s < c.n):
        result.append(False)
        return
    e = int.from_bytes(digest, "big")
    nbits = c.n.bit_length()
    if len(digest) * 8 > nbits:
        e >>= len(digest) * 8 - nbits
    w = pow(s, c.n - 2, c.n)
    u1, u2 = e * w % c.n, r * w % c.n
    G = (c.g[0], c.g[1], 1)
    Q = (q[0], q[1], 1)
    GQ = _add(c, G, Q)
    acc = (0, 1, 0)
    for i in range(max(u1.bit_length(), u2.bit_length()) - 1, -1, -1):
        acc = _dbl(c, acc)
        b1, b2 = (u1 >> i) & 1, (u2 >> i) & 1
        if b1 and b2:
            acc = _add(c, acc, GQ)
        elif b1:
            acc = _add(c, acc, G)
        elif b2:
            acc = _add(c, acc, Q)
        if i % 8 == 0:
            yield
    x = _affine_x(c, acc)
    result.append(x is not None and x % c.n == r)


def verify(curve, pub, digest, r, s):
    out = []
    for _ in verify_steps(curve, pub, digest, r, s, out):
        pass
    return out[0]


def parse_der_sig(sig):
    """ECDSA-Sig-Value DER (SEQUENCE { INTEGER r, INTEGER s }) -> (r, s) o None."""
    try:
        if sig[0] != 0x30 or sig[1] != len(sig) - 2:
            return None
        pos, out = 2, []
        for _ in range(2):
            if sig[pos] != 0x02:
                return None
            ln = sig[pos + 1]
            v = sig[pos + 2:pos + 2 + ln]
            if ln == 0 or len(v) != ln or (v[0] & 0x80):
                return None
            out.append(int.from_bytes(v, "big"))
            pos += 2 + ln
        return tuple(out) if pos == len(sig) else None
    except IndexError:
        return None
