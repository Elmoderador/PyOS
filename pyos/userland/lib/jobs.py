# /lib/jobs.py — grupos de procesos y sesiones (PyOS 2.0).  Uso:  include("/lib/jobs.py")
SYS_SETPGID, SYS_GETPGID, SYS_SETSID, SYS_GETSID, SYS_TTY_SETPGRP = 92, 93, 94, 95, 96


def spawn_pg(path, argv=None, fds=None, cwd=None, pgid=0):
    """spawn() en un grupo: 0 = grupo nuevo encabezado por el hijo; n = el grupo n."""
    return _check(syscall(SYS_SPAWN, path, argv, fds, cwd, pgid))


def setpgid(pid=0, pgid=0):
    return _check(syscall(SYS_SETPGID, pid, pgid))


def getpgid(pid=0):
    return _check(syscall(SYS_GETPGID, pid))


def setsid():
    return _check(syscall(SYS_SETSID))


def getsid(pid=0):
    return _check(syscall(SYS_GETSID, pid))


def tty_setpgrp(pgid):
    """Grupo en primer plano de la consola: recibe Ctrl+C entero (0 = ninguno)."""
    return _check(syscall(SYS_TTY_SETPGRP, pgid))


def tty_getpgrp():
    return ttyctl("pgrp")


def killpg(pgid, sig=SIGTERM):
    return _check(syscall(SYS_KILL, -pgid, sig))


SYS_SETPRIORITY, SYS_GETPRIORITY = 97, 98


def setpriority(pid, nice):
    """nice 0..19 (más alto = menos CPU). Solo se puede bajar la prioridad."""
    return _check(syscall(SYS_SETPRIORITY, pid, nice))


def getpriority(pid=0):
    return _check(syscall(SYS_GETPRIORITY, pid))
