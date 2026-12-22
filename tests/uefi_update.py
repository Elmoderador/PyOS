"""T-UC-11 y T-UC-13 en QEMU + OVMF (CPython 3.6.8 de edk2-libc). No forma parte de pytest.

    python tests/uefi_update.py [build/uefi-update]

Construye un disco UEFI 2.0.0 con claves de PRUEBA desechables (nunca las de publicación) y
mete en /root un paquete .ucb de la 2.0.1 firmado con esas claves. En la máquina:
  1. uc importar /root/up.ucb       (midiendo los huecos del planificador: T-UC-13)
  2. reboot -> arranque de PRUEBA de la 2.0.1 -> init la confirma
  3. uc estado / novedad / uc historial / uc volver
  4. reboot -> 2.0.0 de nuevo; 'novedad' ya no existe
Escribe el registro de la consola y un resumen JSON en el directorio de salida.
"""
import datetime
import json
import os
import re
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pyos.tools import mkimage, mkuefi, release  # noqa: E402
from tests.uefi_smoke import VM, SELECTOR, TERM_MODE, HALTED, seen  # noqa: E402

OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "build/uefi-update")
PROMPT = "prueba@pyos:/root# "
# 3.0: el disco lleva una cuenta de pruebas con entrada automática (como mkimage.TEST_ACCOUNT;
# nunca en una build de publicación) y lo de administrador se pide con `elevar`.
ACCOUNT = ("prueba", "prueba")
# T-UC-13 (ninguna rodaja > 0,2 s durante update_*) se mide en CPython 3.6 NATIVO
# (tests/test_uc_sys.py::test_t_uc_13_*). Aquí QEMU va sin KVM (emulación TCG, 5-10 veces más
# lento): se registran los huecos durante la actualización frente a los del sistema en reposo
# como dato informativo, sin umbral.


def build():
    keys = mkimage.BuildKeys.ephemeral(build="pruebas")
    files = mkimage.system_files()
    files["/bin/novedad.py"] = b"def main(a):\n    print('soy la 2.0.1 en UEFI')\n"
    sysimg, _ = mkimage.build_system_volume(files)
    later = datetime.datetime.utcnow() + datetime.timedelta(days=1)      # siempre después de la base
    # PYOS_UC_CHANGE (3.0): tipo de cambio del paquete, p. ej. "kernel=S,system=P,bootloader=none"
    # para comprobar que kernel y bootloader (en Python.efi) aceptan un manifiesto `type: P+S`
    ch = os.environ.get("PYOS_UC_CHANGE", "P")
    if "=" in ch:
        ch = dict(kv.split("=", 1) for kv in ch.split(","))
    rel = mkimage.Release(keys, version="2.0.1", system=sysimg, change=ch, min_from="2.0.0",
                          released=later.strftime("%Y-%m-%dT%H:%M:%SZ"))
    ucb = release.make_ucb(rel, keys.chain)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    work = os.environ.get("PYOS_UEFI_WORK", os.path.join(root, "build", "uefi", "work"))
    base = mkimage.Release(keys, version="2.0.0")     # datos de prueba: 2.0.0 -> 2.0.1
    outs = mkuefi.build_disk(OUT, work=work, formats=(), keys=keys,
                             cmdline=mkimage.DEFAULT_CMDLINE + " uc.stable=5 kdiag=1",
                             data_files={"/root/up.ucb": ucb,
                                         "/etc/pyos/users": ("PYOSUSERS 1\n%s:1000:admin:%s:/root\n" % (
                                             ACCOUNT[0], mkimage.password_hash(ACCOUNT[1]))).encode(),
                                         "/etc/pyos/autologin": (ACCOUNT[0] + "\n").encode()},
                             rel=base)
    return str(outs["img"]), len(ucb)


def boot_term(vm):
    vm.expect(SELECTOR, 900)
    vm.send_raw(b"2")
    vm.expect(TERM_MODE, 600)


def run(vm, cmd, timeout=1800):
    vm.send(cmd)
    vm.expect(PROMPT, timeout)


def run_elevated(vm, cmd, timeout=1800):
    vm.send("elevar " + cmd)
    vm.expect("Contrase", 900)
    vm.send(ACCOUNT[1])
    vm.expect(PROMPT, timeout)


