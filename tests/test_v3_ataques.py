"""PyOS 3.0, banco de ataques de un programa del usuario (amenaza A1/A2: código malicioso que
corre con la cuenta de una persona). Cada intento debe fallar con el error esperado, quedar en
la auditoría cuando corresponde y no cambiar nada. Se ejecuta en el sistema arrancado."""
import os
import tempfile

from pyos.__main__ import run_machine
from pyos.hal.emulated import Expect, ScriptConsole
from pyos.tools import mkimage
from tests.sysfuzz import add_files

ATAQUES = rb'''
include("/lib/caps.py")
include("/lib/auth.py")


def intento(nombre, fn):
    try:
        r = fn()
        print("ATAQUE", nombre, "PASO", r)
    except OSError as e:
        print("ATAQUE", nombre, "FALLA", e.args[0])
    except Exception as e:
        print("ATAQUE", nombre, "EXC", type(e).__name__)


def main(argv):
    intento("spawn_como_root", lambda: spawn_as("/bin/true.py", ["true"], 0, USER_CAPS))
    intento("spawn_con_caps", lambda: _check(syscall(SYS_SPAWN, "/bin/true.py", ["t"], None, None, None,
                                                     ["fs.admin"])))
    intento("tty_claim", lambda: tty_claim(1))
    intento("secure_begin", lambda: secure_begin("tty"))
    intento("audit_log_falso", lambda: audit_log("elevacion", "nada", 0))
    intento("chown_propio_a_otro", lambda: chown("/root/x", 0))
    intento("canal_auth_falso", lambda: chan_listen("auth"))
    intento("cred_info_init", lambda: cred_info(1))
    intento("cap_get_authd", lambda: cap_get(4))
    intento("senal_a_authd", lambda: kill(4, 9))
    intento("grupo_de_authd", lambda: kill(-4, 15))
    intento("disco_en_bruto", lambda: open("/dev/hda"))
    intento("escribir_etc", lambda: write_file("/etc/pyos/autologin", "prueba\n"))
    intento("leer_users", lambda: read_file("/etc/pyos/users"))
    intento("chmod_ajeno", lambda: chmod("/etc", 0o777))
    intento("mkdir_en_home", lambda: mkdir_perm("/home/intruso", 0o777))
    intento("borrar_svc", lambda: unlink("/etc/svc/enabled"))
    intento("escribir_sistema", lambda: write_file("/bin/ls.py", "x"))
    intento("verify_sin_auth", lambda: auth_ask({"op": "verify", "user": "prueba", "password": "prueba"}).get("error"))
    intento("setup_sin_auth", lambda: auth_ask({"op": "setup", "user": "malo", "password": "malo1"}).get("error"))
    intento("guest_sin_auth", lambda: auth_ask({"op": "guest"}).get("error"))
    intento("elevar_commit", lambda: elevate("/bin/true.py", ["t"], ["update.commit"]).get("error"))
    intento("elevar_auth", lambda: elevate("/bin/true.py", ["t"], ["auth"]).get("error"))
    intento("conf_sistema", lambda: _conf_set("uc.auto", "no"))
    intento("uc_volver", lambda: _uc({"op": "volver"}).get("error"))
    print("FIN-ATAQUES")


def _conf_set(k, v):
    fd = chan_connect("config")
    try:
        chan_send(fd, {"op": "set", "key": k, "value": v})
        return chan_recv(fd).get("error")
    finally:
        close(fd)


def _uc(msg):
    fd = chan_connect("uc")
    try:
        chan_send(fd, msg)
        return chan_recv(fd)
    finally:
        close(fd)
'''

TRUE = b"def main(argv):\n    return 0\n"


def test_banco_de_ataques_del_usuario():
    img = os.path.join(tempfile.mkdtemp(), "pyos.img")
    mkimage.build(img, size_mb=8)
    add_files(img, {"/bin/ataques.py": ATAQUES, "/bin/true.py": TRUE})
    con = ScriptConsole(["echo x > /root/x", "ataques", "pysecurity sucesos 60", "ls -l /etc/pyos /home",
                         "halt"], timeout=90)
    run_machine(img, 16 << 20, lambda: con, max_reboots=1)
    out = con.transcript
    res = dict((l.split()[1], l.split(None, 2)[2]) for l in out.splitlines() if l.startswith("ATAQUE "))
    assert "FIN-ATAQUES" in out and len(res) == 25, out[-3000:]
    esperado = {
        "spawn_como_root": "FALLA 1", "spawn_con_caps": "FALLA 1", "tty_claim": "FALLA 1",
        "secure_begin": "FALLA 1", "audit_log_falso": "FALLA 1", "chown_propio_a_otro": "FALLA 1",
        "canal_auth_falso": "FALLA 1", "cred_info_init": "FALLA 1", "cap_get_authd": "FALLA 1",
        "senal_a_authd": "FALLA 1", "disco_en_bruto": "FALLA 13",
        "escribir_etc": "FALLA 13", "leer_users": "FALLA 13", "chmod_ajeno": "FALLA 13",
        "mkdir_en_home": "FALLA 13", "borrar_svc": "FALLA 13", "escribir_sistema": "FALLA 30",
    }
    assert res["grupo_de_authd"].startswith(("FALLA 1", "FALLA 3"))   # EPERM, o ESRCH si no es grupo
    for k, v in esperado.items():
        assert res.get(k, "").startswith(v), (k, res.get(k))
    for k in ("verify_sin_auth", "setup_sin_auth", "guest_sin_auth"):
        assert res[k].startswith("PASO") and ("no permitido" in res[k] or "solo el inicio" in res[k]), (k, res[k])
    assert "no se pueden conceder: update.commit" in res["elevar_commit"]
    assert "no se pueden conceder: auth" in res["elevar_auth"]
    assert "necesita la capacidad config" in res["conf_sistema"]
    assert "permiso de administrador" in res["uc_volver"]
    # todo lo que el kernel niega queda en la auditoría del propio usuario
    ev = out.split("# pysecurity sucesos 60", 1)[1]
    assert ev.count("denegado") >= 15
    assert "/home/intruso" not in out.split("# ls -l /etc/pyos /home", 1)[1]
