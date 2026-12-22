"""PyOS 3.0: cifrado del volumen de datos en la máquina emulada, de extremo a extremo.

Primera cuenta -> (3.0: el cifrado es opcional y experimental) `usuarios cifrar` -> se cifra con
su contraseña y se enseña la clave de recuperación -> al reiniciar el kernel pide una contraseña o la clave antes de montar nada -> los datos del disco
dejan de estar en claro. Otras cuentas entran en la cabecera al poner su contraseña y salen al
quitarlas. Sin una contraseña ni la clave, no arranca nada."""
import os
import re
import tempfile

from pyos.__main__ import run_machine
from pyos.hal.emulated import Expect, ScriptConsole
from pyos.tools import mkimage
from pyos.kernel.crypto import volcrypt as vc

MEM = 16 << 20
REC = re.compile(r"\b([A-Z2-9]{5}(?:-[A-Z2-9]{5}){4})\b")
ANA = "ana@pyos:"


def first_group(screen):
    return REC.findall(screen)[-1][:5] + "\r"


def first_account(name="ana", pw="claveuno1234"):
    """Primera cuenta y, a mano, `usuarios cifrar` (3.0: ya no se cifra solo)."""
    return [Expect("Nombre (min", name + "\r"), Expect("Contrase", pw + "\r"),
            Expect("Repite", pw + "\r"),
            "usuarios cifrar", Expect("Contraseña de " + name, pw + "\r"),
            Expect("escribe su primer grupo", "XXXXX\r"),          # mal: se vuelve a pedir
            Expect("escribe su primer grupo", first_group)]


def test_la_primera_cuenta_no_cifra_sola_y_cifrar_avisa_de_que_es_experimental():
    img = new_image()
    steps = [Expect("Nombre (min", "ana\r"), Expect("Contrase", "corta\r"),   # < 12: no
             Expect("Repite", "corta\r"),
             Expect("Nombre (min", "ana\r"), Expect("Contrase", "claveuno1234\r"),
             Expect("Repite", "claveuno1234\r"),
             "usuarios cifrado", "usuarios cifrar", Expect("Contraseña de ana", "claveuno1234\r"),
             Expect("escribe su primer grupo", first_group), "usuarios cifrado", "halt"]
    rc, out = boot(img, steps, timeout=240)
    assert "mínimo 12 caracteres" in out
    before = out.split("# usuarios cifrado", 1)[1].split("# usuarios cifrar", 1)[0]
    assert "NO están cifrados" in before and "EXPERIMENTAL" in before
    assert "el cifrado de PyOS es EXPERIMENTAL y no está validado" in out    # en la pantalla segura
    assert "volume key with entropy from host os.urandom" in out


def test_sin_entropia_de_hardware_no_se_cifra(monkeypatch):
    monkeypatch.setenv("PYOS_EMU_SIN_RNG", "1")
    img = new_image()
    steps = [Expect("Nombre (min", "ana\r"), Expect("Contrase", "claveuno1234\r"),
             Expect("Repite", "claveuno1234\r"), "usuarios cifrado", "usuarios cifrar", "halt"]
    rc, out = boot(img, steps, timeout=200)
    assert "entropy: NO hardware source" in out
    assert "no se pueden cifrar: no hay una fuente de entropía de hardware" in out
    assert "PyOS no cifra con una clave que se podría adivinar" in out
    assert "Contraseña de ana" not in out                       # ni siquiera llega a pedirla
    h, _ = vc.load_header(_Esp(img))
    assert h is None


def boot(img, steps, timeout=240, reboots=1, prompt=b"@pyos:"):
    con = ScriptConsole(steps, timeout=timeout, prompt=prompt)
    rc = run_machine(img, MEM, lambda: con, max_reboots=reboots)
    return rc, con.transcript


LAYOUT = {}


def data_region(img):
    _sys, lba, sectors, _total = LAYOUT[img]
    with open(img, "rb") as f:
        f.seek(lba * 512)
        return f.read(sectors * 512)


def new_image(size_mb=8):
    img = os.path.join(tempfile.mkdtemp(), "c.img")
    mkimage.build(img, size_mb=size_mb, account=False)
    from tests.sysfuzz import castellano
    castellano(img)                                   # 5.0.0: los textos que se miran, en castellano
    LAYOUT[img] = mkimage.layout(size_mb, mkimage.SYS_SLOT_MB)
    return img


