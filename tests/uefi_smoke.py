"""Prueba de humo de la imagen UEFI en QEMU+OVMF (sin Linux). No forma parte de pytest.

    python tests/uefi_smoke.py build/uefi/pyos-uefi.img [disco-linux.img]

Arranca la imagen, teclea órdenes por la UART, prueba el teclado PS/2 con
pulsaciones del monitor de QEMU y apaga con el botón de encendido ACPI.
Arranques: 1) selector -> Term por la UART; órdenes, PS/2, ACPI. 2) selector -> LOOK
con el teclado PS/2 (cae a Term porque LOOK no está instalado) y persistencia.
3) si se da un segundo disco con una distribución, el selector debe listarla y
el chainload debe arrancar su kernel Linux real.
"""
import codecs
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

IMG = sys.argv[1] if len(sys.argv) > 1 else "build/uefi/pyos-uefi.img"
OUTDIR = os.environ.get("PYOS_SMOKE_OUT", "build/uefi")

# Marcadores del arranque. 5.0.0 pasó el cargador al inglés (registro técnico) y el selector al
# idioma del sistema; las imágenes de versiones anteriores siguen en castellano. La frase de la
# marca ("Your rules.") es la misma en todos los idiomas de 5.0.0.
SELECTOR = ("Your rules.", "Esperando tu elecci")
TERM_MODE = ("Boot mode: PyOS Term", "Modo de arranque: PyOS Term")
RECOVERY_MODE = ("Boot mode: PyOS Term (recovery)", "Modo de arranque: PyOS Term (recuperación)")
KERNEL_JUMP = ("jumping to kernel_main", "saltando a kernel_main")
# 5.0.0 (U2): el registro técnico del kernel también pasó al inglés.
HALTED = ("System halted.", "Sistema detenido")
INIT_STARTED = ("init: started /sbin/init.py", "init: lanzado /sbin/init.py")
GFX_SCREEN = ("gfx: screen for", "gfx: pantalla para")
DESKTOP_READY = ("look: desktop ready", "escritorio listo")
# 5.0.0: un disco nuevo sale en inglés hasta que se elige idioma; los de antes, en castellano.
ACCOUNT_NAME = ("Name (lower", "Nombre (min")
PASSWORD = ("Password", "Contrase")
REPEAT = ("Repeat", "Repite")
USER = ("User: ", "Usuario: ")
LEFT_LOOK = ("you left PyOS LOOK", "has salido de PyOS LOOK")
DESKTOP_READY_MS = r"(?:look: desktop ready in|escritorio listo en) (\d+) ms"


def spanish(img):
    """5.0.0: deja la imagen (una COPIA) en castellano, como salía hasta la 4.0.0, para los arneses
    que comprueban textos de la interfaz en castellano (un disco nuevo ya sale en inglés)."""
    import subprocess
    import tempfile
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "qa"))
    from meter_fichero_uefi import esp_offset
    from pyos.tools.mkuefi import add_data_files
    target = "%s@@%d" % (img, esp_offset(img))
    with tempfile.TemporaryDirectory() as d:
        disk = os.path.join(d, "disk.img")
        subprocess.run(["mcopy", "-n", "-i", target, "::/pyos/disk.img", disk], check=True)
        add_data_files(disk, {"/etc/pyos.conf": b"[sys]\nidioma = es-ES\n"})
        subprocess.run(["mcopy", "-o", "-n", "-i", target, disk, "::/pyos/disk.img"], check=True)


def seen(log, alts):
    """¿Aparece en `log` alguna de las alternativas?"""
    return any(a in log for a in alts)


def read_ppm(path):
    data = open(path, "rb").read()
    parts = data.split(b"\n", 3)
    w, h = map(int, parts[1].split())
    pix = parts[3]

    def px(x, y):
        o = (y * w + x) * 3
        return tuple(pix[o:o + 3])
    return w, h, px
LINUX_DISK = sys.argv[2] if len(sys.argv) > 2 else None
OVMF = "/usr/share/OVMF/OVMF_CODE_4M.fd"
VARS = "/usr/share/OVMF/OVMF_VARS_4M.fd"
STRIP = re.compile(rb"\x1b\[[0-9;?=]*[A-Za-z]")


