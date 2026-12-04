"""Verifica los artefactos de una Release de PyOS 2.x SIN claves privadas.

    python3 scripts/release/verificar_release.py <carpeta> --version 2.0.0 --publicas <claves_publicas.txt>

<carpeta> contiene lo que se va a subir: pyos-vX.img.gz, .vdi, .vhdx, .vmdk, PyOS-vX.zip y
SHA256SUMS. <claves_publicas.txt> es la salida de `python3 -m pyos.tools.release pubkeys
<claves>`: tres líneas «papel key_id clave_pública_hex». Solo claves PÚBLICAS.

Comprueba:
  1. SHA256SUMS: están los 5 ficheros, no hay de más y todas las sumas coinciden.
  2. El .img.gz descomprime a una imagen GPT con la partición EFI de PyOS.
  3. .vdi, .vhdx y .vmdk tienen exactamente el mismo contenido que esa imagen (qemu-img compare).
  4. Anclas de confianza (bootloader A y B, y kernel instalado): raíz y recuperación son las tuyas
     y la build es de «publicación» (no «desarrollo»).
  5. El almacén de claves del disco, reproducido desde esas anclas, da de alta TU clave de release.
  6. El manifiesto instalado está firmado por TU clave de release, verifica con la misma lógica
     que el kernel (verify_manifest) y es de la versión pedida, canal stable.
  7. Ninguna clave de desarrollo (key_id «*-dev») en ninguna parte.
  8. El .zip es de esa versión y no lleva ficheros .key ni nada de build/.
  9. (2.0.1) Si están los ficheros del Update Center (uc-manifest-vX y compañía): el manifiesto
     es el MISMO que el instalado en la imagen, cada componente y cada parte coincide con él,
     el paquete .ucb también, y los registros de claves son los del disco.
 10. (2.0.1) Las claves de sello de tiempo del volumen de sistema de la imagen, y, con --sello,
     que el sello de tiempo lo firma tu clave de sello, nombra esta versión y su manifiesto,
     y no ha caducado.
 11. (3.0) Con --anterior (la imagen publicada de la versión anterior): una máquina con esa
     versión acepta esta. Mismas raíz y recuperación; los registros de claves nuevos verifican
     sobre su almacén (los que ya tiene se saltan, como hace UC); el manifiesto verifica con el
     anillo resultante; y es de un solo tipo (el analizador 2.x rechaza «U+P+S»).
 12. (3.0) Con --reproducir, ejecutado desde el código del .zip: el kernel y el bootloader se
     vuelven a construir aquí con las claves PÚBLICAS y tienen que dar exactamente los SHA-256
     del manifiesto firmado (lo publicado sale de este código). El volumen de sistema lleva
     paquetes firmados con la clave de release y no se puede rehacer sin ella (Ed25519 es
     determinista: con la clave, construir_release da los mismos bytes).

Necesita Linux o WSL2 con gzip, mtools (mcopy) y qemu-utils (qemu-img). Sale con 0 si todo
está bien y con 1 si algo falla, diciendo qué.
"""
import argparse
import gzip
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import types
import zipfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT_DIR)

from pyos.kernel.crypto.manifest import ManifestError, verify_manifest  # noqa: E402
from pyos.kernel.update import bootfmt, trust  # noqa: E402

ESP_OFFSET = 1 << 20                     # mkuefi: la partición EFI empieza en el sector 2048


class Disk(object):
    def __init__(self, data):
        self.data = data

    def read(self, lba, n):
        return self.data[lba * 512:(lba + n) * 512]


def nombres(version):
    v = "v" + version
    return ["PyOS-%s.zip" % v, "pyos-%s.vdi" % v, "pyos-%s.vmdk" % v, "pyos-%s.vhdx" % v,
            "pyos-%s.img.gz" % v]


