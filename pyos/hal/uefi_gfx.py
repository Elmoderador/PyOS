"""Gráficos y ratón reales para la HAL UEFI (sin GOP: Python no puede llamar a protocolos).

Pantalla
--------
Se usa el modo que ya dejó puesto el firmware (GOP) y se escribe directamente en el
framebuffer lineal del adaptador de vídeo:

* Bochs/QEMU std-VGA, VBoxVGA y VBoxSVGA: registros VBE "DISPI" en los puertos
  0x1CE/0x1CF (resolución, bpp, ancho virtual) + BAR de memoria del dispositivo PCI.
* VMware SVGA II (QEMU -vga vmware, VMSVGA de VirtualBox): registros SVGA por el BAR
  de E/S (índice/valor) con FB_START/FB_OFFSET/BYTES_PER_LINE.

Solo 32 bpp (XRGB8888).

Copia rápida
------------
edk2.writemem_dword escribe 4 bytes por llamada (lento). edk2.writemem copia un búfer de
Python entero, pero el edk2-libc oficial lo tiene roto: con PY_SSIZE_T_CLEAN, el formato "s#"
escribe la longitud (8 bytes) en un `int` de 4 y pisa el puntero al búfer, así que copia desde
otra dirección. Hasta PyOS 2.0.0-dev la HAL lo aprovechaba copiando DESDE LA PÁGINA FÍSICA 0
(guardada y restaurada): eso falla en un firmware que protege la página 0 (detección de
punteros nulos de edk2: fallo de página que Python no puede capturar) o si los objetos de
Python quedan por encima de 4 GiB. Se ha quitado.

Ahora el Python.efi de PyOS lleva el parche pyos/uefi/patches/0001-edk2module-tamanos-ssize.patch
y lo anuncia con edk2.PYOS_PATCH_LEVEL >= 1. Solo entonces, y si una autoprueba en una página
reservada para ello lo confirma, se copia cada tramo con UNA llamada a writemem desde un búfer
de Python normal. Si no, el camino lento (píxel a píxel), que funciona en cualquier firmware.
Nada de esto toca la página 0.
"""
import edk2

SPAN_PX = 1024                 # píxeles por llamada a writemem en el camino rápido
BLIT_BYTES = 64 * 1024         # bytes por llamada a writemem al copiar del doble búfer


def _io_w(port, size, val):
    edk2.writeio(port, size, val)


def _io_r(port, size):
    return edk2.readio(port, size)


def _pci(bus, dev, fn, off):
    return edk2.readpci(bus, dev, fn, off, 4)


def _mem_bars(bus, dev, fn):
    """BARs de memoria (dirección, prefetchable) del dispositivo."""
    bars = []
    i = 0
    while i < 6:
        v = _pci(bus, dev, fn, 0x10 + 4 * i)
        if v & 1:                                   # BAR de E/S
            i += 1
            continue
        kind = (v >> 1) & 3
        addr = v & 0xFFFFFFF0
        if kind == 2:                               # 64 bits
            addr |= _pci(bus, dev, fn, 0x14 + 4 * i) << 32
            i += 1
        if addr:
            bars.append((addr, bool(v & 8)))
        i += 1
    return bars


def _io_bar(bus, dev, fn):
    for i in range(6):
        v = _pci(bus, dev, fn, 0x10 + 4 * i)
        if v & 1:
            return v & 0xFFFC
    return None


class GfxError(Exception):
    pass


def detect(pci_devices):
    """Devuelve (descripción, base, ancho, alto, pitch_bytes) del modo activo."""
    displays = [d for d in pci_devices if (d[5] >> 16) == 0x03]
    if not displays:
        raise GfxError("no hay ningún adaptador de vídeo PCI")
    # 1) VMware SVGA II
    for bus, dev, fn, ven, did, cls in displays:
        if ven == 0x15AD and did == 0x0405:
            port = _io_bar(bus, dev, fn)
            if port is None:
                continue

            def reg(i):
                _io_w(port, 4, i)
                return _io_r(port + 1, 4)
            _io_w(port, 4, 0)
            _io_w(port + 1, 4, 0x90000002)                # SVGA_ID_2
            if reg(0) & 0xFF != 2 or not reg(1):          # versión y SVGA_REG_ENABLE
                continue
            w, h, bpp, pitch = reg(2), reg(3), reg(7), reg(12)
            base = reg(13) + reg(14)
            if bpp != 32:
                raise GfxError("VMware SVGA en %d bpp (LOOK necesita 32)" % bpp)
            return ("VMware SVGA II", base, w, h, pitch)
    # 2) Bochs DISPI (QEMU std-VGA, VBoxVGA, VBoxSVGA)
    _io_w(0x1CE, 2, 0)
    vid = _io_r(0x1CF, 2)
    if 0xB0C0 <= vid <= 0xB0CF:
        def dispi(i):
            _io_w(0x1CE, 2, i)
            return _io_r(0x1CF, 2)
        enabled = dispi(4)
        if enabled & 1:
            w, h, bpp, vw = dispi(1), dispi(2), dispi(3), dispi(6)
            if bpp != 32:
                raise GfxError("modo VBE en %d bpp (LOOK necesita 32)" % bpp)
            for bus, dev, fn, ven, did, cls in displays:
                bars = _mem_bars(bus, dev, fn)
                pref = [a for a, p in bars if p] or [a for a, p in bars]
                if pref:
                    name = {0x1234: "Bochs/QEMU std-VGA", 0x80EE: "VirtualBox VBoxVGA/VBoxSVGA",
                            0x15AD: "VMware SVGA en modo VBE"}.get(
                        ven, "VBE DISPI %04x:%04x" % (ven, did))
                    return (name + " (VBE %x)" % vid, pref[0], w, h, max(vw, w) * 4)
    ids = ", ".join("%04x:%04x" % (d[3], d[4]) for d in displays)
    raise GfxError("adaptador de vídeo no soportado (%s). En VirtualBox usa el "
                   "controlador gráfico VBoxSVGA o VBoxVGA." % ids)


