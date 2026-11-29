"""Dispositivo de bloques verificado por un árbol de hashes (estilo dm-verity).

Volumen de datos: `nblocks` bloques de 4 KiB. Árbol: nivel 0 = SHA-256 de cada bloque de
datos (128 hashes de 32 bytes por bloque de 4 KiB); nivel n+1 = SHA-256 de cada bloque del
nivel n; el último nivel tiene un solo bloque y la RAÍZ es el SHA-256 de ese bloque. Los
bloques de hash se rellenan con ceros. En disco, el árbol va a partir de `tree_lba`, nivel 0
primero. Sin sal: la raíz va en un manifiesto firmado, no se usa como secreto.

`VerityDisk` presenta el volumen como un disco de solo lectura (interfaz de los discos de la
HAL: read/write/flush/sectors) a partir del sector 0. Cada bloque de datos que se lee se
comprueba contra su hash, y cada bloque del árbol contra su padre hasta la raíz; un bloque
alterado da KError(EIO). Los bloques del árbol ya verificados se guardan en memoria.

Dónde se guardan el volumen y su árbol, y de dónde sale la raíz, es parte del formato de
arranque (decisión D4); este módulo es solo el mecanismo.
"""
import hashlib

from ..errors import KError, EIO, EROFS

BLOCK = 4096
SECTORS = BLOCK // 512
FANOUT = BLOCK // 32


def tree_levels(nblocks):
    """Número de bloques de cada nivel del árbol, del 0 hacia arriba."""
    if nblocks <= 0:
        raise ValueError("volumen vacío")
    levels, n = [], nblocks
    while True:
        n = (n + FANOUT - 1) // FANOUT
        levels.append(n)
        if n == 1:
            return levels


def build_tree(read_block, nblocks):
    """Calcula el árbol. `read_block(i)` devuelve los 4 KiB del bloque i.
    Devuelve (bytes del árbol para escribir en tree_lba, raíz de 32 bytes)."""
    hashes = [hashlib.sha256(read_block(i)).digest() for i in range(nblocks)]
    out = []
    for count in tree_levels(nblocks):
        blocks = []
        for b in range(count):
            blocks.append(b"".join(hashes[b * FANOUT:(b + 1) * FANOUT]).ljust(BLOCK, b"\0"))
        out.extend(blocks)
        hashes = [hashlib.sha256(x).digest() for x in blocks]
    return b"".join(out), hashes[0]


class VerityDisk(object):
    def __init__(self, disk, data_lba, nblocks, tree_lba, root):
        if type(root) is not bytes or len(root) != 32:
            raise ValueError("raíz verity no válida")
        self.disk = disk
        self.data_lba = data_lba
        self.nblocks = nblocks
        self.tree_lba = tree_lba
        self.root = root
        self.levels = tree_levels(nblocks)
        self.offsets = []                       # primer bloque de cada nivel dentro del árbol
        off = 0
        for count in self.levels:
            self.offsets.append(off)
            off += count
        self.tree_blocks = off
        self.sectors = nblocks * SECTORS
        self._verified = {}                     # (nivel, índice) -> bloque del árbol verificado
        self.failures = 0

    def _fail(self, what):
        self.failures += 1
        raise KError(EIO, "verity: %s no coincide con su hash" % what)

    def _hash_block(self, level, idx):
        key = (level, idx)
        blk = self._verified.get(key)
        if blk is not None:
            return blk
        raw = self.disk.read(self.tree_lba + (self.offsets[level] + idx) * SECTORS, SECTORS)
        digest = hashlib.sha256(raw).digest()
        if level == len(self.levels) - 1:
            expected = self.root
        else:
            parent = self._hash_block(level + 1, idx // FANOUT)
            j = (idx % FANOUT) * 32
            expected = parent[j:j + 32]
        if digest != expected:
            self._fail("bloque %d del nivel %d del árbol" % (idx, level))
        self._verified[key] = raw
        return raw

    def read_block(self, b):
        if not 0 <= b < self.nblocks:
            raise KError(EIO, "verity: bloque fuera del volumen")
        data = self.disk.read(self.data_lba + b * SECTORS, SECTORS)
        leaf = self._hash_block(0, b // FANOUT)
        j = (b % FANOUT) * 32
        if hashlib.sha256(data).digest() != leaf[j:j + 32]:
            self._fail("bloque de datos %d" % b)
        return data

    def read(self, lba, n):
        if lba < 0 or n < 0 or lba + n > self.sectors:
            raise KError(EIO, "verity: lectura fuera del volumen")
        first, last = lba // SECTORS, (lba + n - 1) // SECTORS
        data = b"".join(self.read_block(b) for b in range(first, last + 1)) if n else b""
        start = (lba - first * SECTORS) * 512
        return data[start:start + n * 512]

    def write(self, lba, data):
        raise KError(EROFS, "volumen verificado de solo lectura")

    def flush(self):
        pass
