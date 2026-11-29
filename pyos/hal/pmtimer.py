"""Reloj monótono a partir de un contador que da la vuelta (temporizador ACPI PM).

El temporizador ACPI PM cuenta a 3,579545 MHz en 24 bits: da la vuelta cada 4,6875 s. Si
nadie lo lee durante más tiempo (una syscall larga del kernel, como compilar un programa
grande), la diferencia entre dos lecturas no dice cuántas vueltas se perdieron y el reloj se
atrasa 4,6875 s por cada una (medido en QEMU: compilar 256 KiB duró 25 s y el kernel contó 4).

Corrección: como mucho una vez por segundo de reloj, se compara con la hora de pared (RTC del
firmware, resolución de ~1 s). Las vueltas perdidas son round((Δpared − Δcontador) / periodo):
con un error de lectura menor de 1 s y un periodo de 4,69 s no hay ambigüedad. El reloj solo
avanza, nunca retrocede; tras un hueco con vueltas perdidas, se pone al día en la siguiente
comprobación. Si la hora de pared falla o salta (alguien cambia la hora), no se corrige nada.

Sin dependencias de UEFI: se prueba en el anfitrión con lecturas simuladas.
"""


class WrappingClock(object):
    CHECK_EVERY_S = 1.0          # comprobación con la hora de pared, como mucho así de a menudo
    MAX_WRAPS = 64               # más de ~5 min sin leer el reloj no pasa: es un cambio de hora
    SLACK_S = 1.2                # error de lectura admitido (resolución de la hora de pared)

    def __init__(self, read, hz, bits=24, wall=None):
        self.read = read                     # () -> valor crudo del contador
        self.hz = float(hz)
        self.mask = (1 << bits) - 1
        self.period = (self.mask + 1) / self.hz
        self.wall = wall                     # () -> segundos de pared (float), o None
        self.last = read() & self.mask
        self.ticks = 0                       # cuentas acumuladas desde el arranque
        self.recovered_wraps = 0
        self._chk_ticks = 0
        self._chk_wall = self._wall_now()

    def _wall_now(self):
        if self.wall is None:
            return None
        try:
            return float(self.wall())
        except Exception:
            self.wall = None                 # sin hora de pared fiable: solo el contador
            return None

    def seconds(self):
        now = self.read() & self.mask
        self.ticks += (now - self.last) & self.mask
        self.last = now
        if self._chk_wall is not None and \
                (self.ticks - self._chk_ticks) >= self.CHECK_EVERY_S * self.hz:
            self._check_wall()
        return self.ticks / self.hz

    def _check_wall(self):
        w = self._wall_now()
        if w is None:
            self._chk_wall = None
            return
        d_wall = w - self._chk_wall
        d_clock = (self.ticks - self._chk_ticks) / self.hz
        lost = d_wall - d_clock
        k = int(round(lost / self.period))
        if 0 < k <= self.MAX_WRAPS and abs(lost - k * self.period) <= self.SLACK_S:
            self.ticks += k * (self.mask + 1)
            self.recovered_wraps += k
        self._chk_ticks = self.ticks
        self._chk_wall = w
