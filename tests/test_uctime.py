"""Sello de tiempo del Update Center (2.0.1, SPEC_UC §5.6): detectar que el servidor esconde
versiones (ataque de congelación).

Primero /lib/uctime.py suelto (gramática estricta, firma, decisión con el reloj) y después de
extremo a extremo: PyOS consulta la API simulada por HTTPS y uc buscar / uc estado lo cuentan.
"""
import hashlib
import random
import time

import pytest

from pyos.kernel.crypto import ed25519
from pyos.tools import ed25519sign, mkimage, release
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent / "pyos" / "userland" / "lib" / "uctime.py"


def lib(files=None):
    """uctime.py ejecutado fuera de PyOS con lo mínimo de libpy."""
    files = files or {}
    ns = {"tr": lambda s: s, "ed25519_verify": ed25519.verify}

    def read_file(p):
        if p not in files:
            raise OSError(2, "no existe")
        return files[p]
    ns["read_file"] = read_file
    exec(compile(LIB.read_text("utf-8"), str(LIB), "exec"), ns)
    return ns


def tskey(kid="pyos-timestamp-1"):
    seed = ed25519sign.new_seed()
    return (kid, seed, ed25519sign.public_key(seed))


def manifest(keys, version="2.0.1"):
    rel = mkimage.Release(keys, version=version, released="2026-11-01T00:00:00Z", change="S",
                          min_from="2.0.0")
    return rel.manifest


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


@pytest.fixture(scope="module")
def keys():
    return mkimage.BuildKeys.ephemeral(build="pruebas")


# ------------------------------------------------------------------ gramática y firma
def test_sello_valido_y_firma(keys):
    k = tskey()
    m = manifest(keys)
    body, sig = release.make_timestamp(k[:2], m)
    L = lib()
    ts = L["verify_timestamp"](body, sig, {k[0]: (k[2], ["stable"])}, "stable")
    assert ts["version"] == "2.0.1" and ts["manifest"] == hashlib.sha256(m).hexdigest()
    assert ts["channel"] == "stable" and ts["key_id"] == k[0]


@pytest.mark.parametrize("why,mut", [
    ("firma de otro", lambda b, s, k: (b, ed25519sign.ucsig(k[0], ed25519sign.new_seed(), b))),
    ("clave desconocida", lambda b, s, k: (b.replace(k[0].encode(), b"pyos-timestamp-9"),
                                           ed25519sign.ucsig("pyos-timestamp-9", k[1], b.replace(k[0].encode(), b"pyos-timestamp-9")))),
    ("cuerpo cambiado", lambda b, s, k: (b.replace(b"2.0.1", b"2.0.0"), s)),
    ("key_id distinto en la firma", lambda b, s, k: (b, s.replace(k[0].encode(), b"pyos-timestamp-2"))),
])
def test_sello_manipulado_se_rechaza(keys, why, mut):
    k = tskey()
    body, sig = release.make_timestamp(k[:2], manifest(keys))
    b2, s2 = mut(body, sig, k)
    with pytest.raises(ValueError):
        lib()["verify_timestamp"](b2, s2, {k[0]: (k[2], ["stable"])}, "stable")


def test_canal_de_otra_clave_o_de_otro_sistema(keys):
    k = tskey()
    body, sig = release.make_timestamp(k[:2], manifest(keys))
    L = lib()
    with pytest.raises(ValueError, match="canal"):
        L["verify_timestamp"](body, sig, {k[0]: (k[2], ["stable"])}, "beta")
    with pytest.raises(ValueError, match="canal"):
        L["verify_timestamp"](body, sig, {k[0]: (k[2], ["beta"])}, "stable")


GOOD = (b"UCTIME 1\nchannel: stable\nversion: 2.0.1\nmanifest: " + b"a" * 64 +
        b"\nissued: 2026-11-24T18:00:00Z\nexpires: 2026-12-29T18:00:00Z\nkey_id: pyos-timestamp-1\nend\n")


