"""Regresión de la rama 2.0 (encontrada con tests/uefi_update.py): un proceso que solo hace
syscalls rápidas nunca agotaba su presupuesto de instrucciones y el ejecutor no sondeaba las
interrupciones entre syscalls: sin temporizador ni expropiación mientras durase (4,7 s con un
bucle de getpid() en el anfitrión). La 1.0.1 no lo tenía."""
import os
import re
import tempfile

from pyos.__main__ import run_machine
from pyos.hal.emulated import ScriptConsole
from pyos.tools import mkimage
from tests.sysfuzz import add_files


def test_bucle_de_syscalls_no_deja_sin_sondeo():
    d = tempfile.mkdtemp()
    img = os.path.join(d, "s.img")
    mkimage.build(img, size_mb=8)
    add_files(img, {
        "/bin/sysloop.py": b"def main(a):\n    for i in range(200000):\n        getpid()\n"
                           b"    print('fin')\n",
        "/bin/tic.py": b"def main(a):\n    for i in range(int(a[1])):\n"
                       b"        print('tic', uptime_ms())\n        sleep_ms(100)\n"})
    con = ScriptConsole(["tic 40 &", "sysloop", "sleep 1", "cat /proc/latency", "halt"],
                        timeout=300)
    run_machine(img, 16 << 20, lambda: con, max_reboots=1)
    t = con.transcript
    assert "fin" in t
    gap = int(re.search(r"max_gap_us (\d+)", t).group(1))
    assert gap < 200000, gap
    ts = [int(x) for x in re.findall(r"tic (\d+)", t)]
    # el otro proceso sigue recibiendo CPU mientras dura el bucle (sin el arreglo: ~5 700 ms;
    # el margen es amplio porque es tiempo real del anfitrión y la batería corre en paralelo)
    assert max(b - a for a, b in zip(ts, ts[1:])) < 2000, ts
