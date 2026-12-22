# /sbin/pkg — gestor de paquetes de PyOS (repositorio local, sin red).
#   pkg list | avail | info P | files P | install P|fichero.pkg | remove P | verify P
#   pkg rollback P      (2.0) vuelve a la versión anterior de P (o lo reinstala si se quitó)
# Repositorio: /var/pkg/repo/*.pkg (formato PYOSPKG 1). Base de datos: /var/pkg/db/<P>.
#
# PyOS 4.0 (PyPackage):
#   pkg claves | clave añadir <id> <pubkey hex> [editor] | clave revocar <id>
#       anillo de claves de TERCEROS (/etc/pyos/pkgkeys), separado del del sistema: el kernel
#       verifica con él los PYOSPKG 3 (pkg_verify3) y nunca lo usa para UC. Nada se añade solo.
#   PYOSPKG 3: emisor, conflicts y caps declaradas. Las capacidades declaradas se convierten en
#       el techo de cada programa del paquete (/etc/pyos/apps.policy, lo aplica el kernel): un
#       programa de terceros no puede tener más de lo que declaró, aunque se eleve.
#   pkg historial                     /var/pkg/history
#   pkg repos | actualizar            repositorios remotos de /etc/pyos/repos
#       («<nombre> <url>», file:///ruta o https://...): INDEX con «<paquete> <versión>
#       <fichero.pkg> <sha256>»; el paquete se comprueba con el sha256 del índice Y con su firma.
#
# PyOS 2.0 (pkg2): instalar, quitar y volver atrás son TRANSACCIONES. Primero se prepara todo
# en /var/pkg/tx/stage; después se escribe el diario /var/pkg/tx/journal, terminado en "end"
# (ese es el punto de no retorno); después se aplica y se borra el diario. Si algo se corta,
# la siguiente orden pkg recupera: con el diario completo vuelve a aplicarlo (es idempotente);
# sin él, descarta lo preparado (aún no se había tocado nada). La versión anterior de cada
# paquete se guarda en /var/pkg/prev/<P> para `pkg rollback`.
#
# PyOS 2.0 (volumen de sistema, D2): /bin, /sbin, /lib y /usr/share son de solo lectura. Los
# ficheros que un paquete declara ahí se instalan en /usr/local/... (el sistema los encuentra
# por la ruta de respaldo). Los paquetes del sistema (look, arcade) están registrados en
# /lib/pkg/db y se actualizan con UC, no con pkg.
REPO = "/var/pkg/repo"
SYS_REPO = "/lib/pkg/repo"
DB = "/var/pkg/db"
SYS_DB = "/lib/pkg/db"
LOCAL = "/usr/local"
SYSTEM_PREFIXES = ("/bin/", "/sbin/", "/lib/", "/usr/share/")
TX = "/var/pkg/tx"
STAGE = TX + "/stage"
JOURNAL = TX + "/journal"
PREV = "/var/pkg/prev"
PROTECTED = ("/sbin/init.py", "/sbin/pkg.py", "/lib/libpy.py", "/bin/sh.py")
SYS_PKG_VERIFY3 = 132
PKGKEYS = "/etc/pyos/pkgkeys"
APP_POLICY = "/etc/pyos/apps.policy"
HISTORY = "/var/pkg/history"
REPOS = "/etc/pyos/repos"
REMOTE = "/var/pkg/remote"
CACHE = "/var/pkg/cache"
# zonas que ningún paquete puede tocar: la base de datos y el repositorio de pkg (falsificar
# un registro permitiría reclamar o borrar ficheros ajenos) y el arranque
FORBIDDEN_DIRS = ("/var/pkg/", "/boot/", "/proc/", "/dev/")
# 4.0.0 (auditoría, B6): un paquete de TERCEROS (PYOSPKG 3) solo trae programas y datos. Fuera
# de estas carpetas podría dejar configuración de root que el sistema cree (/etc/svc/*.svc con
# el uid de netd, /etc/pyos/repos, /etc/pyos/quotas...) y saltarse el techo de lo que declaró.
PKG3_PREFIXES = SYSTEM_PREFIXES + ("/usr/local/", "/opt/")
NAME_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789-_."


