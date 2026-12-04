"""AES (FIPS 197) con XTS (IEEE 1619 / NIST SP 800-38E) y GCM (NIST SP 800-38D), en Python puro.

SOLO INVESTIGACIÓN: sirve para medir si un modo estándar es viable dentro de Python.efi. No se
usa en el kernel. Implementa algoritmos estándar, no diseña nada; se comprueba contra la
biblioteca `cryptography` (OpenSSL) en el anfitrión: research/cifrado/test_referencias.py.
No es de tiempo constante (tablas indexadas por datos secretos): en un kernel de Python puro
eso no se puede garantizar en ningún caso.
"""
import struct


def _xt(a):
    a <<= 1
    return (a ^ 0x11B) if a & 0x100 else a


def _build():
    sbox = [0] * 256
    p = q = 1
    sbox[0] = 0x63
    while True:                                    # generador 3 y su inverso
        p = p ^ _xt(p)
        q ^= q << 1
        q ^= q << 2
        q ^= q << 4
        q &= 0xFF
        if q & 0x80:
            q ^= 0x09
        x = q ^ ((q << 1) | (q >> 7)) ^ ((q << 2) | (q >> 6)) ^ ((q << 3) | (q >> 5)) ^ \
            ((q << 4) | (q >> 4))
        sbox[p] = (x ^ 0x63) & 0xFF
        if p == 1:
            break
    inv = [0] * 256
    for i, v in enumerate(sbox):
        inv[v] = i
    te = [[0] * 256 for _ in range(4)]
    td = [[0] * 256 for _ in range(4)]

    def mul(a, b):
        r = 0
        while b:
            if b & 1:
                r ^= a
            a = _xt(a)
            b >>= 1
        return r
    for i in range(256):
        s = sbox[i]
        w = (mul(s, 2) << 24) | (s << 16) | (s << 8) | mul(s, 3)
        s2 = inv[i]
        v = (mul(s2, 14) << 24) | (mul(s2, 9) << 16) | (mul(s2, 13) << 8) | mul(s2, 11)
        for k in range(4):
            te[k][i] = ((w >> (8 * k)) | (w << (32 - 8 * k))) & 0xFFFFFFFF
            td[k][i] = ((v >> (8 * k)) | (v << (32 - 8 * k))) & 0xFFFFFFFF
    return sbox, inv, te, td


SBOX, INV, TE, TD = _build()
RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36]


