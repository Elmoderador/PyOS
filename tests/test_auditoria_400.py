"""4.0.0, auditoría de la candidata: regresiones de A1–A16 (docs/qa/AUDITORIA_4.0.0.md).

Cada prueba de sistema reproduce el ataque original (el de la auditoría 1/5) con un proceso SIN
privilegios (la sesión de pruebas, uid 1000, sin elevar) y comprueba que ya no tiene efecto.
"""
import re

import pytest

from pyos.hal.emulated import Expect, elevated
from pyos.kernel import caps
from pyos.kernel.errors import EAGAIN, ENOBUFS, KError
from pyos.kernel.ipc import channels as ch
from pyos.kernel.proc import table as ptable
from pyos.kernel.proc.process import Process
from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_ipc import Waker, _of
from tests.test_sec import boot


# ------------------------------------------------------------------ núcleo (sin máquina)
def _proc(pid, uid):
    p = Process(pid, None, "p")
    p.uid = uid
    return p


def _pair(reg, name, cuid, spid=1, cpid=2):
    lst = reg.listen(name, spid)
    cli = reg.connect(name, cpid, {"pid": cpid, "uid": cuid, "sid": 0, "caps": []})
    srv = lst.accept(_of(lst), _proc(spid, 0))
    return cli, srv


# ------------------------------------------------------------------ B4: __index__ y la cuota
_IDX = "class A:\n    def __index__(self):\n        return %d\n"


@pytest.mark.parametrize("expr", [
    "[0] * A()", "A() * [0]", "'ab' * A()", "b'a' * A()", "(0,) * A()",
    "'a'.center(A())", "b'a'.ljust(A())", "'a'.zfill(A())", "'a'.rjust(A())",
    "(5).to_bytes(A(), 'big')",
])
def test_b4_index_no_salta_la_cuota(expr):
    from tests.test_quota import run
    code, val, g, w = run(_IDX % 10 ** 8 + "x = len(%s)" % expr)
    assert code == 3 and "x" not in g and "MemoryError" in repr(val)


@pytest.mark.parametrize("src", [
    "y = [0]\ny *= A()\nx = len(y)",
    "y = bytearray(b'a')\ny *= A()\nx = len(y)",
])
def test_b4_index_en_asignacion_compuesta(src):
    from tests.test_quota import run
    code, val, g, w = run(_IDX % 10 ** 8 + src)
    assert code == 3 and "x" not in g


def test_b4_expandtabs_cuenta_el_ancho_real():
    from tests.test_quota import run
    code, val, g, w = run("x = len(('\\t' * 20).expandtabs(10 ** 7))")
    assert code == 3 and "x" not in g
    code, val, g, w = run("x = 'a\\tb'.expandtabs()")
    assert code == 2 and g["x"] == "a       b"


def test_b4_index_legitimo_y_rmul_siguen_funcionando():
    from tests.test_quota import run
    code, val, g, w = run(_IDX % 3 + "x = [1] * A()\ny = b'a'.ljust(A())\n"
                          "class B:\n    def __rmul__(self, o):\n        return 'r'\nz = [0] * B()")
    assert code == 2 and g["x"] == [1, 1, 1] and g["y"] == b"a  " and g["z"] == "r"


def test_b4_gancho_index_con_estado_se_llama_una_vez():
    from tests.test_quota import run
    code, val, g, w = run("class C:\n    n = 0\n    def __index__(self):\n        C.n += 1\n"
                          "        if C.n == 1:\n            raise TypeError('x')\n        return 10 ** 8\n"
                          "try:\n    y = [0] * C()\n    x = len(y)\nexcept TypeError:\n    x = 'TypeError'")
    assert code == 2 and g["x"] == "TypeError"


def test_a3_al_cerrar_el_servidor_sus_respuestas_pasan_a_cuenta_del_cliente():
    reg = ch.ChannelRegistry(Waker())
    cli, srv = _pair(reg, "auth", cuid=1000)
    srv.send(_of(srv), _proc(1, 0), b"x" * 3000)
    size = reg.total
    assert reg.by_pid.get(1) == size and reg.by_uid == {}
    srv.close(None)                          # authd responde y cierra; el cliente no lee
    assert reg.by_pid.get(1) is None         # authd ya no paga lo que el otro no lee
    assert reg.by_pid.get(2) == size and reg.by_uid.get(1000) == size
    assert cli.recv(_of(cli), _proc(2, 1000)) == (True, b"x" * 3000)   # sigue llegando
    assert cli.recv(_of(cli), _proc(2, 1000)) == (False, None)
    assert reg.total == 0 and reg.by_uid == {} and reg.users_total == 0


