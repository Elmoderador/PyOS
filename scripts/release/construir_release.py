"""Construye las imágenes de publicación de PyOS con LAS CLAVES DEL PROPIETARIO.

Se ejecuta en el equipo del propietario (Linux o WSL2), desde el código descomprimido del .zip
de la Release, que es exactamente lo que se publica:

    python3 scripts/release/construir_release.py --claves ~/pyos-claves --salida ~/pyos-release/v3.0.0 \
        --zip ~/pyos-release/PyOS-v3.0.0.zip --cambios U --anterior 2.0.1 \
        --imagen-anterior ~/pyos-release/pyos-v2.0.1.img.gz

Hace, en este orden, y se para en el primer problema:
  1. Comprueba que el código es de publicación (versión sin «-dev») y coincide con el .zip, y que
     la versión sigue U.P.S. desde --anterior con los --cambios declarados (P nunca reinicia S;
     pyos/tools/ups.py).
  2. Comprueba las claves sin leer su contenido: carpeta fuera del código y de la salida, en un
     disco con permisos de Linux (no /mnt/c), carpeta 700 y ficheros 600.
  3. Carga root, recovery y release (solo en memoria; nada privado se escribe ni se imprime) y
     rechaza claves de desarrollo.
  4. Construye el disco UEFI con mkuefi.build_disk(release=True) en una carpeta NUEVA.
  5. Deja en <salida>/publicar los 5 ficheros con sus nombres de Release, los del Update Center
     (2.0.1: manifiesto firmado, componentes, .ucb, registros de claves; la MISMA versión que
     llevan las imágenes) y un SHA256SUMS de todo; en <salida>/sello el sello de tiempo inicial
     (si está timestamp.key) y en <salida>/claves_publicas.txt las claves PÚBLICAS.
  6. Ejecuta scripts/release/verificar_release.py sobre <salida>/publicar, con --reproducir
     (kernel y bootloader rehechos desde este código con las claves públicas) y, 3.0, con
     --anterior <imagen de la versión anterior>: una máquina con esa versión tiene que aceptar
     las claves y el manifiesto (docs/PUBLICAR_3.0.0.md).

Desde la 2.0.1 hace falta la clave de sello de tiempo (timestamp.pub, o timestamp.key para
firmar también el sello inicial) en la carpeta de claves:
    python3 -m pyos.tools.release keygen-timestamp <claves>

No toca nada fuera de <salida> y de la carpeta de trabajo de edk2 (--trabajo). Si <salida> ya
existe, no hace nada: así nunca pisa una build anterior.
"""
import argparse
import gzip
import hashlib
import os
import shutil
import stat
import sys
import zipfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT_DIR)

ROLES = ("root", "recovery", "release")


class Parada(SystemExit):
    pass


def parar(msg):
    raise Parada("construir_release: " + msg)


def dentro(path, base):
    path, base = os.path.realpath(path), os.path.realpath(base)
    return path == base or path.startswith(base + os.sep)


def comprobar_version():
    from pyos.kernel.version import VERSION
    if "-" in VERSION:
        parar("pyos/kernel/version.py dice %s: una build de publicación no lleva sufijo" % VERSION)
    return VERSION


def comprobar_zip(zip_path, version):
    """El .zip es de esta versión y su código es igual a este árbol (se construye lo que se publica)."""
    pref = "PyOS-v%s/" % version
    if not os.path.isfile(zip_path):
        parar("no encuentro el .zip: %s" % zip_path)
    distintos = []
    with zipfile.ZipFile(zip_path) as z:
        nombres = [n for n in z.namelist() if not n.endswith("/")]
        if not nombres or not all(n.startswith(pref) for n in nombres):
            parar("%s no es el código de la v%s (se espera todo dentro de %s)" % (zip_path, version, pref))
        for n in nombres:
            rel = n[len(pref):]
            local = os.path.join(ROOT_DIR, *rel.split("/"))
            if not os.path.isfile(local):
                distintos.append(rel + " (no está aquí)")
                continue
            with open(local, "rb") as f:
                if f.read() != z.read(n):
                    distintos.append(rel)
    if distintos:
        parar("el código de esta carpeta no es el del .zip (%d diferencias, p. ej. %s). "
              "Descomprime el .zip y ejecuta el script desde ahí." % (len(distintos), ", ".join(distintos[:3])))