def nombres_uc(carpeta, version):
    """Ficheros del Update Center que debe haber según el manifiesto de la carpeta, o [] si no
    hay manifiesto (Release solo con imágenes, como la 2.0.0)."""
    from pyos.kernel.crypto.manifest import parse_manifest
    mpath = os.path.join(carpeta, "uc-manifest-v%s" % version)
    if not os.path.exists(mpath):
        return []
    with open(mpath, "rb") as f:
        m = parse_manifest(f.read())
    out = ["uc-manifest-v%s" % version, "uc-manifest-v%s.sig" % version, m["changelog"]["asset"],
           "pyos-update-v%s.ucb" % version]
    for comp in m["order"]:
        c = m["components"][comp]
        out += [c["asset"]] if c["parts"] == 1 else \
            ["%s.part%d" % (c["asset"], i) for i in range(1, c["parts"] + 1)]
    out += sorted(n for n in os.listdir(carpeta) if n.startswith("keyrec-"))
    return out


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def leer_publicas(path):
    """{papel: (key_id, pubkey bytes)} de la salida de `release pubkeys`."""
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            p = line.split()
            if not p:
                continue
            if len(p) != 3 or p[0] not in ("root", "recovery", "release", "timestamp"):
                raise SystemExit("%s: línea no válida (se espera «papel key_id hex»): %r" % (path, line))
            pub = bytes.fromhex(p[2])
            if len(pub) != 32:
                raise SystemExit("%s: la clave pública de %s no tiene 32 bytes" % (path, p[0]))
            out[p[0]] = (p[1], pub)
    if not {"root", "recovery", "release"} <= set(out):
        raise SystemExit("%s: faltan claves públicas (hay %s)" % (path, sorted(out)))
    return out


def anclas(py_bytes):
    mod = types.ModuleType("anclas")
    exec(compile(py_bytes, "anchors.py", "exec"), mod.__dict__)
    root, rec = trust.anchors_from_module(mod)
    return root, rec, getattr(mod, "BUILD", None)


class Informe(object):
    def __init__(self):
        self.fallos = []

    def ok(self, cond, que, detalle=""):
        print("%s %s%s" % ("OK   " if cond else "FALLO", que, (": " + detalle) if detalle else ""))
        if not cond:
            self.fallos.append(que)
        return cond


def comprobar_anclas(inf, donde, py_bytes, pub):
    root, rec, build = anclas(py_bytes)
    inf.ok(build == "publicación", "%s: build de publicación" % donde, repr(build))
    inf.ok(root == pub["root"], "%s: clave raíz" % donde, root[0] if root else "ninguna")
    inf.ok(rec == pub["recovery"], "%s: clave de recuperación" % donde, rec[0] if rec else "ninguna")
    return root, rec


