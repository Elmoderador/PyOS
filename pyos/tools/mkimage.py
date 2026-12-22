"""Construcción de la imagen de disco de PyOS 2.0 (formato de arranque v2).

Disposición (pyos/kernel/update/bootfmt.py):

    LBA 0 / 63         registro de arranque v2 (principal / respaldo)
    LBA 1..62          almacén de claves (dos copias)
    LBA 64..8191       conjuntos A y B: manifiesto instalado firmado + kernel
    LBA 8192..         sistema A | sistema B | datos

Junto a la imagen se crea su ESP (`<imagen>.esp/`): las dos copias de `bootloader.zip` y el
fichero de estado de la etapa 1. En UEFI, `mkuefi` pone esos ficheros en la partición FAT.

Claves (decisiones D1, E5, E6). La imagen solo lleva claves PÚBLICAS: la raíz y la de
recuperación van incluidas en el kernel y en el bootloader; la de releases entra en el almacén
de claves con un registro firmado por la raíz. Quien construye pasa un `BuildKeys`:

- `BuildKeys.ephemeral()` (por defecto): claves desechables en memoria. La imagen arranca, pero
  nadie podrá firmarle actualizaciones (las privadas no se guardan). Es la build de desarrollo.
- Las pruebas crean su propio `BuildKeys.ephemeral()` y lo conservan para firmar paquetes.
- Una build de publicación la hace `pyos/tools/release.py` en el equipo del propietario.
"""

import hashlib
import io
import os
import time
import zipfile
from pathlib import Path

from ..hal.emulated import FileDisk as DiskController
from ..kernel.errors import EEXIST, KError
from ..kernel.fs.buffercache import BufferCache
from ..kernel.fs.pyfs import BLOCK, PyFS
from ..kernel.fs.verity import build_tree
from ..kernel.cpu import pvmcache
from ..kernel.fs.vfs import O_CREAT, O_TRUNC, O_WRONLY, OpenFile
from ..kernel.update import bootfmt
from ..kernel.version import VERSION
from . import ed25519sign

PKG = Path(__file__).resolve().parent.parent
KERNEL_DIR = PKG / "kernel"
USERLAND_DIR = PKG / "userland"
PACKAGES_DIR = PKG / "packages"
CHANGELOG = PKG.parent / "CHANGELOG.md"
FS_LBA = bootfmt.SYS_LBA                  # compatibilidad: inicio de la zona de volúmenes
DEFAULT_CMDLINE = "init=/sbin/init.py quantum=5 hz=100 kbd=es"
SYS_SLOT_MB = 16                          # E10 ajustado: el sistema ocupa ~3 MiB (ver DECISIONS)
DEFAULT_PACKAGES = ("arcade", "look")     # forman parte del volumen de sistema
SYSTEM_TOP = ("bin", "sbin", "lib", "usr")
MOUNTPOINTS = ["etc", "var", "root", "home", "tmp", "dev", "proc", "mnt", "usr/local"]
DATA_SKELETON = ["etc", "etc/svc", "dev", "proc", "tmp", "root", "home", "mnt", "var", "var/log",
                 "var/run", "var/pkg", "var/pkg/repo", "var/pkg/db", "var/lib", "var/lib/uc",
                 "usr", "usr/local", "usr/local/bin", "usr/local/sbin", "usr/local/lib",
                 "usr/local/share", "usr/local/share/look/apps"]
ASSET_PART = 4 * 1024 * 1024
REPRO_TIME = 1767225600.0                 # 2026-01-01: fechas reproducibles en el sistema
CONFIG_PREFIXES = ("/etc/",)


def base_version(v=VERSION):
    return v.split("-", 1)[0]