def valid_name(name):
    """El nombre se usa como ruta (/var/pkg/db/<nombre>): solo minúsculas, cifras y - _ ."""
    return 0 < len(name) <= 64 and name[0] != "." and all(c in NAME_CHARS for c in name)


class BadPackage(Exception):
    pass


SYS_PKG_VERIFY, SYS_HASH_OPEN = 110, 90


def _sha256(data):
    h = _check(syscall(SYS_HASH_OPEN, "sha256"))
    try:
        write(h, data)
        return read(h, 64).decode()
    finally:
        close(h)


def parse_pkg2(data):
    """PYOSPKG 2 (pkg2 firmado, SPEC_UC §8.2): 'manifest <n>', 'sig <n>' y los ficheros. El
    kernel verifica la firma del manifiesto UCPKG 1 con el almacén de claves; aquí se comprueba
    que cada fichero coincide con su hash y que no sobra ni falta ninguno."""
    pos = len(b"PYOSPKG 2\n")
    blobs = []
    for want in ("manifest", "sig"):
        nl = data.find(b"\n", pos)
        head = data[pos:nl].decode("ascii", "replace").split(" ") if nl >= 0 else []
        if len(head) != 2 or head[0] != want or not head[1].isdigit():
            raise BadPackage(tr("se esperaba '%s <tamaño>'") % want)
        size = int(head[1])
        pos = nl + 1
        if pos + size > len(data):
            raise BadPackage(tr("paquete truncado"))
        blobs.append(data[pos:pos + size])
        pos += size
    ok, m = _check(syscall(SYS_PKG_VERIFY, blobs[0], blobs[1]))
    if not ok:
        raise BadPackage("firma: " + m)
    meta, files = parse_files(data, pos, {"name": m["name"], "version": m["version"],
                                         "depends": " ".join(m["depends"]), "signed": m["key_id"]})
    want = dict((p, (sha, size)) for p, sha, size in m["files"])
    if sorted(want) != sorted(p for p, b in files):
        raise BadPackage(tr("los ficheros no son los del manifiesto firmado"))
    for path, blob in files:
        if len(blob) != want[path][1] or _sha256(blob) != want[path][0]:
            raise BadPackage(tr("%s no coincide con su hash firmado") % path)
    return meta, files


def parse_pkg3(data):
    """PYOSPKG 3 (4.0): como el 2, pero verificado con el anillo de claves de terceros."""
    pos = len(b"PYOSPKG 3\n")
    blobs = []
    for want in ("manifest", "sig"):
        nl = data.find(b"\n", pos)
        head = data[pos:nl].decode("ascii", "replace").split(" ") if nl >= 0 else []
        if len(head) != 2 or head[0] != want or not head[1].isdigit():
            raise BadPackage(tr("se esperaba '%s <tamaño>'") % want)
        size = int(head[1])
        pos = nl + 1
        if pos + size > len(data):
            raise BadPackage(tr("paquete truncado"))
        blobs.append(data[pos:pos + size])
        pos += size
    ok, m = _check(syscall(SYS_PKG_VERIFY3, blobs[0], blobs[1]))
    if not ok:
        raise BadPackage("firma: " + m)
    meta, files = parse_files(data, pos, {"name": m["name"], "version": m["version"],
                                         "depends": " ".join(m["depends"]), "signed": m["key_id"],
                                         "issuer": m["issuer"], "publisher": m["publisher"],
                                         "conflicts": " ".join(m["conflicts"]), "caps": " ".join(m["caps"]),
                                         "format": "3"})
    want = dict((p, (sha, size)) for p, sha, size in m["files"])
    if sorted(want) != sorted(p for p, b in files):
        raise BadPackage(tr("los ficheros no son los del manifiesto firmado"))
    for path, blob in files:
        if len(blob) != want[path][1] or _sha256(blob) != want[path][0]:
            raise BadPackage(tr("%s no coincide con su hash firmado") % path)
    return meta, files


