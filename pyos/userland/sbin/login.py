# /sbin/login — PyOS 3.0: inicio de sesión (Term y LOOK).
#
#   login                  pide usuario y contraseña en la consola y abre el intérprete
#   login --look           lo mismo en una pantalla gráfica y abre PyOS LOOK
#   login --recuperacion   (entrada «recuperación» del menú de arranque) antes de nada, ofrece
#                          una contraseña nueva para un administrador
#
# Cada sesión es una sesión del kernel nueva (newsid) con el uid de la cuenta y las capacidades
# de usuario; la consola pasa a ser solo suya (tty_claim). Al terminar, la consola vuelve a
# login, que lo registra y vuelve a preguntar. La contraseña la comprueba authd.
# Sin ninguna cuenta (primer arranque de 3.0) se crea la de administrador; si /root tiene datos
# de una 2.x, esa cuenta se queda con ellos. Con /etc/pyos/autologin (un solo usuario), entra
# sin preguntar y al terminar la sesión se apaga, como en la 2.x.
# Códigos de salida de LOOK: 0 = cerrar sesión; 2 = salir a PyOS Term (en la misma sesión);
# 5 = volver a empezar LOOK (idioma nuevo).
# 5.0.0: la primera cuenta deja elegir el idioma del sistema (F4; la BIOS lo sigue desde el
# próximo arranque); F3 muestra la contraseña mientras se escribe; el login propone el último
# usuario que entró (solo el nombre, en LAST_USER; nunca el invitado).
include("/lib/caps.py")
include("/lib/auth.py")
include("/lib/conf.py")
include("/lib/secureui.py")

LOOK_EXIT_TERM, LOOK_RESTART = 2, 5
LAST_USER = "/var/lib/login/ultimo"


