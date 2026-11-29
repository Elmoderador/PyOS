"""Compilación por pasos dentro de PyOS: otros procesos siguen corriendo mientras uno compila,
una señal o la muerte del proceso la cancelan sin dejar nada, exec/spawn de programas grandes
funcionan igual, y lo que se compila a la vez está acotado."""
from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_sec import boot

GEN = r'''
def gen(n, tag):
    parts = []
    for i in range(n):
        parts.append("def f%s_%d(a, b=2):\n    return [a * b + i for i in range(a)]\n" % (tag, i))
    return "".join(parts)


def latency():
    out = {}
    for line in read_file("/proc/latency").decode().splitlines():
        w = line.split()
        if w[0] in ("max_gap_us", "compile_max_step_us"):
            out[w[0]] = int(w[1])
        elif w[0] == "compile_jobs":
            out["jobs"], out["completed"], out["cancelled"], out["inflight"] = \
                int(w[1]), int(w[3]), int(w[5]), int(w[7])
    return out
'''


def _run(prog, steps, timeout=300):
    img = _image()
    add_files(img, {"/bin/prueba.py": (GEN + prog).encode()})
    return boot(img, steps + ["halt"], timeout=timeout)


def _val(out, key):
    return int(out.split(key, 1)[1].split()[0])


def test_otro_proceso_sigue_corriendo_mientras_uno_compila():
    """Lo que mide la compilación por pasos: con el recolector de basura del anfitrión parado
    (sus colecciones completas son otra fuente de pausas, medida aparte)."""
    import gc
    gc.collect()
    gc.disable()
    try:
        out = _run(PROG_LAT, ["prueba"])
    finally:
        gc.enable()
    assert "RESULTADO [6, 7, 8]" in out, out
    compile_us, ticker = _val(out, "COMPILE_US"), _val(out, "TICKER_MAX_US")
    w = out.split("LAT ", 1)[1].split()
    max_gap, max_step, jobs, inflight = int(w[0]), int(w[1]), int(w[2]), int(w[3])
    # compilar dura mucho más que el hueco más largo del sistema (antes: todo de una vez)
    assert compile_us > 5 * max_gap, (compile_us, max_gap)        # antes: hueco = compilar
    assert ticker < compile_us / 4, (ticker, compile_us)
    assert max_step < 30000 and jobs == 0 and inflight == 0, out


PROG_LAT = r'''
def main(argv):
    src = gen(3600, "a")                   # ~220 KiB
    pid = fork()
    if pid == 0:
        mx = 0
        t = uptime_us()
        end = t + 1200000
        while t < end:
            sleep_ms(1)
            n = uptime_us()
            mx = max(mx, n - t)
            t = n
        print("TICKER_MAX_US", mx)
        exit(0)
    sleep_ms(30)
    t0 = uptime_us()
    fn, e = pycompile(src, "<grande>")
    print("COMPILE_US", uptime_us() - t0)
    fn()
    print("RESULTADO", fa_3599(3))
    waitpid(pid)
    lat = latency()
    print("LAT", lat["max_gap_us"], lat["compile_max_step_us"], lat["jobs"], lat["inflight"])
'''


def test_una_senal_cancela_la_compilacion():
    out = _run(r'''
def h(sig):
    print("MANEJADOR", sig)


def main(argv):
    signal(SIGTERM, h)
    me = getpid()
    src = gen(3600, "b")
    pid = fork()
    if pid == 0:
        sleep_ms(60)
        kill(me, SIGTERM)
        exit(0)
    try:
        pycompile(src, "<grande>")
        print("TERMINO")
    except OSError as e:
        print("INTERRUMPIDA", e.args[0])
    waitpid(pid)
    lat = latency()
    print("ESTADO", lat["jobs"], lat["cancelled"], lat["inflight"])
    fn, e = pycompile("x = 41 + 1\n", "<despues>")
    fn()
    print("DESPUES", x)
''', ["prueba"])
    assert "INTERRUMPIDA 4" in out and "MANEJADOR 15" in out, out
    assert "ESTADO 0 1 0" in out and "DESPUES 42" in out, out


def test_matar_al_proceso_libera_su_compilacion():
    out = _run(r'''
def main(argv):
    src = gen(3600, "c")
    pid = fork()
    if pid == 0:
        pycompile(src, "<grande>")
        print("NO DEBERIA TERMINAR")
        exit(0)
    sleep_ms(60)
    kill(pid, SIGKILL)
    waitpid(pid)
    lat = latency()
    print("ESTADO", lat["jobs"], lat["inflight"])
''', ["prueba"])
    assert "ESTADO 0 0" in out and "NO DEBERIA TERMINAR" not in out, out


def test_exec_y_spawn_de_un_programa_grande():
    out = _run(r'''
def main(argv):
    body = gen(3000, "d")
    write_file("/tmp/grande.py", (body + "\ndef main(argv):\n    print('GRANDE', fd_2999(2), argv[1:])\n").encode())
    pid = spawn("/tmp/grande.py", ["/tmp/grande.py", "spawn"])
    waitpid(pid)
    pid = fork()
    if pid == 0:
        exec("/tmp/grande.py", ["/tmp/grande.py", "exec"])
        exit(3)
    waitpid(pid)
''', ["prueba"])
    assert "GRANDE [4, 5] ['spawn']" in out and "GRANDE [4, 5] ['exec']" in out, out


def test_varios_procesos_compilando_a_la_vez():
    out = _run(r'''
def main(argv):
    pids = []
    for k in range(3):
        pid = fork()
        if pid == 0:
            fn, e = pycompile(gen(3400, "e%d" % k), "<p%d>" % k)
            fn()
            print("HIJO", k, "OK")
            exit(0)
        pids.append(pid)
    for pid in pids:
        waitpid(pid)
    lat = latency()
    print("ESTADO", lat["jobs"], lat["inflight"], lat["completed"] >= 3)
''', ["prueba"])
    for k in range(3):
        assert "HIJO %d OK" % k in out, out
    assert "ESTADO 0 0 True" in out, out


def test_compilar_desde_codigo_anidado_avanza_con_eagain():
    out = _run(r'''
def main(argv):
    src = gen(1500, "n")
    tries = [0]

    def key(x):
        while True:
            try:
                pycompile(src, "<anidada>")
                return x
            except OSError as e:
                if e.args[0] != 11:
                    raise
                tries[0] += 1
    print("ORDEN", sorted([2, 1], key=key), tries[0] > 0)
''', ["prueba"])
    assert "ORDEN [1, 2] True" in out, out
