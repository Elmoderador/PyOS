"""PyOS 3.0 en el sistema arrancado: primera cuenta, login, invitado, aislamiento entre
sesiones, elevación (aprobada, rechazada, programa que no es del sistema), modo recuperación y
migración repetible de los datos de una 2.x. Todo por la consola, como lo haría una persona."""
import os
import tempfile
import time

from pyos.__main__ import run_machine
from pyos.hal.emulated import Expect, ScriptConsole
from pyos.kernel.fs.pyfs import PyFS
from pyos.tools import mkimage
from tests.sysfuzz import add_files

MEM = 16 << 20


def image(account=False, size_mb=8):
    p = os.path.join(tempfile.mkdtemp(), "pyos.img")
    mkimage.build(p, size_mb=size_mb, account=account)
    return p


def boot(img, steps, timeout=60, reboots=1, prompt=b"# ", mode=None):
    con = ScriptConsole(steps, timeout=timeout, prompt=prompt)
    kw = {"mode": mode} if mode else {}
    rc = run_machine(img, MEM, lambda: con, max_reboots=reboots, **kw)
    return rc, con.transcript


def first_account(name="ana", pw="claveuno1234"):
    return [Expect("Nombre (min", name + "\r"), Expect("Contrase", pw + "\r"),
            Expect("Repite", pw + "\r")]          # 3.0: ya no cifra sola (opcional)


def login(name, pw):
    return [Expect("Usuario: ", name + "\r"), Expect("Contrase", pw + "\r")]


def with_fs(img, fn):
    disk = mkimage.DiskController(img)
    try:
        fs = PyFS(mkimage._mount(disk, "claveuno1234", partial=True), time.time)
        r = fn(fs)
        fs.unmount()
        return r
    finally:
        disk.close()


def test_primera_cuenta_se_queda_los_datos_de_la_2x_y_login():
    img = image()
    add_files(img, {"/root/notas.txt": b"mis cosas de la 2.x\n"})
    # primer arranque: no hay cuentas -> crear la de administrador, que entra directamente
    steps = first_account() + [
        "usuarios yo", "cat /root/notas.txt", "ls -l /", "echo nuevo > /root/b.txt", "exit"]
    steps += login("ana", "mal") + login("ana", "claveuno1234") + ["pysecurity sucesos", "halt"]
    rc, out = boot(img, steps, prompt=b"ana@pyos:/root# ")
    assert "Bienvenido a PyOS. Aún no hay ninguna cuenta." in out and "PyOS 3.0" not in out and "Tus ficheros de /root" in out
    assert "uid 1000 · sesión" in out and "capacidades: ipc.register:*, lx, power" in out
    assert "mis cosas de la 2.x" in out
    assert "root/   drwx------ uid 1000" in out                 # /root es de ana, 700
    assert "tmp/   drwxrwxrwt uid 0" in out
    assert "usuario o contraseña incorrectos" in out
    ev = out.split("# pysecurity sucesos", 1)[1]
    assert "primera cuenta creada: ana" in ev
    assert "contraseña fallida" in ev and "sesión abierta: ana" in ev and "sesión cerrada: ana" in ev
    users = with_fs(img, lambda fs: fs.stat(["etc", "pyos", "users"]))
    assert users["uid"] == 0 and users["perm"] == 0o600 and not users["legacy"]
    text = with_fs(img, lambda fs: fs.read(fs._walk(["etc", "pyos", "users"]), 0, 4096))
    assert text.startswith(b"PYOSUSERS 1\nana:1000:admin:pbkdf2-sha256$600000$")
    assert b"claveuno1234" not in text


def test_aislamiento_entre_cuentas_y_sesiones():
    img = image(account=("ana", "claveuno1234"))
    spy = b'''
def main(argv):
    for p in argv[1:]:
        try:
            print("LEE", p, read_file(p)[:20])
        except OSError as e:
            print("NO", p, e.args[0])
    try:
        kill(1, 15)
    except OSError as e:
        print("KILL", e.args[0])
    for p in ("/dev/hda",):
        try:
            open(p)
            print("ABRE", p)
        except OSError as e:
            print("NO", p, e.args[0])
'''
    add_files(img, {"/bin/espia.py": spy})
    # ana (entrada automática) crea a luis con su contraseña de administradora
    steps = ["usuarios crear luis", Expect("nueva", "clavedos1234\r"), Expect("Rep", "clavedos1234\r"),
             Expect("Contrase", "claveuno1234\r"), "echo secreto > /root/privado.txt", "usuarios",
             "ls -l /home", "halt"]
    rc, out = boot(img, steps)
    assert "cuenta luis creada (uid 1001, carpeta /home/luis)" in out
    assert "luis/   drwx------ uid 1001" in out
    # sin entrada automática: luis entra con su contraseña y no ve lo de ana
    with_fs(img, lambda fs: fs.unlink(["etc", "pyos", "autologin"]))
    steps = login("luis", "clavedos1234") + ["espia /root/privado.txt /etc/pyos/users /home/luis",
                                         "echo mio > /home/luis/a", "cat /home/luis/a",
                                         "echo x > /etc/motd", "halt"]
    rc, out = boot(img, steps, prompt=b"luis@pyos:/home/luis# ")
    assert "NO /root/privado.txt 13" in out and "NO /etc/pyos/users 13" in out
    assert "KILL 1" in out and "NO /dev/hda 13" in out
    assert "\nmio" in out
    after = out.split("echo x > /etc/motd", 1)[1]
    assert "sh: Permission denied" in after and "seg: denegado uid=1001" in after


