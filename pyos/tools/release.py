"""Herramienta de publicación de PyOS 2.x (bloque 2i; decisión E7).

Se ejecuta en el EQUIPO DEL PROPIETARIO, nunca en PyOS ni en un asistente. Solo biblioteca
estándar de Python 3 (la firma Ed25519 es pyos/tools/ed25519sign.py, Python puro).

    python3 -m pyos.tools.release keygen <directorio>            claves nuevas (raíz, recuperación,
                                                                  releases): guárdalas fuera de línea
    python3 -m pyos.tools.release pubkeys <directorio>           imprime las claves PÚBLICAS
    python3 -m pyos.tools.release build <claves> <salida> [--version X.Y.Z] [--channel stable]
                                         [--rollback kernel=N,system=N,bootloader=N] [--change U|P|S]
        genera los assets de la Release: pyos-kernel-vX.img, pyos-system-vX.img (troceado en
        partes de 4 MiB si hace falta), pyos-bootloader-vX.zip, uc-manifest-vX + .sig,
        CHANGELOG-vX.md y el paquete pyos-update-vX.ucb (todo junto, para `uc importar`).
    python3 -m pyos.tools.release image <claves> <imagen> [--size MB]
        disco de instalación con esas claves (base de mkuefi --release).
    python3 -m pyos.tools.release keygen-timestamp <directorio> [--suffix N]
        clave de sello de tiempo (2.0.1, SPEC_UC §5.6): timestamp.key (privada) y timestamp.pub.
        Solo sirve para firmar "esta es la última versión"; nunca firma versiones.
    python3 -m pyos.tools.release timestamp <timestamp.key> <uc-manifest-vX> <salida> [--days 35]
        sella la última versión del canal: uc-timestamp-<canal> y .sig. Se vuelve a firmar
        cada mes (y al publicar cada versión) y se sube a la Release «uc-timestamp».

    python3 -m pyos.tools.release keychain <claves> --anterior <carpeta> [--retirar-anterior]
        3.0: continuidad de claves con la versión anterior. <carpeta> tiene los keyrec-N y
        keyrec-N.sig de la Release anterior. Escribe <claves>/keychain.ucb = esa cadena + el alta
        (firmada con root.key) de una release.key NUEVA, con el siguiente seq; con
        --retirar-anterior, también la baja de las claves de release anteriores. Si release.key
        es la misma, la cadena queda igual. Se niega si root.key o recovery.key no son las que
        firman la cadena anterior: rotar la raíz o la recuperación no está soportado (las
        máquinas con la versión anterior no aceptarían la nueva).

Ficheros de claves (<directorio>/<papel>.key): una línea "key_id hex(semilla de 32 bytes)".
La herramienta NO sube nada a ningún sitio: la publicación la hace el propietario a mano.
"""
import argparse
import hashlib
import os
import sys

from . import ed25519sign, mkimage
from ..kernel.crypto.manifest import parse_manifest

PART = 4 * 1024 * 1024                 # UC-45


def load_key(path):
    with open(path, encoding="ascii") as f:
        kid, hexseed = f.read().split()
    seed = bytes.fromhex(hexseed)
    return (kid, seed, ed25519sign.public_key(seed))


def save_key(path, kid, seed):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write("%s %s\n" % (kid, seed.hex()))


TS_CHANNELS = ("stable",)
TS_DAYS = 35                     # se firma cada mes: 35 días dejan margen de unos días


def load_pub(path):
    """'key_id hex(clave pública)' (timestamp.pub)."""
    with open(path, encoding="ascii") as f:
        kid, hexpub = f.read().split()
    pub = bytes.fromhex(hexpub)
    if len(pub) != 32:
        raise ValueError("%s: la clave pública debe tener 32 bytes" % path)
    return kid, pub


def timestamp_pub_from_dir(d):
    """(key_id, pub) de la clave de sello de tiempo de la carpeta, o None. Basta timestamp.pub:
    la privada no tiene por qué estar en el equipo que construye."""
    pub = os.path.join(d, "timestamp.pub")
    if os.path.exists(pub):
        return load_pub(pub)
    key = os.path.join(d, "timestamp.key")
    if os.path.exists(key):
        kid, _, p = load_key(key)
        return kid, p
    return None


