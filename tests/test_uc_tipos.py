"""3.0: varios tipos de cambio a la vez en el manifiesto de UC (P+S...) y la política uc.tipos.

Una versión con Patch y seguridad se identifica como las dos cosas (`type: P+S`), y `uc.tipos=S`
la instala sola: una corrección de seguridad no queda oculta ni bloqueada por otro tipo de
cambio. Compatibilidad: un manifiesto de un solo tipo se escribe igual que en la 2.x (lo leen
los analizadores anteriores); uno combinado lo rechaza un analizador 2.x (falla cerrado); un
manifiesto antiguo con un solo `type` que ocultaba un componente S se lee por su contenido."""
import ast
import os
import subprocess
import types

import pytest

from pyos.kernel.crypto import manifest as mf
from pyos.tools import mkimage, ups

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def keys():
    return mkimage.BuildKeys.ephemeral(build="pruebas")


def rel(keys, change, version="2.0.1"):
    sysimg = b"\0" * (4096 * 4)
    return mkimage.Release(keys, version=version, change=change, min_from="2.0.0",
                           released="2026-02-01T00:00:00Z", system=sysimg)


def ring(keys):
    """Anillo de claves como el que da el kernel: la clave de release de estas pruebas."""
    return {keys.release[0]: {"pubkey": keys.release[2], "channels": list(keys.release_channels)}}


def _line(manifest, prefix):
    return [l for l in manifest.decode().splitlines() if l.startswith(prefix)]


# ---------------------------------------------------------------- formato
@pytest.mark.parametrize("change,kinds,type_line", [
    ("P", ["P"], "type: P"),                                              # P exclusivamente
    ("S", ["S"], "type: S"),                                              # S exclusivamente
    ({"kernel": "S", "system": "P", "bootloader": "none"}, ["P", "S"], "type: P+S"),   # P+S
    ("P+S", ["P", "S"], "type: P+S"),                                     # un componente con las dos
    ({"kernel": "U", "system": "S", "bootloader": "P"}, ["U", "P", "S"], "type: U+P+S"),
])
def test_tipos_en_el_manifiesto(keys, change, kinds, type_line):
    r = rel(keys, change)
    assert _line(r.manifest, "type: ") == [type_line]
    m = mf.parse_manifest(r.manifest)
    assert m["kinds"] == kinds and not m["type_legacy"]
    assert ups.kinds_of({c: v["change"] for c, v in m["components"].items()}) == set(kinds)


def test_p_mas_s_va_firmado_y_no_se_puede_rebajar(keys):
    r = rel(keys, {"kernel": "S", "system": "P", "bootloader": "none"})
    m = mf.verify_manifest(r.manifest, r.sig, ring(keys))         # la firma cubre el tipo
    assert m["kinds"] == ["P", "S"]
    tampered = r.manifest.replace(b"type: P+S", b"type: P")       # intentar ocultar la S
    with pytest.raises(mf.ManifestError) as e:
        mf.verify_manifest(tampered, r.sig, ring(keys))
    assert "firma no válida" in str(e.value)


@pytest.mark.parametrize("bad", ["S+P", "P+P", "P+", "+S", "P+none", "p+s", "P S", "P,S", "", "X"])
def test_tipos_mal_escritos_se_rechazan(keys, bad):
    r = rel(keys, "P")
    data = r.manifest.replace(b"type: P\n", ("type: %s\n" % bad).encode())
    with pytest.raises(mf.ManifestError):
        mf.parse_manifest(data)
    data = r.manifest.replace(b"change=P ", ("change=%s " % bad).encode(), 1)
    with pytest.raises(mf.ManifestError):
        mf.parse_manifest(data)


def test_type_que_no_es_la_union_se_rechaza(keys):
    r = rel(keys, "P")
    for t in (b"P+S", b"U", b"S"):                 # P+S sin componente S; U o S sin serlo
        with pytest.raises(mf.ManifestError):
            mf.parse_manifest(r.manifest.replace(b"type: P\n", b"type: " + t + b"\n"))


# ---------------------------------------------------------------- compatibilidad
def test_manifiesto_antiguo_de_un_solo_type_con_un_componente_s(keys):
    """Antes (2.x) type era el MAYOR de los componentes: kernel=S + system=P se escribía
    `type: P`. Se sigue aceptando, pero sus tipos son los reales: la S no se pierde."""
    r = rel(keys, {"kernel": "S", "system": "P", "bootloader": "none"})
    old = r.manifest.replace(b"type: P+S", b"type: P")
    m = mf.parse_manifest(old)
    assert m["type"] == "P" and m["type_legacy"] and m["kinds"] == ["P", "S"]
    with pytest.raises(mf.ManifestError):           # "type: S" nunca fue válido para eso
        mf.parse_manifest(r.manifest.replace(b"type: P+S", b"type: S"))


def test_manifiestos_antiguos_de_un_solo_tipo_siguen_igual(keys):
    for ch in ("U", "P", "S", {"kernel": "S", "system": "S", "bootloader": "none"}):
        m = mf.parse_manifest(rel(keys, ch).manifest)
        assert m["type"] in ("U", "P", "S") and len(m["kinds"]) == 1 and not m["type_legacy"]


def _old_parser():
    """El analizador de la 2.0.1 tal cual se publicó (rama v2.0.1)."""
    src = subprocess.run(["git", "-C", ROOT, "show", "v2.0.1:pyos/kernel/crypto/manifest.py"],
                         stdout=subprocess.PIPE, check=True).stdout.decode()
    mod = types.ModuleType("manifest201")
    mod.__dict__["__name__"] = "manifest201"
    src = src.replace("from . import ed25519", "from pyos.kernel.crypto import ed25519")
    exec(compile(src, "manifest201.py", "exec"), mod.__dict__)
    return mod


