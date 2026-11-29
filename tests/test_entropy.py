"""Depósito de entropía del kernel."""
import re

from pyos.kernel.crypto.entropy import EntropyPool, EVENTS_PER_MIX
from pyos.hal import emulated

from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_sec import boot


def test_salida_distinta_y_renovacion_de_clave():
    t = [0.0]
    p = EntropyPool(lambda: t[0])
    a, b = p.random_bytes(32), p.random_bytes(32)
    assert a != b and len(p.random_bytes(200)) == 200 and p.random_bytes(0) == b""
    k1 = p.key
    p.random_bytes(1)
    assert p.key != k1                           # la clave cambia tras cada petición


def test_eventos_cambian_la_salida():
    def pool(times):
        it = iter(times)
        p = EntropyPool(lambda: next(it))
        for _ in range(EVENTS_PER_MIX):
            p.event(0)
        return p.random_bytes(32), p
    x, px = pool([i * 0.01 for i in range(EVENTS_PER_MIX)])
    y, _ = pool([i * 0.01 for i in range(EVENTS_PER_MIX)])
    z, _ = pool([i * 0.01 + 1e-9 for i in range(EVENTS_PER_MIX)])
    assert x == y and x != z                     # determinista con las mismas entradas
    assert px.info()["sources"] == ["interrupciones"] and px.info()["events"] == EVENTS_PER_MIX


PROG = b'''
def main(argv):
    of = open("/dev/random")
    print("RND", read(of, 16).hex())
'''


def test_dos_arranques_dan_aleatoriedad_distinta_aunque_la_hal_no_ayude(monkeypatch):
    monkeypatch.setattr(emulated.Machine, "random_bytes", lambda self, n: bytes(n))   # HAL inútil
    img = _image()
    add_files(img, {"/bin/rnd.py": PROG})
    outs = [boot(img, ["rnd", "ls -l /var/lib", "halt"], timeout=60) for _ in range(2)]
    vals = [re.search(r"RND ([0-9a-f]{32})", o).group(1) for o in outs]
    assert vals[0] != vals[1]                    # la semilla persistente y el ruido de las IRQ
    assert "primer arranque" in outs[0] and "primer arranque" not in outs[1]
    assert "random-seed" in outs[1]
