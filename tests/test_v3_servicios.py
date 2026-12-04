"""PyOS 3.0: los servicios no corren como root (salvo authd) y la copia de /etc de una
actualización no deja leer las cuentas.

Antes: eventd, confd, logd, httpd y ucd eran uid 0, así que un fallo en cualquiera (httpd atiende
la red) daba escritura sobre todo lo de root (/etc/pyos/users, /etc/svc, /var...). Y `uc
instalar` copiaba /etc a /var/lib/uc/etc-snapshot sin dueños ni permisos: /etc/pyos/users quedaba
con 644 hasta confirmar la versión nueva, y tras una vuelta atrás /etc/pyos/users volvía con 644."""
import os
import tempfile

from pyos.__main__ import run_machine
from pyos.hal.emulated import ScriptConsole, elevated
from pyos.tools import mkimage
from tests.sysfuzz import add_files
from tests.test_uc_sys import image, update, run

MEM = 16 << 20

UIDS = b'''
def main(argv):
    for name, t in listdir("/var/run"):
        if not name.endswith(".pid"):
            continue
        pid = read_file("/var/run/" + name).decode().strip()
        try:
            st = read_file("/proc/" + pid + "/status").decode()
        except OSError:
            continue
        uid = [l.split()[1] for l in st.splitlines() if l.startswith("Uid:")][0]
        print("SERVICIO", name[:-4], "uid", uid)
'''

# Un servicio de /etc/svc que hace lo que haría un servicio comprometido.
MALO = b'''
def main(argv):
    for path in ("/etc/pyos/users", "/etc/svc/enabled", "/etc/pyos.conf", "/var/lib/uc/history",
                 "/var/log/kernel.log"):
        try:
            write_file(path, "x", append=True)
            print("MALO escribe", path)
        except OSError as e:
            print("MALO no puede", path, e)
    try:
        read_file("/etc/pyos/users")
        print("MALO lee las cuentas")
    except OSError as e:
        print("MALO no lee las cuentas", e)
    st = read_file("/proc/" + str(getpid()) + "/status").decode()
    print("MALO", [l for l in st.splitlines() if l.startswith("Uid:")][0])
'''


def boot(img, steps, timeout=180):
    con = ScriptConsole(steps, timeout=timeout)
    run_machine(img, MEM, lambda: con, max_reboots=1)
    return con.transcript


def test_cada_servicio_con_su_usuario_y_solo_lo_suyo():
    img = os.path.join(tempfile.mkdtemp(), "s.img")
    mkimage.build(img, size_mb=8)
    add_files(img, {"/tmp/uids.py": UIDS, "/usr/local/bin/malo.py": MALO,
                    "/etc/svc/malo.svc": b"name: malo\nexec: /usr/local/bin/malo.py\n"})
    out = boot(img, ["sleep 3", "/tmp/uids", *elevated("svc start httpd"), "/tmp/uids",
                     *elevated("conf set red.nombre_equipo prueba-servicios"), "conf get red.nombre_equipo",
                     "ls -l /etc/pyos.conf", "ls -l /var/log", "ls -l /var/lib", *elevated("svc start malo"),
                     "sleep 2", "cat /var/log/malo.log", "halt"])
    uids = dict(l.split()[1::2] for l in out.splitlines() if l.startswith("SERVICIO "))
    assert uids["authd"] == "0"
    assert uids["eventd"] == "3" and uids["confd"] == "4" and uids["logd"] == "5"
    assert uids["ucd"] == "7" and uids["httpd"] == "6"
    assert "prueba-servicios" in out.split("# conf get red.nombre_equipo", 1)[1].split("prueba@pyos:", 1)[0]
    assert "pyos.conf   -rw-r--r-- uid 4" in out                 # confd lo reescribe en el sitio
    assert "kernel.log   -rw-r--r-- uid 5" in out
    assert "uc/   drwxr-xr-x uid 7" in out and "notify/   drwxr-xr-x uid 3" in out
    log = out.split("# cat /var/log/malo.log", 1)[1]
    assert "MALO Uid:\t99" in log
    assert "MALO escribe" not in log and "MALO lee las cuentas" not in log
    assert log.count("MALO no puede") == 5