class LinearFramebuffer(object):
    """Framebuffer lineal XRGB8888 en memoria física."""

    def __init__(self, desc, base, width, height, pitch, edk=None):
        self.edk = edk if edk is not None else edk2     # las pruebas pasan uno simulado
        self.desc = desc
        self.base = base
        self.width = width
        self.height = height
        self.pitch = pitch
        self.fast = False
        self.why_slow = ""
        self._fill = (None, b"")
        self.calls = 0

    # ------------------------------------------------------------ ciclo de vida
    def begin(self):
        self.fast, self.why_slow = self._selftest()
        self._fill = (None, b"")

    def end(self):
        self.fast = False

    def _selftest(self):
        """(rápido?, motivo si no). Sin el parche, ni se llama a writemem."""
        e = self.edk
        if getattr(e, "PYOS_PATCH_LEVEL", 0) < 1:
            return False, "Python.efi sin el parche de writemem"
        try:
            va = e.allocphysmem(4096, 0xFFFFFFFF)
            va = va[0] if isinstance(va, tuple) else va
            if not va:
                return False, "sin página para la autoprueba"
            lo, hi = va & 0xFFFFFFFF, va >> 32
            pat = bytes(range(256)) * 4                      # 1 KiB que no es un relleno
            e.writemem(lo, hi, pat)
            e.writemem_dword(lo + 1024, hi, 0x55555555)
            e.writemem(lo, hi, pat[:16])                     # la longitud se respeta
            ok = e.readmem(lo, hi, 1024) == pat and e.readmem_dword(lo + 1024, hi) == 0x55555555
            return (True, "") if ok else (False, "writemem no copia lo pedido")
        except Exception as ex:
            return False, "autoprueba: %s" % ex

    # ------------------------------------------------------------ primitivas
    def _color(self, rgb, n):
        c, buf = self._fill
        if c != rgb:
            buf = (rgb & 0xFFFFFFFF).to_bytes(4, "little") * SPAN_PX
            self._fill = (rgb, buf)
        return buf if n == SPAN_PX else buf[:4 * n]

    def span(self, x, y, n, rgb):
        addr = self.base + y * self.pitch + 4 * x
        e = self.edk
        if self.fast:
            while n > 0:
                k = n if n < SPAN_PX else SPAN_PX
                e.writemem(addr & 0xFFFFFFFF, addr >> 32, self._color(rgb, k))
                self.calls += 1
                addr += 4 * k
                n -= k
        else:
            hi = addr >> 32
            lo = addr & 0xFFFFFFFF
            for i in range(n):
                e.writemem_dword(lo + 4 * i, hi, rgb)
            self.calls += n

    def spans(self, items, rgb):
        """Varios tramos (x, y, n) del mismo color."""
        for x, y, n in items:
            self.span(x, y, n, rgb)

    def pixels(self, x, y, rgbs):
        addr = self.base + y * self.pitch + 4 * x
        lo, hi = addr & 0xFFFFFFFF, addr >> 32
        e = self.edk
        if self.fast:
            e.writemem(lo, hi, b"".join((c & 0xFFFFFFFF).to_bytes(4, "little") for c in rgbs))
            self.calls += 1
            return
        for i, c in enumerate(rgbs):
            e.writemem_dword(lo + 4 * i, hi, c)
        self.calls += len(rgbs)

    def blit(self, x, y, data):
        """Bytes ya en formato de la pantalla (XRGB8888, little endian), tal cual, desde (x, y).
        Si pasan del final de la fila siguen en la de abajo (para varias filas enteras, el
        llamador se asegura de que pitch == 4 * ancho)."""
        addr = self.base + y * self.pitch + 4 * x
        e = self.edk
        if self.fast:
            step = BLIT_BYTES
            for o in range(0, len(data), step):
                a = addr + o
                e.writemem(a & 0xFFFFFFFF, a >> 32, data[o:o + step])
                self.calls += 1
            return
        lo, hi = addr & 0xFFFFFFFF, addr >> 32
        for o in range(0, len(data), 4):
            e.writemem_dword(lo + o, hi, data[o] | (data[o + 1] << 8) | (data[o + 2] << 16))
        self.calls += len(data) // 4

    def read(self, x, y, n):
        addr = self.base + y * self.pitch + 4 * x
        b = self.edk.readmem(addr & 0xFFFFFFFF, addr >> 32, 4 * n)
        return [b[i] | (b[i + 1] << 8) | (b[i + 2] << 16) for i in range(0, 4 * n, 4)]

    def info(self):
        return {"adapter": self.desc, "width": self.width, "height": self.height,
                "base": "0x%x" % self.base, "pitch": self.pitch,
                "copy": "rápida (writemem parcheado)" if self.fast else
                        "lenta (dword a dword: %s)" % (self.why_slow or "?")}


