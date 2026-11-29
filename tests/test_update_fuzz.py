"""Fuzzer con estado de las syscalls update_* (2.0.1): un proceso CON update.stage (el peor caso
sin firma: uc-lite comprometido) las llama en cualquier orden y con argumentos hostiles.

sysfuzz.py ya las prueba sin la capacidad (EPERM). Aquí se prueba lo que hay detrás de la
capacidad. Invariantes que nunca se pueden romper:
- el kernel solo responde con un resultado o KError; nunca otra excepción;
- el conjunto en uso (A: su cabecera, su kernel y su volumen de sistema) no cambia ni un byte;
- sin un manifiesto bien firmado no se puede activar nada: el próximo arranque sigue siendo A;
- después de todo, la máquina arranca.
"""
import hashlib
import random

import pytest

from pyos.kernel import syscalls as S
from pyos.kernel.errors import KError
from pyos.kernel.update import bootfmt
from tests.uc_harness import Bench, Proc


class _K(object):
    def __init__(self, um):
        self.update = um


def gate(b, fn, p, *args):
    """Como Kernel._syscall_gate: KError, TypeError, ValueError y OverflowError son errores
    normales (EINVAL); cualquier otra excepción sería un Oops del kernel y la prueba falla."""
    try:
        return fn(_K(b.um), p, *args)
    except (KError, TypeError, ValueError, OverflowError):
        return None


def set_a_digest(b):
    rec, _ = bootfmt.read_record(b.disk)
    parts = [bytes(b.disk.read(bootfmt.SET_LBAS[0], bootfmt.SET_SECTORS[0])),
             bytes(b.disk.read(bootfmt.sys_lba(rec, 0), rec.sys_sectors))]
    return hashlib.sha256(b"".join(parts)).hexdigest()


def junk(rnd, good):
    """Variantes hostiles de un argumento."""
    pick = rnd.randrange(14)
    if pick == 0:
        return None
    if pick == 1:
        return -1
    if pick == 2:
        return 2 ** 70
    if pick == 3:
        return "kernel"
    if pick == 4:
        return b""
    if pick == 5:
        return b"\x00" * 70000
    if pick == 6:
        return [1, 2]
    if pick == 7 and isinstance(good, (bytes, bytearray)) and good:
        d = bytearray(good)
        d[rnd.randrange(len(d))] ^= 1 << rnd.randrange(8)
        return bytes(d)
    if pick == 8 and isinstance(good, (bytes, bytearray)):
        return bytes(good[:rnd.randrange(len(good) + 1)])
    if pick == 9:
        return bytearray(b"x" * 10)
    if pick == 10:
        return 3.5
    if pick == 11:
        return "system"
    if pick == 12:
        return "bootloader"
    return good


@pytest.mark.parametrize("seed", range(6))
def test_update_syscalls_hostiles(tmp_path, seed):
    rnd = random.Random(seed)
    b = Bench(tmp_path)
    before = set_a_digest(b)
    good = b.release()
    evil = b.release(version="2.0.2")
    evil_sig = evil.sig.replace(b"ed25519: ", b"ed25519: 0")[:len(evil.sig)]
    procs = [Proc(10), Proc(11), Proc(99)]
    blobs = {"kernel": good.kernel, "system": good.system, "bootloader": good.bootloader}
    activated_good = False
    for step in range(400):
        p = rnd.choice(procs)
        op = rnd.choice([0, 1, 1, 1, 1, 2, 2, 3, 4, 4, 5, 6, 7, 8])
        try:
            if op == 0:
                if rnd.random() < 0.5:                 # la mitad, una transacción legítima
                    m, s = good.manifest, good.sig
                else:
                    m = junk(rnd, rnd.choice([good.manifest, evil.manifest]))
                    s = junk(rnd, rnd.choice([good.sig, evil_sig]))
                gate(b, S.sys_update_begin, p, m, s)
            elif op in (1, 2, 3):
                comp = junk(rnd, rnd.choice(["kernel", "system", "bootloader"]))
                data = blobs.get(comp) if isinstance(comp, str) else None
                tx = b.um.tx
                off = tx.comps[comp].written if tx and isinstance(comp, str) and comp in tx.comps else 0
                chunk = data[off:off + rnd.choice([1, 511, 512, 4096, 65536])] if data else b"x"
                if rnd.random() < 0.6:
                    gate(b, S.sys_update_write, p, comp, off, chunk)
                else:
                    gate(b, S.sys_update_write, p, comp, junk(rnd, off), junk(rnd, chunk))
            elif op == 4:
                gate(b, S.sys_update_finish, p, junk(rnd, rnd.choice(["kernel", "system", "bootloader"])))
            elif op == 5:
                r = gate(b, S.sys_update_activate, p)
                if isinstance(r, dict):
                    activated_good = True
            elif op == 6:
                gate(b, S.sys_update_abort, p)
            elif op == 7:
                gate(b, S.sys_update_rollback, p)
            else:
                gate(b, S.sys_update_keyrec, p, junk(rnd, b.keys.chain[0][0]), junk(rnd, b.keys.chain[0][1]))
        except KError:
            pass
        if rnd.random() < 0.03:
            b.clock[0] += 700                          # transacciones huérfanas
            b.um.timer()
        assert set_a_digest(b) == before, "el conjunto en uso cambió (paso %d, op %d)" % (step, op)
    info = b.boot()
    assert info is not None, "la máquina no arranca"
    if not activated_good:
        assert info["set_name"] == "A" and info["version"] == "2.0.0"
    else:                                              # solo puede haber activado lo firmado
        assert info["version"] in ("2.0.0", "2.0.1")
    b.close()