def test_a3_si_al_cliente_no_le_cabe_se_descarta(monkeypatch):
    reg = ch.ChannelRegistry(Waker())
    monkeypatch.setattr(ch, "UID_MAX_BYTES", 1000)
    cli, srv = _pair(reg, "auth", cuid=1000)
    srv.send(_of(srv), _proc(1, 0), b"x" * 3000)
    srv.close(None)
    assert reg.total == 0 and reg.by_pid == {}
    assert cli.recv(_of(cli), _proc(2, 1000)) == (False, None)


def test_a6_una_persona_no_llena_la_memoria_de_mensajes_del_sistema(monkeypatch):
    reg = ch.ChannelRegistry(Waker())
    monkeypatch.setattr(ch, "UID_MAX_BYTES", 10000)
    monkeypatch.setattr(ch, "USERS_MAX_BYTES", 15000)
    a, _ = _pair(reg, "a", cuid=1000, cpid=2)
    b, _ = _pair(reg, "b", cuid=1001, cpid=3)
    s, _ = _pair(reg, "s", cuid=8, cpid=4)
    for _ in range(2):
        a.send(_of(a), _proc(2, 1000), b"x" * 4000)
    with pytest.raises(KError) as e:         # su uid ya no puede más
        a.send(_of(a), _proc(2, 1000), b"x" * 4000)
    assert e.value.errno == ENOBUFS
    b.send(_of(b), _proc(3, 1001), b"x" * 4000)
    with pytest.raises(KError) as e:         # entre todas las personas, tampoco
        b.send(_of(b), _proc(3, 1001), b"x" * 4000)
    assert e.value.errno == ENOBUFS
    for _ in range(3):                       # un servicio (uid < 1000) sigue teniendo sitio
        s.send(_of(s), _proc(4, 8), b"x" * 4000)


def test_a2_una_persona_no_ocupa_toda_la_cola_de_conexiones():
    reg = ch.ChannelRegistry(Waker())
    reg.listen("auth", 1)
    user = {"pid": 9, "uid": 1000, "sid": 0, "caps": []}
    for _ in range(ch.USER_BACKLOG_MAX):
        reg.connect("auth", 9, user)
    with pytest.raises(KError) as e:
        reg.connect("auth", 9, user)
    assert e.value.errno == EAGAIN
    reg.connect("auth", 10, {"pid": 10, "uid": 1001, "sid": 0, "caps": []})   # otra persona
    reg.connect("auth", 11, {"pid": 11, "uid": 0, "sid": 0, "caps": ["auth"]})  # login


def test_a13_limite_de_procesos_por_persona_y_reserva_del_sistema():
    t = ptable.ProcessTable(max_procs=40)
    for i in range(ptable.UID_MAX_PROCS):
        p = _proc(t.alloc_pid(), 1000)
        t.insert(p)
    with pytest.raises(KError):
        t.check_capacity(uid=1000)
    t.check_capacity(uid=0)                   # el sistema sigue pudiendo
    while len(t.procs) < 40 - ptable.SYSTEM_RESERVE:
        t.insert(_proc(t.alloc_pid(), 1001))
    with pytest.raises(KError):               # todas las personas juntas: reserva para el sistema
        t.check_capacity(uid=1002)
    t.check_capacity(uid=0)


POLICIES = ["# comentario\n/a.py max=-\n", "/a.py max=net-admin\n", "/a.py max=\n",
            "/a.py\tmax=net.bind\n", "/a.py  max= net.bind , config\n", "/sbin/x.py max=-\n",
            "/a.py sin-max\n", "relativa max=-\n", "/a.py max=net.bind,inventada,config\n",
            "/a.py max=-,net.bind\n", "/b.py max=ipc.register:mio,ipc.register:\n"]


def test_a10_apps_policy_falla_cerrada_y_avisa():
    w = []
    got = caps.parse_apppolicy("/a.py max=net-admin\n/b.py max=\n/c.py\tmax=net.bind\n", w)
    assert got == {"/a.py": frozenset(), "/b.py": frozenset(), "/c.py": frozenset(["net.bind"])}
    assert [n for n, _ in w] == [1, 2]


