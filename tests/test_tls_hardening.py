"""/lib/tls.py (2.0.1): límites que no dependen de la criptografía, probados fuera de PyOS."""
from pathlib import Path

import pytest

LIB = Path(__file__).resolve().parent.parent / "pyos" / "userland" / "lib" / "tls.py"


def lib():
    ns = {"tr": lambda s: s, "include": lambda p: None, "crypto": None}
    exec(compile(LIB.read_text("utf-8"), str(LIB), "exec"), ns)
    return ns


def test_mensaje_post_handshake_enorme_se_corta_al_ver_la_longitud():
    """En 2.0.0 el cliente esperaba a juntar el mensaje entero (hasta 16 MiB) en memoria."""
    T = lib()
    t = T["TLS"].__new__(T["TLS"])
    t.hsbuf = b""
    with pytest.raises(T["TLSError"]):
        t._post_handshake(b"\x04\xff\xff\xff" + b"x" * 100)


def test_ticket_normal_se_ignora():
    T = lib()
    t = T["TLS"].__new__(T["TLS"])
    t.hsbuf = b""
    t._post_handshake(b"\x04\x00\x00\x03abc")
    assert t.hsbuf == b""
