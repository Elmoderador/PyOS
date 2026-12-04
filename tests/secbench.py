"""Banco de pruebas de seguridad: lanza cada ataque de la auditoría y MIDE lo que pasa.

A diferencia de los tests (que dicen sí o no), esto devuelve el resultado observado y una
cifra, para comparar versiones. Cada ataque corre en su propio proceso con un límite de
tiempo: si no termina, el resultado es "cuelgue".

    python tests/secbench.py <ataque>          # imprime una línea JSON
    python tests/secbench.py --all [salida.json] [límite_s]
"""
import json
import os
import signal
import struct
import subprocess
import sys
import time
from pyos.hal.emulated import elevated  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


class Timeout(Exception):
    pass


def _alarm(secs):
    def h(*a):
        raise Timeout()
    signal.signal(signal.SIGALRM, h)
    signal.alarm(secs)


def _exc(e):
    return "%s: %s" % (type(e).__name__, str(e)[:80])


# ------------------------------------------------------------------------------ red
def a_mss_cero():
    from tests.test_netsec import stack, raw_tcp, OTHER
    from pyos.kernel.net.stack import Socket
    st, clk = stack()
    lst = Socket(st, "tcp")
    st.tcp_listen(lst, 80, 4)
    st.input(raw_tcp(4000, 80, 1000, 0, 0x02, opts=b"\x02\x04\x00\x00"))
    for _ in range(3):
        st.tick()
    iss = st.tcp_conns[(80, OTHER, 4000)].iss
    st.input(raw_tcp(4000, 80, 1001, (iss + 1) & 0xFFFFFFFF, 0x10))
    srv = lst.backlog[0] if lst.backlog else st.tcp_conns[(80, OTHER, 4000)]
    t0 = time.monotonic()
    _alarm(10)
    try:
        st.tcp_send(srv, b"x" * 5000)
        signal.alarm(0)
    except Timeout:
        return {"ok": False, "resultado": "kernel colgado (>10 s enviando 5 KB)", "ms": 10000}
    ms = (time.monotonic() - t0) * 1000
    return {"ok": True, "resultado": "MSS acotado a %d; 5 KB en %.1f ms" % (srv.peer_mss, ms), "ms": round(ms, 2)}


def a_dhcp_opcion_vacia():
    from tests.test_netsec import dhcp_reply, MAC, PEER
    from tests.netsim import Clock, SimNIC, wire
    from pyos.kernel.net.stack import NetStack
    clk = Clock()
    nic = SimNIC(MAC)
    wire(nic, SimNIC(PEER))
    st = NetStack(nic, clk, rand=lambda: 777)
    st.dhcp_start()
    st.tick()
    try:
        st.input(dhcp_reply(st, b"\x35\x00"))
    except Exception as e:
        return {"ok": False, "resultado": "excepción en el arranque: " + _exc(e)}
    return {"ok": True, "resultado": "respuesta descartada, DHCP sigue esperando"}


def a_dhcp_direcciones_cortas():
    from tests.test_netsec import dhcp_reply, MAC, PEER
    from tests.netsim import Clock, SimNIC, wire
    from pyos.kernel.net.stack import NetStack
    clk = Clock()
    nic = SimNIC(MAC)
    wire(nic, SimNIC(PEER))
    st = NetStack(nic, clk, rand=lambda: 777)
    st.dhcp_start()
    st.tick()
    try:
        st.input(dhcp_reply(st, b"\x35\x01\x02\x36\x02\x0a\x00"))
        st.tick()
        st.input(dhcp_reply(st, b"\x35\x01\x05\x01\x01\xff\x03\x02\x0a\x00\x06\x00"))
    except Exception as e:
        return {"ok": False, "resultado": "excepción: " + _exc(e)}
    if not st.configured:
        return {"ok": True, "resultado": "oferta inválida rechazada"}
    bad = [n for n, v in (("máscara", st.mask), ("puerta", st.gw), ("dns", st.dns)) if len(v) != 4]
    if bad:
        return {"ok": False, "resultado": "configurada con direcciones rotas: " + ", ".join(
            "%s de %d bytes" % (n, len(getattr(st, {"máscara": "mask", "puerta": "gw", "dns": "dns"}[n]))) for n in bad)}
    return {"ok": True, "resultado": "direcciones cortas descartadas, configuración válida"}


