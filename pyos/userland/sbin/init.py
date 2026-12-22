# /sbin/init — PID 1. Lee el modo de arranque (mode=term|look) de /proc/cmdline,
# arranca los servicios habilitados, lanza la interfaz y apaga al terminar ésta.
# 2.0: la interfaz (LOOK, shell) recibe las capacidades de usuario, sin update.*; init es el
# único con update.commit (D17).
# Arranque de prueba de una actualización (UC): init lo confirma (update_commit) cuando todos
# los servicios esenciales llevan la ventana de estabilidad (60 s; uc.stable=<s> en la línea del
# kernel) en marcha sin reiniciarse. Si no llega, el watchdog del kernel reinicia y el
# bootloader acaba volviendo a la versión anterior; entonces init restaura /etc (D16).
include("/lib/caps.py")
include("/lib/uclib.py")
include("/lib/chan.py")
include("/lib/conf.py")

STATE = {"pending": False, "stable_ms": 60000, "next": 0}


def svc_health():
    try:
        fd = chan_connect("svc")
    except OSError:
        return None
    try:
        chan_send(fd, {"op": "health"})
        return chan_recv(fd)
    except (OSError, EOFError):
        return None
    finally:
        close(fd)


def uc_boot_checks(args):
    """Al arrancar: ¿es un arranque de prueba? ¿hubo una vuelta atrás que deshacer en /etc?"""
    try:
        info = update_info()
    except OSError:
        return
    if not info.get("available"):
        return
    try:
        STATE["stable_ms"] = int(float(args.get("uc.stable", "60")) * 1000)
    except ValueError:
        pass
    meta = snapshot_meta()
    if info.get("trial"):
        trial_snapshot(info, meta)
        STATE["pending"] = True
        print(("init: TRIAL boot of PyOS %s: it will be confirmed once the essential "
              "services have run for %d s") % (info.get("version"), STATE["stable_ms"] // 1000))
        return
    if meta is None:
        return
    sets = info.get("sets") or {}
    tgt = sets.get(meta.get("target"), {})
    if info.get("version") == meta.get("from") and info.get("booted") != meta.get("target") \
            and tgt.get("state") == "mala":
        snapshot_restore()
        history_add(meta.get("to"), meta.get("from"), info.get("channel"), [], "vuelta-atras",
                    "la versión %s no se confirmó; /etc restaurado" % meta.get("to"))
        print(("init: the update to %s was never confirmed: went back to %s and restored "
              "/etc") % (meta.get("to"), meta.get("from")))
    elif info.get("booted") == meta.get("target") or tgt.get("state") != "probando":
        snapshot_drop()


def trial_snapshot(info, meta):
    """3.0 (D16): la copia de /etc la hace init al empezar el arranque de prueba, antes de que nada
    la cambie; la de la 2.x la hacía uc al instalar, sin dueños ni permisos. Si ya hay una para
    esta prueba (otro intento, o la de una 2.x que actualiza a esta versión), se queda."""
    sets = info.get("sets") or {}
    if meta is not None and meta.get("to") == info.get("version") \
            and meta.get("target") == info.get("booted"):
        if exists(LEGACY_SNAPSHOT + "/meta"):
            try:                        # la de la 2.x: que no la lea nadie más que root
                _check(syscall(SYS_CHOWN, LEGACY_SNAPSHOT, 0))
                _check(syscall(SYS_CHMOD, LEGACY_SNAPSHOT, 0o700))
            except OSError:
                pass
        return
    frm = [s.get("version") for n, s in sets.items() if n != info.get("booted")]
    try:
        snapshot_etc(frm[0] if frm else "?", info.get("version"), info.get("booted"))
    except OSError as e:
        print(("init: could not save the /etc copy for the trial: %s") % e)


def uc_tick():
    """Llamada periódica mientras haya un arranque de prueba sin confirmar."""
    if not STATE["pending"] or uptime_ms() < STATE["next"]:
        return
    STATE["next"] = uptime_ms() + 1000
    h = svc_health()
    if h is None or not h.get("healthy") or h.get("stable_ms", 0) < STATE["stable_ms"]:
        return
    try:
        r = update_commit()
    except OSError as e:
        print(("init: could not confirm the boot: %s") % e)
        STATE["pending"] = False
        return
    STATE["pending"] = False
    if r.get("committed"):
        snapshot_drop()
        history_add(None, r.get("version"), None, [], "confirmado", "servicios esenciales sanos")
        print(("init: update confirmed: PyOS %s is now the good version") % r.get("version"))


def wait_for(pid):
    """waitpid que sigue atendiendo la confirmación de un arranque de prueba."""
    while True:
        try:
            got, status = waitpid(-1, STATE["pending"])
        except OSError:
            return None
        if got == pid:
            return status
        if got == 0:
            uc_tick()
            sleep_ms(200)

def cmdline_args():
    args = {}
    try:
        for tok in read_file("/proc/cmdline").decode().split():
            if "=" in tok:
                k, v = tok.split("=", 1)
                args[k] = v
    except OSError:
        pass
    return args


def run_and_wait(path, argv, cwd="/", caps=None):
    try:
        pid = spawn_caps(path, argv, cwd=cwd, caps=caps)
    except OSError as e:
        print(("init: could not start %s: %s") % (path, e))
        return None
    return wait_for(pid)


def motd():
    """/etc/motd con sus frases traducidas (el dibujo se queda como está; si el
    administrador lo ha cambiado, sus líneas salen tal cual)."""
    text = read_file("/etc/motd").decode()
    if i18n_lang() != "es-ES":
        for phrase, local in (("PyOS — kernel 100% Python", tr("PyOS — kernel 100% Python")),
                              ("procesos sobre la CPU virtual PVM", tr("procesos sobre la CPU virtual PVM")),
                              ("'help' para ver órdenes", tr("'help' para ver órdenes")),
                              ("Ctrl+Alt+Supr: pantalla segura", tr("Ctrl+Alt+Supr: pantalla segura"))):
            text = text.replace(phrase, local)
    return text


def keyboard_access():
    """Teclas fijas y teclado lento (Accesibilidad) desde el primer momento, también en Term."""
    vals = etc_conf()
    opts = {"fijas": vals.get("acc.teclas_fijas") == "si", "lento": vals.get("acc.teclado_lento") == "si"}
    if opts["fijas"] or opts["lento"]:
        try:
            kbdopts(opts)
        except OSError:
            pass                                # sin teclado PS/2 (consola serie)


# Lo que recibe login: puede cambiar de usuario (auth), usar la pantalla antes de que haya sesión
# (display) y dar a cada sesión las capacidades de usuario.
LOGIN_CAPS = ["auth", "display"] + USER_CAPS


def keep_old_language():
    """5.0.0: sin sys.idioma, PyOS sale en inglés. Un sistema que ya tenía cuentas (o datos en
    /root, de la 2.x) y nunca eligió idioma salía en castellano (el valor por defecto hasta la 4.0.0): se le deja en castellano
    para que actualizar no le cambie el idioma. Un disco nuevo no tiene cuentas: inglés, y la
    primera cuenta deja elegir (F4)."""
    if exists(CONF_REDO):
        return False                                # un corte dejó /etc/pyos.conf a medias: que
                                                    # confd lo termine primero (se repite tras svc boot)
    if "sys.idioma" in etc_conf():
        return True
    old = exists("/etc/pyos/users") or exists("/etc/pyos/users.nuevo")
    if not old:                                     # una 2.x no tenía cuentas: sus datos en /root
        try:
            old = any(n != ".profile" for n, t in listdir("/root"))   # como login.has_user_data
        except OSError:
            old = False
    if not old:
        return True
    try:
        conf_set("sys.idioma", "es-ES")             # sin confd: conf_set escribe el fichero
    except (OSError, ValueError) as e:
        print("init: could not keep the previous language (es-ES): %s" % e)
        return True
    print("init: no system language set on an existing system: keeping es-ES (default up to 4.0.0)")
    i18n_init(lang="es-ES")
    return True


def main(argv):
    args = cmdline_args()
    mode = args.get("mode", "term")
    uc_boot_checks(args)
    lang_done = keep_old_language()
    keyboard_access()
    try:
        print(motd(), end="")
    except OSError:
        pass
    if exists("/sbin/pkg.py") and (exists("/var/pkg/tx/journal") or exists("/var/pkg/tx/journal.tmp")):
        run_and_wait("/sbin/pkg.py", ["pkg", "recuperar"])     # 3.0: lo cortado lo termina init
    if exists("/sbin/svc.py"):
        run_and_wait("/sbin/svc.py", ["svc", "boot"])
    if not lang_done:
        keep_old_language()                         # confd ya terminó la escritura cortada
    login = ["login"]
    if mode == "recuperacion":
        login.append("--recuperacion")
    if mode == "look":
        if exists("/bin/look.py"):
            login.append("--look")
        else:
            print(tr("init: PyOS LOOK no está instalado en este sistema."))
            print(tr("      Arrancando PyOS Term. Instálalo con: pkg install look"))
    # 3.0 (D19/D20): toda sesión pasa por login. Si login cae, se vuelve a lanzar; nunca se abre
    # un intérprete sin cuenta.
    fails = 0
    while True:
        t0 = uptime_ms()
        status = run_and_wait("/sbin/login.py", login, "/", LOGIN_CAPS)
        if status == 6:
            break
        fails = fails + 1 if uptime_ms() - t0 < 5000 else 0
        print(("init: login exited (status %s); starting it again") % status)
        if fails >= 3:
            login = [a for a in login if a != "--look"]   # la pantalla gráfica puede ser el problema
            sleep_ms(2000)
    print(("init: the interface exited, powering off"))
    sync()
    reboot("poweroff")
    while True:
        sleep_ms(1000)
