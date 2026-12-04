"""3.0: fuente de entropía de hardware en QEMU+OVMF con el Python.efi parcheado (0002).

Tres arranques de la misma imagen, cada uno con una VM distinta:
  - «virtio»  (-device virtio-rng-pci): EFI_RNG_PROTOCOL de OVMF;
  - «rdrand»  (-cpu max): RDRAND (QEMU lo emula también sin KVM);
  - «ninguna» (CPU qemu64 y sin virtio-rng): ni una ni otra.
En los dos primeros el kernel anuncia la fuente; en el último, `usuarios cifrar` se niega sin
llegar a pedir la contraseña y no se escribe ninguna cabecera de cifrado.

    python3 tests/uefi_entropia.py [build/uefi/pyos-uefi.img]
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from uefi_smoke import VM  # noqa: E402

IMG = sys.argv[1] if len(sys.argv) > 1 else "build/uefi/pyos-uefi.img"
ANA = "ana@pyos:"
WANT = {"virtio": "entropía: fuente de hardware EFI_RNG_PROTOCOL",
        "rdrand": "entropía: fuente de hardware RDRAND",
        "ninguna": "entropía: SIN fuente de hardware"}


def answer(vm, prompt, text, timeout=900):
    vm.expect(prompt, timeout)
    vm.send(text)


def esp_has_header(disk):
    out = subprocess.run(["mdir", "-b", "-i", "%s@@1048576" % disk, "::/pyos/state"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout.decode()
    return "CRYPT.0" in out.upper()


def main():
    t0 = time.time()
    for rng in ("virtio", "rdrand", "ninguna"):
        with tempfile.TemporaryDirectory() as d:
            disk = os.path.join(d, "disk.img")
            shutil.copy(IMG, disk)
            vm = VM(disk, d, rng=rng)
            vm.expect("Esperando tu elecci")
            vm.send_raw(b"2")
            vm.expect("Modo de arranque: PyOS Term")
            answer(vm, "Nombre (min", "ana")
            answer(vm, "Contrase", "claveuno1234")
            answer(vm, "Repite", "claveuno1234")
            vm.expect(ANA, 1800)
            vm.send("usuarios cifrado")
            vm.expect(ANA, 900)
            if rng == "ninguna":
                vm.send("usuarios cifrar")
                vm.expect(ANA, 900)
            vm.monitor("system_powerdown")
            vm.expect("Sistema detenido", 600)
            vm.wait_exit()
            log = vm.log.decode("utf-8", "replace")
            assert WANT[rng] in log, (rng, "falta: " + WANT[rng])
            assert "KERNEL PANIC" not in log and "Traceback" not in log, rng
            if rng == "ninguna":
                tail = log.split("# usuarios cifrar", 1)[1]
                assert "PyOS no cifra con una clave que se podría adivinar" in tail, tail[:400]
                assert "Contraseña de ana" not in tail
                assert not esp_has_header(disk), "se escribió una cabecera de cifrado"
            else:
                assert "EXPERIMENTAL" in log.split("# usuarios cifrado", 1)[1]
            print("\n=== %s: OK (%.0f s) ===" % (rng, time.time() - t0))
    print("\n=== entropía de hardware en QEMU+OVMF: todo OK (%.0f s) ===" % (time.time() - t0))
    VM.kill_all()


if __name__ == "__main__":
    try:
        main()
    finally:
        VM.kill_all()
