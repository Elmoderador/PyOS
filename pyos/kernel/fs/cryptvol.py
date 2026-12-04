"""El volumen de datos cifrado, del lado del kernel (3.0). El cifrado está en crypto/volcrypt.py.

- Al arrancar, antes de montar: si la ESP tiene una cabecera de cifrado, el kernel pide una
  contraseña de cualquier cuenta o la clave de recuperación (por la consola, antes de que haya
  procesos: nadie más puede leer esas teclas) y no monta nada sin ella.
- vol_setup (authd, al crear la primera cuenta o con `usuarios cifrar`): crea la clave del
  volumen y la de recuperación y empieza a cifrar en segundo plano lo que ya hay. No durante el
  arranque de prueba de una actualización: si esa versión no se confirmara, la anterior (quizá
  una 2.x, que no sabe cifrar) no podría abrir los datos.
- vol_slot: authd lo llama al poner, cambiar o quitar una contraseña. Calcula él la KEK con la
  syscall crypto "pbkdf2" (por pasos) para no parar el kernel.
"""
from ..crypto import volcrypt as vc
from ..errors import KError, EAGAIN, EEXIST, EINVAL, ENODEV, ENOENT, EPERM
from ..interrupts import IRQ_BASE

CONVERT_EVERY_S = 0.25
CONVERT_DUTY = 3                         # tras una tanda que tarda t, espera 2t: ~1/3 de la CPU


class PowerOffRequest(Exception):
    """El botón de encendido (o Ctrl+Alt+Supr: reinicio) durante la petición de contraseña del
    arranque. args[0]: "poweroff" | "reboot"."""
IRQ_KBD, IRQ_UART = 1, 4


