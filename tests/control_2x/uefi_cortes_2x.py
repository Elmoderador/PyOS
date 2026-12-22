"""CONTROL para la 3.0.0: reproduce en una imagen 2.x los fallos de durabilidad que corrige la
3.0.0 (b12c942: `sync` en UEFI; 22b94c4: escritura periódica). Escribe con y sin `sync`, para
QEMU en seco y comprueba los dos ficheros. Resultado registrado (docs/qa/REGRESION_3.0.0.md):
con la imagen de la 2.0.1 falla («se perdió lo guardado con sync»); con esos dos arreglos
aplicados sobre la 2.0.1 (rama archivada v2.0.2-dev) pasa. Necesita una imagen 2.x (prompt
root@pyos, sin cuentas); la prueba equivalente para la 3.0.0 es tests/uefi_cifrado_cortes.py.
uso: python3 tests/control_2x/uefi_cortes_2x.py <imagen 2.x>"""
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from uefi_smoke import VM, SELECTOR, HALTED, seen  # noqa: E402

IMG = sys.argv[1] if len(sys.argv) > 1 else sys.exit(__doc__)
P = "root@pyos:/root# "
A = "guardado-con-sync-2x"
B = "escrito-sin-sync-2x"


def boot(disk, d):
    vm = VM(disk, d)
    vm.expect(SELECTOR)
    vm.send_raw(b"2")
    vm.expect(P, 1800)
    return vm


def run(vm, cmd):
    vm.send(cmd)
    vm.expect(P, 900)


def main():
    t0 = time.time()
    with tempfile.TemporaryDirectory() as d:
        disk = os.path.join(d, "disk.img")
        shutil.copy(IMG, disk)
        vm = boot(disk, d)
        run(vm, "echo %s > /root/a.txt" % A)
        run(vm, "sync")
        run(vm, "echo %s > /root/b.txt" % B)
        vm.pause(15)                              # > WRITEBACK_S, sin sync
        vm.monitor("quit")                        # corte: sin apagado ordenado
        vm.p.wait(60)
        print("\n=== corte tras %.0f s ===" % (time.time() - t0))
        vm = boot(disk, d)
        run(vm, "cat /root/a.txt")
        run(vm, "cat /root/b.txt")
        vm.monitor("system_powerdown")
        vm.expect(HALTED, 300)
        vm.wait_exit()
        log = vm.log.decode("utf-8", "replace")
        assert A in log.rsplit("cat /root/a.txt", 1)[1], "se perdió lo guardado con sync"
        assert B in log.rsplit("cat /root/b.txt", 1)[1], "se perdió lo escrito sin sync"
        assert seen(log, ("was not unmounted cleanly", "no se desmontó limpiamente"))
        print("\n=== 2.x: lo guardado sobrevive al corte en QEMU+OVMF (%.0f s) ===" % (time.time() - t0))


if __name__ == "__main__":
    try:
        main()
    finally:
        VM.kill_all()
