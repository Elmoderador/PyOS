"""Volumen PyFS de solo lectura verificado por árbol de hashes (fs/verity.py)."""
import time

import pytest

from pyos.hal.emulated import FileDisk
from pyos.kernel.errors import KError, EIO, EROFS
from pyos.kernel.fs.buffercache import BufferCache
from pyos.kernel.fs.pyfs import BLOCK, PyFS
from pyos.kernel.fs import verity
from pyos.kernel.fs.vfs import O_CREAT, O_RDONLY, O_RDWR, O_TRUNC, O_WRONLY, OpenFile

NBLOCKS = 600                       # > 128 * 4: el árbol tiene dos niveles
TREE_LBA = NBLOCKS * 8
FILES = {"bin/hola.py": b"print('hola')\n" * 50, "lib/grande.bin": bytes(range(256)) * 2000,
         "etc/vacio": b""}


def _wr(fs, path, data):
    parts = path.split("/")
    for i in range(1, len(parts)):
        try:
            fs.mkdir(parts[:i])
        except KError:
            pass
    of = OpenFile(fs.open(parts, O_RDWR | O_CREAT | O_TRUNC), O_RDWR, path)
    of.write(data)
    of.close()


def _rd(fs, path):
    of = OpenFile(fs.open(path.split("/"), O_RDONLY), O_RDONLY, path)
    out = b""
    while True:
        c = of.read(65536)
        if not c:
            break
        out += c
    of.close()
    return out


@pytest.fixture
def vol(tmp_path):
    """Volumen PyFS con ficheros y su árbol escrito detrás. Devuelve (disco, raíz)."""
    p = tmp_path / "sys.img"
    nt = sum(verity.tree_levels(NBLOCKS))
    p.write_bytes(bytes((NBLOCKS + nt) * BLOCK))
    d = FileDisk(str(p))
    PyFS.format(BufferCache(d, 0, BLOCK, NBLOCKS), time.time, inode_count=128)
    fs = PyFS(BufferCache(d, 0, BLOCK, NBLOCKS), time.time)
    for path, data in FILES.items():
        _wr(fs, path, data)
    fs.unmount()
    d.flush()
    tree, root = verity.build_tree(lambda i: d.read(i * 8, 8), NBLOCKS)
    assert len(tree) == nt * BLOCK
    d.write(TREE_LBA, tree)
    yield d, root
    d.close()


def _mount(d, root):
    vd = verity.VerityDisk(d, 0, NBLOCKS, TREE_LBA, root)
    return PyFS(BufferCache(vd, 0, BLOCK, NBLOCKS), time.time, readonly=True), vd


def test_niveles_del_arbol():
    assert verity.tree_levels(1) == [1]
    assert verity.tree_levels(128) == [1]
    assert verity.tree_levels(129) == [2, 1]
    assert verity.tree_levels(128 * 128 + 1) == [129, 2, 1]


def test_lectura_verificada_y_solo_lectura(vol):
    d, root = vol
    before = d.read(0, 8)
    fs, vd = _mount(d, root)
    for path, data in FILES.items():
        assert _rd(fs, path) == data
    assert d.read(0, 8) == before                # montar no escribió el superbloque
    for op in (lambda: fs.open(["bin", "hola.py"], O_WRONLY), lambda: fs.open(["nuevo"], O_CREAT),
               lambda: fs.mkdir(["x"]), lambda: fs.unlink(["etc", "vacio"]),
               lambda: fs.rename(["etc"], ["etc2"]), lambda: fs.rmdir(["etc"]),
               lambda: fs.fsck(repair=True), lambda: vd.write(0, bytes(512))):
        with pytest.raises(KError) as e:
            op()
        assert e.value.errno == EROFS
    fs.sync()
    fs.unmount()                                 # no hacen nada en solo lectura
    assert fs.fsck(repair=False)["errors"] == 0           # fsck sin reparar sí se puede
    assert vd.failures == 0


def _flip(d, lba, byte=100):
    s = bytearray(d.read(lba, 1))
    s[byte] ^= 0x01
    d.write(lba, bytes(s))


def test_un_bloque_de_datos_alterado_da_eio(vol):
    d, root = vol
    fs, _ = _mount(d, root)
    assert _rd(fs, "lib/grande.bin") == FILES["lib/grande.bin"]
    # se altera el último bloque de datos de grande.bin en el disco
    blocks = [b for b in range(NBLOCKS) if FILES["lib/grande.bin"][-4096:-2048] in d.read(b * 8, 8)]
    assert blocks
    _flip(d, blocks[0] * 8 + 3)
    fs, vd = _mount(d, root)                     # montaje nuevo: caché vacía
    with pytest.raises(KError) as e:
        _rd(fs, "lib/grande.bin")
    assert e.value.errno == EIO and vd.failures == 1
    assert _rd(fs, "bin/hola.py") == FILES["bin/hola.py"]   # lo demás sigue legible


@pytest.mark.parametrize("level_block", [0, 4, 5])    # hojas (0..4) y la cima (5)
def test_un_bloque_del_arbol_alterado_da_eio(vol, level_block):
    d, root = vol
    _flip(d, TREE_LBA + level_block * 8, 7)
    with pytest.raises(KError) as e:
        fs, _ = _mount(d, root)
        for path in FILES:
            _rd(fs, path)
        verity.VerityDisk(d, 0, NBLOCKS, TREE_LBA, root).read(0, NBLOCKS * 8)
    assert e.value.errno == EIO


def test_raiz_equivocada_no_monta(vol):
    d, root = vol
    with pytest.raises(KError) as e:
        _mount(d, bytes(32))
    assert e.value.errno == EIO
    with pytest.raises(ValueError):
        verity.VerityDisk(d, 0, NBLOCKS, TREE_LBA, root[:31])


def test_coste_de_verificar_todo_el_volumen(vol):
    d, root = vol
    vd = verity.VerityDisk(d, 0, NBLOCKS, TREE_LBA, root)
    t0 = time.perf_counter()
    vd.read(0, NBLOCKS * 8)
    dt = time.perf_counter() - t0
    print("\nverity: %d bloques en %.1f ms (%.1f us/bloque)" % (NBLOCKS, dt * 1000, dt / NBLOCKS * 1e6))
    assert dt < 2.0
