"""printk / dmesg: registro circular del kernel, en texto (dmesg, compatible con la 1.x) y en
registros estructurados (PyOS 2.0): secuencia, hora, nivel, subsistema, pid y mensaje.

El subsistema se toma del prefijo "nombre: " del mensaje (los mensajes del kernel lo llevan:
"mm:", "net:", "memoria:"...) o se da explícitamente; las líneas de programas (syscall klog)
llevan el pid del programa.
"""
from collections import deque

LEVELS = ("debug", "info", "warn", "err")


def _subsystem(msg):
    head, sep, _ = msg.partition(": ")
    if sep and 0 < len(head) <= 16 and " " not in head and "[" not in head:
        return head
    return "kernel"


class KernelLog:
    def __init__(self, write, clock, capacity: int = 2000, quiet: bool = False):
        self._write = write          # escribe bytes en la consola
        self._clock = clock          # segundos desde el arranque
        self.buf = deque(maxlen=capacity)
        self.records = deque(maxlen=capacity)
        self.seq = 0                 # número de la última línea registrada
        self.quiet = quiet

    def __call__(self, msg: str, level: str = "info", subsystem=None, pid=0) -> None:
        t = self._clock()
        line = f"[{t:9.4f}] {msg}"
        self.buf.append(line)
        self.seq += 1
        self.records.append((self.seq, t, level if level in LEVELS else "info",
                             subsystem or _subsystem(msg), pid, msg))
        if level != "debug" and (not self.quiet or level != "info"):
            self._write((line + "\n").encode("utf-8", "replace"))

    def dump(self) -> str:
        return "\n".join(self.buf) + ("\n" if self.buf else "")

    def read(self, since=0, limit=256):
        """Registros con secuencia > since, como mucho `limit`. Devuelve (registros, última
        secuencia entregada, perdidos): `perdidos` cuenta los que ya salieron del anillo."""
        oldest = self.records[0][0] if self.records else self.seq + 1
        lost = max(0, oldest - since - 1) if since < oldest - 1 else 0
        out = []
        for rec in self.records:
            if rec[0] > since:
                out.append({"seq": rec[0], "t": rec[1], "level": rec[2], "sub": rec[3],
                            "pid": rec[4], "msg": rec[5]})
                if len(out) >= limit:
                    break
        return out, (out[-1]["seq"] if out else since), lost
