"""Kit de publicación (scripts/release): comprobaciones que no necesitan claves privadas reales.
Las claves de estas pruebas son desechables y solo existen en memoria (BuildKeys.ephemeral)."""
import hashlib
import importlib.util
import os
import stat

import pytest

from pyos.tools import mkimage

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts", "release", name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cr = _load("construir_release")
vr = _load("verificar_release")


def publicas(keys):
    return {"root": (keys.root[0], keys.root[2]), "recovery": (keys.recovery[0], keys.recovery[2]),
            "release": (keys.release[0], keys.release[2])}


def disco(tmp_path, keys):
    p = str(tmp_path / "disk.img")
    mkimage.build(p, size_mb=8, keys=keys)
    with open(p, "rb") as f:
        return f.read()


def test_el_disco_con_las_claves_del_propietario_verifica(tmp_path, capsys):
    keys = mkimage.BuildKeys.ephemeral(build="publicación", release_channels=("stable",))
    for r in ("root", "recovery", "release"):                # ids como los de `release keygen`
        k = getattr(keys, r)
        setattr(keys, r, (k[0].replace("-dev", "-1"), k[1], k[2]))
    keys.chain = []
    keys.chain.append(keys.keyrec(1, "add", keys.release[0], "release", keys.release[2], "stable"))
    inf = vr.Informe()
    vr.comprobar_disco(inf, disco(tmp_path, keys), publicas(keys), mkimage.base_version())
    assert inf.fallos == [], capsys.readouterr().out


def test_un_disco_de_desarrollo_no_pasa(tmp_path):
    dev = mkimage.BuildKeys.ephemeral()                       # lo que llevan las imágenes de prueba
    mio = mkimage.BuildKeys.ephemeral(build="publicación")
    inf = vr.Informe()
    vr.comprobar_disco(inf, disco(tmp_path, dev), publicas(mio), mkimage.base_version())
    assert any("build de publicación" in f for f in inf.fallos)
    assert any("clave raíz" in f for f in inf.fallos)


def test_claves_mal_guardadas_se_rechazan_sin_leerlas(tmp_path):
    c = tmp_path / "claves"
    c.mkdir()
    for r in cr.ROLES:
        (c / (r + ".key")).write_text("no es una clave")       # el contenido no se lee
    os.chmod(str(c), 0o755)
    for r in cr.ROLES:
        os.chmod(str(c / (r + ".key")), 0o644)
    with pytest.raises(cr.Parada) as e:
        cr.comprobar_carpeta_claves(str(c), str(tmp_path / "salida"))
    assert "chmod 700" in str(e.value) and "chmod 600" in str(e.value)
    os.chmod(str(c), 0o700)
    for r in cr.ROLES:
        os.chmod(str(c / (r + ".key")), 0o600)
    cr.comprobar_carpeta_claves(str(c), str(tmp_path / "salida"))       # ahora sí
    (c / "root.key").unlink()
    with pytest.raises(cr.Parada):
        cr.comprobar_carpeta_claves(str(c), str(tmp_path / "salida"))
    with pytest.raises(cr.Parada) as e:
        cr.comprobar_carpeta_claves(os.path.join(ROOT, "pyos"), str(tmp_path / "s"))
    assert "dentro del código" in str(e.value)


def test_una_version_dev_no_se_publica(monkeypatch):
    from pyos.kernel import version
    monkeypatch.setattr(version, "VERSION", "9.9.9-dev")
    with pytest.raises(cr.Parada):
        cr.comprobar_version()
    monkeypatch.setattr(version, "VERSION", "9.9.9")
    assert cr.comprobar_version() == "9.9.9"


