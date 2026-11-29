"""Banco de pruebas de UC sin arrancar la máquina: el UpdateManager del kernel sobre una imagen
real (FileDisk) y una ESP de verdad, y el bootloader (plan + check_set) para ver qué arrancaría.
Las claves son desechables y solo viven en memoria (decisión E5)."""
import os
import shutil
import tempfile
import time

from pyos.boot import bootloader, stage1
from pyos.hal.emulated import FileDisk
from pyos.kernel.update import bootfmt, trust
from pyos.kernel.update.manager import UpdateManager
from pyos.tools import mkimage, release

T0 = "2026-01-01T00:00:00Z"
# Las pruebas del Update Center parten SIEMPRE de una imagen "2.0.0" y actualizan a "2.0.1",
# "2.0.2"...: son datos de prueba, no la versión que se publica (pyos/kernel/version.py).
BASE = "2.0.0"


class Proc(object):
    def __init__(self, pid):
        self.pid = pid


class FakeMachine(object):
    def __init__(self, esp):
        self.esp = esp


class FakeKernel(object):
    def __init__(self, esp):
        self.m = FakeMachine(esp)
        self.procs = {}
        self.logs = []
        self.halt = None

    def log(self, msg, level="info"):
        self.logs.append((level, msg))

    def request_halt(self, cmd):
        self.halt = cmd


class Anchors(object):
    def __init__(self, keys):
        self.ROOT = (keys.root[0], keys.root[2].hex())
        self.RECOVERY = (keys.recovery[0], keys.recovery[2].hex())
        self.BUILD = "pruebas"


_BASE = {}


def base_image(keys=None):
    """Imagen 2.0.0 con claves de prueba (una por proceso de pruebas, se copia en cada uso)."""
    if keys is None and "img" in _BASE:
        return _BASE["keys"], _BASE["img"]
    k = keys or mkimage.BuildKeys.ephemeral(build="pruebas")
    d = tempfile.mkdtemp(prefix="uc-base-")
    img = os.path.join(d, "base.img")
    mkimage.build(img, size_mb=4, keys=k, cmdline=mkimage.DEFAULT_CMDLINE + " uc.stable=1",
                  release=mkimage.Release(k, version=BASE, released=T0))
    if keys is None:
        _BASE.update(keys=k, img=img)
    return k, img


def clone(img, dst_dir):
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, "pyos.img")
    shutil.copy(img, dst)
    shutil.copytree(mkimage.esp_dir(img), mkimage.esp_dir(dst))
    return dst


def keyring_for(keys, disk):
    root = (keys.root[0], keys.root[2])
    rec = (keys.recovery[0], keys.recovery[2])
    chain, _ = bootfmt.read_keystore(disk)
    return trust.replay(chain, root, rec)[0]


def boot_dict(keys, disk, esp, previous=False):
    """Lo que el bootloader pasaría al kernel (y escribe lo mismo que él en el registro)."""
    cands, st, _, trial = stage1.candidates(esp, lambda s: None)
    if not cands:
        return None
    bl = {"copy": cands[0][0], "trial": cands[0][0] == trial}
    rec, _ = bootfmt.read_record(disk)
    order, new = bootloader.plan(rec, previous)
    if new is not None:
        rec = bootfmt.write_record(disk, new)
    kr = keyring_for(keys, disk)
    for i in order:
        try:
            m, mb, sig, kernel, nb = bootloader.check_set(disk, rec, i, kr)
        except bootloader.BootError:
            bad = rec.copy()
            bad.sets[i].state = bootfmt.STATE_BAD
            if bad.active == i and bad.sets[1 - i].state == bootfmt.STATE_GOOD:
                bad.active = 1 - i
            rec = bootfmt.write_record(disk, bad)
            continue
        if rec.active != i:
            fix = rec.copy()
            fix.active = i
            rec = bootfmt.write_record(disk, fix)
        return {"set": i, "set_name": bootfmt.SET_NAMES[i],
                "trial": rec.sets[i].state == bootfmt.STATE_TRIAL,
                "version": m["version"], "channel": m["channel"], "manifest": mb, "sig": sig,
                "boot_abi": bootfmt.BOOT_ABI,
                "bootloader": bl, "bootloader_zip": cands[0][1]}
    return None


class Bench(object):
    """Una máquina "apagada" sobre la que se ejecutan arranques del bootloader y llamadas
    update_* del kernel."""

    def __init__(self, tmp, keys=None, img=None):
        if img is None:
            keys, img = base_image(keys)
        self.keys = keys
        self.img = clone(img, str(tmp))
        self.esp = stage1.EspDir(mkimage.esp_dir(self.img))
        self.disk = FileDisk(self.img)
        self.clock = [0.0]
        self.boot()

    def boot(self, previous=False):
        self.boot_info = boot_dict(self.keys, self.disk, self.esp, previous)
        self.k = FakeKernel(self.esp)
        self.k.procs = {1: Proc(1), 10: Proc(10), 11: Proc(11)}
        self.um = UpdateManager(self.k, self.disk, self.boot_info, Anchors(self.keys),
                                lambda: self.clock[0], time.time)
        return self.boot_info

    def close(self):
        self.disk.close()

    def release(self, version="2.0.1", released="2026-02-01T00:00:00Z", **kw):
        kw.setdefault("min_from", "2.0.0")
        kw.setdefault("change", "P")
        return mkimage.Release(self.keys, version=version, released=released, **kw)

    def install(self, rel, p=None, activate=True, skip=()):
        """Hace lo que uc-lite: begin, write por trozos, finish, activate."""
        p = p or Proc(10)
        ok, res = self.um.begin(p, rel.manifest, rel.sig)
        if not ok:
            return False, res
        blobs = {"kernel": rel.kernel, "system": rel.system, "bootloader": rel.bootloader}
        for comp in res["need"]:
            if comp in skip:
                continue
            data = blobs[comp]
            off = 0
            while off < len(data):
                off = self.um.write(p, comp, off, data[off:off + 65536])
            while True:
                st = self.um.finish(p, comp)
                if st["done"]:
                    break
            if not st["ok"]:
                return False, st["error"]
        if activate:
            return True, self.um.activate(p)
        return True, res

    def ucb(self, rel, keyrecs=None):
        return release.make_ucb(rel, self.keys.chain if keyrecs is None else keyrecs)
