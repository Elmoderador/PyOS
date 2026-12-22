"""UC de extremo a extremo en la máquina emulada: etapa 1 -> bootloader.zip -> kernel -> init,
con paquetes .ucb firmados con claves de prueba (T-UC-6, 7, 11 en la HAL emulada, 24, 27, 30).
T-UC-11 en QEMU + OVMF está en tests/uefi_update.py."""
import os
import tempfile

from pyos.__main__ import run_machine
from pyos.hal.emulated import ScriptConsole
from pyos.tools import mkimage, release
from tests.sysfuzz import add_files
from tests.uc_harness import T0
from pyos.hal.emulated import elevated  # noqa: E402

MEM = 16 << 20


def image(cmdline_extra="uc.stable=1 uc.watchdog=8"):
    keys = mkimage.BuildKeys.ephemeral(build="pruebas")
    d = tempfile.mkdtemp()
    img = os.path.join(d, "u.img")
    # 12 MiB (antes 8): algunas pruebas guardan dos .ucb en /root y desde 2.1 el volumen de
    # sistema lleva el código precompilado (pvmcode, ~0,6 MB más por .ucb)
    mkimage.build(img, size_mb=12, keys=keys, cmdline=mkimage.DEFAULT_CMDLINE + " " + cmdline_extra,
                  release=mkimage.Release(keys, version="2.0.0", released=T0))
    return keys, img


def update(keys, img, extra_files=None, version="2.0.1", **kw):
    files = mkimage.system_files()
    files.update(extra_files or {})
    sysimg, _ = mkimage.build_system_volume(files)
    kw.setdefault("released", "2026-02-01T00:00:00Z")
    kw.setdefault("change", "P")
    rel = mkimage.Release(keys, version=version, system=sysimg, min_from="2.0.0", **kw)
    add_files(img, {"/root/up.ucb": release.make_ucb(rel, keys.chain)})
    return rel


def run(img, steps, reboots=6, timeout=240):
    con = ScriptConsole(steps, timeout=timeout)
    rc = run_machine(img, MEM, lambda: con, max_reboots=reboots)
    return rc, con.transcript


def after(out, cmd):
    return out.split("# " + cmd, 1)[1].split("prueba@pyos:", 1)[0]


def test_t_uc_11_actualizar_confirmar_y_volver():
    keys, img = image()
    update(keys, img, {"/bin/novedad.py": b"def main(a):\n    print('soy la 2.0.1')\n"})
    rc, out = run(img, [*elevated("uc importar /root/up.ucb"), "reboot",
                        "sleep 3", "uc estado", "novedad", "uc historial", *elevated("uc volver"), "reboot",
                        "uc estado", "novedad", "halt"])
    assert rc == 0
    assert "PyOS 2.0.1 preparado en el conjunto B" in out
    assert "set B (2.0.1, stable, on trial" in out          # 5.0.0: registro del cargador en inglés
    assert "update confirmed: PyOS 2.0.1 is now the good version" in out
    st = out.split("# uc estado", 2)
    assert "PyOS instalado:  2.0.1 (stable), conjunto B" in st[1]
    assert "soy la 2.0.1" in after(out, "novedad")
    hist = after(out, "uc historial")
    assert "2.0.0 -> 2.0.1 stable kernel,system,bootloader preparado" in hist and "confirmado" in hist
    assert "el próximo arranque usará PyOS 2.0.0 (conjunto A)" in out
    assert "PyOS instalado:  2.0.0 (stable), conjunto A" in st[2]
    assert "orden no encontrada" in out.split("# novedad", 2)[2]