def comprobar_carpeta_claves(claves, salida):
    """Comprobaciones de ubicación y permisos. NO lee el contenido de las claves."""
    if not os.path.isdir(claves):
        parar("no existe la carpeta de claves %s" % claves)
    if dentro(claves, ROOT_DIR):
        parar("las claves están dentro del código (%s): sácalas, acabarían en un .zip" % claves)
    if dentro(claves, salida) or dentro(salida, claves):
        parar("la salida y las claves no pueden estar una dentro de la otra")
    real = os.path.realpath(claves)
    if real.startswith("/mnt/"):
        parar("las claves están en %s (un disco de Windows visto desde WSL): ahí los permisos de "
              "Linux no se aplican. Cópialas al disco de WSL, p. ej. ~/pyos-claves (ver "
              "docs/PUBLICAR_2.0.0.md)" % real)
    faltan = [r for r in ROLES if not os.path.isfile(os.path.join(claves, r + ".key"))]
    if faltan:
        parar("faltan en %s: %s" % (claves, ", ".join(r + ".key" for r in faltan)))
    if os.name == "posix":
        malos = []
        if stat.S_IMODE(os.stat(claves).st_mode) & 0o077:
            malos.append("chmod 700 %s" % claves)
        for r in ROLES:
            p = os.path.join(claves, r + ".key")
            if stat.S_IMODE(os.stat(p).st_mode) & 0o077:
                malos.append("chmod 600 %s" % p)
        if malos:
            parar("las claves las puede leer otro usuario. Arréglalo con:\n  " + "\n  ".join(malos))


def cargar_claves(claves):
    from pyos.tools import release
    keys = release.keys_from_dir(claves)
    ids = [keys.root[0], keys.recovery[0], keys.release[0]]
    dev = [k for k in ids if k.endswith("-dev")]
    if dev:
        parar("claves de desarrollo: %s" % ", ".join(dev))
    if keys.build != "publicación":
        parar("las claves no se han cargado como de publicación")
    return keys


def texto_publicas(keys):
    rows = [("root", keys.root), ("recovery", keys.recovery), ("release", keys.release)]
    rows += [("timestamp", (t[0], None, t[2])) for t in keys.timestamp_keys]
    return "".join("%-9s %s %s\n" % (r, k[0], k[2].hex()) for r, k in rows)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def comprobar_ups(anterior, version, cambios):
    """U.P.S. (pyos/tools/ups.py): la versión nueva tiene que ser la que toca después de la
    anterior publicada con los cambios declarados. P nunca reinicia S; una corrección de
    seguridad cuenta en S. `anterior` None = primera versión de la línea (no se comprueba)."""
    if anterior is None:
        return None
    from pyos.tools import ups
    ch = parse_kv(cambios) if "=" in (cambios or "") else (cambios or "U")
    try:
        return ups.check(anterior, version, ch)
    except ups.UPSError as e:
        parar("numeración U.P.S.: %s" % e)


def parse_kv(text, conv=str):
    """'kernel=S,system=S,bootloader=none' -> dict."""
    out = {}
    for kv in (text or "").split(","):
        if kv.strip():
            k, sep, v = kv.partition("=")
            if not sep or k.strip() not in ("kernel", "system", "bootloader"):
                parar("valor no válido: %r (se espera componente=valor)" % kv)
            out[k.strip()] = conv(v.strip())
    return out


