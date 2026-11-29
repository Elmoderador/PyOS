"""Formatos firmados de UC: UCMANIFEST 1, UCSIG 1 y UCKEYREC 1 (SPEC_UC §5)."""
import random

import pytest

from pyos.kernel.crypto import manifest as mf

H = "ab" * 32
GOOD = ("UCMANIFEST 1\nversion: 2.0.1\nchannel: stable\ntype: P\n"
        "released: 2026-12-15T10:00:00Z\nexpires: 2027-03-15T00:00:00Z\nmin_from: 2.0.0\n"
        "key_id: pyos-release-test\nset: kernel system\nboot_abi: 2\nuc: 2.0.1\n"
        "component: kernel 2.0.1 change=P rollback=3 size=98304 sha256=%s asset=pyos-kernel-v2.0.1.bin\n"
        "component: system 2.0.1 change=S rollback=3 size=5242880 sha256=%s verity=%s parts=2 asset=pyos-system-v2.0.1.img\n"
        "component: bootloader 2.0.0 change=none rollback=1 size=40960 sha256=%s asset=pyos-boot-v2.0.0.zip\n"
        "changelog: sha256=%s asset=CHANGELOG-v2.0.1.md\nend\n" % (H, H, H, H, H)).encode()


def test_manifiesto_valido():
    m = mf.parse_manifest(GOOD)
    assert m["version"] == "2.0.1" and m["channel"] == "stable" and m["set"] == ["kernel", "system"]
    assert m["components"]["system"]["parts"] == 2 and m["components"]["kernel"]["verity"] is None
    assert m["components"]["bootloader"]["change"] == "none" and m["boot_abi"] == 2


def _bad(old, new):
    data = GOOD.replace(old.encode(), new.encode(), 1)
    assert data != GOOD, old
    with pytest.raises(mf.ManifestError):
        mf.parse_manifest(data)


@pytest.mark.parametrize("old,new", [
    ("UCMANIFEST 1", "UCMANIFEST 2"),
    ("\nend\n", "\nend\n\n"),                                  # algo tras end
    ("\nend\n", "\nend\nx"),
    ("version: 2.0.1\n", "version: 2.0.1\r\n"),               # CR
    ("version: 2.0.1", "version:\t2.0.1"),                    # tabulador
    ("uc: 2.0.1", "uc: 2.0.ñ"),                               # no ASCII
    ("version: 2.0.1", "version: 2.0.01"),                    # cero a la izquierda
    ("version: 2.0.1", "version: 2.0.1.1"),                   # 4 componentes en stable (UC-1)
    ("channel: stable", "channel: nightly"),
    ("type: P", "type: S"),                                   # no es el máximo (UC-7)
    ("type: P", "type: none"),
    ("min_from: 2.0.0\nkey_id", "key_id: x\nmin_from: 2.0.0\nkey_id"),   # fuera de orden
    ("boot_abi: 2\n", "boot_abi: 2\nboot_abi: 2\n"),          # repetido
    ("boot_abi: 2\n", ""),                                    # falta
    ("uc: 2.0.1\n", "uc: 2.0.1\nextra: 1\n"),                 # desconocido
    ("component: kernel", "component: initrd"),               # componente desconocido
    ("bootloader 2.0.0", "kernel 2.0.0"),                     # componente repetido
    ("verity=%s " % H, ""),                                   # verity obligatorio en system
    ("rollback=3 size=98304", "rollback=3 size=98304 verity=%s" % H),
    ("size=98304 sha256", "sha256=%s size=98304 sha256" % H),  # orden de atributos
    ("change=P rollback=3 size=98304 sha256=" + H, "change=P rollback=3 size=98304 sha256=" + H.upper()),
    ("asset=pyos-kernel-v2.0.1.bin", "asset=../etc/passwd"),
    ("set: kernel system", "set: kernel kernel"),
    ("set: kernel system", "set: kernel initrd"),
    ("expires: 2027-03-15T00:00:00Z", "expires: 2026-01-01T00:00:00Z"),
    ("released: 2026-12-15T10:00:00Z", "released: 2026-12-15 10:00:00"),
    ("parts=2", "parts=0"),
    ("version: 2.0.1", "version:  2.0.1"),
])
def test_gramatica_rechaza(old, new):
    _bad(old, new)