# ------------------------------------------------------------------ claves
class BuildKeys(object):
    """Claves de una build. Las privadas solo viven en este objeto (memoria)."""

    def __init__(self, root, recovery, release, release_channels=("stable", "beta"), build=""):
        self.root, self.recovery, self.release = root, recovery, release   # (key_id, seed|None, pub)
        self.release_channels = tuple(release_channels)
        self.build = build
        self.chain = []                    # registros de claves (UCKEYREC, UCSIG)
        self.extra = {}                    # otras claves que una prueba quiera firmar
        # claves de sello de tiempo (2.0.1, SPEC_UC §5.6): [(key_id, seed|None, pub, canales)].
        # Solo la parte pública va a la imagen (/usr/share/pyos/uc-timestamp.keys).
        self.timestamp_keys = []

    @classmethod
    def ephemeral(cls, build="desarrollo", release_channels=("stable", "beta")):
        def mk(kid):
            seed = ed25519sign.new_seed()
            return (kid, seed, ed25519sign.public_key(seed))
        k = cls(mk("pyos-root-dev"), mk("pyos-recovery-dev"), mk("pyos-release-dev"),
                release_channels, build)
        k.chain.append(k.keyrec(1, "add", k.release[0], "release", k.release[2],
                                ",".join(release_channels)))
        ts = mk("pyos-timestamp-dev")
        k.timestamp_keys.append(ts + (tuple(c for c in release_channels if c != "sandbox"),))
        return k

    def timestamp_keys_file(self):
        """`UCTSKEYS 1` con las claves públicas de sello de tiempo, o None si no hay."""
        if not self.timestamp_keys:
            return None
        lines = ["key: %s %s %s" % (kid, pub.hex(), ",".join(ch))
                 for kid, _seed, pub, ch in self.timestamp_keys]
        return ("UCTSKEYS 1\n" + "".join(l + "\n" for l in lines) + "end\n").encode("ascii")

    def keyrec(self, seq, action, key_id, role, pub, channels, signer=None, not_before=None):
        signer = signer or (self.recovery if action == "replace-root" else self.root)
        body = ("UCKEYREC 1\nseq: %d\naction: %s\nkey_id: %s\nrole: %s\npubkey: %s\nchannels: %s\n"
                "not_before: %s\nsigned_by: %s\nend\n" % (
                    seq, action, key_id, role, pub.hex(), channels or "-",
                    not_before or "2026-01-01T00:00:00Z", signer[0])).encode()
        return body, ed25519sign.ucsig(signer[0], signer[1], body)

    def anchors_py(self):
        return ('"""Anclas de confianza generadas por mkimage (%s). Solo claves públicas."""\n'
                'ROOT = (%r, %r)\nRECOVERY = (%r, %r)\nBUILD = %r\n' % (
                    self.build, self.root[0], self.root[2].hex(), self.recovery[0],
                    self.recovery[2].hex(), self.build)).encode()

    def sign(self, data, key=None):
        key = key or self.release
        if key[1] is None:
            raise ValueError("no hay clave privada para %s" % key[0])
        return ed25519sign.ucsig(key[0], key[1], data)


# ------------------------------------------------------------------ imágenes de código
def _zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(entries):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))   # reproducible
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, entries[name])
    return buf.getvalue()


def build_kernel_image(keys=None) -> bytes:
    entries = {}
    for path in sorted(KERNEL_DIR.rglob("*.py")):
        entries[path.relative_to(KERNEL_DIR).as_posix()] = path.read_bytes()
    if keys is not None:
        entries["anchors.py"] = keys.anchors_py()
    return _zip(entries)


FW_KERNEL_MODULES = ("__init__.py", "errors.py", "crypto/__init__.py", "crypto/ed25519.py",
                     "crypto/manifest.py", "update/__init__.py", "update/bootfmt.py",
                     "update/trust.py")


def build_bootloader_zip(keys) -> bytes:
    """bootloader.zip: paquete `pyosfw` con el firmware (menú y bootloader) y los módulos del
    kernel que necesita para verificar (copiados, no duplicados en el repositorio)."""
    e = {"pyosfw/__init__.py": b""}
    for name in ("__init__.py", "firmware.py", "selector.py", "bootloader.py", "bootmsg.py"):
        e["pyosfw/boot/" + name] = (PKG / "boot" / name).read_bytes()
    for rel in FW_KERNEL_MODULES:
        e["pyosfw/kernel/" + rel] = (KERNEL_DIR / rel).read_bytes()
    e["pyosfw/kernel/anchors.py"] = keys.anchors_py()
    return _zip(e)