def test_primera_cuenta_cifra_y_el_arranque_pide_la_contrasena():
    img = new_image()
    secret = "texto-que-no-debe-verse-en-el-disco"
    steps = first_account() + [
        "echo %s > /home/ana/nota.txt" % secret, "sync", "usuarios cifrado", "sleep 30",
        "usuarios cifrado", "reboot",
        Expect("Contraseña o clave: ", "mala\r"),
        Expect("Contraseña o clave: ", "claveuno1234\r"),
        Expect("Usuario: ", "ana\r"), Expect("Contrase", "claveuno1234\r"),
        "cat /home/ana/nota.txt", "usuarios cifrado", "halt"]
    rc, out = boot(img, steps, timeout=300, reboots=2)
    key = REC.findall(out)
    assert key, "no se enseñó la clave de recuperación"
    assert "No coincide" in out                                      # hay que escribirla
    assert "encrypting the data volume" in out
    assert "data volume fully encrypted" in out
    assert "Los datos de este equipo están cifrados" in out.split("# usuarios cifrado", 3)[2]
    assert "No es correcta" in out                                   # la contraseña mala
    assert "crypt: opened with account u1000" in out
    assert secret in out.rsplit("# cat /home/ana/nota.txt", 1)[1]
    raw = data_region(img)
    assert secret.encode() not in raw and b"PYOSUSERS" not in raw    # nada en claro
    h, _ = vc.load_header(_Esp(img))
    assert h["state"] == "cifrado" and sorted(s["who"] for s in h["slots"]) == ["recuperacion", "u1000"]
    assert key[-1].replace("-", "") not in open(_hdr(img), "rb").read().decode()


def test_clave_de_recuperacion_y_otras_cuentas():
    img = new_image()
    steps = first_account() + [
        "sleep 25", "usuarios crear luis", Expect("nueva", "clavedos1234\r"), Expect("Rep", "clavedos1234\r"),
        Expect("Contraseña de ana", "claveuno1234\r"), "usuarios cifrado", "reboot"]
    holder = {}

    def recovery(screen):
        holder["key"] = REC.findall(screen)[0]
        return holder["key"].lower().replace("-", " ") + "\r"       # da igual cómo se escriba
    steps += [Expect("Contraseña o clave: ", recovery),
              Expect("Usuario: ", "ana\r"), Expect("Contrase", "claveuno1234\r"),
              "usuarios quitar luis", Expect("Contraseña de ana", "claveuno1234\r"), "reboot",
              Expect("Contraseña o clave: ", "clavedos1234\r"),            # luis ya no abre
              Expect("Contraseña o clave: ", "claveuno1234\r"),
              Expect("Usuario: ", "ana\r"), Expect("Contrase", "claveuno1234\r"), "halt"]
    rc, out = boot(img, steps, timeout=300, reboots=3)
    assert "crypt: opened with the recovery key" in out
    after_del = out.split("# usuarios quitar luis", 1)[1]
    assert "No es correcta" in after_del and "opened with account u1000" in after_del
    h, _ = vc.load_header(_Esp(img))
    assert sorted(s["who"] for s in h["slots"]) == ["recuperacion", "u1000"]


def test_corte_de_luz_mientras_cifra():
    from pyos.hal.emulated import PowerCut
    img = new_image(size_mb=16)
    steps = first_account() + ["sleep 4", PowerCut(delay=0.5)]
    try:
        boot(img, steps, timeout=120)
    except KeyboardInterrupt:
        pass
    h, _ = vc.load_header(_Esp(img))
    assert h["state"] == "convirtiendo" and 0 < h["mark"] < h["nblocks"]
    rc, out = boot(img, [Expect("Contraseña o clave: ", "claveuno1234\r"),
                         Expect("Usuario: ", "ana\r"), Expect("Contrase", "claveuno1234\r"),
                         "sleep 40", "usuarios cifrado", "ls /home/ana", "halt"], timeout=300)
    assert "crypt: data volume open (convirtiendo" in out
    assert "data volume fully encrypted" in out
    assert "Permission denied" not in out
    fsck = [l for l in out.splitlines() if "fsck: {" in l]           # el corte deja el FS sucio...
    assert all("'errors': 0" in l for l in fsck)                    # ...pero sano