def keys_from_dir(d, chain_file=None):
    root = load_key(os.path.join(d, "root.key"))
    rec = load_key(os.path.join(d, "recovery.key"))
    rel = load_key(os.path.join(d, "release.key"))
    k = mkimage.BuildKeys(root, rec, rel, build="publicación")
    ts = timestamp_pub_from_dir(d)
    if ts is not None:
        k.timestamp_keys.append((ts[0], None, ts[1], TS_CHANNELS))
    chain_file = chain_file or os.path.join(d, "keychain.ucb")
    if os.path.exists(chain_file):
        k.chain = read_chain(chain_file)
    else:
        k.chain.append(k.keyrec(1, "add", rel[0], "release", rel[2], "stable"))
    return k


def read_chain(path):
    """Cadena de registros guardada como una serie de pares 'keyrec-N'/'keyrec-N.sig' UCB."""
    with open(path, "rb") as f:
        data = f.read()
    recs = dict(parse_ucb(data))
    chain = []
    for name in sorted((n for n in recs if not n.endswith(".sig")), key=lambda n: int(n[7:])):
        chain.append((recs[name], recs[name + ".sig"]))
    return chain


def write_chain(path, chain):
    """Lo contrario de read_chain: pares keyrec-N / keyrec-N.sig en un PYOSUCB 1."""
    out = [b"PYOSUCB 1\n"]
    for rec, sig in chain:
        seq = int([l for l in rec.decode().splitlines() if l.startswith("seq: ")][0][5:])
        for name, data in (("keyrec-%d" % seq, rec), ("keyrec-%d.sig" % seq, sig)):
            out.append(("%s %d\n" % (name, len(data))).encode("ascii"))
            out.append(data)
    out.append(b"end\n")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(b"".join(out))


def read_prev_chain(folder):
    """Cadena publicada con la versión anterior: keyrec-N y keyrec-N.sig de su Release."""
    names = sorted((n for n in os.listdir(folder) if n.startswith("keyrec-") and not n.endswith(".sig")),
                   key=lambda n: int(n[7:]))
    if not names:
        raise SystemExit("%s: no hay ningún keyrec-N (bájalos de la Release anterior)" % folder)
    chain = []
    for n in names:
        with open(os.path.join(folder, n), "rb") as f:
            rec = f.read()
        with open(os.path.join(folder, n + ".sig"), "rb") as f:
            sig = f.read()
        chain.append((rec, sig))
    return chain


def build_keychain(keys_dir, prev_folder, retire=False):
    """3.0: (cadena, cambios) para que las máquinas con la versión anterior acepten release.key."""
    from ..kernel.update import trust
    root = load_key(os.path.join(keys_dir, "root.key"))
    rec = load_key(os.path.join(keys_dir, "recovery.key"))
    rel = load_key(os.path.join(keys_dir, "release.key"))
    prev = read_prev_chain(prev_folder)
    kr, errors = trust.replay(prev, (root[0], root[2]), (rec[0], rec[2]))
    if errors:
        raise SystemExit("la cadena anterior no verifica con esta root.key/recovery.key (%s): "
                         "rotar la raíz o la recuperación no está soportado en 3.0.0; usa las "
                         "mismas que la versión anterior" % "; ".join(errors))
    if kr.root[0] != root[0]:
        raise SystemExit("la cadena anterior cambia la raíz a %s; root.key es %s" % (kr.root[0], root[0]))
    k = mkimage.BuildKeys(root, rec, rel, build="publicación")
    chain, changes, seq = list(prev), [], kr.seq
    old = sorted(kid for kid, v in kr.keys.items() if v["role"] == "release" and kid != rel[0])
    if rel[0] in kr.keys:
        if kr.keys[rel[0]]["pubkey"] != rel[2]:
            raise SystemExit("release.key tiene el key_id %s de la versión anterior pero otra "
                             "clave pública" % rel[0])
    elif rel[0] in kr.revoked:
        raise SystemExit("la clave de release %s está revocada en la cadena anterior" % rel[0])
    else:
        seq += 1
        chain.append(k.keyrec(seq, "add", rel[0], "release", rel[2], "stable"))
        changes.append("alta de %s (seq %d)" % (rel[0], seq))
        if retire:
            for kid in old:
                seq += 1
                chain.append(k.keyrec(seq, "revoke", kid, "release", kr.keys[kid]["pubkey"], "stable"))
                changes.append("baja de %s (seq %d)" % (kid, seq))
    kr2, errors = trust.replay(chain, (root[0], root[2]), (rec[0], rec[2]))
    if errors or rel[0] not in kr2.keys or len(chain) > trust.MAX_CHAIN:
        raise SystemExit("la cadena resultante no es válida: %s" % ("; ".join(errors) or "?"))
    return chain, changes


