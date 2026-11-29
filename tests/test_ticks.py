"""Una syscall larga del kernel (compilar mucho código) cuenta entera: para uptime y para la
CPU del proceso. Antes el temporizador recuperaba como mucho 50 ticks (0,5 s) por interrupción;
el resto se perdía, y el límite de CPU (setrlimit 'cpu') se podía esquivar con syscalls largas
(en la 1.0.2, 3,2 s compilando se cobraban como 0 s de CPU).

Además, lo que se compila de una vez tiene tope (compilar no se puede expropiar)."""
from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_sec import boot

PROG = r'''
def main(argv):
    srcs = []
    for k in range(4):
        parts = []
        for i in range(3800):
            parts.append("def f%d_%d(a, b=2):\n    return [a * b + i for i in range(a)]\n" % (k, i))
        srcs.append("".join(parts))
    ms0, us0 = uptime_ms(), uptime_us()
    for src in srcs:
        pycompile(src, "<grande>")
    ms1, us1 = uptime_ms(), uptime_us()
    sleep_ms(30)                                 # el temporizador cobra los ticks al sondearse
    print("REAL_MS", (us1 - us0) // 1000, "TICK_MS", ms1 - ms0, "CPU_S", getrlimit("cpu")[1])
    big = "x = 1\n" * 50000
    try:
        pycompile(big, "<enorme>")
    except OSError as e:
        print("ENORME", e.args[0])
    write_file("/tmp/enorme.py", ("def main(argv):\n    print('no debo ejecutarme')\n" + big).encode())
'''.encode()


def test_una_syscall_larga_cuenta_entera_y_compilar_tiene_tope():
    img = _image()
    add_files(img, {"/bin/larga.py": PROG})
    out = boot(img, ["larga", "/tmp/enorme.py", "halt"], timeout=300)
    line = out.split("REAL_MS", 1)[1].split("\n", 1)[0].split()
    real, tick, cpu = int(line[0]), int(line[2]), int(line[4])
    assert real > 600, out                       # de verdad es larga (más de 50 ticks)
    assert abs(real - tick) <= 50, (real, tick)  # uptime_ms no se queda atrás
    assert cpu * 1000 >= real - 1000, (cpu, real)   # la compilación se cargó al proceso
    assert "ENORME 27" in out                    # EFBIG: más de 256 KiB de una vez
    after = out.split("# /tmp/enorme.py", 1)[1].split("#", 1)[0]
    assert "no debo ejecutarme" not in after and "File too large" in after, after
