"""4.0.0, fase 5 (PySecurity 4.0): políticas por aplicación (techo de capacidades que aplica el
kernel), fichero de políticas inseguro ignorado, y authd ya no se queda bloqueado por un cliente
que conecta y no envía nada."""
from pyos.hal.emulated import elevated
from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_sec import boot
from pyos.kernel import caps

CAPAS = b'''
def main(argv):
    print("CAPAS", argv[0], sorted(c for c in _check(syscall(99, 0)) if c in ("net.admin", "net.bind", "config")))
'''


def test_parse_apppolicy():
    p = caps.parse_apppolicy("# c\n/bin/a.py max=-\n/bin/b.py max=net.bind,inventada,config\n"
                             "/sbin/authd.py max=-\nrelativa max=-\n/bin/c.py sin-max\n")
    assert p == {"/bin/a.py": frozenset(), "/bin/b.py": frozenset(["net.bind", "config"])}


def test_el_kernel_aplica_el_techo_de_capacidades_por_aplicacion():
    img = _image()
    add_files(img, {"/root/libre.py": CAPAS, "/root/nada.py": CAPAS, "/root/solo_bind.py": CAPAS,
                    "/etc/pyos/apps.policy": b"/root/nada.py max=-\n/root/solo_bind.py max=net.bind\n"})
    out = boot(img, [*elevated("-c net.admin,net.bind,config /root/libre.py"),
                     *elevated("-c net.admin,net.bind,config /root/nada.py"),
                     *elevated("-c net.admin,net.bind,config /root/solo_bind.py"),
                     "dmesg", "halt"], timeout=180)
    assert "CAPAS /root/libre.py ['config', 'net.admin', 'net.bind']" in out
    assert "CAPAS /root/nada.py []" in out
    assert "CAPAS /root/solo_bind.py ['net.bind']" in out
    assert "seguridad: 2 políticas por aplicación" in out


def test_un_fichero_de_politicas_que_otros_pueden_escribir_se_ignora():
    img = _image()
    add_files(img, {"/root/nada.py": CAPAS, "/etc/pyos/apps.policy": b"/root/nada.py max=-\n"})
    out = boot(img, [*elevated("-c fs.admin /bin/chmod.py 666 /etc/pyos/apps.policy"),
                     *elevated("-c net.admin /root/nada.py"), "dmesg", "halt"], timeout=180)
    assert "CAPAS /root/nada.py ['net.admin']" in out
    assert "no es solo de root; políticas por aplicación ignoradas" in out


SILENCIO = b'''
include("/lib/chan.py")

def main(argv):
    fd = chan_connect("auth")          # conecta y no envia nada
    sleep_ms(8000)
'''

CONSULTA = b'''
include("/lib/chan.py")
include("/lib/svcapi.py")

def main(argv):
    sleep_ms(300)
    t0 = uptime_ms()
    r = svc_call("auth", "users")
    print("AUTH_MS", uptime_ms() - t0, "usuarios" if "users" in r else "?")
'''


def test_authd_no_se_bloquea_por_un_cliente_mudo():
    img = _image()
    add_files(img, {"/root/silencio.py": SILENCIO, "/root/consulta.py": CONSULTA})
    out = boot(img, ["/root/silencio.py &", "/root/consulta.py", "sleep 3", "dmesg", "halt"], timeout=180)
    import re
    m = re.search(r"AUTH_MS (\d+) usuarios", out)
    assert m, out[-2000:]
    # 4.0.0 (auditoría, A2): authd atiende varias conexiones a la vez; el mudo ya no retrasa a
    # nadie (antes la cota era 4000 ms: los 2 s de RECV_MS más margen)
    assert int(m.group(1)) < 1000
    assert "conectó y no envió nada en 2000 ms" in out
