# diag — diagnóstico del sistema (PyOS 2.0, G3).   diag [-o fichero]
# Comprueba: volumen de datos (fsck sin reparar), integridad COMPLETA del volumen de sistema
# (verity, bloque a bloque), conjuntos de arranque A/B y bootloader, almacén de claves, memoria,
# servicios, canales y los avisos y errores del log del kernel. Termina con estado 0 si todo
# está bien y 1 si hay problemas.
include("/lib/log.py")
include("/lib/fsck.py")
include("/lib/chan.py")
SYS_UPDATE_INFO, SYS_SYSTEM_VERIFY = 101, 111


def check_system(out, problems):
    try:
        r = _check(syscall(SYS_SYSTEM_VERIFY, 0))
    except OSError:
        out.append(tr("(sin volumen de sistema verificado)"))
        return
    total, bad, n = r["total"], list(r["bad"]), r["next"]
    while n < total:
        r = _check(syscall(SYS_SYSTEM_VERIFY, n))
        bad += r["bad"]
        n = r["next"]
    out.append(tr("verity: %d bloques comprobados, %d alterados") % (total, len(bad)))
    if bad:
        out.append(tr("bloques alterados: %s%s") % (", ".join(str(b) for b in bad[:20]),
                                                " ..." if len(bad) > 20 else ""))
        problems.append(tr("volumen de sistema con %d bloques alterados (reinstala o vuelve a la "
                        "otra versión: uc volver)") % len(bad))


def check_boot(out, problems):
    try:
        info = _check(syscall(SYS_UPDATE_INFO))
    except OSError:
        out.append(tr("(sin información de arranque)"))
        return
    if not info.get("available"):
        out.append(tr("(sistema sin formato de arranque v2)"))
        return
    out.append(tr("arrancado: conjunto %s, PyOS %s (%s)%s") % (
        info["booted"], info["version"], info["channel"],
        tr(", ARRANQUE DE PRUEBA") if info.get("trial") else ""))
    for n, s in sorted(info.get("sets", {}).items()):
        out.append(tr("conjunto %s: %s %s%s") % (n, s["state"], s["version"] or "-",
                                            " (activo)" if info.get("active") == n else ""))
    bl = info.get("bootloader")
    if bl:
        out.append(tr("bootloader: copia %s%s") % (bl["current"], tr(", en prueba %s") % bl["trial"]
                                              if bl["trial"] else ""))
    kr = info.get("keyring") or {}
    out.append(tr("claves: raíz %s, %d de firma, %d revocadas (registro %d)") % (
        kr.get("root"), len(kr.get("keys", {})), len(kr.get("revoked", [])), kr.get("seq", 0)))
    for e in info.get("keyring_errors", []):
        out.append(tr("almacén de claves: ") + e)
        problems.append(tr("almacén de claves: ") + e)
    if not kr.get("keys"):
        problems.append(tr("ninguna clave de firma en el almacén: no se pueden instalar actualizaciones"))


def section(out, title):
    out.append("")
    out.append("== " + title)


def main(argv):
    out, problems = [], []
    info = sysinfo()
    out.append(tr("PyOS %s · ABI %d · %d syscalls · %s") % (info["kernel"], info["abi"],
                                                       len(info["syscalls"]), uname()[4]))
    section(out, tr("sistema de archivos"))
    r = fsck_check()
    st = statfs()
    out.append(tr("bloques libres %d/%d · inodos libres %d/%d") % (
        st["free_blocks"], st["blocks"], st.get("free_inodes", 0), st.get("inodes", 0)))
    detail = ", ".join("%s=%d" % (k, v) for k, v in sorted(r.items()) if k != "errors" and v)
    out.append(tr("fsck: %s") % (tr("sin errores") if not r["errors"] else tr("%d errores (%s)") % (r["errors"], detail)))
    if r["errors"]:
        problems.append(tr("sistema de archivos con %d errores") % r["errors"])
    section(out, tr("volumen de sistema"))
    check_system(out, problems)
    section(out, tr("arranque y claves"))
    check_boot(out, problems)
    section(out, tr("memoria"))
    mem = {}
    for line in read_file("/proc/meminfo").decode().splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].endswith(":"):
            mem[parts[0][:-1]] = int(parts[1])
    total = mem.get("MemTotal", 0)
    free = mem.get("MemFree", 0)
    out.append(tr("libre %d kB de %d kB") % (free, total))
    if total and free * 10 < total:
        problems.append(tr("menos del 10 %% de memoria libre"))
    section(out, tr("servicios"))
    try:
        fd = chan_connect("svc")
        chan_send(fd, {"op": "status"})
        for s in chan_recv(fd)["services"]:
            out.append(tr("%-10s %-10s reinicios %d") % (s["name"], s["state"], s["restarts"]))
            if s["state"] == "fallido":
                problems.append(tr("servicio %s fallido") % s["name"])
        close(fd)
    except OSError:
        out.append(tr("(sin supervisor svcd)"))
    section(out, tr("canales"))
    chans = read_file("/proc/channels").decode().splitlines()
    out.extend(chans or ["(ninguno)"])
    section(out, tr("log del kernel: avisos y errores"))
    recs, _, lost = klog_read(0, 1024)
    bad = [r for r in recs if r["level"] in ("warn", "err")]
    errs = [r for r in bad if r["level"] == "err"]
    for r in bad[-10:]:
        out.append("%s %s" % (r["level"], klog_format(r)))
    out.append(tr("%d avisos, %d errores%s") % (len(bad) - len(errs), len(errs),
                                           tr(" (%d líneas perdidas)") % lost if lost else ""))
    if errs:
        problems.append(tr("%d errores en el log del kernel") % len(errs))
    section(out, tr("resultado"))
    out.append(tr("SIN PROBLEMAS") if not problems else tr("PROBLEMAS: %s") % "; ".join(problems))
    text = "\n".join(out) + "\n"
    if len(argv) == 3 and argv[1] == "-o":
        write_file(argv[2], text)
        print(tr("diag: informe en ") + argv[2])
    else:
        print(text, end="")
    return 0 if not problems else 1
