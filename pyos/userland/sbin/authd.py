# /sbin/authd — PyOS 3.0: autenticación y elevación de privilegios (D20, canal reservado "auth").
#
# Es el ÚNICO camino para que un programa del usuario consiga capacidades de sistema. authd no
# da capacidades a un proceso que ya existe: lanza uno NUEVO, con el uid de quien lo pidió y las
# capacidades aprobadas (que authd ya tiene). La aprobación se pide por una pantalla de
# confianza: el kernel da el teclado (y la pantalla, si LOOK está en marcha) solo a authd.
#
# Peticiones ({"op": ...}); la identidad del que pregunta la sella el kernel al conectar:
#   elevate   {path, argv, caps, reason, cwd} -> {"status", "output"} | {"error"}
#   verify    {user, password}       (solo login: capacidad auth) -> {"user": {...}} | {"error"}
#   setup     {user, password, casa?} (solo login, sin ninguna cuenta aún) -> {"user"}
#   users     {}                     -> {"users": [{"nombre", "uid", "rol", "casa"}]}
#   passwd    {old, new}             -> cambia la propia contraseña
#   user_add  {user, role, password} -> crea una cuenta (pide administrador)
#   user_del  {user}                 -> quita una cuenta (pide administrador)
#   guest     {}                     (solo login) -> {"uid", "casa"}: casa nueva para el invitado
#   guest_end {uid}                  (solo login) -> borra la casa del invitado
#   recover   {user, password}       (solo login, solo arrancando en modo recuperación) -> {}
#   autologin {}                     (solo login) -> {"user"} si /etc/pyos/autologin nombra una
#                                    cuenta (modo de un solo usuario: al salir, se apaga)
#   groups    {}                     -> {"groups": [{"nombre", "gid", "miembros"}]}
#   group_add {group}  group_del {group}  group_member {group, user, add}  (piden administrador;
#                                    los cambios valen en la siguiente sesión, como en Unix)
#   crypt      {}                    -> {"state", ...} estado del cifrado del volumen de datos
#   crypt_on   {}                    -> cifrar ahora (pide administrador; muestra la clave)
#   crypt_key  {}                    -> clave de recuperación nueva (pide administrador)
#
# Cifrado del volumen (3.0): EXPERIMENTAL y NO VALIDADO (docs/CIFRADO_VOLUMEN.md), así que no
# se activa solo: lo pide un administrador con `usuarios cifrar`, después de un aviso, y solo si
# el equipo tiene una fuente de entropía de hardware (si no, el kernel se niega). Entonces se
# cifra con su contraseña y se enseña la clave de recuperación en la pantalla de confianza.
# Cada cuenta entra en la cabecera cuando se pone su contraseña o, si faltaba, la primera vez
# que inicia sesión; al quitarla, sale.
# Al arrancar repite la migración de datos 2.x -> 3.0 (idempotente, D16).
include("/lib/caps.py")
include("/lib/auth.py")
include("/lib/secureui.py")

OUTPUT_MAX = 64 * 1024
TRIES = 3
FAIL_DELAY_MS = 1500
AUTOLOGIN_FILE = "/etc/pyos/autologin"
CAP_TEXT = {
    "net.admin": "configurar la red",
    "config": "cambiar la configuración del sistema",
    "svc.admin": "arrancar y parar servicios",
    "sys.nice": "cambiar la prioridad de cualquier proceso",
    "disk.raw": "acceder a los discos en bruto",
    "proc.admin": "controlar procesos de otros usuarios",
    "fs.admin": "leer y cambiar cualquier fichero",
    "update.stage": "instalar actualizaciones firmadas",
    "audit": "ver los sucesos de seguridad de todos",
}


def peer(fd):
    info = chan_info(fd)
    return {"pid": info.get("peer_pid"), "uid": info.get("peer_uid"),
            "caps": info.get("peer_caps") or []}


def account_by_uid(users, uid):
    for name, u in users.items():
        if u["uid"] == uid:
            return name, u
    return None, None


def open_ui():
    """Pantalla gráfica si LOOK la tiene; si no, la consola."""
    try:
        info = secure_begin("gfx")
        return GfxUI(info if type(info) is dict else {})
    except OSError:
        secure_begin("tty")
        return TtyUI()


