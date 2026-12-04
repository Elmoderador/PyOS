# uc — Update Center (PyOS 2.0, SPEC_UC).
#   uc estado                        versión instalada, conjuntos A/B, claves, transacción
#   uc importar <paquete.ucb | ->    instala una actualización firmada (la deja en prueba)
#   uc buscar                        consulta las Releases de GitHub (en línea)
#   uc descargar                     descarga la versión nueva (reanudable)
#   uc instalar                      la descarga si hace falta y la instala (en prueba)
#   uc historial                     últimos eventos de actualización
#   uc volver                        el próximo arranque usa la versión anterior (si se puede)
#   uc info <paquete | ->            lee un paquete sin instalarlo
#   uc verificar <paquete | -> <key_id>=<pubkey hex>[:canal,canal]
# `importar` lo hace uc-lite (lee el paquete en flujo; no hace falta ucd, UC-62). El resto
# habla con ucd por el canal "uc" y, si no está en marcha, directamente con el kernel.
include("/lib/uclib.py")
include("/lib/ucnet.py")


def _when(t):
    if not t or not _num(t):
        return "nunca"
    ago = int(time()) - int(t)
    return tr("hace %d min") % (ago // 60) if ago < 7200 else tr("hace %d h") % (ago // 3600)


def ask(msg):
    try:
        fd = chan_connect("uc")
    except OSError:
        return None
    try:
        chan_send(fd, msg)
        return chan_recv(fd)
    finally:
        close(fd)


def estado():
    rep = ask({"op": "estado"})
    info = rep["info"] if rep and "info" in rep else update_info()
    describe(info, print)
    vals = conf_load()[0]
    try:
        r2 = _conf_ask({"op": "list", "prefix": "uc."})
        if r2 is not None:
            vals = r2["values"]
    except OSError:
        pass
    print(tr("automáticas:     %s (tipos %s)") % (vals.get("uc.auto", "?"), vals.get("uc.tipos", "?")))
    st = online_state()
    if st:
        print(tr("en línea:        última consulta %s, disponible %s") % (
            _when(st.get("last")), st.get("available", "-")))
        if st.get("fresh"):
            names = {"ok": tr("confirmada"), "oculta": tr("¡NO! el servidor esconde versiones"),
                     "sin_confirmar": tr("sin confirmar")}
            print(tr("última versión:  %s (%s)") % (names.get(st["fresh"], st["fresh"]),
                                                   st.get("fresh_why", "")))
    if rep is None:
        print(tr("(ucd no está en marcha: uc importar y uc volver siguen funcionando con uc-lite)"))
    return 0


def parse_key(text):
    kid, sep, rest = text.partition("=")
    hexkey, _, chans = rest.partition(":")
    if not sep or len(hexkey) != 64:
        raise ValueError(tr("clave: <key_id>=<64 hex>[:canal,canal]"))
    return {kid: (bytes.fromhex(hexkey), chans.split(",") if chans else ["stable"])}


def run_lite(args):
    try:
        pid = spawn("/sbin/uc-lite.py", ["uc-lite"] + args)
    except OSError as e:
        print(tr("uc: no se pudo lanzar uc-lite: %s") % e)
        return 1
    while True:
        got, status = waitpid(pid)
        if got == pid:
            return status


def info_cmd(argv):
    try:
        keys = parse_key(argv[3]) if argv[1] == "verificar" else None
    except ValueError as e:
        print("uc: %s" % e)
        return 2
    fd = STDIN if argv[2] == "-" else open(argv[2])
    try:
        res = ucb_scan(fd, keys)
    except (ValueError, OSError) as e:
        print(tr("uc: paquete rechazado: %s") % e)
        return 1
    m = res["manifest"]
    print(tr("PyOS %s (%s, tipo %s) · canal %s · desde %s · clave %s") % (
        m["version"], m["released"][:10], "+".join(m.get("kinds") or [m["type"]]), m["channel"],
        m["min_from"], m["key_id"]))
    for kr in res["keyrecs"]:
        print(tr("  registro de claves: %s (sin aplicar)") % kr)
    bad = 0
    for name, ok, why in res["checks"]:
        print("  %-10s %s  %s" % (name, "OK " if ok else tr("MAL"), why))
        bad += 0 if ok else 1
    if res["signature"] is not None:
        ok, why = res["signature"]
        print(tr("  firma      %s  %s") % ("OK " if ok else tr("MAL"), tr("verificada por el kernel") if ok else why))
        bad += 0 if ok else 1
    print("uc: %s" % (tr("paquete correcto") if not bad else tr("%d comprobaciones fallidas") % bad))
    return 0 if not bad else 1


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "estado"
    if cmd == "estado":
        return estado()
    if cmd == "historial":
        rep = ask({"op": "historial"})
        lines = rep["history"] if rep and "history" in rep else history_tail(50)
        for l in lines:
            print(l)
        if not lines:
            print(tr("(sin actualizaciones todavía)"))
        return 0
    if cmd == "importar" and len(argv) == 3:
        return run_lite(["importar", argv[2]])
    if cmd in ("buscar", "descargar") and len(argv) == 2:
        # 3.0: consultar y descargar lo hace ucd por cualquiera (no instala nada); elevado o sin
        # ucd, uc-lite directamente
        mine = _check(syscall(99, 0))           # cap_get
        rep = ask({"op": cmd}) if "update.stage" not in mine else None
        if rep is None:
            return run_lite([cmd])
        if "error" in rep:
            print(tr("uc: %s") % rep["error"])
            return 1
        write(STDOUT, rep.get("output", ""))
        st = rep.get("status")
        return st if type(st) is int else 0
    if cmd == "instalar" and len(argv) == 2:
        return run_lite([cmd])
    if cmd == "volver":
        rep = ask({"op": "volver"})
        if rep is None:
            return run_lite(["volver"])
        if "error" in rep:
            print(tr("uc: %s") % rep["error"])
            return 1
        if not rep["ok"]:
            print(tr("uc: no se puede volver: %s") % rep["result"])
            return 1
        print(tr("uc: el próximo arranque usará PyOS %s (conjunto %s). Reinicia: reboot")
              % (rep["result"]["version"], rep["result"]["set"]))
        return 0
    if cmd in ("info", "verificar") and len(argv) == (4 if cmd == "verificar" else 3):
        return info_cmd(argv)
    print(tr("uso: uc estado | buscar | descargar | instalar | importar <paquete|-> | historial |"))
    print(tr("     volver | info <paquete|-> |"))
    print(tr("     verificar <paquete|-> <key_id>=<pubkey hex>[:canales]"))
    return 2
