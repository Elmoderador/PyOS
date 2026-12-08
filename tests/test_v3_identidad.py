"""PyOS 3.0, kernel (C1/C2) sin arrancar el sistema: extensión de dueño en el inodo y lo que
hace una 2.x con ella, permisos del VFS (carpetas privadas, /tmp pegajoso, fs.admin), auditoría,
consola por sesión, credenciales selladas de los canales y PBKDF2 por pasos."""
import hashlib
import os
import time

import pytest

from pyos.hal.emulated import FileDisk as DiskController
from pyos.kernel import caps as C
from pyos.kernel import syscalls as S
from pyos.kernel.audit import RING, Audit
from pyos.kernel.crypto.jobs import pbkdf2_steps
from pyos.kernel.errors import KError, EACCES, EPERM
from pyos.kernel.fs.buffercache import BufferCache
from pyos.kernel.fs.pyfs import BLOCK, INODE_SIZE, T_DIR, T_FILE, Inode, PyFS
from pyos.kernel.fs.vfs import O_CREAT, O_RDONLY, O_RDWR, O_TRUNC, O_WRONLY, VFS
from pyos.kernel.ipc.channels import ChannelRegistry

NBLOCKS = 512


class Cred(object):
    def __init__(self, uid, caps=(), pid=100, sid=100):
        self.uid, self.caps, self.pid, self.sid = uid, frozenset(caps), pid, sid
        self.pgid = sid
        self.pending_signals = []


@pytest.fixture
def fs(tmp_path):
    p = tmp_path / "fs.img"
    p.write_bytes(bytes(NBLOCKS * BLOCK))
    d = DiskController(str(p))
    PyFS.format(BufferCache(d, 0, BLOCK, NBLOCKS), time.time, inode_count=128)
    f = PyFS(BufferCache(d, 0, BLOCK, NBLOCKS), time.time)
    yield f
    f.unmount()
    d.close()


def vfs_with(fs):
    v = VFS()
    v.mount("/", fs)
    v.denied = []
    v.on_deny = lambda cred, what: v.denied.append((cred.uid, what))
    return v


def test_extension_de_dueno_y_lo_que_hace_una_2x():
    i = Inode(T_FILE, 1, 0, 0.0, 0.0, uid=1000, perm=0o600)
    raw = i.pack()
    assert len(raw) <= INODE_SIZE
    j = Inode.unpack(raw.ljust(INODE_SIZE, b"\0"))
    assert (j.uid, j.perm) == (1000, 0o600) and j.owner() == (1000, 0o600, False)
    # un kernel 2.x reescribe el inodo con su formato: los bytes 80.. quedan a cero
    zeroed = raw[:80].ljust(INODE_SIZE, b"\0")
    k = Inode.unpack(zeroed)
    assert k.owner() == (0, 0o644, True)                       # heredado: nunca abierto a todos
    d = Inode.unpack(Inode(T_DIR, 2, 0, 0.0, 0.0).pack().ljust(INODE_SIZE, b"\0"))
    assert d.owner() == (0, 0o755, True)


def test_carpeta_privada_tmp_pegajoso_y_fs_admin(fs):
    v = vfs_with(fs)
    ana, luis = Cred(1000), Cred(1001)
    admin = Cred(1001, [C.FS_ADMIN])
    v.mkdir("/home", perm=0o755)
    with pytest.raises(KError):
        v.mkdir("/home/ana", cred=ana, perm=0o700)               # /home es de uid 0
    v.mkdir("/home/ana", cred=admin, perm=0o700)
    v.chown("/home/ana", 1000, cred=admin)
    v.open("/home/ana/x", O_WRONLY | O_CREAT, cred=ana).write(b"secreto")
    v.mkdir("/tmp", perm=0o1777)
    with pytest.raises(KError) as e:
        v.open("/home/ana/x", O_RDONLY, cred=luis)
    assert e.value.errno == EACCES
    with pytest.raises(KError):
        v.readdir("/home/ana", cred=luis)
    with pytest.raises(KError):
        v.stat("/home/ana/x", cred=luis)                       # ni siquiera atravesar
    with pytest.raises(KError):
        v.open("/home/luis.txt", O_WRONLY | O_CREAT, cred=luis)  # /home es 755 de uid 0
    assert v.open("/home/ana/x", O_RDONLY, cred=admin).read(10) == b"secreto"
    # /tmp: todos crean; solo el dueño borra o renombra lo suyo
    v.open("/tmp/de-ana", O_WRONLY | O_CREAT, cred=ana).write(b"1")
    v.open("/tmp/de-luis", O_WRONLY | O_CREAT, cred=luis).write(b"2")
    for op in (lambda: v.unlink("/tmp/de-ana", cred=luis),
               lambda: v.rename("/tmp/de-ana", "/tmp/mio", cred=luis)):
        with pytest.raises(KError):
            op()
    v.unlink("/tmp/de-luis", cred=luis)
    # chmod: solo el dueño; chown lo hace la syscall con fs.admin
    with pytest.raises(KError):
        v.chmod("/home/ana/x", 0o666, cred=luis)
    v.chmod("/home/ana/x", 0o640, cred=ana)
    assert v.stat("/home/ana/x", cred=ana)["perm"] == 0o640
    v.chown("/home/ana", 1001, cred=admin)
    assert v.stat("/home/ana", cred=admin)["uid"] == 1001 and v.stat("/home/ana", cred=admin)["perm"] == 0o700
    assert len(v.denied) >= 7 and {uid for uid, _ in v.denied} == {1000, 1001}