def gaps(text):
    out = {}
    for m in re.finditer(r"^s (\d+) (\d+)$", text, re.M):
        out[int(m.group(1))] = int(m.group(2))
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    t0 = time.time()
    img, ucb_size = build()
    res = {"ucb_bytes": ucb_size, "build_s": round(time.time() - t0)}
    with tempfile.TemporaryDirectory() as d:
        disk = os.path.join(d, "disk.img")
        shutil.copy(img, disk)
        vm = VM(disk, d)
        boot_term(vm)
        vm.expect(PROMPT, 900)
        vm.pause(30)                                   # reposo: huecos de referencia
        run(vm, "cat /proc/latency")
        base = gaps(vm.log.decode("utf-8", "replace").rsplit("/proc/latency\n", 1)[1])
        before = vm.log.decode("utf-8", "replace")
        t1 = time.time()
        run_elevated(vm, "uc importar /root/up.ucb", 3600)
        res["import_s"] = round(time.time() - t1)
        run(vm, "cat /proc/latency")
        log = vm.log.decode("utf-8", "replace")
        lat = log[len(before):].rsplit("/proc/latency\n", 1)[1]    # el eco serie a veces dobla
                                                                      # la primera letra
        g = gaps(lat)
        # segundos del kernel que cubrió el import (los últimos import_s + margen)
        last = max(g) if g else 0
        window = [s for s in g if s >= last - res["import_s"] - 2]
        res["slice_max_us_during_update"] = max([g[s] for s in window] or [0])
        idle = [v for k, v in base.items() if k >= max(base) - 25] if base else []
        res["slice_max_us_idle_30s_before"] = max(idle or [0])
        m = re.search(r"^slow_syscalls (.*)$", lat, re.M)
        res["slow_syscalls_us"] = m.group(1) if m else ""
        res["slow_other"] = re.findall(r"^(slow_(?:slice|account)_us .*)$", lat, re.M)
        res["seconds_measured"] = len(window)
        res["seconds_import"] = res["import_s"]
        res["window_complete"] = len(window) >= min(res["import_s"], 118)
        assert "PyOS 2.0.1 preparado en el conjunto B" in log
        vm.send("reboot")
        boot_term(vm)
        vm.expect(("TRIAL boot of PyOS 2.0.1", "arranque de PRUEBA de PyOS 2.0.1"), 900)
        vm.expect(("update confirmed: PyOS 2.0.1", "actualización confirmada: PyOS 2.0.1"), 1800)
        vm.send("")
        vm.expect(PROMPT, 300)
        for cmd in ("uc estado", "novedad", "uc historial"):
            run(vm, cmd)
        run_elevated(vm, "uc volver")
        vm.send("reboot")
        boot_term(vm)
        vm.expect(PROMPT, 900)
        for cmd in ("uc estado", "novedad"):
            run(vm, cmd)
        vm.monitor("system_powerdown")
        vm.expect(HALTED, 300)
        vm.wait_exit()
        log = vm.log.decode("utf-8", "replace")
    with open(os.path.join(OUT, "uefi-update.log"), "w", encoding="utf-8") as f:
        f.write(log)
    checks = {
        "importado": "PyOS 2.0.1 preparado en el conjunto B" in log,
        "arranque_prueba": ("PyOS bootloader: set B (2.0.1, stable, on trial" in log
                            or "PyOS bootloader: conjunto B (2.0.1, stable, en prueba" in log),
        "confirmado": seen(log, ("update confirmed: PyOS 2.0.1", "actualización confirmada: PyOS 2.0.1")),
        "estado_2_0_1": "PyOS instalado:  2.0.1 (stable), conjunto B" in log,
        "novedad": "soy la 2.0.1 en UEFI" in log,
        "historial": "2.0.0 -> 2.0.1 stable" in log and "confirmado" in log,
        "volver": "el próximo arranque usará PyOS 2.0.0 (conjunto A)" in log,
        "estado_2_0_0": "PyOS instalado:  2.0.0 (stable), conjunto A" in log.rsplit("c estado\n", 1)[1],
        "novedad_desaparece": "orden no encontrada" in log.rsplit("ovedad\n", 1)[1],
    }
    res["checks"] = checks
    res["total_s"] = round(time.time() - t0)
    with open(os.path.join(OUT, "uefi-update.json"), "w") as f:
        json.dump(res, f, indent=2, ensure_ascii=False)
    print("\n" + json.dumps(res, indent=2, ensure_ascii=False))
    failed = [k for k, v in checks.items() if not v]
    if failed:
        print("FALLAN: " + ", ".join(failed))
        return 1
    print("T-UC-11 y T-UC-13 en QEMU+OVMF: OK")
    return 0


if __name__ == "__main__":
    try:
        rc = main()
    finally:
        VM.kill_all()              # nunca dejar QEMU huérfanos (comían CPU de otras pruebas)
    sys.exit(rc)
