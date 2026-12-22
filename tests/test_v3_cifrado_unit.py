"""PyOS 3.0: cifrado del volumen de datos (crypto/volcrypt.py) sin máquina: el cifrado de bloque,
las entradas de la cabecera, la conversión por tandas y lo que pasa con un corte a medias."""
import hashlib
import os

import pytest

from pyos.kernel.crypto import volcrypt as vc
from pyos.kernel.fs.buffercache import BufferCache
from pyos.kernel.fs.pyfs import PyFS
from pyos.kernel.fs.vfs import O_CREAT, O_RDONLY, O_WRONLY, VFS


def _vfs(fs):
    v = VFS()
    v.mount("/", fs)
    return v


MK = bytes(range(32))                   # clave de la MAC de la cabecera en estas pruebas


class Esp(object):
    def __init__(self):
        self.files = {}
        self.cut_at = None
        self.writes = 0

    def read(self, rel):
        return self.files.get(rel)

    def write(self, rel, data):
        self.writes += 1
        if self.cut_at is not None and self.writes >= self.cut_at:
            self.files[rel] = data[:64]                 # escritura rota (64 primeros bytes)
            raise KeyboardInterrupt("corte")
        self.files[rel] = bytes(data)


class Disk(object):
    def __init__(self, nblocks, base=8):
        self.base = base
        self.data = bytearray((base + nblocks * 8) * 512)
        self.cut_after = None
        self.wrote = 0

    def read(self, lba, count):
        return bytes(self.data[lba * 512:(lba + count) * 512])

    def write(self, lba, data):
        if self.cut_after is not None:
            self.wrote += 1
            if self.wrote > self.cut_after:
                half = len(data) // 2                       # media escritura y corte
                self.data[lba * 512:lba * 512 + half] = data[:half]
                raise KeyboardInterrupt("corte")
        self.data[lba * 512:lba * 512 + len(data)] = data

    def flush(self):
        pass


def test_bloque_ida_y_vuelta_y_difusion():
    assert vc.self_test()
    wb = vc.WideBlock(os.urandom(32))
    pt = os.urandom(4096)
    ct = wb.encrypt(5, pt)
    assert ct != pt and wb.decrypt(5, ct) == pt
    assert wb.encrypt(6, pt) != ct                                   # el tweak cuenta
    flipped = bytearray(pt)
    flipped[4000] ^= 1                                               # un bit al final...
    ct2 = wb.encrypt(5, bytes(flipped))
    diff = sum(1 for a, b in zip(ct, ct2) if a != b)
    assert diff > 4000                                               # ...cambia todo el bloque
    bad = bytearray(ct)
    bad[0] ^= 1                                                      # y al revés también
    out = wb.decrypt(5, bytes(bad))
    assert sum(1 for a, b in zip(out, pt) if a != b) > 4000
    assert vc.WideBlock(os.urandom(32)).decrypt(5, ct) != pt


def test_entradas_de_la_cabecera():
    vk = os.urandom(32)
    salt = os.urandom(16)
    kek = vc.derive(b"clave1", salt, 1000)
    slot = vc.make_slot("u1000", vk, kek, salt, 1000)
    assert vc.unwrap(slot, b"clave1") == vk
    assert vc.unwrap(slot, b"clave2") is None
    h = {"seq": 0, "cipher": vc.CIPHER, "state": "convirtiendo", "mark": 3, "nblocks": 10,
         "uuid": os.urandom(16), "slots": [slot]}
    esp = Esp()
    w = vc.save_header(esp, h, None, MK)
    h2, which = vc.load_header(esp)
    assert which == w and h2["mark"] == 3 and vc.unwrap(h2["slots"][0], b"clave1") == vk
    h2["mark"] = 7
    vc.save_header(esp, h2, which, MK)                                   # va a la otra copia
    assert set(esp.files) == set(vc.HEADER_FILES)
    rota = bytearray(esp.files[vc.HEADER_FILES[1 - which]])
    rota[40] ^= 1                                                    # media escritura
    esp.files[vc.HEADER_FILES[1 - which]] = bytes(rota)
    assert vc.load_header(esp)[0]["mark"] == 3                       # queda la anterior
    # la cabecera no lleva nada que sirva sin contraseña
    assert vk.hex() not in vc.header_text(h2).decode()