def parse_ucb(data):
    if not data.startswith(b"PYOSUCB 1\n"):
        raise ValueError("no es PYOSUCB 1")
    pos, out = 10, []
    while True:
        nl = data.index(b"\n", pos)
        head = data[pos:nl].decode("ascii")
        pos = nl + 1
        if head == "end":
            return out
        name, size = head.split(" ")
        size = int(size)
        out.append((name, data[pos:pos + size]))
        pos += size


def make_ucb(rel, keyrecs=(), part=PART):
    """Paquete PYOSUCB 1 (SPEC_UC §6.2) de una mkimage.Release."""
    m = parse_manifest(rel.manifest)
    out = [b"PYOSUCB 1\n"]

    def add(name, data):
        out.append(("%s %d\n" % (name, len(data))).encode("ascii"))
        out.append(data)

    for rec, sig in keyrecs:
        seq = int([l for l in rec.decode().splitlines() if l.startswith("seq: ")][0][5:])
        add("keyrec-%d" % seq, rec)
        add("keyrec-%d.sig" % seq, sig)
    add("manifest", rel.manifest)
    add("manifest.sig", rel.sig)
    blobs = {"kernel": rel.kernel, "system": rel.system, "bootloader": rel.bootloader}
    for comp in m["order"]:
        c = m["components"][comp]
        data = blobs[comp]
        if c["parts"] == 1:
            add(c["asset"], data)
        else:
            for i in range(c["parts"]):
                add("%s.part%d" % (c["asset"], i + 1), data[i * part:(i + 1) * part])
    add("changelog", rel.changelog)
    out.append(b"end\n")
    return b"".join(out)


def release_assets(rel, outdir):
    m = parse_manifest(rel.manifest)
    os.makedirs(outdir, exist_ok=True)
    v = rel.version
    files = {}
    blobs = {"kernel": rel.kernel, "system": rel.system, "bootloader": rel.bootloader}
    for comp in m["order"]:
        c = m["components"][comp]
        if c["parts"] == 1:
            files[c["asset"]] = blobs[comp]
        else:
            for i in range(c["parts"]):
                files["%s.part%d" % (c["asset"], i + 1)] = blobs[comp][i * PART:(i + 1) * PART]
    for rec, sig in rel.keys.chain:                     # registros de claves (SPEC_UC §5.5)
        seq = int([l for l in rec.decode().splitlines() if l.startswith("seq: ")][0][5:])
        files["keyrec-%d" % seq] = rec
        files["keyrec-%d.sig" % seq] = sig
    files["uc-manifest-v%s" % v] = rel.manifest
    files["uc-manifest-v%s.sig" % v] = rel.sig
    files["CHANGELOG-v%s.md" % v] = rel.changelog
    files["pyos-update-v%s.ucb" % v] = make_ucb(rel, rel.keys.chain)
    for name, data in sorted(files.items()):
        with open(os.path.join(outdir, name), "wb") as f:
            f.write(data)
    sums = "".join("%s  %s\n" % (hashlib.sha256(d).hexdigest(), n) for n, d in sorted(files.items()))
    with open(os.path.join(outdir, "SHA256SUMS"), "w", encoding="ascii") as f:
        f.write(sums)          # informativo: UC NO confía en este fichero (UC-23)
    return sorted(files)


def _iso(t):
    import time as _t
    return _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(t))