class CryptVolume(object):
    def __init__(self, kernel, esp, cdisk, log):
        self.k = kernel
        self.esp = esp
        self.cd = cdisk
        self.log = log
        self.h, self.which = (vc.load_header(esp) if esp is not None else (None, None))
        self.vk = None
        self.mackey = None
        self.conv = None
        self.unlocked_by = None
        self._next = 0.0

    # ------------------------------------------------------------ estado
    @property
    def active(self):
        return self.h is not None

    def info(self):
        h = self.h
        if h is None:
            return {"state": "sin cifrar", "available": self.esp is not None,
                    "hw_entropy": getattr(self.k.entropy, "hardware", None)}
        return {"state": h["state"], "mark": h["mark"], "nblocks": h["nblocks"],
                "cipher": h["cipher"], "unlocked": self.vk is not None, "available": True,
                "slots": [s["who"] for s in h["slots"]], "blocks_crypted": self.cd.blocks_crypted,
                "hw_entropy": getattr(self.k.entropy, "hardware", None)}

    # ------------------------------------------------------------ arranque
    def open(self, console):
        """Antes de montar. Sin cabecera no hace nada (volumen en claro)."""
        if self.h is None:
            return
        vc.self_test()
        if self.h["nblocks"] != self.cd.nblocks:
            raise vc.CryptError("la cabecera de cifrado es de otro volumen (%d bloques, el disco "
                                "tiene %d)" % (self.h["nblocks"], self.cd.nblocks))
        self.vk = self._ask(console)
        self.mackey = vc.mac_key(self.vk)
        if not vc.mac_ok(self.h, self.mackey):
            # la contraseña es buena pero la cabecera no la escribió PyOS con esta clave: alguien
            # cambió la marca, el estado o las entradas. Montar así podría estropear los datos.
            raise vc.CryptError("la cabecera de cifrado está alterada (su MAC no coincide): no se "
                                "monta nada")
        self.cd.enable(self.vk, self.h["mark"])
        self.conv = vc.Converter(self.esp, self.cd, self.h, self.which, self.mackey, self.log)
        self.conv.resume()
        self.which = self.conv.which
        self.log("cifrado: volumen de datos abierto (%s%s)" % (
            self.h["state"], "" if self.conv.done else ", %d de %d bloques"
            % (self.h["mark"], self.h["nblocks"])))

    def _try(self, text):
        norm = vc.recovery_normalize(text)
        slots = list(self.h["slots"])
        if norm is not None:          # parece una clave de recuperación: esa primero
            slots.sort(key=lambda s: s["who"] != vc.RECOVERY)
        for s in slots:
            if s["who"] == vc.RECOVERY:
                if norm is None:
                    continue
                secret = vc.recovery_secret(norm)
            else:
                secret = text.encode("utf-8")
            vk = vc.unwrap(s, secret)
            if vk is not None:
                return vk, s["who"]
        return None, None

    def _ask(self, console):
        console.write("\r\n=== PyOS · Datos cifrados ===\r\n"
                      "  Los datos de este equipo están cifrados. Para abrirlos, escribe la\r\n"
                      "  contraseña de cualquier cuenta, o la clave de recuperación.\r\n"
                      "  (Encrypted data: type any account's password or the recovery key.)\r\n")
        tries = 0
        while True:
            text = console.read_secret("  Contraseña o clave: ")
            if not text:
                continue
            console.write("  Comprobando...\r\n")
            vk, who = self._try(text)
            if vk is not None:
                self.unlocked_by = who
                self.log("cifrado: abierto con %s" % ("la clave de recuperación"
                                                     if who == vc.RECOVERY else "la cuenta " + who))
                return vk
            tries += 1
            self.log("cifrado: contraseña o clave incorrecta (%d)" % tries, "warn")
            console.write("  No es correcta. Prueba otra vez (el botón de encendido apaga).\r\n")

    # ------------------------------------------------------------ syscalls
    def _need_key(self):
        if self.h is None:
            raise KError(ENOENT, "el volumen de datos no está cifrado")
        if self.vk is None:
            raise KError(EPERM, "la clave del volumen no está abierta")

    def setup(self, who, salt, iters, kek):
        if self.esp is None:
            raise KError(EINVAL, "esta máquina no tiene dónde guardar la cabecera de cifrado")
        if self.h is not None:
            raise KError(EEXIST, "el volumen de datos ya está cifrado")
        up = getattr(self.k, "update", None)
        if up is not None and up.trial and not up.committed:
            raise KError(EAGAIN, "durante el arranque de prueba de una actualización no se cifra: "
                                 "se hará cuando se confirme")
        _check_slot_args(who, salt, iters, kek)
        src = self._hardware_entropy()
        rnd = self.k.entropy.random_bytes
        vk, rec = rnd(32), rnd(16)
        rec_text = vc.recovery_format(rec)
        rsalt = rnd(16)
        slots = [vc.make_slot(who, vk, kek, salt, iters),
                 vc.make_slot(vc.RECOVERY, vk, vc.derive(vc.recovery_secret(
                     vc.recovery_normalize(rec_text)), rsalt, vc.RECOVERY_ITERS), rsalt,
                     vc.RECOVERY_ITERS)]
        self.h = {"seq": 0, "cipher": vc.CIPHER, "state": "convirtiendo", "mark": 0,
                  "nblocks": self.cd.nblocks, "uuid": rnd(16), "slots": slots}
        self.vk = vk
        self.mackey = vc.mac_key(vk)
        self.which = vc.save_header(self.esp, self.h, None, self.mackey, both=True)
        self.cd.enable(vk, 0)
        self.conv = vc.Converter(self.esp, self.cd, self.h, self.which, self.mackey, self.log)
        ent = self.k.entropy
        self.log("cifrado: empieza a cifrar el volumen de datos (%d bloques) en segundo plano; "
                 "clave del volumen con entropía de %s (más %d sucesos y las fuentes %s)"
                 % (self.cd.nblocks, src, ent.events, ",".join(sorted(ent.sources))), "warn")
        return rec_text

    def set_slot(self, who, salt, iters, kek):
        """kek None: quitar la entrada de `who`."""
        self._need_key()
        if who == vc.RECOVERY:
            raise KError(EINVAL, "la clave de recuperación se cambia con vol_recovery")
        slots = [s for s in self.h["slots"] if s["who"] != who]
        if kek is not None:
            _check_slot_args(who, salt, iters, kek)
            slots.append(vc.make_slot(who, self.vk, kek, salt, iters))
        elif len(slots) == len(self.h["slots"]):
            return False
        if len(slots) > vc.MAX_SLOTS:
            raise KError(EINVAL, "demasiadas entradas en la cabecera")
        self._save(slots)
        return True

    def _hardware_entropy(self):
        """3.0 (decisión del propietario): una clave de cifrado o de recuperación solo se crea
        con entropía fresca de hardware; sin ella, no se cifra."""
        src = self.k.entropy.from_hardware(64)
        if src is None:
            raise KError(ENODEV, "este equipo no ofrece una fuente de entropía de hardware "
                                 "(RDRAND o EFI_RNG_PROTOCOL): PyOS no crea una clave de cifrado "
                                 "que se podría adivinar")
        return src

    def new_recovery(self):
        self._need_key()
        self._hardware_entropy()
        rnd = self.k.entropy.random_bytes
        rec_text = vc.recovery_format(rnd(16))
        rsalt = rnd(16)
        slot = vc.make_slot(vc.RECOVERY, self.vk, vc.derive(vc.recovery_secret(
            vc.recovery_normalize(rec_text)), rsalt, vc.RECOVERY_ITERS), rsalt, vc.RECOVERY_ITERS)
        self._save([s for s in self.h["slots"] if s["who"] != vc.RECOVERY] + [slot])
        self.log("cifrado: nueva clave de recuperación (la anterior ya no abre)", "warn")
        return rec_text

    def _save(self, slots):
        self.h["slots"] = slots
        self.which = vc.save_header(self.esp, self.h, self.which, self.mackey, both=True)
        if self.conv is not None:
            self.conv.which = self.which

    # ------------------------------------------------------------ segundo plano
    def timer(self, now):
        if self.conv is None or self.conv.done or now < self._next:
            return
        clock = self.k.m.clock
        t0 = clock()
        self.conv.step()
        spent = clock() - t0
        self._next = clock() + max(CONVERT_EVERY_S, (CONVERT_DUTY - 1) * spent)
        self.which = self.conv.which
        if self.conv.done:
            self.log("cifrado: volumen de datos cifrado entero (%d bloques)" % self.h["nblocks"])