def test_clave_de_recuperacion():
    raw = os.urandom(16)
    text = vc.recovery_format(raw)
    assert len(text) == 29 and text.count("-") == 4
    assert vc.recovery_normalize(text.lower().replace("-", " ")) == text.replace("-", "")
    assert vc.recovery_normalize("hola") is None


def _fs_with_files(nblocks):
    disk = Disk(nblocks)
    cd = vc.CryptDisk(disk, disk.base, nblocks)
    PyFS.format(BufferCache(cd, 0, 4096, nblocks), lambda: 0.0, inode_count=64)
    fs = PyFS(BufferCache(cd, 0, 4096, nblocks), lambda: 0.0)
    v = _vfs(fs)
    v.mkdir("/datos")
    for i in range(20):
        f = v.open("/datos/f%d" % i, O_WRONLY | O_CREAT)
        f.write(("secreto-%d " % i).encode() * 300)
        f.close()
    fs.unmount()
    return disk, cd


def _read_all(disk, nblocks, vk, mark):
    cd = vc.CryptDisk(disk, disk.base, nblocks)
    cd.enable(vk, mark)
    v = _vfs(PyFS(BufferCache(cd, 0, 4096, nblocks), lambda: 0.0))
    out = {}
    for i in range(20):
        out[i] = v.open("/datos/f%d" % i, O_RDONLY).read(1 << 20)
    return out


def _new_header(nblocks):
    return {"seq": 0, "cipher": vc.CIPHER, "state": "convirtiendo", "mark": 0, "nblocks": nblocks,
            "uuid": os.urandom(16), "slots": []}


def test_conversion_entera_y_nada_en_claro():
    nb = 300
    disk, cd = _fs_with_files(nb)
    assert b"secreto-7" in disk.data
    vk = os.urandom(32)
    esp = Esp()
    h = _new_header(nb)
    which = vc.save_header(esp, h, None, MK)
    cd.enable(vk, 0)
    conv = vc.Converter(esp, cd, h, which, MK)
    while conv.step(16):                                             # ni en la copia de cada tanda
        assert b"secreto" not in esp.files.get(vc.BATCH_FILE, b"")
    assert h["state"] == "cifrado" and h["mark"] == nb
    for name, data in esp.files.items():                             # nada en claro en la ESP
        assert b"secreto" not in data and b"PYFS" not in data, name
    assert b"secreto" not in disk.data and b"PYFS" not in disk.data
    assert vc.load_header(esp)[0]["state"] == "cifrado"
    files = _read_all(disk, nb, vk, nb)
    assert files[7].startswith(b"secreto-7 ")


@pytest.mark.parametrize("where", ["datos", "cabecera", "tanda"])
def test_corte_a_mitad_de_una_tanda_se_termina_al_abrir(where):
    nb = 200
    disk, cd = _fs_with_files(nb)
    before = hashlib.sha256(disk.data).hexdigest()
    vk = os.urandom(32)
    esp = Esp()
    h = _new_header(nb)
    which = vc.save_header(esp, h, None, MK)
    cd.enable(vk, 0)
    conv = vc.Converter(esp, cd, h, which, MK)
    conv.step(16)
    conv.step(16)
    if where == "datos":
        disk.cut_after = 0                    # la tanda cifrada se escribe a medias
    elif where == "cabecera":
        esp.cut_at = esp.writes + 2           # la tanda (copia en claro) sí; la cabecera, a medias
    else:
        esp.cut_at = esp.writes + 1           # la copia en claro de la tanda, a medias
    with pytest.raises(KeyboardInterrupt):
        conv.step(16)
    disk.cut_after, esp.cut_at = None, None
    # «arranque» siguiente: lo que diga la cabecera que quedó
    h2, which2 = vc.load_header(esp)
    assert h2["mark"] == 32
    cd2 = vc.CryptDisk(disk, disk.base, nb)
    cd2.enable(vk, h2["mark"])
    conv2 = vc.Converter(esp, cd2, h2, which2, MK)
    conv2.resume()
    while conv2.step(16):
        pass
    files = _read_all(disk, nb, vk, nb)
    for i in range(20):
        assert files[i] == ("secreto-%d " % i).encode() * 300
    assert before != hashlib.sha256(disk.data).hexdigest()


