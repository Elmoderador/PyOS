"""X25519 (RFC 7748) en Python puro, para el intercambio de claves de TLS 1.3 (D3).
Escalera de Montgomery como generador: cede cada 16 bits para que la syscall `crypto` pueda
repartir el trabajo en rodajas cortas."""
P = 2 ** 255 - 19
A24 = 121665


def _decode_scalar(k):
    b = bytearray(k)
    b[0] &= 248
    b[31] &= 127
    b[31] |= 64
    return int.from_bytes(bytes(b), "little")


def _decode_u(u):
    b = bytearray(u)
    b[31] &= 127
    return int.from_bytes(bytes(b), "little") % P


def x25519_steps(k, u, result):
    if len(k) != 32 or len(u) != 32:
        raise ValueError("X25519: claves de 32 bytes")
    k = _decode_scalar(k)
    x1 = _decode_u(u)
    x2, z2, x3, z3 = 1, 0, x1, 1
    swap = 0
    for t in range(254, -1, -1):
        kt = (k >> t) & 1
        swap ^= kt
        if swap:
            x2, x3, z2, z3 = x3, x2, z3, z2
        swap = kt
        a = (x2 + z2) % P
        aa = a * a % P
        b = (x2 - z2) % P
        bb = b * b % P
        e = (aa - bb) % P
        c = (x3 + z3) % P
        d = (x3 - z3) % P
        da = d * a % P
        cb = c * b % P
        x3 = (da + cb) % P
        x3 = x3 * x3 % P
        z3 = (da - cb) % P
        z3 = x1 * (z3 * z3 % P) % P
        x2 = aa * bb % P
        z2 = e * (aa + A24 * e) % P
        if t % 16 == 0:
            yield
    if swap:
        x2, x3, z2, z3 = x3, x2, z3, z2
    out = x2 * pow(z2, P - 2, P) % P
    result.append(out.to_bytes(32, "little"))


def x25519(k, u):
    r = []
    for _ in x25519_steps(k, u, r):
        pass
    return r[0]


BASE = (9).to_bytes(32, "little")
