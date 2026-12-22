"""Validación de arranque de PyOS en QEMU + OVMF (docs/VALIDACION_ARRANQUE.md).

    python3 scripts/validate_boot_qemu.py IMAGEN SALIDA [--ovmf CODE VARS] [--nombre N]
                                          [--vga std|vmware] [--ahci] [--sin-serie-en-pantalla]

Arranca la imagen con la configuración del QA (2 CPU, 4096 MB, e1000/82540EM, PS/2) y comprueba
los seis criterios de aceptación, con evidencias:
  1. el firmware detecta el disco          (la Shell de UEFI lista FS0 sobre el disco)
  2. se ejecuta el cargador                (etapa 1 + "PyOS bootloader: jumping to kernel_main";
                                           "saltando a kernel_main" en imágenes anteriores a 5.0.0)
  3. el kernel se inicializa               ("init: started /sbin/init.py"; antes de 5.0.0, "init: lanzado")
  4. el sistema llega a LOOK               ("look: desktop ready"; "escritorio listo" antes de 5.0.0; + captura)
  5. la interfaz responde al teclado       (F1 abre el menú de LOOK —cambia la pantalla— y
                                            flechas + Intro salen a PyOS Term)
  6. sin bloqueos críticos                 (sin "!!!! X64 Exception", Oops ni pánico, y cada
                                            fase dentro de su plazo)
Escribe SALIDA/registro.json, SALIDA/serie.log y las capturas en PNG. Sale con 0 solo si se
superan los seis.
"""
import argparse
import datetime
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import tests.uefi_smoke as us  # noqa: E402

PROMPT = "@pyos:"                 # 3.0: el de la cuenta que haya (root@ o la de validación)
# 3.0 (D19): una imagen nueva arranca sin cuentas y, antes del escritorio, login pide crear la de
# administrador. El validador la crea con el teclado PS/2, como lo haría una persona. Solo
# letras y cifras: no dependen de la distribución del teclado.
CUENTA, CLAVE = "qa", "pyosvalidacion2026"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def ppm_to_png(src, dst):
    try:
        from PIL import Image
        Image.open(src).save(dst)
        os.unlink(src)
        return dst
    except Exception:
        return src


def bright(path):
    """Muestras casi blancas (cada 8 px): el formulario de login es un recuadro blanco."""
    w, h, px = us.read_ppm(path)
    return sum(1 for y in range(0, h, 8) for x in range(0, w, 8) if sum(px(x, y)) > 600)


