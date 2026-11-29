# /lib/uclib.py — instalación de actualizaciones de UC (SPEC_UC §4, §6.2, §7, §9.1, §10).
# Uso: include("/lib/uclib.py"). Lo comparten uc-lite (sin ucd, UC-62) y ucd.
#
# El kernel verifica todo (firma, canal, anti-retroceso, relectura); aquí solo se lee el
# paquete .ucb EN FLUJO y se le pasa al kernel por trozos de 64 KiB. Las syscalls de escritura
# necesitan la capacidad update.stage (la tienen uc-lite, por capacidad de fichero, y ucd).
include("/lib/ucb.py")

SYS_UPDATE_INFO, SYS_UPDATE_KEYREC, SYS_UPDATE_BEGIN, SYS_UPDATE_WRITE = 101, 102, 103, 104
SYS_UPDATE_FINISH, SYS_UPDATE_ACTIVATE, SYS_UPDATE_ABORT = 105, 106, 107
SYS_UPDATE_COMMIT, SYS_UPDATE_ROLLBACK = 108, 109
UC_DIR = "/var/lib/uc"
HISTORY = UC_DIR + "/history"
HISTORY_MAX = 32 * 1024
SNAPSHOT = UC_DIR + "/etc-snapshot"
CHUNK = 64 * 1024


def update_info():
    return _check(syscall(SYS_UPDATE_INFO))


def update_keyrec(rec, sig):
    return _check(syscall(SYS_UPDATE_KEYREC, rec, sig))


def update_begin(manifest, sig):
    return _check(syscall(SYS_UPDATE_BEGIN, manifest, sig))


def update_write(comp, off, data):
    return _check(syscall(SYS_UPDATE_WRITE, comp, off, data))


def update_finish(comp):
    return _check(syscall(SYS_UPDATE_FINISH, comp))


def update_activate():
    return _check(syscall(SYS_UPDATE_ACTIVATE))


def update_abort():
    return _check(syscall(SYS_UPDATE_ABORT))


def update_commit():
    return _check(syscall(SYS_UPDATE_COMMIT))


def update_rollback():
    return _check(syscall(SYS_UPDATE_ROLLBACK))