# ------------------------------------------------------------------ discos en memoria
class MemDisk(object):
    def __init__(self, sectors):
        self.buf = bytearray(sectors * 512)
        self.sectors = sectors

    def read(self, lba, n):
        return bytes(self.buf[lba * 512:(lba + n) * 512])

    def write(self, lba, data):
        self.buf[lba * 512:lba * 512 + len(data)] = data

    def flush(self):
        pass


def _ensure_dirs(fs, parts) -> None:
    for i in range(1, len(parts)):
        try:
            fs.mkdir(parts[:i])
        except KError as e:
            if e.errno != EEXIST:
                raise


def _exists(fs, dest: str) -> bool:
    try:
        fs.stat([p for p in dest.split("/") if p])
        return True
    except KError:
        return False


def install_file(fs, dest: str, data: bytes) -> None:
    parts = [p for p in dest.split("/") if p]
    _ensure_dirs(fs, parts)
    of = OpenFile(fs.open(parts, O_WRONLY | O_CREAT | O_TRUNC), O_WRONLY, dest)
    try:
        of.write(data)
    finally:
        of.close()


# ------------------------------------------------------------------ paquetes
def _pkginfo(d: Path) -> dict:
    meta = {}
    for line in (d / "PKGINFO").read_text(encoding="utf-8").splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    if meta.get("name") != d.name:
        raise ValueError("PKGINFO de %s: name no coincide" % d.name)
    return meta


def _pkgfiles(d: Path) -> dict:
    files = {}
    for f in sorted(d.rglob("*")):
        if f.is_file() and f.name != "PKGINFO" and "__pycache__" not in f.parts:
            files["/" + f.relative_to(d).as_posix()] = f.read_bytes()
    return files


def pack(meta: dict, files: dict) -> bytes:
    """Formato PYOSPKG 1: cabecera de texto + entradas 'file <ruta> <bytes>' + datos."""
    out = [b"PYOSPKG 1\n"]
    for key in ("name", "version", "description", "depends"):
        out.append(("%s: %s\n" % (key, meta.get(key, ""))).encode("utf-8"))
    for dest in sorted(files):
        data = files[dest]
        out.append(("file %s %d\n" % (dest, len(data))).encode("utf-8"))
        out.append(data)
        out.append(b"\n")
    out.append(b"end\n")
    return b"".join(out)


def pack2(meta: dict, files: dict, keys, channel="stable") -> bytes:
    """PYOSPKG 2 (pkg2 firmado): manifiesto UCPKG 1 con el hash de cada fichero + firma."""
    lines = ["UCPKG 1", "name: " + meta["name"], "version: " + meta["version"],
             "channel: " + channel, "key_id: " + keys.release[0],
             "depends: " + (" ".join(meta.get("depends", "").replace(",", " ").split()) or "-")]
    for dest in sorted(files):
        lines.append("file: %s sha256=%s size=%d" % (dest, hashlib.sha256(files[dest]).hexdigest(),
                                                     len(files[dest])))
    man = ("\n".join(lines) + "\nend\n").encode("ascii")
    sig = keys.sign(man)
    out = [b"PYOSPKG 2\n", b"manifest %d\n" % len(man), man, b"sig %d\n" % len(sig), sig]
    if meta.get("description"):
        out.append(("description: %s\n" % meta["description"]).encode("utf-8"))
    for dest in sorted(files):
        out.append(("file %s %d\n" % (dest, len(files[dest]))).encode("utf-8"))
        out.append(files[dest])
        out.append(b"\n")
    out.append(b"end\n")
    return b"".join(out)