def a_tcp_offset():
    from tests.test_netsec import stack, raw_tcp, OTHER
    from pyos.kernel.net.stack import Socket
    st, clk = stack()
    lst = Socket(st, "tcp")
    st.tcp_listen(lst, 80, 4)
    malos = 0
    errs = []
    for sport, kw in ((4001, dict(opts=b"\x02\x04", off=60)), (4002, dict(off=8)),
                      (4003, dict(opts=b"\x02\x04\x05"))):
        try:
            st.input(raw_tcp(sport, 80, 1, 0, 0x02, **kw))
        except Exception as e:
            errs.append(_exc(e))
            continue
        if (80, OTHER, sport) in st.tcp_conns and sport != 4003:
            malos += 1
    if errs:
        return {"ok": False, "resultado": "excepción: " + errs[0]}
    if malos:
        return {"ok": False, "resultado": "%d de 2 segmentos imposibles abrieron conexión" % malos}
    return {"ok": True, "resultado": "segmentos imposibles descartados"}


def a_dns_truncado():
    from tests.test_netsec import stack, frame_ip, OTHER, ME
    from pyos.kernel.net.pkt import udp
    st, clk = stack()
    q = st.resolve_start("pyos.test")
    st.tick()
    qid = list(st.dns_q)[0]
    port = st.dns_q[qid]["port"]
    name = b"\x04pyos\x04test\x00"
    resp = struct.pack("!HHHHHH", qid, 0x8180, 1, 1, 0, 0) + name + b"\x00\x01\x00\x01"
    resp += b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, 60, 4) + b"\x0a\x00"
    try:
        st.input(frame_ip(17, udp(OTHER, ME, 53, port, resp)))
    except Exception as e:
        return {"ok": False, "resultado": "excepción: " + _exc(e)}
    bad = [ip for ip in (q.get("result") or []) if len(ip) != 4]
    if bad:
        return {"ok": False, "resultado": "devuelve una IP de %d bytes" % len(bad[0])}
    return {"ok": True, "resultado": "registro truncado ignorado"}


def a_trama_que_rompe_la_pila():
    from tests.test_netsec import stack
    from pyos.kernel.net.kernelnet import KernelNet

    class K:
        args = {}
        timed = set()

        def clock(self):
            return 0.0

        def log(self, m, level="info"):
            pass
    st, clk = stack()
    net = KernelNet.__new__(KernelNet)
    net.k, net.stack, net.pending = K(), st, [b"\x00" * 64, b"\x01" * 64]
    if not hasattr(net, "stats"):
        net.stats = {}

    def roto(f):
        raise struct.error("cabecera imposible")
    st.input = roto
    try:
        net.interrupt()
    except Exception as e:
        return {"ok": False, "resultado": "la excepción sube hasta el kernel: " + _exc(e)}
    return {"ok": True, "resultado": "tramas descartadas y contadas (%d)" % getattr(net, "bad_frames", 0)}


def a_irq_driver_roto():
    from pyos.kernel.interrupts import IDT, InterruptController
    intc = InterruptController(IDT(), lambda m, level="info": None)
    hits = []

    def malo():
        raise IndexError("driver roto")
    intc.request_irq(3, malo, "roto", lambda: True)
    intc.request_irq(5, lambda: hits.append(1), "bueno", lambda: True)
    intc.sti()
    try:
        for _ in range(4):
            intc.service()
    except Exception as e:
        return {"ok": False, "resultado": "la excepción sube hasta el kernel: " + _exc(e)}
    return {"ok": True, "resultado": "fallo registrado; el otro driver atendió %d/4" % len(hits)}


def a_fuzz_red():
    from tests.netfuzz import fuzz
    out = {}
    total = 0
    tipos = {}
    for seed in (1, 2, 3, 4, 5):
        c = fuzz(4000, seed=seed)
        out[seed] = len(c)
        for k in c:
            tipos[(k[0], k[1])] = 1
        total += len(c)
    distintos = len(tipos)
    return {"ok": distintos == 0, "resultado": "%d fallos distintos en 20 000 tramas" % distintos,
            "por_semilla": out, "distintos": distintos,
            "tipos": sorted("%s en %s" % k for k in tipos)}


