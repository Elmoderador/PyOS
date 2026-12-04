"""Ejecuta bench_uefi.py dentro de Python.efi en QEMU+OVMF y guarda las medidas.
uso: python3 research/cifrado/run_qemu.py [salida.json]
Necesita build/uefi/work/esp (de `python -m pyos.tools.mkuefi build/uefi`), qemu y OVMF."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
ESP_SRC = os.path.join(REPO, "build/uefi/work/esp/EFI")
OVMF = "/usr/share/OVMF/OVMF_CODE_4M.fd"
VARS = "/usr/share/OVMF/OVMF_VARS_4M.fd"
FILES = [os.path.join(HERE, f) for f in ("bench_uefi.py", "aes_puro.py", "ascon_ref_v12.py")] + [
    os.path.join(REPO, "pyos/kernel/crypto/chacha.py"),
    os.path.join(REPO, "pyos/kernel/crypto/volcrypt.py")]


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main(out):
    d = tempfile.mkdtemp()
    tree = os.path.join(d, "esp")
    os.makedirs(tree)
    shutil.copytree(ESP_SRC, os.path.join(tree, "EFI"))
    for f in FILES:
        shutil.copy(f, tree)
    with open(os.path.join(tree, "startup.nsh"), "wb") as f:
        f.write(b"@echo -off\r\nfs0:\r\ncd \\\r\n\\EFI\\Tools\\Python.efi bench_uefi.py\r\nreset -s\r\n")
    fat = os.path.join(d, "esp.fat")
    with open(fat, "wb") as f:
        f.truncate(200 << 20)
    subprocess.run(["mkfs.vfat", "-F", "32", fat], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["mcopy", "-s", "-i", fat] + [os.path.join(tree, x) for x in os.listdir(tree)] +
                   ["::/"], check=True)
    shutil.copy(VARS, os.path.join(d, "vars.fd"))
    ser = os.path.join(d, "ser.log")
    qemu = ["qemu-system-x86_64", "-m", "512", "-display", "none",
            "-drive", "if=pflash,format=raw,readonly=on,file=" + OVMF,
            "-drive", "if=pflash,format=raw,file=" + os.path.join(d, "vars.fd"),
            "-drive", "file=%s,format=raw" % fat, "-serial", "file:" + ser, "-no-reboot"]
    kvm = os.path.exists("/dev/kvm")
    if kvm:
        qemu.append("-enable-kvm")
    subprocess.run(qemu, timeout=3600, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    text = open(ser, "rb").read().decode("utf-8", "replace")
    text = re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", text)
    res = dict(m.groups() for m in re.finditer(r"^R (\S+) (.*?)\s*$", text, re.M))
    if "FIN" not in text:
        raise SystemExit("la medida no terminó:\n" + text[-3000:])
    env = {"qemu": subprocess.run(["qemu-system-x86_64", "--version"], stdout=subprocess.PIPE)
           .stdout.decode().splitlines()[0], "kvm": kvm, "ovmf_code_sha256": sha(OVMF),
           "python_efi_sha256": sha(os.path.join(ESP_SRC, "Tools/Python.efi")),
           "ficheros_sha256": {os.path.basename(f): sha(f) for f in FILES}}
    json.dump({"entorno": env, "medidas": res}, open(out, "w"), indent=1, sort_keys=True)
    print(json.dumps(res, indent=1, sort_keys=True))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "medidas_uefi.json"))
