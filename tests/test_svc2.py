"""svc2: supervisor de servicios (/sbin/svcd.py) en PyOS arrancado."""

from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_sec import boot
from pyos.hal.emulated import elevated  # noqa: E402


def svc(name, exec_, extra=""):
    return ("name: %s\nexec: %s\n%sdescription: prueba\n" % (name, exec_, extra)).encode()


FILES = {
    "/bin/falla.py": b"def main(argv):\n    sleep_ms(50)\n    exit(3)\n",
    "/bin/acaba.py": b"def main(argv):\n    exit(0)\n",
    "/bin/terco.py": (b"def main(argv):\n    signal(SIGTERM, 'ignore')\n"
                      b"    while True:\n        sleep_ms(100)\n"),
    "/bin/glot.py": (b"def main(argv):\n    l = []\n    while True:\n"
                     b"        l.append(bytes(1 << 20))\n        sleep_ms(1)\n"),
    "/bin/cliente.py": (b"include('/lib/events.py')\n\ndef main(argv):\n"
                        b"    bus = ev_connect()\n    while True:\n        sleep_ms(1000)\n"),
    "/bin/mira.py": (b"include('/lib/events.py')\n\ndef main(argv):\n"
                     b"    bus = ev_connect()\n    ev_subscribe(bus, ['sys.service.'])\n"
                     b"    pid = spawn('/sbin/svc.py', ['svc', 'start', 'acaba'])\n"
                     b"    waitpid(pid)\n"
                     b"    for _ in range(2):\n        ev = ev_next(bus, 3000)\n"
                     b"        print('EV', ev['topic'], ev['data']['name'])\n"),
    "/etc/svc/falla.svc": svc("falla", "/bin/falla.py", "restart: on-failure\n"),
    "/etc/svc/acaba.svc": svc("acaba", "/bin/acaba.py", "restart: on-failure\n"),
    "/etc/svc/terco.svc": svc("terco", "/bin/terco.py"),
    "/etc/svc/glot.svc": svc("glot", "/bin/glot.py", "mem: 8\n"),
    "/etc/svc/cliente.svc": svc("cliente", "/bin/cliente.py", "requires: eventd\n"),
    "/etc/svc/roto.svc": svc("roto", "/bin/x.py", "restart: a-veces\n"),
}


def _list(out, after):
    """Estado de cada servicio en el primer 'svc list' tras `after`."""
    block = out.split(after, 1)[1].split("SERVICIO", 1)[1].split("prueba@pyos:", 1)[0]
    rows = {}
    for line in block.splitlines()[1:]:
        f = line.split()
        if len(f) >= 4:
            rows[f[0]] = (f[1], f[3])
    return rows


def test_reinicio_con_espera_creciente_y_sin_reinicio_si_acaba_bien():
    img = _image()
    add_files(img, FILES)
    out = boot(img, [*elevated("svc start falla"), *elevated("svc start acaba"), "sleep 3.6", "svc list",
                     *elevated("svc stop falla"), "sleep 2.5", "svc list", "halt"], timeout=120)
    first = _list(out, "sleep 3.6")
    # falla sale con 3 a los ~50 ms; se reinicia a 1 s y a 3 s (espera 1 s, luego 2 s)
    assert first["falla"][1] == "2/on-failure", first
    assert first["acaba"] == ("parado", "0/on-failure")      # salió con 0: no se reinicia
    later = _list(out, "sleep 2.5")
    assert later["falla"][0] in ("parado", "fallido") and later["falla"][1] == "2/on-failure"


def test_dependencias_listas_antes_de_arrancar():
    img = _image()
    add_files(img, FILES)
    out = boot(img, [*elevated("svc start cliente"), "svc list", "cat /var/log/cliente.log", "halt"],
               timeout=120)
    i_ev, i_cl = out.index("svc: eventd arrancado"), out.index("svc: cliente arrancado")
    assert i_ev < i_cl
    rows = _list(out, "svc start cliente")
    assert rows["eventd"][0].startswith("activo:") and rows["cliente"][0].startswith("activo:")
    assert "Traceback" not in out                 # el cliente pudo conectar con eventd


def test_limite_de_memoria_parada_forzosa_y_eventos():
    img = _image()
    add_files(img, FILES)
    out = boot(img, [*elevated("svc start glot"), "sleep 1.5", *elevated("svc start terco"), *elevated("svc stop terco"),
                     "sleep 3.6", "svc list", *elevated("svc start eventd"), *elevated("-c svc.admin mira"), *elevated("svc start roto"),
                     "cat /var/log/glot.log", "halt"], timeout=120)
    assert "cuota de memoria del proceso agotada (8 MB)" in out    # mem: 8 aplicado
    rows = _list(out, "sleep 3.6")
    assert rows["glot"][0] == "fallido"
    assert rows["terco"][0] == "parado"           # ignoraba SIGTERM: SIGKILL tras la gracia
    assert "EV sys.service.started acaba" in out and "EV sys.service.stopped acaba" in out
    assert "servicio desconocido o mal definido: roto" in out