def parse_pkg(data):
    """bytes -> (meta, [(ruta, datos)]). Valida cabecera, tamaños y rutas."""
    if data.startswith(b"PYOSPKG 3\n"):
        return parse_pkg3(data)
    if data.startswith(b"PYOSPKG 2\n"):
        return parse_pkg2(data)
    if not data.startswith(b"PYOSPKG 1\n"):
        raise BadPackage(tr("cabecera PYOSPKG 1, 2 o 3 no encontrada"))
    return parse_files(data, len(b"PYOSPKG 1\n"), {})


def parse_files(data, pos, meta):
    meta = dict(meta)
    signed = "signed" in meta
    files = []
    while True:
        nl = data.find(b"\n", pos)
        if nl < 0:
            raise BadPackage(tr("paquete truncado"))
        try:
            line = data[pos:nl].decode()
        except UnicodeDecodeError:                      # 2.0.1: BadPackage, no un fallo de pkg
            raise BadPackage(tr("cabecera con UTF-8 no válido"))
        pos = nl + 1
        if line == "end":
            break
        if line.startswith("file "):
            parts = line.split(" ")
            if len(parts) != 3:
                raise BadPackage(tr("entrada de fichero inválida: ") + line)
            path = parts[1]
            if not parts[2] or len(parts[2]) > 12 or any(c not in "0123456789" for c in parts[2]):
                raise BadPackage(tr("tamaño no válido en ") + path[:64])   # también negativos
            size = int(parts[2])
            if not path.startswith("/") or ".." in path.split("/") or "" in path.split("/")[1:] \
                    or path in PROTECTED or path.startswith(FORBIDDEN_DIRS) or len(path) > 255:
                raise BadPackage(tr("ruta no permitida: ") + path)
            if meta.get("format") == "3" and not path.startswith(PKG3_PREFIXES):
                raise BadPackage(tr("ruta no permitida: ") + path)
            if pos + size + 1 > len(data) or data[pos + size:pos + size + 1] != b"\n":
                raise BadPackage(tr("tamaño incorrecto en ") + path)
            files.append((path, data[pos:pos + size]))
            pos += size + 1
        elif ":" in line and (not signed or line.startswith("description:")):
            # en PYOSPKG 2 solo la descripción va fuera del manifiesto firmado (es solo texto)
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
        else:
            raise BadPackage(tr("línea inesperada: ") + line)
    for key in ("name", "version"):
        if not meta.get(key):
            raise BadPackage(tr("falta el campo ") + key)
    if not valid_name(meta["name"]):
        raise BadPackage(tr("nombre de paquete no válido: ") + meta["name"][:64])
    for dep in meta.get("depends", "").replace(",", " ").split():
        if not valid_name(dep):
            raise BadPackage(tr("dependencia no válida: ") + dep[:64])
    return meta, files


def local_path(path):
    """Dónde se instala de verdad un fichero que el paquete declara en `path`.
    5.0.0: /usr/share/x va a /usr/local/share/x, que es donde lo busca la ruta de respaldo del
    kernel (fs/volumes.py); antes iba a /usr/local/usr/share/x y nadie lo encontraba (un .game o
    una app de LOOK de un paquete opcional no aparecían). Lo ya instalado se quita igual: pkg
    borra las rutas que guardó al instalar."""
    if path.startswith("/usr/share/"):
        return LOCAL + path[len("/usr"):]
    return LOCAL + path if path.startswith(SYSTEM_PREFIXES) else path


def repo_index():
    idx = {}
    for repo in (SYS_REPO, REPO):
        try:
            entries = listdir(repo)
        except OSError:
            continue
        for n, t in entries:
            if n.endswith(".pkg"):
                try:
                    meta, files = parse_pkg(read_file(repo + "/" + n))
                except (BadPackage, OSError, ValueError) as e:
                    eprint(tr("pkg: %s dañado en el repositorio: %s") % (n, e))
                    continue
                idx[meta["name"]] = (repo + "/" + n, meta)
    return idx


