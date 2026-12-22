"""PyOS 3.0 en QEMU+OVMF (imagen UEFI real, sin cuenta de pruebas). No forma parte de pytest.

    python tests/uefi_v3.py build/uefi/pyos-uefi.img

1) Term por la UART: primer arranque -> crear la cuenta de administrador; lo del usuario no
   tiene permisos de sistema; `elevar` con la contraseña; crear otra cuenta; cerrar sesión y
   entrar con la otra; no ve la carpeta de la primera.
2) LOOK con el teclado PS/2: pantalla gráfica de inicio de sesión y escritorio de la cuenta.
3) Entrada «PyOS (recuperación)» del menú: contraseña nueva para el administrador.
Deja capturas en $PYOS_SMOKE_OUT (por defecto build/uefi).
"""
import os
import re
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from uefi_smoke import VM, read_ppm, SELECTOR, TERM_MODE, RECOVERY_MODE, HALTED, GFX_SCREEN, seen  # noqa: E402
import uefi_smoke as us_  # noqa: E402

IMG = sys.argv[1] if len(sys.argv) > 1 else "build/uefi/pyos-uefi.img"
OUTDIR = os.environ.get("PYOS_SMOKE_OUT", "build/uefi")
ANA = "ana@pyos:/home/ana# "
LUIS = "luis@pyos:/home/luis# "


REC = re.compile(r"\b([A-Z2-9]{5}(?:-[A-Z2-9]{5}){4})\b")