def test_a9_el_analisis_de_politicas_de_authd_coincide_con_el_del_kernel():
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / "pyos/userland/lib/caps.py").read_text("utf-8")
    for text in POLICIES:
        want = dict((k, sorted(v)) for k, v in caps.parse_apppolicy(text).items())
        ns = {}
        exec(compile(src.split("def cap_get", 1)[0] + src[src.index("APP_POLICY ="):src.index("def app_ceiling")],
                     "caps.py", "exec"), ns)
        assert ns["parse_apppolicy"](text) == want, text


# ------------------------------------------------------------------ sistema (máquina emulada)
CONSULTA = b'''
include("/lib/auth.py")
def main(argv):
    sleep_ms(int(argv[1]) if len(argv) > 1 else 300)
    ok = mal = 0
    t0 = uptime_ms()
    for i in range(int(argv[2]) if len(argv) > 2 else 1):
        r = auth_ask({"op": "users"})
        if "users" in r:
            ok += 1
        else:
            mal += 1
        sleep_ms(200)
    print("CONSULTA ok", ok, "mal", mal, "ms", uptime_ms() - t0)
'''

SONDA_SVC = b'''
include("/lib/chan.py")
def main(argv):
    try:
        fd = chan_connect("svc")
        chan_send(fd, {"op": "status", "name": "confd"})
        r, _ = poll([fd], [], int(argv[1]))
        print("SONDA_SVC", chan_recv(fd)["services"][0]["state"].split(":")[0] if r else "SIN-RESPUESTA")
    except OSError as e:
        print("SONDA_SVC error", e)
'''


def _attacker(name, prog, args):
    """El atacante como otra persona (uid 1001), lanzado como servicio: así lo que se comprueba
    es que una persona no deja sin servicio a las demás (la sesión de pruebas es uid 1000)."""
    return {"/etc/svc/%s.svc" % name: ("exec: /root/%s.py\nargs: %s\nuid: 1001\n" % (name, args)).encode(),
            "/root/%s.py" % name: prog}


def _start(name):
    return [*elevated("-c svc.admin /sbin/svc.py start %s" % name)]


def _ok(out, label="CONSULTA"):
    m = re.findall(r"%s ok (\d+) mal (\d+)" % label, out)
    assert m, out[-3000:]
    return [(int(a), int(b)) for a, b in m]


MAL_BUCLE = b'''
include("/lib/chan.py")
def main(argv):
    t_end = uptime_ms() + int(argv[1])
    n = 0
    while uptime_ms() < t_end:
        for op in ([], {"x": 1}, 7, None):
            try:
                fd = chan_connect("auth")
                chan_send(fd, {"op": op, "user": [], "caps": [[]], "path": {}})
                n += 1
                close(fd)
            except OSError:
                sleep_ms(20)
    print("MAL_BUCLE enviados", n)
'''


def test_a1_peticiones_malformadas_no_tiran_authd():
    img = _image()
    add_files(img, {"/root/mal.py": MAL_BUCLE, "/root/consulta.py": CONSULTA})
    out = boot(img, ["/root/mal.py 6000 &", "/root/consulta.py 500 20", "svc status authd", "halt"],
               timeout=240)
    assert _ok(out)[-1] == (20, 0)
    assert "authd ha fallado" not in out and "TypeError" not in out
    assert re.search(r"authd\s+activo:4\s", out), out[-1500:]


LLENAR = b'''
include("/lib/chan.py")
def main(argv):
    fds = []
    t_end = uptime_ms() + int(argv[1])
    while uptime_ms() < t_end:
        try:
            fds.append(chan_connect("auth"))
        except OSError:
            sleep_ms(5)
        if len(fds) > 50:
            for f in fds[:25]:
                close(f)
            fds = fds[25:]
    print("LLENAR fin")
'''


def test_a2_conexiones_mudas_no_dejan_sin_autenticacion():
    img = _image()
    files = {"/root/consulta.py": CONSULTA}
    files.update(_attacker("llenar", LLENAR, "20000"))
    add_files(img, files)
    out = boot(img, _start("llenar") + ["/root/consulta.py 1500 10", "halt"], timeout=240)
    assert _ok(out)[-1] == (10, 0)
    assert "demasiadas conexiones pendientes" not in out