def test_logd_rota_sin_ser_dueno_de_var_log():
    img = os.path.join(tempfile.mkdtemp(), "l.img")
    mkimage.build(img, size_mb=8)
    add_files(img, {"/var/log/kernel.log": b"viejo\n" * 50000})       # > 256 KiB: toca rotar
    out = boot(img, ["sleep 4", "ls -l /var/log", "head -1 /var/log/kernel.log.1", "halt"])
    ls = out.split("# ls -l /var/log", 1)[1].split("prueba@pyos:", 1)[0]
    big = [l for l in ls.splitlines() if "kernel.log.1" in l][0]
    assert int(big.split()[1]) >= 300000 and "uid 5" in big
    small = [l for l in ls.splitlines() if "kernel.log " in l][0]
    assert int(small.split()[1]) < 300000 and "uid 5" in small
    assert "viejo" in out.split("# head -1 /var/log/kernel.log.1", 1)[1]
    assert "Permission denied" not in out.split("# ls -l /var/log", 1)[0].split("svc: ucd", 1)[1]


def test_confd_termina_una_escritura_cortada():
    img = os.path.join(tempfile.mkdtemp(), "c.img")
    mkimage.build(img, size_mb=8)
    add_files(img, {"/etc/pyos.conf": b"[red]\nnombre_equipo = a-med",                  # cortado
                    "/var/lib/confd/pyos.conf.nuevo":
                        b"[red]\nnombre_equipo = completo\n\n# fin de pyos.conf\n"})
    out = boot(img, ["sleep 2", "conf get red.nombre_equipo", "ls /var/lib/confd", "cat /var/log/confd.log",
                     "halt"])
    assert "se terminó de guardar una configuración que un corte dejó a medias" in out
    assert "completo" in out.split("# conf get red.nombre_equipo", 1)[1].split("prueba@pyos:", 1)[0]
    assert "pyos.conf.nuevo" not in out.split("# ls /var/lib/confd", 1)[1]


def test_confd_descarta_una_copia_a_medias():
    img = os.path.join(tempfile.mkdtemp(), "c2.img")
    mkimage.build(img, size_mb=8)
    add_files(img, {"/etc/pyos.conf": b"[red]\nnombre_equipo = bueno\n",
                    "/var/lib/confd/pyos.conf.nuevo": b"[red]\nnombre_equipo = a-me"})   # sin la marca
    out = boot(img, ["sleep 2", "conf get red.nombre_equipo", "ls /var/lib/confd", "halt"])
    assert "bueno" in out.split("# conf get red.nombre_equipo", 1)[1].split("prueba@pyos:", 1)[0]
    assert "pyos.conf.nuevo" not in out.split("# ls /var/lib/confd", 1)[1]


LIMITES = b'''
def main(argv):
    r = syscall(SYS_SPAWN, "/bin/true.py", ["true"], None, None, None, None, None, False, None,
                {"mem": 1 << 40})
    print("SUBIR", r)
    pid = syscall(SYS_SPAWN, "/bin/sleep.py", ["sleep", "1"], None, None, None, None, None, False,
                  None, {"mem": 4 << 20, "cpu": 7})
    st = read_file("/proc/%d/status" % pid).decode()
    print("BAJAR", [l for l in st.splitlines() if l.startswith(("MemQuota", "CpuLimit"))])
'''


def test_spawn_con_limites_solo_baja():
    img = os.path.join(tempfile.mkdtemp(), "k.img")
    mkimage.build(img, size_mb=8)
    add_files(img, {"/tmp/lim.py": LIMITES})
    out = boot(img, ["/tmp/lim", "halt"], timeout=60)
    assert "SUBIR -1" in out                                    # EPERM: no se sube
    assert "MemQuota:\\t4096 kB" in out and "CpuLimit:\\t7 s" in out


def test_la_copia_de_etc_de_una_prueba_no_deja_leer_las_cuentas():
    keys, img = image("uc.stable=600 uc.watchdog=900")              # se queda en prueba
    update(keys, img)
    rc, out = run(img, [*elevated("uc importar /root/up.ucb"), "ls /var/lib/uc", "reboot",
                        "sleep 2", "cat /var/lib/etc-snapshot/etc/pyos/users",
                        "cat /var/lib/uc/etc-snapshot/etc/pyos/users",
                        *elevated("-c fs.admin ls -l /var/lib/etc-snapshot/etc/pyos"),
                        "ls -l /var/lib", "halt"], reboots=3, timeout=300)
    assert "arranque de PRUEBA de PyOS 2.0.1" in out
    assert "etc-snapshot" not in out.split("# ls /var/lib/uc", 1)[1].split("prueba@pyos:", 1)[0]
    assert "pbkdf2-sha256" not in out.split("# reboot", 1)[1]
    assert "Permission denied" in out.split("# cat /var/lib/etc-snapshot/etc/pyos/users", 1)[1].split("prueba@pyos:", 1)[0]
    ls = out.split("ls -l /var/lib/etc-snapshot/etc/pyos", 1)[1].split("prueba@pyos:", 1)[0]
    assert "users   -rw------- uid 0" in ls and "autologin   -rw------- uid 0" in ls
    assert "etc-snapshot/   drwx------ uid 0" in out.rsplit("# ls -l /var/lib", 1)[1]