def installed():
    db = {}
    for d in (SYS_DB, DB):
        try:
            entries = listdir(d)
        except OSError:
            continue
        for n, t in entries:
            if n in db:
                continue
            db[n] = read_record(d + "/" + n)
    return db


def is_system(db, name):
    return name in db and db[name][0].get("system") == "yes"


def read_record(path):
    meta, files = {}, []
    for l in read_file(path).decode().splitlines():
        if l.startswith("/"):
            files.append(l)
        elif ":" in l:
            k, v = l.split(":", 1)
            meta[k.strip()] = v.strip()
    return (meta, files)


def ensure_dirs(path):
    parts = [p for p in path.split("/") if p][:-1]
    cur = ""
    for p in parts:
        cur += "/" + p
        if not exists(cur):
            mkdir(cur)


def owners(db):
    o = {}
    for name in db:
        for f in db[name][1]:
            o[f] = name
    return o


def install(target, db, idx, stack=None):
    stack = stack or []
    if target.endswith(".pkg") and "/" in target:
        data = read_file(target)
    elif target in idx and idx[target][0] is None:          # 4.0: de un repositorio remoto
        print(tr("pkg: descargando %s %s de %s") % (target, idx[target][1]["version"], idx[target][2][0]))
        data = read_file(download(target, idx[target][2]))
    elif target in idx:
        data = read_file(idx[target][0])
    else:
        print(tr("pkg: '%s' no está en el repositorio (pkg avail)") % target)
        return 1
    meta, files = parse_pkg(data)
    name = meta["name"]
    if is_system(db, name):
        print(tr("pkg: %s es parte del sistema; se actualiza con UC (uc estado)") % name)
        return 1
    for path, blob in files:
        if path.startswith(SYSTEM_PREFIXES) and exists(path) and not exists(local_path(path)):
            print(tr("pkg: conflicto: %s ya existe y no pertenece a ningún paquete (es del sistema)") % path)
            return 1
    declared = [(p, local_path(p)) for p, b in files]
    files = [(local_path(p), b) for p, b in files]
    for c in meta.get("conflicts", "").split():
        if c in db:
            print(tr("pkg: %s choca con %s, que está instalado") % (name, c))
            return 1
    for other in db:
        if name in db[other][0].get("conflicts", "").split():
            print(tr("pkg: %s choca con %s (instalado)") % (name, other))
            return 1
    if name in db and db[name][0].get("version") == meta["version"]:
        print(tr("pkg: %s %s ya está instalado") % (name, meta["version"]))
        return 0
    for dep in [d for d in meta.get("depends", "").replace(",", " ").split() if d]:
        if dep in stack:
            print(tr("pkg: dependencia circular: %s") % " -> ".join(stack + [dep]))
            return 1
        if dep not in db:
            if dep not in idx:
                print(tr("pkg: dependencia imposible: %s necesita %s, que no está en ningún repositorio") % (name, dep))
                return 1
            print(tr("pkg: instalando dependencia %s") % dep)
            if install(dep, db, idx, stack + [name]) != 0:
                return 1
    own = owners(db)
    for path, blob in files:
        if path in own and own[path] != name:
            print(tr("pkg: conflicto: %s pertenece a %s") % (path, own[path]))
            return 1
        if path not in own and exists(path):
            # como dpkg: un paquete no sobrescribe ficheros del sistema base ni del usuario
            print(tr("pkg: conflicto: %s ya existe y no pertenece a ningún paquete") % path)
            return 1
    rec = "".join("%s: %s\n" % (k, meta.get(k, "")) for k in ("name", "version", "description", "depends",
                                                              "conflicts", "caps", "signed", "format"))
    rec += "".join(p + "\n" for p, b in files)
    new = set(p for p, b in files)
    tx_begin()
    if name in db:
        save_prev(name, db)
    plan = []
    for i, (path, blob) in enumerate(files):
        src = "%s/f%d" % (STAGE, i)
        write_file(src, blob)
        plan.append(tr("write: %s %s") % (src, path))
    if name in db:                                  # actualización: quita lo que ya no trae
        plan += ["delete: " + f for f in db[name][1] if f not in new]
    write_file(STAGE + "/record", rec)
    plan.append("db: %s %s" % (STAGE + "/record", name))
    tx_commit(plan)
    db[name] = (meta, [p for p, b in files])
    if meta.get("format") == "3":
        set_ceiling(name, declared, meta.get("caps", "").split())
    history("instalar", name, meta["version"], meta.get("signed") or "-")
    print(tr("pkg: instalado %s %s (%d ficheros, %s)") % (
        name, meta["version"], len(files),
        tr("firma verificada: ") + meta["signed"] if meta.get("signed") else tr("sin firma: paquete local")))
    return 0