def test_imagen_cifrada_sin_clave_no_monta_y_el_boton_apaga():
    img = new_image()
    boot(img, first_account() + ["sleep 25", "halt"], timeout=200)
    con = ScriptConsole([], timeout=5, prompt=b"@pyos:")         # nadie escribe la contraseña
    rc = run_machine(img, MEM, lambda: con, max_reboots=1)
    out = con.transcript
    assert "Contraseña o clave: " in out
    assert "pyfs: data mounted" not in out and "init: started" not in out
    assert "powered off from the password prompt" in out


class _Esp(object):
    def __init__(self, img):
        self.base = mkimage.esp_dir(img)

    def read(self, rel):
        try:
            with open(os.path.join(self.base, rel), "rb") as f:
                return f.read()
        except OSError:
            return None


def _hdr(img):
    h, which = vc.load_header(_Esp(img))
    return os.path.join(mkimage.esp_dir(img), vc.HEADER_FILES[which])


def test_ctrl_alt_supr_en_la_peticion_de_arranque_reinicia():
    from pyos.hal.emulated import Sak
    img = new_image()
    boot(img, first_account() + ["sleep 25", "halt"], timeout=200)
    con = ScriptConsole([Expect("Contraseña o clave: ", "cla"), Sak(0.5),
                         Expect("Contraseña o clave: ", "claveuno1234\r"),
                         Expect("Usuario: ", "ana\r"), Expect("Contrase", "claveuno1234\r"), "halt"],
                        timeout=120, prompt=b"@pyos:")
    run_machine(img, MEM, lambda: con, max_reboots=2)
    out = con.transcript
    assert "Ctrl+Alt+Del without a secure screen" in out and "Rebooting..." in out
    assert out.count("Contraseña o clave: ") >= 2
    assert "opened with account u1000" in out and "KERNEL PANIC" not in out


def test_actualizar_con_los_datos_cifrados():
    """El arranque de prueba de una 3.0.x pide la contraseña y se confirma, se puede volver a la
    3.0.0, y las herramientas del anfitrión no escriben en la imagen cifrada sin contraseña. (Que
    no se pase a una 2.x lo prueba test_v3_cifrado_unit.)"""
    from pyos.hal.emulated import elevated
    from pyos.tools import release
    from tests.sysfuzz import add_files
    from tests.uc_harness import T0
    keys = mkimage.BuildKeys.ephemeral(build="pruebas")
    img = os.path.join(tempfile.mkdtemp(), "u.img")
    mkimage.build(img, size_mb=16, keys=keys, account=False,
                  cmdline=mkimage.DEFAULT_CMDLINE + " uc.stable=1 uc.watchdog=120",
                  release=mkimage.Release(keys, version="3.0.0", released=T0))

    def ucb(version, min_from):
        sysimg, _ = mkimage.build_system_volume(mkimage.system_files())
        rel = mkimage.Release(keys, version=version, system=sysimg, change="P", min_from=min_from,
                              released="2026-02-01T00:00:00Z")
        return release.make_ucb(rel, keys.chain)
    # los paquetes van al volumen antes de cifrarlo (en la vida real llegan por la red o un USB)
    add_files(img, {"/root/up.ucb": ucb("3.0.1", "3.0.0")})
    steps = first_account() + [
        "sleep 30", "usuarios cifrado",
        *elevated("uc importar /root/up.ucb", "claveuno1234"), "reboot",
        Expect("Contraseña o clave: ", "claveuno1234\r"),
        Expect("Usuario: ", "ana\r"), Expect("Contrase", "claveuno1234\r"),
        "sleep 3", "uc estado", *elevated("uc volver", "claveuno1234"), "halt"]
    rc, out = boot(img, steps, timeout=300, reboots=3)
    assert "encrypting the data volume" in out           # (puede no haber terminado)
    assert "PyOS 3.0.1 preparado en el conjunto B" in out
    assert ("TRIAL boot of PyOS 3.0.1" in out or "arranque de PRUEBA de PyOS 3.0.1" in out)
    assert ("update confirmed: PyOS 3.0.1" in out or "actualización confirmada: PyOS 3.0.1" in out)
    assert "crypt: opened with account u1000" in out.split("Rebooting...", 1)[1]
    # volver a la 3.0.0 sí (sabe abrir los datos)
    assert "el próximo arranque usará PyOS 3.0.0" in out
    try:
        add_files(img, {"/root/x": b"x"})
        wrote = True
    except RuntimeError as e:
        wrote = False
        assert "cifrados" in str(e)
    assert not wrote