def _now():
    t = int(time())
    days, s = divmod(t, 86400)
    # fecha civil desde días (algoritmo de Howard Hinnant), sin depender del anfitrión
    z = days + 719468
    era = z // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    y = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + 3 if mp < 10 else mp - 9
    return "%04d-%02d-%02dT%02d:%02d:%02dZ" % (y + (m <= 2), m, d, s // 3600, s // 60 % 60, s % 60)


def _mkdirs(path):
    cur = ""
    for p in [x for x in path.split("/") if x]:
        cur += "/" + p
        if not exists(cur):
            mkdir(cur)


def history_add(frm, to, channel, comps, result, why=""):
    """/var/lib/uc/history: una línea por evento; se rota a partir de 32 KiB."""
    _mkdirs(UC_DIR)
    line = "%s %s -> %s %s %s %s %s\n" % (_now(), frm or "-", to or "-", channel or "-",
                                         ",".join(comps) or "-", result,
                                         why.replace("\n", " ")[:200])
    try:
        if stat(HISTORY)["size"] > HISTORY_MAX:
            rename(HISTORY, HISTORY + ".1")
    except OSError:
        pass
    write_file(HISTORY, line, append=True)


def history_tail(n=20):
    try:
        return read_file(HISTORY).decode().splitlines()[-n:]
    except OSError:
        return []


def _copytree(src, dst):
    _mkdirs(dst)
    for name, t in listdir(src):
        if t == "dir":
            _copytree(src + "/" + name, dst + "/" + name)
        else:
            write_file(dst + "/" + name, read_file(src + "/" + name))


def _rmtree(path):
    try:
        entries = listdir(path)
    except OSError:
        return
    for name, t in entries:
        if t == "dir":
            _rmtree(path + "/" + name)
        else:
            unlink(path + "/" + name)
    rmdir(path)


def snapshot_etc(frm, to, target):
    """D16 (b): copia de /etc antes de activar. init la restaura si la versión nueva no llega
    a confirmarse (vuelta atrás automática)."""
    _rmtree(SNAPSHOT)
    _copytree("/etc", SNAPSHOT + "/etc")
    write_file(SNAPSHOT + "/meta", "from: %s\nto: %s\ntarget: %s\n" % (frm, to, target))
    sync()


def snapshot_meta():
    try:
        return dict(l.split(": ", 1) for l in read_file(SNAPSHOT + "/meta").decode().splitlines()
                    if ": " in l)
    except OSError:
        return None


def snapshot_restore():
    _rmtree("/etc")
    _copytree(SNAPSHOT + "/etc", "/etc")
    _rmtree(SNAPSHOT)
    sync()


def snapshot_drop():
    _rmtree(SNAPSHOT)


def _already_known(why):
    return "repetido o antiguo" in why


def apply_keyrec(name, rec, sig, say):
    ok, why = update_keyrec(rec, sig)
    if ok:
        say(tr("uc: almacén de claves: %s %s") % (why["action"], why["key_id"]))
    elif not _already_known(why):
        raise ValueError(tr("registro de claves %s rechazado: %s") % (name, why))


def asset_names(c):
    return [c["asset"]] if c["parts"] == 1 else \
        ["%s.part%d" % (c["asset"], i) for i in range(1, c["parts"] + 1)]


def sha256_hex(data):
    h = hash_open("sha256")
    write(h, data)
    out = read(h, 64).decode()
    close(h)
    return out


def install_core(info, manifest, sig, feed, changelog, say, snapshot=True):
    """Núcleo común de la vía sin red (.ucb) y en línea (caché): update_begin (el kernel
    verifica todo), los assets por trozos de 64 KiB, el changelog, la copia de /etc y
    update_activate. feed(nombre, sink) entrega los bytes de un asset; changelog() devuelve
    el texto del changelog. Devuelve {"version", "target", "warnings"} o lanza ValueError."""
    frm = info.get("version")
    ok, res = update_begin(manifest, sig)
    if not ok:
        history_add(frm, "?", info.get("channel"), [], "rechazado", res)
        raise ValueError(res)
    for w in res["warnings"]:
        say(tr("uc: aviso: ") + w)
    to = res["version"]
    m = manifest_check(manifest)[1]
    try:
        for comp in m["order"]:
            c = m["components"][comp]
            need = comp in res["need"]
            off = [0]
            pend = [b""]

            def sink(chunk):
                if not need:
                    return
                buf = pend[0] + chunk
                while len(buf) >= CHUNK:
                    off[0] = update_write(comp, off[0], buf[:CHUNK])
                    buf = buf[CHUNK:]
                pend[0] = buf

            say(tr("uc: %s %s (%d bytes)%s") % (comp, c["version"], c["size"],
                                            "" if need else tr(": ya instalado")))
            for want in asset_names(c):
                feed(want, sink, need)
            if need:
                if pend[0]:
                    off[0] = update_write(comp, off[0], pend[0])
                while True:
                    st = update_finish(comp)
                    if st["done"]:
                        break
                if not st.get("ok"):
                    raise ValueError(st.get("error", tr("%s no verifica") % comp))
        text = changelog()
        if sha256_hex(text) != m["changelog"]["sha256"]:
            raise ValueError(tr("el changelog no coincide con su SHA-256 (UC-30)"))
        if snapshot:
            snapshot_etc(frm, to, res["target"])
        act = update_activate()
    except Exception as e:
        try:
            update_abort()
        except OSError:
            pass
        history_add(frm, to, m["channel"], m["order"], "abortado", str(e))
        if isinstance(e, (ValueError, OSError)):
            raise ValueError(str(e))
        raise
    history_add(frm, to, m["channel"], m["order"], "preparado",
                "conjunto %s en prueba" % act["target"])
    try:
        write_file(UC_DIR + "/changelog-" + to + ".md", text)
    except OSError:
        pass
    return {"version": to, "target": act["target"], "warnings": res["warnings"]}


def install_ucb(fd, say, snapshot=True):
    """Importa un paquete PYOSUCB 1 desde el descriptor fd (en flujo, UC-44) y deja el conjunto
    nuevo en prueba. Devuelve {"version", "target", "warnings"} o lanza ValueError(motivo)."""
    info = update_info()
    r = UcbReader(fd)
    r.header()
    name, size = r.record()
    nrec = 0
    while name is not None and name.startswith("keyrec-") and not name.endswith(".sig"):
        nrec += 1
        if nrec > UCB_KEYRECS_MAX // 2:
            raise ValueError(tr("demasiados registros de claves"))
        rec = r.take(size)
        sname, ssize = r.record()
        if sname != name + ".sig":
            raise ValueError(tr("el registro %s no lleva su firma") % name)
        apply_keyrec(name, rec, r.take(ssize), say)
        name, size = r.record()
    if name != "manifest":
        raise ValueError(tr("se esperaba el manifiesto y llegó '%s'") % name)
    manifest = r.take(size)
    name, size = r.record()
    if name != "manifest.sig":
        raise ValueError(tr("falta manifest.sig"))
    sig = r.take(size)

    def feed(want, sink, need):
        name, size = r.record()
        if name != want:
            raise ValueError(tr("se esperaba '%s' y llegó '%s'") % (want, name))
        r.stream(size, sink)

    def changelog():
        name, size = r.record()
        if name != "changelog":
            raise ValueError(tr("falta el changelog"))
        text = r.take(size)
        if r.record()[0] is not None:
            raise ValueError(tr("registro de más antes de 'end'"))
        r.end()
        return text

    return install_core(info, manifest, sig, feed, changelog, say, snapshot)


def state_name(s):
    """Nombre del estado de un conjunto (bootfmt.STATE_NAMES) en el idioma de la interfaz."""
    return {"vacía": tr("vacía"), "probando": tr("probando"), "buena": tr("buena"),
            "mala": tr("mala")}.get(s, s)


def describe(info, out):
    out(tr("PyOS instalado:  %s (%s), conjunto %s%s") % (
        info.get("version"), info.get("channel"), info.get("booted"),
        tr(" — ARRANQUE DE PRUEBA sin confirmar") if info.get("trial") else ""))
    for n, s in sorted((info.get("sets") or {}).items()):
        out(tr("  conjunto %s:    %-8s %-10s%s%s") % (
            n, state_name(s["state"]), s["version"] or "-",
            tr("  (activo)") if info.get("active") == n else "",
            tr("  quedan %d intentos") % s["tries"] if s["state"] == "probando" else ""))
    out(tr("anti-retroceso:  %s") % " ".join("%s=%d" % kv for kv in sorted(info.get("rollback", {}).items())))
    kr = info.get("keyring") or {}
    out(tr("claves:          raíz %s, %d de firma (%s)") % (
        kr.get("root"), len(kr.get("keys", {})), ", ".join(sorted(kr.get("keys", {})))))
    bl = info.get("bootloader")
    if bl:
        out(tr("bootloader:      copia %s%s") % (bl["current"], tr(" (en prueba: %s, %d intentos)")
                                            % (bl["trial"], bl["tries"]) if bl["trial"] else ""))
    tx = info.get("transaction")
    if tx:
        out(tr("transacción:     %s %s -> %s (pid %d)") % (tx["state"], tx["version"], tx["target"], tx["owner"]))