class VM(object):
    alive = []                    # QEMU lanzados: se matan al salir aunque la prueba falle

    @staticmethod
    def kill_all():
        for p in VM.alive:
            if p.poll() is None:
                p.kill()
                p.wait()
    def __init__(self, disk, workdir, extra_disk=None, rng=None):
        self.ser = os.path.join(workdir, "ser.sock")
        self.mon = os.path.join(workdir, "mon.sock")
        vars_ = os.path.join(workdir, "vars.fd")
        if not os.path.exists(vars_):
            shutil.copy(VARS, vars_)
        cmd = ["qemu-system-x86_64", "-m", "512", "-display", "none", "-nic", "user,model=e1000",
               "-drive", "if=pflash,format=raw,readonly=on,file=" + OVMF,
               "-drive", "if=pflash,format=raw,file=" + vars_,
               "-drive", "file=%s,format=raw" % disk,
               ] + (["-drive", "file=%s,format=raw,snapshot=on" % extra_disk] if extra_disk else []) + [
               "-chardev", "socket,id=s0,path=%s,server=on,wait=off" % self.ser,
               "-serial", "chardev:s0", "-monitor", "unix:%s,server,nowait" % self.mon]
        # 3.0: fuente de entropía de hardware de la VM (PYOS_QEMU_RNG o rng=): «virtio» da
        # EFI_RNG_PROTOCOL (VirtioRngDxe de OVMF), «rdrand» una CPU con RDRAND (-cpu max, también
        # en TCG), «ninguna» la CPU por defecto de QEMU (qemu64, sin RDRAND) y sin virtio-rng.
        rng = rng or os.environ.get("PYOS_QEMU_RNG", "virtio")
        cmd += {"virtio": ["-device", "virtio-rng-pci"], "rdrand": ["-cpu", "max"],
                "ninguna": []}[rng]
        if os.path.exists("/dev/kvm"):
            cmd += ["-enable-kvm"]
        self.p = subprocess.Popen(cmd)
        VM.alive.append(self.p)
        for _ in range(100):
            try:
                self.s = socket.socket(socket.AF_UNIX)
                self.s.connect(self.ser)
                break
            except OSError:
                time.sleep(0.1)
        self.s.settimeout(0.5)
        self.buf = b""
        self.log = b""
        self.dec = codecs.getincrementaldecoder("utf-8")("replace")

    def expect(self, token, timeout=600):
        """Espera `token` (str/bytes) o la primera de varias alternativas (tupla), p. ej. el texto
        de 5.0.0 y el de versiones anteriores del cargador."""
        end = time.time() + timeout
        alts = token if isinstance(token, tuple) else (token,)
        toks = [t.encode() if isinstance(t, str) else t for t in alts]
        while time.time() < end:
            try:
                c = self.s.recv(65536)
                if not c:
                    break
                c = STRIP.sub(b"", c).replace(b"\r", b"")
                self.buf += c
                self.log += c
                sys.stdout.write(self.dec.decode(c))
                sys.stdout.flush()
            except socket.timeout:
                pass
            hits = [(self.buf.find(t), t) for t in toks]
            hits = [h for h in hits if h[0] >= 0]
            if hits:
                i, tok = min(hits)
                self.buf = self.buf[i + len(tok):]
                return True
            if self.p.poll() is not None:
                break
        raise TimeoutError("no apareció %r" % token)

    def send_raw(self, data):
        self.s.send(data)

    def send(self, line):
        for ch in line.encode("utf-8") + b"\r":
            self.s.send(bytes([ch]))
            time.sleep(0.02)

    def monitor(self, cmd):
        m = socket.socket(socket.AF_UNIX)
        m.connect(self.mon)
        m.recv(4096)
        m.send((cmd + "\n").encode())
        time.sleep(0.3)
        m.close()

    def pause(self, secs):
        """Espera leyendo la consola serie (para que el registro no se pierda)."""
        try:
            self.expect("\x00NUNCA\x00", secs)
        except TimeoutError:
            pass

    def sendkeys(self, text):
        keys = {" ": "spc", "-": "slash", ".": "dot", "/": "shift-7", "\n": "ret", ">": "shift-less"}
        for ch in text:
            self.monitor("sendkey " + keys.get(ch, ch))
            time.sleep(0.15)

    def wait_exit(self, timeout=180):
        return self.p.wait(timeout)