def test_t_uc_6_7_24_27_version_rota_vuelve_sola_y_restaura_etc():
    """La versión nueva trae un ucd (servicio esencial) que muere al arrancar: init no confirma,
    el watchdog reinicia, se agotan los 3 intentos, vuelve la 2.0.0 y /etc se restaura."""
    keys, img = image()
    update(keys, img, {"/sbin/ucd.py": b"def main(a):\n    exit(3)\n"})
    add_files(img, {"/etc/marca": b"original\n"})            # 3.0: /etc es del sistema
    rc, out = run(img, [*elevated("uc importar /root/up.ucb"), "reboot",
                        *elevated("-c fs.admin write /etc/marca cambiada-en-la-2.0.1"), "sleep 30",
                        "sleep 30", "sleep 30", "sleep 30",
                        "uc estado", "cat /etc/marca", "uc historial", "ls -l /etc/pyos", "halt"],
                  reboots=8, timeout=400)
    assert "TRIAL boot of PyOS 2.0.1" in out
    assert "update confirmed" not in out
    assert "watchdog" in out
    assert "the update to 2.0.1 was never confirmed: went back to 2.0.0" in out
    tail = out.rsplit("# uc estado", 1)[1]
    assert "PyOS instalado:  2.0.0 (stable), conjunto A" in tail and "mala" in tail
    assert "original" in after(out, "cat /etc/marca") or "original" in tail
    assert "vuelta-atras" in tail
    # 3.0: la restauración conserva dueños y permisos (la 2.x dejaba las cuentas con 644)
    assert "users   -rw------- uid 0" in tail.split("# ls -l /etc/pyos", 1)[1]


def test_t_uc_8_usuario_sin_update_stage_y_paquete_manipulado():
    keys, img = image()
    rel = update(keys, img)
    blob = bytearray(release.make_ucb(rel, keys.chain))
    i = blob.index(b"UCMANIFEST 1") + 40
    blob[i] ^= 1
    add_files(img, {"/root/malo.ucb": bytes(blob), "/bin/intenta.py": b"""
include("/lib/uclib.py")
def main(a):
    for n in (102, 103, 104, 105, 106, 107, 108, 109):
        print("SYS", n, syscall(n, b"x", b"y") if n < 104 else syscall(n))
"""})
    rc, out = run(img, ["intenta", *elevated("uc importar /root/malo.ucb"), "uc estado", "halt"])
    for n in (102, 103, 104, 105, 106, 107, 108, 109):
        assert "SYS %d -1" % n in out                      # EPERM sin update.stage
    assert "actualización rechazada" in out
    assert "conjunto B:    vacía" in out


def test_t_uc_28_importar_desde_la_entrada_estandar():
    keys, img = image()
    update(keys, img, {"/bin/novedad.py": b"def main(a):\n    print('desde stdin')\n"})
    # 3.0: importar necesita update.stage (elevar). Lo elevado no lee del teclado, así que la
    # tubería va dentro de un guion que se ejecuta elevado.
    add_files(img, {"/root/imp.sh": b"cat /root/up.ucb | uc importar -\n"})
    rc, out = run(img, [*elevated("-c update.stage,fs.admin sh /root/imp.sh"), "uc estado", "halt"])
    assert "PyOS 2.0.1 preparado en el conjunto B" in out
    assert "conjunto B:    probando 2.0.1" in out


def test_g1_ac5_avisos_de_uc_al_entrar():
    keys, img = image()
    update(keys, img)
    rc, out = run(img, [*elevated("uc importar /root/up.ucb"), "sh", "exit", "halt"])
    assert "[UC] PyOS 2.0.1 preparado: reinicia para probarlo (reboot)" in out


def test_t_uc_7_ucd_nuevo_que_se_cuelga():
    """La 2.0.1 trae un ucd que arranca pero no responde (no registra su canal): svcd avisa, el
    arranque de prueba NO se confirma, y 'uc volver' (por uc-lite, sin ucd) vuelve a la 2.0.0."""
    keys, img = image("uc.stable=1 uc.watchdog=600")
    update(keys, img, {"/sbin/ucd.py": b"def main(a):\n    while True:\n        sleep_ms(60000)\n"})
    rc, out = run(img, [*elevated("uc importar /root/up.ucb"), "reboot", "sleep 8", "uc estado",
                        *elevated("uc volver"), "reboot", "uc estado", "halt"], reboots=6, timeout=400)
    assert "TRIAL boot of PyOS 2.0.1" in out
    assert "ucd was not ready within 5000 ms" in out and "not counted as healthy" in out
    assert "update confirmed" not in out
    trial = out.split("# uc estado", 2)[1]
    assert "2.0.1" in trial
    assert "el próximo arranque usará PyOS 2.0.0 (conjunto A)" in after(out, "elevar uc volver")
    assert "PyOS instalado:  2.0.0 (stable), conjunto A" in out.split("# uc estado", 2)[2]


