"""Firmware de la máquina PyOS: POST, lectura del sector 0 y cesión al bootloader.
5.0.0: el registro (POST, bootloader) va siempre en inglés; el selector, en el idioma del
sistema que el kernel dejó en la ESP (bootmsg.py)."""
import traceback

from . import bootloader, bootmsg, selector
from ..kernel.update.bootfmt import FormatError

EXIT_HALT, EXIT_REBOOT, EXIT_PANIC, EXIT_NOBOOT, EXIT_POWER_CUT = 0, 1, 2, 3, 4


def post(machine):
    """Power-On Self Test: patrones en la primera y la última página de RAM."""
    ram = machine.ram
    for base in (0, ram.size - 4096):
        for pattern in (0x55, 0xAA):
            ram.fill(base, 4096, pattern)
            if ram.read(base, 4096) != bytes([pattern]) * 4096:
                raise RuntimeError("POST: RAM failure at %#x" % base)
        ram.fill(base, 4096, 0)


def power_on(machine, mode=None, previous=False):
    """Enciende la máquina. mode: "term" | "look" | None (mostrar el selector).
    previous=True: arrancar la versión anterior (UC-61), sin menú."""
    def say(text):
        machine.console.write(text.replace("\n", "\r\n").encode("utf-8"))

    say("PyOS BIOS v2.0 [%s]\n" % machine.kind)
    try:
        post(machine)
    except Exception as e:
        say("%s\n" % e)
        return EXIT_NOBOOT
    say("POST OK: %d KiB RAM, disk of %d sectors\n" % (machine.ram.size // 1024, machine.disk.sectors))
    info = ""
    lang = bootmsg.lang_of(getattr(machine, "esp", None))
    t = bootmsg.texts(lang)
    while mode is None:
        entries = selector.pyos_entries(t)
        try:
            if bootloader.previous_available(machine.disk):
                entries.append(selector.previous_entry(t))
        except Exception:
            pass
        for e in machine.boot_entries():               # la copia de la ESP escribe la nota en inglés
            if e.kind == "linux" and e.loader and ":" in e.loader:
                e.note = t["linux_note"] % (e.loader.rsplit("\\", 1)[-1], e.loader.split("\\", 1)[0])
            entries.append(e)
        entries.append(selector.recovery_entry(t))     # 3.0: al final, sin mover el resto
        choice = selector.choose(machine, entries, info, t, bootmsg.NAMES.get(lang, lang))
        if choice.kind in ("pyos", "pyos-prev"):
            mode = choice.mode
            previous = choice.kind == "pyos-prev"
            break
        say("\nStarting %s (%s)...\n" % (choice.title, choice.loader))
        rc = machine.chainload(choice.loader)
        info = t["failed"] % (choice.title, rc)
    say("Boot mode: PyOS %s\n" % {"look": "LOOK", "recuperacion": "Term (recovery)"}.get(mode, "Term"))
    try:
        return bootloader.boot(machine, say, "mode=%s" % mode, previous)
    except (FormatError, bootloader.BootError) as e:
        say("No bootable device: %s\n" % e)
        return EXIT_NOBOOT
    except KeyboardInterrupt:
        say("\n[power cut]\n")
        return EXIT_POWER_CUT
    except BaseException:
        say("Triple fault:\n" + traceback.format_exc())
        return EXIT_PANIC
