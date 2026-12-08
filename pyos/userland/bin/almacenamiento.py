# almacenamiento — estado del almacenamiento de PyOS 4.0 (PyStorage) y cuotas por usuario.
#   almacenamiento                     volúmenes, inodos, caché sucia, cifrado y cuotas
#   almacenamiento cuota <uid> <MiB>   pone una cuota al usuario uid (necesita fs.admin)
#   almacenamiento cuota <uid> quitar  la quita
# Las cuotas viven en el kernel (en memoria) y en /etc/pyos/quotas, que el kernel lee al
# arrancar. Todo lo que se muestra se lee del kernel en el momento (statfs, quota_get,
# vol_info, /proc/meminfo).
SYS_VOL_INFO = 124              # SYS_STATFS, SYS_QUOTA_SET y SYS_QUOTA_GET vienen de libpy
QUOTAS = "/etc/pyos/quotas"
BLOCK = 4096


def mib(blocks):
    return blocks * BLOCK >> 20


def report():
    for path in ("/", "/bin"):
        try:
            st = _check(syscall(SYS_STATFS, path))
        except OSError as e:
            print(tr("%-5s no disponible: %s") % (path, e))
            continue
        used = st["blocks"] - st["free_blocks"]
        print(tr("%-5s %-8s %5d de %5d MiB usados (%d %%) · inodos libres %d de %d%s") % (
            path, st.get("volume", "?"), mib(used), mib(st["blocks"]), used * 100 // max(1, st["blocks"]),
            st.get("free_inodes", 0), st.get("inodes", 0), tr(" · solo lectura") if st.get("readonly") else ""))
    try:
        mem = read_file("/proc/meminfo").decode()
        dirty = [l.split()[1] for l in mem.splitlines() if l.startswith("Dirty:")]
        print(tr("Caché de bloques: %s kB pendientes de escribir") % (dirty[0] if dirty else "?"))
    except OSError:
        pass
    v = _check(syscall(SYS_VOL_INFO))
    print(tr("Cifrado del volumen de datos: %s") % v.get("state", "?") +
          (" (%s)" % v["cipher"] if v.get("cipher") else ""))
    print(tr("Diario (journal): no (PyFS 1; cada escritura de metadatos va directa al disco)"))
    q = _check(syscall(SYS_QUOTA_GET))
    if not q:
        print(tr("Cuotas: ninguna"))
    for uid in sorted(q):
        used, lim = q[uid]
        print(tr("Cuota uid %-5d %5d MiB de %s") % (uid, mib(used), (tr("%d MiB") % mib(lim)) if lim is not None
                                                     else tr("sin límite")))
    return 0


def save(uid, value):
    lines = []
    try:
        lines = [l for l in read_file(QUOTAS).decode().splitlines()
                 if l.split("#", 1)[0].split()[:1] != [str(uid)]]
    except OSError:
        lines = ["# Cuotas del volumen de datos: <uid> <MiB>. La orden `almacenamiento cuota` lo mantiene."]
    if value is not None:
        lines.append("%d %d" % (uid, value))
    write_file(QUOTAS, "\n".join(lines) + "\n")


def main(argv):
    if len(argv) == 1:
        return report()
    if len(argv) == 4 and argv[1] == "cuota" and argv[2].isdigit() and (argv[3].isdigit() or argv[3] == "quitar"):
        uid = int(argv[2])
        value = None if argv[3] == "quitar" else int(argv[3])
        try:
            _check(syscall(SYS_QUOTA_SET, uid, value))
            save(uid, value)
        except OSError as e:
            print(tr("almacenamiento: %s") % e)
            return 1
        print(tr("almacenamiento: cuota del uid %d: %s") % (uid, tr("quitada") if value is None else
                                                            tr("%d MiB") % value))
        return 0
    print(tr("uso: almacenamiento [cuota <uid> <MiB>|quitar]"))
    return 2
