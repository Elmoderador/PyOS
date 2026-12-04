"""/lib/x509.py (2.0.1): una extensión crítica que no se entiende invalida el certificado
(RFC 5280 §4.2). En 2.0.0 se ignoraba: una CA intermedia con nameConstraints críticas (limitada a
un dominio) podía firmar certificados para cualquier otro y PyOS los aceptaba."""
import datetime
from pathlib import Path

import pytest

cryptography = pytest.importorskip("cryptography")
from cryptography import x509                                    # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec          # noqa: E402
from cryptography.x509.oid import NameOID                         # noqa: E402

LIB = Path(__file__).resolve().parent.parent / "pyos" / "userland" / "lib" / "x509.py"
ROOTS = Path(__file__).resolve().parent.parent / "pyos" / "userland" / "usr" / "share" / "pyos" / "roots"


def lib():
    ns = {"tr": lambda s: s}
    exec(compile(LIB.read_text("utf-8"), str(LIB), "exec"), ns)
    return ns


def cert(exts):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "x")])
    now = datetime.datetime(2026, 1, 1)
    b = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
         .serial_number(1).not_valid_before(now).not_valid_after(now + datetime.timedelta(days=30)))
    for ext, critical in exts:
        b = b.add_extension(ext, critical=critical)
    return b.sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.DER)


NC = x509.NameConstraints(permitted_subtrees=[x509.DNSName("example.test")], excluded_subtrees=None)
BC = x509.BasicConstraints(ca=True, path_length=0)
SAN = x509.SubjectAlternativeName([x509.DNSName("pyos.test")])


def test_extension_critica_desconocida_invalida():
    L = lib()
    with pytest.raises(L["X509Error"], match="2.5.29.30"):
        L["parse_cert"](cert([(BC, True), (NC, True)]))


def test_desconocida_no_critica_y_conocidas_criticas_valen():
    L = lib()
    c = L["parse_cert"](cert([(BC, True), (NC, False), (SAN, True)]))
    assert c["ext"]["ca"] and c["ext"]["san"] == ["pyos.test"]


def test_las_raices_del_sistema_siguen_valiendo():
    L = lib()
    ders = sorted(ROOTS.glob("*.der"))
    assert len(ders) == 6
    for p in ders:
        L["parse_cert"](p.read_bytes())


def test_raices_que_no_son_del_sistema_no_cuentan():
    """3.0: /etc/pyos/roots/*.der solo vale si es de uid 0 y nadie más puede escribirla."""
    ns = lib()
    der = (ROOTS / sorted(p.name for p in ROOTS.iterdir() if p.name.endswith(".der"))[0]).read_bytes()
    files = {"buena.der": (0, 0o644), "de-ana.der": (1000, 0o644), "escribible.der": (0, 0o666)}
    ns["ROOT_DIRS"] = ("/etc/pyos/roots",)
    ns["listdir"] = lambda d: [(n, "file") for n in files]
    ns["stat"] = lambda p: {"uid": files[p.rsplit("/", 1)[1]][0], "perm": files[p.rsplit("/", 1)[1]][1]}
    ns["read_file"] = lambda p: der
    assert len(ns["load_roots"]()) == 1