def pack3(meta: dict, files: dict, key) -> bytes:
    """PYOSPKG 3 (4.0.0): paquete de terceros. Manifiesto UCPKG 2 (emisor, conflictos,
    capacidades declaradas y el hash de cada fichero) firmado con la clave del editor
    (key = (key_id, seed, pub)); el sistema lo verifica con su anillo de claves de terceros."""
    def words(k):
        return " ".join(meta.get(k, "").replace(",", " ").split()) or "-"
    lines = ["UCPKG 2", "name: " + meta["name"], "version: " + meta["version"],
             "issuer: " + (meta.get("issuer") or key[0]), "key_id: " + key[0],
             "depends: " + words("depends"), "conflicts: " + words("conflicts"), "caps: " + words("caps")]
    for dest in sorted(files):
        lines.append("file: %s sha256=%s size=%d" % (dest, hashlib.sha256(files[dest]).hexdigest(),
                                                     len(files[dest])))
    man = ("\n".join(lines) + "\nend\n").encode("ascii")
    sig = ed25519sign.ucsig(key[0], key[1], man)
    out = [b"PYOSPKG 3\n", b"manifest %d\n" % len(man), man, b"sig %d\n" % len(sig), sig]
    if meta.get("description"):
        out.append(("description: %s\n" % meta["description"]).encode("utf-8"))
    for dest in sorted(files):
        out.append(("file %s %d\n" % (dest, len(files[dest]))).encode("utf-8"))
        out.append(files[dest])
        out.append(b"\n")
    out.append(b"end\n")
    return b"".join(out)


def build_packages(src: Path = PACKAGES_DIR, keys=None) -> dict:
    """pyos/packages/<nombre>/PKGINFO + árbol de ficheros -> {'nombre-ver.pkg': bytes}."""
    result = {}
    if not src.is_dir():
        return result
    for d in sorted(p for p in src.iterdir() if p.is_dir()):
        meta = _pkginfo(d)
        files = _pkgfiles(d)
        result["%s-%s.pkg" % (meta["name"], meta["version"])] = (
            pack2(meta, files, keys) if keys is not None else pack(meta, files))
    return result


# ------------------------------------------------------------------ volumen de sistema
def system_files(keys=None) -> dict:
    """Ruta -> bytes de todo lo que va en el volumen de sistema. Con `keys`, los paquetes
    opcionales del repositorio del sistema van firmados (PYOSPKG 2)."""
    files = {}
    for path in sorted(USERLAND_DIR.rglob("*")):
        if path.is_dir() or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(USERLAND_DIR).as_posix()
        if rel.split("/", 1)[0] in SYSTEM_TOP:
            files["/" + rel] = path.read_bytes()
    for d in sorted(p for p in PACKAGES_DIR.iterdir() if p.is_dir() and p.name in DEFAULT_PACKAGES):
        meta = _pkginfo(d)
        pf = _pkgfiles(d)
        for dest, data in pf.items():
            if dest.split("/")[1] not in SYSTEM_TOP:
                raise ValueError("el paquete de sistema %s instala fuera de /bin,/sbin,/lib,/usr: %s"
                                 % (d.name, dest))
            files[dest] = data
        rec = "".join("%s: %s\n" % (k, meta.get(k, "")) for k in ("name", "version", "description",
                                                                   "depends"))
        rec += "system: yes\n" + "".join(p + "\n" for p in sorted(pf))
        files["/lib/pkg/db/" + meta["name"]] = rec.encode("utf-8")
    for name, data in build_packages(keys=keys).items():
        if name.split("-", 1)[0] not in DEFAULT_PACKAGES:
            files["/lib/pkg/repo/" + name] = data
    from . import i18n                      # catálogos de idiomas (pyos/locale -> .cat)
    files.update(i18n.image_files())
    tsk = keys.timestamp_keys_file() if keys is not None and hasattr(keys, "timestamp_keys_file") \
        else None
    if tsk is not None:                     # 2.0.1: claves de sello de tiempo (SPEC_UC §5.6)
        files["/usr/share/pyos/uc-timestamp.keys"] = tsk
    files[pvmcache.PATH] = build_pvmcode(files)     # 2.1: lo último, con todos los .py ya puestos
    return files


