"""ChaCha20-Poly1305 (RFC 8439) en Python puro, para TLS 1.3 (UC en línea, D3).

El kernel lo ofrece por la syscall `crypto` en trozos acotados (crypto/jobs.py): un proceso
no puede usarlo para quedarse con la CPU. No es de tiempo constante (Python puro); el modelo
de amenazas de PyOS no incluye a un atacante que mida tiempos en la misma máquina, y la
integridad de lo instalado no depende de TLS (firmas, SPEC_UC §5)."""
import struct

_M32 = 0xFFFFFFFF
_CONST = (0x61707865, 0x3320646E, 0x79622D32, 0x6B206574)


def _rotl(v, n):
    return ((v << n) & _M32) | (v >> (32 - n))


def _block(key_words, counter, nonce_words):
    s = list(_CONST) + list(key_words) + [counter & _M32] + list(nonce_words)
    x = list(s)
    for _ in range(10):
        for a, b, c, d in ((0, 4, 8, 12), (1, 5, 9, 13), (2, 6, 10, 14), (3, 7, 11, 15),
                           (0, 5, 10, 15), (1, 6, 11, 12), (2, 7, 8, 13), (3, 4, 9, 14)):
            xa, xb, xc, xd = x[a], x[b], x[c], x[d]
            xa = (xa + xb) & _M32
            xd ^= xa
            xd = ((xd << 16) & _M32) | (xd >> 16)
            xc = (xc + xd) & _M32
            xb ^= xc
            xb = ((xb << 12) & _M32) | (xb >> 20)
            xa = (xa + xb) & _M32
            xd ^= xa
            xd = ((xd << 8) & _M32) | (xd >> 24)
            xc = (xc + xd) & _M32
            xb ^= xc
            xb = ((xb << 7) & _M32) | (xb >> 25)
            x[a], x[b], x[c], x[d] = xa, xb, xc, xd
    return struct.pack("<16I", *[(x[i] + s[i]) & _M32 for i in range(16)])


def _words(key, nonce):
    if len(key) != 32 or len(nonce) != 12:
        raise ValueError("clave de 32 bytes y nonce de 12")
    return struct.unpack("<8I", key), struct.unpack("<3I", nonce)


def chacha20_steps(key, counter, nonce, data, out):
    """Generador: cifra `data` en `out` (bytearray) de 64 en 64 bytes; cede cada 16 bloques."""
    kw, nw = _words(key, nonce)
    n = len(data)
    for i in range(0, n, 64):
        ks = _block(kw, counter + i // 64, nw)
        chunk = data[i:i + 64]
        out += bytes(a ^ b for a, b in zip(chunk, ks))
        if (i // 64) % 16 == 15:
            yield


def chacha20(key, counter, nonce, data):
    out = bytearray()
    for _ in chacha20_steps(key, counter, nonce, data, out):
        pass
    return bytes(out)


_P1305 = (1 << 130) - 5


def poly1305(key, msg):
    r = int.from_bytes(key[:16], "little") & 0x0FFFFFFC0FFFFFFC0FFFFFFC0FFFFFFF
    s = int.from_bytes(key[16:32], "little")
    acc = 0
    for i in range(0, len(msg), 16):
        n = int.from_bytes(msg[i:i + 16] + b"\x01", "little")
        acc = ((acc + n) * r) % _P1305
    return ((acc + s) & ((1 << 128) - 1)).to_bytes(16, "little")


def _pad16(n):
    return b"\x00" * ((16 - n % 16) % 16)


def _mac_data(aad, ct):
    return aad + _pad16(len(aad)) + ct + _pad16(len(ct)) + struct.pack("<QQ", len(aad), len(ct))


def seal_steps(key, nonce, aad, plaintext, result):
    otk = _block(*_words(key, nonce)[:1], 0, _words(key, nonce)[1])[:32]
    ct = bytearray()
    for _ in chacha20_steps(key, 1, nonce, plaintext, ct):
        yield
    result.append(bytes(ct) + poly1305(otk, _mac_data(aad, bytes(ct))))


def open_steps(key, nonce, aad, sealed, result):
    if len(sealed) < 16:
        result.append(None)
        return
    ct, tag = sealed[:-16], sealed[-16:]
    otk = _block(*_words(key, nonce)[:1], 0, _words(key, nonce)[1])[:32]
    good = poly1305(otk, _mac_data(aad, ct))
    diff = 0
    for a, b in zip(good, tag):
        diff |= a ^ b
    if diff:
        result.append(None)
        return
    pt = bytearray()
    for _ in chacha20_steps(key, 1, nonce, ct, pt):
        yield
    result.append(bytes(pt))


def seal(key, nonce, aad, plaintext):
    r = []
    for _ in seal_steps(key, nonce, aad, plaintext, r):
        pass
    return r[0]


def open_(key, nonce, aad, sealed):
    r = []
    for _ in open_steps(key, nonce, aad, sealed, r):
        pass
    return r[0]
