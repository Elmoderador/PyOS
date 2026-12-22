"""PyOS 3.0 en QEMU+OVMF: corte de luz MIENTRAS se cifra el volumen de datos (las tandas van a la
FAT de la ESP) y otro durante la petición de contraseña. Al volver: se abre con la contraseña,
termina de cifrar y lo escrito antes sigue entero, tanto lo guardado con sync como lo escrito
sin sync (escritura periódica). El control con una imagen 2.x está en tests/control_2x/.
uso: python3 tests/uefi_cifrado_cortes.py [build/uefi/pyos-uefi.img]"""
import os
import re
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from uefi_smoke import VM, SELECTOR, TERM_MODE, HALTED, seen  # noqa: E402
import uefi_smoke as us_  # noqa: E402

IMG = sys.argv[1] if len(sys.argv) > 1 else "build/uefi/pyos-uefi.img"
ANA = "ana@pyos:/home/ana# "
REC = re.compile(r"\b([A-Z2-9]{5}(?:-[A-Z2-9]{5}){4})\b")
NOTE = "nota-escrita-antes-del-corte-0123456789"
NOSYNC = "escrita-sin-sync-antes-del-corte-9876543210"


def answer(vm, prompt, text, timeout=900):
    vm.expect(prompt, timeout)
    vm.send(text)


def cut(vm):
    vm.monitor("quit")                      # QEMU se para en seco: como quitar el enchufe
    vm.p.wait(60)


RNG = os.environ.get("PYOS_QEMU_RNG", "rdrand")      # 3.0: esta prueba usa RDRAND (uefi_v3, EFI_RNG)


def boot(disk, d):
    vm = VM(disk, d, rng=RNG)
    vm.expect(SELECTOR)
    vm.send_raw(b"2")
    vm.expect(TERM_MODE)
    return vm


def main():
    t0 = time.time()
    with tempfile.TemporaryDirectory() as d:
        disk = os.path.join(d, "disk.img")
        shutil.copy(IMG, disk)
        us_.spanish(disk)        # 5.0.0: estos textos se comprueban en castellano
        vm = boot(disk, d)
        answer(vm, us_.ACCOUNT_NAME, "ana")
        answer(vm, us_.PASSWORD, "claveuno1234")
        answer(vm, us_.REPEAT, "claveuno1234")
        vm.expect(ANA, 1800)
        vm.send("usuarios cifrar")                       # 3.0: opcional, a mano
        answer(vm, us_.PASSWORD, "claveuno1234")
        vm.expect("escribe su primer grupo", 1800)
        vm.send(REC.findall(vm.log.decode("utf-8", "replace"))[-1][:5])
        vm.expect(ANA, 900)
        vm.send("echo %s > /home/ana/nota.txt" % NOTE)
        vm.expect(ANA, 900)
        vm.send("sync")
        vm.expect(ANA, 900)
        vm.send("echo %s > /home/ana/sinsync.txt" % NOSYNC)    # sin sync: la escritura periódica
        vm.expect(ANA, 900)
        while True:                         # hasta que lleve algo cifrado (pero no todo)
            vm.send("usuarios cifrado")
            vm.expect(ANA, 900)
            m = re.findall(r"Cifrando los datos: (\d+)%", vm.log.decode("utf-8", "replace"))
            if m and int(m[-1]) >= 10:
                break
            vm.pause(20)
        pct = int(m[-1])
        cut(vm)
        print("\n=== corte 1 con el %d %% cifrado, tras %.0f s ===" % (pct, time.time() - t0))

        vm = boot(disk, d)                  # corte 2: en la petición de contraseña
        vm.expect("Contraseña o clave: ", 900)
        cut(vm)
        print("\n=== corte 2 en la petición de contraseña ===")

        vm = boot(disk, d)
        answer(vm, "Contraseña o clave: ", "claveuno1234")
        vm.expect(("crypt: data volume open (convirtiendo", "cifrado: volumen de datos abierto (convirtiendo"), 900)
        answer(vm, us_.USER, "ana")
        answer(vm, us_.PASSWORD, "claveuno1234")
        vm.expect(ANA, 900)
        if not seen(vm.log, (b"data volume fully encrypted", b"volumen de datos cifrado entero")):
            vm.expect(("data volume fully encrypted", "volumen de datos cifrado entero"), 5400)
        vm.send("cat /home/ana/nota.txt")
        vm.expect(ANA, 900)
        vm.send("cat /home/ana/sinsync.txt")
        vm.expect(ANA, 900)
        vm.send("usuarios cifrado")
        vm.expect(ANA, 900)
        vm.monitor("system_powerdown")
        vm.expect(HALTED, 600)
        vm.wait_exit()
        log = vm.log.decode("utf-8", "replace")
        assert NOTE in log.rsplit("cat /home/ana/nota.txt", 1)[1], "la nota no está entera"
        assert NOSYNC in log.rsplit("cat /home/ana/sinsync.txt", 1)[1], "se perdió lo escrito sin sync"
        assert "Los datos de este equipo están cifrados" in log.rsplit("usuarios cifrado", 1)[1]
        assert "KERNEL PANIC" not in log
        assert seen(log, tuple(t % ("RDRAND" if RNG == "rdrand" else "EFI_RNG_PROTOCOL")
                           for t in ("entropy: hardware source %s", "entropía: fuente de hardware %s")))
        fsck = [l for l in log.splitlines() if "fsck: {" in l]
        assert all("'errors': 0" in l for l in fsck), fsck
        with open(disk, "rb") as f:         # el disco entero: la nota no aparece en claro
            data = f.read()
        assert NOTE.encode() not in data and NOSYNC.encode() not in data, "texto en claro en el disco"
        print("\n=== cortes durante el cifrado en QEMU+OVMF: todo OK (%.0f s) ===" % (time.time() - t0))
    VM.kill_all()


if __name__ == "__main__":
    try:
        main()
    finally:
        VM.kill_all()