# ------------------------------------------------------------------ transacciones (pkg2)
def rmtree(path):
    try:
        entries = listdir(path)
    except OSError:
        return
    for n, t in entries:
        if t == "dir":
            rmtree(path + "/" + n)
        else:
            unlink(path + "/" + n)
    rmdir(path)


def tx_begin():
    rmtree(STAGE)
    ensure_dirs(STAGE + "/x")                       # crea STAGE (y lo que falte por encima)


def tx_commit(plan):
    """Escribe el diario completo (punto de no retorno) y lo aplica."""
    write_file(JOURNAL + ".tmp", "PKGTX 1\n" + "".join(l + "\n" for l in plan) + "end\n")
    sync()
    rename(JOURNAL + ".tmp", JOURNAL)
    sync()
    tx_apply()


def tx_apply():
    lines = read_file(JOURNAL).decode().splitlines()
    for line in lines[1:-1]:
        op, _, arg = line.partition(": ")
        if op == "write":
            src, dest = arg.split(" ", 1)
            ensure_dirs(dest)
            write_file(dest, read_file(src))
        elif op == "delete":
            if exists(arg):
                unlink(arg)
        elif op == "db":
            src, name = arg.split(" ", 1)
            write_file(DB + "/" + name, read_file(src))
        elif op == "dbdel":
            if exists(DB + "/" + arg):
                unlink(DB + "/" + arg)
        elif op == "dropprev":
            rmtree(PREV + "/" + arg)
    sync()
    unlink(JOURNAL)
    rmtree(STAGE)
    sync()


def tx_recover():
    """Al empezar cualquier orden pkg: termina o descarta una transacción cortada."""
    if exists(JOURNAL + ".tmp"):
        unlink(JOURNAL + ".tmp")
    if exists(JOURNAL):
        lines = read_file(JOURNAL).decode().splitlines()
        if lines and lines[0] == "PKGTX 1" and lines[-1] == "end":
            print(tr("pkg: completando una operación que quedó a medias"))
            tx_apply()
            return
        unlink(JOURNAL)
    rmtree(STAGE)


def save_prev(name, db):
    """Copia la versión instalada de `name` (ficheros y registro) en /var/pkg/prev/<name>.
    "complete" se escribe al final: una copia a medias no sirve para volver atrás."""
    d = PREV + "/" + name
    rmtree(d)
    ensure_dirs(d + "/x")
    index = []
    for i, f in enumerate(db[name][1]):
        try:
            write_file("%s/f%d" % (d, i), read_file(f))
            index.append("%d %s" % (i, f))
        except OSError:
            pass                                    # fichero ya borrado a mano
    write_file(d + "/files", "".join(x + "\n" for x in index))
    write_file(d + "/record", read_file(DB + "/" + name))
    write_file(d + "/complete", "1\n")