def test_elevar_programa_ajeno_avisa_y_tres_fallos_cancelan():
    img = image(account=("ana", "claveuno1234"))
    add_files(img, {"/root/mio.py": b'include("/lib/caps.py")\ndef main(argv):\n    print("CAPS", " ".join(cap_get()))\n'})
    steps = ["elevar -c net.admin /root/mio.py", Expect("Contrase", "claveuno1234\r"),
             "elevar -c update.commit uc estado",
             # 4.0.0: se espera a la petición («Contraseña de ana: »), no a «Contraseña incorrecta.»:
             # lo tecleado antes de que aparezca la petición se descarta (secureui._drain)
             "elevar -c config conf set uc.auto no", Expect("Contraseña de ana: ", "a\r"),
             Expect("Contraseña de ana: ", "b\r"), Expect("Contraseña de ana: ", "c\r"), "pysecurity alertas", "elevar -c audit pysecurity sucesos 5",
             Expect("Contrase", "claveuno1234\r"), "halt"]
    rc, out = boot(img, steps, timeout=90)
    first = out.split("# elevar -c net.admin /root/mio.py", 1)[1]
    assert "No es un programa del sistema" in first
    assert "net.admin" in first.split("CAPS", 1)[1].split("\n")[0]
    assert "no se pueden conceder: update.commit" in out
    third = out.split("# elevar -c config conf set uc.auto no", 1)[1]
    assert third.count("Contraseña incorrecta.") == 3 and "elevar: permiso denegado" in third
    assert "3 contraseñas fallidas" in out.split("# pysecurity alertas", 1)[1]
    last = out.split("# elevar -c audit pysecurity sucesos 5", 1)[1]
    assert "elevación rechazada" in last and "contraseña fallida" in last


def test_invitado_y_su_carpeta_se_borra():
    img = image(account=("ana", "claveuno1234"))
    with_fs(img, lambda fs: fs.unlink(["etc", "pyos", "autologin"]))
    add_files(img, {"/etc/pyos.conf": b"[sesion]\ninvitado = si\n"})
    steps = login("invitado", "") + ["usuarios yo", "echo hola > nota.txt", "pwd", "exit"] + \
        login("ana", "claveuno1234") + ["ls -l /home", "halt"]
    rc, out = boot(img, steps, prompt=b"@pyos:")
    assert "uid 60000" in out and "/home/.invitado-60000" in out
    assert ".invitado-60000" not in out.split("# ls -l /home", 1)[1].split("@pyos", 1)[0]


def test_migracion_repetible_tras_volver_a_una_2x():
    """Un kernel 2.x pone a cero la extensión de propietario al reescribir un inodo: ese
    fichero se lee como heredado (uid 0, 644) y authd lo devuelve a su dueño en el arranque."""
    img = image(account=("ana", "claveuno1234"))
    rc, out = boot(img, ["echo uno > /root/f.txt", "ls -l /root", "halt"])
    assert "f.txt   -rw-r--r-- uid 1000" in out

    def zero_ext(fs):                      # lo que haría la 2.0.1 al escribir el fichero
        ino = fs._walk(["root", "f.txt"])
        inode = fs.iget(ino)
        inode.uid, inode.perm = 0, None
        fs.iput(ino, inode)
    with_fs(img, zero_ext)
    st = with_fs(img, lambda fs: fs.stat(["root", "f.txt"]))
    assert st["legacy"] and st["uid"] == 0
    rc, out = boot(img, ["ls -l /root", "echo dos >> /root/f.txt", "cat /root/f.txt", "halt"])
    assert "f.txt   -rw-r--r-- uid 1000" in out and "uno\ndos" in out


def test_modo_recuperacion_restablece_la_contrasena_de_un_administrador():
    img = image(account=("ana", "claveuno1234"))
    steps = [Expect("Administrador: ", "ana\r"), Expect("nueva (m", "otraclave222\r"),
             Expect("Repite", "otraclave222\r")] + login("ana", "claveuno1234") + login("ana", "otraclave222") + \
        ["pysecurity sucesos", "halt"]
    rc, out = boot(img, steps, prompt=b"ana@pyos:/root# ", mode="recuperacion")
    assert "Modo de arranque: PyOS Term (recuperación)" in out
    assert "Contraseña cambiada" in out
    assert "usuario o contraseña incorrectos" in out                # la vieja ya no vale
    assert "contraseña de ana restablecida en el modo recuperación" in out.split("# pysecurity sucesos", 1)[1]
    # sin el modo recuperación, nadie puede pedirlo (ni un programa que hable con authd)
    add_files(img, {"/bin/pide.py": b'include("/lib/auth.py")\ndef main(a):\n'
                                    b'    print("PIDE", auth_ask({"op": "recover", "user": "ana", "password": "xxxx"}))\n'})
    rc, out = boot(img, ["pide", "halt"])
    assert "Modo recuperación" not in out and "PIDE {'error': 'no permitido'}" in out