def test_t_uc_32_recuperacion_sin_ucd_y_entrada_del_menu():
    """2.0.1 confirmada. (1) Con ucd parado, 'uc volver' usa uc-lite y update_rollback.
    (2) Desde el menú de arranque, la entrada "versión anterior" arranca la 2.0.0 (UC-61)."""
    from pyos.boot import stage1
    keys, img = image()
    update(keys, img)
    rc, out = run(img, [*elevated("uc importar /root/up.ucb"), "reboot", "sleep 3", *elevated("svc stop ucd"),
                        *elevated("uc volver"), "uc estado", "halt"])
    assert "update confirmed: PyOS 2.0.1" in out
    assert "el próximo arranque usará PyOS 2.0.0 (conjunto A)" in after(out, "elevar uc volver")
    # (2) otra imagen: se confirma la 2.0.1 y se elige "versión anterior" en el menú.
    keys, img = image()
    update(keys, img)
    rc, out = run(img, [*elevated("uc importar /root/up.ucb"), "reboot", "sleep 3", "uc estado", "halt"])
    assert "PyOS instalado:  2.0.1 (stable), conjunto B" in out.rsplit("# uc estado", 1)[1]
    orig = stage1.load_firmware
    picked = []

    def load(esp, say):
        fw, info = orig(esp, say)
        if fw is not None:
            sel = fw.selector

            def choose(machine, entries, info="", *rest):          # 5.0.0: + textos e idioma
                prev = [e for e in entries if e.kind == "pyos-prev"]
                picked.append([e.kind for e in entries])
                return prev[0]
            sel.choose = choose
        return fw, info
    stage1.load_firmware = load
    try:
        con = ScriptConsole(["uc estado", "halt"], timeout=200)
        run_machine(img, MEM, lambda: con, max_reboots=2, mode=None)
    finally:
        stage1.load_firmware = orig
    assert picked and "pyos-prev" in picked[0]
    st = con.transcript.rsplit("# uc estado", 1)[1]
    assert "PyOS instalado:  2.0.0 (stable), conjunto A" in st, st


def test_t_uc_13_planificador_durante_la_actualizacion():
    """T-UC-13: durante `uc importar` (update_begin/write/finish/activate) ningún hueco entre
    sondeos de interrupciones pasa de 0,2 s. Se mide en la máquina emulada sobre el CPython del
    anfitrión (nativo); en la batería de 3.6 es la medida que pide la especificación."""
    import re
    keys, img = image()
    update(keys, img)
    rc, out = run(img, ["sleep 2", "cat /proc/uptime", *elevated("uc importar /root/up.ucb"),
                        "cat /proc/uptime", "cat /proc/latency", "halt"])
    assert "PyOS 2.0.1 preparado en el conjunto B" in out
    ups = re.findall(r"# cat /proc/uptime\n([\d.]+)", out)
    t0, t1 = int(float(ups[0])), int(float(ups[1])) + 1
    lat = after(out, "cat /proc/latency")
    gaps = dict((int(a), int(b)) for a, b in re.findall(r"^s (\d+) (\d+)$", lat, re.M))
    during = [gaps[s] for s in range(t0, t1 + 1) if s in gaps]
    assert during, lat
    print("T-UC-13: max %d us en %d s de actualizacion" % (max(during), len(during)))
    assert max(during) <= 200000, (max(during), during)


def test_t_uc_30_changelog_con_otro_hash_se_rechaza():
    """El changelog va por SHA-256 en el manifiesto firmado: uno cambiado aborta la instalación
    (después de escribir los componentes) y el conjunto B no queda preparado (UC-2)."""
    keys, img = image()
    files = mkimage.system_files()
    sysimg, _ = mkimage.build_system_volume(files)
    rel = mkimage.Release(keys, version="2.0.1", system=sysimg, change="P", min_from="2.0.0",
                          released="2026-02-01T00:00:00Z")
    rel.changelog = rel.changelog + b"\nlinea colada\n"
    add_files(img, {"/root/up.ucb": release.make_ucb(rel, keys.chain)})
    rc, out = run(img, [*elevated("uc importar /root/up.ucb"), "uc estado", "uc historial", "halt"])
    assert "el changelog no coincide con su SHA-256" in out
    st = after(out, "uc estado")
    assert "probando" not in st and ("conjunto B:    mala" in st or "conjunto B:    vacía" in st), st
    assert "abortado" in after(out, "uc historial")