def rollback(name, db):
    if is_system(db, name):
        print(tr("pkg: %s es parte del sistema; para volver atrás: uc volver") % name)
        return 1
    d = PREV + "/" + name
    if not exists(d + "/complete"):
        print(tr("pkg: no hay una versión anterior de %s") % name)
        return 1
    files = []
    for line in read_file(d + "/files").decode().splitlines():
        i, path = line.split(" ", 1)
        files.append(("%s/f%s" % (d, i), path))
    old = set(p for s_, p in files)
    rec = read_file(d + "/record").decode()
    version = [l.split(":", 1)[1].strip() for l in rec.splitlines() if l.startswith("version:")]
    tx_begin()
    plan = [tr("write: %s %s") % (src, path) for src, path in files]
    if name in db:
        plan += ["delete: " + f for f in db[name][1] if f not in old]
    plan.append("db: %s %s" % (d + "/record", name))
    plan.append("dropprev: " + name)
    tx_commit(plan)
    print(tr("pkg: %s vuelve a la versión %s") % (name, version[0] if version else "?"))
    return 0


# ------------------------------------------------------------------ 4.0: techo, historial, claves
def _policy_lines(drop):
    try:
        lines = read_file(APP_POLICY).decode().splitlines()
    except OSError:
        lines = ["# Políticas por aplicación (techo de capacidades). Las líneas «# pkg:» las mantiene pkg."]
    return [l for l in lines if not l.rstrip().endswith("# pkg:" + drop)]


def set_ceiling(name, declared, caps):
    """Cada programa (.py) del paquete queda con el techo de lo que declaró."""
    lines = _policy_lines(name)
    spec = ",".join(caps) or "-"
    for path, local in declared:
        if path.endswith(".py"):
            for p in sorted(set([path, local])):
                lines.append("%s max=%s # pkg:%s" % (p, spec, name))
    write_file(APP_POLICY, "\n".join(lines) + "\n")


def drop_ceiling(name):
    try:
        read_file(APP_POLICY)
    except OSError:
        return
    write_file(APP_POLICY, "\n".join(_policy_lines(name)) + "\n")


def history(op, name, version, key):
    try:
        write_file(HISTORY, "%d %s %s %s %s uid=%d\n" % (int(time()), op, name, version, key, syscall(114)),
                   append=True)
    except OSError as e:
        eprint(tr("pkg: no se pudo anotar el historial: %s") % e)


def keys_text():
    try:
        return read_file(PKGKEYS).decode()
    except OSError:
        return "# Anillo de claves de TERCEROS de PyOS (pkg clave añadir/revocar). No vale para UC.\n"


def keys_cmd(argv):
    text = keys_text()
    if len(argv) == 2:                                   # pkg claves
        rev = [l.split()[1] for l in text.splitlines() if l.startswith("revoke ")]
        n = 0
        for l in text.splitlines():
            w = l.split()
            if len(w) >= 3 and w[0] == "key":
                n += 1
                print("%-24s %s  %s%s" % (w[1], w[2][:16] + "...", " ".join(w[3:]),
                                          tr("  [REVOCADA]") if w[1] in rev else ""))
        if not n:
            print(tr("(ninguna clave de terceros: solo se instalan paquetes del sistema y locales sin firma)"))
        return 0
    if len(argv) >= 5 and argv[2] in ("añadir", "anadir"):
        kid, pub = argv[3], argv[4].lower()
        if len(pub) != 64 or any(c not in "0123456789abcdef" for c in pub) or not valid_name(kid):
            print(tr("pkg: clave no válida (id: minúsculas y cifras; pubkey: 64 cifras hex)"))
            return 2
        if ("revoke %s" % kid) in text.splitlines():
            print(tr("pkg: %s está revocada; quita antes la línea «revoke %s» de %s si de verdad quieres") % (kid, kid, PKGKEYS))
            return 1
        lines = [l for l in text.splitlines() if not (l.startswith("key ") and l.split()[1:2] == [kid])]
        lines.append("key %s %s %s" % (kid, pub, " ".join(argv[5:]) or kid))
        write_file(PKGKEYS, "\n".join(lines) + "\n")
        history("clave-añadir", kid, pub[:16], "-")
        print(tr("pkg: clave de terceros %s añadida (solo para paquetes; nunca para UC)") % kid)
        return 0
    if len(argv) == 4 and argv[2] == "revocar":
        lines = text.splitlines() + ["revoke %s" % argv[3]]
        write_file(PKGKEYS, "\n".join(lines) + "\n")
        history("clave-revocar", argv[3], "-", "-")
        print(tr("pkg: clave %s revocada: sus paquetes ya no se pueden instalar ni verificar") % argv[3])
        return 0
    print(tr("uso: pkg claves | pkg clave añadir <id> <pubkey hex> [editor] | pkg clave revocar <id>"))
    return 2