def test_la_contrasena_tecleada_enseguida_no_se_ve_ni_se_pierde():
    """`usuarios crear`: la petición salía ANTES de poner la consola en modo crudo; lo que se
    tecleaba nada más verla se veía en pantalla (la contraseña) y la orden se quedaba colgada.
    Pasaba aproximadamente una de cada dos veces (el guion teclea en cuanto ve la petición)."""
    for i in range(6):
        img = image(account=("ana", "claveuno1234"))
        steps = ["usuarios crear luis", Expect("nueva", "clavedos1234\r"), Expect("Rep", "clavedos1234\r"),
                 Expect("Contrase", "claveuno1234\r"), "halt"]
        rc, out = boot(img, steps, timeout=30)
        assert "clavedos1234" not in out, "intento %d: la contraseña se ve en pantalla" % i
        assert "cuenta luis creada (uid 1001" in out, "intento %d: se quedó colgada" % i


def test_f2_entra_como_invitado_y_sin_activarlo_no_aparece():
    """3.1.0: con sesion.invitado = si, login ofrece «F2 · ENTRAR COMO INVITADO»; sin él, ni
    aparece ni hace nada (F2 tampoco cancela ni se escribe en el campo)."""
    img = image(account=("ana", "claveuno1234"))
    with_fs(img, lambda fs: fs.unlink(["etc", "pyos", "autologin"]))
    add_files(img, {"/etc/pyos.conf": b"[sesion]\ninvitado = si\n"})
    steps = [Expect("Usuario: ", "\x1bOQ"), "usuarios yo", "exit"] + \
        login("ana", "claveuno1234") + ["ls -l /home", "halt"]
    rc, out = boot(img, steps, prompt=b"@pyos:")
    assert ">> F2 · ENTRAR COMO INVITADO (NO SE GUARDA NADA) <<" in out
    assert "uid 60000" in out
    assert ".invitado-60000" not in out.split("# ls -l /home", 1)[1].split("@pyos", 1)[0]

    img = image(account=("ana", "claveuno1234"))
    with_fs(img, lambda fs: fs.unlink(["etc", "pyos", "autologin"]))
    steps = [Expect("Usuario: ", "\x1bOQana\r"), Expect("Contrase", "claveuno1234\r"),
             "usuarios yo", "halt"]
    rc, out = boot(img, steps, prompt=b"@pyos:")
    assert "F2 · ENTRAR COMO INVITADO" not in out
    assert "Cancelado." not in out and "uid 1000" in out      # F2 no hizo nada: entra ana


def test_net_bind_escucha_en_el_80_pero_no_configura_la_red_y_httpd_solo_la_tiene_a_ella():
    """4.0.0, fase 0: httpd tenía net.admin solo para escuchar en el puerto 80, y net.admin
    también deja reconfigurar la red (net_config). Ahora tiene net.bind, que solo deja lo
    primero."""
    img = image(account=("ana", "claveuno1234"))
    add_files(img, {
        "/root/red.py": (b'include("/lib/caps.py")\ndef main(argv):\n'
                         b'    print("CAPS", " ".join(cap_get()))\n'
                         b'    s = socket("tcp")\n'
                         b'    try:\n        bind(s, 80)\n        listen(s)\n        print("PUERTO80 ok")\n'
                         b'    except OSError as e:\n        print("PUERTO80", e.args[0])\n'
                         b'    try:\n        net_config({"ip": "10.9.9.9"})\n        print("CONFIG ok")\n'
                         b'    except OSError as e:\n        print("CONFIG", e.args[0])\n'),
        "/root/caps_httpd.py": (b'pid = read_file("/var/run/httpd.pid").decode().strip()\n'
                                b'st = read_file("/proc/" + pid + "/status").decode()\n'
                                b'print("HTTPD", [l for l in st.splitlines() if l.startswith("Caps:")][0])\n')})
    steps = ["elevar -c net.bind /root/red.py", Expect("Contrase", "claveuno1234\r"),
             "elevar -c svc.admin svc start httpd", Expect("Contrase", "claveuno1234\r"),
             "sleep 2", "python /root/caps_httpd.py", "halt"]
    rc, out = boot(img, steps, timeout=120)
    first = out.split("# elevar -c net.bind /root/red.py", 1)[1]
    caps_line = first.split("CAPS", 1)[1].split("\n")[0]
    assert "net.bind" in caps_line and "net.admin" not in caps_line
    assert "PUERTO80 ok" in first
    assert "CONFIG 1" in first or "CONFIG 13" in first                 # EPERM / EACCES
    httpd = out.split("HTTPD", 1)[1].split("\n")[0]
    assert "net.bind" in httpd and "net.admin" not in httpd
