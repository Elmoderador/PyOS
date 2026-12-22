"""SDK de PyOS 2.0 (G9), herramientas del ANFITRIÓN.

    python3 -m pyos.tools.sdk nuevo <directorio> [texto|ventana|juego]   copia una plantilla
    python3 -m pyos.tools.sdk empaquetar <directorio> [salida.pkg]  PYOSPKG 1 (sin firma)
    python3 -m pyos.tools.sdk firmar <directorio> <clave> [salida.pkg] [--canal stable]
                                                                     PYOSPKG 2 firmado
    python3 -m pyos.tools.sdk abi                                   tabla de syscalls (Markdown)

<clave>: fichero "key_id hex(semilla)" (como los de release.py). Un sistema PyOS solo acepta
el paquete firmado si esa clave está en su almacén de claves, es decir, si la raíz la añadió
con un registro UCKEYREC (lo decide el propietario de la raíz). Sin eso, pkg lo rechaza: use
un paquete sin firma (`empaquetar`), que pkg instala como paquete local.
"""
import argparse
import os
import shutil
import sys
from pathlib import Path

from . import mkimage, release
from ..kernel import caps as kcaps
from ..kernel import syscalls

TEMPLATES = Path(__file__).resolve().parent.parent / "sdk" / "plantilla"


def syscall_table_md():
    table = syscalls.build_table()
    need = syscalls.required_caps()
    since = syscalls._SINCE
    rows = ["| Nº | Nombre | ABI | Capacidad |", "|---|---|---|---|"]
    for num in sorted(table):
        rows.append("| %d | `%s` | %d | %s |" % (num, table[num][0], since[num],
                                              "`%s`" % need[num] if num in need else "—"))
    return "\n".join(rows)


def nuevo(dest, kind="texto"):
    src = TEMPLATES / kind
    if not src.is_dir():
        raise SystemExit("plantilla desconocida: %s (texto | ventana | juego)" % kind)
    shutil.copytree(str(src), str(dest), ignore=shutil.ignore_patterns("__pycache__"))
    return dest


def _read(d):
    d = Path(d)
    meta = mkimage._pkginfo(d) if (d / "PKGINFO").exists() else None
    if meta is None:
        raise SystemExit("%s no tiene PKGINFO" % d)
    return meta, mkimage._pkgfiles(d)


def _pkginfo_any(d):
    meta = {}
    for line in (Path(d) / "PKGINFO").read_text(encoding="utf-8").splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta


def empaquetar(d, out=None):
    meta = _pkginfo_any(d)
    files = mkimage._pkgfiles(Path(d))
    data = mkimage.pack(meta, files)
    out = out or "%s-%s.pkg" % (meta["name"], meta["version"])
    Path(out).write_bytes(data)
    return out


def firmar(d, keyfile, out=None, channel="stable"):
    meta = _pkginfo_any(d)
    files = mkimage._pkgfiles(Path(d))
    kid, seed, pub = release.load_key(keyfile)
    keys = mkimage.BuildKeys(None, None, (kid, seed, pub), build="sdk")
    data = mkimage.pack2(meta, files, keys, channel)
    out = out or "%s-%s.pkg" % (meta["name"], meta["version"])
    Path(out).write_bytes(data)
    return out


def clave(key_id, path):
    """4.0.0: clave de editor de terceros (ed25519) para firmar PYOSPKG 3. Es TUYA: el
    administrador de cada equipo decide si confía en ella (pkg clave añadir ...)."""
    import os
    from . import ed25519sign
    seed = os.urandom(32)
    release.save_key(path, key_id, seed)
    return "key %s %s" % (key_id, ed25519sign.public_key(seed).hex())


def firmar3(d, keyfile, out=None):
    meta = _pkginfo_any(d)
    files = mkimage._pkgfiles(Path(d))
    key = release.load_key(keyfile)
    data = mkimage.pack3(meta, files, key)
    out = out or "%s-%s.pkg" % (meta["name"], meta["version"])
    Path(out).write_bytes(data)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pyos.tools.sdk")
    sub = ap.add_subparsers(dest="cmd")
    n = sub.add_parser("nuevo")
    n.add_argument("dir")
    n.add_argument("tipo", nargs="?", default="texto")
    e = sub.add_parser("empaquetar")
    e.add_argument("dir")
    e.add_argument("salida", nargs="?")
    f = sub.add_parser("firmar")
    f.add_argument("dir")
    f.add_argument("clave")
    f.add_argument("salida", nargs="?")
    f.add_argument("--canal", default="stable")
    c = sub.add_parser("clave")
    c.add_argument("key_id")
    c.add_argument("fichero")
    f3 = sub.add_parser("firmar3")
    f3.add_argument("dir")
    f3.add_argument("clave")
    f3.add_argument("salida", nargs="?")
    sub.add_parser("abi")
    a = ap.parse_args(argv)
    if a.cmd == "nuevo":
        print(nuevo(a.dir, a.tipo))
    elif a.cmd == "empaquetar":
        print(empaquetar(a.dir, a.salida))
    elif a.cmd == "firmar":
        print(firmar(a.dir, a.clave, a.salida, a.canal))
    elif a.cmd == "clave":
        print(clave(a.key_id, a.fichero))
    elif a.cmd == "firmar3":
        print(firmar3(a.dir, a.clave, a.salida))
    elif a.cmd == "abi":
        print(syscall_table_md())
    else:
        ap.print_help()
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
