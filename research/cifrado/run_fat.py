"""Ejecuta fat_residuos.py en Python.efi (QEMU+OVMF) y busca las marcas viejas en la FAT."""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ESP_SRC = os.path.join(os.path.dirname(os.path.dirname(HERE)), "build/uefi/work/esp/EFI")
d = tempfile.mkdtemp()
tree = os.path.join(d, "esp")
os.makedirs(tree)
shutil.copytree(ESP_SRC, os.path.join(tree, "EFI"))
shutil.copy(os.path.join(HERE, "fat_residuos.py"), tree)
open(os.path.join(tree, "startup.nsh"), "wb").write(
    b"@echo -off\r\nfs0:\r\ncd \\\r\n\\EFI\\Tools\\Python.efi fat_residuos.py\r\nreset -s\r\n")
fat = os.path.join(d, "esp.fat")
open(fat, "wb").truncate(200 << 20)
subprocess.run(["mkfs.vfat", "-F", "32", fat], check=True, stdout=subprocess.DEVNULL)
subprocess.run(["mcopy", "-s", "-i", fat] + [os.path.join(tree, x) for x in os.listdir(tree)] + ["::/"],
               check=True)
shutil.copy("/usr/share/OVMF/OVMF_VARS_4M.fd", os.path.join(d, "vars.fd"))
subprocess.run(["qemu-system-x86_64", "-m", "512", "-display", "none",
                "-drive", "if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd",
                "-drive", "if=pflash,format=raw,file=" + os.path.join(d, "vars.fd"),
                "-drive", "file=%s,format=raw" % fat, "-serial", "file:" + os.path.join(d, "s.log"),
                "-no-reboot"], timeout=1800, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
assert b"FIN" in open(os.path.join(d, "s.log"), "rb").read(), "no terminó"
raw = open(fat, "rb").read()
import hashlib
for label in ("viejo-truncado", "nuevo-truncado", "viejo-en-su-sitio", "nuevo-en-su-sitio"):
    tag = hashlib.sha256(label.encode()).hexdigest()[:32].encode()
    print("%-18s %s" % (label, "ESTÁ en la imagen" if tag in raw else "no está"))
