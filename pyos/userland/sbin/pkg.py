# /sbin/pkg — gestor de paquetes de PyOS (repositorio local, sin red).
#   pkg list | avail | info P | files P | install P|fichero.pkg | remove P | verify P
#   pkg rollback P      (2.0) vuelve a la versión anterior de P (o lo reinstala si se quitó)
# Repositorio: /var/pkg/repo/*.pkg (formato PYOSPKG 1). Base de datos: /var/pkg/db/<P>.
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
# zonas que ningún paquete puede tocar: la base de datos y el repositorio de pkg (falsificar
# un registro permitiría reclamar o borrar ficheros ajenos) y el arranque
FORBIDDEN_DIRS = ("/var/pkg/", "/boot/", "/proc/", "/dev/")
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


def parse_pkg(data):
    """bytes -> (meta, [(ruta, datos)]). Valida cabecera, tamaños y rutas."""
    if data.startswith(b"PYOSPKG 2\n"):
        return parse_pkg2(data)
    if not data.startswith(b"PYOSPKG 1\n"):
        raise BadPackage(tr("cabecera PYOSPKG 1 o 2 no encontrada"))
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
    """Dónde se instala de verdad un fichero que el paquete declara en `path`."""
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
    files = [(local_path(p), b) for p, b in files]
    if name in db and db[name][0].get("version") == meta["version"]:
        print(tr("pkg: %s %s ya está instalado") % (name, meta["version"]))
        return 0
    for dep in [d for d in meta.get("depends", "").replace(",", " ").split() if d]:
        if dep in stack:
            print(tr("pkg: dependencia circular: %s") % " -> ".join(stack + [dep]))
            return 1
        if dep not in db:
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
    rec = "".join("%s: %s\n" % (k, meta.get(k, "")) for k in ("name", "version", "description", "depends"))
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
    print(tr("pkg: desinstalado %s (pkg rollback %s lo reinstala)") % (name, name))
    return 0


def verify(name, db, idx):
    if name not in db:
        print(tr("pkg: %s no está instalado") % name)
        return 1
    meta = db[name][0]
    if name not in idx or idx[name][1]["version"] != meta.get("version"):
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
        print(tr("     (repositorio local en %s; PyOS no tiene red)") % REPO)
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
