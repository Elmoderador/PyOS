"""HAL UEFI: el disco de PyOS (\\pyos\\disk.img en la FAT) tiene que llegar al disco con flush.

El driver FAT de OVMF guarda las escrituras en una caché del volumen hasta Flush()/Close()
(EnhancedFatDxe, ReadWrite.c). Aquí un fichero simulado se comporta igual: lo escrito solo pasa
al «disco» al cerrarlo. Antes de 3.0 flush() hacía solo fflush y un corte de luz se llevaba lo
guardado con sync (hallazgo de la prueba de los tres apagones en QEMU+OVMF)."""
import io
import sys
import types

import pytest

SECTOR = 512


class FirmwareFile(object):
    """Fichero abierto en la FAT del firmware: escrituras en caché hasta close()."""
    disk = {}

    def __init__(self, path, mode):
        self.path, self.closed = path, False
        self.buf = io.BytesIO(FirmwareFile.disk[path])

    def seek(self, *a):
        return self.buf.seek(*a)

    def tell(self):
        return self.buf.tell()

    def read(self, n):
        return self.buf.read(n)

    def write(self, data):
        return self.buf.write(data)

    def flush(self):                      # fflush de edk2-libc: no llega al disco
        pass

    def close(self):                      # FatClose: vacía la caché del volumen
        FirmwareFile.disk[self.path] = self.buf.getvalue()
        self.closed = True


@pytest.fixture
def uefi(monkeypatch):
    monkeypatch.setitem(sys.modules, "edk2", types.ModuleType("edk2"))
    sys.modules.pop("pyos.hal.uefi", None)
    from pyos.hal import uefi as mod
    monkeypatch.setattr(mod, "open", FirmwareFile, raising=False)
    FirmwareFile.disk = {"disk.img": bytes(8 * SECTOR)}
    yield mod
    sys.modules.pop("pyos.hal.uefi", None)


def test_flush_lleva_lo_escrito_al_disco_y_el_fichero_sigue_abierto(uefi):
    d = uefi.FatFileDisk("disk.img")
    d.write(3, b"\xAB" * SECTOR)
    assert FirmwareFile.disk["disk.img"][3 * SECTOR] == 0       # aún en la caché del firmware
    d.flush()
    assert FirmwareFile.disk["disk.img"][3 * SECTOR:4 * SECTOR] == b"\xAB" * SECTOR
    assert d.reopens == 1 and not d._f.closed
    d.write(4, b"\xCD" * SECTOR)                                 # sigue funcionando
    assert d.read(3, 2) == b"\xAB" * SECTOR + b"\xCD" * SECTOR
    d.close()
    assert FirmwareFile.disk["disk.img"][4 * SECTOR] == 0xCD
