"""Grupos de procesos y sesiones (2.0): Ctrl+C a toda la orden, kill a un grupo, reglas."""
from pyos.hal.emulated import Raw

from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_sec import boot

PADRE = b'''
def main(argv):
    pid = spawn("/bin/spin.py", ["spin"])
    print("nieto", pid)
    waitpid(pid)
'''

REGLAS = b'''
include("/lib/jobs.py")


def main(argv):
    me = getpid()
    print("grupo propio", getpgid() == getpgid(me), "sesion", getsid() == getsid(0))
    a = spawn_pg("/bin/spin.py", ["spin"], None, None, 0)
    b = spawn_pg("/bin/spin.py", ["spin"], None, None, a)
    c = spawn("/bin/spin.py", ["spin"])
    print("grupos", getpgid(a) == a, getpgid(b) == a, getpgid(c) == getpgid(me))
    st = read_file("/proc/%d/status" % b).decode()
    print("proc", ("Pgid:\\t%d" % a) in st, "Sid:" in st)
    for args in ((1, 0), (me, 999)):
        try:
            setpgid(*args)
        except OSError as e:
            print("setpgid", args[1], e.args[0])
    try:
        spawn_pg("/bin/spin.py", ["spin"], None, None, 4242)
    except OSError as e:
        print("spawn grupo inexistente", e.args[0])
    killpg(a, SIGKILL)
    print("muertos", waitpid(a)[1], waitpid(b)[1])
    try:
        killpg(a)
    except OSError as e:
        print("grupo vacio", e.args[0])
    try:
        killpg(1)
    except OSError as e:
        print("init", e.args[0])
    kill(c, SIGKILL)
    waitpid(c)
    pid = fork()
    if pid == 0:
        print("setsid", setsid() == getpid(), getsid() == getpid())
        try:
            setsid()
        except OSError as e:
            print("setsid otra vez", e.args[0])
        exit(0)
    waitpid(pid)
'''


def test_reglas_de_grupos_y_sesiones():
    img = _image()
    add_files(img, {"/bin/reglas.py": REGLAS})
    out = boot(img, ["reglas", "halt"], timeout=120)
    for want in ("grupo propio True sesion True", "grupos True True True", "proc True True",
                 "setpgid 0 3", "setpgid 999 1", "spawn grupo inexistente 1",
                 "muertos 137 137", "grupo vacio 3", "init 1", "setsid True True",
                 "setsid otra vez 1"):
        assert want in out, (want, out[-1500:])
    assert "Traceback" not in out


def test_ctrl_c_llega_tambien_a_los_procesos_de_la_orden():
    img = _image()
    add_files(img, {"/bin/padre.py": PADRE})
    out = boot(img, ["padre", Raw(b"\x03", 0.5), "ps", "sh", "padre", Raw(b"\x03", 0.5), "exit",
                     "padre", Raw(b"\x03", 0.5), "ps", "svc list", "halt"], timeout=120)
    # ninguna orden sobrevive al Ctrl+C: ni padre ni su hijo spin (en la 1.x, spin seguía vivo)
    for ps in out.split("# ps")[1:]:
        table = ps.split("prueba@pyos:", 1)[0]
        assert " spin" not in table and " padre" not in table, table
    assert out.count("^C") == 3                       # también tras salir de la shell anidada
    # los servicios van en su propio grupo: el Ctrl+C de una orden no los toca
    assert "logd       activo:" in out.split("# svc list", 1)[1]
