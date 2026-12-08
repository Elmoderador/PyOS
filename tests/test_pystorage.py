"""4.0.0, fase 7 (PyStorage): cuotas por uid en PyFS sin cambiar el formato, y la orden
almacenamiento. La propiedad principal: el uso que mantiene PyFS en cada asignación y liberación
es siempre el mismo que sale de recorrer todos los inodos."""
import random
import re
import time

import pytest

from pyos.hal.emulated import FileDisk, elevated
from pyos.kernel.errors import KError, ENOSPC
from pyos.kernel.fs.buffercache import BufferCache
from pyos.kernel.fs.pyfs import BLOCK, PyFS
from pyos.kernel.fs.vfs import O_CREAT, O_RDWR, O_TRUNC, OpenFile
from tests.secbench import _image
from tests.test_sec import boot

NBLOCKS = 1024


@pytest.fixture
def fs(tmp_path):
    p = tmp_path / "fs.img"
    p.write_bytes(bytes(NBLOCKS * BLOCK))
    d = FileDisk(str(p))
    PyFS.format(BufferCache(d, 0, BLOCK, NBLOCKS), time.time, inode_count=256)
    f = PyFS(BufferCache(d, 0, BLOCK, NBLOCKS, capacity=512), time.time)
    yield f
    d.close()


def nz(d):
    return dict((u, c) for u, c in d.items() if c)


def wr(fs, path, data, uid):
    of = OpenFile(fs.open([path], O_RDWR | O_CREAT | O_TRUNC, owner=(uid, 0o644)), O_RDWR, path)
    try:
        return of.write(data)
    finally:
        of.close()


def test_sin_cuotas_no_se_cuenta_nada(fs):
    wr(fs, "a", b"x" * 10000, 1000)
    assert fs.quotas is None and fs.usage is None


def test_la_cuota_limita_y_el_uso_coincide_siempre_con_el_recuento(fs):
    wr(fs, "antes", b"x" * (3 * BLOCK), 1000)                   # ya ocupaba antes de la cuota
    fs.set_quotas({1000: 10})
    assert fs.usage[1000] == 3 == fs.scan_usage()[1000]
    assert wr(fs, "b", b"y" * (5 * BLOCK), 1000) == 5 * BLOCK
    with pytest.raises(KError) as e:
        wr(fs, "c", b"z" * (5 * BLOCK), 1000)                   # 3 + 5 + 5 > 10
    assert e.value.errno == ENOSPC and "cuota de disco agotada (uid 1000" in e.value.args[1]
    assert nz(fs.usage) == nz(fs.scan_usage())                          # la escritura parcial cuenta bien
    wr(fs, "otro", b"w" * (20 * BLOCK), 1001)                   # otro uid: sin límite
    fs.unlink(["b"])
    assert nz(fs.usage) == nz(fs.scan_usage()) and fs.usage[1000] < 10
    fs.set_owner(["otro"], uid=1000)                            # chown: el uso pasa al nuevo dueño
    assert nz(fs.usage) == nz(fs.scan_usage()) and fs.usage[1000] > 10
    with pytest.raises(KError):
        wr(fs, "d", b"q" * BLOCK, 1000)                         # ya está por encima
    fs.set_quotas({})
    assert fs.quotas is None and wr(fs, "d", b"q" * BLOCK, 1000) == BLOCK


def test_operaciones_al_azar_mantienen_el_recuento(fs):
    rnd = random.Random(4)
    fs.set_quotas({1000: 60, 1001: 40})
    names = ["f%d" % i for i in range(12)]
    for _ in range(300):
        n = rnd.choice(names)
        op = rnd.random()
        try:
            if op < 0.5:
                wr(fs, n, b"d" * rnd.randrange(0, 9 * BLOCK), rnd.choice((1000, 1001)))
            elif op < 0.7:
                fs.unlink([n])
            elif op < 0.85:
                ino = fs._walk([n])
                fs.truncate(ino, rnd.randrange(0, 4 * BLOCK))
            else:
                fs.set_owner([n], uid=rnd.choice((1000, 1001)))
        except KError:
            pass
        assert nz(fs.usage) == nz(fs.scan_usage())


QUOTA_PROG = b'''
def main(argv):
    fd = open("/root/grande", O_WRONLY | O_CREAT | O_TRUNC)
    total = 0
    try:
        for i in range(64):
            total += write(fd, bytes(32768))
        print("ESCRITO_TODO", total)
    except OSError as e:
        print("CORTADO", total, e.args[0])
    close(fd)
'''


def test_cuota_en_el_sistema_y_persistente(tmp_path):
    from tests.sysfuzz import add_files
    img = _image()
    add_files(img, {"/root/llena.py": QUOTA_PROG})
    out = boot(img, ["id", *elevated("-c fs.admin almacenamiento cuota 1000 1"), "/root/llena.py",
                     "almacenamiento", "halt"], timeout=180)
    assert "almacenamiento: cuota del uid 1000: 1 MiB" in out, out[-3000:]
    m = re.search(r"CORTADO (\d+) 28", out)
    assert m and int(m.group(1)) <= 1 << 20, out[-2000:]
    assert re.search(r"Cuota uid 1000\s+\d+ MiB de 1 MiB", out)
    out2 = boot(img, ["dmesg", "almacenamiento", "halt"], timeout=180)       # tras reiniciar
    assert "almacenamiento: 1 cuotas por usuario" in out2
    assert re.search(r"Cuota uid 1000\s+\d+ MiB de 1 MiB", out2)


def test_quotas_inseguro_se_ignora():
    from tests.sysfuzz import add_files
    img = _image()
    add_files(img, {"/etc/pyos/quotas": b"1000 1\n"})
    out = boot(img, [*elevated("-c fs.admin /bin/chmod.py 666 /etc/pyos/quotas"), "halt"], timeout=180)
    out2 = boot(img, ["dmesg", "halt"], timeout=180)
    assert "cuotas ignoradas" in out2
