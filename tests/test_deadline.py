"""El plazo de una syscall reiniciable (sleep, poll, ping) no se hereda: ni desde una
syscall anidada que no puede bloquear (código de usuario llamado por el host), ni desde una
syscall anterior que ya terminó. En la 1.0.2, sleep_ms(1000) tras un sleep anidado de 3 s
dormía 3 s."""
from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_sec import boot

PROG = b'''
def key(x):
    try:
        sleep_ms(3000)
    except OSError as e:
        print("anidada:", e.args[0])
    return x


def short(x):
    try:
        sleep_ms(50)
    except OSError:
        pass
    return x


def main(argv):
    print(sorted([2, 1], key=key))
    t = uptime_ms()
    sleep_ms(1000)
    print("dormido1:", (uptime_ms() - t) // 100)
    sorted([2, 1], key=short)
    t = uptime_ms()
    sleep_ms(1500)
    print("dormido2:", (uptime_ms() - t) // 100)
'''


def test_el_plazo_no_se_hereda_de_una_syscall_anidada():
    img = _image()
    add_files(img, {"/bin/nest.py": PROG})
    out = boot(img, ["nest", "halt"], timeout=120)
    assert "anidada: 11" in out and "[1, 2]" in out           # anidada: EAGAIN, no bloquea
    d1 = int(out.split("dormido1:", 1)[1].split()[0])
    d2 = int(out.split("dormido2:", 1)[1].split()[0])
    assert 10 <= d1 < 28, out                                    # ~1 s (con holgura por carga), no 3 s
    assert d2 >= 15, out                                         # ~1,5 s, no 50 ms
    assert "Traceback" not in out