def test_lo_heredado_se_lee_y_no_se_escribe(fs):
    v = vfs_with(fs)
    v.mkdir("/etc")
    v.open("/etc/motd", O_WRONLY | O_CREAT).write(b"hola")       # sin cred: heredado
    st = v.stat("/etc/motd")
    assert st["legacy"] and st["uid"] == 0 and st["perm"] == 0o644
    ana = Cred(1000)
    assert v.open("/etc/motd", O_RDONLY, cred=ana).read(10) == b"hola"
    for flags in (O_WRONLY, O_RDWR):
        with pytest.raises(KError):
            v.open("/etc/motd", flags, cred=ana)
    with pytest.raises(KError):
        v.open("/etc/nuevo", O_WRONLY | O_CREAT, cred=ana)
    root = Cred(0)
    v.open("/etc/motd", O_WRONLY, cred=root).write(b"x")           # uid 0 es su dueño


def test_capacidades_de_usuario_y_elevables():
    assert C.USER_DEFAULT == frozenset([C.POWER, C.LX, C.IPC_ANY])
    assert C.UPDATE_COMMIT not in C.ELEVATABLE and C.SYSTEM_WRITE not in C.ELEVATABLE
    assert C.AUTH not in C.ELEVATABLE
    assert C.ELEVATABLE <= C.ALL and "auth" in C.RESERVED_CHANNELS
    assert not C.has(C.USER_DEFAULT, "ipc.register:auth")
    nums = {e[0]: n for n, e in S.build_table().items()}
    for name, num in (("getuid", 114), ("cred_info", 115), ("tty_claim", 116), ("secure_begin", 117),
                      ("secure_end", 118), ("chmod", 119), ("chown", 120), ("audit_read", 121),
                      ("audit_log", 122)):
        assert nums[name] == num and S._SINCE[num] == 3
    req = S.required_caps()
    assert req[116] == req[117] == req[118] == req[122] == C.AUTH and req[120] == C.FS_ADMIN
    assert S.ABI_VERSION >= 3            # 4.0.0: ABI 4 añade 128+; las de la 3.0 siguen en 3


def test_auditoria_acotada_y_por_usuario():
    t = [0.0]
    a = Audit(lambda: t[0])
    ana, luis = Cred(1000), Cred(1001)
    for i in range(RING + 50):
        a.record("denegado", ana if i % 2 else luis, "x" * 500)
    assert len(a.events) == RING and all(len(e["detail"]) == 200 for e in a.events)
    mine = a.read(1000, limit=512)
    assert mine and all(e["uid"] == 1000 for e in mine)
    assert len(a.read(0, all_users=True, limit=512)) == RING
    last = a.events[-1]["seq"]
    a.record("cosa-rara", ana, "y")
    assert a.events[-1]["kind"] == "sistema" and a.read(1000, since=last)[0]["detail"] == "y"


class FakeTTY(object):
    pass


