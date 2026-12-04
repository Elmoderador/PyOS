"""3.0 (cierre de la release): procedimiento para poner las claves .key definitivas.

Una máquina con la versión anterior solo acepta la nueva si los registros de claves (UCKEYREC)
de la nueva dan de alta su clave de release con un `seq` mayor que el que ya tiene, firmados por
la MISMA raíz. Sin `keychain.ucb`, una release.key nueva sale anunciada otra vez con seq 1, que
la máquina ya tiene: la salta y rechaza el manifiesto. `release keychain` construye la cadena
correcta y `verificar_release` (comprobar_continuidad) lo comprueba antes de publicar.

Todas las claves de estas pruebas son desechables (BuildKeys.ephemeral / new_seed) y viven en
carpetas temporales; ninguna es definitiva."""
import os

import pytest

from pyos.kernel.update import trust
from pyos.tools import ed25519sign, mkimage, release
from tests.test_uc_sys import add_files, after, image, run
from pyos.hal.emulated import elevated  # noqa: E402

import importlib.util

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "verificar_release", os.path.join(ROOT, "scripts/release/verificar_release.py"))
verificar = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verificar)


def key_dir(tmp, name, root, rec, rel):
    d = os.path.join(str(tmp), name)
    os.makedirs(d)
    for role, (kid, seed, _pub) in (("root", root), ("recovery", rec), ("release", rel)):
        release.save_key(os.path.join(d, role + ".key"), kid, seed)
    return d


def prev_release(tmp, chain):
    """Los keyrec-N de la Release anterior, como se bajan de GitHub."""
    d = os.path.join(str(tmp), "anterior")
    os.makedirs(d)
    for rec, sig in chain:
        seq = int([l for l in rec.decode().splitlines() if l.startswith("seq: ")][0][5:])
        with open(os.path.join(d, "keyrec-%d" % seq), "wb") as f:
            f.write(rec)
        with open(os.path.join(d, "keyrec-%d.sig" % seq), "wb") as f:
            f.write(sig)
    return d


def new_key(kid):
    seed = ed25519sign.new_seed()
    return (kid, seed, ed25519sign.public_key(seed))


class Inf(object):
    def __init__(self):
        self.res = []

    def ok(self, cond, que, detalle=""):
        self.res.append((bool(cond), que, detalle))
        return cond

    @property
    def fallos(self):
        return [q for c, q, _ in self.res if not c]


def device_keyring(old):
    """El anillo de una máquina que instaló la versión anterior."""
    kr, errors = trust.replay(old.chain, old.root[::2], old.recovery[::2])
    assert not errors
    kr.anchors = (old.root[::2], old.recovery[::2])       # lo que hace anillo_anterior
    return kr


def continuidad(old, new_keys, version="3.0.0", change="U"):
    rel = mkimage.Release(new_keys, version=version, change=change, min_from="2.0.0",
                          released="2026-12-01T00:00:00Z", system=b"\0" * (4096 * 4))
    inf = Inf()
    from pyos.kernel.crypto.manifest import parse_manifest
    verificar.comprobar_continuidad(inf, device_keyring(old), {
        "manifest": rel.manifest, "sig": rel.sig, "chain": list(new_keys.chain),
        "m": parse_manifest(rel.manifest), "anchors": (new_keys.root[::2], new_keys.recovery[::2])})
    return inf


@pytest.fixture
def old():
    return mkimage.BuildKeys.ephemeral(build="pruebas")       # la 2.0.1: raíz, recuperación, release


def test_mismas_claves_no_cambia_la_cadena(tmp_path, old):
    d = key_dir(tmp_path, "claves", old.root, old.recovery, old.release)
    chain, changes = release.build_keychain(d, prev_release(tmp_path, old.chain))
    assert chain == old.chain and changes == []
    k = release.keys_from_dir(d)                              # sin keychain.ucb: la de siempre
    assert continuidad(old, k).fallos == []


def test_release_key_nueva_sin_keychain_la_rechazaria_la_version_anterior(tmp_path, old):
    d = key_dir(tmp_path, "claves", old.root, old.recovery, new_key("pyos-release-2"))
    k = release.keys_from_dir(d)                              # anuncia la nueva con seq 1
    assert [q for q in continuidad(old, k).fallos] == [
        "versión anterior: acepta el manifiesto firmado de esta versión"]


def test_release_key_nueva_con_keychain(tmp_path, old):
    new = new_key("pyos-release-2")
    d = key_dir(tmp_path, "claves", old.root, old.recovery, new)
    assert release.main(["keychain", d, "--anterior", prev_release(tmp_path, old.chain)]) == 0
    k = release.keys_from_dir(d)                              # lee keychain.ucb
    assert len(k.chain) == 2 and k.chain[0] == old.chain[0]   # el seq 1 de la anterior, intacto
    inf = continuidad(old, k)
    assert inf.fallos == [], inf.res
    # una instalación nueva (anclas de la imagen 3.0.0 = las mismas raíz y recuperación)
    kr, errors = trust.replay(k.chain, old.root[::2], old.recovery[::2])
    assert not errors and new[0] in kr.keys
    with pytest.raises(SystemExit):                           # no pisa un keychain.ucb existente
        release.main(["keychain", d, "--anterior", prev_release(tmp_path / "b", old.chain)])