def close_ui(ui):
    try:
        ui.close()
    finally:
        try:
            secure_end()
        except OSError:
            pass


def ask_admin(title, lines, requester, want_pw=False):
    """Pide la contraseña de un administrador por la ruta de confianza. Devuelve el nombre del
    administrador que aprobó, o None. Si quien lo pide es administrador, su propia contraseña.
    want_pw: devuelve (nombre, contraseña) o (None, None)."""
    got = _ask_admin(title, lines, requester)
    if want_pw:
        return got
    name, pw = got
    if name is not None:
        crypt_after_password(users_load().get(name), pw)
    return name


def _ask_admin(title, lines, requester):
    users = users_load()
    rname, racc = account_by_uid(users, requester)
    try:
        ui = open_ui()
    except OSError as e:
        klog("authd: no se puede mostrar la petición: %s" % e)
        return None, None
    try:
        for attempt in range(TRIES):
            if racc is not None and racc["rol"] == "admin":
                fields = [("password", tr("Contraseña de %s") % rname, True)]
            else:
                fields = [("user", tr("Cuenta de administrador"), False),
                          ("password", tr("Contraseña"), True)]
            got = ui.ask(title, lines, fields)
            if got is None:
                return None, None
            name = got.get("user", rname)
            acc = users.get(name)
            if acc is not None and acc["rol"] == "admin" and password_check(got["password"], acc["hash"]):
                return name, got["password"]
            audit_log("login_fallido", "petición de administrador: contraseña incorrecta (%s)" % name,
                      requester)
            ui.notice(tr("Contraseña incorrecta."))
            sleep_ms(FAIL_DELAY_MS * (attempt + 1))
        return None, None
    finally:
        close_ui(ui)


def run_captured(path, argv, uid, caps, cwd, groups=None):
    """El programa elevado no es interactivo: entrada vacía (/dev/null) y su salida vuelve a
    quien lo pidió (hasta OUTPUT_MAX)."""
    r, w = pipe()
    null = open("/dev/null", O_RDWR)
    try:
        pid = spawn_as(path, argv, uid, caps, fds={0: null, 1: w, 2: w}, cwd=cwd, groups=groups)
    finally:
        close(w)
        close(null)
    out = b""
    try:
        while True:
            chunk = read(r, 4096)
            if not chunk:
                break
            if len(out) < OUTPUT_MAX:
                out += chunk[:OUTPUT_MAX - len(out)]
    finally:
        close(r)
    status = waitpid(pid)
    if type(status) in (list, tuple):
        status = status[-1]
    return status, out.decode("utf-8", "replace")


def op_elevate(msg, who):
    path, argv, want = msg.get("path"), msg.get("argv") or [], msg.get("caps") or []
    cwd = msg.get("cwd") if type(msg.get("cwd")) is str else "/"
    if type(path) is not str or not path.startswith("/") or type(argv) is not list \
            or type(want) is not list or len(argv) > 64 or len(want) > 16:
        return {"error": tr("petición no válida")}
    if not all(type(a) is str and len(a) <= 1024 for a in argv):
        return {"error": tr("petición no válida")}
    bad = [c for c in want if c not in ELEVATABLE]
    if bad:
        audit_log("elevacion_rechazada", "%s pidió capacidades no elevables: %s" % (path, ",".join(map(str, bad))),
                  who["uid"])
        return {"error": tr("no se pueden conceder: %s") % ", ".join(map(str, bad))}
    reason = msg.get("reason") if type(msg.get("reason")) is str else ""
    try:
        system = _check(syscall(SYS_STATFS, path)).get("volume") == "system"
    except OSError:
        return {"error": tr("no existe %s") % path}
    users = users_load()
    rname, _ = account_by_uid(users, who["uid"])
    lines = [tr("El programa %s") % path,
             tr("(del sistema, verificado)") if system else
             tr("¡ATENCIÓN! No es un programa del sistema: puede haberlo escrito cualquiera."),
             tr("pedido por %s (proceso %s)") % (rname or ("uid %d" % who["uid"]), who["pid"]),
             tr("quiere permiso para:")]
    lines += ["  · " + tr(CAP_TEXT.get(c, c)) for c in want]
    if reason:
        lines.append(tr("Motivo: %s") % reason[:80])
    if not argv or argv[0] != path:
        argv = [path] + argv
    shown = " ".join(argv[1:])[:80]
    admin = ask_admin(tr("PyOS · Permiso de administrador"), lines, who["uid"])
    if admin is None:
        audit_log("elevacion_rechazada", "%s %s -> %s" % (path, shown, ",".join(want)), who["uid"])
        return {"error": tr("permiso denegado")}
    caps = sorted(set(USER_CAPS) | set(want))
    audit_log("elevacion", "%s %s -> %s (aprobó %s)" % (path, shown, ",".join(want), admin), who["uid"])
    try:
        status, out = run_captured(path, argv, who["uid"], caps, cwd,
                                   groups_of(rname) if rname else [])
    except OSError as e:
        return {"error": tr("no se pudo ejecutar %s: %s") % (path, e)}
    return {"status": status, "output": out}


