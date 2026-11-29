"""Capturas de PyOS LOOK en QEMU + OVMF con otro idioma y opciones de accesibilidad.

    python3 tests/qa/uefi_idiomas.py IMAGEN SALIDA IDIOMA [--zoom 1.5] [--contraste] [--aviso]
                                     [--ajustes]

No es una prueba de aceptación (esa es scripts/validate_boot_qemu.py): sirve para ver con los
propios ojos cómo queda la interfaz en el arranque UEFI real. Trabaja sobre una COPIA de la
imagen. Arranca en PyOS Term por la UART, deja la configuración pedida, reinicia, elige PyOS
LOOK con el teclado PS/2 y guarda SALIDA/<idioma>.png (y .ppm) cuando el escritorio está listo.
"""
import argparse
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

import tests.uefi_smoke as us  # noqa: E402
from scripts.validate_boot_qemu import ppm_to_png  # noqa: E402

PROMPT = "root@pyos:/root# "


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("imagen")
    ap.add_argument("salida")
    ap.add_argument("idioma")
    ap.add_argument("--zoom")
    ap.add_argument("--contraste", action="store_true")
    ap.add_argument("--aviso", action="store_true", help="simula que UC ha visto PyOS 2.0.1")
    ap.add_argument("--ajustes", action="store_true", help="abre Ajustes al entrar en LOOK")
    a = ap.parse_args(argv)
    os.makedirs(a.salida, exist_ok=True)
    name = a.idioma + ("-zoom" + a.zoom if a.zoom else "") + ("-contraste" if a.contraste else "")
    with tempfile.TemporaryDirectory() as d:
        disk = os.path.join(d, "disk.img")
        shutil.copy(a.imagen, disk)
        vm = us.VM(disk, d)
        try:
            vm.expect("Esperando tu elecci", 900)
            vm.send_raw(b"2")                                  # PyOS Term, por la UART
            vm.expect(PROMPT, 900)
            cmds = ["idioma " + a.idioma]
            look = []
            if a.zoom:
                look.append("zoom=" + a.zoom)
            if a.contraste:
                look.append("contraste=si")
            if a.ajustes:
                look.append("espacio=si")
                cmds.append('echo "0 Settings 40 30 720 480 -" > /etc/look.workspace')
            for line in look:
                cmds.append('echo "%s" >> /etc/look.conf' % line)
            if a.aviso:
                cmds += ['echo "available: v2.0.1" > /var/lib/uc/online',
                         'echo "last: 0" >> /var/lib/uc/online']
            cmds += ["cat /etc/pyos.conf", "cat /etc/look.conf"]
            for c in cmds:
                vm.send(c)
                vm.expect(PROMPT, 300)
            vm.send("reboot")
            vm.expect("Esperando tu elecci", 900)
            vm.pause(2)
            vm.sendkeys("1")                                   # PyOS LOOK, teclado PS/2
            vm.expect("escritorio listo", 1500)
            vm.pause(25)                                       # ventanas restauradas y aviso
            ppm = os.path.join(a.salida, name + ".ppm")
            vm.monitor("screendump " + ppm)
            vm.pause(2)
            print("\ncaptura:", ppm_to_png(ppm, ppm[:-4] + ".png"))
        finally:
            with open(os.path.join(a.salida, name + "-serie.log"), "wb") as f:
                f.write(vm.log)
            us.VM.kill_all()
    return 0


if __name__ == "__main__":
    sys.exit(main())
