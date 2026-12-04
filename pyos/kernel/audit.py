"""Auditoría de seguridad (PyOS 3.0, PySecurity).

Un anillo de los últimos RING sucesos en memoria del kernel, que también se apuntan en el
registro del kernel ("seg: ..."). Cada usuario lee los suyos; con la capacidad `audit`, todos.

Tipos:
  denegado              una operación rechazada por permisos o capacidades
  elevacion             authd lanzó algo con capacidades extra (aprobado por un administrador)
  elevacion_rechazada   una petición de elevación denegada o cancelada
  sesion / sesion_fin   inicio y fin de sesión
  login_fallido         contraseña incorrecta
  usuario               cambios de cuentas
  sistema               migración y otros sucesos del sistema
"""

RING = 512
DETAIL_MAX = 200
KINDS = ("denegado", "elevacion", "elevacion_rechazada", "sesion", "sesion_fin", "login_fallido",
         "usuario", "sistema", "sak")


class Audit(object):
    def __init__(self, clock, log=None):
        self.clock = clock
        self.log = log
        self.events = []
        self.seq = 0

    def record(self, kind, p, detail, uid=None):
        if kind not in KINDS:
            kind = "sistema"
        detail = str(detail)[:DETAIL_MAX]
        self.seq += 1
        ev = {"seq": self.seq, "t": round(self.clock(), 1), "kind": kind,
              "uid": uid if uid is not None else (p.uid if p is not None else 0),
              "pid": p.pid if p is not None else 0, "detail": detail}
        self.events.append(ev)
        if len(self.events) > RING:
            del self.events[:len(self.events) - RING]
        if self.log is not None:
            try:
                self.log("seg: %s uid=%d pid=%d %s" % (kind, ev["uid"], ev["pid"], detail))
            except Exception:
                pass
        return ev

    def read(self, uid, all_users=False, since=0, limit=100):
        """Los sucesos con seq > since visibles para uid (o todos), los últimos `limit`."""
        limit = max(1, min(int(limit), RING))
        out = [dict(e) for e in self.events
               if e["seq"] > since and (all_users or e["uid"] == uid)]
        return out[-limit:]