def test_completa_aun_despues_del_fuzz(tmp_path):
    """Tras el ruido, una instalación correcta sigue funcionando (nada quedó a medias)."""
    rnd = random.Random(77)
    b = Bench(tmp_path)
    p = Proc(10)
    for _ in range(80):
        try:
            b.um.begin(p, junk(rnd, b"UCMANIFEST 1\n"), junk(rnd, b"UCSIG 1\n"))
            b.um.write(p, "kernel", 0, b"x" * 512)
        except KError:
            pass
    b.um.abort(p) if b.um.tx is not None else None
    ok, res = b.install(b.release())
    assert ok, res
    assert b.boot()["version"] == "2.0.1"
    b.close()


@pytest.mark.parametrize("seed", range(4))
def test_instalacion_legitima_con_interferencias(tmp_path, seed):
    """El dueño instala bien; entre medias, otros procesos (y él mismo con argumentos malos)
    intentan colarse. Al final: la versión firmada queda en prueba y arranca, y A no cambió."""
    rnd = random.Random(100 + seed)
    b = Bench(tmp_path)
    before = set_a_digest(b)
    good = b.release()
    owner, other = Proc(10), Proc(11)
    blobs = {"kernel": good.kernel, "system": good.system, "bootloader": good.bootloader}
    hostile = 0

    def noise():
        nonlocal hostile
        hostile += 1
        who = rnd.choice([owner, other])
        k = rnd.randrange(7)
        comp = rnd.choice(["kernel", "system", "bootloader", "nada", ""])
        if k == 0:
            gate(b, S.sys_update_write, who, comp, rnd.choice([0, 1, 512, 10 ** 9, -5]),
                 rnd.choice([b"x", b"\x00" * 65536, b"y" * 65537]))
        elif k == 1:
            gate(b, S.sys_update_finish, who, comp)
        elif k == 2:
            gate(b, S.sys_update_activate, who)
        elif k == 3:
            gate(b, S.sys_update_begin, other, good.manifest, good.sig)      # EBUSY
        elif k == 4:
            gate(b, S.sys_update_abort, other)
        elif k == 5:
            gate(b, S.sys_update_rollback, other)
        else:
            gate(b, S.sys_update_keyrec, who, b"UCKEYREC 1\nend\n", b"UCSIG 1\nend\n")
        assert set_a_digest(b) == before

    res = gate(b, S.sys_update_begin, owner, good.manifest, good.sig)
    assert res and res[0], res
    for comp in res[1]["need"]:
        data, off = blobs[comp], 0
        while off < len(data):
            if rnd.random() < 0.3:
                noise()
            n = gate(b, S.sys_update_write, owner, comp, off, data[off:off + 65536])
            if n is None:                    # el ruido del propio dueño puede haber fallado
                pytest.fail("una escritura legítima falló tras el ruido (offset %d)" % off)
            off = n
        while True:
            if rnd.random() < 0.3:
                noise()
            st = gate(b, S.sys_update_finish, owner, comp)
            if st and st["done"]:
                break
        assert st["ok"], st
    assert hostile > 10
    act = gate(b, S.sys_update_activate, owner)
    assert isinstance(act, dict) and act["version"] == "2.0.1", act
    assert set_a_digest(b) == before
    info = b.boot()
    assert info["version"] == "2.0.1" and info["trial"]
    b.close()
