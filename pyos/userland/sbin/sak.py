# /sbin/sak.py — PyOS 3.0: pantalla segura (tecla de atención segura, Ctrl+Alt+Supr).
#
# Solo la lanza el kernel, al pulsar Ctrl+Alt+Supr, y antes de que corra nada más le da el
# teclado y la pantalla (modo seguro): ningún otro proceso puede leer lo que se teclea aquí ni
# dibujar o escribir encima. Por eso sirve para comprobar que hablas con PyOS: si algo te pedía
# la contraseña y no era una petición de authd (que, con Ctrl+Alt+Supr, se marca como
# comprobada) ni esta pantalla, era falso.
#   argv: [ruta, sid de la sesión que tiene la consola, uid de esa sesión (-1: ninguna)]
# Opciones: volver, bloquear (pide la contraseña de la sesión), cerrar la sesión (termina todos
# sus procesos), reiniciar y apagar.
include("/lib/auth.py")
include("/lib/secureui.py")

FAIL_DELAY_MS = 1500


def open_ui():
    try:
        info = secure_begin("gfx")
        return GfxUI(info if type(info) is dict else {})
    except OSError:
        secure_begin("tty")
        return TtyUI()


def session_procs(sid):
    """Procesos de la sesión `sid` (por /proc/<pid>/status)."""
    out = []
    for name, kind in listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            st = read_file("/proc/%s/status" % name).decode("utf-8", "replace")
        except OSError:
            continue
        for line in st.splitlines():
            if line.startswith("Sid:") and line.split()[-1] == str(sid):
                out.append(int(name))
    return out


def end_session(sid):
    me = getpid()
    pids = [p for p in session_procs(sid) if p != me]
    for pid in pids:
        try:
            kill(pid, 9)
        except OSError:
            pass
    audit_log("sesion_fin", "pantalla segura: sesión %d cerrada (%d procesos)" % (sid, len(pids)), 0)


def lock(ui, name, acc):
    """Bloqueada hasta que se escriba la contraseña de la sesión. Esc no la cierra."""
    while True:
        got = ui.ask(tr("PyOS · Sesión bloqueada"),
                     [tr("Sesión de %s bloqueada.") % name], [("password", tr("Contraseña de %s") % name, True)])
        if got is not None and password_check(got["password"], acc["hash"]):
            return
        if got is not None:
            audit_log("login_fallido", "pantalla segura: contraseña incorrecta al desbloquear (%s)" % name,
                      acc["uid"])
            ui.notice(tr("Contraseña incorrecta."))
            sleep_ms(FAIL_DELAY_MS)


def main(argv):
    sid = int(argv[1]) if len(argv) > 1 and argv[1].lstrip("-").isdigit() else 0
    uid = int(argv[2]) if len(argv) > 2 and argv[2].lstrip("-").isdigit() else -1
    name, acc = None, None
    if uid >= 0:
        for n, u in users_load().items():
            if u["uid"] == uid:
                name, acc = n, u
    lines = [tr("Has pulsado Ctrl+Alt+Supr. Esta pantalla es de PyOS:"),
             tr("ningún programa puede imitarla ni leer lo que escribes aquí."),
             tr("Si algo te pedía la contraseña sin la marca «comprobada», era falso."), ""]
    if sid and uid >= 0:
        lines.append(tr("Sesión en esta pantalla: %s (uid %d)") % (name or "?", uid))
        opts = [("1", tr("Volver")), ("2", tr("Bloquear")), ("3", tr("Cerrar la sesión")),
                ("4", tr("Reiniciar")), ("5", tr("Apagar"))]
    else:
        lines.append(tr("No hay ninguna sesión abierta en esta pantalla."))
        opts = [("1", tr("Volver")), ("4", tr("Reiniciar")), ("5", tr("Apagar"))]
    lines.append("   ".join("%s %s" % o for o in opts))
    try:
        ui = open_ui()
    except OSError as e:
        klog("sak: no se puede abrir la pantalla segura: %s" % e)
        return 1
    try:
        while True:
            got = ui.ask(tr("PyOS · Pantalla segura"), lines, [("op", tr("Elige una opción"), False)])
            op = "1" if got is None else got["op"].strip()
            if op == "1":
                return 0
            valid = [o[0] for o in opts]
            if op not in valid:
                ui.notice(tr("Opción no válida."))
                continue
            if op == "2":
                if acc is None:
                    ui.notice(tr("No se puede bloquear: cuenta desconocida."))
                    continue
                lock(ui, name, acc)
                return 0
            if op == "3":
                end_session(sid)
                return 0
            if op in ("4", "5"):
                audit_log("sistema", "pantalla segura: %s" % ("reinicio" if op == "4" else "apagado"), 0)
                reboot("reboot" if op == "4" else "poweroff")
                return 0
    finally:
        ui.close()
        try:
            secure_end()
        except OSError:
            pass