# ------------------------------------------------------------------ 4.0: repositorios remotos
def repos():
    out = []
    try:
        for l in read_file(REPOS).decode().splitlines():
            w = l.split("#", 1)[0].split()
            if len(w) == 2 and valid_name(w[0]) and (w[1].startswith("https://") or w[1].startswith("file:///")):
                out.append((w[0], w[1].rstrip("/")))
    except OSError:
        pass
    return out


def fetch(url, limit=8 * 1024 * 1024):
    if url.startswith("file://"):
        return read_file(url[len("file://"):])
    include("/lib/https.py")
    st, body = https_get(url)
    if st != 200:
        raise OSError(5, tr("HTTP %s en %s") % (st, url))
    if len(body) > limit:
        raise OSError(27, tr("demasiado grande: %s") % url)
    return body


def update_remote():
    ensure_dirs(REMOTE + "/x")
    n = 0
    for name, url in repos():
        try:
            data = fetch(url + "/INDEX", 1024 * 1024)
            write_file(REMOTE + "/" + name + ".index", data)
            n += 1
            print(tr("pkg: %s: índice actualizado (%d paquetes)") % (name, len([l for l in data.decode().splitlines() if l.strip()])))
        except (OSError, UnicodeDecodeError) as e:
            print(tr("pkg: %s: %s") % (name, e))
    return 0 if n or not repos() else 1


def remote_index():
    """{paquete: (repo, url, versión, fichero, sha256)} de los índices descargados."""
    out = {}
    for name, url in repos():
        try:
            lines = read_file(REMOTE + "/" + name + ".index").decode().splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for l in lines:
            w = l.split()
            if len(w) == 4 and valid_name(w[0]) and len(w[3]) == 64 and "/" not in w[2] and w[2].endswith(".pkg"):
                out.setdefault(w[0], (name, url, w[1], w[2], w[3]))
    return out


def download(name, entry):
    repo, url, version, fname, sha = entry
    data = fetch(url + "/" + fname)
    if _sha256(data) != sha:
        raise BadPackage(tr("%s: no coincide con el sha256 del índice de %s") % (fname, repo))
    ensure_dirs(CACHE + "/x")
    path = CACHE + "/" + fname
    write_file(path, data)
    return path


def remove(name, db):
    if name not in db:
        print(tr("pkg: %s no está instalado") % name)
        return 1
    if is_system(db, name):
        print(tr("pkg: %s es parte del sistema y no se puede quitar") % name)
        return 1
    for other in db:
        deps = db[other][0].get("depends", "").replace(",", " ").split()
        if other != name and name in deps:
            print(tr("pkg: %s lo necesita %s; desinstala ese primero") % (name, other))
            return 1
    save_prev(name, db)
    tx_begin()
    tx_commit(["delete: " + f for f in db[name][1]] + ["dbdel: " + name])
    drop_ceiling(name)
    history("quitar", name, db[name][0].get("version", "?"), "-")
    print(tr("pkg: desinstalado %s (pkg rollback %s lo reinstala)") % (name, name))
    return 0


