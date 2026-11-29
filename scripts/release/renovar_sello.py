"""Renueva el sello de tiempo del Update Center (cada mes, y nunca para una versión vieja).

    python3 scripts/release/renovar_sello.py --clave timestamp.key --manifiesto <tu uc-manifest-vX> \
        --publicado <el uc-manifest-vX bajado de GitHub> --ultima vX.Y.Z --salida <carpeta NUEVA>

Se para, sin firmar nada, si:
  - el manifiesto publicado en GitHub no es byte a byte el de tu build (alguien lo ha cambiado,
    o no es la build que crees);
  - la versión del manifiesto no es la última Release (sellar una vieja congelaría a quien no
    tenga la nueva: es justo el ataque que el sello evita);
  - la carpeta de salida ya existe.
Después de firmar comprueba el sello con la clave pública (timestamp.pub si está al lado de la
clave) y escribe uc-timestamp-stable y uc-timestamp-stable.sig en --salida.
"""
import argparse
import hashlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)


def parar(msg):
    print("PARADO: " + msg, file=sys.stderr)
    raise SystemExit(1)


def comprobar(manifiesto, publicado, ultima):
    """Las comprobaciones previas; devuelve el manifiesto analizado."""
    from pyos.kernel.crypto.manifest import parse_manifest
    if manifiesto != publicado:
        parar("el uc-manifest de GitHub (%s) no es el de tu build (%s)" % (
            hashlib.sha256(publicado).hexdigest()[:16], hashlib.sha256(manifiesto).hexdigest()[:16]))
    m = parse_manifest(manifiesto)
    if "v" + m["version"] != ultima:
        parar("el manifiesto es de la %s y la última Release es %s: sella la última" % (
            m["version"], ultima))
    if m["channel"] != "stable":
        parar("el canal %s no lleva sello" % m["channel"])
    return m


def verificar(body, sig, pub, kid):
    from pyos.kernel.crypto import ed25519
    lines = sig.decode("ascii").split("\n")
    if lines[1] != "key_id: " + kid or not lines[2].startswith("ed25519: "):
        parar("firma del sello mal formada")
    if not ed25519.verify(pub, body, bytes.fromhex(lines[2][9:])):
        parar("el sello no verifica con la clave pública")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--clave", required=True)
    ap.add_argument("--manifiesto", required=True, help="uc-manifest-vX de tu carpeta publicar")
    ap.add_argument("--publicado", required=True, help="el mismo fichero bajado de la Release")
    ap.add_argument("--ultima", required=True, help="etiqueta de la última Release (vX.Y.Z)")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--dias", type=int, default=35)
    a = ap.parse_args(argv)
    from pyos.tools import release
    if os.path.exists(a.salida):
        parar("%s ya existe: elige una carpeta nueva" % a.salida)
    with open(a.manifiesto, "rb") as f:
        manifiesto = f.read()
    with open(a.publicado, "rb") as f:
        publicado = f.read()
    m = comprobar(manifiesto, publicado, a.ultima)
    tskey = release.load_key(a.clave)
    pubf = os.path.join(os.path.dirname(os.path.abspath(a.clave)), "timestamp.pub")
    if os.path.exists(pubf):
        kid, pub = release.load_pub(pubf)
        if (kid, pub) != (tskey[0], tskey[2]):
            parar("timestamp.key y timestamp.pub no son pareja")
    body, sig = release.make_timestamp(tskey[:2], manifiesto, days=a.dias)
    verificar(body, sig, tskey[2], tskey[0])
    os.makedirs(a.salida)
    for name, data in (("uc-timestamp-stable", body), ("uc-timestamp-stable.sig", sig)):
        with open(os.path.join(a.salida, name), "wb") as f:
            f.write(data)
    print(body.decode("ascii"), end="")
    print("sello de PyOS %s firmado con %s y comprobado" % (m["version"], tskey[0]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