def test_consola_por_sesion_y_peticion_de_confianza():
    from pyos.kernel.drivers.tty import TTY

    class K(object):
        procs = {}
        current = None
    k = K()
    t = TTY.__new__(TTY)
    t.k = k
    from collections import deque
    t.line, t.cooked, t.raw_owner, t.raw_isig, t.rawbuf, t.esc = bytearray(), deque(), None, True, bytearray(), 0
    t.sid, t.secure_pid, t._saved = 0, None, None

    class WQ(object):
        def wake_all(self):
            pass
    t.wq = WQ()
    a, b = Cred(1000, sid=10, pid=10), Cred(1001, sid=20, pid=20)
    authd = Cred(0, [C.AUTH], pid=4, sid=1)
    assert t.may_read(a) and t.may_read(b)                     # arranque: de nadie
    t.sid = 10
    assert t.may_read(a) and not t.may_read(b)
    t.cooked.append(b"pendiente\n")
    t.secure_begin(authd.pid)
    assert t.may_read(authd) and not t.may_read(a)
    assert t.raw_owner == 4 and not t.cooked and t.raw_isig is False
    with pytest.raises(KError):
        t.secure_begin(99)
    k.procs = {4: authd}
    assert t.secure_end(4) and list(t.cooked) == [b"pendiente\n"] and t.raw_owner is None


def test_credenciales_selladas_en_los_canales():
    class W(object):
        def wake_all(self):
            pass

    class Waker(object):
        pass
    reg = ChannelRegistry(Waker())
    lst = reg.listen("auth", 4)
    lst.cred = S._seal(Cred(0, [C.AUTH], pid=4))
    ana = Cred(1000, C.USER_DEFAULT, pid=50, sid=50)
    ep = reg.connect("auth", 50, S._seal(ana))
    server = lst.backlog[0]
    assert server.peer_cred == {"pid": 50, "uid": 1000, "sid": 50, "caps": sorted(C.USER_DEFAULT)}
    assert ep.peer_cred["uid"] == 0 and "auth" in ep.peer_cred["caps"]
    ana.uid, ana.caps = 0, C.ALL                                  # cambiar después no cuenta
    assert server.peer_cred["uid"] == 1000


def test_may_touch_y_negacion_auditada():
    ana, luis = Cred(1000), Cred(1001)
    assert S._may_touch(ana, Cred(1000, pid=7)) and not S._may_touch(ana, luis)
    assert S._may_touch(Cred(1000, [C.PROC_ADMIN]), luis)

    class K(object):
        audit = Audit(lambda: 0.0)
    with pytest.raises(KError) as e:
        S._deny(K, ana, "probando")
    assert e.value.errno == EPERM and K.audit.events[-1]["detail"] == "probando"


def test_pbkdf2_por_pasos_igual_que_hashlib():
    for it in (1000, 1201, 30000):
        pw, salt = os.urandom(11), os.urandom(16)
        out = []
        steps = sum(1 for _ in pbkdf2_steps(pw, salt, it, out))
        assert out[0] == hashlib.pbkdf2_hmac("sha256", pw, salt, it, 32)
        assert steps >= (it - 1) // 200


def test_lo_que_crea_un_elevado_en_carpetas_del_sistema_sigue_siendo_del_sistema(fs):
    """Hallazgo (grabación HTTPS, vídeos): `elevar cp raiz.der /etc/pyos/roots/` dejaba la raíz
    TLS como propiedad de ana, y un programa suyo SIN permisos podía cambiarla para todos."""
    v = vfs_with(fs)
    ana, elevada = Cred(1000), Cred(1000, [C.FS_ADMIN])      # lo elevado conserva el uid (D20)
    v.mkdir("/etc", perm=0o755)
    v.mkdir("/tmp", perm=0o1777)
    v.mkdir("/home", perm=0o755)
    v.mkdir("/home/ana", cred=elevada, perm=0o700)
    v.chown("/home/ana", 1000, cred=elevada)
    v.mkdir("/etc/roots", cred=elevada)
    v.open("/etc/roots/demo.der", O_WRONLY | O_CREAT, cred=elevada).write(b"raiz")
    assert v.stat("/etc/roots")["uid"] == 0 and v.stat("/etc/roots/demo.der")["uid"] == 0
    with pytest.raises(KError):                                # y ana, sin elevar, ya no puede
        v.open("/etc/roots/demo.der", O_WRONLY | O_TRUNC, cred=ana)
    with pytest.raises(KError):
        v.open("/etc/roots/otra.der", O_WRONLY | O_CREAT, cred=ana)
    v.open("/home/ana/nota", O_WRONLY | O_CREAT, cred=elevada).write(b"x")
    assert v.stat("/home/ana/nota")["uid"] == 1000             # en su casa, suyo
    v.open("/tmp/f", O_WRONLY | O_CREAT, cred=elevada).write(b"x")
    assert v.stat("/tmp/f")["uid"] == 1000                     # pegajoso: suyo, para poder borrarlo
    v.open("/etc/sin-elevar", O_WRONLY | O_CREAT, cred=Cred(0)).write(b"x")
    assert v.stat("/etc/sin-elevar")["uid"] == 0