# ---------------------------------------------------------------------- i8042
class I8042(object):
    """Controlador i8042 compartido: separa los bytes del teclado y del ratón (AUX)."""

    def __init__(self):
        st = _io_r(0x64, 1)
        self.present = st != 0xFF
        self.kbd_q = []
        self.aux_q = []
        self.mouse_on = False
        self.packet_size = 3
        self.wheel = False
        if self.present:
            self.poll()
            self.kbd_q = []
            self.aux_q = []

    def poll(self):
        n = 0
        while n < 64:
            st = _io_r(0x64, 1)
            if not st & 1:
                break
            b = _io_r(0x60, 1)
            (self.aux_q if st & 0x20 else self.kbd_q).append(b)
            n += 1

    # API del teclado
    def read_scancode(self):
        if not self.kbd_q:
            self.poll()
        return self.kbd_q.pop(0) if self.kbd_q else None

    # ratón
    def _wait_in(self):
        for _ in range(20000):
            if not _io_r(0x64, 1) & 2:
                return True
        return False

    def _cmd(self, b):
        self._wait_in()
        _io_w(0x64, 1, b)

    def _aux(self, b, clock):
        self._cmd(0xD4)
        self._wait_in()
        _io_w(0x60, 1, b)
        t0 = clock()
        while clock() - t0 < 0.2:
            self.poll()
            if self.aux_q:
                r = self.aux_q.pop(0)
                if r == 0xFA:
                    return True
                if r == 0xFE:
                    return False
        return False

    def mouse_enable(self, clock):
        if self.mouse_on:
            return True
        if not self.present:
            return False
        self.poll()                           # vacía lo pendiente (va a sus colas)
        self._cmd(0xA8)                       # habilita el puerto AUX
        self.poll()
        self._cmd(0x20)                       # lee el byte de configuración
        cfg = None
        t0 = clock()
        while clock() - t0 < 0.1:
            st = _io_r(0x64, 1)
            if st & 1:
                cfg = _io_r(0x60, 1)
                break
        if cfg is not None:
            # relojes de teclado (bit 4) y ratón (bit 5) activos; el resto como estaba
            self._cmd(0x60)
            self._wait_in()
            _io_w(0x60, 1, cfg & ~0x30 & 0xFF)
        self._cmd(0xAE)                       # teclado habilitado (por si acaso)
        ok = self._aux(0xF6, clock)           # valores por defecto
        if ok:
            self._intellimouse(clock)
            ok = self._aux(0xF4, clock)       # empezar a informar
        self.aux_q = []
        self.mouse_on = ok
        return ok

    def _intellimouse(self, clock):
        """Secuencia mágica de Microsoft (frecuencia 200, 100, 80): si el ratón responde con
        ID 3 pasa a paquetes de 4 bytes con la rueda en el cuarto."""
        for rate in (200, 100, 80):
            if not (self._aux(0xF3, clock) and self._aux(rate, clock)):
                return False
        if not self._aux(0xF2, clock):        # leer ID
            return False
        t0 = clock()
        while clock() - t0 < 0.2:
            self.poll()
            if self.aux_q:
                ident = self.aux_q.pop(0)
                self.wheel = ident in (3, 4)
                self.packet_size = 4 if self.wheel else 3
                break
        self._aux(0xF3, clock) and self._aux(100, clock)   # frecuencia normal
        return self.wheel

    def mouse_disable(self, clock):
        if self.mouse_on:
            self._aux(0xF5, clock)
            self.aux_q = []
            self.mouse_on = False

    def mouse_bytes(self):
        self.poll()
        q = self.aux_q
        self.aux_q = []
        return q
