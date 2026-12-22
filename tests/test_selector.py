"""Selector de arranque: detección de distribuciones, teclas y elección (sin red ni QEMU)."""
from pyos.boot import firmware, selector
from pyos.hal.emulated import Raw, ScriptConsole


def fake_fs(tree):
    def listdir(path):
        node = tree
        for part in path.replace(":", ":\\").split("\\"):
            if not part:
                continue
            if not isinstance(node, dict) or part not in node:
                raise OSError(2, path)
            node = node[part]
        return list(node)
    return listdir


TREE = {
    "fs0:": {"EFI": {"BOOT": {"BOOTX64.EFI": 1}, "pyos": {"x": 1}}},
    "fs1:": {"EFI": {"ubuntu": {"shimx64.efi": 1, "grubx64.efi": 1}, "BOOT": {"BOOTX64.EFI": 1}}},
    "fs2:": {"EFI": {"arch": {"GRUBX64.EFI": 1}, "systemd": {"systemd-bootx64.efi": 1},
                     "Microsoft": {"bootmgfw.efi": 1}}},
    "fs3:": {"datos": {}},
}


def test_detecta_distros_y_prefiere_shim():
    found = selector.detect_linux(fake_fs(TREE), ["fs0:", "fs1:", "fs2:", "fs3:", "fs9:"])
    loaders = [e.loader for e in found]
    assert "fs1:\\EFI\\ubuntu\\shimx64.efi" in loaders          # shim antes que grub (Secure Boot)
    assert "fs1:\\EFI\\ubuntu\\grubx64.efi" not in loaders
    assert "fs2:\\EFI\\arch\\GRUBX64.EFI" in loaders             # respeta mayúsculas reales
    assert not any("Microsoft" in l or "BOOT" in l for l in loaders)
    names = [e.title for e in found]
    assert "Ubuntu" in names and "Arch Linux" in names
    assert all(e.kind == "linux" for e in found)


def test_sin_distros():
    assert selector.detect_linux(fake_fs({"fs0:": {}}), ["fs0:", "fs1:"]) == []
    txt = selector.render(selector.pyos_entries(), 1)               # 5.0.0: sin idioma, inglés
    assert "no installed Linux distribution was found" in txt and "> 2. PyOS Term" in txt
    assert "Your rules." in txt                                     # el lema: marca para el QA


def test_selector_en_el_idioma_del_sistema():
    """5.0.0: la BIOS sale en el idioma que el kernel dejó en la ESP (state/lang)."""
    from pyos.boot import bootmsg

    class Esp(object):
        def __init__(self, data):
            self.data = data

        def read(self, rel):
            return self.data if rel == "state/lang" else None
    assert bootmsg.lang_of(None) == "en-US" and bootmsg.lang_of(Esp(b"xx-YY\n")) == "en-US"
    assert bootmsg.lang_of(Esp(b"es-ES\n")) == "es-ES"
    t = bootmsg.texts("es-419")
    txt = selector.render(selector.pyos_entries(t) + [selector.recovery_entry(t)], 1, "", t,
                          bootmsg.NAMES["es-419"])
    assert "Elige cómo arrancar PyOS" in txt and "terminal de administración" in txt
    assert "PyOS (recuperación)" in txt and "Idioma: Español (Latinoamérica)" in txt
    assert "Your rules." in txt
    for code in bootmsg.BASE:                       # todas las tablas tienen todos los textos
        tt = bootmsg.texts(code)
        assert set(tt) == set(bootmsg.MSG["en"]), code
        assert tt["failed"].count("%s") == 2 and tt["lang"].count("%s") == 1, code
        assert tt["linux_note"].count("%s") == 2, code
        w = max(24, len(tt["prev_title"]) + 1, len(tt["rec_title"]) + 1)
        for line in ("   > 4. %-*s %s" % (w, tt["prev_title"], tt["prev_note"]),
                     "   > 4. %-*s %s" % (w, tt["rec_title"], tt["rec_note"]),
                     "  " + tt["choose"], "  " + tt["waiting"], "  " + tt["no_linux"],
                     "  " + tt["lang"] % "Português (Portugal)"):
            assert len(line) <= 78, (code, line)              # caben en 80 columnas


