"""Verificación Ed25519 del kernel (RFC 8032). La biblioteca `cryptography` del anfitrión solo
se usa aquí, como referencia independiente para firmar con claves de prueba efímeras."""
import os
import time

import pytest

from pyos.kernel.crypto import ed25519 as ed

# RFC 8032 §7.1, TEST 1-3 y TEST SHA(abc): (clave secreta, clave pública, mensaje, firma)
RFC = [
    ("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
     "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
    ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
     "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
    ("c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
     "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
     "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a"),
]

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    HAVE_REF = True
except ImportError:                                  # CPython 3.6 sin la biblioteca
    HAVE_REF = False


def _raw_pub(priv):
    return priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


@pytest.mark.parametrize("sk,pk,msg,sig", RFC)
def test_vectores_rfc8032(sk, pk, msg, sig):
    pk, msg, sig = bytes.fromhex(pk), bytes.fromhex(msg), bytes.fromhex(sig)
    assert ed.verify(pk, msg, sig)
    if HAVE_REF:                                     # el vector no es un error de copia
        priv = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(sk))
        assert _raw_pub(priv) == pk and priv.sign(msg) == sig


@pytest.mark.skipif(not HAVE_REF, reason="sin la biblioteca de referencia")
def test_firmas_aleatorias_y_manipuladas():
    for i in range(40):
        priv = Ed25519PrivateKey.generate()          # efímera, solo en memoria del test
        pk = _raw_pub(priv)
        msg = os.urandom(i * 7)
        sig = priv.sign(msg)
        assert ed.verify(pk, msg, sig)
        bit = i % (64 * 8)
        bad = bytearray(sig)
        bad[bit // 8] ^= 1 << (bit % 8)
        assert not ed.verify(pk, msg, bytes(bad))
        assert not ed.verify(pk, msg + b"x", sig)
        other = _raw_pub(Ed25519PrivateKey.generate())
        assert not ed.verify(other, msg, sig)


def test_rechazos_estrictos():
    pk, msg, sig = (bytes.fromhex(x) for x in RFC[1][1:])
    s = int.from_bytes(sig[32:], "little")
    assert not ed.verify(pk, msg, sig[:32] + (s + ed.L).to_bytes(32, "little"))   # S + L
    ident = (1).to_bytes(32, "little")                                            # orden 1
    assert not ed.verify(ident, msg, sig)
    assert not ed.verify(pk, msg, ident + sig[32:])                               # R débil
    noncanon = (ed.P + 1).to_bytes(32, "little")                                  # y >= p
    assert not ed.verify(noncanon, msg, sig)
    for args in ((pk[:31], msg, sig), (pk, msg, sig[:63]), (bytearray(pk), msg, sig),
                 (pk, "texto", sig), (pk, msg, None)):
        assert not ed.verify(*args)


def test_coste_de_una_verificacion():
    pk, msg, sig = (bytes.fromhex(x) for x in RFC[2][1:])
    t0 = time.perf_counter()
    for _ in range(5):
        assert ed.verify(pk, msg, sig)
    per = (time.perf_counter() - t0) / 5
    print("\ned25519.verify: %.1f ms por firma" % (per * 1000))
    assert per < 0.5            # holgado: en CPython nativo son milisegundos


# ---------------------------------------------------------------- desde PyOS (syscall 87)
VERIFY_PROG = ("""include("/lib/crypto.py")


def main(argv):
    pk = bytes.fromhex("%s")
    sig = bytes.fromhex("%s")
    t0 = uptime_us()
    ok = ed25519_verify(pk, b"\\x72", sig)
    t1 = uptime_us()
    bad = ed25519_verify(pk, b"\\x73", sig)
    try:
        ed25519_verify("no", b"", sig)
    except OSError as e:
        print("tipo:", e.args[0])
    print("VERIFY", ok, bad, "%%d us" %% (t1 - t0))
""" % (RFC[1][1], RFC[1][3])).encode()


def test_verificacion_desde_un_programa_de_pyos():
    from tests.secbench import _image
    from tests.sysfuzz import add_files
    from tests.test_sec import boot
    img = _image()
    add_files(img, {"/bin/verifica.py": VERIFY_PROG})
    out = boot(img, ["verifica", "halt"], timeout=120)
    assert "VERIFY True False" in out and "tipo: 22" in out, out[-800:]