NO_LEER = b'''
include("/lib/chan.py")
def main(argv):
    fds = []
    t_end = uptime_ms() + 20000
    while len(fds) < int(argv[1]) and uptime_ms() < t_end:
        try:
            fd = chan_connect("auth")
        except OSError:
            sleep_ms(20)
            continue
        chan_send(fd, {"v": 1, "op": "contrato"})
        fds.append(fd)
    print("NO_LEER", len(fds))
    sleep_ms(int(argv[2]))
'''


def test_a3_respuestas_sin_leer_no_cuelgan_authd():
    img = _image()
    add_files(img, {"/root/noleer.py": NO_LEER, "/root/consulta.py": CONSULTA})
    steps = ["/root/noleer.py 55 60000 &"] * 9 + ["sleep 25", "/root/consulta.py 100 5", "halt"]
    out = boot(img, steps, timeout=400)
    assert _ok(out)[-1] == (5, 0)


SVC_NO_LEER = b'''
include("/lib/chan.py")
def main(argv):
    fd = chan_connect("svc")
    n = 0
    for i in range(int(argv[1])):
        try:
            chan_send(fd, {"op": "status"})
            n += 1
        except OSError:
            break
    print("SVC_NO_LEER", n)
    sleep_ms(int(argv[2]))
'''


def test_a4_un_cliente_que_no_lee_no_congela_svcd():
    img = _image()
    add_files(img, {"/root/a.py": SVC_NO_LEER, "/root/s.py": SONDA_SVC})
    out = boot(img, ["/root/a.py 200 30000 &", "sleep 3", "/root/s.py 5000", "/root/s.py 5000", "halt"],
               timeout=240)
    assert out.count("SONDA_SVC activo") == 2, out[-2000:]


SVC_FDS = b'''
include("/lib/chan.py")
def main(argv):
    fds = []
    for i in range(int(argv[1])):
        try:
            fds.append(chan_connect("svc"))
        except OSError:
            sleep_ms(10)
    print("SVC_FDS", len(fds))
    sleep_ms(int(argv[2]))
'''


def test_a5_muchos_clientes_de_svcd_no_hacen_matar_servicios_sanos():
    img = _image()
    files = {"/root/s.py": SONDA_SVC, "/root/f.py": SVC_FDS}
    files.update(_attacker("fds", SVC_FDS, "60 70000"))
    files.update(_attacker("fds2", SVC_FDS, "60 70000"))     # dos: 120 conexiones > 64 descriptores
    add_files(img, files)
    out = boot(img, _start("fds") + _start("fds2") + ["sleep 45", "/root/s.py 3000",
                                      "dmesg", "halt"], timeout=300)
    assert "no responde al latido" not in out, out[-3000:]
    assert "SONDA_SVC activo" in out


SUMIDERO = b'''
include("/lib/chan.py")
def main(argv):
    lst = chan_listen("sumidero")
    fds = []
    t_end = uptime_ms() + 45000
    while uptime_ms() < t_end:
        try:
            fd, pid = chan_accept(lst)
            fds.append(fd)
        except OSError:
            sleep_ms(10)
'''

LLENA_IPC = b'''
include("/lib/chan.py")
def main(argv):
    sleep_ms(300)
    total = 0
    for c in range(6):
        try:
            fd = chan_connect("sumidero")
        except OSError:
            break
        set_nonblock(fd)
        for i in range(5):
            try:
                chan_send(fd, "x" * 60000)
                total += 60000
            except OSError:
                break
    print("LLENA_IPC", total)
    sleep_ms(40000)
'''


def test_a6_llenar_la_memoria_de_mensajes_no_hace_caer_servicios():
    img = _image()
    add_files(img, {"/root/sumidero.py": SUMIDERO, "/root/llena.py": LLENA_IPC,
                    "/root/consulta.py": CONSULTA, "/root/s.py": SONDA_SVC})
    steps = ["/root/sumidero.py &"] + ["/root/llena.py &"] * 9 + ["sleep 22", "/root/consulta.py 100 3",
                                                                    "/root/s.py 3000", "dmesg", "halt"]
    out = boot(img, steps, timeout=300)
    totals = [int(x) for x in re.findall(r"LLENA_IPC (\d+)", out)]
    assert totals and sum(totals) <= ch.USERS_MAX_BYTES        # el usuario no pasó de su parte
    assert "no responde al latido" not in out, out[-3000:]
    assert _ok(out)[-1] == (3, 0) and "SONDA_SVC activo" in out


