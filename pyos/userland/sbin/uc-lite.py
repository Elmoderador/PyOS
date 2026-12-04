# /sbin/uc-lite — instalar una actualización firmada SIN ucd (SPEC_UC UC-62, §8.3).
#   uc-lite importar <paquete.ucb | ->   verifica (el kernel) y deja la versión en prueba
#   uc-lite volver                       el próximo arranque usa la otra versión buena
#   uc-lite estado
#   uc-lite buscar [-f]          consulta las Releases de GitHub (vía en línea, D3)
#   uc-lite descargar            descarga la versión nueva a /var/lib/uc/cache (reanudable)
#   uc-lite instalar             descarga si hace falta e instala (la deja en prueba)
#   uc-lite auto                 política uc.auto / uc.tipos (lo lanza ucd periódicamente)
# Tiene la capacidad update.stage por ser un programa del volumen de sistema listado en
# /lib/pyos/filecaps. No puede confirmar arranques (eso es solo de init, D17).
include("/lib/uclib.py")
include("/lib/ucnet.py")
include("/lib/events.py")


def notify(topic, data):
    try:
        bus = ev_connect()
        why = ev_publish_wait(bus, topic, data)
        close(bus)
        if why:
            print(tr("uc: aviso no publicado: %s") % why)
    except OSError:
        pass


def show(cand, m):
    d = cache_dir(cand["tag"])
    print(tr("uc: disponible PyOS %s (canal %s, tipo %s, publicada %s); firma verificada") % (
        m["version"], m["channel"], "+".join(release_kinds(m)), m["released"][:10]))
    if "S" in release_kinds(m):
        print(tr("uc: trae correcciones de seguridad"))
    for comp in m["order"]:
        c = m["components"][comp]
        print(tr("      %-10s %-9s cambio %-4s %d bytes") % (comp, c["version"], c["change"], c["size"]))
    try:
        lines = read_file(d + "/changelog").decode("utf-8", "replace").splitlines()
    except OSError:
        lines = []
    for l in lines[:15]:
        print("    | " + l)
    if len(lines) > 15:
        print(tr("    | ... (%d líneas más)") % (len(lines) - 15))


def online(cmd, force):
    """buscar / descargar / instalar / auto. Devuelve el estado de salida."""
    vals = conf_load()[0]
    auto = vals.get("uc.auto", "descargar")
    if cmd == "auto" and auto == "no":
        return 0
    info = update_info()
    if not info.get("available"):
        print(tr("uc: este sistema no tiene Update Center (imagen sin zona de arranque 2.0)"))
        return 1
    if info.get("trial"):
        print(tr("uc: el arranque actual es de prueba y no está confirmado; se busca después"))
        return 0
    try:
        cand, m = find_update(print, force=(cmd != "auto") or force)
    except RateLimited as e:
        print(tr("uc: GitHub limita las consultas; se podrá volver a consultar en %d s") % e.args[0])
        return 1 if cmd != "auto" else 0
    except (HTTPError, TLSError, JsonError, OSError) as e:
        print(tr("uc: sin conexión con la fuente de actualizaciones: %s") % e)
        print(tr("    (sin red: descarga el paquete .ucb de la Release e impórtalo con 'uc importar')"))
        return 1
    except ValueError as e:
        print("uc: %s" % e)
        history_add(info.get("version"), "?", info.get("channel"), [], "rechazado", str(e))
        notify("uc.update.failed", {"detail": str(e)})
        return 1
    if cand is None:
        if cmd != "auto":
            print(tr("uc: PyOS %s está al día") % info.get("version"))
        return 0
    show(cand, m)
    allowed = changes_allowed(m, vals.get("uc.tipos", "S,P"))
    about = {"version": m["version"], "tipo": "+".join(release_kinds(m)), "tag": cand["tag"],
             "actual": info.get("version")}      # para el aviso de LOOK (qué es y qué trae)
    if cmd == "buscar" or (cmd == "auto" and auto not in ("descargar", "instalar")):
        notify("uc.update.available", about)
        return 0
    try:
        download(cand, m, print)
        if cmd == "descargar" or (cmd == "auto" and (auto != "instalar" or not allowed)):
            print(tr("uc: PyOS %s descargada; instálala con: uc instalar") % m["version"])
            about["estado"] = "descargada" if allowed else "confirmar"
            notify("uc.update.available", about)
            return 0
        res = install_cached(cand["tag"], print)
    except (HTTPError, TLSError, OSError) as e:
        print(tr("uc: descarga interrumpida: %s (se reanudará en el próximo intento)") % e)
        return 1
    except ValueError as e:
        print(tr("uc: actualización rechazada: %s") % e)
        return 1
    print(tr("uc: PyOS %s preparado en el conjunto %s. Reinicia para probarlo (reboot):")
          % (res["version"], res["target"]))
    print(tr("    si no arranca bien, el sistema vuelve solo a la versión anterior."))
    notify("uc.reboot.required", {"version": res["version"]})     # UC-43: nunca reinicia solo
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "estado"
    if cmd == "estado":
        describe(update_info(), print)
        return 0
    if cmd == "volver":
        ok, why = update_rollback()
        if not ok:
            print(tr("uc-lite: no se puede volver: %s") % why)
            history_add(update_info().get("version"), "?", None, [], "volver-rechazado", why)
            return 1
        history_add(update_info().get("version"), why["version"], None, [], "volver",
                    "conjunto " + why["set"])
        print(tr("uc-lite: el próximo arranque usará PyOS %s (conjunto %s). Reinicia: reboot")
              % (why["version"], why["set"]))
        return 0
    if cmd == "importar" and len(argv) == 3:
        try:
            fd = STDIN if argv[2] == "-" else open(argv[2])
        except OSError as e:
            print(tr("uc-lite: %s: %s") % (argv[2], e))
            return 1
        try:
            res = install_ucb(fd, print)
        except ValueError as e:
            print(tr("uc-lite: actualización rechazada: %s") % e)
            return 1
        except OSError as e:
            print(tr("uc-lite: error: %s") % e)
            return 1
        print(tr("uc-lite: PyOS %s preparado en el conjunto %s. Reinicia para probarlo (reboot):")
              % (res["version"], res["target"]))
        print(tr("         si no arranca bien, el sistema vuelve solo a la versión anterior."))
        return 0
    if cmd in ("buscar", "descargar", "instalar", "auto"):
        return online(cmd, "-f" in argv)
    print(tr("uso: uc-lite estado | importar <paquete.ucb|-> | volver | buscar [-f] | descargar |"))
    print(tr("     instalar | auto"))
    return 2
