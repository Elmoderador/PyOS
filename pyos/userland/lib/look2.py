# /lib/look2.py — ventanas de LOOK desde otro proceso (LOOK_API 2, G5).  include("/lib/look2.py")
#
#   w = LookWindow("Mi app", 400, 300)       # conecta con LOOK por el canal "desktop"
#   w.draw([("rect", 0, 0, w.w, w.h, 0xFFFFFF), ("text", 10, 10, "hola", 0x000000)])
#   for ev in w.events(timeout_ms=1000):      # {"op": "key"|"mouse"|"resize"|"close", ...}
#       ...
#   w.close()
#
# Órdenes de dibujo (coordenadas dentro del contenido de la ventana, colores 0xRRGGBB):
#   ("rect", x, y, w, h, color)   ("frame", x, y, w, h, color, grosor)
#   ("text", x, y, texto, color[, fondo])   ("vgrad", x, y, w, h, color_arriba, color_abajo)
# Como mucho 2000 órdenes por dibujo. LOOK no espera a la app: si la app no lee sus eventos,
# se pierden (la cola del canal está acotada); si la app muere, su ventana se cierra.
include("/lib/chan.py")

LOOK_API_CLIENT = 2


class LookError(Exception):
    pass


class LookWindow:
    def __init__(self, title, w=400, h=300):
        try:
            self.fd = chan_connect("desktop")
        except OSError as e:
            raise LookError(tr("LOOK no está en marcha (canal desktop): %s") % e)
        chan_send(self.fd, {"op": "open", "title": title, "w": w, "h": h})
        self.pending = []
        t0 = uptime_ms()
        while True:
            r, _ = poll([self.fd], [], max(1, 5000 - (uptime_ms() - t0)))
            if not r:
                raise LookError(tr("LOOK no contestó"))
            rep = chan_recv(self.fd)
            if rep.get("op") == "opened":
                break
            if rep.get("op") == "error":
                raise LookError(str(rep.get("error")))
            self.pending.append(rep)
        self.id, self.w, self.h = rep["id"], rep["w"], rep["h"]
        self.closed = False

    def draw(self, cmds):
        chan_send(self.fd, {"op": "draw", "id": self.id, "cmds": list(cmds)})

    def set_title(self, title):
        chan_send(self.fd, {"op": "title", "id": self.id, "title": title})

    def events(self, timeout_ms=None):
        """Eventos pendientes (espera hasta timeout_ms al primero)."""
        out, self.pending = self.pending, []
        r, _ = poll([self.fd], [], 0 if out else timeout_ms)
        while r:
            try:
                ev = chan_recv(self.fd)
            except EOFError:
                self.closed = True
                out.append({"op": "close"})
                break
            if ev.get("op") == "resize":
                self.w, self.h = ev["w"], ev["h"]
            if ev.get("op") == "close":
                self.closed = True
            out.append(ev)
            r, _ = poll([self.fd], [], 0)
        return out

    def close(self):
        if not self.closed:
            try:
                chan_send(self.fd, {"op": "close", "id": self.id})
            except OSError:
                pass
        self.closed = True
        close(self.fd)