@pytest.mark.parametrize("bad", [
    GOOD.replace(b"UCTIME 1", b"UCTIME 2"),
    GOOD[:-1],
    GOOD + b"x",
    GOOD.replace(b"end\n", b"end\nend\n"),
    GOOD.replace(b"channel: stable\n", b""),
    GOOD.replace(b"channel: stable\nversion: 2.0.1", b"version: 2.0.1\nchannel: stable"),
    GOOD.replace(b"channel: stable", b"channel: sandbox"),
    GOOD.replace(b"2.0.1", b"2.0.01"),
    GOOD.replace(b"2.0.1", b"2.0"),
    GOOD.replace(b"a" * 64, b"A" * 64),
    GOOD.replace(b"a" * 64, b"a" * 63),
    GOOD.replace(b"2026-12-29", b"2026-11-24"),              # expires == issued
    GOOD.replace(b"2026-12-29", b"2026-13-29"),
    GOOD.replace(b"18:00:00Z\nexp", b"18:00:00\nexp"),
    GOOD.replace(b"version: 2.0.1", b"version:  2.0.1"),
    GOOD.replace(b"version: 2.0.1", b"version: 2.0.1 "),
    GOOD.replace(b"key_id: pyos-timestamp-1", b"key_id: -x"),
    GOOD.replace(b"stable", "estableé".encode("utf-8")),
    GOOD.replace(b"\n", b"\r\n"),
    GOOD + b"#" * 2000,
])
def test_gramatica_estricta(bad):
    L = lib()
    L["parse_timestamp"](GOOD)
    with pytest.raises(ValueError):
        L["parse_timestamp"](bad)


def test_fuzz_parser_solo_valueerror():
    """Mutaciones aleatorias: nunca otra excepción que ValueError, nunca un sello distinto
    aceptado con el mismo significado roto."""
    L = lib()
    rnd = random.Random(2001)
    for _ in range(4000):
        b = bytearray(GOOD)
        for _ in range(rnd.randint(1, 6)):
            op = rnd.random()
            i = rnd.randrange(len(b))
            if op < 0.4:
                b[i] = rnd.randrange(256)
            elif op < 0.7:
                del b[i]
            else:
                b.insert(i, rnd.choice(b"\n :-.0123456789az"))
        try:
            L["parse_timestamp"](bytes(b))
        except ValueError:
            pass


def test_claves_del_sistema():
    k = tskey()
    good = ("UCTSKEYS 1\nkey: %s %s stable\nend\n" % (k[0], k[2].hex())).encode()
    L = lib({"/usr/share/pyos/uc-timestamp.keys": good})
    assert L["load_ts_keys"]() == {k[0]: (k[2], ["stable"])}
    assert lib()["load_ts_keys"]() == {}
    for bad in (good.replace(b"stable", b"sandbox"), good.replace(b"key: ", b"clave: "),
                good.replace(k[2].hex().encode(), b"00")):
        with pytest.raises(ValueError):
            lib({"/usr/share/pyos/uc-timestamp.keys": bad})["load_ts_keys"]()


def test_las_claves_van_en_el_volumen_de_sistema(keys):
    files = mkimage.system_files(keys)
    data = files["/usr/share/pyos/uc-timestamp.keys"]
    got = lib({"/usr/share/pyos/uc-timestamp.keys": data})["load_ts_keys"]()
    kid, _seed, pub, ch = keys.timestamp_keys[0]
    assert got == {kid: (pub, list(ch))}
    assert b"seed" not in data and _seed.hex().encode() not in data        # solo la pública


# ------------------------------------------------------------------ la decisión
def ts(version="2.0.1", issued="2026-11-24T18:00:00Z", expires="2026-12-29T18:00:00Z", sha="a" * 64):
    return {"channel": "stable", "version": version, "manifest": sha, "issued": issued,
            "expires": expires, "key_id": "k"}


NOW = "2026-11-25T10:00:00Z"