def test_escrituras_durante_la_conversion():
    """Lo que la caché escribe mientras se convierte va cifrado por debajo de la marca y en claro
    por encima, y se lee bien al final."""
    nb = 120
    disk, cd = _fs_with_files(nb)
    vk = os.urandom(32)
    esp = Esp()
    h = _new_header(nb)
    which = vc.save_header(esp, h, None, MK)
    cd.enable(vk, 0)
    cache = BufferCache(cd, 0, 4096, nb)
    fs = PyFS(cache, lambda: 0.0)
    v = _vfs(fs)
    conv = vc.Converter(esp, cd, h, which, MK)
    k = 0
    while True:
        f = v.open("/datos/n%d" % k, O_WRONLY | O_CREAT)
        f.write(b"nuevo-%d " % k * 200)
        f.close()
        cache.sync()
        k += 1
        if not conv.step(8):
            break
    fs.unmount()
    cd2 = vc.CryptDisk(disk, disk.base, nb)
    cd2.enable(vk, nb)
    v2 = _vfs(PyFS(BufferCache(cd2, 0, 4096, nb), lambda: 0.0))
    for i in range(k):
        assert v2.open("/datos/n%d" % i, O_RDONLY).read(1 << 20) == b"nuevo-%d " % i * 200
    assert b"nuevo-" not in disk.data


class _K(object):
    def __init__(self, trial=False, committed=False, hw=True):
        from pyos.kernel.crypto.entropy import EntropyPool
        self.entropy = EntropyPool(lambda: 0.0)
        self.entropy.add(os.urandom(64), "prueba")
        self.entropy.hw_fn = (lambda n: (os.urandom(n), "prueba")) if hw else None   # 3.0
        self.update = type("U", (), {"trial": trial, "committed": committed})()
        self.logs = []

    def log(self, msg, level="info"):
        self.logs.append(msg)


def _vol(k):
    from pyos.kernel.fs.cryptvol import CryptVolume
    disk = Disk(64)
    return CryptVolume(k, Esp(), vc.CryptDisk(disk, disk.base, 64), k.log)


def test_no_se_cifra_en_un_arranque_de_prueba_sin_confirmar():
    from pyos.kernel.errors import KError, EAGAIN
    salt = os.urandom(16)
    kek = vc.derive(b"clave1", salt, vc.PBKDF2_MIN)
    k = _K(trial=True)
    with pytest.raises(KError) as e:
        _vol(k).setup("u1000", salt, vc.PBKDF2_MIN, kek)
    assert e.value.args[0] == EAGAIN
    k = _K(trial=True, committed=True)
    v = _vol(k)
    rec = v.setup("u1000", salt, vc.PBKDF2_MIN, kek)
    assert vc.recovery_normalize(rec) and v.info()["state"] == "convirtiendo"
    with pytest.raises(KError):                                    # pocas iteraciones: no
        v.set_slot("u1001", salt, 1000, vc.derive(b"x", salt, 1000))


def test_sin_entropia_de_hardware_no_se_crea_ninguna_clave():
    """3.0 (decisión del propietario): ni clave del volumen ni de recuperación sin RDRAND o
    EFI_RNG; y no queda nada escrito en la ESP."""
    from pyos.kernel.errors import KError, ENODEV
    salt = os.urandom(16)
    kek = vc.derive(b"clave-larga-1", salt, vc.PBKDF2_MIN)
    k = _K(hw=False)
    esp = Esp()
    disk = Disk(64)
    from pyos.kernel.fs.cryptvol import CryptVolume
    v = CryptVolume(k, esp, vc.CryptDisk(disk, disk.base, 64), k.log)
    with pytest.raises(KError) as e:
        v.setup("u1000", salt, vc.PBKDF2_MIN, kek)
    assert e.value.args[0] == ENODEV
    assert v.info()["state"] == "sin cifrar" and v.info()["hw_entropy"] is None
    assert all(esp.read(n) in (None, b"") for n in vc.HEADER_FILES)
    # con hardware: la clave se crea y el registro dice de qué fuente salió
    k2 = _K()
    v2 = _vol(k2)
    v2.setup("u1000", salt, vc.PBKDF2_MIN, kek)
    assert v2.info()["hw_entropy"] == "prueba"
    assert any("entropy from prueba" in m for m in k2.logs)
    k2.entropy.hw_fn = None                                        # y la de recuperación, igual
    with pytest.raises(KError) as e:
        v2.new_recovery()
    assert e.value.args[0] == ENODEV