def test_decodificador_de_teclas():
    d = selector.KeyDecoder()
    assert [d.scancode(x) for x in (0xE0, 0x48)] == [None, "up"]
    assert [d.scancode(x) for x in (0xE0, 0x50)] == [None, "down"]
    assert d.scancode(0x1C) == "enter" and d.scancode(0x03) == 2 and d.scancode(0x83) is None
    assert [d.byte(b) for b in b"\x1b[A"] == [None, None, "up"]
    assert [d.byte(b) for b in b"\x1b[B"] == [None, None, "down"]
    assert d.byte(ord("1")) == 1 and d.byte(13) == "enter" and d.byte(ord("x")) is None


class FakeMachine(object):
    def __init__(self, keys):
        self.console = ScriptConsole([Raw(keys)], eof_at_end=None, timeout=5)
        self.uart = self.console
        self.kbd = None
        self.idles = 0

    def idle(self):
        self.idles += 1
        if self.idles > 200000:
            raise AssertionError("el selector no reaccionó a las teclas")


def test_eleccion_por_numero_y_flechas():
    entries = selector.pyos_entries() + [selector.Entry("Ubuntu", "linux", loader="fs1:\\x.efi")]
    assert selector.choose(FakeMachine(b"3"), entries).title == "Ubuntu"
    assert selector.choose(FakeMachine(b"\r"), entries).mode == "term"          # por defecto: Term
    assert selector.choose(FakeMachine(b"\x1b[A\r"), entries).mode == "look"
    assert selector.choose(FakeMachine(b"\x1b[B\r"), entries).kind == "linux"
    assert selector.choose(FakeMachine(b"9\r"), entries).mode == "term"         # número fuera de rango


def test_firmware_vuelve_al_selector_si_falla_el_chainload(tmp_path):
    from pyos.hal import emulated
    from pyos.tools import mkimage
    img = str(tmp_path / "p.img")
    mkimage.build(img, size_mb=8)
    con = ScriptConsole([Raw(b"3", 0.05), Raw(b"2", 0.3), "halt"], timeout=20)
    m = emulated.Machine(16 << 20, img, con)
    m.boot_entries = lambda: [selector.Entry("Kali Linux", "linux", loader="fs1:\\EFI\\kali\\grubx64.efi")]
    calls = []
    m.chainload = lambda loader: calls.append(loader) or -1
    try:
        from pyos.boot import stage1                  # 2.0: el firmware va en bootloader.zip
        rc = stage1.boot(m, stage1.EspDir(mkimage.esp_dir(img)), None)
    finally:
        m.shutdown()
    out = con.transcript
    assert calls == ["fs1:\\EFI\\kali\\grubx64.efi"]
    assert "Could not start Kali Linux" in out and "Boot mode: PyOS Term" in out
    assert rc == firmware.EXIT_HALT


def test_el_kernel_guarda_el_idioma_y_la_bios_lo_usa(tmp_path):
    """5.0.0: en cada arranque el kernel deja sys.idioma en la ESP (state/lang); en el siguiente,
    el selector sale en ese idioma. El registro técnico sigue en inglés."""
    from pyos.boot import stage1
    from pyos.hal import emulated
    from pyos.tools import mkimage
    img = str(tmp_path / "p.img")
    mkimage.build(img, size_mb=8)
    esp = stage1.EspDir(mkimage.esp_dir(img))
    assert esp.read("state/lang") is None

    def boot(steps, mode):
        con = ScriptConsole(steps, timeout=30)
        m = emulated.Machine(16 << 20, img, con)
        try:
            rc = stage1.boot(m, esp, mode)
        finally:
            m.shutdown()
        return rc, con.transcript
    rc, out = boot(["halt"], "term")                       # sin sys.idioma: es-ES, como libpy
    assert esp.read("state/lang") == b"es-ES\n" and "firmware language set to es-ES" in out
    rc, out = boot(["idioma de", "halt"], "term")         # el cambio se guarda al apagar
    assert esp.read("state/lang") == b"de\n"
    rc, out = boot([Raw(b"2", 0.3), "halt"], None)        # selector: Term con la tecla 2
    assert "Wähle, wie PyOS startet" in out and "Sprache: Deutsch" in out
    assert "Boot mode: PyOS Term" in out and "PyOS bootloader: jumping to kernel_main" in out
    assert "firmware language set" not in out              # no ha cambiado: no se reescribe
