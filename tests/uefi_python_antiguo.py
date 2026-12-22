"""3.0: un equipo actualizado desde la 2.0.1 por UC conserva su \\EFI\\Tools\\Python.efi (UC no
lo cambia: no es un componente). Esta prueba arranca la imagen 3.0.0 con un Python.efi SIN el
parche 0002 (PYOS_PATCH_LEVEL 1, el de la 2.0.1) en una VM que sí tiene RDRAND y virtio-rng:

  - arranca, crea la primera cuenta y abre sesión igual;
  - el kernel dice por qué no hay entropía de hardware (Python.efi anterior a la 3.0.0);
  - `usuarios cifrar` se niega y no se escribe ninguna cabecera.

    python3 tests/uefi_python_antiguo.py <imagen 3.0.0> <Python.efi con PYOS_PATCH_LEVEL 1>
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from uefi_smoke import VM, SELECTOR, TERM_MODE, HALTED  # noqa: E402
import uefi_smoke as us_  # noqa: E402

IMG, OLD_EFI = sys.argv[1], sys.argv[2]
ANA = "ana@pyos:"


def answer(vm, prompt, text, timeout=900):
    vm.expect(prompt, timeout)
    vm.send(text)


def main():
    t0 = time.time()
    with tempfile.TemporaryDirectory() as d:
        disk = os.path.join(d, "disk.img")
        shutil.copy(IMG, disk)
        us_.spanish(disk)        # 5.0.0: estos textos se comprueban en castellano
        subprocess.run(["mcopy", "-o", "-i", "%s@@1048576" % disk, OLD_EFI, "::/EFI/Tools/Python.efi"],
                       check=True)
        vm = VM(disk, d, rng="virtio")
        vm.expect(SELECTOR)
        vm.send_raw(b"2")
        vm.expect(TERM_MODE)
        answer(vm, us_.ACCOUNT_NAME, "ana")
        answer(vm, us_.PASSWORD, "claveuno1234")
        answer(vm, us_.REPEAT, "claveuno1234")
        vm.expect(ANA, 1800)
        for cmd in ("usuarios yo", "usuarios cifrado", "usuarios cifrar"):
            vm.send(cmd)
            vm.expect(ANA, 900)
        vm.monitor("system_powerdown")
        vm.expect(HALTED, 600)
        vm.wait_exit()
        log = vm.log.decode("utf-8", "replace")
        assert "el Python.efi de este equipo no lleva el parche de entropía" in log
        assert "uid 1000" in log and "KERNEL PANIC" not in log and "Traceback" not in log
        tail = log.split("# usuarios cifrar", 1)[1]
        assert "PyOS no cifra con una clave que se podría adivinar" in tail
        out = subprocess.run(["mdir", "-b", "-i", "%s@@1048576" % disk, "::/pyos/state"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout.decode()
        assert "CRYPT.0" not in out.upper(), "se escribió una cabecera de cifrado"
    print("\n=== 3.0.0 con el Python.efi de la 2.0.1: OK (%.0f s) ===" % (time.time() - t0))
    VM.kill_all()


if __name__ == "__main__":
    try:
        main()
    finally:
        VM.kill_all()