@pytest.mark.parametrize("t,offered,installed,last,want", [
    (ts(), {(2, 0, 1): "a" * 64}, (2, 0, 0), "", "ok"),                 # la ofrece y casa
    (ts(), {(2, 0, 1): None}, (2, 0, 0), "", "ok"),
    (ts(), {}, (2, 0, 1), "", "ok"),                                   # ya instalada
    (ts(), {}, (2, 0, 2), "", "ok"),                                   # instalada más nueva
    (ts(), {(2, 0, 2): None}, (2, 0, 0), "", "oculta"),                # esconde la 2.0.1
    (ts(), {}, (2, 0, 0), "", "oculta"),                               # no ofrece nada
    (ts(), {(2, 0, 1): "b" * 64}, (2, 0, 0), "", "oculta"),            # otro manifiesto
    (ts(expires="2026-11-25T09:59:59Z"), {}, (2, 0, 0), "", "sin_confirmar"),   # caducado
    (ts(expires=NOW), {}, (2, 0, 1), "", "sin_confirmar"),
    (ts(issued="2026-11-25T10:20:00Z"), {}, (2, 0, 1), "", "sin_confirmar"),    # futuro
    (ts(issued="2026-11-25T10:05:00Z"), {}, (2, 0, 1), "", "ok"),               # tolerancia
    (ts(), {}, (2, 0, 1), "2026-11-30T00:00:00Z", "sin_confirmar"),            # retroceso
    (ts(), {}, (2, 0, 1), "2026-11-24T18:00:00Z", "ok"),                       # el mismo
])
def test_judge(t, offered, installed, last, want):
    assert lib()["judge"](t, NOW, last, offered, installed)[0] == want


def test_fechas_aritmetica():
    L = lib()
    for t in (0, 951782400, 1709164800, 1798761599, 1798761600, 4102444799):
        s = iso(t)
        assert L["_epoch"](s) == t
        assert L["_shift"](s, 0) == s
        assert L["_shift"](s, -600) == iso(t - 600)


# ------------------------------------------------------------------ de extremo a extremo
pytest.importorskip("cryptography")


def _setup(ts_version="2.0.1", offer=True, expired=False, wrong_manifest=False, key=None):
    from tests.test_uc_online import preparar
    from tests.tlssim import github_assets
    keys, img, pki, gh, rel, files = preparar()
    if not offer:
        gh.releases = [r for r in gh.releases if r["tag_name"] != "v" + rel.version]
    k = key or keys.timestamp_keys[0]
    man = rel.manifest
    if wrong_manifest:
        man = mkimage.Release(keys, version="2.0.1", released="2026-03-01T00:00:00Z", change="P",
                              min_from="2.0.0").manifest
    t0 = int(time.time()) - (40 * 86400 if expired else 3600)
    body, sig = release.make_timestamp((k[0], k[1]), man, issued=t0)
    if ts_version != rel.version:
        other = mkimage.Release(keys, version=ts_version, released="2026-03-01T00:00:00Z",
                                change="P", min_from="2.0.0").manifest
        body, sig = release.make_timestamp((k[0], k[1]), other, issued=t0)
    gh.add("uc-timestamp", {"uc-timestamp-stable": body, "uc-timestamp-stable.sig": sig},
           prerelease=True)
    return keys, img, pki, gh, rel, files


def _run(img, files, pki, gh):
    from tests.test_uc_online import out_of
    from tests.tlssim import run_tls_machine
    tr, _ = run_tls_machine(files, ["uc buscar", "uc estado"], pki, gh, img=img, timeout=300)
    return out_of(tr, "uc buscar"), out_of(tr, "uc estado")


def test_e2e_sello_confirma_la_version():
    keys, img, pki, gh, rel, files = _setup()
    b, e = _run(img, files, pki, gh)
    assert "disponible PyOS 2.0.1" in b and "aviso" not in b, b
    assert "última versión:  confirmada" in e, e


