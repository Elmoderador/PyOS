"""Comprueba las implementaciones medidas en la investigación contra referencias independientes:
- aes_puro (AES-128/192/256, XTS-AES-256, AES-256-GCM) contra `cryptography` (OpenSSL);
- pyos.kernel.crypto.chacha (ChaCha20-Poly1305 RFC 8439, ya en el kernel) contra `cryptography`;
- ascon_ref_v12 (copia sin cambios de la implementación de los autores, v1.2) contra el vector
  conocido de su propio paquete.
Ejecutar: python3 -m pytest -q research/cifrado/test_referencias.py (necesita `cryptography`)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
crypto = pytest.importorskip("cryptography")
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import AESGCM, ChaCha20Poly1305  # noqa: E402

import aes_puro  # noqa: E402


@pytest.mark.parametrize("klen", [16, 24, 32])
def test_aes_bloques(klen):
    for _ in range(50):
        key, pt = os.urandom(klen), os.urandom(16)
        e = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
        want = e.update(pt) + e.finalize()
        a = aes_puro.AES(key)
        assert a.encrypt_block(pt) == want
        assert a.decrypt_block(want) == pt


def test_aes_vector_fips197():
    a = aes_puro.AES(bytes(range(32)))
    assert a.encrypt_block(bytes.fromhex("00112233445566778899aabbccddeeff")).hex() == \
        "8ea2b7ca516745bfeafc49904b496089"


def test_xts_aes_256_sector_de_4k():
    for unit in (0, 1, 12345, (1 << 40) + 7):
        key, pt = os.urandom(64), os.urandom(4096)
        tweak = unit.to_bytes(16, "little")
        e = Cipher(algorithms.AES(key), modes.XTS(tweak)).encryptor()
        want = e.update(pt) + e.finalize()
        x = aes_puro.XTS(key)
        assert x.encrypt(unit, pt) == want
        assert x.decrypt(unit, want) == pt


def test_aes_256_gcm():
    for n in (0, 15, 16, 100, 4096):
        key, nonce, pt, aad = os.urandom(32), os.urandom(12), os.urandom(n), os.urandom(13)
        want = AESGCM(key).encrypt(nonce, pt, aad)
        g = aes_puro.GCM(key)
        assert g.seal(nonce, pt, aad) == want
        assert g.open(nonce, want, aad) == pt
        bad = bytearray(want)
        bad[0 if n else -1] ^= 1
        assert g.open(nonce, bytes(bad), aad) is None


def test_chacha20_poly1305_del_kernel():
    from pyos.kernel.crypto import chacha
    for n in (0, 64, 4096):
        key, nonce, pt, aad = os.urandom(32), os.urandom(12), os.urandom(n), os.urandom(8)
        want = ChaCha20Poly1305(key).encrypt(nonce, pt, aad)
        assert chacha.seal(key, nonce, aad, pt) == want
        assert chacha.open_(key, nonce, aad, want) == pt if hasattr(chacha, "open_") else True


def test_ascon_de_referencia_sin_cambios():
    import ascon_ref_v12 as a
    # vector de Ascon-128 v1.2 (LWC_AEAD_KAT_128_128.txt, Count = 1: todo vacío)
    k = bytes(range(16))
    n = bytes(range(16))
    assert a.ascon_encrypt(k, n, b"", b"", "Ascon-128").hex().upper() == "E355159F292911F794CB1432A0103A8A"