def verify(name, db, idx):
    if name not in db:
        print(tr("pkg: %s no está instalado") % name)
        return 1
    meta = db[name][0]
    if name not in idx or idx[name][0] is None or idx[name][1]["version"] != meta.get("version"):
        print(tr("pkg: no hay copia de %s %s en el repositorio para comparar") % (name, meta.get("version")))
        return 1
    m, files = parse_pkg(read_file(idx[name][0]))
    bad = 0
    for path, blob in files:
        try:
            ok = read_file(path) == blob
        except OSError:
            ok = False
        if not ok:
            print("  MODIFICADO/AUSENTE " + path)
            bad += 1
    print(tr("pkg: %s: %d ficheros, %d con diferencias") % (name, len(files), bad))
    return 1 if bad else 0


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help", "help"):
        print(tr("uso: pkg list | avail | info P | files P | install P|ruta.pkg | remove P | verify P | rollback P | recuperar"))
        print(tr("     claves | clave añadir <id> <pubkey> [editor] | clave revocar <id> | historial [n] | repos | actualizar"))
        print(tr("     (repositorio local en %s; remotos en %s)") % (REPO, REPOS))
        return 0
    cmd = argv[1]
    arg = argv[2] if len(argv) > 2 else None
    # 3.0: /var/pkg es del sistema. Una operación cortada la termina init al arrancar
    # (pkg recuperar) o cualquier pkg con permisos; uno sin permisos solo avisa.
    if syscall(114) == 0 or "fs.admin" in _check(syscall(99, 0)):
        tx_recover()
    elif exists(JOURNAL) or exists(JOURNAL + ".tmp"):
        print(tr("pkg: hay una operación a medias; se completa al arrancar o con: elevar pkg recuperar"))
    if cmd == "recuperar":
        return 0
    if cmd in ("claves", "clave"):
        return keys_cmd(argv)
    if cmd == "historial":
        try:
            lines = read_file(HISTORY).decode().splitlines()
        except OSError:
            lines = []
        for l in lines[-int(arg or 50):]:
            print(l)
        if not lines:
            print(tr("(historial vacío)"))
        return 0
    if cmd == "repos":
        for name, url in repos() or [(tr("(ninguno)"), REPOS)]:
            print("%-12s %s" % (name, url))
        return 0
    if cmd == "actualizar":
        return update_remote()
    db = installed()
    try:
        if cmd == "list":
            if not db:
                print(tr("(ningún paquete instalado)"))
            for n in sorted(db):
                print("%-12s %-8s %s%s" % (n, db[n][0].get("version", "?"), tr(db[n][0].get("description", "")),
                                           " [sistema]" if is_system(db, n) else ""))
            return 0
        idx = repo_index()
        for n, entry in remote_index().items():
            if n not in idx:
                idx[n] = (None, {"name": n, "version": entry[2], "description": tr("(repositorio %s)") % entry[0]}, entry)
        if cmd == "avail":
            for n in sorted(idx):
                m = idx[n][1]
                print("%-12s %-8s %-3s %s" % (n, m["version"], "[i]" if n in db else "", tr(m.get("description", ""))))
            return 0
        if arg is None:
            print(tr("pkg: falta el paquete"))
            return 2
        if cmd == "info":
            m = idx[arg][1] if arg in idx else (db[arg][0] if arg in db else None)
            if m is None:
                print(tr("pkg: paquete desconocido: ") + arg)
                return 1
            for k, label in (("name", tr("nombre:")), ("version", tr("versión:")),
                             ("description", tr("descripción:")), ("depends", tr("depende de:"))):
                print("%-12s %s" % (label, tr(m.get(k, "")) if k == "description" else m.get(k, "")))
            print("%-12s %s" % (tr("instalado:"), db[arg][0].get("version") if arg in db else tr("no")))
            if is_system(db, arg):
                print("%-12s %s" % (tr("origen:"), tr("sistema (se actualiza con UC)")))
            elif arg in idx:
                print("%-12s %s" % (tr("firma:"), (tr("verificada: %s") % m["signed"]) if m.get("signed")
                                    else tr("sin firma (PYOSPKG 1)")))
            return 0
        if cmd == "files":
            if arg not in db:
                print(tr("pkg: %s no está instalado") % arg)
                return 1
            for f in db[arg][1]:
                print(f)
            return 0
        if cmd == "install":
            return install(arg, db, idx)
        if cmd == "remove":
            return remove(arg, db)
        if cmd == "verify":
            return verify(arg, db, idx)
        if cmd == "rollback":
            return rollback(arg, db)
    except BadPackage as e:
        print(tr("pkg: paquete inválido: %s") % e)
        return 1
    print(tr("pkg: orden desconocida: ") + cmd)
    return 2