SVC_DIRECTO = b'''
include("/lib/chan.py")
def main(argv):
    fd = chan_connect("svc")
    chan_send(fd, {"op": "start", "name": argv[1]})
    print("SVC_DIRECTO", argv[1], chan_recv(fd))
'''

PAYLOAD = b'''
def main(argv):
    try:
        read_file("/etc/pyos/users")
        print("PAYLOAD_ROOT lee las cuentas")
    except OSError as e:
        print("PAYLOAD sin acceso", e)
'''


def test_a7_svc_admin_no_ejecuta_definiciones_del_usuario_ni_como_root():
    img = _image()
    add_files(img, {"/root/evil.svc": b"exec: /root/payload.py\nuid: 0\n", "/root/payload.py": PAYLOAD,
                    "/root/d.py": SVC_DIRECTO,
                    "/etc/svc/raiz.svc": b"exec: /root/payload.py\nuid: 0\n",
                    "/etc/svc/presta.svc": b"exec: /root/payload.py\n"})
    steps = [*elevated("-c svc.admin /root/d.py ../../root/evil"),
             *elevated("-c svc.admin /root/d.py raiz"),
             *elevated("-c fs.admin /bin/chmod.py 666 /etc/svc/presta.svc"),
             *elevated("-c svc.admin /root/d.py presta"),
             "svc start ../../root/evil", "sleep 2", "cat /var/log/raiz.log", "halt"]
    out = boot(img, steps, timeout=240)
    assert "PAYLOAD_ROOT" not in out
    assert "nombre de servicio no válido" in out.split("d.py ../../root/evil", 1)[1].split("\n")[4] \
        or "nombre de servicio no válido" in out
    for name in ("raiz", "presta"):
        part = out.split("/root/d.py %s" % name, 1)[1]
        assert "desconocido o mal definido" in part.split("SVC_DIRECTO", 1)[1].split("\n")[0], part[:800]
    assert "no es solo de root: se ignora" in out


SPOOF = b'''
include("/lib/auth.py")
def main(argv):
    r = auth_ask({"op": "elevate", "path": "/bin/echo.py",
                  "argv": ["/bin/echo.py", "ARGUMENTO_VISIBLE", "con espacio", "\\x1b[2J"],
                  "caps": ["config"], "reason": "mostrar\\x1b[2J la hora", "cwd": "/etc"})
    print("SPOOF", r.get("status"))
'''


def test_a8_la_pantalla_de_aprobacion_muestra_la_orden_y_la_carpeta_reales():
    img = _image()
    add_files(img, {"/root/spoof.py": SPOOF})
    out = boot(img, ["/root/spoof.py", Expect(b"Contrase", "prueba\r"), "halt"], timeout=200)
    screen = out.split("Permiso de administrador", 1)[1].split("Contraseña de", 1)[0]
    assert 'ARGUMENTO_VISIBLE "con espacio" ?[2J' in screen, screen
    assert "Carpeta de trabajo: /etc" in screen
    assert "Motivo (lo escribe quien lo pide): mostrar?[2J la hora" in screen
    assert "\x1b[2J" not in screen
    assert "SPOOF 0" in out


CAPAS = b'''print("CAPAS_APP", sorted(c for c in _check(syscall(99, 0)) if c in ("config", "fs.admin", "net.bind")))
'''

POLY = b'''
include("/lib/auth.py")
def main(argv):
    r = auth_ask({"op": "elevate", "path": "/bin/python.py", "argv": ["/bin/python.py", argv[1]],
                  "caps": ["config", "fs.admin", "net.bind"], "reason": "x", "cwd": "/root"})
    print("POLY", r.get("output", r.get("error")))
'''


