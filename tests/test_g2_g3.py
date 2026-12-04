"""Monitor (G2) y Diagnóstico ampliado (G3)."""
from pyos.hal.emulated import FileDisk
from pyos.kernel.update import bootfmt
from tests.secbench import _image
from tests.test_sec import boot


def _block(out, cmd):
    return out.split("# " + cmd, 1)[1].split("prueba@pyos:", 1)[0]


def test_monitor_da_los_mismos_datos_que_proc():
    out = boot(_image(), ["monitor --una-vez", "ls /proc", "df", "halt"], timeout=60)
    mon = _block(out, "monitor --una-vez")
    pids = sorted(int(l.split()[0]) for l in mon.splitlines() if l[:5].strip().isdigit())
    procs = sorted(int(n.strip("/")) for n in _block(out, "ls /proc").split() if n.strip("/").isdigit())
    stable = [p for p in pids if p in procs]
    assert len(stable) >= len(pids) - 1 and 1 in stable      # el propio monitor ya no existe
    free = int([l for l in mon.splitlines() if l.startswith("Volumen data")][0].split("(")[1].split()[0])
    df = _block(out, "df").splitlines()[-1].split()
    assert free * 4 == int(df[3])                              # mismos bloques libres que df
    assert "Volumen system /bin" in mon and "solo lectura" in mon
    assert "eventd=activo" in mon and "init.py" in mon


def test_monitor_interactivo_sale_con_q():
    from pyos.hal.emulated import Raw
    out = boot(_image(), ["monitor", Raw(b"q", 1.5), Raw(b"echo fuera\r", 0.5), "halt"], timeout=60)
    assert "PyOS Monitor" in out and "fuera" in out


def test_diag_comprueba_el_sistema_entero_y_el_arranque():
    img = _image()
    out = boot(img, ["diag", "halt"], timeout=120)
    first = _block(out, "diag")
    assert "verity:" in first and "0 alterados" in first
    assert "arrancado: conjunto A" in first and "conjunto B: vacía" in first
    assert "claves: raíz pyos-root-dev, 1 de firma" in first
    assert "SIN PROBLEMAS" in first
    from pyos.kernel.crypto.manifest import parse_manifest
    d = FileDisk(img)              # un bloque del sistema alterado (libre: el sistema arranca)
    rec, _ = bootfmt.read_record(d)
    m = parse_manifest(bootfmt.read_set_header(d, 0)[0])
    nb, _ = bootfmt.split_system(m["components"]["system"]["size"])
    victim = nb - 2
    lba = bootfmt.sys_lba(rec, 0) + 8 * victim
    raw = bytearray(d.read(lba, 1))
    raw[3] ^= 0x40
    d.write(lba, bytes(raw))
    d.close()
    out = boot(img, ["diag -o /root/d.txt", "cat /root/d.txt", "halt"], timeout=120)
    rep = _block(out, "cat /root/d.txt")
    assert "1 alterados" in rep and "bloques alterados: %d" % victim in rep
    assert "PROBLEMAS: volumen de sistema con 1 bloques alterados" in rep