def make_home(name, uid, perm=0o700):
    home = "/home/" + name
    for d, p in (("/home", 0o755), (home, perm)):
        try:
            mkdir_perm(d, p)
        except OSError:
            pass
    chown(home, uid)
    chmod(home, perm)
    return home


def remove_tree(path):
    try:
        st = stat(path)
    except OSError:
        return
    if st["type"] == "dir":
        for name, typ in listdir(path):
            remove_tree(path + "/" + name)
        rmdir(path)
    else:
        unlink(path)


def adopt_tree(path, uid, depth=0):
    """Da a `uid` lo que en `path` aún es «heredado» (de una 2.x, o lo que una 2.x reescribió
    tras volver a ella: su kernel pone a cero la extensión de propietario). Idempotente."""
    try:
        st = stat(path)
    except OSError:
        return 0
    n = 0
    if st.get("legacy"):
        chown(path, uid)
        n += 1
    if st["type"] == "dir" and depth < 32:
        try:
            entries = listdir(path)
        except OSError:
            return n
        for name, typ in entries:
            n += adopt_tree(path + "/" + name, uid, depth + 1)
    return n


def migrate():
    """Migración de datos 2.x -> 3.0 (C2). Se repite en cada arranque y no cambia nada si ya
    está hecha, así que da igual volver a una 2.0.1 (D16) y regresar después."""
    for path, perm in (("/tmp", 0o1777), ("/home", 0o755), ("/etc/pyos", 0o755), ("/var/games", 0o1777)):
        try:
            st = stat(path)
        except OSError:
            try:
                mkdir_perm(path, perm)
            except OSError:
                pass
            continue
        if st.get("perm") != perm:
            try:
                chmod(path, perm)
            except OSError:
                pass
    try:
        users = users_load()
    except (OSError, ValueError) as e:
        klog("authd: no se puede leer la lista de cuentas: %s" % e)
        return
    try:
        if stat(USERS_FILE).get("perm") != 0o600:
            chmod(USERS_FILE, 0o600)
    except OSError:
        pass
    fixed = 0
    for name, u in users.items():
        fixed += adopt_tree(u["casa"], u["uid"])
        try:
            if stat(u["casa"]).get("perm") != 0o700:
                chmod(u["casa"], 0o700)
        except OSError:
            pass
    if fixed:
        audit_log("sistema", "migración: %d ficheros heredados pasan a sus dueños" % fixed, 0)


# ---------------------------------------------------------------- cifrado del volumen (3.0)
def show_recovery(rec):
    """La clave de recuperación, en la pantalla de confianza, hasta que se escriba su primer
    grupo (para que no se pase sin verla)."""
    try:
        ui = open_ui()
    except OSError as e:
        klog("authd: no se puede enseñar la clave de recuperación: %s" % e)
        return False
    lines = [tr("Los datos de este equipo están cifrados. Para abrirlos al encender hace falta"),
             tr("la contraseña de una cuenta o esta clave de recuperación:"), "",
             "      " + rec, "",
             tr("Apúntala en papel y guárdala lejos del equipo. Si olvidas todas las"),
             tr("contraseñas y pierdes la clave, nadie podrá recuperar los datos."),
             tr("No se volverá a enseñar (sí se puede crear otra: usuarios clave-recuperacion).")]
    try:
        while True:
            got = ui.ask(tr("PyOS · Clave de recuperación"), lines,
                         [("g", tr("Para seguir, escribe su primer grupo"), False)])
            if got is not None and got.get("g", "").strip().upper() == rec[:5]:
                return True
            ui.notice(tr("No coincide: escribe las 5 primeras letras de la clave."))
    finally:
        close_ui(ui)


