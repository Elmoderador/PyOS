"""Firma Ed25519 (RFC 8032) en Python puro, para las herramientas del ANFITRIÓN.

No va en la imagen de PyOS: el kernel solo verifica (pyos/kernel/crypto/ed25519.py). Lo usan
la herramienta de publicación (pyos/tools/release.py, en el equipo del propietario) y las
pruebas, que generan claves desechables en memoria (decisión E5).

No es de tiempo constante: no la uses en un equipo donde otro proceso pueda medir tiempos
mientras firmas. Para la clave de releases, el propietario la usa en su equipo de release.
"""
import hashlib
import os

from ..kernel.crypto import ed25519 as _v

P, L, B = _v.P, _v.L, _v.B


def _encode(pt):
    x, y, z, _ = pt
    zi = pow(z, P - 2, P)
    x, y = x * zi % P, y * zi % P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def _mul(s, pt):
    acc = _v.IDENT
    for i in range(s.bit_length() - 1, -1, -1):
        acc = _v._double(acc)
        if (s >> i) & 1:
            acc = _v._add(acc, pt)
    return acc


def _expand(seed):
    if type(seed) is not bytes or len(seed) != 32:
        raise ValueError("la clave privada Ed25519 son 32 bytes")
    h = hashlib.sha512(seed).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def public_key(seed):
    a, _ = _expand(seed)
    return _encode(_mul(a, B))


def sign(seed, message):
    a, prefix = _expand(seed)
    pub = _encode(_mul(a, B))
    r = int.from_bytes(hashlib.sha512(prefix + bytes(message)).digest(), "little") % L
    rb = _encode(_mul(r, B))
    k = int.from_bytes(hashlib.sha512(rb + pub + bytes(message)).digest(), "little") % L
    s = (r + k * a) % L
    return rb + s.to_bytes(32, "little")


def new_seed():
    """32 bytes del generador del sistema operativo del anfitrión (os.urandom)."""
    return os.urandom(32)


def ucsig(key_id, seed, data):
    """Fichero `UCSIG 1` con la firma de `data`."""
    return ("UCSIG 1\nkey_id: %s\ned25519: %s\nend\n" % (key_id, sign(seed, data).hex())).encode()