def test_retirar_la_anterior(tmp_path, old):
    new = new_key("pyos-release-2")
    d = key_dir(tmp_path, "claves", old.root, old.recovery, new)
    chain, changes = release.build_keychain(d, prev_release(tmp_path, old.chain), retire=True)
    assert len(chain) == 3 and "baja de pyos-release-dev" in changes[1]
    kr, errors = trust.replay(chain, old.root[::2], old.recovery[::2])
    assert not errors
    assert old.release[0] not in kr.manifest_keys()           # no se instala nada nuevo con ella
    assert old.release[0] in kr.boot_keys()                   # pero lo instalado sigue arrancando


@pytest.mark.parametrize("cual", ["root", "recovery"])
def test_rotar_raiz_o_recuperacion_no_esta_soportado(tmp_path, old, cual):
    root = new_key("pyos-root-2") if cual == "root" else old.root
    rec = new_key("pyos-recovery-2") if cual == "recovery" else old.recovery
    d = key_dir(tmp_path, "claves", root, rec, new_key("pyos-release-2"))
    if cual == "recovery":
        # la cadena anterior solo la firma la raíz, así que build_keychain no lo ve; lo para el
        # verificador: las máquinas viejas seguirían confiando en la recuperación vieja
        release.main(["keychain", d, "--anterior", prev_release(tmp_path, old.chain)])
        assert continuidad(old, release.keys_from_dir(d)).fallos == [
            "misma clave de recuperación que la versión anterior (las máquinas viejas siguen "
            "confiando en la suya)"]
        return
    with pytest.raises(SystemExit) as e:
        release.build_keychain(d, prev_release(tmp_path, old.chain))
    assert "no está soportado" in str(e.value)


def test_manifiesto_combinado_no_pasa_la_continuidad(old):
    """La 3.0.0 debe publicarse con un solo tipo (U): un U+P+S lo rechaza el analizador 2.0.1."""
    inf = continuidad(old, old, change={"kernel": "U", "system": "P", "bootloader": "S"})
    assert inf.fallos == ["manifiesto de un solo tipo (lo leen los analizadores 2.x)"]


def test_de_extremo_a_extremo_maquina_vieja_acepta_la_release_key_nueva(tmp_path):
    """Imagen hecha con las claves «2.0.1»; actualización firmada con una release.key nueva y el
    keychain.ucb de `release keychain`: se importa, arranca en prueba y se confirma."""
    keys, img = image()
    new = new_key("pyos-release-2")
    d = key_dir(tmp_path, "claves", keys.root, keys.recovery, new)
    assert release.main(["keychain", d, "--anterior", prev_release(tmp_path, keys.chain)]) == 0
    k = release.keys_from_dir(d)
    files = mkimage.system_files()
    files["/bin/novedad.py"] = b"def main(a):\n    print('firmada con la clave nueva')\n"
    sysimg, _ = mkimage.build_system_volume(files)
    rel = mkimage.Release(k, version="2.0.1", system=sysimg, min_from="2.0.0", change="P",
                          released="2026-02-01T00:00:00Z")
    sin = mkimage.Release(release.keys_from_dir(key_dir(tmp_path, "sin", keys.root, keys.recovery, new)),
                          version="2.0.1", system=sysimg, min_from="2.0.0", change="P",
                          released="2026-02-01T00:00:00Z")
    add_files(img, {"/root/up.ucb": release.make_ucb(rel, k.chain),
                    "/root/sin.ucb": release.make_ucb(sin, sin.keys.chain)})
    rc, out = run(img, [*elevated("uc importar /root/sin.ucb"), *elevated("uc importar /root/up.ucb"),
                        "reboot", "sleep 3", "novedad", "uc estado", "halt"], reboots=4, timeout=300)
    sin_out = out.split("uc importar /root/sin.ucb", 1)[1].split("uc importar /root/up.ucb", 1)[0]
    assert "preparado" not in sin_out, sin_out                     # sin keychain: rechazada
    assert "almacén de claves: add pyos-release-2" in out
    assert "firmada con la clave nueva" in out
    assert "PyOS instalado:  2.0.1" in after(out, "uc estado")


def test_kernel_y_bootloader_reproducibles_con_las_claves_publicas():
    """verificar_release --reproducir: con solo las claves públicas, este código da exactamente
    el kernel y el bootloader del manifiesto firmado; con otro código (un byte), no."""
    from pyos.kernel.crypto.manifest import parse_manifest
    k = mkimage.BuildKeys.ephemeral(build="publicación")
    rel = mkimage.Release(k, version="3.0.0", change="U", released="2026-12-01T00:00:00Z",
                          min_from="2.0.1")
    disco = {"m": parse_manifest(rel.manifest)}
    pub = {"root": k.root[::2], "recovery": k.recovery[::2], "release": k.release[::2]}
    inf = Inf()
    verificar.comprobar_reproducible(inf, disco, pub)
    assert inf.fallos == [] and len(inf.res) == 2, inf.res
    disco["m"]["components"]["kernel"]["sha256"] = "0" * 64
    inf = Inf()
    verificar.comprobar_reproducible(inf, disco, pub)
    assert inf.fallos == ["reproducible: kernel de este código = el del manifiesto"]