CRYPT_PENDING = "/etc/pyos/cifrar-pendiente"      # 3.0-dev: ya no se usa; se borra si quedó


def crypt_after_password(acc, pw):
    """Después de comprobar o poner la contraseña de una cuenta: si los datos están cifrados y
    abiertos, que la cuenta tenga su entrada en la cabecera. Nunca cifra por su cuenta (3.0:
    el cifrado es opcional y experimental; se activa con `usuarios cifrar`)."""
    if acc is None or type(pw) is not str:
        return
    info = vol_info()
    if not info.get("available") or info.get("state") == "sin cifrar":
        return
    who = "u%d" % acc["uid"]
    if info.get("unlocked") and who not in info.get("slots", []):
        try:
            vol_slot(acc["uid"], pw)
        except OSError as e:
            klog("authd: no se pudo poner la entrada de cifrado de uid %d: %s" % (acc["uid"], e))


def crypt_password_set(uid, pw):
    """La contraseña de uid cambió: su entrada de la cabecera, también."""
    info = vol_info()
    if info.get("state") in ("convirtiendo", "cifrado") and info.get("unlocked"):
        try:
            vol_slot(uid, pw)
        except OSError as e:
            klog("authd: no se pudo cambiar la entrada de cifrado de uid %d: %s" % (uid, e))


def op_crypt(msg, who):
    info = vol_info()
    return {"state": info.get("state"), "available": info.get("available"),
            "hw_entropy": info.get("hw_entropy"),
            "mark": info.get("mark"), "nblocks": info.get("nblocks"),
            "cuentas": len([s for s in info.get("slots", []) if s.startswith("u")])}


def op_crypt_on(msg, who):
    info = vol_info()
    if not info.get("available"):
        return {"error": tr("esta máquina no puede cifrar el volumen de datos")}
    if info["state"] != "sin cifrar":
        return {"error": tr("el volumen de datos ya está cifrado")}
    if not info.get("hw_entropy"):
        return {"error": tr("este equipo no tiene una fuente de entropía de hardware (RDRAND o "
                            "EFI_RNG): PyOS no cifra con una clave que se podría adivinar")}
    name, pw = ask_admin(tr("PyOS · Cifrar los datos"),
                         [tr("Cifrar el volumen de datos de este equipo."),
                          tr("Se usará tu contraseña y se creará una clave de recuperación."), "",
                          tr("AVISO: el cifrado de PyOS es EXPERIMENTAL y no está validado. Dificulta"),
                          tr("leer una copia del disco, pero no lo presentes como seguro frente a"),
                          tr("un atacante con medios (docs/CIFRADO_VOLUMEN.md).")],
                         who["uid"], want_pw=True)
    if name is None:
        return {"error": tr("permiso denegado")}
    acc = users_load()[name]
    try:
        rec = vol_setup(acc["uid"], pw)
    except OSError as e:
        return {"error": str(e)}
    try:
        unlink(CRYPT_PENDING)
    except OSError:
        pass
    audit_log("sistema", "volumen de datos cifrado (aprobó %s)" % name, who["uid"])
    show_recovery(rec)
    return {}


def op_crypt_key(msg, who):
    name = ask_admin(tr("PyOS · Clave de recuperación nueva"),
                     [tr("Crear una clave de recuperación nueva. La anterior dejará de servir.")],
                     who["uid"])
    if name is None:
        return {"error": tr("permiso denegado")}
    try:
        rec = vol_recovery()
    except OSError as e:
        return {"error": str(e)}
    audit_log("sistema", "clave de recuperación nueva (aprobó %s)" % name, who["uid"])
    show_recovery(rec)
    return {}


def op_users():
    users = users_load()
    return {"users": [{"nombre": n, "uid": u["uid"], "rol": u["rol"], "casa": u["casa"]}
                      for n, u in sorted(users.items(), key=lambda kv: kv[1]["uid"])]}