class AES(object):
    def __init__(self, key):
        if len(key) not in (16, 24, 32):
            raise ValueError("clave AES de 16, 24 o 32 bytes")
        nk = len(key) // 4
        self.nr = nk + 6
        w = list(struct.unpack(">%dI" % nk, key))
        for i in range(nk, 4 * (self.nr + 1)):
            t = w[i - 1]
            if i % nk == 0:
                t = ((t << 8) | (t >> 24)) & 0xFFFFFFFF
                t = (SBOX[t >> 24] << 24) | (SBOX[(t >> 16) & 255] << 16) | \
                    (SBOX[(t >> 8) & 255] << 8) | SBOX[t & 255]
                t ^= RCON[i // nk - 1] << 24
            elif nk > 6 and i % nk == 4:
                t = (SBOX[t >> 24] << 24) | (SBOX[(t >> 16) & 255] << 16) | \
                    (SBOX[(t >> 8) & 255] << 8) | SBOX[t & 255]
            w.append(w[i - nk] ^ t)
        self.ek = [w[4 * r:4 * r + 4] for r in range(self.nr + 1)]
        dk = [list(self.ek[self.nr])]
        for r in range(self.nr - 1, 0, -1):
            dk.append([TD[0][SBOX[x >> 24]] ^ TD[1][SBOX[(x >> 16) & 255]] ^
                       TD[2][SBOX[(x >> 8) & 255]] ^ TD[3][SBOX[x & 255]] for x in self.ek[r]])
        dk.append(list(self.ek[0]))
        self.dk = dk

    def encrypt_block(self, b):
        t0, t1, t2, t3 = TE
        k = self.ek
        s0, s1, s2, s3 = struct.unpack(">4I", b)
        s0 ^= k[0][0]
        s1 ^= k[0][1]
        s2 ^= k[0][2]
        s3 ^= k[0][3]
        for r in range(1, self.nr):
            kr = k[r]
            a0 = t0[s0 >> 24] ^ t1[(s1 >> 16) & 255] ^ t2[(s2 >> 8) & 255] ^ t3[s3 & 255] ^ kr[0]
            a1 = t0[s1 >> 24] ^ t1[(s2 >> 16) & 255] ^ t2[(s3 >> 8) & 255] ^ t3[s0 & 255] ^ kr[1]
            a2 = t0[s2 >> 24] ^ t1[(s3 >> 16) & 255] ^ t2[(s0 >> 8) & 255] ^ t3[s1 & 255] ^ kr[2]
            a3 = t0[s3 >> 24] ^ t1[(s0 >> 16) & 255] ^ t2[(s1 >> 8) & 255] ^ t3[s2 & 255] ^ kr[3]
            s0, s1, s2, s3 = a0, a1, a2, a3
        S = SBOX
        kr = k[self.nr]
        return struct.pack(
            ">4I",
            ((S[s0 >> 24] << 24) | (S[(s1 >> 16) & 255] << 16) | (S[(s2 >> 8) & 255] << 8) | S[s3 & 255]) ^ kr[0],
            ((S[s1 >> 24] << 24) | (S[(s2 >> 16) & 255] << 16) | (S[(s3 >> 8) & 255] << 8) | S[s0 & 255]) ^ kr[1],
            ((S[s2 >> 24] << 24) | (S[(s3 >> 16) & 255] << 16) | (S[(s0 >> 8) & 255] << 8) | S[s1 & 255]) ^ kr[2],
            ((S[s3 >> 24] << 24) | (S[(s0 >> 16) & 255] << 16) | (S[(s1 >> 8) & 255] << 8) | S[s2 & 255]) ^ kr[3])

    def decrypt_block(self, b):
        t0, t1, t2, t3 = TD
        k = self.dk
        s0, s1, s2, s3 = struct.unpack(">4I", b)
        s0 ^= k[0][0]
        s1 ^= k[0][1]
        s2 ^= k[0][2]
        s3 ^= k[0][3]
        for r in range(1, self.nr):
            kr = k[r]
            a0 = t0[s0 >> 24] ^ t1[(s3 >> 16) & 255] ^ t2[(s2 >> 8) & 255] ^ t3[s1 & 255] ^ kr[0]
            a1 = t0[s1 >> 24] ^ t1[(s0 >> 16) & 255] ^ t2[(s3 >> 8) & 255] ^ t3[s2 & 255] ^ kr[1]
            a2 = t0[s2 >> 24] ^ t1[(s1 >> 16) & 255] ^ t2[(s0 >> 8) & 255] ^ t3[s3 & 255] ^ kr[2]
            a3 = t0[s3 >> 24] ^ t1[(s2 >> 16) & 255] ^ t2[(s1 >> 8) & 255] ^ t3[s0 & 255] ^ kr[3]
            s0, s1, s2, s3 = a0, a1, a2, a3
        S = INV
        kr = k[self.nr]
        return struct.pack(
            ">4I",
            ((S[s0 >> 24] << 24) | (S[(s3 >> 16) & 255] << 16) | (S[(s2 >> 8) & 255] << 8) | S[s1 & 255]) ^ kr[0],
            ((S[s1 >> 24] << 24) | (S[(s0 >> 16) & 255] << 16) | (S[(s3 >> 8) & 255] << 8) | S[s2 & 255]) ^ kr[1],
            ((S[s2 >> 24] << 24) | (S[(s1 >> 16) & 255] << 16) | (S[(s0 >> 8) & 255] << 8) | S[s3 & 255]) ^ kr[2],
            ((S[s3 >> 24] << 24) | (S[(s2 >> 16) & 255] << 16) | (S[(s1 >> 8) & 255] << 8) | S[s0 & 255]) ^ kr[3])


# ------------------------------------------------------------------ XTS (sin robo de texto)
def _xts_double(t):
    v = int.from_bytes(t, "little") << 1
    if v >> 128:
        v = (v & ((1 << 128) - 1)) ^ 0x87
    return v.to_bytes(16, "little")


def _x16(a, b):
    return (int.from_bytes(a, "big") ^ int.from_bytes(b, "big")).to_bytes(16, "big")


class XTS(object):
    """XTS-AES; clave de 32 bytes (XTS-AES-128) o 64 (XTS-AES-256). Unidad de datos = sector
    lógico, tweak = su número (16 bytes little-endian, como dm-crypt plain64)."""

    def __init__(self, key):
        h = len(key) // 2
        self.k1, self.k2 = AES(key[:h]), AES(key[h:])

    def _run(self, unit, data, enc):
        if len(data) % 16:
            raise ValueError("XTS sin robo de texto: múltiplos de 16")
        t = self.k2.encrypt_block(unit.to_bytes(16, "little"))
        f = self.k1.encrypt_block if enc else self.k1.decrypt_block
        out = []
        for i in range(0, len(data), 16):
            out.append(_x16(f(_x16(data[i:i + 16], t)), t))
            t = _xts_double(t)
        return b"".join(out)

    def encrypt(self, unit, data):
        return self._run(unit, data, True)

    def decrypt(self, unit, data):
        return self._run(unit, data, False)


# ------------------------------------------------------------------ GCM (nonce de 96 bits)
R = 0xE1 << 120


def _gmul_table(h):
    """Tabla de 16 x 256 (Shoup, 8 bits) para multiplicar por H en GF(2^128)."""
    hv = int.from_bytes(h, "big")
    base = [0] * 128
    v = hv
    for i in range(128):
        base[i] = v
        v = (v >> 1) ^ (R if v & 1 else 0)
    tables = []
    for byte in range(16):
        tab = [0] * 256
        for b in range(256):
            acc = 0
            for bit in range(8):
                if b & (0x80 >> bit):
                    acc ^= base[byte * 8 + bit]
            tab[b] = acc
        tables.append(tab)
    return tables


class GCM(object):
    def __init__(self, key):
        self.aes = AES(key)
        self.tab = _gmul_table(self.aes.encrypt_block(bytes(16)))

    def _ghash(self, aad, ct):
        tab = self.tab
        y = 0

        def blocks(data):
            for i in range(0, len(data), 16):
                yield data[i:i + 16].ljust(16, b"\0")
        for blk in list(blocks(aad)) + list(blocks(ct)) + [
                struct.pack(">QQ", len(aad) * 8, len(ct) * 8)]:
            x = (y ^ int.from_bytes(blk, "big")).to_bytes(16, "big")
            y = 0
            for i in range(16):
                y ^= tab[i][x[i]]
        return y.to_bytes(16, "big")

    def _ctr(self, j0, data):
        c = int.from_bytes(j0[12:], "big")
        pre = j0[:12]
        out = []
        for i in range(0, len(data), 16):
            c = (c + 1) & 0xFFFFFFFF
            ks = self.aes.encrypt_block(pre + c.to_bytes(4, "big"))
            chunk = data[i:i + 16]
            out.append((int.from_bytes(chunk, "big") ^ (int.from_bytes(ks[:len(chunk)], "big"))).to_bytes(len(chunk), "big"))
        return b"".join(out)

    def seal(self, nonce, data, aad=b""):
        j0 = nonce + b"\0\0\0\1"
        ct = self._ctr(j0, data)
        tag = _x16(self.aes.encrypt_block(j0), self._ghash(aad, ct))
        return ct + tag

    def open(self, nonce, data, aad=b""):
        ct, tag = data[:-16], data[-16:]
        j0 = nonce + b"\0\0\0\1"
        want = _x16(self.aes.encrypt_block(j0), self._ghash(aad, ct))
        diff = 0
        for a, b in zip(want, tag):
            diff |= a ^ b
        if diff:
            return None
        return self._ctr(j0, ct)
