"""PyOS 3.0: grupos. Cada cuenta tiene su grupo propio (gid = uid) y puede estar en grupos de
/etc/pyos/groups; el VFS aplica los bits de grupo como Unix. Antes los bits de grupo se
guardaban pero no se usaban."""
import os
import tempfile
import time

import pytest

from pyos.__main__ import run_machine
from pyos.hal.emulated import Expect, FileDisk as DiskController, ScriptConsole
from pyos.kernel import caps as C
from pyos.kernel.errors import KError
from pyos.kernel.fs.buffercache import BufferCache
from pyos.kernel.fs.pyfs import BLOCK, PyFS
from tests.sysfuzz import castellano
from pyos.kernel.fs.vfs import O_CREAT, O_RDONLY, O_WRONLY, VFS, allowed
from pyos.tools import mkimage

NBLOCKS = 512


class Cred(object):
    def __init__(self, uid, groups=(), caps=(), gid=None):
        self.uid, self.caps = uid, frozenset(caps)
        self.gid = uid if gid is None else gid
        self.groups = tuple(groups)
        self.pid = self.sid = self.pgid = 100


@pytest.fixture
def v(tmp_path):
    p = tmp_path / "fs.img"
    p.write_bytes(bytes(NBLOCKS * BLOCK))
    d = DiskController(str(p))
    PyFS.format(BufferCache(d, 0, BLOCK, NBLOCKS), time.time, inode_count=128)
    fs = PyFS(BufferCache(d, 0, BLOCK, NBLOCKS), time.time)
    vfs = VFS()
    vfs.mount("/", fs)
    vfs.on_deny = lambda cred, what: None
    yield vfs
    fs.unmount()
    d.close()


def test_bits_de_grupo_como_unix():
    meta = ("file", 1000, 0o640, 5000)
    assert allowed(Cred(1000), meta, 4) and allowed(Cred(1000), meta, 2)
    assert allowed(Cred(1001, groups=[5000]), meta, 4)          # del grupo: lee
    assert not allowed(Cred(1001, groups=[5000]), meta, 2)      # pero no escribe
    assert not allowed(Cred(1002), meta, 4)                     # los demás: nada
    # el dueño usa SUS bits aunque los del grupo den más
    assert not allowed(Cred(1000, groups=[5000]), ("file", 1000, 0o070, 5000), 4)
    # sin gid en la metadata (2.x): como antes, dueño y demás
    assert allowed(Cred(1001, groups=[0]), ("file", 0, 0o644), 4)


def test_ficheros_nuevos_con_el_grupo_propio_y_chgrp(v):
    ana, luis = Cred(1000, groups=[5000]), Cred(1001, groups=[5000])
    admin = Cred(1000, groups=[5000], caps=[C.FS_ADMIN])
    v.mkdir("/tmp", perm=0o1777)
    v.mkdir("/tmp/p", cred=ana, perm=0o770)
    assert v.stat("/tmp/p")["gid"] == 1000                     # grupo propio de ana
    with pytest.raises(KError):
        v.open("/tmp/p/x", O_WRONLY | O_CREAT, cred=luis)       # 770 de ana:ana
    v.chgrp("/tmp/p", 5000, cred=ana)                          # a un grupo suyo: sí
    v.open("/tmp/p/x", O_WRONLY | O_CREAT, cred=luis).write(b"hola")
    assert v.stat("/tmp/p/x")["gid"] == 1001                   # el fichero de luis, de su grupo
    with pytest.raises(KError):
        v.chgrp("/tmp/p", 7000, cred=ana)                      # a un grupo que no es suyo: no
    with pytest.raises(KError):
        v.chgrp("/tmp/p/x", 5000, cred=ana)                    # un fichero que no es suyo: no
    v.chgrp("/tmp/p/x", 7000, cred=admin)                      # con fs.admin, a cualquiera
    assert v.stat("/tmp/p/x")["gid"] == 7000


GRUPO = b'''
def main(argv):
    r = syscall(SYS_SPAWN, "/bin/true.py", ["/bin/true.py"], None, None, None, None, None, False, [5000])
    print("RESULTADO", r)
'''


def test_un_programa_no_se_da_grupos_que_no_tiene():
    from tests.sysfuzz import add_files, castellano
    img = os.path.join(tempfile.mkdtemp(), "p.img")
    mkimage.build(img, size_mb=8)
    add_files(img, {"/tmp/grupo.py": GRUPO})
    con = ScriptConsole(["/tmp/grupo", "halt"], timeout=60, prompt=b"prueba@pyos:/root# ")
    run_machine(img, 16 << 20, lambda: con, max_reboots=1)
    assert "spawn con grupos que no tiene: 5000" in con.transcript


def test_grupo_compartido_entre_dos_cuentas():
    img = os.path.join(tempfile.mkdtemp(), "p.img")
    mkimage.build(img, size_mb=8, account=False)
    castellano(img)                                   # 5.0.0: textos en castellano
    ANA, LUIS = b"ana@pyos:/home/ana# ", b"luis@pyos:/home/luis# "

    def login(name, pw):
        return [Expect("Usuario: ", name + "\r"), Expect("Contrase", pw + "\r")]
    admin = lambda: Expect("Contraseña de ana", "claveuno1234\r")      # noqa: E731
    steps = [Expect("Nombre (min", "ana\r"), Expect("Contrase", "claveuno1234\r"), Expect("Repite", "claveuno1234\r"),
             "usuarios crear luis", Expect("nueva", "clavedos1234\r"), Expect("Rep", "clavedos1234\r"), admin(),
             "usuarios grupo crear proyecto", admin(),
             "usuarios grupo añadir proyecto luis", admin(),
             "usuarios grupo añadir proyecto ana", admin(), "exit"]
    steps += login("ana", "claveuno1234") + [
             "mkdir /tmp/p", "chgrp proyecto /tmp/p", "chmod 770 /tmp/p",
             "echo plan secreto > /tmp/p/plan.txt", "chgrp proyecto /tmp/p/plan.txt",
             "chmod 640 /tmp/p/plan.txt", "ls -l /tmp/p", "usuarios grupos", "exit"]
    steps += login("luis", "clavedos1234") + ["usuarios yo", "cat /tmp/p/plan.txt", "echo intento > /tmp/p/plan.txt",
                                        "exit"]
    steps += login("ana", "claveuno1234") + ["usuarios grupo sacar proyecto luis", admin(), "exit"]
    steps += login("luis", "clavedos1234") + ["cat /tmp/p/plan.txt", "halt"]
    con = ScriptConsole(steps, timeout=120, prompt=b"@pyos:")
    run_machine(img, 16 << 20, lambda: con, max_reboots=1)
    out = con.transcript
    luis1, rest = out.split("luis@pyos:/home/luis# usuarios yo", 1)[1].split("Usuario: ", 1)
    assert "grupos: 5000" in luis1
    assert "plan secreto" in luis1                              # del grupo: lee
    assert "Permission denied" in luis1.split("echo intento", 1)[1]   # 640: no escribe
    last = out.rsplit("cat /tmp/p/plan.txt", 1)[1]
    assert "Permission denied" in last and "plan secreto" not in last  # fuera del grupo: nada
    assert "grupo proyecto: entra luis" in out and "grupo proyecto: sale luis" in out