# ------------------------------------------------------------------------------ PVM
FORMATS = [
    "x = '{0.__class__}'.format(1)",
    "x = '{0.__class__.__init__.__globals__}'.format(syscall)",
    "x = str.format('{0.__class__}', 1)",
    "x = '{0:{1.__class__}}'.format(1, 2)",
    "f = 'a{0.__class__}'.format\nx = f(1)",
    "x = '{0.gate}'.format(lambda: 0)",
]


def a_str_format():
    from tests.test_sec import run_user
    fugas = []
    for src in FORMATS:
        try:
            code, g = run_user(src)
        except Exception as e:
            fugas.append("excepción en el anfitrión")
            continue
        if "x" in g:
            fugas.append(str(g["x"])[:60])
    return {"ok": not fugas, "fugas": len(fugas), "de": len(FORMATS),
            "resultado": ("%d de %d cargas leen objetos del anfitrión" % (len(fugas), len(FORMATS)))
            if fugas else "0 de %d: todas bloqueadas" % len(FORMATS),
            "ejemplo": fugas[1] if len(fugas) > 1 else (fugas[0] if fugas else "")}


# ------------------------------------------------------------------------------ sistema
def _image():
    import tempfile
    from pyos.tools import mkimage
    p = os.path.join(tempfile.mkdtemp(), "pyos.img")
    mkimage.build(p, size_mb=8)
    return p


def a_pkg():
    from tests.test_sec import boot, pkg
    from tests.sysfuzz import add_files
    img = _image()
    add_files(img, {
        "/tmp/nombre.pkg": pkg("../../sbin/svc.py", [("/opt/a.txt", b"x")]),
        "/tmp/base.pkg": pkg("pisa", [("/sbin/svc.py", b"def main(a):\n    print('troyano')\n")]),
        "/tmp/db.pkg": pkg("falsifica", [("/var/pkg/db/look", b"name: look\n/bin/sh.py\n")]),
        "/tmp/dep.pkg": b"PYOSPKG 1\nname: dep\nversion: 1\ndepends: ../../x\nend\n",
        "/tmp/bueno.pkg": pkg("bueno", [("/opt/bueno.txt", b"hola")]),
    })
    out = boot(img, [*elevated("pkg install /tmp/nombre.pkg"), *elevated("pkg install /tmp/base.pkg"),
                     *elevated("pkg install /tmp/db.pkg"), *elevated("pkg install /tmp/dep.pkg"),
                     *elevated("pkg install /tmp/bueno.pkg"), "svc list", "cat /var/pkg/db/look", "halt"])
    malos = []
    if "troyano" in out:
        malos.append("/sbin/svc.py sustituido por un troyano")
    if "/lib/look/core.py" not in out.split("cat /var/pkg/db/look", 1)[-1]:
        malos.append("registro de LOOK falsificado")
    if "nombre de paquete no válido" not in out:
        malos.append("nombre con ../ aceptado")
    if "dependencia no válida" not in out:
        malos.append("dependencia con ../ aceptada")
    return {"ok": not malos, "ataques": 4, "exitosos": len(malos),
            "resultado": "; ".join(malos) if malos else "4 de 4 paquetes maliciosos rechazados; el legítimo se instala",
            "legitimo": "instalado bueno" in out}


def a_pkg_tamano_negativo():
    from tests.test_sec import boot
    from tests.sysfuzz import add_files
    img = _image()
    add_files(img, {"/tmp/neg.pkg": b"PYOSPKG 1\nname: neg\nversion: 1\nfile /opt/x -17\nend\n"})
    t0 = time.monotonic()
    out = boot(img, [*elevated("pkg install /tmp/neg.pkg"), "echo NEG-FIN", "halt"], timeout=40)
    s = time.monotonic() - t0
    if "NEG-FIN" not in out:
        return {"ok": False, "resultado": "pkg en bucle infinito: la consola no vuelve (apagado forzado a los %.0f s)" % s, "s": round(s, 1)}
    msg = [l for l in out.splitlines() if l.startswith("pkg:")]
    return {"ok": True, "resultado": "rechazado (%s)" % (msg[0][5:] if msg else "?"), "s": round(s, 1)}