def test_construir_deja_los_nombres_de_la_release_y_sumas_correctas(tmp_path):
    keys = mkimage.BuildKeys.ephemeral(build="publicación")

    def falso(out, work=None, keys=None, release=False, rel=None):
        assert release and keys.build == "publicación" and rel is not None
        os.makedirs(out)
        outs = {}
        for fmt in ("img", "vdi", "vhdx", "vmdk"):
            p = os.path.join(out, "pyos-uefi." + fmt)
            with open(p, "wb") as f:
                f.write(fmt.encode() * 1000)
            outs[fmt] = p
        return outs
    z = tmp_path / "PyOS-v9.9.9.zip"
    z.write_bytes(b"zip")
    tk = keys.timestamp_keys[0]
    pub, publ = cr.construir(keys, str(tmp_path / "salida"), str(z), "9.9.9", None, build_disk=falso,
                             cambios="kernel=S,system=S,bootloader=none",
                             antirretroceso="kernel=2,system=2", desde="9.9.8", sello_key=tk[:2])
    names = sorted(os.listdir(pub))
    uc = vr.nombres_uc(pub, "9.9.9")
    assert "uc-manifest-v9.9.9" in uc and "pyos-update-v9.9.9.ucb" in uc and "keyrec-1" in uc
    assert names == sorted(vr.nombres("9.9.9") + uc + ["SHA256SUMS"])
    sums = dict(reversed(l.split()) for l in open(os.path.join(pub, "SHA256SUMS")))
    assert sorted(sums) == sorted(vr.nombres("9.9.9") + uc)
    for n in sums:
        assert sums[n] == hashlib.sha256(open(os.path.join(pub, n), "rb").read()).hexdigest()
    from pyos.kernel.crypto.manifest import parse_manifest
    m = parse_manifest(open(os.path.join(pub, "uc-manifest-v9.9.9"), "rb").read())
    assert m["type"] == "S" and m["min_from"] == "9.9.8"
    assert [(c, m["components"][c]["change"], m["components"][c]["rollback"]) for c in m["order"]] == \
        [("kernel", "S", 2), ("system", "S", 2), ("bootloader", "none", 1)]
    sello = str(tmp_path / "salida" / "sello")
    assert sorted(os.listdir(sello)) == ["uc-timestamp-stable", "uc-timestamp-stable.sig"]
    assert tk[1].hex() not in open(publ).read() and tk[2].hex() in open(publ).read()
    assert vr.leer_publicas(publ)["timestamp"] == (tk[0], tk[2])
    txt = open(publ).read()
    assert keys.release[2].hex() in txt and keys.release[1].hex() not in txt     # solo públicas
    assert vr.leer_publicas(publ)["release"] == (keys.release[0], keys.release[2])
    with pytest.raises(OSError):                     # nunca pisa una salida existente
        cr.construir(keys, str(tmp_path / "salida"), str(z), "9.9.9", None, build_disk=falso)
    assert stat.S_ISREG(os.stat(os.path.join(pub, "pyos-v9.9.9.img.gz")).st_mode)


def test_verificar_uc_y_sello_con_una_imagen_de_verdad(tmp_path, capsys):
    """comprobar_uc y comprobar_sello sobre un disco real hecho con la MISMA Release que los
    ficheros del Update Center; y que se detecta cuando no es la misma."""
    from pyos.tools import release
    keys = mkimage.BuildKeys.ephemeral(build="publicación")
    for r in ("root", "recovery", "release"):
        k = getattr(keys, r)
        setattr(keys, r, (k[0].replace("-dev", "-t"), k[1], k[2]))
    keys.chain = [keys.keyrec(1, "add", keys.release[0], "release", keys.release[2], "stable,beta")]
    rel = mkimage.Release(keys, version="9.9.9", change="S", min_from="9.9.8")
    p = str(tmp_path / "disk.img")
    mkimage.build(p, size_mb=8, keys=keys, release=rel)
    pub = publicas(keys)
    tk = keys.timestamp_keys[0]
    pub["timestamp"] = (tk[0], tk[2])
    inf = vr.Informe()
    d = vr.comprobar_disco(inf, open(p, "rb").read(), pub, "9.9.9")
    assert not inf.fallos, inf.fallos
    assert d["tskeys"] and tk[2].hex().encode() in d["tskeys"]
    uc = str(tmp_path / "uc")
    release.release_assets(rel, uc)
    vr.comprobar_uc(inf, uc, "9.9.9", d)
    sello = str(tmp_path / "sello")
    os.makedirs(sello)
    body, sig = release.make_timestamp(tk[:2], rel.manifest)
    open(os.path.join(sello, "uc-timestamp-stable"), "wb").write(body)
    open(os.path.join(sello, "uc-timestamp-stable.sig"), "wb").write(sig)
    vr.comprobar_sello(inf, sello, "9.9.9", d, pub, rel.manifest)
    assert not inf.fallos, inf.fallos
    # otra build (otra hora de publicación): el manifiesto ya no es el de la imagen
    otra = mkimage.Release(keys, version="9.9.9", change="S", min_from="9.9.8",
                           released="2030-01-01T00:00:00Z")
    uc2 = str(tmp_path / "uc2")
    release.release_assets(otra, uc2)
    inf2 = vr.Informe()
    vr.comprobar_uc(inf2, uc2, "9.9.9", d)
    assert "uc: el manifiesto publicado es el instalado en la imagen" in inf2.fallos
    # sello firmado con otra clave
    os.remove(os.path.join(sello, "uc-timestamp-stable.sig"))
    open(os.path.join(sello, "uc-timestamp-stable.sig"), "wb").write(
        release.make_timestamp(("pyos-timestamp-dev", __import__("pyos.tools.ed25519sign",
                                fromlist=["x"]).new_seed()), rel.manifest)[1])
    inf3 = vr.Informe()
    vr.comprobar_sello(inf3, sello, "9.9.9", d, pub, rel.manifest)
    assert "sello: firmado con tu clave de sello de tiempo" in inf3.fallos