def make_timestamp(tskey, manifest, issued=None, days=TS_DAYS):
    """(UCTIME 1, UCSIG 1) que dice que `manifest` es la última versión de su canal."""
    import time as _t
    m = parse_manifest(manifest)
    if m["channel"] not in TS_CHANNELS + ("beta",):
        raise ValueError("el canal %s no lleva sello de tiempo" % m["channel"])
    if not 1 <= days <= 90:
        raise ValueError("--days entre 1 y 90")
    t0 = int(_t.time()) if issued is None else issued
    body = ("UCTIME 1\nchannel: %s\nversion: %s\nmanifest: %s\nissued: %s\nexpires: %s\n"
            "key_id: %s\nend\n" % (m["channel"], m["version"], hashlib.sha256(manifest).hexdigest(),
                                    _iso(t0), _iso(t0 + days * 86400), tskey[0])).encode("ascii")
    return body, ed25519sign.ucsig(tskey[0], tskey[1], body)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pyos.tools.release")
    sub = ap.add_subparsers(dest="cmd")
    g = sub.add_parser("keygen")
    g.add_argument("dir")
    g.add_argument("--suffix", default="1")
    p = sub.add_parser("pubkeys")
    p.add_argument("dir")
    b = sub.add_parser("build")
    b.add_argument("keys")
    b.add_argument("out")
    b.add_argument("--version")
    b.add_argument("--channel", default="stable")
    b.add_argument("--change", default="U")
    b.add_argument("--rollback", default="")
    gt = sub.add_parser("keygen-timestamp")
    gt.add_argument("dir")
    gt.add_argument("--suffix", default="1")
    t = sub.add_parser("timestamp")
    t.add_argument("key")
    t.add_argument("manifest")
    t.add_argument("out")
    t.add_argument("--days", type=int, default=TS_DAYS)
    kc = sub.add_parser("keychain")
    kc.add_argument("dir")
    kc.add_argument("--anterior", required=True)
    kc.add_argument("--retirar-anterior", action="store_true")
    i = sub.add_parser("image")
    i.add_argument("keys")
    i.add_argument("image")
    i.add_argument("--size", type=int, default=32)
    a = ap.parse_args(argv)
    if a.cmd == "keygen":
        os.makedirs(a.dir, exist_ok=True)
        for role, kid in (("root", "pyos-root-"), ("recovery", "pyos-recovery-"),
                          ("release", "pyos-release-")):
            save_key(os.path.join(a.dir, role + ".key"), kid + a.suffix, ed25519sign.new_seed())
        print("claves nuevas en %s: guárdalas FUERA DE LÍNEA (raíz y recuperación por separado)" % a.dir)
        return 0
    if a.cmd == "keychain":
        out = os.path.join(a.dir, "keychain.ucb")
        if os.path.exists(out):
            raise SystemExit("%s ya existe: no se pisa (bórralo tú si quieres rehacerlo)" % out)
        chain, changes = build_keychain(a.dir, a.anterior, a.retirar_anterior)
        write_chain(out, chain)
        print("keychain.ucb: %d registros; %s" % (len(chain), "; ".join(changes) or
                                                    "sin cambios (misma clave de release)"))
        return 0
    if a.cmd == "keygen-timestamp":
        os.makedirs(a.dir, exist_ok=True)
        kid, seed = "pyos-timestamp-" + a.suffix, ed25519sign.new_seed()
        save_key(os.path.join(a.dir, "timestamp.key"), kid, seed)
        fd = os.open(os.path.join(a.dir, "timestamp.pub"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write("%s %s\n" % (kid, ed25519sign.public_key(seed).hex()))
        print("clave de sello de tiempo en %s: timestamp.key (privada) y timestamp.pub" % a.dir)
        return 0
    if a.cmd == "timestamp":
        tskey = load_key(a.key)
        with open(a.manifest, "rb") as f:
            manifest = f.read()
        body, sig = make_timestamp(tskey, manifest, days=a.days)
        chan = parse_manifest(manifest)["channel"]
        os.makedirs(a.out, exist_ok=True)
        names = ("uc-timestamp-" + chan, "uc-timestamp-%s.sig" % chan)
        for name in names:                     # nunca pisa un sello anterior
            if os.path.exists(os.path.join(a.out, name)):
                raise SystemExit("%s ya existe en %s: usa otra carpeta" % (name, a.out))
        for name, data in zip(names, (body, sig)):
            fd = os.open(os.path.join(a.out, name), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            print(name)
        return 0
    if a.cmd == "pubkeys":
        for role in ("root", "recovery", "release"):
            kid, _, pub = load_key(os.path.join(a.dir, role + ".key"))
            print("%-9s %s %s" % (role, kid, pub.hex()))
        return 0
    if a.cmd == "build":
        keys = keys_from_dir(a.keys)
        rb = dict((kv.split("=")[0], int(kv.split("=")[1])) for kv in a.rollback.split(",") if kv)
        rel = mkimage.Release(keys, version=a.version, channel=a.channel, rollback=rb,
                              change=a.change)
        for name in release_assets(rel, a.out):
            print(name)
        return 0
    if a.cmd == "image":
        keys = keys_from_dir(a.keys)
        print(mkimage.build(a.image, a.size, keys=keys))
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
