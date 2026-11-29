# /sbin/logd — servicio: copia el log del kernel a /var/log/kernel.log (mismo texto que dmesg).
# PyOS 2.0: sigue los registros por número de secuencia (klog_read), así que no repite ni
# se salta líneas; si el anillo del kernel dio la vuelta antes de leerlo, lo anota. Rota el
# fichero al pasar de MAX_BYTES (kernel.log -> kernel.log.1, se guarda una copia).
include("/lib/log.py")

LOG = "/var/log/kernel.log"
MAX_BYTES = 256 * 1024


def rotate():
    try:
        if stat(LOG)["size"] < MAX_BYTES:
            return
    except OSError:
        return
    try:
        unlink(LOG + ".1")
    except OSError:
        pass
    rename(LOG, LOG + ".1")


def main(argv):
    since = 0
    while True:
        recs, since2, lost = klog_read(since, 512)
        if recs or lost:
            text = ""
            if lost:
                text += tr("[logd] %d líneas del kernel se perdieron antes de copiarse\n") % lost
            text += "".join(klog_format(r) + "\n" for r in recs)
            rotate()
            write_file(LOG, text, append=True)
            since = since2
        if len(recs) < 512:
            sleep_ms(2000)