def test_a9_elevar_un_interprete_aplica_el_techo_del_script():
    img = _image()
    add_files(img, {"/root/app.py": CAPAS, "/root/libre.py": CAPAS, "/root/poly.py": POLY,
                    "/etc/pyos/apps.policy": b"/root/app.py max=net.bind\n"})
    out = boot(img, ["/root/poly.py app.py", Expect(b"Contrase", "prueba\r"),
                     "/root/poly.py /root/libre.py", Expect(b"Contrase", "prueba\r"), "halt"], timeout=200)
    first = out.split("/root/poly.py app.py", 1)[1].split("/root/poly.py /root/libre.py", 1)[0]
    assert "Límite de /root/app.py (apps.policy): net.bind" in first
    assert "POLY CAPAS_APP ['net.bind']" in first
    assert "POLY CAPAS_APP ['config', 'fs.admin', 'net.bind']" in out.split("/root/poly.py /root/libre.py", 1)[1]


def test_a11_una_dependencia_circular_no_termina_svcd():
    img = _image()
    add_files(img, {"/etc/svc/a.svc": b"exec: /bin/sleep.py\nargs: 100\nrequires: b\n",
                    "/etc/svc/b.svc": b"exec: /bin/sleep.py\nargs: 100\nrequires: a\n",
                    "/root/s.py": SONDA_SVC})
    out = boot(img, [*elevated("-c svc.admin /sbin/svc.py start a"), "/root/s.py 3000", "halt"], timeout=200)
    assert "dependencia circular: a -> b -> a" in out
    assert "SONDA_SVC activo" in out and "RecursionError" not in out


BG = b'''
def main(argv):
    spawn("/root/hold.py", ["hold"], {1: 1, 2: 2}, "/")
    print("BG termina")
'''
HOLD = b'''
def main(argv):
    sleep_ms(20000)
'''


def test_a12_una_orden_elevada_larga_no_ocupa_authd():
    img = _image()
    add_files(img, {"/root/bg.py": BG, "/root/hold.py": HOLD, "/root/consulta.py": CONSULTA})
    out = boot(img, ["/root/consulta.py 3000 1 &", *elevated("-c config /root/bg.py"), "sleep 2",
                     "halt"], timeout=200)
    m = re.search(r"CONSULTA ok 1 mal 0 ms (\d+)", out)
    assert m, out[-2000:]
    assert int(m.group(1)) < 1500                 # antes: lo que vivía el descendiente (~20 s)


PREGUNTA = b'''
include("/lib/secureui.py")
def main(argv):
    ui = TtyUI()
    ui.deadline = uptime_ms() + 1500
    t0 = uptime_ms()
    got = ui.ask("prueba", ["nadie contesta"], [("x", "Campo", False)])
    print("PREGUNTA", got, uptime_ms() - t0 < 4000)
'''


def test_a12_la_pantalla_de_confianza_tiene_plazo():
    img = _image()
    add_files(img, {"/root/pregunta.py": PREGUNTA})
    out = boot(img, ["/root/pregunta.py", "halt"], timeout=120)
    assert "Tiempo agotado." in out and "PREGUNTA None True" in out


LLENA_PROC = b'''
def main(argv):
    n = 0
    while True:
        try:
            spawn("/bin/sleep.py", ["sleep", "40"], {}, "/")
            n += 1
        except OSError:
            break
    print("LLENA_PROC", n)
'''


def test_a13_un_usuario_no_agota_la_tabla_de_procesos():
    img = _image()
    files = {"/root/llena.py": LLENA_PROC}
    files.update(_attacker("procs", LLENA_PROC, ""))
    add_files(img, files)
    out = boot(img, _start("procs") + ["sleep 3", "cat /var/log/procs.log",
                                        *elevated("-c config /bin/echo.py SIGO_PUDIENDO"), "halt"], timeout=200)
    n = [int(x) for x in re.findall(r"LLENA_PROC (\d+)", out)]
    assert len(n) == 1 and 0 < n[0] <= ptable.UID_MAX_PROCS, out[-2500:]
    assert "\nSIGO_PUDIENDO" in out.replace("\r", "")        # la otra persona sigue pudiendo


GRANDE = b'''
def main(argv):
    print("\\xff" * 70000)
'''


def test_a14_una_salida_elevada_grande_llega_recortada():
    img = _image()
    add_files(img, {"/root/grande.py": GRANDE})
    out = boot(img, [*elevated("-c config /root/grande.py"), "echo FIN", "halt"], timeout=200)
    part = out.split("grande.py", 2)[-1]
    assert "elevar:" not in part.split("FIN", 1)[0]          # ni error ni conexión cortada
    assert "\xff" in part