def main():
    t0 = time.time()
    with tempfile.TemporaryDirectory() as d:
        disk = os.path.join(d, "disk.img")
        shutil.copy(IMG, disk)
        vm = VM(disk, d)
        vm.expect(SELECTOR)
        print("\n=== selector tras %.0f s ===" % (time.time() - t0))
        vm.send_raw(b"2")                      # PyOS Term, por la UART
        vm.expect(TERM_MODE)
        vm.expect("root@pyos:/root# ")
        print("\n=== shell tras %.0f s ===" % (time.time() - t0))
        for cmd in ["hwinfo", "cat /proc/cpuinfo", "echo persistencia-uefi > /root/u.txt",
                    "pkg install juegos", "svc list", "dev kbd us", "dev kbd es", "pyos", "lx",
                    "ifconfig", "ping -c 2 10.0.2.2", "svc start httpd", "wget http://127.0.0.1/estado -O /root/e.html",
                    "forktest", "sandbox", "python -c print(6*7)", "spin 2 &", "echo shell-viva", "top", "memtest"]:
            vm.send(cmd)
            vm.expect("root@pyos:/root# ", 900)
        vm.sendkeys("uname\n")                 # teclado PS/2 real (driver de PyOS)
        vm.expect("PyOS", 300)
        vm.expect("root@pyos:/root# ", 300)
        vm.monitor("system_powerdown")         # botón de encendido ACPI
        vm.expect(HALTED, 300)
        rc = vm.wait_exit()
        log = vm.log.decode("utf-8", "replace")
        assert "ACPI PM timer" in log and "PVM íntegra" in log and "soy el hijo tras exec()" in log
        # 2.0: la HAL UEFI cumple el mismo contrato que la emulada, con sus opcionales reales
        hal = "hal: contract v1; optional:" if "hal: contract v1; optional:" in log else "hal: contrato v1; opcionales:"
        assert hal in log and "no cumple el contrato" not in log
        for cap in ("uart", "kbd", "framebuffer", "nic"):
            assert cap in log.split(hal, 1)[1].split("\n", 1)[0], cap
        assert seen(log, ("acpi: power button pressed", "acpi: botón de encendido pulsado")), "ACPI power button"
        assert "instalado juegos 1." in log and "activo:" in log
        assert "distribución 'us'" in log and "no hay kernel Linux" in log
        assert "inet 10.0.2.15" in log and "2 enviados, 2 recibidos" in log and "HTTP 200" in log
        print("\n=== primer arranque OK (%.0f s), QEMU rc=%s ===" % (time.time() - t0, rc))
        vm = VM(disk, d)
        vm.expect(SELECTOR)
        vm.sendkeys("1")                       # PyOS LOOK, con el teclado PS/2 (firmware -> selector)
        vm.expect(GFX_SCREEN, 600)
        vm.pause(20)
        shot = os.path.join(d, "look.ppm")
        vm.monitor("screendump " + shot)
        vm.pause(2)
        w, h, px = read_ppm(shot)
        assert px(6, h - 8) == (0x10, 0xB9, 0x81), "LOOK no dibujó la barra de tareas"
        # ratón PS/2 relativo: del centro al icono Terminal (52, 52), doble clic
        x, y = w // 2, h // 2
        while (x, y) != (52, 52):
            dx, dy = max(-5, min(5, 52 - x)), max(-5, min(5, 52 - y))
            vm.monitor("mouse_move %d %d" % (dx, dy))
            x, y = x + dx, y + dy
        vm.pause(3)
        for _ in range(2):
            vm.monitor("mouse_button 1")
            vm.monitor("mouse_button 0")
        vm.pause(45)
        vm.sendkeys("echo look-uefi > /root/lu.txt")
        vm.monitor("sendkey ret")
        vm.pause(30)
        vm.monitor("screendump " + os.path.join(OUTDIR, "look-uefi.ppm"))
        vm.monitor("sendkey f1")               # menú PyOS -> "Salir a PyOS Term"
        vm.pause(8)
        for k in ("up", "up", "up", "ret"):
            vm.monitor("sendkey " + k)
            vm.pause(2)
        vm.expect(LEFT_LOOK, 600)
        vm.expect("root@pyos:/root# ")
        print("\n=== LOOK en UEFI OK (%.0f s) ===" % (time.time() - t0))
        for cmd in ["cat /root/u.txt", "cat /root/lu.txt", "pkg list", "tresenraya"]:
            vm.send(cmd)
            if cmd == "tresenraya":
                vm.expect("> ", 300)
                vm.send_raw(b"\x04")
            vm.expect("root@pyos:/root# ", 300)
        log = vm.log.decode("utf-8", "replace")
        assert "persistencia-uefi" in log and "juegos" in log and "Tú eres X" in log
        assert "\nlook-uefi" in log.replace("\r", ""), "el terminal de LOOK no ejecutó la orden"
        vm.send("halt")
        vm.expect(HALTED, 300)
        vm.wait_exit()
        print("\n=== segundo arranque OK (%.0f s) ===" % (time.time() - t0))
        if LINUX_DISK:
            vm = VM(disk, d, LINUX_DISK)
            vm.expect(SELECTOR)
            log = vm.log.decode("utf-8", "replace")
            m = re.search(r"(\d)\. (Alpine Linux|Ubuntu|Arch Linux|Kali Linux|Debian)", log)
            assert m, "el selector no listó la distribución del segundo disco"
            vm.send_raw(m.group(1).encode())
            vm.expect("Linux version", 900)
            print("\n=== chainload a %s OK (%.0f s) ===" % (m.group(2), time.time() - t0))
            vm.p.kill()
        print("\n=== UEFI SMOKE TEST OK (%.0f s) ===" % (time.time() - t0))


if __name__ == "__main__":
    try:
        main()
    finally:
        VM.kill_all()