def op_verify(msg, who):
    if "auth" not in who["caps"]:
        return {"error": tr("solo el inicio de sesión puede comprobar contraseñas")}
    name, pw = msg.get("user"), msg.get("password")
    users = users_load()
    acc = users.get(name) if type(name) is str else None
    if acc is None or type(pw) is not str or not password_check(pw, acc["hash"]):
        audit_log("login_fallido", "inicio de sesión fallido: %s" % (name if type(name) is str else "?"),
                  acc["uid"] if acc else 0)
        sleep_ms(FAIL_DELAY_MS)
        return {"error": tr("usuario o contraseña incorrectos")}
    crypt_after_password(acc, pw)
    return {"user": {"nombre": name, "uid": acc["uid"], "rol": acc["rol"], "casa": acc["casa"]}}


def op_setup(msg, who):
    """Primera cuenta (administrador). Solo si no hay ninguna."""
    if "auth" not in who["caps"]:
        return {"error": tr("no permitido")}
    users = users_load()
    if users:
        return {"error": tr("ya hay cuentas")}
    name, pw = msg.get("user"), msg.get("password")
    if not valid_name(name) or type(pw) is not str or len(pw) < PASSWORD_MIN:
        return {"error": tr("nombre no válido o contraseña demasiado corta (mínimo %d caracteres)") % PASSWORD_MIN}
    uid = UID_FIRST
    if msg.get("casa") == "/root":
        home = "/root"                      # los datos de la 2.x pasan a la primera cuenta
        adopt_tree(home, uid)
        chmod(home, 0o700)
    else:
        home = make_home(name, uid)
    users[name] = {"uid": uid, "rol": "admin", "hash": password_hash(pw), "casa": home}
    users_save(users)
    audit_log("usuario", "primera cuenta creada: %s (administrador)" % name, uid)
    try:
        unlink(CRYPT_PENDING)               # resto de una 3.0-dev que cifraba sola
    except OSError:
        pass
    return {"user": {"nombre": name, "uid": uid, "rol": "admin", "casa": home}}


def op_passwd(msg, who):
    users = users_load()
    name, acc = account_by_uid(users, who["uid"])
    if acc is None:
        return {"error": tr("esta sesión no tiene cuenta (invitado)")}
    old, new = msg.get("old"), msg.get("new")
    if type(new) is not str or len(new) < PASSWORD_MIN:
        return {"error": tr("la contraseña nueva es demasiado corta (mínimo %d caracteres)") % PASSWORD_MIN}
    if type(old) is not str or not password_check(old, acc["hash"]):
        audit_log("login_fallido", "cambio de contraseña: la actual no coincide", who["uid"])
        sleep_ms(FAIL_DELAY_MS)
        return {"error": tr("la contraseña actual no es correcta")}
    acc["hash"] = password_hash(new)
    users_save(users)
    audit_log("usuario", "contraseña cambiada: %s" % name, who["uid"])
    crypt_password_set(acc["uid"], new)
    return {}


def op_user_add(msg, who):
    name, role, pw = msg.get("user"), msg.get("role", "usuario"), msg.get("password")
    if not valid_name(name) or role not in ROLES or type(pw) is not str or len(pw) < PASSWORD_MIN:
        return {"error": tr("nombre no válido, rol desconocido o contraseña demasiado corta "
                            "(mínimo %d caracteres)") % PASSWORD_MIN}
    users = users_load()
    if name in users:
        return {"error": tr("ya existe la cuenta %s") % name}
    if name in groups_load():
        return {"error": tr("ya hay un grupo que se llama %s") % name}
    admin = ask_admin(tr("PyOS · Crear una cuenta"),
                      [tr("Crear la cuenta «%s» (%s)") % (name, role)], who["uid"])
    if admin is None:
        audit_log("elevacion_rechazada", "crear la cuenta %s" % name, who["uid"])
        return {"error": tr("permiso denegado")}
    uid = next_uid(users)
    home = make_home(name, uid)
    users[name] = {"uid": uid, "rol": role, "hash": password_hash(pw), "casa": home}
    users_save(users)
    audit_log("usuario", "cuenta creada: %s (%s, uid %d), aprobó %s" % (name, role, uid, admin), who["uid"])
    crypt_password_set(uid, pw)
    return {"uid": uid, "casa": home}


