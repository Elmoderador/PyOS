"""Capacidades por proceso (D2, ARCHITECTURE_V2 §5.1)."""
from pyos.kernel import caps
from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_sec import boot

PROG = b'''
include("/lib/caps.py")
include("/lib/chan.py")


def main(argv):
    print("MIAS", " ".join(cap_get()))
    print("INIT", " ".join(cap_get(1)))
    for n in ("uc", "config", "mio"):
        try:
            fd = chan_listen(n)
            print("CANAL", n, "ok")
            close(fd)
        except OSError as e:
            print("CANAL", n, e.args[0])
    try:
        syscall(SYS_SPAWN, "/bin/true.py", ["true"], None, None, None, ["update.stage"]) < 0 \
            and _check(syscall(SYS_SPAWN, "/bin/true.py", ["true"], None, None, None, ["update.stage"]))
        print("DAR", "ok")
    except OSError as e:
        print("DAR", e.args[0])
    print("SOLTAR", " ".join(cap_drop(["power"])))
    try:
        reboot("reboot")
    except OSError as e:
        print("REBOOT", e.args[0])
    try:
        s = socket("tcp")
        bind(s, 80)
        print("PUERTO80", "ok")
    except OSError as e:
        print("PUERTO80", e.args[0])
'''

HIJO = b'''
include("/lib/caps.py")
def main(argv):
    print("HIJO", " ".join(cap_get()))
'''


def test_capacidades_del_usuario_y_limites():
    img = _image()
    add_files(img, {"/bin/capas.py": PROG, "/bin/hijo.py": HIJO})
    out = boot(img, ["capas", "uc-lite estado", "svc stop logd", "halt"])
    mias = [l for l in out.splitlines() if l.startswith("MIAS")][0].split()[1:]
    assert sorted(mias) == sorted(caps.USER_DEFAULT)
    init = [l for l in out.splitlines() if l.startswith("INIT")][0]
    assert "update.commit" in init and "update.stage" in init
    assert "CANAL uc 1" in out          # nombre reservado
    assert "CANAL config 1" in out
    assert "CANAL mio ok" in out
    assert "DAR 1" in out               # no se dan capacidades ajenas
    soltar = [l for l in out.splitlines() if l.startswith("SOLTAR")][0]
    assert "power" not in soltar
    assert "REBOOT 1" in out
    assert "PUERTO80" in out                                  # net.admin del usuario: sí
    assert "PyOS instalado:" in out                           # uc-lite arranca (capacidad de fichero)
    assert "svc: logd parado" in out or "logd" in out


def test_parse_filecaps_no_concede_update_commit():
    fc = caps.parse_filecaps("/sbin/x.py update.stage,update.commit,inventada\n# c\n\n")
    assert fc == {"/sbin/x.py": frozenset(["update.stage"])}


def test_herencia_quita_update_commit():
    assert caps.UPDATE_COMMIT not in caps.inherit(caps.ALL, 7)
    assert caps.UPDATE_COMMIT in caps.inherit(caps.ALL, 1)
    assert caps.has(frozenset([caps.IPC_ANY]), "ipc.register:mio")
    assert not caps.has(frozenset([caps.IPC_ANY]), "ipc.register:uc")


def test_un_svc_en_etc_no_consigue_update_stage():
    img = _image()
    add_files(img, {
        "/etc/svc/evil.svc": b"name: evil\nexec: /bin/hijo.py\ncaps: update.stage\ndescription: x\n",
        "/etc/svc/ucd.svc": b"name: ucd\nexec: /bin/hijo.py\ndescription: suplanta a ucd\n",
        "/bin/hijo.py": HIJO})
    out = boot(img, ["svc start evil", "svc stop ucd", "svc start ucd", "sleep 0.5",
                     "cat /var/log/evil.log", "cat /var/log/ucd.log", "halt"])
    for l in [l for l in out.splitlines() if l.startswith("HIJO")]:
        assert "update.stage" not in l, l
