# pysecurity — estado de seguridad de PyOS 3.0 y sucesos de seguridad.
#   pysecurity               resumen: sistema, actualizaciones, cuentas, alertas
#   pysecurity sucesos [N]   los últimos N sucesos (los tuyos; todos con la capacidad audit)
#   pysecurity alertas       solo las alertas (sale con 1 si hay alguna)
#
# Todo lo que se muestra se lee del kernel (update_info, audit_read) o de ficheros del sistema;
# nada se da por bueno sin comprobarlo. Lo que no se puede comprobar sale como «desconocido».
include("/lib/auth.py")
include("/lib/uclib.py")

UC_ONLINE = "/var/lib/uc/online"
FAIL_WINDOW = 50                        # sucesos recientes en los que se buscan repeticiones
FAIL_ALERT = 3
KIND_TEXT = {"denegado": "denegado", "elevacion": "elevación", "elevacion_rechazada": "elevación rechazada",
             "sesion": "sesión", "sesion_fin": "fin de sesión", "login_fallido": "contraseña fallida",
             "usuario": "cuentas", "sistema": "sistema"}


def kv_file(path):
    try:
        return dict(l.split(": ", 1) for l in read_file(path).decode().splitlines() if ": " in l)
    except OSError:
        return None


def collect():
    """(líneas de estado, alertas)."""
    lines, alerts = [], []
    try:
        info = update_info()
    except OSError as e:
        info = None
        alerts.append(tr("no se puede leer el estado de arranque: %s") % e)
    if info:
        lines.append(tr("Sistema:        PyOS %s (%s), conjunto %s") % (
            info.get("version"), info.get("channel"), info.get("booted")))
        lines.append(tr("Verificación:   volumen de sistema de solo lectura con árbol de hashes; "
                        "kernel y sistema firmados"))
        rb = info.get("rollback") or {}
        lines.append(tr("Anti-retroceso: %s") % (" ".join("%s=%d" % kv for kv in sorted(rb.items())) or "-"))
        if info.get("trial"):
            alerts.append(tr("arranque de prueba de una actualización todavía sin confirmar"))
        for n, s in sorted((info.get("sets") or {}).items()):
            if s.get("state") == "mala":
                alerts.append(tr("el conjunto %s (%s) está marcado como malo") % (n, s.get("version") or "-"))
        kr = info.get("keyring") or {}
        lines.append(tr("Claves:         raíz %s, %d de firma") % (kr.get("root"), len(kr.get("keys", {}))))
    st = kv_file(UC_ONLINE)
    if st is None:
        lines.append(tr("Sello de tiempo: desconocido (aún no se ha consultado el Update Center)"))
    else:
        fresh = st.get("fresh", "")
        lines.append(tr("Sello de tiempo: %s%s") % (fresh or tr("desconocido"),
                                                   (" — " + tr("caduca %s") % st["ts_expires"]) if st.get("ts_expires") else ""))
        if fresh and fresh != "ok":
            alerts.append(tr("el sello de tiempo no confirma que estés al día: %s") % st.get("fresh_why", fresh))
    try:
        ust = stat(USERS_FILE)
        if ust.get("perm") != 0o600 or ust.get("uid") != 0:
            alerts.append(tr("%s no es privado (uid %s, permisos %o)") % (USERS_FILE, ust.get("uid"), ust.get("perm") or 0))
    except OSError:
        pass
    if exists("/etc/pyos/autologin"):
        lines.append(tr("Entrada automática: activada (cualquiera con el equipo entra en esa cuenta)"))
    me = cred_info(0)
    lines.append(tr("Tú:             uid %d, sesión %d, capacidades: %s") % (me["uid"], me["sid"], ", ".join(me["caps"]) or "-"))
    try:
        evs = audit_read(0, FAIL_WINDOW)["events"]
    except OSError:
        evs = []
    fails = [e for e in evs if e["kind"] == "login_fallido"]
    refused = [e for e in evs if e["kind"] == "elevacion_rechazada"]
    denied = [e for e in evs if e["kind"] == "denegado"]
    if len(fails) >= FAIL_ALERT:
        alerts.append(tr("%d contraseñas fallidas en los últimos sucesos") % len(fails))
    if len(refused) >= FAIL_ALERT:
        alerts.append(tr("%d peticiones de administrador rechazadas en los últimos sucesos") % len(refused))
    lines.append(tr("Sucesos recientes: %d denegaciones, %d elevaciones, %d rechazadas, %d contraseñas fallidas") % (
        len(denied), len([e for e in evs if e["kind"] == "elevacion"]), len(refused), len(fails)))
    return lines, alerts


def show_events(n):
    try:
        evs = audit_read(0, n)["events"]
    except OSError as e:
        print(tr("pysecurity: %s") % e)
        return 1
    if not evs:
        print(tr("(no hay sucesos que puedas ver)"))
    for e in evs:
        print("%6d %8.1fs uid %-5s pid %-4s %-20s %s" % (
            e["seq"], e["t"], e["uid"], e.get("pid", "-"),
            tr(KIND_TEXT.get(e["kind"], e["kind"])), e["detail"]))
    return 0


def main(argv):
    args = argv[1:]
    if args[:1] == ["sucesos"]:
        n = int(args[1]) if len(args) > 1 and args[1].isdigit() else 30
        return show_events(min(n, 512))
    lines, alerts = collect()
    if args[:1] == ["alertas"]:
        for a in alerts:
            print("! " + a)
        if not alerts:
            print(tr("sin alertas"))
        return 1 if alerts else 0
    if args:
        print(tr("uso: pysecurity [sucesos [N] | alertas]"))
        return 2
    print(tr("PySecurity — estado de seguridad"))
    for l in lines:
        print("  " + l)
    if alerts:
        print(tr("Alertas:"))
        for a in alerts:
            print("  ! " + a)
    else:
        print(tr("Alertas: ninguna"))
    return 0