def last_user():
    try:
        name = read_file(LAST_USER).decode("utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""
    return name if 0 < len(name) <= 32 and name == name.lower() and " " not in name else ""


def remember_user(name):
    try:
        if not exists("/var/lib/login"):
            mkdir("/var/lib/login")
        write_file(LAST_USER, (name + "\n").encode("utf-8"))
    except OSError:
        pass                                # no es imprescindible


def lang_action():
    """Barra de la primera cuenta para cambiar el idioma. Bilingüe: quien no lee el idioma
    actual tiene que encontrarla."""
    here = I18N_LANGS[i18n_lang()][0]
    word = tr("Idioma")
    label = "Language" if word == "Language" else word + " / Language"
    return ("f4", "F4 · %s: %s" % (label, here), "idioma")


def choose_language(screen):
    cur = i18n_lang()
    names = [I18N_LANGS[c][0] for c in I18N_ORDER]
    word = tr("Idioma")
    got = screen.ui.choose("PyOS · " + ("Language" if word == "Language" else word + " / Language"),
                           [tr("Elige el idioma del sistema (se puede cambiar en Ajustes).")],
                           names, I18N_ORDER.index(cur) if cur in I18N_ORDER else 0)
    if got is None or I18N_ORDER[got] == cur:
        return
    try:
        conf_set("sys.idioma", I18N_ORDER[got])
    except (OSError, ValueError) as e:
        screen.ui.notice(tr("No se pudo guardar: %s") % e)
        return
    i18n_init(lang=I18N_ORDER[got])


class Screen:
    """La pantalla de login: gráfica (dueña de la pantalla) o la consola."""

    def __init__(self, look):
        self.ui = None
        self.gfx = False
        if look:
            try:
                info = gfx_open()
                self.ui = GfxUI(info if type(info) is dict else {}, raw=True)
                self.gfx = True
            except OSError as e:
                print(tr("login: sin pantalla gráfica (%s); inicio de sesión en la consola") % e)
        if self.ui is None:
            self.ui = TtyUI(raw=True)

    def close(self):
        self.ui.close()
        if self.gfx:
            try:
                gfx_close()
            except OSError:
                pass


def has_user_data(path):
    """¿Hay algo en /root aparte de lo que trae una imagen nueva?"""
    try:
        return any(name not in (".profile",) for name, typ in listdir(path))
    except OSError:
        return False


def first_account(screen):
    keep = has_user_data("/root")
    while True:
        lines = [tr("Bienvenido a PyOS. Aún no hay ninguna cuenta."),
                 tr("Crea la cuenta de administrador: podrá aprobar los cambios del sistema.")]
        if keep:
            lines.append(tr("Tus ficheros de /root pasarán a esta cuenta."))
        got = screen.ui.ask(tr("PyOS · Primera cuenta"), lines,
                            [("user", tr("Nombre (minúsculas, sin espacios)"), False),
                             ("password", tr("Contraseña (mínimo %d caracteres)") % PASSWORD_MIN, True),
                             ("again", tr("Repite la contraseña"), True)],
                            [lang_action()], reveal=True)
        if got is None:
            continue                        # sin cuenta no se puede seguir
        if got.get("_accion") == "idioma":
            choose_language(screen)
            continue
        if got["password"] != got["again"]:
            screen.ui.notice(tr("Las contraseñas no coinciden."))
            continue
        msg = {"op": "setup", "user": got["user"], "password": got["password"]}
        if keep:
            msg["casa"] = "/root"
        r = auth_ask(msg)
        if "error" in r:
            screen.ui.notice(r["error"])
            continue
        remember_user(r["user"]["nombre"])
        if "sys.idioma" not in etc_conf():
            try:                            # 5.0.0: queda escrito; si no, init lo tomaría por un
                conf_set("sys.idioma", i18n_lang())     # sistema de antes y pondría castellano
            except (OSError, ValueError):
                pass
        return r["user"]


def ask_login(screen, guest_ok):
    lines = [tr("PyOS %s") % uname()[2]]
    acciones = []
    if guest_ok:
        lines.append(tr("Usuario «%s» sin contraseña: sesión de invitado (se borra al salir).")
                     % GUEST_NAME)
        # 3.1.0: la misma sesión de invitado, a una tecla (solo con sesion.invitado = si)
        acciones = [("f2", tr("F2 · ENTRAR COMO INVITADO (NO SE GUARDA NADA)"), "invitado")]
    prev = last_user()
    while True:
        got = screen.ui.ask(tr("PyOS · Iniciar sesión"), lines,
                            [("user", tr("Usuario"), False), ("password", tr("Contraseña"), True)],
                            acciones, {"user": prev} if prev else None, reveal=True)
        if got is None:
            continue
        if got.get("_accion") == "invitado" and guest_ok:
            got = {"user": GUEST_NAME, "password": ""}
        if got.get("user") == GUEST_NAME and guest_ok:
            r = auth_ask({"op": "guest"})
            if "error" in r:
                screen.ui.notice(r["error"])
                continue
            return {"nombre": GUEST_NAME, "uid": r["uid"], "rol": "invitado", "casa": r["casa"]}
        r = auth_ask({"op": "verify", "user": got["user"], "password": got["password"]})
        if "error" in r:
            screen.ui.notice(r["error"])
            continue
        remember_user(r["user"]["nombre"])
        return r["user"]


def recovery(screen):
    """Restablecer la contraseña de un administrador (acceso físico al equipo)."""
    r = auth_ask({"op": "users"})
    admins = [u["nombre"] for u in r.get("users", []) if u["rol"] == "admin"]
    if not admins:
        return
    lines = [tr("Modo recuperación: contraseña nueva para un administrador."),
             tr("Administradores: %s") % ", ".join(admins),
             tr("Esc: seguir sin cambiar nada.")]
    while True:
        got = screen.ui.ask(tr("PyOS · Recuperación"), lines,
                            [("user", tr("Administrador"), False),
                             ("password", tr("Contraseña nueva (mínimo %d caracteres)") % PASSWORD_MIN, True),
                             ("again", tr("Repite la contraseña"), True)], reveal=True)
        if got is None:
            return
        if got["password"] != got["again"]:
            screen.ui.notice(tr("Las contraseñas no coinciden."))
            continue
        r = auth_ask({"op": "recover", "user": got["user"], "password": got["password"]})
        if "error" in r:
            screen.ui.notice(r["error"])
            continue
        screen.ui.notice(tr("Contraseña cambiada. Ya puedes iniciar sesión."))
        return


def guest_allowed():
    return etc_conf().get("sesion.invitado", "no") == "si"


def run_session(user, prog, argv):
    """Lanza `prog` como `user` en una sesión nueva, le da la consola y espera."""
    me = cred_info(0)
    try:
        pid = spawn_as(prog, argv, user["uid"], USER_CAPS, fds={0: 0, 1: 1, 2: 2},
                       cwd=user["casa"], newsid=True, groups=groups_of(user["nombre"]))
    except OSError as e:
        print(tr("login: no se pudo abrir la sesión: %s") % e)
        return None
    tty_claim(pid)                          # newsid: la sesión del hijo es su propio pid
    audit_log("sesion", "sesión abierta: %s (uid %d) con %s" % (user["nombre"], user["uid"], prog),
              user["uid"])
    status = None
    while True:
        try:
            got, status = waitpid(pid)
        except OSError:
            break
        if got == pid:
            break
    tty_claim(me["sid"])
    return status


def session(user, look):
    if look and exists("/bin/look.py"):
        status = run_session(user, "/bin/look.py", ["look"])
        while status == LOOK_RESTART:
            status = run_session(user, "/bin/look.py", ["look"])
        if status != LOOK_EXIT_TERM:
            if status not in (0, None):
                print(tr("login: PyOS LOOK terminó con estado %s") % status)
            return
        print(tr("login: has salido de PyOS LOOK; sigues en tu sesión en PyOS Term."))
    print(tr("PyOS Term — 'help' lista las órdenes, 'pyos' la administración del sistema."))
    # 5.0.0: qué sistema es y en qué idioma (se cambia con «idioma»)
    print(tr("PyOS %s · %s · Tab completa órdenes y rutas; «idioma» cambia el idioma.") % (
        uname()[2], I18N_LANGS[i18n_lang()][0]))
    run_session(user, "/bin/sh.py", ["sh", "--usuario", user["nombre"]])


def main(argv):
    look = "--look" in argv
    me = cred_info(0)
    tty_claim(me["sid"])
    r = {}
    for i in range(100):                    # authd lo arranca svcd justo antes: dale 10 s
        r = auth_ask({"op": "autologin"})
        if "error" not in r:
            break
        sleep_ms(100)
    auto = r.get("user")
    if "--recuperacion" in argv:
        screen = Screen(False)
        try:
            recovery(screen)
        finally:
            screen.close()
        auto = None
    if auto is not None:
        session(auto, look)
        audit_log("sesion_fin", "sesión cerrada: %s" % auto["nombre"], auto["uid"])
        return 6                            # un solo usuario: al terminar la sesión, se apaga
    while True:
        screen = Screen(look)
        try:
            r = auth_ask({"op": "users"})
            if "error" in r:
                screen.ui.notice(tr("authd no responde: %s") % r["error"])
                sleep_ms(2000)
                continue
            if not r["users"]:
                user = first_account(screen)
            else:
                user = ask_login(screen, guest_allowed())
        finally:
            screen.close()
        session(user, look)
        if user.get("rol") == "invitado":
            auth_ask({"op": "guest_end", "uid": user["uid"]})
        audit_log("sesion_fin", "sesión cerrada: %s" % user["nombre"], user["uid"])