def op_user_del(msg, who):
    name = msg.get("user")
    users = users_load()
    if type(name) is not str or name not in users:
        return {"error": tr("no existe esa cuenta")}
    if users[name]["rol"] == "admin" and sum(1 for u in users.values() if u["rol"] == "admin") == 1:
        return {"error": tr("es el único administrador: no se puede quitar")}
    admin = ask_admin(tr("PyOS · Quitar una cuenta"),
                      [tr("Quitar la cuenta «%s». Su carpeta se conserva.") % name], who["uid"])
    if admin is None:
        audit_log("elevacion_rechazada", "quitar la cuenta %s" % name, who["uid"])
        return {"error": tr("permiso denegado")}
    gone = users[name]["uid"]
    del users[name]
    users_save(users)
    if vol_info().get("unlocked"):
        try:
            vol_slot(gone)                      # su contraseña ya no abre los datos
        except OSError as e:
            klog("authd: no se pudo quitar la entrada de cifrado de uid %d: %s" % (gone, e))
    groups = groups_load()
    if any(name in g["miembros"] for g in groups.values()):
        for g in groups.values():
            g["miembros"] = [m for m in g["miembros"] if m != name]
        groups_save(groups)
    audit_log("usuario", "cuenta quitada: %s, aprobó %s" % (name, admin), who["uid"])
    return {}


# ---------------------------------------------------------------- grupos (3.0)
def op_groups(msg, who):
    out = []
    for name, g in sorted(groups_load().items(), key=lambda kv: kv[1]["gid"]):
        out.append({"nombre": name, "gid": g["gid"], "miembros": list(g["miembros"])})
    return {"groups": out}


def op_group_add(msg, who):
    name = msg.get("group")
    if not valid_name(name):
        return {"error": tr("nombre de grupo no válido")}
    groups = groups_load()
    if name in groups or name in users_load():
        return {"error": tr("ya existe una cuenta o un grupo que se llama %s") % name}
    admin = ask_admin(tr("PyOS · Crear un grupo"), [tr("Crear el grupo «%s»") % name], who["uid"])
    if admin is None:
        audit_log("elevacion_rechazada", "crear el grupo %s" % name, who["uid"])
        return {"error": tr("permiso denegado")}
    gid = next_gid(groups)
    groups[name] = {"gid": gid, "miembros": []}
    groups_save(groups)
    audit_log("usuario", "grupo creado: %s (gid %d), aprobó %s" % (name, gid, admin), who["uid"])
    return {"gid": gid}


def op_group_del(msg, who):
    name = msg.get("group")
    groups = groups_load()
    if type(name) is not str or name not in groups:
        return {"error": tr("no existe ese grupo")}
    admin = ask_admin(tr("PyOS · Quitar un grupo"),
                      [tr("Quitar el grupo «%s». Sus ficheros conservan el número de grupo.") % name],
                      who["uid"])
    if admin is None:
        audit_log("elevacion_rechazada", "quitar el grupo %s" % name, who["uid"])
        return {"error": tr("permiso denegado")}
    gid = groups.pop(name)["gid"]
    groups_save(groups)
    audit_log("usuario", "grupo quitado: %s (gid %d), aprobó %s" % (name, gid, admin), who["uid"])
    return {}


def op_group_member(msg, who):
    gname, uname, add = msg.get("group"), msg.get("user"), bool(msg.get("add"))
    groups = groups_load()
    if type(gname) is not str or gname not in groups:
        return {"error": tr("no existe ese grupo")}
    if type(uname) is not str or uname not in users_load():
        return {"error": tr("no existe esa cuenta")}
    g = groups[gname]
    if add == (uname in g["miembros"]):
        return {}
    what = (tr("Añadir a %s al grupo «%s»") if add else tr("Quitar a %s del grupo «%s»")) % (uname, gname)
    admin = ask_admin(tr("PyOS · Grupos"), [what], who["uid"])
    if admin is None:
        audit_log("elevacion_rechazada", "%s %s en el grupo %s" % ("añadir" if add else "quitar", uname, gname),
                  who["uid"])
        return {"error": tr("permiso denegado")}
    g["miembros"] = sorted(set(g["miembros"]) | {uname}) if add else [m for m in g["miembros"] if m != uname]
    groups_save(groups)
    audit_log("usuario", "grupo %s: %s %s, aprobó %s" % (gname, "entra" if add else "sale", uname, admin),
              who["uid"])
    return {}


def recovery_boot():
    try:
        return "mode=recuperacion" in read_file("/proc/cmdline").decode().split()
    except OSError:
        return False


