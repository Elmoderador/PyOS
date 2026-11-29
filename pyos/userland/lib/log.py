# /lib/log.py — registros estructurados del log del kernel (PyOS 2.0). include("/lib/log.py")
SYS_KLOG_READ = 88


def klog_read(since=0, limit=256):
    """(registros, última secuencia, perdidos). Cada registro: {"seq", "t", "level", "sub",
    "pid", "msg"}. Para seguir el log, pasar la última secuencia recibida."""
    return _check(syscall(SYS_KLOG_READ, since, limit))


def klog_format(r):
    return "[%9.4f] %s" % (r["t"], r["msg"])
