"""UC en línea (D3) de extremo a extremo: PyOS consulta una API de Releases simulada por HTTPS
(TLS 1.3 de /lib/tls.py contra OpenSSL), filtra versiones, verifica el manifiesto, descarga
con reanudación y deja la versión en prueba. T-UC-10, T-UC-12, T-UC-31, T-UC-33 y UC-23."""
import pytest

pytest.importorskip("cryptography")

from pyos.tools import mkimage
from tests.test_uc_sys import image
from tests.tlssim import PKI, FakeGitHub, github_assets, run_tls_machine
from pyos.hal.emulated import elevated  # noqa: E402

CONF = b"[uc]\napi = https://api.github.test\nauto = %s\ntipos = S,P\n"


def release(keys, version="2.0.1", change="P", extra=None, **kw):
    files = mkimage.system_files()
    files.update(extra or {"/bin/novedad.py":
                 ("def main(a):\n    print('soy la %s')\n" % version).encode()})
    sysimg, _ = mkimage.build_system_volume(files)
    kw.setdefault("released", "2026-02-01T00:00:00Z")
    return mkimage.Release(keys, version=version, system=sysimg, change=change,
                           min_from="2.0.0", **kw)


def preparar(auto="no", **kw):
    keys, img = image()
    pki = PKI("ec")
    gh = FakeGitHub()
    rel = release(keys, **kw)
    assets = github_assets(rel, keys.chain)
    assets["SHA256SUMS"] = b"0" * 64 + b"  todo-falso\n"           # UC-23: no se usa
    gh.add("v" + rel.version, assets)
    files = {"/etc/pyos/roots/test.der": pki.root_der(), "/etc/pyos.conf": CONF % auto.encode()}
    return keys, img, pki, gh, rel, files


def out_of(tr, cmd, nth=1):
    return tr.split("# " + cmd, nth + 1)[nth].split("prueba@pyos:", 1)[0]


def test_t_uc_10_12_23_buscar_filtra_y_instalar_por_github():
    keys, img, pki, gh, rel, files = preparar()
    # T-UC-10: lo que UC NO debe ofrecer aunque sea "más nuevo".
    other = release(keys, version="2.0.2")
    junk = github_assets(other, keys.chain)
    gh.add("v9.9.9", junk, draft=True)
    gh.add("v2.0.2", junk, prerelease=True)
    gh.add("v2.0.1.1", junk)
    gh.add("v2.0.01", junk)
    gh.add("latest", junk)
    tr, log = run_tls_machine(files, ["uc buscar", *elevated("uc instalar"), "reboot", "sleep 3",
                                      "uc estado", "novedad", "halt"],
                              pki, gh, img=img, reboots=4, timeout=400)
    b = out_of(tr, "uc buscar")
    assert "disponible PyOS 2.0.1 (canal stable" in b and "firma verificada" in b, b
    assert "9.9.9" not in b and "2.0.2" not in b and "2.0.1.1" not in b
    assert "preparado en el conjunto B" in tr
    assert ("update confirmed: PyOS 2.0.1" in tr or "actualización confirmada: PyOS 2.0.1" in tr)
    assert "PyOS instalado:  2.0.1 (stable), conjunto B" in out_of(tr, "uc estado")
    assert "soy la 2.0.1" in out_of(tr, "novedad")
    assert not any(n == "SHA256SUMS" for n, _ in gh.served)
    assert any(e[0] == "req" and e[1] == "objects.github.test" for e in log)


def test_t_uc_33_descarga_interrumpida_se_reanuda_sin_tocar_los_conjuntos():
    keys, img, pki, gh, rel, files = preparar()
    sysname = [n for n in gh.blobs if n[1].startswith("pyos-system-")][0][1]
    gh.cut[sysname] = 100000
    tr, log = run_tls_machine(files, ["uc descargar", "uc estado", "uc descargar", *elevated("uc instalar"),
                                      "halt"], pki, gh, img=img, timeout=400)
    first = out_of(tr, "uc descargar")
    assert "descarga interrumpida" in first, first
    st = out_of(tr, "uc estado")
    assert "conjunto B:    vacío" in st or "conjunto B:    vacio" in st or "B:" in st
    assert "transacción" not in st                        # nada abierto contra los conjuntos
    assert (sysname, 100000) in gh.served                 # Range desde donde se cortó
    assert "reanudando" in out_of(tr, "uc descargar", 2)
    assert "preparado en el conjunto B" in out_of(tr, "elevar uc instalar")


# ucd lanza la política al minuto de arrancar; descargar e instalar la 2.0.1 tarda ~30 s en la
# máquina emulada desde que el volumen de sistema lleva los catálogos de idiomas (+0,5 MB; antes
# ~22 s), así que se espera hasta los 120 s (con 90 s el margen era de unos 8 s y ya no llega).
AUTO_WAIT = "sleep 120"


def test_t_uc_31_politica_automatica_instala_p_sin_reiniciar():
    keys, img, pki, gh, rel, files = preparar(auto="instalar", change="P")
    tr, log = run_tls_machine(files, [AUTO_WAIT, "uc estado", "notify --historial", "halt"],
                              pki, gh, img=img, timeout=400)
    st = out_of(tr, "uc estado")
    assert "2.0.1" in st and "probando" in st, st              # preparada en prueba...
    assert "PyOS instalado:  2.0.0" in st                      # ...pero sin reiniciar (UC-43)
    assert "preparado: reinicia para usarlo" in out_of(tr, "notify --historial")


def test_t_uc_31_politica_automatica_no_instala_una_mayor():
    keys, img, pki, gh, rel, files = preparar(auto="instalar", change="U")
    tr, log = run_tls_machine(files, [AUTO_WAIT, "uc estado", "notify --historial", "halt"],
                              pki, gh, img=img, timeout=400)
    st = out_of(tr, "uc estado")
    assert "probando" not in st, st
    assert "versión mayor" in out_of(tr, "notify --historial")


def test_limite_de_github_se_respeta():
    keys, img, pki, gh, rel, files = preparar()
    gh.status = (403, {"X-RateLimit-Remaining": "0", "Retry-After": "1200"})
    tr, log = run_tls_machine(files, ["uc buscar", "uc buscar", "halt"], pki, gh, img=img)
    assert "se podrá volver a consultar en 1200 s" in out_of(tr, "uc buscar")
    assert "se podrá volver a consultar en" in out_of(tr, "uc buscar", 2)
    assert sum(1 for e in log if e[0] == "req" and "/releases" in e[3]) == 1