def test_limites_y_tipos():
    for data in (GOOD[:-1], b"", "texto", GOOD + b" " * mf.MAX_BYTES,
                 GOOD.replace(b"uc: 2.0.1", b"uc: " + b"9" * 600)):
        with pytest.raises(mf.ManifestError):
            mf.parse_manifest(data)


def test_sandbox_admite_cuatro_componentes():
    data = GOOD.replace(b"channel: stable", b"channel: sandbox").replace(b"version: 2.0.1", b"version: 2.0.1.3")
    with pytest.raises(mf.ManifestError):      # min_from y uc también deben ser de 4 componentes
        mf.parse_manifest(data)
    data = data.replace(b"min_from: 2.0.0", b"min_from: 2.0.0.0").replace(b"uc: 2.0.1", b"uc: 2.0.1.3")
    data = data.replace(b" 2.0.1 change", b" 2.0.1.3 change").replace(b" 2.0.0 change", b" 2.0.0.0 change")
    assert mf.parse_manifest(data)["version"] == "2.0.1.3"


def test_fuzzer_solo_lanza_manifesterror():
    rnd = random.Random(1)
    for i in range(3000):
        data = bytearray(GOOD)
        for _ in range(1 + i % 4):
            pos = rnd.randrange(len(data))
            op = rnd.randrange(3)
            if op == 0:
                data[pos] = rnd.randrange(256)
            elif op == 1:
                del data[pos]
            else:
                data.insert(pos, rnd.choice(b" :=\n.-0aZ"))
        try:
            mf.parse_manifest(bytes(data))
        except mf.ManifestError:
            pass


# ---------------------------------------------------------------- firma y claves
try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    HAVE_REF = True
except ImportError:
    HAVE_REF = False


def _key():
    priv = Ed25519PrivateKey.generate()               # efímera: solo existe durante el test
    pub = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return priv, pub


def _sig(priv, data, key_id="pyos-release-test"):
    return ("UCSIG 1\nkey_id: %s\ned25519: %s\nend\n" % (key_id, priv.sign(data).hex())).encode()


@pytest.mark.skipif(not HAVE_REF, reason="sin la biblioteca de referencia")
def test_verificacion_completa_y_canales():
    priv, pub = _key()
    ring = {"pyos-release-test": {"pubkey": pub, "channels": ["stable"]}}
    assert mf.verify_manifest(GOOD, _sig(priv, GOOD), ring)["version"] == "2.0.1"
    cases = [
        (GOOD.replace(b"size=98304", b"size=98305"), _sig(priv, GOOD), ring, "firma no válida"),
        (GOOD, _sig(priv, GOOD, "otra"), ring, "otra clave"),
        (GOOD, _sig(priv, GOOD), {}, "desconocida"),
        (GOOD, _sig(priv, GOOD), {"pyos-release-test": {"pubkey": pub, "channels": ["sandbox"]}},
         "no puede firmar el canal stable"),
        (GOOD, _sig(_key()[0], GOOD), ring, "firma no válida"),
    ]
    for data, sig, kr, why in cases:
        with pytest.raises(mf.ManifestError) as e:
            mf.verify_manifest(data, sig, kr)
        assert why in str(e.value), (why, str(e.value))


def test_registro_de_claves():
    rec = ("UCKEYREC 1\nseq: 4\naction: add\nkey_id: pyos-release-2027\nrole: release\n"
           "pubkey: %s\nchannels: stable,beta\nnot_before: 2027-01-01T00:00:00Z\n"
           "signed_by: pyos-root-1\nend\n" % H).encode()
    r = mf.parse_keyrec(rec)
    assert r["seq"] == 4 and r["channels"] == ["stable", "beta"] and len(r["pubkey"]) == 32
    for old, new in ((b"action: add", b"action: borrar"), (b"role: release", b"role: dios"),
                     (b"stable,beta", b"stable,stable"), (b"seq: 4", b"seq: -4"),
                     (b"channels: stable,beta", b"channels: todo")):
        with pytest.raises(mf.ManifestError):
            mf.parse_keyrec(rec.replace(old, new))
    assert mf.parse_keyrec(rec.replace(b"stable,beta", b"-"))["channels"] == []