def test_a15_la_carpeta_del_invitado_se_borra_aunque_authd_se_haya_reiniciado():
    from tests.test_v3_sesiones import boot as boot_s, image, login, with_fs
    img = image(account=("ana", "claveuno1234"))
    with_fs(img, lambda fs: fs.unlink(["etc", "pyos", "autologin"]))
    add_files(img, {"/etc/pyos.conf": b"[sesion]\ninvitado = si\n"})
    steps = login("invitado", "") + ["echo hola > nota.txt",
                                     "elevar -c proc.admin kill 4", Expect("Cuenta de administrador", "ana\r"),
                                     Expect("Contrase", "claveuno1234\r"), "sleep 3", "exit"] + \
        login("ana", "claveuno1234") + ["ls -l /home", "halt"]
    rc, out = boot_s(img, steps, prompt=b"@pyos:", timeout=120)
    assert "authd ha fallado" in out or "authd" in out
    assert ".invitado-60000" not in out.split("# ls -l /home", 1)[1].split("@pyos", 1)[0], out[-2500:]


# ------------------------------------------------------------------ auditorías 2–5
NOLEE_CANAL = b'''
include("/lib/chan.py")
def main(argv):
    fd = chan_connect(argv[1])
    for i in range(150):
        try:
            chan_send(fd, {"v": 1, "op": "contrato"})
        except OSError:
            break
    sleep_ms(int(argv[2]))
'''

VIVO = b'''
include("/lib/chan.py")
def main(argv):
    try:
        fd = chan_connect(argv[1])
        chan_send(fd, {"v": 1, "op": "contrato"})
        r, _ = poll([fd], [], 3000)
        print("VIVO", argv[1], "si" if r else "NO-RESPONDE")
    except OSError as e:
        print("VIVO", argv[1], "error", e)
'''


@pytest.mark.parametrize("chan", ["config", "events", "uc", "net"])
def test_b1_un_cliente_que_no_lee_no_congela_ningun_servicio(chan):
    img = _image()
    add_files(img, {"/root/nolee.py": NOLEE_CANAL, "/root/vivo.py": VIVO})
    out = boot(img, ["/root/nolee.py %s 30000 &" % chan, "sleep 4", "/root/vivo.py " + chan, "sleep 8",
                     "dmesg", "halt"], timeout=200)
    assert "VIVO %s si" % chan in out, out[-2000:]
    assert "no responde al latido" not in out


@pytest.mark.parametrize("chan", ["config", "events", "uc", "net"])
def test_b2_muchas_conexiones_no_agotan_los_descriptores_de_un_servicio(chan):
    img = _image()
    prog = SVC_FDS.replace(b'chan_connect("svc")', b'chan_connect("%s")' % chan.encode())
    files = {"/root/vivo.py": VIVO}
    files.update(_attacker("fds", prog, "60 40000"))
    add_files(img, files)
    out = boot(img, _start("fds") + ["sleep 20", "/root/vivo.py " + chan, "dmesg", "halt"], timeout=300)
    assert "VIVO %s si" % chan in out, out[-2000:]
    assert "no responde al latido" not in out


PASSWD = b'''
include("/lib/auth.py")
def main(argv):
    t_end = uptime_ms() + int(argv[1])
    n = 0
    while uptime_ms() < t_end:
        auth_ask({"op": "passwd", "old": "mala", "new": "otra-clave-larga-1234"})
        n += 1
    print("PASSWD intentos", n)
'''


def test_b3_cambios_de_contrasena_fallidos_no_ocupan_authd():
    img = _image()
    add_files(img, {"/root/passwd.py": PASSWD, "/root/consulta.py": CONSULTA})
    out = boot(img, ["/root/passwd.py 12000 &", "/root/consulta.py 1000 10", "halt"], timeout=200)
    m = re.search(r"CONSULTA ok 10 mal 0 ms (\d+)", out)
    assert m, out[-2000:]
    assert int(m.group(1)) < 10 * 200 + 1500       # 10 consultas con 200 ms de pausa, sin esperas


# ------------------------------------------------------------------ B6: paquetes de terceros fuera de su sitio
_FW = b'''
def main(argv):
    try:
        write_file("/etc/pyos/firewall.rules", "entrada denegar todo\\n")
        print("B6_ESCRITO")
    except OSError as e:
        print("B6_DENEGADO", e)
'''