def test_analizador_2x_lee_un_solo_tipo_y_rechaza_el_combinado(keys):
    try:
        old = _old_parser()
    except subprocess.CalledProcessError:
        pytest.skip("sin la rama v2.0.1 en este repositorio")
    for ch in ("U", "P", "S"):
        m = old.parse_manifest(rel(keys, ch).manifest)          # la 3.0.0 se anuncia como U
        assert m["type"] == ch
    combo = rel(keys, {"kernel": "S", "system": "P", "bootloader": "none"}).manifest
    with pytest.raises(old.ManifestError):                    # falla cerrado: no lo malinterpreta
        old.parse_manifest(combo)
    with pytest.raises(old.ManifestError):
        old.parse_manifest(rel(keys, "P+S").manifest)


def test_el_bootloader_lleva_el_analizador_nuevo(keys):
    import io
    import zipfile
    z = zipfile.ZipFile(io.BytesIO(mkimage.build_bootloader_zip(keys)))
    src = z.read("pyosfw/kernel/crypto/manifest.py").decode()
    assert "def parse_kinds" in src and "type_legacy" in src


# ---------------------------------------------------------------- política uc.tipos
def _ucnet_policy():
    """release_kinds y changes_allowed, sacadas del /lib/ucnet.py real (corre en la PVM)."""
    path = os.path.join(ROOT, "pyos/userland/lib/ucnet.py")
    tree = ast.parse(open(path, encoding="utf-8").read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef)
            and n.name in ("release_kinds", "changes_allowed")]
    ns = {}
    exec(compile(ast.Module(body=keep, type_ignores=[]), path, "exec"), ns)
    return ns["changes_allowed"]


@pytest.mark.parametrize("change,tipos,ok", [
    ("P", "S", False),                                             # P solo: S no lo instala
    ("S", "S", True),                                              # S solo
    ({"kernel": "S", "system": "P", "bootloader": "none"}, "S", True),   # P+S: SÍ, por la S
    ("P+S", "S", True),
    ({"kernel": "U", "system": "S", "bootloader": "none"}, "S", False),  # U+S: un U no va solo
    ("P", "S,P", True),
    ({"kernel": "S", "system": "P", "bootloader": "none"}, "S,P", True),
    ("U", "S,P", False),
    ("P", "", False),
    ("S", "", False),
])
def test_filtro_uc_tipos(keys, change, tipos, ok):
    allowed = _ucnet_policy()
    assert allowed(mf.parse_manifest(rel(keys, change).manifest), tipos) is ok


def test_filtro_solo_s_con_un_manifiesto_antiguo_que_ocultaba_la_s(keys):
    allowed = _ucnet_policy()
    r = rel(keys, {"kernel": "S", "system": "P", "bootloader": "none"})
    old = mf.parse_manifest(r.manifest.replace(b"type: P+S", b"type: P"))
    assert allowed(old, "S")
    m = dict(old)
    m.pop("kinds")                                   # aunque no traiga "kinds" (otro analizador)
    assert allowed(m, "S")


# ---------------------------------------------------------------- de extremo a extremo
def test_importar_y_arrancar_una_version_p_mas_s():
    """El kernel la verifica e instala; al reiniciar, el bootloader (que también analiza el
    manifiesto) la arranca en prueba y se confirma."""
    from pyos.hal.emulated import elevated
    from tests.test_uc_sys import image, run, update
    keys, img = image()
    r = update(keys, img, change={"kernel": "S", "system": "P", "bootloader": "none"})
    assert b"\ntype: P+S\n" in r.manifest and b"change=none" in r.manifest
    rc, out = run(img, ["uc estado", *elevated("uc importar /root/up.ucb"), "reboot", "sleep 3", "uc estado",
                        "uc historial", "halt"], reboots=4, timeout=300)
    assert "PyOS 2.0.1 preparado en el conjunto B" in out
    assert ("TRIAL boot of PyOS 2.0.1" in out or "arranque de PRUEBA de PyOS 2.0.1" in out)
    assert ("update confirmed: PyOS 2.0.1" in out or "actualización confirmada: PyOS 2.0.1" in out)
    assert "PyOS instalado:  2.0.1 (stable), conjunto B" in out.rsplit("# uc estado", 1)[1]
    assert "uc: bootloader 2.0.1" in out and "ya instalado" in out       # change=none: no se toca
    assert "stable kernel,system,bootloader preparado" in out or "stable kernel,system preparado" in out


@pytest.mark.parametrize("change,instala", [
    ({"kernel": "S", "system": "P", "bootloader": "none"}, True),       # P+S con uc.tipos=S
    ("P", False),                                                        # P solo con uc.tipos=S
])
def test_politica_automatica_solo_s(change, instala):
    pytest.importorskip("cryptography")
    import tests.test_uc_online as on
    from tests.tlssim import run_tls_machine
    keys, img, pki, gh, r, files = on.preparar(auto="instalar", change=change)
    files["/etc/pyos.conf"] = files["/etc/pyos.conf"].replace(b"tipos = S,P", b"tipos = S")
    tr, log = run_tls_machine(files, [on.AUTO_WAIT, "uc estado", "notify --historial", "halt"],
                              pki, gh, img=img, timeout=400)
    st = on.out_of(tr, "uc estado")
    assert ("probando" in st) is instala, st
    if instala:
        assert "PyOS instalado:  2.0.0" in st                      # preparada, sin reiniciar
    else:
        assert "2.0.1" in on.out_of(tr, "notify --historial")      # avisada, no instalada
