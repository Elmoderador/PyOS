"""4.0.0, fase 8 (PyPackage y PyDev): anillo de claves de terceros separado del del sistema,
PYOSPKG 3 con capacidades declaradas (aplicadas por el kernel como techo), conflictos,
dependencias imposibles, revocación, historial y repositorio remoto (file://)."""
import hashlib
import os
import re
from pathlib import Path

import pytest

from pyos.hal.emulated import elevated
from pyos.kernel import caps as C
from pyos.kernel.crypto import manifest as M
from pyos.tools import ed25519sign, mkimage, release, sdk
from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_sec import boot

APP = b'''
def main(argv):
    print("CAPS_APP", sorted(c for c in _check(syscall(99, 0)) if c in ("net.admin", "net.bind", "config")))
'''


def devkey(tmp, kid="dev.editor"):
    path = str(tmp / (kid + ".key"))
    line = sdk.clave(kid, path)
    return path, line.split()[2], release.load_key(path)


def pkgdir(tmp, name, files, **info):
    d = tmp / name
    for path, data in files.items():
        p = d / path.lstrip("/")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    lines = ["name: " + name, "version: " + info.pop("version", "1.0")]
    lines += ["%s: %s" % (k, v) for k, v in info.items()]
    (d / "PKGINFO").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return d


def build(tmp, keyfile, name, files, **info):
    out = str(tmp / ("%s.pkg" % name))
    sdk.firmar3(str(pkgdir(tmp, name, files, **info)), keyfile, out)
    return Path(out).read_bytes()


def split3(data):
    pos = len(b"PYOSPKG 3\n")
    blobs = []
    for _ in range(2):
        nl = data.index(b"\n", pos)
        n = int(data[pos:nl].split()[1])
        blobs.append(data[nl + 1:nl + 1 + n])
        pos = nl + 1 + n
    return blobs


# ------------------------------------------------------------------ kernel (anfitrión)
def test_ucpkg2_verificado_solo_con_el_anillo_de_terceros(tmp_path):
    key, pub, k = devkey(tmp_path)
    data = build(tmp_path, key, "app", {"/bin/app.py": APP}, caps="net.bind", conflicts="otra", issuer="editor")
    man, sig = split3(data)
    ring, revoked = M.parse_pkgkeys("key dev.editor %s Editor Ejemplo\n" % pub)
    m = M.verify_pkgmanifest3(man, sig, ring, C.ELEVATABLE)
    assert m["caps"] == ["net.bind"] and m["conflicts"] == ["otra"] and m["publisher"] == "Editor Ejemplo"
    with pytest.raises(M.ManifestError, match="firma no válida"):
        M.verify_pkgmanifest3(man.replace(b"version: 1.0", b"version: 1.1"), sig, ring, C.ELEVATABLE)
    ring2, rev2 = M.parse_pkgkeys("key dev.editor %s X\nrevoke dev.editor\nkey dev.editor %s X\n" % (pub, pub))
    assert ring2 == {} and rev2 == {"dev.editor"}                   # revocada aunque reaparezca
    with pytest.raises(M.ManifestError, match="desconocida o revocada"):
        M.verify_pkgmanifest3(man, sig, ring2, C.ELEVATABLE)
    bad = build(tmp_path, key, "malo", {"/bin/m.py": APP}, caps="auth update.commit")
    with pytest.raises(M.ManifestError, match="capacidad no permitida"):
        M.verify_pkgmanifest3(*split3(bad), ring, C.ELEVATABLE)