def test_b6_paquete_de_terceros_no_deja_configuracion_fuera_de_su_sitio(tmp_path):
    from tests.test_pypackage import build, devkey
    key, pub, k = devkey(tmp_path)
    svc = b"exec: /usr/local/bin/fw.py\nuid: 8\nrestart: no\n"
    bad = build(tmp_path, key, "fw", {"/bin/fw.py": _FW, "/etc/svc/fw.svc": svc}, issuer="editor")
    repos = build(tmp_path, key, "repo", {"/bin/r.py": _FW, "/etc/pyos/repos": b"x file:///tmp\n"})
    home = build(tmp_path, key, "casa", {"/bin/c.py": _FW, "/home/prueba/.profile": b"x\n"})
    good = build(tmp_path, key, "bueno", {"/bin/fw.py": _FW, "/opt/bueno/datos": b"1\n",
                                          "/usr/share/bueno/leeme": b"hola\n"})
    img = _image()
    add_files(img, {"/root/fw.pkg": bad, "/root/repo.pkg": repos, "/root/casa.pkg": home,
                    "/root/bueno.pkg": good})
    out = boot(img, [*elevated("pkg clave añadir dev.editor %s Editor" % pub),
                     *elevated("pkg install /root/fw.pkg"), *elevated("pkg install /root/repo.pkg"),
                     *elevated("pkg install /root/casa.pkg"), *elevated("pkg install /root/bueno.pkg"),
                     "ls /etc/svc", *elevated("svc start fw"), "sleep 2",
                     "cat /etc/pyos/firewall.rules", "halt"], timeout=300)
    assert "ruta no permitida: /etc/svc/fw.svc" in out
    assert "ruta no permitida: /etc/pyos/repos" in out
    assert "ruta no permitida: /home/prueba/.profile" in out
    assert "pkg: instalado bueno 1.0" in out
    assert "fw.svc" not in out.split("ls /etc/svc", 1)[1].split("svc start", 1)[0]
    assert "B6_ESCRITO" not in out and "entrada denegar todo" not in out


# ------------------------------------------------------------------ B7: la cuota limita también los inodos
def test_b7_la_cuota_impide_agotar_los_inodos_de_todos(tmp_path):
    import random as _r
    from pyos.kernel.errors import ENOSPC
    from tests.test_pystorage import nz, wr
    import time
    from pyos.hal.emulated import FileDisk
    from pyos.kernel.fs.buffercache import BufferCache
    from pyos.kernel.fs.pyfs import BLOCK, PyFS
    p = tmp_path / "fs.img"
    p.write_bytes(bytes(1024 * BLOCK))
    d = FileDisk(str(p))
    PyFS.format(BufferCache(d, 0, BLOCK, 1024), time.time, inode_count=256)
    fs = PyFS(BufferCache(d, 0, BLOCK, 1024, capacity=512), time.time)
    try:
        fs.set_quotas({1000: 8})
        lim = fs.inode_limit(1000)
        assert lim == 16
        made = 0
        with pytest.raises(KError) as e:
            while True:
                wr(fs, "f%d" % made, b"", 1000)
                made += 1
        assert made == lim and e.value.errno == ENOSPC and "cuota de ficheros agotada" in e.value.args[1]
        wr(fs, "root_puede", b"x", 0)                       # los demás siguen pudiendo crear
        wr(fs, "otro_puede", b"x", 1001)
        rnd = _r.Random(7)
        for i in range(300):                                # el recuento sigue al recorrido
            op = rnd.choice(["new", "del", "chown"])
            try:
                if op == "new":
                    wr(fs, "r%d" % rnd.randrange(40), b"z" * rnd.randrange(3 * BLOCK), rnd.choice([0, 1000, 1001]))
                elif op == "del":
                    fs.unlink(["r%d" % rnd.randrange(40)])
                else:
                    fs.set_owner(["r%d" % rnd.randrange(40)], uid=rnd.choice([0, 1000, 1001]))
            except KError:
                pass
            assert nz(fs.iusage) == nz(fs.scan_inodes())
            assert nz(fs.usage) == nz(fs.scan_usage())
        for i in range(lim):
            try:
                fs.unlink(["f%d" % i])
            except KError:
                pass
        wr(fs, "de_nuevo", b"", 1000)                        # al borrar, se recupera
    finally:
        d.close()