def construir(keys, salida, zip_path, version, trabajo, build_disk=None, cambios="U",
              antirretroceso="", desde=None, sello_key=None, released=None):
    """El paso 4–5 con unas claves ya cargadas. `build_disk` solo lo cambian las pruebas."""
    if build_disk is None:
        from pyos.tools.mkuefi import build_disk
    from pyos.tools import mkimage, release
    os.makedirs(salida)
    ch = parse_kv(cambios) if "=" in (cambios or "") else (cambios or "U")
    if isinstance(ch, dict) and set(ch) != {"kernel", "system", "bootloader"}:
        parar("--cambios tiene que dar kernel, system y bootloader")
    rel = mkimage.Release(keys, version=version, change=ch, released=released,
                          rollback=parse_kv(antirretroceso, int), min_from=desde or version)
    disco = os.path.join(salida, "construccion")
    outs = build_disk(disco, work=trabajo, keys=keys, release=True, rel=rel)
    pub = os.path.join(salida, "publicar")
    os.makedirs(pub)
    v = "v" + version
    for fmt in ("vdi", "vhdx", "vmdk"):
        shutil.copyfile(str(outs[fmt]), os.path.join(pub, "pyos-%s.%s" % (v, fmt)))
    with open(str(outs["img"]), "rb") as src, gzip.open(os.path.join(pub, "pyos-%s.img.gz" % v), "wb", 9) as dst:
        shutil.copyfileobj(src, dst, 1 << 20)
    shutil.copyfile(zip_path, os.path.join(pub, "PyOS-%s.zip" % v))
    nombres = ["PyOS-%s.zip" % v, "pyos-%s.vdi" % v, "pyos-%s.vmdk" % v, "pyos-%s.vhdx" % v,
               "pyos-%s.img.gz" % v]
    uc = os.path.join(salida, "uc-tmp")                 # ficheros del Update Center (2.0.1)
    release.release_assets(rel, uc)
    for n in sorted(os.listdir(uc)):
        if n != "SHA256SUMS":                           # se hace uno solo, de todo
            shutil.copyfile(os.path.join(uc, n), os.path.join(pub, n))
            nombres.append(n)
    shutil.rmtree(uc)
    with open(os.path.join(pub, "SHA256SUMS"), "w", encoding="ascii", newline="\n") as f:
        for n in nombres:
            f.write("%s  %s\n" % (sha256(os.path.join(pub, n)), n))
    if sello_key is not None:                           # sello de tiempo inicial (SPEC_UC §5.6)
        body, sig = release.make_timestamp(sello_key, rel.manifest)
        d = os.path.join(salida, "sello")
        os.makedirs(d)
        for n, data in (("uc-timestamp-stable", body), ("uc-timestamp-stable.sig", sig)):
            with open(os.path.join(d, n), "wb") as f:
                f.write(data)
    publicas = os.path.join(salida, "claves_publicas.txt")
    with open(publicas, "w", encoding="utf-8", newline="\n") as f:
        f.write(texto_publicas(keys))
    return pub, publicas


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--claves", required=True, help="carpeta con root.key, recovery.key y release.key")
    ap.add_argument("--salida", required=True, help="carpeta NUEVA para el resultado")
    ap.add_argument("--zip", required=True, help="PyOS-vX.Y.Z.zip que se va a publicar")
    ap.add_argument("--trabajo", default=os.path.expanduser("~/pyos-release/edk2-trabajo"),
                    help="caché de edk2 (Python.efi); se reutiliza entre builds")
    ap.add_argument("--cambios", default="U",
                    help="tipo de cambio: U, P, S o varios (P+S) para todo, o por componente: kernel=P+S,system=S,bootloader=none")
    ap.add_argument("--antirretroceso", default="",
                    help="índices anti-retroceso, p. ej. kernel=2,system=2 (los demás, 1)")
    ap.add_argument("--desde", default=None, help="versión mínima desde la que se actualiza (min_from)")
    ap.add_argument("--anterior", required=True,
                    help="última versión publicada de esta línea (p. ej. 2.0.1), o 'ninguna' si es la "
                         "primera: se comprueba que la nueva sigue U.P.S. (P nunca reinicia S)")
    ap.add_argument("--imagen-anterior", default=None,
                    help="3.0: pyos-vX.img.gz PUBLICADA de la versión anterior (obligatoria si hay "
                         "--anterior): se comprueba que una máquina con ella acepta la nueva")
    a = ap.parse_args(argv)
    claves = os.path.abspath(os.path.expanduser(a.claves))
    if a.anterior.lower() != "ninguna":
        if not a.imagen_anterior:
            parar("falta --imagen-anterior: la pyos-v%s.img.gz publicada (bájala de su Release). "
                  "Sin ella no se puede comprobar que las máquinas %s aceptarán esta versión"
                  % (a.anterior, a.anterior))
        if not os.path.isfile(os.path.expanduser(a.imagen_anterior)):
            parar("no encuentro %s" % a.imagen_anterior)
    salida = os.path.abspath(os.path.expanduser(a.salida))
    zip_path = os.path.abspath(os.path.expanduser(a.zip))
    if os.path.exists(salida):
        parar("%s ya existe: elige una carpeta nueva (no se pisa ninguna build anterior)" % salida)
    if dentro(salida, ROOT_DIR):
        parar("la salida no puede estar dentro del código")
    from pyos.tools.mkuefi import locate
    trabajo = os.path.abspath(os.path.expanduser(a.trabajo))
    tools = ["mkfs.vfat", "mcopy", "sgdisk", "qemu-img", "gzip"]
    if locate(trabajo) is None:                     # hay que compilar edk2
        tools += ["git", "make", "gcc", "nasm"]
    for tool in tools:
        if shutil.which(tool) is None:
            parar("falta la herramienta %s (ver docs/PUBLICAR_2.0.0.md, paso 1)" % tool)
    version = comprobar_version()
    comprobar_ups(None if a.anterior.lower() == "ninguna" else a.anterior, version, a.cambios)
    print("[1/6] versión %s (U.P.S. desde %s: correcta); comparando el código con %s"
          % (version, a.anterior, zip_path))
    comprobar_zip(zip_path, version)
    print("[2/6] comprobando la carpeta de claves (ubicación y permisos)")
    comprobar_carpeta_claves(claves, salida)
    print("[3/6] cargando las claves (solo en memoria)")
    keys = cargar_claves(claves)
    print("      raíz %s · recuperación %s · release %s" % (keys.root[0], keys.recovery[0], keys.release[0]))
    if not keys.timestamp_keys:
        parar("falta la clave de sello de tiempo (timestamp.pub) en %s. Créala con:\n"
              "  python3 -m pyos.tools.release keygen-timestamp %s" % (claves, claves))
    sello_key = None
    tkey = os.path.join(claves, "timestamp.key")
    if os.path.exists(tkey):
        from pyos.tools import release as _rel
        if os.name == "posix" and stat.S_IMODE(os.stat(tkey).st_mode) & 0o077:
            parar("chmod 600 %s" % tkey)
        sello_key = _rel.load_key(tkey)[:2]
    print("      sello de tiempo %s%s" % (keys.timestamp_keys[0][0],
                                         "" if sello_key else " (solo la pública: sin sello inicial)"))
    print("[4/6] construyendo el disco UEFI y el Update Center (la primera vez compila edk2: tarda)")
    pub, publicas = construir(keys, salida, zip_path, version, trabajo, cambios=a.cambios,
                              antirretroceso=a.antirretroceso, desde=a.desde, sello_key=sello_key)
    del keys, sello_key
    print("[5/6] artefactos en %s" % pub)
    print("[6/6] verificando")
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "verificar_release", os.path.join(ROOT_DIR, "scripts", "release", "verificar_release.py"))
    ver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ver)
    sello = os.path.join(salida, "sello")
    rc = ver.main([pub, "--version", version, "--publicas", publicas, "--con-uc", "--reproducir"]
                  + (["--sello", sello] if os.path.isdir(sello) else [])
                  + (["--anterior", os.path.abspath(os.path.expanduser(a.imagen_anterior))]
                     if a.imagen_anterior else []))
    if rc == 0:
        print("\nListo. Siguiente: arrancar la imagen (docs/PUBLICAR_3.0.0.md).")
    return rc


if __name__ == "__main__":
    sys.exit(main())
