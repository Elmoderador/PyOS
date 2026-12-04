# /bin/look — PyOS LOOK, el entorno gráfico de PyOS (Desktop 2.0, LOOK_API 2).
# Códigos de salida: 0 normal, 2 volver a PyOS Term, 3 apagar, 4 reiniciar, 5 volver a abrir
# LOOK (cambio de idioma), 1 error.
WORKSPACE = "/etc/look.workspace"           # 2.x; en 3.0, ~/.look.workspace (workspace_path)
REOPEN = "/tmp/look.reabrir"
NOTE_TOPICS = ["notify.", "uc.", "sys.service.failed"]


def workspace_save(wm):
    """G8: disposición de las ventanas de apps internas, por escritorio."""
    lines = []
    for d, wins in enumerate(wm.desks):
        for w in wins:
            name = None
            for n, cls in RESTORABLE.items():
                if type(w) is cls:
                    name = n
            if name is not None and not w.minimized:
                arg = ""
                if name in ("Files", "Explorer", "Notes"):
                    try:
                        arg = w.path or ""
                    except AttributeError:
                        arg = ""
                lines.append("%d %s %d %d %d %d %s" % (d, name, w.x, w.y, w.w, w.h, arg or "-"))
    try:
        write_file(workspace_path(), "\n".join(lines) + "\n")
    except OSError:
        pass


def workspace_restore(wm):
    try:
        lines = read_file(workspace_path()).decode().splitlines()
    except OSError:
        return
    for l in lines[:24]:
        p = l.split(" ", 6)
        if len(p) != 7 or p[1] not in RESTORABLE:
            continue
        try:
            d, x, y, w, h = int(p[0]), int(p[2]), int(p[3]), int(p[4]), int(p[5])
            cls = RESTORABLE[p[1]]
            win = cls(p[6]) if p[6] != "-" and p[1] in ("Files", "Explorer", "Notes") else cls()
        except Exception:
            continue
        cur = wm.desk
        wm.desk, wm.wins = d % DESKS, wm.desks[d % DESKS]
        wm.add(win, x, y)
        win.w, win.h = max(win.min_w, min(w, wm.W)), max(win.min_h, min(h, wm.H))
        win.on_resize()
        wm.desk, wm.wins = cur, wm.desks[cur]


def pending_update():
    """Si el Update Center ya encontró una versión nueva (p. ej. mientras se usaba Term), los
    datos para el aviso; si no, None."""
    try:
        st = dict(l.split(": ", 1) for l in read_file("/var/lib/uc/online").decode().splitlines()
                  if ": " in l)
    except (OSError, ValueError):
        return None
    tag = st.get("available", "-")
    if not tag.startswith("v"):
        return None
    try:
        info = syscall(101)                     # update_info: versión arrancada y conjuntos
    except Exception:
        info = {}
    if type(info) is not dict:
        info = {}
    ver = tag[1:]
    for n, s in (info.get("sets") or {}).items():
        if s.get("version") == ver:
            return None                         # ya instalada (o esperando reinicio)
    data = {"version": ver, "tag": tag, "actual": info.get("version")}
    try:
        kinds = []
        for l in read_file("/var/lib/uc/cache/%s/manifest" % tag).decode().splitlines():
            if l.startswith("type: "):
                kinds += l[6:].strip().split("+")
            elif l.startswith("component: "):
                # 3.0: los tipos reales de cada componente (un manifiesto antiguo con
                # "type: P" y un componente change=S trae seguridad: que se vea)
                for a in l.split():
                    if a.startswith("change=") and a != "change=none":
                        kinds += a[7:].split("+")
        if kinds:
            data["tipo"] = "+".join(k for k in ("U", "P", "S") if k in kinds)
    except OSError:
        pass
    return data


def workspace_path():
    """3.0: las ventanas abiertas se recuerdan por cuenta."""
    return home_dir() + "/.look.workspace"


def load_plugins():
    """Carga las aplicaciones de terceros. Un plugin roto no impide arrancar LOOK."""
    try:
        names = sorted(n for n, t in listdir(APPS_DIR) if t != "dir" and n.endswith(".py"))
    except OSError:
        return
    for n in names:
        before = len(LOOK_APPS)
        try:
            include(APPS_DIR + "/" + n)
        except Exception as e:
            del LOOK_APPS[before:]
            PLUGIN_ERRORS.append("%s: %r" % (n, e))


def main(argv):
    t_start = uptime_ms()
    i18n_init(["look", "sistema"])          # antes de cargar nada: hay textos en constantes
    include("/lib/look/icons.py")
    include("/lib/look/core.py")
    include("/lib/look/fondos.py")
    include("/lib/look/apps.py")
    include("/lib/look/web.py")
    include("/lib/look/apps2.py")
    include("/lib/look/games.py")
    include("/lib/chan.py")
    include("/lib/conf.py")
    include("/lib/events.py")
    include("/lib/sysmon.py")
    include("/lib/look/apps3.py")
    load_plugins()
    t_loaded = uptime_ms()
    load_settings()                         # la escala y el cursor se piden al abrir
    try:
        info = gfx_open({"zoom": SETTINGS.get("zoom", "1"), "cursor": int(SETTINGS.get("cursor", "1"))})
    except OSError as e:
        print(tr("look: no se puede usar la pantalla gráfica: %s") % e)
        try:
            print(read_file("/proc/gfx").decode(), end="")
        except OSError:
            pass
        return 1
    signal(SIGINT, "ignore")
    ttyctl("raw", "nosig")          # Ctrl+C llega a LOOK como tecla (copiar / interrumpir)
    setfg([getpid()])
    code = 1
    wm = None
    try:
        load_settings()
        wm = WM(info)
        wm.icons = desktop_icons(wm)
        wm.server = DesktopServer(wm)
        try:
            wm.bus = ev_connect()
            set_nonblock(wm.bus)
            ev_subscribe(wm.bus, NOTE_TOPICS)
        except OSError:
            wm.bus = None
        reopen = exists(REOPEN)
        if reopen:
            try:
                unlink(REOPEN)
            except OSError:
                pass
        if (SETTINGS.get("espacio") == "si" or reopen) and "--sin-espacio" not in argv:
            workspace_restore(wm)
        try:
            wm.switch_desk(int(SETTINGS.get("desk", "0")))
        except ValueError:
            pass
        upd = pending_update()
        if upd is not None:
            wm.update_data = upd
            wm.notes.append(("uc.update.available", update_note(upd)))
            if acc("avisos_tranquilos"):
                wm.unread += 1
            else:
                show_update(wm, upd)
        if PLUGIN_ERRORS:
            wm.message(tr("Aplicaciones de terceros"),
                       tr("No se pudieron cargar:\n") + "\n".join(PLUGIN_ERRORS))
        if not info.get("mouse"):
            wm.notice = tr("sin ratón: Super/F1 menú, flechas e Intro")
        if "--demo" in argv:
            wm.add(About())
            wm.add(Files("/"))
            wm.add(Terminal())
        wm.t_start, wm.t_loaded = t_start, t_loaded
        code = wm.run()
        workspace_save(wm)
        if code == 5:                       # se vuelve a abrir: que recupere las ventanas
            try:
                write_file(REOPEN, "1\n")
            except OSError:
                pass
        save_settings()
    finally:
        if wm is not None:
            for w in list(wm.all_wins()):
                try:
                    w.on_close()
                except Exception:
                    pass
        gfx_close()
        ttyctl("raw", False)
    if code == 3:
        sync()
        reboot("poweroff")
    elif code == 4:
        sync()
        reboot("reboot")
    return code