def lit(path):
    w, h, px = us.read_ppm(path)
    return sum(1 for y in range(0, h, 8) for x in range(0, w, 8) if sum(px(x, y)) > 60), w, h


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("imagen")
    ap.add_argument("salida")
    ap.add_argument("--ovmf", nargs=2, metavar=("CODE", "VARS"))
    ap.add_argument("--nombre", default="QEMU + OVMF")
    ap.add_argument("--vga", default="std", choices=["std", "vmware"])
    ap.add_argument("--ahci", action="store_true", help="disco en un controlador SATA AHCI")
    a = ap.parse_args(argv)
    os.makedirs(a.salida, exist_ok=True)
    if a.ovmf:
        us.OVMF, us.VARS = a.ovmf
    qemu_ver = subprocess.run(["qemu-system-x86_64", "--version"], stdout=subprocess.PIPE,
                              universal_newlines=True).stdout.splitlines()[0]
    mem, cpus = "4096", "2"
    extra = ["-smp", cpus, "-vga", a.vga]
    orig = subprocess.Popen

    def popen(cmd, *x, **k):
        cmd = list(cmd)
        if "-m" not in cmd:            # solo se ajusta la orden de QEMU; el resto, tal cual
            return orig(cmd, *x, **k)  # (con KVM, platform.platform() lanza `uname -p`)
        cmd[cmd.index("-m") + 1] = mem
        if a.ahci:
            i = [j for j, c in enumerate(cmd) if c.startswith("file=") and "disk.img" in c][0]
            cmd[i] = "id=d0,if=none," + cmd[i]
            extra.extend(["-device", "ahci,id=ahci", "-device", "ide-hd,drive=d0,bus=ahci.0"])
        rec["qemu_cmd"] = " ".join(cmd + extra)
        return orig(cmd + extra, *x, **k)
    us.subprocess.Popen = popen
    rec = {
        "entorno": a.nombre,
        "fecha": datetime.datetime.now().isoformat(timespec="seconds"),
        "anfitrion": "%s %s (sin KVM: emulación TCG)" % (platform.system(), platform.release())
        if not os.path.exists("/dev/kvm") else platform.platform(),
        "hipervisor": qemu_ver,
        "firmware": {"code": us.OVMF, "code_sha256": sha256(us.OVMF),
                     "vars": us.VARS, "vars_sha256": sha256(us.VARS)},
        "vm": {"ram_mb": int(mem), "cpus": int(cpus), "vga": a.vga,
               "disco": "SATA AHCI" if a.ahci else "IDE (PIIX)",
               "red": "e1000 (82540EM), NAT de usuario", "teclado_raton": "PS/2"},
        "imagen": os.path.abspath(a.imagen), "imagen_sha256": sha256(a.imagen),
        "fases_s": {}, "criterios": {}, "errores": [], "avisos": [], "capturas": [],
    }
    t0 = time.time()
    vm = None
    fase = "inicio"
    try:
        with tempfile.TemporaryDirectory() as d:
            disk = os.path.join(d, "disk.img")
            shutil.copy(a.imagen, disk)          # la imagen validada no se modifica
            vm = us.VM(disk, d)

            def shot(name):
                p = os.path.join(a.salida, name + ".ppm")
                vm.monitor("screendump " + p)
                vm.pause(1)
                n, w, h = lit(p)
                rec["capturas"].append({"fase": name, "fichero": os.path.basename(ppm_to_png(
                    p, p[:-4] + ".png")), "res": "%dx%d" % (w, h), "puntos_no_negros": n})
                return n

            fase = "firmware y disco"
            vm.expect("FS0:", 300)
            rec["fases_s"]["firmware_disco"] = round(time.time() - t0, 1)
            fase = "selector"
            vm.expect(us.SELECTOR, 900)
            rec["fases_s"]["selector"] = round(time.time() - t0, 1)
            vm.pause(3)
            shot("1-selector")
            vm.sendkeys("1")                      # LOOK, con el teclado PS/2
            fase = "cargador"
            vm.expect(us.KERNEL_JUMP, 600)
            rec["fases_s"]["cargador"] = round(time.time() - t0, 1)
            fase = "kernel"
            vm.expect(us.INIT_STARTED, 600)
            rec["fases_s"]["kernel"] = round(time.time() - t0, 1)
            fase = "primera cuenta"
            vm.expect(us.GFX_SCREEN, 600)
            end, prev = time.time() + 900, None
            while time.time() < end and not any(t.encode() in vm.log for t in us.DESKTOP_READY):
                vm.pause(5)                       # lee la consola serie mientras espera
                p = os.path.join(a.salida, "_sondeo.ppm")
                vm.monitor("screendump " + p)
                vm.pause(1)
                n = bright(p)
                os.unlink(p)
                if n > 1000 and n == prev:        # recuadro blanco dibujado y quieto
                    shot("1b-primera-cuenta")
                    vm.sendkeys(CUENTA)
                    vm.monitor("sendkey tab")
                    vm.sendkeys(CLAVE)
                    vm.monitor("sendkey tab")
                    vm.sendkeys(CLAVE)
                    vm.monitor("sendkey ret")
                    rec["fases_s"]["primera_cuenta"] = round(time.time() - t0, 1)
                    rec["avisos"].append("imagen sin cuentas: el validador creó la cuenta «%s» "
                                         "con el teclado PS/2" % CUENTA)
                    break
                prev = n
            fase = "LOOK"
            vm.expect(us.DESKTOP_READY, 900)
            rec["fases_s"]["look"] = round(time.time() - t0, 1)
            vm.pause(10)
            n_look = shot("2-look")
            fase = "teclado en LOOK"
            vm.monitor("sendkey f1")
            vm.pause(8)
            n_menu = shot("3-look-menu-f1")
            for k in ("up", "up", "up", "ret"):
                vm.monitor("sendkey " + k)
                vm.pause(2)
            vm.expect(us.LEFT_LOOK, 600)
            vm.expect(PROMPT, 300)
            rec["fases_s"]["teclado"] = round(time.time() - t0, 1)
            fase = "apagado"
            vm.monitor("system_powerdown")
            vm.expect(us.HALTED, 300)
            vm.wait_exit()
            fase = "fin"
    except Exception as e:
        rec["errores"].append("se detuvo en la fase '%s': %s: %s" % (fase, type(e).__name__, e))
        if vm is not None:
            try:
                p = os.path.join(a.salida, "9-al-fallar.ppm")
                vm.monitor("screendump " + p)
                time.sleep(1)
                rec["capturas"].append({"fase": "al fallar", "fichero": os.path.basename(
                    ppm_to_png(p, p[:-4] + ".png"))})
            except Exception:
                pass
    finally:
        us.VM.kill_all()
        us.subprocess.Popen = orig
    log = vm.log.decode("utf-8", "replace") if vm is not None else ""
    with open(os.path.join(a.salida, "serie.log"), "w", encoding="utf-8") as f:
        f.write(log)
    crit = rec["criterios"]
    crit["1_firmware_detecta_disco"] = "FS0:" in log and "Buscando PyOS" in log
    crit["2_cargador"] = any("PyOS bootloader: " + k in log for k in us.KERNEL_JUMP)
    crit["3_kernel"] = us.seen(log, us.INIT_STARTED)
    crit["4_llega_a_look"] = us.seen(log, us.DESKTOP_READY) and any(
        c.get("fase") == "2-look" and c.get("puntos_no_negros", 0) > 8000 for c in rec["capturas"])
    shots = dict((c["fase"], c.get("puntos_no_negros")) for c in rec["capturas"])
    crit["5_teclado_en_look"] = (us.seen(log, us.LEFT_LOOK) and
                                 shots.get("3-look-menu-f1") not in (None, shots.get("2-look")))
    bad = [l for l in log.splitlines() if re.search(r"!!!! X64 Exception|Oops|PÁNICO|panic", l)]
    rec["errores"] += bad[:20]
    crit["6_sin_bloqueos"] = not bad and fase == "fin"
    for l in log.splitlines():
        if re.search(r"\b(warn|aviso|AVISO)\b", l):
            rec["avisos"].append(l.strip()[:200])
    m = re.search(us.DESKTOP_READY_MS, log)
    rec["look_listo_ms_segun_look"] = int(m.group(1)) if m else None
    rec["tiempo_hasta_look_s"] = rec["fases_s"].get("look")
    rec["resultado"] = "SUPERADA" if all(crit.values()) else "NO SUPERADA"
    rec["total_s"] = round(time.time() - t0, 1)
    with open(os.path.join(a.salida, "registro.json"), "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=2, ensure_ascii=False)
    print(json.dumps({k: rec[k] for k in ("entorno", "resultado", "fases_s", "criterios",
                                          "errores")}, indent=2, ensure_ascii=False))
    return 0 if rec["resultado"] == "SUPERADA" else 1


if __name__ == "__main__":
    sys.exit(main())