def comprobar_disco(inf, disk_bytes, pub, version):
    """Lo de dentro de \\pyos\\disk.img: registro de arranque, almacén de claves, conjunto A."""
    d = Disk(disk_bytes)
    rec, errs = bootfmt.read_record(d)
    if not inf.ok(rec is not None, "registro de arranque", "; ".join(errs)):
        return
    chain, _ = bootfmt.read_keystore(d)
    inf.ok(bool(chain), "almacén de claves", "%d registros" % len(chain))
    kernel = d.read(bootfmt.kernel_lba(0), (rec.sets[0].kernel_size + 511) // 512)[:rec.sets[0].kernel_size]
    try:
        with zipfile.ZipFile(io.BytesIO(kernel)) as z:
            k_anchors = z.read("anchors.py")
    except (zipfile.BadZipFile, KeyError) as e:
        inf.ok(False, "kernel del conjunto A", str(e))
        return
    root, recov = comprobar_anclas(inf, "kernel del conjunto A", k_anchors, pub)
    kr, errors = trust.replay(chain, root, recov)
    inf.ok(not errors, "cadena de claves verifica desde tus anclas", "; ".join(errors))
    rid, rpub = pub["release"]
    k = kr.keys.get(rid)
    inf.ok(k is not None and k["pubkey"] == rpub and "stable" in k["channels"],
           "tu clave de release (%s) está dada de alta para stable" % rid)
    dev = [x for x in list(kr.keys) + [root[0] if root else "", recov[0] if recov else ""]
           if x.endswith("-dev")]
    inf.ok(not dev, "sin claves de desarrollo en el almacén", ", ".join(dev))
    try:
        manifest, sig = bootfmt.read_set_header(d, 0)
        m = verify_manifest(manifest, sig, kr.manifest_keys())
    except (bootfmt.FormatError, ManifestError) as e:
        inf.ok(False, "manifiesto del conjunto A firmado y válido", str(e))
        return
    inf.ok(m["key_id"] == rid, "manifiesto firmado con tu clave de release", m["key_id"])
    inf.ok(m["version"] == version, "versión del manifiesto", m["version"])
    inf.ok(m["channel"] == "stable", "canal del manifiesto", m["channel"])
    disco = {"manifest": manifest, "sig": sig, "chain": list(chain), "m": m, "anchors": (root, recov),
             "tskeys": leer_sistema(inf, d, rec, m, "/usr/share/pyos/uc-timestamp.keys")}
    return disco


def leer_sistema(inf, d, rec, m, path):
    """Un fichero del volumen de sistema del conjunto A, leído con verity (la misma raíz que
    verifica el kernel). None si no existe."""
    from pyos.kernel.fs.buffercache import BufferCache
    from pyos.kernel.fs.pyfs import PyFS
    from pyos.kernel.fs.verity import VerityDisk, SECTORS, BLOCK
    from pyos.kernel.errors import KError
    s = m["components"]["system"]
    try:
        nb, _ = bootfmt.split_system(s["size"])
        lba = bootfmt.sys_lba(rec, 0)
        vd = VerityDisk(d, lba, nb, lba + nb * SECTORS, bytes.fromhex(s["verity"]))
        fs = PyFS(BufferCache(vd, 0, BLOCK, nb), lambda: 0.0, readonly=True)
        ino = fs._walk(path.strip("/").split("/"))
        return bytes(fs.read(ino, 0, fs.iget(ino).size))
    except KError as e:
        if e.errno == 2:
            return None
        inf.ok(False, "volumen de sistema del conjunto A legible con verity", str(e))
        return None


def mcopy(img, src, dst):
    subprocess.run(["mcopy", "-n", "-i", "%s@@%d" % (img, ESP_OFFSET), src, dst], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def comprobar_imagen(inf, img, pub, version, tmp):
    with open(img, "rb") as f:
        head = f.read(1024)
    inf.ok(head[512:520] == b"EFI PART", "imagen GPT")
    for c in ("A", "B"):
        dst = os.path.join(tmp, "bootloader-%s.zip" % c)
        try:
            mcopy(img, "::/pyos/boot/%s/bootloader.zip" % c, dst)
            with zipfile.ZipFile(dst) as z:
                comprobar_anclas(inf, "bootloader %s" % c, z.read("pyosfw/kernel/anchors.py"), pub)
        except (subprocess.CalledProcessError, zipfile.BadZipFile, KeyError) as e:
            inf.ok(False, "bootloader %s" % c, str(e))
    dst = os.path.join(tmp, "disk.img")
    try:
        mcopy(img, "::/pyos/disk.img", dst)
    except subprocess.CalledProcessError as e:
        inf.ok(False, "\\pyos\\disk.img en la partición EFI", e.stderr.decode(errors="replace"))
        return
    with open(dst, "rb") as f:
        return comprobar_disco(inf, f.read(), pub, version)


def leer(carpeta, n):
    with open(os.path.join(carpeta, n), "rb") as f:
        return f.read()


def comprobar_uc(inf, carpeta, version, disco):
    """9. Los ficheros del Update Center son la misma versión que la imagen (2.0.1)."""
    from pyos.kernel.fs.verity import build_tree, BLOCK
    v = version
    um, us = leer(carpeta, "uc-manifest-v%s" % v), leer(carpeta, "uc-manifest-v%s.sig" % v)
    inf.ok(um == disco["manifest"] and us == disco["sig"],
           "uc: el manifiesto publicado es el instalado en la imagen")
    m = disco["m"]
    blobs = {}
    for comp in m["order"]:
        c = m["components"][comp]
        names = [c["asset"]] if c["parts"] == 1 else \
            ["%s.part%d" % (c["asset"], i) for i in range(1, c["parts"] + 1)]
        data = b"".join(leer(carpeta, n) for n in names)
        blobs[comp] = data
        inf.ok(len(data) == c["size"] and hashlib.sha256(data).hexdigest() == c["sha256"],
               "uc: %s coincide con el manifiesto (%d partes)" % (comp, len(names)))
        if comp == "system":
            nb, _ = bootfmt.split_system(len(data))
            _, root = build_tree(lambda i: data[i * BLOCK:(i + 1) * BLOCK], nb)
            inf.ok(root.hex() == c["verity"], "uc: raíz verity del sistema")
    ch = leer(carpeta, m["changelog"]["asset"])
    inf.ok(hashlib.sha256(ch).hexdigest() == m["changelog"]["sha256"], "uc: changelog")
    recs = []
    for rec_bytes, sig_bytes in disco["chain"]:
        seq = [l for l in rec_bytes.decode().splitlines() if l.startswith("seq: ")][0][5:]
        recs.append(("keyrec-%s" % seq, rec_bytes, sig_bytes))
    for n, rb, sb in recs:
        inf.ok(leer(carpeta, n) == rb and leer(carpeta, n + ".sig") == sb,
               "uc: %s es el registro de claves del disco" % n)
    ucb = leer(carpeta, "pyos-update-v%s.ucb" % v)
    want = [b"PYOSUCB 1\n"]
    for n, rb, sb in recs:
        want += [("%s %d\n" % (n, len(rb))).encode(), rb, ("%s.sig %d\n" % (n, len(sb))).encode(), sb]
    want += [("manifest %d\n" % len(um)).encode(), um, ("manifest.sig %d\n" % len(us)).encode(), us]
    for comp in m["order"]:
        c = m["components"][comp]
        data = blobs[comp]
        if c["parts"] == 1:
            want += [("%s %d\n" % (c["asset"], len(data))).encode(), data]
        else:
            for i in range(c["parts"]):
                part = data[i * (4 << 20):(i + 1) * (4 << 20)]
                want += [("%s.part%d %d\n" % (c["asset"], i + 1, len(part))).encode(), part]
    want += [("changelog %d\n" % len(ch)).encode(), ch, b"end\n"]
    inf.ok(ucb == b"".join(want), "uc: el paquete .ucb lleva exactamente lo mismo")


def comprobar_sello(inf, carpeta, version, disco, pub, um):
    """10. Sello de tiempo inicial firmado con TU clave de sello, para esta versión."""
    import time as _t
    from pyos.kernel.crypto import ed25519
    tsk = disco.get("tskeys")
    inf.ok(tsk is not None, "imagen: lleva claves de sello de tiempo (/usr/share/pyos/uc-timestamp.keys)")
    if "timestamp" not in pub:
        inf.ok(False, "claves_publicas.txt trae la clave de sello de tiempo")
        return
    kid, tpub = pub["timestamp"]
    if tsk is not None:
        inf.ok(("key: %s %s stable" % (kid, tpub.hex())).encode() in tsk,
               "imagen: la clave de sello de tiempo es la tuya", kid)
    if carpeta is None:
        return
    body, sig = leer(carpeta, "uc-timestamp-stable"), leer(carpeta, "uc-timestamp-stable.sig")
    f = dict(l.split(": ", 1) for l in body.decode("ascii").splitlines()[1:-1])
    sl = sig.decode("ascii").splitlines()
    ok = len(sl) == 4 and sl[1] == "key_id: " + kid and \
        ed25519.verify(tpub, body, bytes.fromhex(sl[2][9:]))
    inf.ok(ok, "sello: firmado con tu clave de sello de tiempo", kid)
    inf.ok(f.get("version") == version and f.get("channel") == "stable", "sello: versión y canal",
           "%s %s" % (f.get("version"), f.get("channel")))
    inf.ok(f.get("manifest") == hashlib.sha256(um).hexdigest(), "sello: manifiesto de esta versión")
    now = _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime())
    inf.ok(f.get("expires", "") > now, "sello: no ha caducado", f.get("expires", "?"))


def comprobar_zip(inf, path, version):
    pref = "PyOS-v%s/" % version
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        inf.ok(names and all(n.startswith(pref) for n in names), "zip: todo dentro de %s" % pref)
        malos = [n for n in names if n.endswith(".key") or "/build/" in n or "__pycache__" in n]
        inf.ok(not malos, "zip: sin claves, build/ ni __pycache__", ", ".join(malos[:5]))
        ver = z.read(pref + "pyos/kernel/version.py").decode() if pref + "pyos/kernel/version.py" in names else ""
        cl = z.read(pref + "CHANGELOG.md").decode("utf-8") if pref + "CHANGELOG.md" in names else ""
        inf.ok(("## %s " % version) in cl, "zip: el CHANGELOG tiene la entrada %s" % version)
        if ver:
            inf.ok(version in ver, "zip: pyos/kernel/version.py dice %s" % version)


def anillo_anterior(inf, old_img, tmp):
    """Anclas y almacén de claves de la imagen de la versión anterior: lo que tiene una máquina
    que no ha actualizado todavía."""
    dst = os.path.join(tmp, "disk-anterior.img")
    try:
        mcopy(old_img, "::/pyos/disk.img", dst)
    except subprocess.CalledProcessError as e:
        inf.ok(False, "disk.img de la versión anterior", e.stderr.decode(errors="replace"))
        return None
    with open(dst, "rb") as f:
        d = Disk(f.read())
    os.remove(dst)
    rec, errs = bootfmt.read_record(d)
    if not inf.ok(rec is not None, "versión anterior: registro de arranque", "; ".join(errs)):
        return None
    chain, _ = bootfmt.read_keystore(d)
    kernel = d.read(bootfmt.kernel_lba(0), (rec.sets[0].kernel_size + 511) // 512)[:rec.sets[0].kernel_size]
    with zipfile.ZipFile(io.BytesIO(kernel)) as z:
        root, recov, _ = anclas(z.read("anchors.py"))
    kr, errors = trust.replay(chain, root, recov)
    inf.ok(not errors, "versión anterior: su cadena de claves verifica", "; ".join(errors))
    kr.anchors = (root, recov)
    return kr


def comprobar_continuidad(inf, kr, disco):
    """3.0: lo que hará una máquina con la versión anterior al ver esta Release: aplica los
    registros de claves nuevos (los de seq que ya tiene los salta, como uclib) y verifica el
    manifiesto con el anillo resultante. Si falla, esa máquina rechazaría la actualización
    (p. ej. una release.key nueva sin keychain.ucb, o una raíz distinta)."""
    old_anchors = getattr(kr, "anchors", None)
    if old_anchors is not None and disco.get("anchors") is not None:
        inf.ok(old_anchors[0] == disco["anchors"][0],
               "misma clave raíz que la versión anterior (rotarla no está soportado)",
               "%s / %s" % (old_anchors[0][0] if old_anchors[0] else "-",
                            disco["anchors"][0][0] if disco["anchors"][0] else "-"))
        inf.ok(old_anchors[1] == disco["anchors"][1],
               "misma clave de recuperación que la versión anterior (las máquinas viejas siguen "
               "confiando en la suya)",
               "%s / %s" % (old_anchors[1][0] if old_anchors[1] else "-",
                            disco["anchors"][1][0] if disco["anchors"][1] else "-"))
    nuevos = 0
    for rec_bytes, sig_bytes in disco["chain"]:
        try:
            kr.apply(rec_bytes, sig_bytes)
            nuevos += 1
        except ManifestError as e:
            if "repetido o antiguo" not in str(e):
                inf.ok(False, "versión anterior: acepta los registros de claves nuevos", str(e))
                return
    inf.ok(True, "versión anterior: acepta los registros de claves de esta Release",
           "%d nuevos" % nuevos)
    try:
        m = verify_manifest(disco["manifest"], disco["sig"], kr.manifest_keys())
    except ManifestError as e:
        inf.ok(False, "versión anterior: acepta el manifiesto firmado de esta versión", str(e))
        return
    inf.ok(True, "versión anterior: acepta el manifiesto firmado de esta versión", m["key_id"])
    inf.ok(len(m["kinds"]) == 1 and not m["type_legacy"],
           "manifiesto de un solo tipo (lo leen los analizadores 2.x)", "+".join(m["kinds"]))


def comprobar_reproducible(inf, disco, pub):
    """12. Kernel y bootloader reconstruidos desde ESTE árbol con las claves públicas."""
    from pyos.tools import mkimage
    keys = mkimage.BuildKeys((pub["root"][0], None, pub["root"][1]),
                             (pub["recovery"][0], None, pub["recovery"][1]),
                             (pub["release"][0], None, pub["release"][1]), build="publicación")
    comps = disco["m"]["components"]
    for n, build in (("kernel", mkimage.build_kernel_image), ("bootloader", mkimage.build_bootloader_zip)):
        got = hashlib.sha256(build(keys)).hexdigest()
        inf.ok(got == comps[n]["sha256"], "reproducible: %s de este código = el del manifiesto" % n,
               "" if got == comps[n]["sha256"] else "%s != %s" % (got[:16], comps[n]["sha256"][:16]))


def comprobar_anterior(inf, img, anterior, disco, tmp):
    """Un manifiesto con «bootloader change=none» promete que el bootloader no cambia: quien
    actualiza conserva el suyo. Se comprueba contra la imagen publicada de la versión anterior.
    3.0: y que una máquina con esa versión acepta las claves y el manifiesto de esta."""
    old = os.path.join(tmp, "anterior.img")
    with gzip.open(anterior, "rb") as src, open(old, "wb") as dst:
        shutil.copyfileobj(src, dst, 1 << 20)
    kr = anillo_anterior(inf, old, tmp)
    if kr is not None:
        comprobar_continuidad(inf, kr, disco)
    comp = disco["m"]["components"].get("bootloader")
    if comp is None or comp["change"] != "none":
        inf.ok(True, "bootloader: el manifiesto lo actualiza (no hay que compararlo)")
        os.remove(old)
        return
    for c in ("A", "B"):
        n, o = os.path.join(tmp, "bl-nuevo-%s.zip" % c), os.path.join(tmp, "bl-anterior-%s.zip" % c)
        try:
            mcopy(img, "::/pyos/boot/%s/bootloader.zip" % c, n)
            mcopy(old, "::/pyos/boot/%s/bootloader.zip" % c, o)
        except subprocess.CalledProcessError as e:
            inf.ok(False, "bootloader %s de la versión anterior" % c, str(e))
            continue
        igual = sha256(n) == sha256(o)
        inf.ok(igual, "bootloader %s idéntico al de %s (change=none)" % (c, os.path.basename(anterior)),
               "" if igual else "%s != %s" % (sha256(n)[:16], sha256(o)[:16]))
    os.remove(old)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("carpeta")
    ap.add_argument("--version", required=True)
    ap.add_argument("--publicas", required=True, help="salida de `release pubkeys` (solo públicas)")
    ap.add_argument("--con-uc", action="store_true",
                    help="exigir los ficheros del Update Center (desde la 2.0.1)")
    ap.add_argument("--sello", help="carpeta con uc-timestamp-stable y .sig (sello inicial)")
    ap.add_argument("--anterior", help="pyos-vX.img.gz de la versión anterior: si el manifiesto dice "
                    "bootloader change=none, su bootloader.zip tiene que ser idéntico; 3.0: y una "
                    "máquina con esa versión tiene que aceptar las claves y el manifiesto de esta")
    ap.add_argument("--reproducir", action="store_true",
                    help="3.0: reconstruir kernel y bootloader con este código y las claves públicas "
                    "y compararlos con el manifiesto (ejecutar desde el código del .zip)")
    a = ap.parse_args(argv)
    for tool in ("mcopy", "qemu-img"):
        if shutil.which(tool) is None:
            raise SystemExit("falta %s (sudo apt install mtools qemu-utils)" % tool)
    pub = leer_publicas(a.publicas)
    inf = Informe()
    for papel, (kid, _) in sorted(pub.items()):
        inf.ok(not kid.endswith("-dev"), "clave %s no es de desarrollo" % papel, kid)
    carpeta = os.path.abspath(a.carpeta)
    base = nombres(a.version)
    try:
        uc = nombres_uc(carpeta, a.version)
    except (ManifestError, OSError) as e:
        inf.ok(False, "uc: manifiesto legible", str(e))
        uc = []
    if a.con_uc:
        inf.ok(bool(uc), "están los ficheros del Update Center (uc-manifest-v%s...)" % a.version)
    names = base + uc
    # 1. SHA256SUMS
    sums = {}
    with open(os.path.join(carpeta, "SHA256SUMS"), encoding="ascii") as f:
        for line in f:
            if line.strip():
                h, n = line.split(None, 1)
                sums[n.strip().lstrip("*")] = h.lower()
    inf.ok(sorted(sums) == sorted(names), "SHA256SUMS lista justo los %d ficheros" % len(names),
           ", ".join(sorted(sums)) if len(sums) <= 8 else "%d ficheros" % len(sums))
    for n in names:
        p = os.path.join(carpeta, n)
        if inf.ok(os.path.isfile(p), "existe %s" % n):
            inf.ok(sums.get(n) == sha256(p), "suma de %s" % n)
    if inf.fallos:
        print("\nNo sigo: faltan ficheros o las sumas no coinciden.")
        return 1
    with tempfile.TemporaryDirectory(prefix="pyos-verif-") as tmp:
        img = os.path.join(tmp, "pyos.img")
        with gzip.open(os.path.join(carpeta, base[4]), "rb") as src, open(img, "wb") as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        disco = comprobar_imagen(inf, img, pub, a.version, tmp)
        if uc and disco:
            comprobar_uc(inf, carpeta, a.version, disco)
        if disco and (a.con_uc or a.sello):
            um = leer(carpeta, "uc-manifest-v%s" % a.version) if uc else disco["manifest"]
            comprobar_sello(inf, os.path.abspath(a.sello) if a.sello else None, a.version,
                            disco, pub, um)
        if a.anterior and disco:
            comprobar_anterior(inf, img, os.path.abspath(a.anterior), disco, tmp)
        if a.reproducir and disco:
            comprobar_reproducible(inf, disco, pub)
        for n in base[1:4]:
            r = subprocess.run(["qemu-img", "compare", "-q", img, os.path.join(carpeta, n)])
            inf.ok(r.returncode == 0, "%s tiene el mismo contenido que la .img" % n)
    comprobar_zip(inf, os.path.join(carpeta, base[0]), a.version)
    if inf.fallos:
        print("\nFALLAN %d comprobaciones: NO publiques estos ficheros." % len(inf.fallos))
        return 1
    print("\nTodo correcto: los artefactos son coherentes, llevan tus claves y la firma verifica.")
    print("Falta lo que este script no puede hacer: arrancarlos (validate_boot_qemu.py y vbox_validate.ps1).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
