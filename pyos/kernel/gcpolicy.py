"""Cuándo recoge el recolector de basura de Python la generación 2 (2.0).

Una colección completa recorre TODOS los objetos del kernel, y los montones de todos los
procesos de la PVM viven en él. El suelo (kernel y biblioteca estándar) son ~36 000 objetos:
~8 ms en CPython 3.6 nativo y 0,2–0,3 s en QEMU (UEFI, sin pymalloc), sin poder expropiarla.
CPython 3.6 no tiene gc.freeze(), así que lo que se puede decidir es CUÁNDO ocurre:

- generaciones 0 y 1: automáticas, como siempre (baratas: milisegundos);
- generación 2: nunca de forma automática en mitad del trabajo de un proceso. La hace el kernel
  cuando la CPU está ociosa (nadie listo para correr), como mucho una vez por IDLE_EVERY_S y
  solo si desde la anterior hubo al menos IDLE_MIN_GEN1 colecciones de la generación 1. En
  reposo la pausa es la misma (0,2–0,5 s en QEMU), pero no cae en mitad del trabajo de nadie:
  solo la nota quien empieza justo entonces (una tecla, un paquete);
- si el sistema nunca está ocioso, se fuerza tras FORCE_GEN1 colecciones de la generación 1
  (unas 5 veces menos a menudo que el umbral por defecto de CPython, 10): la basura con ciclos
  no crece sin límite. Como CPython 3.6 no deja ver su regla del 25 % (que espacia las
  colecciones cuando el montón es grande), aquí se espacian por tiempo: tras una colección
  completa de d segundos, la siguiente forzada espera al menos MAX_SHARE⁻¹·d (el recolector no
  se lleva más de ~5 % del tiempo con carga). Medido en QEMU: sin esto, un proceso que llenaba
  64 MB tardaba un 19 % más en ser detectado.

La basura sin ciclos se libera al instante por recuento de referencias, como siempre; esto solo
retrasa la de ciclos. La estimación de memoria de las cuotas (accounting.alloc_signal) sigue
siendo monótona entre colecciones completas, que ahora son menos.
"""
import gc

FORCE_GEN1 = 50            # colecciones de la generación 1 sin una completa: se fuerza
IDLE_MIN_GEN1 = 5          # en reposo, solo si hay al menos esto pendiente (CPython: 10 y 25 %)
IDLE_EVERY_S = 1.0         # como mucho una colección completa en reposo por segundo
MAX_SHARE = 0.05           # fracción del tiempo con carga para colecciones forzadas
NEVER = 1 << 30


class GCPolicy(object):
    def __init__(self, clock):
        self.clock = clock
        self.saved = None
        self.last_full = 0.0
        self.idle_runs = self.forced_runs = 0
        self.max_ms = 0.0
        self.total_ms = 0.0
        self.last_s = 0.0

    def install(self):
        if self.saved is None:
            self.saved = gc.get_threshold()
            t0, t1, _ = self.saved
            gc.set_threshold(t0, t1, NEVER)
        self.last_full = self.clock()

    def uninstall(self):
        if self.saved is not None:
            gc.set_threshold(*self.saved)
            self.saved = None

    def _full(self):
        t = self.clock()
        gc.collect(2)
        now = self.clock()
        d = (now - t) * 1000.0
        self.max_ms = max(self.max_ms, d)
        self.total_ms += d
        self.last_s = d / 1000.0
        self.last_full = now

    def idle(self):
        """La CPU está ociosa: buen momento para la colección completa pendiente."""
        if self.saved is not None and gc.get_count()[2] >= IDLE_MIN_GEN1 \
                and self.clock() - self.last_full >= IDLE_EVERY_S:
            self.idle_runs += 1
            self._full()

    def tick(self):
        """Desde la IRQ del temporizador: el tope de seguridad si nunca hay reposo."""
        if self.saved is not None and gc.get_count()[2] >= FORCE_GEN1 \
                and self.clock() - self.last_full >= self.last_s / MAX_SHARE:
            self.forced_runs += 1
            self._full()

    def text(self):
        return "gc_full idle %d forced %d max_ms %d total_ms %d" % (
            self.idle_runs, self.forced_runs, int(self.max_ms), int(self.total_ms))