def _check_slot_args(who, salt, iters, kek):
    if type(who) is not str or not who.startswith("u") or not who[1:].isdigit() or len(who) > 8:
        raise KError(EINVAL, "entrada no válida")
    if type(salt) is not bytes or len(salt) != 16 or type(kek) is not bytes or len(kek) != 32:
        raise KError(EINVAL, "sal o clave no válidas")
    if type(iters) is not int or not vc.PBKDF2_MIN <= iters <= 1000000:
        raise KError(EINVAL, "iteraciones fuera de rango (mínimo %d)" % vc.PBKDF2_MIN)


class BootConsole(object):
    """Teclado y pantalla antes de que haya procesos: sondea el teclado PS/2 y la línea serie
    directamente (las IRQ aún no se atienden) y lee la entrada del TTY en modo crudo."""

    def __init__(self, kernel):
        self.k = kernel

    def write(self, text):
        self.k.tty.screen.write(text.encode("utf-8"))

    def _poll(self):
        k = self.k
        if k.m.power_button_pressed():
            k.log("cifrado: apagado desde la petición de contraseña", "warn")
            raise PowerOffRequest("poweroff")
        for irq, poll in list(k.intc.sources):
            if irq in (IRQ_KBD, IRQ_UART) and poll():
                try:
                    k.idt.dispatch(IRQ_BASE + irq)
                except Exception as e:          # p. ej. Ctrl+Alt+Supr: aún no hay pantalla segura
                    k.log("cifrado: teclado durante la petición: %s" % e, "warn")
        if getattr(k, "halt_cmd", None):        # Ctrl+Alt+Supr sin pantalla segura: reinicio
            raise PowerOffRequest(k.halt_cmd)

    def read_secret(self, prompt):
        tty = self.k.tty
        self.write(prompt)
        tty.raw_owner, tty.raw_isig, tty.rawbuf = -1, False, bytearray()
        buf = bytearray()
        try:
            while True:
                self._poll()
                if not tty.rawbuf:
                    self.k.m.idle()
                    continue
                data, tty.rawbuf = bytes(tty.rawbuf), bytearray()
                for b in data:
                    if b in (0x0D, 0x0A):
                        self.write("\r\n")
                        return buf.decode("utf-8", "replace")
                    if b in (0x7F, 0x08):
                        if buf:
                            while buf and (buf[-1] & 0xC0) == 0x80:
                                buf.pop()
                            if buf:
                                buf.pop()
                            self.write("\b \b")
                    elif b == 0x15:
                        self.write("\b \b" * len(buf.decode("utf-8", "replace")))
                        buf = bytearray()
                    elif b >= 0x20 and len(buf) < 256:
                        buf.append(b)
                        if b & 0xC0 != 0x80:
                            self.write("*")
        finally:
            tty.raw_owner, tty.raw_isig, tty.rawbuf = None, True, bytearray()
