"""poll() y httpd concurrente (1.0.2): varias conexiones a la vez, sin que un cliente que no
envía nada retrase a los demás."""
import json
import re

from tests.secbench import _image, a_httpd_latencia
from tests.sysfuzz import add_files
from tests.test_sec import boot
from pyos.hal.emulated import elevated  # noqa: E402

POLLT = b'''
def main(argv):
    r, w = pipe()
    t0 = uptime_ms()
    print("vacio", poll([r], [], 200), uptime_ms() - t0 >= 150)      # plazo sin datos
    print("escribible", poll([], [w], 0))
    write(w, b"hola")
    print("legible", poll([r], [w], 1000))
    print("consulta", poll([r], [], 0))
    pid = fork()
    if pid == 0:
        sleep_ms(100)
        write(w, b"x")
        exit(0)
    read(r, 100)
    t0 = uptime_ms()
    rd, wr = poll([r], [], 5000)                                     # despierta con el hijo
    print("despierta", rd == [r], uptime_ms() - t0 < 1000)
    waitpid(pid)
    s = socket("tcp")
    bind(s, 8081)
    listen(s, 4)
    c = socket("tcp")
    connect(c, "127.0.0.1", 8081)
    print("accept listo", poll([s], [], 1000)[0] == [s])
    try:
        poll(list(range(100)), [], 0)
    except OSError as e:
        print("demasiados", e.errno)
    try:
        poll([50], [], 0)
    except OSError as e:
        print("fd malo", e.errno)
'''


def test_poll():
    img = _image()
    add_files(img, {"/bin/pollt.py": POLLT})
    out = boot(img, ["pollt", "halt"], timeout=60)
    assert "vacio ([], []) True" in out
    assert "escribible ([], [" in out and "legible ([" in out
    assert "despierta True True" in out
    assert "accept listo True" in out
    assert "demasiados 22" in out and "fd malo 9" in out


def test_httpd_atiende_con_slowloris_de_40_conexiones():
    d = a_httpd_latencia(40, 20)
    assert d["servidas"] == 20, d
    assert d["max_ms"] < 500, d                  # en la 1.0.1, cada atacante sumaba 10 s


def test_httpd_sigue_cortando_a_los_que_no_envian():
    img = _image()
    add_files(img, {"/bin/slow1.py": b'def main(argv):\n    s = socket("tcp")\n    connect(s, "127.0.0.1", 80)\n    print("slow1: r=%r" % (read(s, 10),))\n'})
    out = boot(img, [*elevated("svc start httpd"), "sleep 0.5", "slow1", "cat /var/log/messages", "halt"], timeout=60)
    assert "slow1: r=b''" in out                 # cerrada por el servidor tras su plazo
