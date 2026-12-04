"""Prioridades (nice): reparto proporcional de CPU y reglas."""
from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_sec import boot

PROG = b'''
include("/lib/jobs.py")


def ticks(pid):
    for l in read_file("/proc/%d/status" % pid).decode().splitlines():
        if l.startswith("CpuTicks:"):
            return int(l.split()[1])


def main(argv):
    a = spawn("/bin/spin.py", ["spin"])
    b = spawn("/bin/spin.py", ["spin"])
    setpriority(b, 19)
    try:
        setpriority(b, 5)
    except OSError as e:
        print("subir prioridad:", e.args[0])
    try:
        setpriority(1, 19)
    except OSError as e:
        print("ajeno:", e.args[0])
    sleep_ms(3000)
    ta, tb = ticks(a), ticks(b)
    print("NICE", getpriority(b), "ratio", ta * 10 // max(tb, 1), "ticks", ta, tb)
    kill(a, SIGKILL)
    kill(b, SIGKILL)
    waitpid(a)
    waitpid(b)
'''


def test_nice_reparte_la_cpu_y_solo_baja_la_prioridad():
    img = _image()
    add_files(img, {"/bin/prio.py": PROG})
    out = boot(img, ["prio", "nice -n 7 nice", "nice -n 3 nice -n 1 nice", "halt"], timeout=120)
    line = [l for l in out.splitlines() if l.startswith("NICE")][0]
    nice, ratio = int(line.split()[1]), int(line.split()[3])
    assert nice == 19
    assert 35 <= ratio <= 70, line          # quantum 5 frente a 1: ~5 veces más CPU
    assert "subir prioridad: 1" in out and "ajeno: 3" in out
    after = out.split("# nice -n 7 nice", 1)[1].split("prueba@pyos:", 1)[0]
    assert after.strip() == "7"
    after = out.split("# nice -n 3 nice -n 1 nice", 1)[1].split("prueba@pyos:", 1)[0]
    assert after.strip() == "3"             # el hijo no puede volver a subirla


def test_ps_l_muestra_grupo_sesion_y_prioridad():
    img = _image()
    out = boot(img, ["nice -n 4 ps -l", "ps", "ps -x", "halt"], timeout=60)
    long = out.split("# nice -n 4 ps -l", 1)[1].split("prueba@pyos:", 1)[0]
    assert "PGID  SID NI CMD" in long
    row = [l for l in long.splitlines() if l.rstrip().endswith("ps -l")][0].split()
    assert row[-3] == "4"                       # el propio ps, con nice 4
    assert row[-5] == row[0]                    # encabeza su grupo (lo lanzó la shell)
    short = out.split("# ps\n", 1)[1].split("prueba@pyos:", 1)[0]
    assert "PGID" not in short and "WCHAN" in short and "CMD" in short
    assert "uso: ps [-l]" in out
