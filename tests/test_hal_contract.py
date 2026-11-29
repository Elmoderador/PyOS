"""Contrato HAL v1 (kernel/hal_contract.py): la HAL emulada lo cumple en ejecución y la UEFI
(que solo funciona sobre hardware) se comprueba de forma estática sobre su código."""
import ast
from pathlib import Path

from pyos.hal.emulated import Machine, ScriptConsole
from pyos.kernel import hal_contract as hc

HAL = Path(__file__).resolve().parent.parent / "pyos" / "hal"


def _emulated(tmp_path):
    disk = tmp_path / "d.img"
    disk.write_bytes(bytes(1 << 20))
    return Machine(4 << 20, str(disk), ScriptConsole([], timeout=1))


def test_la_hal_emulada_cumple_el_contrato(tmp_path):
    m = _emulated(tmp_path)
    assert hc.check(m) == []
    caps = hc.capabilities(m)
    assert "framebuffer" in caps and "mouse" in caps and "kbd" not in caps   # sin teclado PS/2
    a = m.clock()
    assert m.clock() >= a and isinstance(m.wall(), float)
    m.disk.write(3, b"x" * 512)
    assert m.disk.read(3, 1) == b"x" * 512
    m.ram.write(100, b"abc")
    assert m.ram.read(100, 3) == b"abc" and len(m.random_bytes(16)) == 16
    m.disk.close()


def test_el_contrato_detecta_lo_que_falta(tmp_path):
    m = _emulated(tmp_path)

    class Rota(object):
        pass

    r = Rota()
    for name in hc.REQUIRED:
        if name not in ("disk", "kind"):
            setattr(r, name, getattr(m, name))
    r.disk = object()                     # sin read/write...
    r.kind = 3
    bad = hc.check(r)
    assert "disk.read" in bad and "disk.flush" in bad
    r.disk = m.disk
    r.random_bytes = lambda n: b"x"
    assert set(hc.check(r)) == {"kind (debe ser str)", "random_bytes(n) (debe devolver n bytes)"}
    r.kind = "x"
    r.random_bytes = m.random_bytes
    r.mouse = object()                    # opcional presente pero incompleto
    assert "mouse.mouse_bytes" in hc.check(r)
    m.disk.close()


def _members(tree, cls):
    """Métodos y atributos self.X asignados en cualquier método de la clase `cls`."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == cls:
            names = set()
            for item in ast.walk(node):
                if isinstance(item, ast.FunctionDef):
                    names.add(item.name)
                elif isinstance(item, ast.Attribute) and isinstance(item.value, ast.Name) \
                        and item.value.id == "self" and isinstance(item.ctx, ast.Store):
                    names.add(item.attr)
                elif isinstance(item, ast.Assign):
                    names.update(t.id for t in item.targets if isinstance(t, ast.Name))
            return names
    raise AssertionError("no existe la clase %s" % cls)


def test_la_hal_uefi_cumple_el_contrato_estaticamente():
    uefi = ast.parse((HAL / "uefi.py").read_text(encoding="utf-8"))
    gfx = ast.parse((HAL / "uefi_gfx.py").read_text(encoding="utf-8"))
    machine = _members(uefi, "Machine")
    for name in hc.REQUIRED:
        assert name in machine, "uefi.Machine no tiene %s" % name
    classes = {"ram": (uefi, "PhysRAM"), "disk": (uefi, "FatFileDisk"),
               "console": (uefi, "FirmwareConsole"), "uart": (uefi, "UART16550"),
               "kbd": (gfx, "I8042"), "mouse": (gfx, "I8042")}
    for attr, (tree, cls) in classes.items():
        spec = hc.REQUIRED.get(attr, hc.OPTIONAL.get(attr))
        members = _members(tree, cls)
        for m in spec:
            assert m in members, "%s (%s) no tiene %s" % (cls, attr, m)