def test_bootloader_change_none_tiene_que_ser_identico_al_anterior(tmp_path, monkeypatch):
    """--anterior: con «bootloader change=none» el bootloader.zip de la imagen nueva tiene que
    ser byte a byte el de la versión anterior (quien actualiza conserva el suyo)."""
    import gzip
    bl = {"nuevo": mkimage.build_bootloader_zip(mkimage.BuildKeys.ephemeral()), "viejo": None}
    bl["viejo"] = bl["nuevo"]

    def mcopy(img, src, dst):
        open(dst, "wb").write(bl["viejo"] if img.endswith("anterior.img") else bl["nuevo"])
    monkeypatch.setattr(vr, "mcopy", mcopy)
    # 3.0: la continuidad de claves con la anterior la prueba test_release_claves (aquí la imagen
    # anterior es falsa)
    monkeypatch.setattr(vr, "anillo_anterior", lambda inf, img, tmp: None)
    ant = str(tmp_path / "pyos-v9.9.8.img.gz")
    with gzip.open(ant, "wb") as f:
        f.write(b"x" * 1024)
    d = {"m": {"components": {"bootloader": {"change": "none"}}}}
    inf = vr.Informe()
    vr.comprobar_anterior(inf, str(tmp_path / "nueva.img"), ant, d, str(tmp_path))
    assert not inf.fallos, inf.fallos
    bl["viejo"] = bl["nuevo"] + b"distinto"
    inf = vr.Informe()
    vr.comprobar_anterior(inf, str(tmp_path / "nueva.img"), ant, d, str(tmp_path))
    assert len(inf.fallos) == 2, inf.fallos
    d["m"]["components"]["bootloader"]["change"] = "S"          # lo actualiza: no se compara
    inf = vr.Informe()
    vr.comprobar_anterior(inf, str(tmp_path / "nueva.img"), ant, d, str(tmp_path))
    assert not inf.fallos


def test_bootloader_reproducible():
    """El bootloader.zip sale igual en cada build: si sus fuentes no cambian, el de la versión
    nueva es el de la anterior (lo comprueba --anterior al publicar)."""
    k = mkimage.BuildKeys.ephemeral()
    assert mkimage.build_bootloader_zip(k) == mkimage.build_bootloader_zip(k)


def test_renovar_sello(tmp_path):
    """renovar_sello.py: firma solo la última versión y solo si GitHub sirve tu manifiesto."""
    from pyos.tools import release
    rs = _load("renovar_sello")
    keys = mkimage.BuildKeys.ephemeral()
    man = mkimage.Release(keys, version="2.0.1", change="S", min_from="2.0.0").manifest
    d = tmp_path / "claves"
    release.main(["keygen-timestamp", str(d)])
    (tmp_path / "m").write_bytes(man)
    (tmp_path / "otro").write_bytes(man.replace(b"2.0.1", b"2.0.2"))

    def run(publicado, ultima, salida):
        return rs.main(["--clave", str(d / "timestamp.key"), "--manifiesto", str(tmp_path / "m"),
                        "--publicado", str(tmp_path / publicado), "--ultima", ultima,
                        "--salida", str(tmp_path / salida)])
    with pytest.raises(SystemExit):
        run("otro", "v2.0.1", "s1")                       # GitHub sirve otro manifiesto
    with pytest.raises(SystemExit):
        run("m", "v2.0.2", "s2")                          # ya hay una versión más nueva
    assert not (tmp_path / "s1").exists() and not (tmp_path / "s2").exists()
    assert run("m", "v2.0.1", "s3") == 0
    body = (tmp_path / "s3" / "uc-timestamp-stable").read_bytes()
    assert b"version: 2.0.1\n" in body
    with pytest.raises(SystemExit):
        run("m", "v2.0.1", "s3")                          # no pisa
    assert (tmp_path / "s3" / "uc-timestamp-stable").read_bytes() == body


def test_mkuefi_fija_edk2_libc_y_la_fecha_de_compilacion(tmp_path):
    """3.0: Python.efi reproducible. edk2-libc va a un commit fijo (antes, el HEAD del día) y
    SOURCE_DATE_EPOCH sale de ese commit (lo único que cambiaba eran __DATE__/__TIME__)."""
    import re
    import subprocess
    from pyos.tools import mkuefi
    assert re.match(r"\A[0-9a-f]{40}\Z", mkuefi.EDK2_LIBC_COMMIT)
    repo = tmp_path / "edk2-libc"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    env = dict(os.environ, GIT_AUTHOR_DATE="2026-01-02T03:04:05Z", GIT_COMMITTER_DATE="2026-01-02T03:04:05Z",
               GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "--allow-empty", "-m", "x"], check=True, env=env)
    assert mkuefi.source_date_epoch(repo) == "1767323045"
    with pytest.raises(SystemExit) as e:
        mkuefi.check_libc_commit(repo)                       # otro commit: se niega
    assert mkuefi.EDK2_LIBC_COMMIT in str(e.value)
