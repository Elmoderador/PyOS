# /lib/fsck.py — comprobación del sistema de archivos (PyOS 2.0). include("/lib/fsck.py")
SYS_FSCK = 89


def fsck_check():
    """Comprobación sin reparar del sistema de archivos raíz: {"errors": n, ...}."""
    return _check(syscall(SYS_FSCK))
