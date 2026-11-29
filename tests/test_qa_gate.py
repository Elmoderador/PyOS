"""Compuerta de scripts/qa_package.py (docs/VALIDACION_ARRANQUE.md): un paquete solo dice
PREPARADO si cada imagen tiene una validación SUPERADA de esa misma imagen (mismo SHA-256)."""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENVS = {"pyos-uefi.img": "qemu-ovmf", "pyos-uefi.vdi": "virtualbox",
        "pyos-uefi.vhdx": "hyperv", "pyos-uefi.vmdk": "vmware"}


def run(out):
    r = subprocess.run([sys.executable, str(ROOT / "scripts/qa_package.py"), "estado", str(out)],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return r.returncode, (out / "LEEME-QA.md").read_text("utf-8"), (out / "VALIDACION.md").read_text("utf-8")


def record(out, env, sha, result="SUPERADA"):
    d = out / "validacion" / env
    d.mkdir(parents=True, exist_ok=True)
    (d / "registro.json").write_text(json.dumps({"resultado": result, "imagen_sha256": sha,
                                                 "hipervisor": env, "errores": []}), "utf-8")


def test_compuerta(tmp_path):
    shas = {}
    for img in ENVS:
        data = img.encode() * 100
        (tmp_path / img).write_bytes(data)
        shas[img] = hashlib.sha256(data).hexdigest()
    rc, leeme, val = run(tmp_path)
    assert rc == 2 and "NO PREPARADO" in leeme and val.count("SIN VALIDAR") == 4
    for img, env in ENVS.items():
        record(tmp_path, env, shas[img])
    record(tmp_path, "virtualbox", "0" * 64)                    # validación de OTRA imagen
    rc, leeme, val = run(tmp_path)
    assert rc == 2 and "Oracle VirtualBox (pyos-uefi.vdi): sin validar" in leeme
    assert "otra imagen" in val
    record(tmp_path, "virtualbox", shas["pyos-uefi.vdi"], "NO SUPERADA")
    rc, leeme, val = run(tmp_path)
    assert rc == 2 and "no superada" in leeme
    record(tmp_path, "virtualbox", shas["pyos-uefi.vdi"])
    rc, leeme, val = run(tmp_path)
    assert rc == 0 and "PREPARADO PARA EL QA FINAL" in leeme and "NO PREPARADO" not in leeme
    sums = (tmp_path / "SHA256SUMS").read_text()
    assert all(img in sums for img in ENVS)