def test_e2e_servidor_esconde_la_version():
    keys, img, pki, gh, rel, files = _setup(offer=False)
    b, e = _run(img, files, pki, gh)
    assert "posible ataque de congelación" in b and "2.0.1" in b, b
    assert "está al día" not in b
    assert "esconde versiones" in e, e


def test_e2e_manifiesto_distinto_del_sellado():
    keys, img, pki, gh, rel, files = _setup(wrong_manifest=True)
    b, e = _run(img, files, pki, gh)
    assert "posible ataque de congelación" in b and "manifiesto distinto" in b, b


def test_e2e_sello_caducado_avisa():
    keys, img, pki, gh, rel, files = _setup(expired=True)
    b, e = _run(img, files, pki, gh)
    assert "disponible PyOS 2.0.1" in b and "no se puede confirmar" in b and "caducó" in b, b
    assert "sin confirmar" in e


def test_e2e_sello_de_clave_desconocida_avisa():
    keys, img, pki, gh, rel, files = _setup(key=tskey("pyos-timestamp-9"))
    b, e = _run(img, files, pki, gh)
    assert "no se puede confirmar" in b and "desconocida" in b, b


def test_e2e_sello_fuera_de_la_lista_se_busca_por_etiqueta():
    keys, img, pki, gh, rel, files = _setup(offer=False)
    for r in gh.releases:
        if r["tag_name"] == "uc-timestamp":
            r["_hidden"] = True
    b, e = _run(img, files, pki, gh)
    assert "posible ataque de congelación" in b, b
    assert ("api", "/repos/Elmoderador/PyOS/releases/tags/uc-timestamp") in gh.served


def test_e2e_fuente_sin_sello_avisa_y_sigue():
    """Un servidor que no publica (o esconde) el sello entero: solo hay aviso, nunca se para
    ni instala nada sin firma (límite documentado en docs/security/v2.0.1 §3)."""
    keys, img, pki, gh, rel, files = _setup()
    gh.releases = [r for r in gh.releases if r["tag_name"] != "uc-timestamp"]
    b, e = _run(img, files, pki, gh)
    assert "disponible PyOS 2.0.1" in b and "no se puede confirmar" in b, b
    assert "posible ataque" not in b
    assert "sin confirmar" in e, e


def test_cli_keygen_y_sello_nunca_pisan(tmp_path):
    """release.py keygen-timestamp y timestamp: crean, y la segunda vez se niegan en vez de
    sobrescribir la clave o el sello."""
    import os
    keys = mkimage.BuildKeys.ephemeral()
    man = tmp_path / "uc-manifest-v2.0.1"
    man.write_bytes(mkimage.Release(keys, version="2.0.1", change="S", min_from="2.0.0").manifest)
    d = str(tmp_path / "claves")
    assert release.main(["keygen-timestamp", d]) == 0
    assert oct(os.stat(os.path.join(d, "timestamp.key")).st_mode & 0o777) == "0o600"
    antes = open(os.path.join(d, "timestamp.key")).read()
    with pytest.raises(FileExistsError):
        release.main(["keygen-timestamp", d])
    assert open(os.path.join(d, "timestamp.key")).read() == antes
    out = str(tmp_path / "sello")
    assert release.main(["timestamp", os.path.join(d, "timestamp.key"), str(man), out]) == 0
    body = open(os.path.join(out, "uc-timestamp-stable"), "rb").read()
    with pytest.raises(SystemExit):
        release.main(["timestamp", os.path.join(d, "timestamp.key"), str(man), out])
    assert open(os.path.join(out, "uc-timestamp-stable"), "rb").read() == body
    kid, pub = release.load_pub(os.path.join(d, "timestamp.pub"))
    ts = lib()["verify_timestamp"](body, open(os.path.join(out, "uc-timestamp-stable.sig"), "rb").read(),
                                   {kid: (pub, ["stable"])}, "stable")
    assert ts["version"] == "2.0.1"