def build_pvmcode(files) -> bytes:
    """Código PVM precompilado de los .py del sistema (2.1, cpu/pvmcache): el kernel lo usa en
    vez de compilar cuando la fuente es idéntica byte a byte."""
    from ..kernel.cpu.compiler import compile_source
    return pvmcache.build(dict((p, d) for p, d in files.items() if p.endswith(".py")),
                          compile_source)


def build_system_volume(files=None) -> bytes:
    """PyFS de solo lectura + árbol verity. Devuelve los bytes del asset `system` (UC-34)."""
    files = system_files() if files is None else files
    clock = lambda: REPRO_TIME            # noqa: E731
    # 3.0: tamaño ajustado. Con el margen de antes (x1,35 + 2 bloques por fichero) el volumen
    # pasaba de 4 MiB, y un fichero de PyFS v1 no puede pasar de pyfs.MAX_FILE (~4,05 MiB): la
    # 2.0.1 guarda el asset `system` en su caché de UC. Si no cabe, se agranda.
    payload = sum(-(-len(d) // BLOCK) * BLOCK for d in files.values())
    nblocks = max(256, payload // BLOCK + len(files) // 4 + 48)
    while True:
        disk = MemDisk(nblocks * (BLOCK // 512))
        cache = BufferCache(disk, 0, BLOCK, nblocks, capacity=1 << 20)
        PyFS.format(cache, clock, inode_count=max(256, len(files) * 2 + 64))
        fs = PyFS(cache, clock)
        try:
            for d in SYSTEM_TOP + tuple(MOUNTPOINTS):
                _ensure_dirs(fs, d.split("/") + ["x"])
            for dest in sorted(files):
                install_file(fs, dest, files[dest])
            fs.unmount()
            break
        except KError:
            nblocks = nblocks * 9 // 8
    tree, root = build_tree(lambda i: disk.read(i * 8, 8), nblocks)
    return bytes(disk.buf) + tree, root


# ------------------------------------------------------------------ manifiesto
def make_manifest(version, channel, kernel, system, sys_root, bootloader, changelog,
                  released, expires="2099-01-01T00:00:00Z", key_id="pyos-release-dev",
                  rollback=None, change="U", min_from=None, boot_abi=bootfmt.BOOT_ABI,
                  set_=("kernel", "system"), components=("kernel", "system", "bootloader")):
    rb = dict({"kernel": 1, "system": 1, "bootloader": 1}, **(rollback or {}))
    from ..kernel.crypto.manifest import kinds_text, parse_kinds
    ch = change if isinstance(change, dict) else dict((c, change) for c in components)
    for c in components:                    # p. ej. "P+S": un componente con las dos cosas
        ch[c] = "none" if ch[c] == "none" else kinds_text(parse_kinds(ch[c]))
    union = [k for c in components for k in (() if ch[c] == "none" else ch[c].split("+"))]
    lines = ["UCMANIFEST 1", "version: " + version, "channel: " + channel,
             "type: " + kinds_text(union),          # 3.0: todos los tipos, no solo el mayor
             "released: " + released, "expires: " + expires,
             "min_from: " + (min_from or version), "key_id: " + key_id,
             "set: " + " ".join(set_), "boot_abi: %d" % boot_abi]
    blobs = {"kernel": kernel, "system": system, "bootloader": bootloader}
    for c in components:
        data = blobs[c]
        attrs = "change=%s rollback=%d size=%d sha256=%s" % (
            ch[c], rb[c], len(data), hashlib.sha256(data).hexdigest())
        if c == "system":
            attrs += " verity=" + sys_root.hex()
        if len(data) > ASSET_PART:                          # UC-45: partes de 4 MiB
            attrs += " parts=%d" % ((len(data) + ASSET_PART - 1) // ASSET_PART)
        ext = {"kernel": "bin", "system": "img", "bootloader": "zip"}[c]
        lines.append("component: %s %s %s asset=pyos-%s-v%s.%s" % (c, version, attrs, c, version, ext))
    lines.append("changelog: sha256=%s asset=CHANGELOG-v%s.md" % (
        hashlib.sha256(changelog).hexdigest(), version))
    lines.append("end")
    return ("\n".join(lines) + "\n").encode("ascii")


def utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class Release(object):
    """Los assets de una versión (lo que publica release.py y lo que instala mkimage)."""

    def __init__(self, keys, version=None, channel="stable", released=None, rollback=None,
                 change="U", kernel=None, system=None, bootloader=None, expires=None,
                 boot_abi=bootfmt.BOOT_ABI, min_from=None, components=None, key=None):
        self.keys = keys
        self.version = version or base_version()
        self.channel = channel
        self.kernel = kernel if kernel is not None else build_kernel_image(keys)
        if system is None:
            system, root = build_system_volume(system_files(keys))
        else:
            nb, _ = bootfmt.split_system(len(system))
            _, root = build_tree(lambda i: system[i * BLOCK:(i + 1) * BLOCK], nb)
        self.system, self.sys_root = system, root
        self.bootloader = bootloader if bootloader is not None else build_bootloader_zip(keys)
        self.changelog = CHANGELOG.read_bytes() if CHANGELOG.exists() else b"PyOS\n"
        self.released = released or utc_now()
        self.manifest = make_manifest(self.version, channel, self.kernel, self.system,
                                      self.sys_root, self.bootloader, self.changelog,
                                      self.released, expires or "2099-01-01T00:00:00Z",
                                      (key or keys.release)[0], rollback, change,
                                      min_from=min_from, boot_abi=boot_abi,
                                      components=components or ("kernel", "system", "bootloader"))
        self.sig = keys.sign(self.manifest, key)


# ------------------------------------------------------------------ ESP
def esp_dir(image_path):
    return str(image_path) + ".esp"


def write_esp(esp, bootloader, copies=("A", "B")):
    """Las dos copias del bootloader y las dos del fichero de estado (A vigente)."""
    from ..boot import stage1
    for sub in ("boot/A", "boot/B", "state"):
        os.makedirs(os.path.join(esp, sub), exist_ok=True)
    sha = hashlib.sha256(bootloader).hexdigest()
    for c in copies:
        with open(os.path.join(esp, "boot", c, "bootloader.zip"), "wb") as f:
            f.write(bootloader)
    st = {"seq": 1, "current": "A", "trial": None, "tries": 0,
          "sha": {"A": sha if "A" in copies else None, "B": sha if "B" in copies else None}}
    for i, seq in ((0, 2), (1, 1)):
        with open(os.path.join(esp, "state", "boot.%d" % i), "wb") as f:
            f.write(stage1._state_text(dict(st, seq=seq)))


# ------------------------------------------------------------------ disco
def layout(size_mb, sys_slot_mb=SYS_SLOT_MB):
    sys_sectors = sys_slot_mb * 2048
    data_sectors = max(4, size_mb) * 2048
    data_lba = bootfmt.SYS_LBA + 2 * sys_sectors
    return sys_sectors, data_lba, data_sectors, data_lba + data_sectors


def install_set(disk, rec, i, rel):
    """Escribe un conjunto completo (cabecera, kernel, sistema) y lo describe en `rec`."""
    if len(rel.kernel) > bootfmt.kernel_max(i):
        raise RuntimeError("el kernel no cabe en su ranura")
    if len(rel.system) // 512 > rec.sys_sectors:
        raise RuntimeError("el sistema (%d bytes) no cabe en su ranura de %d MiB"
                           % (len(rel.system), rec.sys_sectors // 2048))
    disk.write(bootfmt.SET_LBAS[i], bootfmt.pack_set_header(rel.manifest, rel.sig))
    k = rel.kernel
    disk.write(bootfmt.kernel_lba(i), k.ljust(((len(k) + 511) // 512) * 512, b"\0"))
    disk.write(bootfmt.sys_lba(rec, i), rel.system)
    s = rec.sets[i]
    s.state, s.tries, s.channel, s.version = bootfmt.STATE_GOOD, 0, rel.channel, rel.version
    s.kernel_size, s.sys_lba, s.released = len(k), bootfmt.sys_lba(rec, i), rel.released


# 3.0 (D19): las imágenes nuevas arrancan sin cuentas y piden crear la de administrador. Para
# las pruebas automáticas, TEST_ACCOUNT = (nombre, contraseña) crea esa cuenta de administrador
# (casa /root, uid 1000) y la deja como entrada automática. Nunca en las imágenes de una versión
# (mkuefi --release se niega).
TEST_ACCOUNT = None
TEST_ITERATIONS = 1000                  # el mínimo del kernel: las pruebas no esperan a PBKDF2


def password_hash(pw, iterations=TEST_ITERATIONS, salt=None):
    """El mismo formato que /lib/auth.py (pbkdf2-sha256$iteraciones$sal$clave)."""
    salt = salt if salt is not None else os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, iterations)
    return "pbkdf2-sha256$%d$%s$%s" % (iterations, salt.hex(), dk.hex())


def _seed_account(fs, account):
    name, pw = account
    users = "PYOSUSERS 1\n%s:1000:admin:%s:/root\n" % (name, password_hash(pw))
    for dest, data in (("/etc/pyos/users", users), ("/etc/pyos/autologin", name + "\n")):
        install_file(fs, dest, data.encode("utf-8"))
        fs.set_owner(dest.strip("/").split("/"), 0, 0o600)
    fs.set_owner(["root"], 1000, 0o700)


def _format_data(disk, data_lba, data_sectors, keep=False, account=None):
    nblocks = data_sectors * 512 // BLOCK
    cache = BufferCache(disk, data_lba, BLOCK, nblocks)
    if not keep:
        PyFS.format(cache, time.time)
    fs = PyFS(cache, time.time)
    for d in DATA_SKELETON:
        _ensure_dirs(fs, d.split("/") + ["x"])
    n = 0
    for path in sorted(USERLAND_DIR.rglob("*")):
        if path.is_dir() or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(USERLAND_DIR).as_posix()
        if rel.split("/", 1)[0] in SYSTEM_TOP:
            continue
        dest = "/" + rel
        if keep and dest.startswith(CONFIG_PREFIXES) and _exists(fs, dest):
            continue
        install_file(fs, dest, path.read_bytes())
        n += 1
    if not keep:
        fs.set_owner(["tmp"], 0, 0o1777)
    account = TEST_ACCOUNT if account is None else account     # False: sin cuenta (primer arranque)
    if account and not keep:
        _seed_account(fs, account)
    fs.unmount()
    st = fs.statfs()
    return n, st


def _write_boot_area(disk, rec, keys, rel, cmdline):
    bootfmt.write_keystore(disk, keys.chain)
    install_set(disk, rec, 0, rel)
    for c in ("kernel", "system", "bootloader"):
        rec.rollback[c] = 1
    rec.last_released = rel.released
    rec.active = 0
    bootfmt.write_record(disk, rec)
    disk.flush()


def build(image_path: str, size_mb: int = 32, cmdline: str = DEFAULT_CMDLINE, keys=None,
          sys_slot_mb=SYS_SLOT_MB, release=None, account=None) -> dict:
    """Crea una imagen nueva. `size_mb`: tamaño del volumen de DATOS (la imagen total suma la
    zona de arranque, 4 MiB, y dos ranuras de sistema de `sys_slot_mb`)."""
    keys = keys or BuildKeys.ephemeral()
    rel = release or Release(keys)
    sys_sectors, data_lba, data_sectors, total = layout(size_mb, sys_slot_mb)
    with open(image_path, "wb") as f:
        f.truncate(total * 512)
    disk = DiskController(image_path)
    try:
        rec = bootfmt.BootRecordV2(cmdline, sys_sectors, data_lba, data_sectors)
        _write_boot_area(disk, rec, keys, rel, cmdline)
        nfiles, st = _format_data(disk, data_lba, data_sectors, account=account)
    finally:
        disk.close()
    write_esp(esp_dir(image_path), rel.bootloader)
    return {"image": image_path, "kernel_bytes": len(rel.kernel), "system_bytes": len(rel.system),
            "files": nfiles, "free_blocks": st["free_blocks"], "blocks": st["blocks"],
            "version": rel.version, "keys": keys.build}


def update(image_path, cmdline=None, userland=True, keys=None):
    """Desarrollo: reinstala la zona de arranque (claves nuevas, conjunto A) y el sistema,
    conservando el volumen de datos. No es una actualización de UC (esa va firmada, ver
    `uc importar`)."""
    disk = DiskController(image_path)
    try:
        old, _ = bootfmt.read_record(disk)
        if old is None:
            raise RuntimeError("no es una imagen de PyOS 2.0")
        keys = keys or BuildKeys.ephemeral()
        rel = Release(keys)
        rec = bootfmt.BootRecordV2(cmdline or old.cmdline, old.sys_sectors, old.data_lba,
                                   old.data_sectors)
        rec.seq = old.seq
        _write_boot_area(disk, rec, keys, rel, rec.cmdline)
        nfiles = _format_data(disk, old.data_lba, old.data_sectors, keep=True)[0] if userland else 0
    finally:
        disk.close()
    write_esp(esp_dir(image_path), rel.bootloader)
    return {"image": image_path, "kernel_bytes": len(rel.kernel), "files": nfiles}


def _mount(disk, password=None, partial=False):
    """Caché del volumen de DATOS de una imagen v2 (herramientas y pruebas). 3.0: si los datos
    están cifrados, hace falta la contraseña de una cuenta (o la clave de recuperación); sin ella
    no se toca nada (escribir en claro encima los estropearía)."""
    rec, _ = bootfmt.read_record(disk)
    if rec is None:
        raise RuntimeError("no es una imagen de PyOS 2.0")
    nblocks = rec.data_sectors * 512 // BLOCK
    path = getattr(disk, "path", None)
    h = None
    if path is not None and os.path.isdir(esp_dir(path)):
        from ..kernel.crypto import volcrypt
        from ..boot.stage1 import EspDir
        esp = EspDir(esp_dir(path))
        h, which = volcrypt.load_header(esp)
    if h is None:
        return BufferCache(disk, rec.data_lba, BLOCK, nblocks)
    if password is None:
        raise RuntimeError("los datos de esta imagen están cifrados: hace falta una contraseña")
    norm = volcrypt.recovery_normalize(password)
    for slot in h["slots"]:
        secret = (volcrypt.recovery_secret(norm) if slot["who"] == volcrypt.RECOVERY
                  else password.encode("utf-8"))
        if slot["who"] == volcrypt.RECOVERY and norm is None:
            continue
        vk = volcrypt.unwrap(slot, secret)
        if vk is not None:
            if not volcrypt.mac_ok(h, volcrypt.mac_key(vk)):
                raise RuntimeError("la cabecera de cifrado de esta imagen está alterada")
            if h["state"] != "cifrado" and not partial:
                raise RuntimeError("los datos se están cifrando (%d de %d bloques): arranca la "
                                   "imagen para que termine" % (h["mark"], h["nblocks"]))
            cd = volcrypt.CryptDisk(disk, rec.data_lba, nblocks)
            cd.enable(vk, h["mark"])
            return BufferCache(cd, 0, BLOCK, nblocks)
    raise RuntimeError("esa contraseña no abre los datos de esta imagen")


def fsck(image_path: str) -> dict:
    """Comprueba y repara el volumen de datos de una imagen (con el sistema apagado)."""
    disk = DiskController(image_path)
    try:
        fs = PyFS(_mount(disk), time.time)
        report = fs.fsck(repair=True)
        fs.unmount()
    finally:
        disk.close()
    return report


def install_to_device(dev_path: str, fs_mb: int = 256, cmdline: str = DEFAULT_CMDLINE) -> dict:
    raise RuntimeError("PyOS 2.0 se instala con mkuefi (disco UEFI) o mkimage.build (imagen)")


if __name__ == "__main__":  # pragma: no cover
    print(build(os.environ.get("PYOS_IMAGE", "pyos.img")))