def esp_slots(disk):
    """{quién: clave envuelta en hex} de las dos copias de la cabecera, leídas de la ESP del disco
    (FAT en la partición 1, LBA 2048) con mtools."""
    import subprocess
    out = {}
    for name in ("crypt.0", "crypt.1"):
        r = subprocess.run(["mtype", "-i", "%s@@%d" % (disk, 2048 * 512), "::/pyos/state/" + name],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        for line in r.stdout.decode("ascii", "replace").splitlines():
            if line.startswith("slot: "):
                f = line.split()
                out.setdefault(f[1], set()).add(f[4])
    return out


def answer(vm, prompt, text, timeout=900):
    vm.expect(prompt, timeout)
    vm.send(text)


def ppm_to_png(src, dst):
    try:
        from PIL import Image
        Image.open(src).save(dst)
        return dst
    except Exception:
        shutil.copy(src, dst.replace(".png", ".ppm"))
        return dst.replace(".png", ".ppm")


def entry_number(log, title):
    m = re.findall(r"(\d+)\.\s+" + re.escape(title), log)
    if not m:
        raise AssertionError("el menú no tiene %r" % title)
    return m[-1]


def main():
    os.makedirs(OUTDIR, exist_ok=True)
    t0 = time.time()
    with tempfile.TemporaryDirectory() as d:
        disk = os.path.join(d, "disk.img")
        shutil.copy(IMG, disk)
        us_.spanish(disk)        # 5.0.0: estos textos se comprueban en castellano

        # ---------------------------------------------------------------- 1) Term
        vm = VM(disk, d)
        vm.expect(SELECTOR)
        menu = vm.log.decode("utf-8", "replace")
        assert "PyOS (recuperación)" in menu, "falta la entrada de recuperación"
        vm.send_raw(b"2")
        vm.expect(TERM_MODE)
        answer(vm, us_.ACCOUNT_NAME, "ana")
        answer(vm, us_.PASSWORD, "claveuno1234")
        answer(vm, us_.REPEAT, "claveuno1234")
        vm.expect(ANA, 1800)
        # 3.0: el cifrado es opcional y experimental: se activa a mano, con un aviso
        vm.send("usuarios cifrado")
        vm.expect(ANA, 900)
        vm.send("usuarios cifrar")
        vm.expect("EXPERIMENTAL", 900)
        answer(vm, us_.PASSWORD, "claveuno1234")
        vm.expect("escribe su primer grupo", 1800)
        keys = REC.findall(vm.log.decode("utf-8", "replace"))
        assert keys, "no se enseñó la clave de recuperación"
        recovery = keys[-1]
        vm.send(recovery[:5])
        vm.expect(ANA, 900)
        print("\n=== primera cuenta y sesión tras %.0f s ===" % (time.time() - t0))
        for cmd in ["usuarios yo", "svc start httpd", "cat /etc/pyos/users", "echo hola > /home/ana/mio.txt"]:
            vm.send(cmd)
            vm.expect(ANA, 900)
        vm.send("elevar svc start httpd")
        answer(vm, us_.PASSWORD, "claveuno1234")
        vm.expect(ANA, 900)
        for cmd in ["wget http://127.0.0.1/estado -O /home/ana/e.html", "pysecurity"]:
            vm.send(cmd)
            vm.expect(ANA, 900)
        vm.send("usuarios crear luis")
        answer(vm, "nueva", "clavedos1234")
        answer(vm, "Rep", "clavedos1234")
        answer(vm, us_.PASSWORD, "claveuno1234")
        vm.expect(ANA, 900)
        vm.send("exit")                                   # cerrar sesión -> login
        answer(vm, us_.USER, "luis")
        answer(vm, us_.PASSWORD, "mal")
        vm.expect("usuario o contraseña incorrectos", 600)
        answer(vm, us_.USER, "luis")
        answer(vm, us_.PASSWORD, "clavedos1234")
        vm.expect(LUIS, 900)
        for cmd in ["usuarios yo", "cat /home/ana/mio.txt", "kill 1", "pysecurity sucesos"]:
            vm.send(cmd)
            vm.expect(LUIS, 900)
        if not seen(vm.log, (b"data volume fully encrypted", b"volumen de datos cifrado entero")):
            vm.expect(("data volume fully encrypted", "volumen de datos cifrado entero"), 3600)
        vm.send("usuarios cifrado")
        vm.expect(LUIS, 900)
        print("\n=== datos cifrados tras %.0f s ===" % (time.time() - t0))
        vm.monitor("system_powerdown")
        vm.expect(HALTED, 600)
        vm.wait_exit()
        log1 = vm.log.decode("utf-8", "replace")
        assert seen(log1, ("entropy: hardware source ", "entropía: fuente de hardware ")), "la VM no dio entropía de hardware"
        assert "EXPERIMENTAL" in log1.split("# usuarios cifrado", 1)[1].split("# usuarios cifrar", 1)[0]
        assert us_.seen(log1, ("volume key with entropy from ", "clave del volumen con entropía de "))
        assert "capacidades: ipc.register:*, lx, power" in log1
        assert "necesita la capacidad svc.admin" in log1
        assert "cat: /etc/pyos/users: Permission denied" in log1 or "Permission denied" in log1.split("cat /etc/pyos/users", 1)[1][:200]
        assert "(del sistema, verificado)" in log1 and "seg: elevacion uid=1000" in log1
        assert "HTTP 200" in log1
        assert "cuenta luis creada (uid 1001, carpeta /home/luis)" in log1
        assert "uid 1001" in log1.split(LUIS, 1)[1]
        after = log1.split("cat /home/ana/mio.txt", 1)[1][:300]
        assert "hola" not in after.split(LUIS, 1)[0]
        print("\n=== arranque 1 (Term) OK tras %.0f s ===" % (time.time() - t0))

        # ---------------------------------------------------------------- 2) LOOK
        vm = VM(disk, d)
        vm.expect(SELECTOR)
        vm.sendkeys("1")
        answer(vm, "Contraseña o clave: ", "clavedos1234")       # 3.0: luis también abre los datos
        vm.expect(("crypt: opened with account u1001", "cifrado: abierto con la cuenta u1001"), 900)
        vm.expect(GFX_SCREEN, 900)              # la pantalla de login
        vm.pause(15)
        shot = os.path.join(d, "login.ppm")
        vm.monitor("screendump " + shot)
        vm.pause(2)
        ppm_to_png(shot, os.path.join(OUTDIR, "v3-login-look.png"))
        w, h, px = read_ppm(shot)
        assert px(5, 5) == (0x0B, 0x14, 0x26), "no se ve la pantalla de inicio de sesión"
        vm.sendkeys("ana\n")
        vm.pause(3)
        vm.sendkeys("claveuno1234\n")
        vm.expect("sesión abierta: ana", 900)
        vm.expect(GFX_SCREEN, 900)              # LOOK de ana
        vm.pause(30)
        shot = os.path.join(d, "look.ppm")
        vm.monitor("screendump " + shot)
        vm.pause(2)
        ppm_to_png(shot, os.path.join(OUTDIR, "v3-look.png"))
        w, h, px = read_ppm(shot)
        assert px(6, h - 8) == (0x10, 0xB9, 0x81), "LOOK no dibujó la barra de tareas"
        vm.monitor("system_powerdown")
        vm.expect(HALTED, 600)
        vm.wait_exit()
        print("\n=== arranque 2 (LOOK) OK tras %.0f s ===" % (time.time() - t0))

        # ---------------------------------------------------------------- 3) recuperación
        old_slots = esp_slots(disk)                       # la entrada de ana antes de cambiarla
        assert "u1000" in old_slots and "u1001" in old_slots
        vm = VM(disk, d)
        vm.expect(SELECTOR)
        n = entry_number(vm.log.decode("utf-8", "replace"), "PyOS (recuperación)")
        vm.send_raw(n.encode())
        vm.expect(RECOVERY_MODE)
        answer(vm, "Contraseña o clave: ", recovery)       # olvidó la contraseña: la clave
        vm.expect(("crypt: opened with the recovery key", "cifrado: abierto con la clave de recuperación"), 900)
        answer(vm, "Administrador: ", "ana")
        answer(vm, "nueva (m", "otraclave222")
        answer(vm, us_.REPEAT, "otraclave222")
        vm.expect("Contraseña cambiada", 600)
        answer(vm, us_.USER, "ana")
        answer(vm, us_.PASSWORD, "otraclave222")
        vm.expect(ANA, 900)
        vm.send("pysecurity sucesos")
        vm.expect(ANA, 900)
        vm.monitor("system_powerdown")
        vm.expect(HALTED, 600)
        vm.wait_exit()
        log3 = vm.log.decode("utf-8", "replace")
        assert "contraseña de ana restablecida en el modo recuperación" in log3
        # 3.0 (auditoría): la entrada vieja de ana no queda en ningún sitio del disco (ni en la
        # otra copia de la cabecera ni en clústeres liberados de la FAT)
        new_slots = esp_slots(disk)
        assert old_slots["u1000"].isdisjoint(new_slots["u1000"]), "la entrada de ana no cambió"
        raw = open(disk, "rb").read()
        for wrapped in old_slots["u1000"]:
            assert wrapped.encode() not in raw, "la entrada vieja de ana sigue en el disco"
        print("\n=== entrada vieja de ana: no está en el disco ===")
        open(os.path.join(OUTDIR, "v3-qemu.log"), "w").write(log1 + "\n\n" + log3)
        print("\n=== PyOS 3.0 en QEMU+OVMF: todo OK (%.0f s) ===" % (time.time() - t0))


if __name__ == "__main__":
    try:
        main()
    finally:
        VM.kill_all()