SONDA = b'''
include("/lib/auth.py")
OWNS = {"eventd": ["/var/lib/notify/x", "/var/run/eventd.stats"],
        "confd": ["/etc/pyos.conf", "/var/lib/confd/x"],
        "logd": ["/var/log/kernel.log", "/var/log/kernel.log.1"],
        "ucd": ["/var/lib/uc/x", "/var/lib/uc/history"],
        "root": ["/etc/pyos/users", "/etc/svc/enabled", "/etc/x", "/var/lib/x", "/var/www/x"]}


def main(argv):
    me = argv[1]
    for owner, paths in sorted(OWNS.items()):
        for p in paths:
            try:
                write_file(p, "", append=True)
                print("MATRIZ", me, "escribe", owner, p)
            except OSError:
                print("MATRIZ", me, "no-escribe", owner, p)
    try:
        read_file("/etc/pyos/users")
        print("MATRIZ", me, "lee-cuentas")
    except OSError:
        print("MATRIZ", me, "no-lee-cuentas")
    for name, t in listdir("/var/run"):
        if name.endswith(".pid") and not name.startswith("sonda"):
            pid = int(read_file("/var/run/" + name).decode().strip())
            try:
                st = read_file("/proc/%d/status" % pid).decode()
                uid = [l.split()[1] for l in st.splitlines() if l.startswith("Uid:")][0]
            except OSError:
                continue
            print("MATRIZ", me, "uid-de", name[:-4], uid)
            if int(uid) != getuid():                 # a los de otro usuario: SIGTERM
                try:
                    kill(pid, 15)
                    print("MATRIZ", me, "mata", name[:-4])
                except OSError:
                    print("MATRIZ", me, "no-mata", name[:-4])
'''


def test_matriz_de_permisos_entre_servicios():
    """Un proceso con el uid de cada servicio (como si ese servicio estuviera comprometido) solo
    escribe lo suyo, nunca las cuentas ni lo de root ni lo de los otros servicios."""
    img = os.path.join(tempfile.mkdtemp(), "m.img")
    mkimage.build(img, size_mb=8)
    files = {"/usr/local/bin/sonda.py": SONDA}
    who = {"eventd": 3, "confd": 4, "logd": 5, "httpd": 6, "ucd": 7, "otro": 99}
    for name, uid in who.items():
        files["/etc/svc/sonda%s.svc" % name] = ("name: sonda%s\nexec: /usr/local/bin/sonda.py\n"
                                                "args: %s\nuid: %d\n" % (name, name, uid)).encode()
    add_files(img, files)
    steps = ["sleep 3"]
    for name in who:
        steps += [*elevated("svc start sonda%s" % name)]
    steps += ["sleep 3"] + ["cat /var/log/sonda%s.log" % n for n in who] + ["halt"]
    out = boot(img, steps, timeout=240)
    rows = [l.split()[1:] for l in out.splitlines() if l.startswith("MATRIZ ")]
    writes = {(r[0], r[2], r[3]) for r in rows if r[1] == "escribe"}
    allowed = {("eventd", "eventd"), ("confd", "confd"), ("logd", "logd"), ("ucd", "ucd")}
    assert len([r for r in rows if r[1] in ("escribe", "no-escribe")]) == 6 * 13
    for me, owner, path in writes:
        assert (me, owner) in allowed, "%s escribe %s (%s)" % (me, path, owner)
    for me, owner in allowed:                       # y lo suyo sí (si no, el servicio no funciona)
        assert any(w[0] == me and w[1] == owner for w in writes), "%s no escribe lo suyo" % me
    assert not [r for r in rows if r[1] == "lee-cuentas"]
    assert len([r for r in rows if r[1] == "no-lee-cuentas"]) == 6
    assert not [r for r in rows if r[1] == "mata"], [r for r in rows if r[1] == "mata"]
    assert len([r for r in rows if r[1] == "no-mata" and r[2] == "authd"]) == 6
    uids = {r[2]: r[3] for r in rows if r[1] == "uid-de"}
    assert uids.get("authd") == "0" and uids.get("httpd") in (None, "6")