def test_una_clave_de_terceros_no_sirve_para_uc_ni_para_paquetes_del_sistema(tmp_path):
    key, pub, k = devkey(tmp_path)
    # estructural: el único lector del anillo de terceros es pkg_verify3, y UC usa el del sistema
    src = (Path(__file__).resolve().parent.parent / "pyos" / "kernel")
    users = [p.relative_to(src).as_posix() for p in src.rglob("*.py") if "pkg_keyring" in p.read_text("utf-8")]
    assert sorted(users) == ["main.py", "syscalls.py"]
    sc = (src / "syscalls.py").read_text("utf-8")
    assert sc.count("pkg_keyring()") == 1 and "def sys_pkg_verify3" in sc.split("pkg_keyring()")[0].rsplit("@syscall", 1)[1]
    um = (src / "update" / "manager.py").read_text("utf-8")
    assert "verify_manifest(mbytes, sig, self.keyring.manifest_keys())" in um and "pkg_keyring" not in um
    # y una firma de terceros sobre un UCPKG 1 (formato del sistema) no la acepta el anillo del sistema
    ucpkg1 = mkimage.pack2({"name": "x", "version": "1"}, {"/bin/x.py": b"1"},
                           mkimage.BuildKeys(None, None, k, build="t"))
    man1, sig1 = split3(ucpkg1.replace(b"PYOSPKG 2\n", b"PYOSPKG 3\n", 1))
    with pytest.raises(M.ManifestError, match="desconocida o revocada"):
        M.verify_pkgmanifest(man1, sig1, {})


# ------------------------------------------------------------------ en el sistema
def test_paquetes_de_terceros_de_punta_a_punta(tmp_path):
    key, pub, k = devkey(tmp_path)
    app = build(tmp_path, key, "app", {"/bin/app.py": APP}, caps="net.bind", issuer="editor",
                description="app de ejemplo")
    tampered = app.replace(b"CAPS_APP", b"CAPS_XXX")                # cambia el fichero, no el manifiesto
    conflict = build(tmp_path, key, "rival", {"/bin/rival.py": APP}, conflicts="app")
    needs = build(tmp_path, key, "huerfano", {"/bin/h.py": APP}, depends="noexiste")
    late = build(tmp_path, key, "tarde", {"/bin/tarde.py": APP})
    remote = build(tmp_path, key, "remoto", {"/bin/remoto.py": APP}, version="2.0")
    index = "remoto 2.0 remoto.pkg %s\nfalso 1.0 falso.pkg %s\n" % (
        hashlib.sha256(remote).hexdigest(), "0" * 64)
    img = _image()
    add_files(img, {"/root/app.pkg": app, "/root/tamp.pkg": tampered, "/root/rival.pkg": conflict,
                    "/root/huerfano.pkg": needs, "/root/tarde.pkg": late,
                    "/root/repo/INDEX": index.encode(), "/root/repo/remoto.pkg": remote,
                    "/root/repo/falso.pkg": b"PYOSPKG 3\nbasura\n",
                    "/etc/pyos/repos": b"local file:///root/repo\n"})
    out = boot(img, [*elevated("pkg install /root/app.pkg"),
                     *elevated("pkg clave añadir dev.editor %s Editor Ejemplo" % pub), "pkg claves",
                     *elevated("pkg install /root/tamp.pkg"),
                     *elevated("pkg install /root/app.pkg"),
                     *elevated("-c net.admin,net.bind,config /bin/app.py"),
                     *elevated("pkg install /root/rival.pkg"),
                     *elevated("pkg install /root/huerfano.pkg"),
                     *elevated("pkg actualizar"), "pkg avail",
                     *elevated("pkg install remoto"), *elevated("pkg install falso"),
                     *elevated("pkg clave revocar dev.editor"),
                     *elevated("pkg install /root/tarde.pkg"),
                     "pkg historial", "cat /etc/pyos/apps.policy", "halt"], timeout=300)
    assert "firma: clave de terceros desconocida o revocada: dev.editor" in out
    assert "clave de terceros dev.editor añadida" in out and "Editor Ejemplo" in out
    assert "no coincide con su hash firmado" in out
    assert "pkg: instalado app 1.0" in out
    assert "CAPS_APP ['net.bind']" in out                          # techo: lo declarado
    assert "pkg: rival choca con app" in out
    assert "dependencia imposible: huerfano necesita noexiste" in out
    assert "local: índice actualizado (2 paquetes)" in out
    assert re.search(r"remoto\s+2\.0", out)
    assert "pkg: instalado remoto 2.0" in out
    assert "no coincide con el sha256 del índice de local" in out
    assert "clave dev.editor revocada" in out
    assert out.count("desconocida o revocada: dev.editor") == 2       # antes de añadirla y tras revocarla
    hist = out.split("pkg historial", 1)[1]
    assert "instalar app 1.0 dev.editor" in hist and "clave-revocar dev.editor" in hist
    assert "/bin/app.py max=net.bind # pkg:app" in out