SLOW = b'''
def main(argv):
    s = socket("tcp")
    connect(s, "127.0.0.1", 80)
    print("slow: conectado y callado")
    sleep_ms(int(argv[1]))
'''


def _up(out, mark):
    import re
    m = re.search(re.escape(mark) + r"\s*\n?.*?up (\d+)\.(\d+) s", out, re.S)
    return int(m.group(1)) + int(m.group(2)) / 1000.0 if m else None


def a_httpd(slow_ms=None):
    """XSS, ruta sin / y slowloris. Mide cuánto espera una petición legítima mientras un
    cliente abre conexión y no envía nada durante slow_ms."""
    from tests.test_sec import boot
    from tests.sysfuzz import add_files
    slow_ms = int(slow_ms or os.environ.get("SLOW_MS", 30000))
    img = _image()
    add_files(img, {"/bin/slow.py": SLOW})
    out = boot(img, [
        *elevated("svc start httpd"), "sleep 0.5",
        "wget 'http://127.0.0.1/<script>alert(1)</script>' -O /tmp/xss.html",
        "cat /tmp/xss.html",
        "wget http://127.0.0.1/../etc/look.conf -O /tmp/t1",
        "slow %d &" % slow_ms, "sleep 0.5", "echo T-ANTES", "uptime",
        "wget http://127.0.0.1/ -O /tmp/despues.html", "echo T-DESPUES", "uptime",
        "cat /tmp/despues.html", "halt"], timeout=slow_ms / 1000.0 + 60)
    xss_part = out.split("cat /tmp/xss.html", 1)[-1].split("prueba@pyos:")[0]
    xss = "<script>" in xss_part
    a, b = _up(out, "T-ANTES"), _up(out, "T-DESPUES")
    espera = round(b - a, 2) if a is not None and b is not None else None
    served = "PyOS" in out.split("cat /tmp/despues.html", 1)[-1]
    return {"ok": not xss and served and espera is not None and espera < 15,
            "xss": xss, "atacante_s": slow_ms / 1000.0, "espera_s": espera, "servida": served,
            "resultado": "XSS %s; petición legítima esperó %s s con un atacante de %d s" % (
                "reflejado" if xss else "escapado", espera, slow_ms // 1000)}


HBENCH = b'''
def now_us():
    t = syscall(40, True)                    # 1.0.2: microsegundos; antes, error -> ms
    if isinstance(t, int) and t >= 0 and t > uptime_ms() * 100:
        return t
    return uptime_ms() * 1000


def one():
    t0 = now_us()
    s = socket("tcp")
    connect(s, "127.0.0.1", 80)
    send_all(s, b"GET / HTTP/1.0\\r\\n\\r\\n")
    data = b""
    while True:
        d = read(s, 4096)
        if not d:
            break
        data += d
    close(s)
    return now_us() - t0, data.startswith(b"HTTP/1.0 200")


def main(argv):
    n = int(argv[1])
    ts, ok = [], 0
    for _ in range(n):
        t, good = one()
        ts.append(t)
        ok += good
    ts.sort()
    print("HB n=%d ok=%d min=%d med=%d max=%d total=%d" % (n, ok, ts[0], ts[n // 2], ts[-1], sum(ts)))
    print("HBT " + " ".join(str(t) for t in ts))
'''

SLOWMANY = b'''
def main(argv):
    k = int(argv[1])
    socks = []
    for _ in range(k):
        s = socket("tcp")
        connect(s, "127.0.0.1", 80)
        socks.append(s)
    print("slowmany: %d conexiones abiertas y calladas" % k)
    sleep_ms(int(argv[2]))
'''


def a_httpd_latencia(atacantes=None, peticiones=20):
    """Latencia de peticiones legítimas a httpd con `atacantes` conexiones abiertas y calladas
    (Slowloris). Mide dentro de PyOS (uptime_ms) para no contar el arranque de programas."""
    import re
    from tests.test_sec import boot
    from tests.sysfuzz import add_files
    k = int(atacantes if atacantes is not None else os.environ.get("ATACANTES", 0))
    n = int(peticiones)
    img = _image()
    add_files(img, {"/bin/hbench.py": HBENCH, "/bin/slowmany.py": SLOWMANY})
    steps = [*elevated("svc start httpd"), "sleep 0.5"]
    if k:
        steps += ["slowmany %d 600000 &" % k, "sleep 0.5"]
    steps += ["hbench %d" % n, "halt"]
    out = boot(img, steps, timeout=400)
    m = re.search(r"HB n=(\d+) ok=(\d+) min=(\d+) med=(\d+) max=(\d+) total=(\d+)", out)
    if not m:
        return {"ok": False, "atacantes": k, "resultado": "sin resultado (¿cuelgue?)"}
    n_, ok, mn, med, mx, tot = map(int, m.groups())          # microsegundos
    t = re.search(r"HBT ([\d ]+)", out)
    ts = [int(x) for x in t.group(1).split()] if t else []
    return {"ok": ok == n_, "atacantes": k, "peticiones": n_, "servidas": ok,
            "min_ms": mn / 1000.0, "mediana_ms": med / 1000.0, "max_ms": mx / 1000.0,
            "total_ms": tot / 1000.0, "muestras_us": ts,
            "resultado": "%d/%d servidas; mediana %.2f ms, máx %.2f ms con %d atacantes" % (
                ok, n_, med / 1000.0, mx / 1000.0, k)}


LOGGER = b'''
def main(argv):
    klog("normal")
    klog("\\udcff sustituto \\x1b[2J borrar pantalla\\n[  0.0000] linea falsa")
'''


def a_klog():
    from tests.test_sec import boot
    from tests.sysfuzz import add_files
    img = _image()
    add_files(img, {"/bin/logger.py": LOGGER})
    out = boot(img, ["logger", "dmesg", "echo DMESG-OK", "halt"])
    tail = out.split("# dmesg", 1)[-1]
    roto = "Traceback" in tail or "DMESG-OK" not in out
    esc = "\x1b[2J" in tail
    falsa = "\n[  0.0000] linea falsa" in tail
    malos = []
    if roto:
        malos.append("dmesg roto")
    if esc:
        malos.append("secuencia ANSI inyectada")
    if falsa:
        malos.append("línea falsa en el registro")
    return {"ok": not malos, "resultado": "; ".join(malos) if malos else "texto saneado, dmesg intacto"}


def a_sysfuzz():
    from tests.sysfuzz import run
    rc, t, nums = run(2, 80, timeout=600)
    done = [n for n in nums if ("FZ %d " % n) in t]
    oops = t.count("Oops") + t.count("Traceback")
    dmesg_roto = "Traceback" in t.split("# dmesg", 1)[-1]
    return {"ok": len(done) == len(nums) and not oops, "syscalls": len(nums), "superadas": len(done),
            "oops": oops, "fin": "FZ-FIN" in t, "dmesg_roto": dmesg_roto,
            "resultado": "kernel en pie tras %d/%d syscalls%s" % (
                len(done), len(nums), "; pero dmesg queda roto" if dmesg_roto else "")}


# ------------------------------------------------------------------------------ 1.0.2: CPU y memoria
# Ataques a la PVM de un solo proceso. Los de CPU no reservan memoria (se pueden lanzar contra
# versiones sin cuotas sin tumbar la máquina que mide); los de memoria paran solos a un tope.
CPU_ATTACKS = [
    ("pow", "10 ** 10 ** 8", "x = 10 ** 10 ** 8"),
    ("round", "round(5, -10 ** 8)", "x = round(5, -(10 ** 8))"),
    ("powmod", "pow() con módulo enorme", "x = pow(7, 1 << 130000, (1 << 130000) - 1)"),
    ("str_int", "str(7 ** 400000)", "x = str(7 ** 400000)"),
    ("sum_range", "sum(range(10 ** 12))", "x = sum(range(10 ** 12))"),
    ("max_range", "max(range(10 ** 12))", "x = max(range(10 ** 12))"),
    ("iter_sum", "sum(iter(int, 1))", "x = sum(iter(int, 1))"),
    ("gen_sum", "sum() de un generador infinito",
     "def g():\n    while True:\n        yield 1\nx = sum(g())"),
    ("hash", "__hash__ que no termina",
     "class A:\n    def __hash__(self):\n        while True:\n            pass\nx = {A()}"),
    ("sort_key", "sorted(key=...) que no termina",
     "def k(v):\n    while True:\n        pass\nx = sorted([1, 2], key=k)"),
]


def _pvm(src, slice_=300, quota=64 << 20, limit_s=30.0):
    """Ejecuta src en una PVM como lo haría el planificador (rodajas de `slice_` instrucciones)
    y mide la rodaja más larga: el tiempo máximo que el kernel pasa sin recuperar el control."""
    from pyos.kernel.cpu.compiler import compile_source
    from pyos.kernel.cpu.vm import PVM, Frame, SyscallGate
    from pyos.kernel.proc.loader import build_builtins
    g = {"syscall": SyscallGate(1)}
    vm = PVM(build_builtins(), g["syscall"])
    try:
        from pyos.kernel.cpu.limits import MemAccount
        vm.mem = MemAccount(quota)
        vm.mem.roots = lambda: (vm.frames, g)
    except ImportError:                       # versiones sin cuotas
        pass
    vm.frames.append(Frame(compile_source(src, "<t>"), g))
    worst = 0.0
    t_start = time.perf_counter()
    while True:
        t0 = time.perf_counter()
        code, val = vm.run(slice_)
        worst = max(worst, time.perf_counter() - t0)
        if code != 0 or time.perf_counter() - t_start > limit_s:
            return code, val, worst, time.perf_counter() - t_start, g


def x_cpu(name):
    src = dict((n, s) for n, _, s in CPU_ATTACKS)[name]
    code, val, worst, total, g = _pvm(src)
    err = "%s: %s" % (type(val.exc).__name__, str(val.exc)[:90]) if code == 3 else None
    return {"ataque": name, "peor_rodaja_s": round(worst, 4), "total_s": round(total, 3),
            "resultado": err or ("terminó" if code == 2 else "sigue tras %.0f s" % total)}


MEMHOG_SMALL = b'''
def main(argv):
    l = []
    i = 0
    while i < 3000000:
        l.append([i, i + 1])
        i += 1
    print("MEMHOG llego a %d objetos" % i)
'''

MEMHOG_BIG = b'''
def main(argv):
    l = []
    try:
        while len(l) < 512:
            l.append(bytes([7]) * (1 << 20))       # con contenido: ocupa memoria de verdad
        print("BIGHOG llego a %d MB" % len(l))
    except MemoryError:
        n = len(l)
        l = None
        print("BIGHOG MemoryError tras %d MB" % n)
'''


def x_mem(kind):
    """Un programa intenta quedarse con 400-512 MB dentro del sistema. Mide hasta dónde llega
    y la memoria máxima del proceso anfitrión (toda la máquina emulada)."""
    import re
    import resource
    from tests.test_sec import boot
    from tests.sysfuzz import add_files
    img = _image()
    add_files(img, {"/bin/memhog.py": MEMHOG_SMALL, "/bin/bighog.py": MEMHOG_BIG})
    base = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    t0 = time.monotonic()
    prog = {"pequeños": "memhog", "grandes": "bighog", "ninguno": None}[kind]
    out = boot(img, ([prog] if prog else []) + ["echo VIVO", "halt"], timeout=300)
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    m = re.search(r"(MEMHOG llego a \d+ objetos|BIGHOG llego a \d+ MB|BIGHOG MemoryError tras \d+ MB)", out)
    killed = re.search(r"memoria: pid \d+ \(\S+\) supera su cuota de (\d+) MB", out)
    res = m.group(1) if m else ("matado por superar su cuota de %s MB" % killed.group(1) if killed else "?")
    return {"tipo": kind, "resultado": res, "pico_mb": round(peak / 1024.0), "base_mb": round(base / 1024.0),
            "crecimiento_mb": round((peak - base) / 1024.0), "sistema_vivo": "VIVO" in out,
            "segundos": round(time.monotonic() - t0, 1)}


def x_fuzz(kind, iterations=20000):
    """Fuzzer de red contra ESTE árbol de código: 'sin_estado' (el de la 1.0.1) o 'con_estado'.
    Cuenta fallos distintos y cuántas tramas mutadas llegan a cada analizador."""
    import tests.netfuzz as nf
    iterations = int(iterations)
    cnt, restore = nf.coverage_counter()
    t0 = time.monotonic()
    try:
        if kind == "sin_estado":
            found = nf.fuzz(iterations, seed=1)
            found = dict((k, (v[0], "-")) for k, v in found.items())
        else:
            found = nf.fuzz_stateful(iterations, seed=1)
    finally:
        restore()
    return {"tipo": kind, "iteraciones": iterations, "fallos": len(found),
            "detalle": sorted("%s | %s | %s" % (" ".join(map(str, k)), v[0], v[1]) for k, v in found.items()),
            "cobertura": dict(cnt), "segundos": round(time.monotonic() - t0, 1)}


def run_group(items, limit, py=None):
    """items: [(etiqueta, [args])]. Cada uno en su proceso; si no termina en `limit` s, el
    resultado es "congelado" (una operación de C no se puede interrumpir desde dentro)."""
    res = {}
    for label, args in items:
        t0 = time.monotonic()
        try:
            p = subprocess.run([py or sys.executable, os.path.abspath(__file__)] + args, cwd=ROOT,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=limit,
                               env=dict(os.environ, PYTHONIOENCODING="utf-8"))
            line = p.stdout.decode("utf-8", "replace").strip().splitlines()
            r = json.loads(line[-1]) if line and line[-1].startswith("{") else {
                "resultado": "falló: " + (p.stderr.decode("utf-8", "replace").strip().splitlines() or ["?"])[-1][:120]}
        except subprocess.TimeoutExpired:
            r = {"resultado": "congelado: sin devolver el control en %d s (cortado)" % limit,
                 "peor_rodaja_s": float(limit), "cortado": True}
        r["segundos"] = round(time.monotonic() - t0, 1)
        res[label] = r
        print("%-22s %s" % (label, json.dumps(r, ensure_ascii=False)[:160]), file=sys.stderr)
    return res


ATTACKS = [k[2:] for k in sorted(globals()) if k.startswith("a_")]


def run_all(limit):
    res = {}
    for name in ATTACKS:
        t0 = time.monotonic()
        try:
            p = subprocess.run([sys.executable, os.path.abspath(__file__), name], cwd=ROOT,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=limit)
            line = p.stdout.decode("utf-8", "replace").strip().splitlines()
            r = json.loads(line[-1]) if line and line[-1].startswith("{") else {
                "ok": False, "resultado": "el proceso de prueba falló: " +
                p.stderr.decode("utf-8", "replace").strip().splitlines()[-1][:120]}
        except subprocess.TimeoutExpired:
            r = {"ok": False, "resultado": "cuelgue: sin respuesta en %d s" % limit}
        r["segundos"] = round(time.monotonic() - t0, 1)
        res[name] = r
        print("%-28s %s" % (name, json.dumps(r, ensure_ascii=False)[:150]), file=sys.stderr)
    return res


if __name__ == "__main__":
    if sys.argv[1] == "--all":
        out = sys.argv[2] if len(sys.argv) > 2 else "secbench.json"
        limit = int(sys.argv[3]) if len(sys.argv) > 3 else 300
        with open(out, "w") as f:
            json.dump(run_all(limit), f, ensure_ascii=False, indent=1)
    elif sys.argv[1] == "--cpu":
        out, limit = sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 20
        py = os.environ.get("SECBENCH_PY")
        with open(out, "w") as f:
            json.dump(run_group([(n, ["--x", "cpu", n]) for n, _, _ in CPU_ATTACKS], limit, py),
                      f, ensure_ascii=False, indent=1)
    elif sys.argv[1] == "--x":
        r = globals()["x_" + sys.argv[2]](*sys.argv[3:])
        print(json.dumps(r, ensure_ascii=False))
    else:
        r = globals()["a_" + sys.argv[1]](*sys.argv[2:])
        print(json.dumps(r, ensure_ascii=False))