def op_recover(msg, who):
    """Modo recuperación (entrada del menú de arranque): nueva contraseña para un administrador
    sin pedir la anterior. Solo login, y solo si el kernel arrancó con mode=recuperacion."""
    if "auth" not in who["caps"] or not recovery_boot():
        return {"error": tr("no permitido")}
    name, pw = msg.get("user"), msg.get("password")
    users = users_load()
    acc = users.get(name) if type(name) is str else None
    if acc is None or acc["rol"] != "admin":
        return {"error": tr("no hay ningún administrador con ese nombre")}
    if type(pw) is not str or len(pw) < PASSWORD_MIN:
        return {"error": tr("la contraseña nueva es demasiado corta (mínimo %d caracteres)") % PASSWORD_MIN}
    acc["hash"] = password_hash(pw)
    users_save(users)
    audit_log("usuario", "contraseña de %s restablecida en el modo recuperación" % name, acc["uid"])
    crypt_password_set(acc["uid"], pw)
    return {}


def op_autologin(msg, who):
    """Entrada automática, configurada por un administrador (fichero de uid 0, 600). La sesión
    tiene solo las capacidades de usuario: elevar sigue pidiendo la contraseña."""
    if "auth" not in who["caps"]:
        return {"error": tr("no permitido")}
    if recovery_boot():
        return {}
    try:
        st = stat(AUTOLOGIN_FILE)
        name = read_file(AUTOLOGIN_FILE).decode("utf-8").strip()
    except OSError:
        return {}
    if st.get("uid", 0) != 0 or st.get("perm", 0o644) & 0o022:
        klog("authd: %s no es de uid 0 o lo pueden escribir otros: se ignora" % AUTOLOGIN_FILE)
        return {}
    acc = users_load().get(name)
    if acc is None:
        return {}
    audit_log("sesion", "entrada automática: %s" % name, acc["uid"])
    return {"user": {"nombre": name, "uid": acc["uid"], "rol": acc["rol"], "casa": acc["casa"]}}


GUESTS = {}


def op_guest(msg, who):
    if "auth" not in who["caps"]:
        return {"error": tr("no permitido")}
    uid = UID_GUEST
    while uid in GUESTS:
        uid += 1
    home = "/home/.invitado-%d" % uid
    remove_tree(home)                       # restos de una sesión que no terminó bien
    try:
        mkdir_perm("/home", 0o755)
    except OSError:
        pass
    mkdir_perm(home, 0o700)
    chown(home, uid)
    GUESTS[uid] = home
    audit_log("sesion", "sesión de invitado (uid %d)" % uid, uid)
    return {"uid": uid, "casa": home}


def op_guest_end(msg, who):
    if "auth" not in who["caps"]:
        return {"error": tr("no permitido")}
    uid = msg.get("uid")
    home = GUESTS.pop(uid, None)
    if home is not None:
        remove_tree(home)
        audit_log("sesion_fin", "sesión de invitado terminada; datos borrados (uid %d)" % uid, uid)
    return {}


OPS = {"elevate": op_elevate, "verify": op_verify, "setup": op_setup, "passwd": op_passwd,
       "user_add": op_user_add, "user_del": op_user_del, "guest": op_guest,
       "guest_end": op_guest_end, "recover": op_recover, "autologin": op_autologin,
       "groups": op_groups, "group_add": op_group_add, "group_del": op_group_del,
       "group_member": op_group_member, "crypt": op_crypt, "crypt_on": op_crypt_on,
       "crypt_key": op_crypt_key}


def handle(msg, who):
    if type(msg) is not dict:
        return {"error": tr("petición no válida")}
    op = msg.get("op")
    try:
        if op == "users":
            return op_users()
        fn = OPS.get(op)
        if fn is not None:
            return fn(msg, who)
    except (OSError, ValueError) as e:
        return {"error": str(e)}
    return {"error": tr("operación desconocida")}


def main(argv):
    lst = chan_listen("auth")
    migrate()
    while True:
        try:
            fd, pid = chan_accept(lst)
        except OSError:
            continue
        try:
            who = peer(fd)
            msg = chan_recv(fd)
            chan_send(fd, handle(msg, who))
        except (OSError, EOFError):
            pass
        close(fd)
