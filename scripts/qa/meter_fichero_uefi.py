#!/usr/bin/env python3
"""QA (4.0.0): mete un fichero en el volumen de DATOS de una imagen UEFI de PyOS apagada, por
ejemplo el .ucb de una actualización en una COPIA de la imagen publicada de la versión anterior,
para probar `elevar uc importar` en VirtualBox sin red ni GitHub.

    python3 scripts/qa/meter_fichero_uefi.py --codigo <código de la versión de la IMAGEN> \\
        <copia.img> /root/up.ucb <pyos-update-vX.ucb>

--codigo: carpeta con el código fuente de la MISMA versión que la imagen (p. ej. PyOS-v3.1.0
para una imagen 3.1.0): se escribe con su propio PyFS. Necesita mtools (sudo apt install mtools).
Nunca uses la imagen que vas a publicar: trabaja siempre sobre una copia.
"""
import argparse, os, struct, subprocess, sys, tempfile, uuid

ESP_GUID = uuid.UUID("C12A7328-F81F-11D2-BA4B-00A0C93EC93B")


def esp_offset(img):
    with open(img, "rb") as f:
        f.seek(512)
        hdr = f.read(92)
        if hdr[:8] != b"EFI PART":
            raise SystemExit("%s: sin tabla GPT; ¿es una imagen UEFI de PyOS descomprimida?" % img)
        lba, n, size = struct.unpack_from("<QII", hdr, 72)
        f.seek(lba * 512)
        for i in range(n):
            e = f.read(size)
            if uuid.UUID(bytes_le=e[:16]) == ESP_GUID:
                return struct.unpack_from("<Q", e, 32)[0] * 512
    raise SystemExit("%s: no hay partición EFI" % img)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--codigo", required=True)
    ap.add_argument("imagen"); ap.add_argument("destino"); ap.add_argument("fichero")
    a = ap.parse_args()
    sys.path.insert(0, os.path.abspath(a.codigo))
    from pyos.tools.mkuefi import add_data_files
    target = "%s@@%d" % (a.imagen, esp_offset(a.imagen))
    data = open(a.fichero, "rb").read()
    with tempfile.TemporaryDirectory() as d:
        disk = os.path.join(d, "disk.img")
        subprocess.run(["mcopy", "-n", "-i", target, "::/pyos/disk.img", disk], check=True)
        add_data_files(disk, {a.destino: data})
        subprocess.run(["mcopy", "-o", "-n", "-i", target, disk, "::/pyos/disk.img"], check=True)
    print("ok: %s (%d bytes) en %s" % (a.destino, len(data), a.imagen))


if __name__ == "__main__":
    main()
