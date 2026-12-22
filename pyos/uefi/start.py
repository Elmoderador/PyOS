"""Punto de entrada de PyOS sobre UEFI (lo ejecuta Python.efi desde startup.nsh).

    UEFI firmware -> UEFI Shell -> Python.efi -> este fichero (etapa 1, fija: D13)
        -> HAL de hardware real -> bootloader.zip (A o B, lo actualiza UC) -> kernel PyOS

No hay ningún sistema operativo por debajo: solo el firmware de la máquina.
"""
import sys
import traceback


def _base_dir():
    path = __file__ if "__file__" in globals() else sys.argv[0]
    for sep in ("\\", "/"):
        if sep in path:
            return path.rsplit(sep, 1)[0]
    return "."


BASE = _base_dir()
SEP = "\\" if "\\" in BASE else "/"
sys.path.insert(0, BASE)

RAM_MB = 16


# 5.0.0: lo que lee la persona, en el idioma del sistema que el kernel guarda en la ESP
# (state/lang); sin él, inglés. Esta etapa es fija (D13): solo cambia con un disco nuevo.
_TEXT = {
    "en": ("PyOS: starting the machine on UEFI (no operating system)...",
           "  - the firmware hands the keyboard and the serial port to PyOS",
           "Powering off the machine...",
           "\nThe PyOS machine stopped (code %d). Press a key to restart."),
    "es": ("PyOS: iniciando máquina sobre UEFI (sin sistema operativo)...",
           "  - el firmware cede el teclado y el puerto serie a PyOS",
           "Apagando la máquina...",
           "\nLa máquina PyOS se detuvo (código %d). Pulsa una tecla para reiniciar."),
    "pt": ("PyOS: a iniciar a máquina sobre UEFI (sem sistema operativo)...",
           "  - o firmware cede o teclado e a porta série ao PyOS",
           "A desligar a máquina...",
           "\nA máquina PyOS parou (código %d). Prime uma tecla para reiniciar."),
    "ca": ("PyOS: iniciant la màquina sobre UEFI (sense sistema operatiu)...",
           "  - el firmware cedeix el teclat i el port sèrie a PyOS",
           "Apagant la màquina...",
           "\nLa màquina PyOS s'ha aturat (codi %d). Prem una tecla per reiniciar."),
    "eu": ("PyOS: makina UEFI gainean abiarazten (sistema eragilerik gabe)...",
           "  - firmwareak teklatua eta serieko ataka PyOSi uzten dizkio",
           "Makina itzaltzen...",
           "\nPyOS makina gelditu da (%d kodea). Sakatu tekla bat berrabiarazteko."),
    "gl": ("PyOS: iniciando a máquina sobre UEFI (sen sistema operativo)...",
           "  - o firmware cede o teclado e o porto serie a PyOS",
           "Apagando a máquina...",
           "\nA máquina PyOS detívose (código %d). Preme unha tecla para reiniciar."),
    "de": ("PyOS: Maschine startet auf UEFI (ohne Betriebssystem)...",
           "  - die Firmware übergibt Tastatur und serielle Schnittstelle an PyOS",
           "Maschine wird ausgeschaltet...",
           "\nDie PyOS-Maschine wurde angehalten (Code %d). Taste drücken zum Neustart."),
    "fr": ("PyOS : démarrage de la machine sur UEFI (sans système d'exploitation)...",
           "  - le firmware cède le clavier et le port série à PyOS",
           "Extinction de la machine...",
           "\nLa machine PyOS s'est arrêtée (code %d). Appuie sur une touche pour redémarrer."),
    "it": ("PyOS: avvio della macchina su UEFI (senza sistema operativo)...",
           "  - il firmware cede la tastiera e la porta seriale a PyOS",
           "Spegnimento della macchina...",
           "\nLa macchina PyOS si è fermata (codice %d). Premi un tasto per riavviare."),
}


def _lang():
    try:
        with open(BASE + SEP + "state" + SEP + "lang", "rb") as f:
            code = f.read(32).decode("ascii").strip()
    except Exception:
        return _TEXT["en"]
    base = {"es-419": "es", "es-ES": "es", "pt-PT": "pt", "pt-BR": "pt", "ca-AD": "ca",
            "ca-valencia": "ca", "en-US": "en", "en-GB": "en"}.get(code, code)
    return _TEXT.get(base, _TEXT["en"])


T = _lang()


def say(text):
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def wait_key(machine):
    while True:
        sc = machine.kbd.read_scancode() if machine.kbd.present else None
        if sc is not None and not sc & 0x80:
            return
        if machine.uart.present and machine.uart.read_byte() is not None:
            return
        machine.clock()


def main():
    say("")
    say(T[0])
    say(T[1])
    from pyos.hal.uefi import Machine
    from pyos.boot import stage1

    machine = Machine(RAM_MB * 1024 * 1024, BASE + SEP + "disk.img", scratch_dir=BASE)
    esp = stage1.EspDir(BASE, SEP)
    while True:
        rc = stage1.boot(machine, esp)
        if rc == 1:                                 # reinicio
            continue
        if rc == 0:                                 # apagado
            say(T[2])
            machine.power_off()
            return
        say(T[3] % rc)
        wait_key(machine)
        machine.reset()
        return


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        say("\n*** PyOS boot error:\n" + traceback.format_exc())
        try:
            import edk2
            edk2.system("connect -r")
        except Exception:
            pass