def test_iteraciones_minimas_de_las_entradas_nuevas():
    assert vc.PBKDF2_MIN == 600000


def test_con_los_datos_cifrados_no_se_vuelve_a_una_2x():
    from pyos.kernel.update.manager import UpdateManager, _Reject
    um = UpdateManager.__new__(UpdateManager)
    um.k = type("K", (), {"crypt": type("C", (), {"active": True})()})()
    with pytest.raises(_Reject):
        um._crypt_ok("2.0.1")
    um._crypt_ok("3.0.0")
    um.k.crypt.active = False
    um._crypt_ok("2.0.1")


# ---------------------------------------------------------------- auditoría (28 nov, 2.ª ronda)
def _setup_vol(pw=b"clave1"):
    from pyos.kernel.fs.cryptvol import CryptVolume
    k = _K()
    disk = Disk(64)
    esp = Esp()
    v = CryptVolume(k, esp, vc.CryptDisk(disk, disk.base, 64), k.log)
    salt = os.urandom(16)
    rec = v.setup("u1000", salt, vc.PBKDF2_MIN, vc.derive(pw, salt, vc.PBKDF2_MIN))
    return v, esp, disk, rec


def _opens(esp, secret):
    """¿Abre alguna de las dos copias de la cabecera con este secreto?"""
    out = []
    for name in vc.HEADER_FILES:
        h = vc.header_parse(esp.read(name))
        if h is not None:
            out.append(any(vc.unwrap(s, secret) is not None for s in h["slots"]
                           if s["who"] != vc.RECOVERY))
    return out


def test_la_contrasena_anterior_no_abre_ninguna_copia_de_la_cabecera():
    v, esp, disk, rec = _setup_vol()
    v.set_slot("u1001", os.urandom(16), vc.PBKDF2_MIN, vc.derive(b"luis", bytes(16), vc.PBKDF2_MIN))
    salt = os.urandom(16)
    v.set_slot("u1000", salt, vc.PBKDF2_MIN, vc.derive(b"nueva", salt, vc.PBKDF2_MIN))
    assert _opens(esp, b"clave1") == [False, False]          # antes: la otra copia seguía abriendo
    assert _opens(esp, b"nueva") == [True, True]
    v.set_slot("u1001", None, None, None)                    # quitar la cuenta
    for name in vc.HEADER_FILES:
        h = vc.header_parse(esp.read(name))
        assert "u1001" not in [s["who"] for s in h["slots"]]
    old = vc.recovery_normalize(rec)
    v.new_recovery()
    for name in vc.HEADER_FILES:                             # la clave de recuperación vieja, tampoco
        h = vc.header_parse(esp.read(name))
        slot = [s for s in h["slots"] if s["who"] == vc.RECOVERY][0]
        assert vc.unwrap(slot, vc.recovery_secret(old)) is None


def test_cabecera_alterada_no_se_acepta():
    from pyos.kernel.fs.cryptvol import CryptVolume
    v, esp, disk, rec = _setup_vol()
    h, which = vc.load_header(esp)
    h["mark"] = 40                                           # alguien adelanta la marca...
    esp.files[vc.HEADER_FILES[which]] = vc.header_text(h)    # ...y recalcula la suma
    other = vc.HEADER_FILES[1 - which]
    esp.files[other] = esp.files[vc.HEADER_FILES[which]]

    class Console(object):
        def write(self, text):
            pass

        def read_secret(self, prompt):
            return "clave1"
    k = _K()
    v2 = CryptVolume(k, esp, vc.CryptDisk(disk, disk.base, 64), k.log)
    with pytest.raises(vc.CryptError) as e:
        v2.open(Console())
    assert "alterada" in str(e.value)


def test_el_journal_desaparece_al_terminar():
    v, esp, disk, rec = _setup_vol()
    while not v.conv.done:
        v.conv.step()
    assert vc.BATCH_FILE not in esp.files or not esp.files[vc.BATCH_FILE].strip(b"\0")
