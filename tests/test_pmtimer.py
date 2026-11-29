"""Reloj del temporizador ACPI PM (24 bits): recuperar las vueltas perdidas en huecos largos.

En QEMU, compilar 256 KiB con pycompile tardó 25 s de reloj real y el kernel contó 4 s: cada
vuelta del contador sin leer (4,6875 s) se perdía."""
from pyos.hal.pmtimer import WrappingClock

HZ = 3579545


class _Sim(object):
    """Tiempo real simulado; el contador es de 24 bits; la pared, con resolución de 1 s."""

    def __init__(self, t=1000.3, wall_offset=1700000000.0):
        self.t = t
        self.off = wall_offset

    def counter(self):
        return int(self.t * HZ) & 0xFFFFFFFF          # 32 bits crudos: el reloj usa 24

    def wall(self):
        return float(int(self.t + self.off))          # truncado al segundo, como un RTC


def _clock(sim):
    return WrappingClock(sim.counter, HZ, 24, sim.wall)


def _run(sim, clk, secs, step=0.01):
    t_end = sim.t + secs
    while sim.t < t_end:
        sim.t += step
        clk.seconds()


def test_avance_normal_sin_huecos():
    sim = _Sim()
    clk = _clock(sim)
    _run(sim, clk, 30.0)
    assert abs(clk.seconds() - 30.0) < 0.02 and clk.recovered_wraps == 0


def test_hueco_de_varias_vueltas_se_recupera():
    sim = _Sim()
    clk = _clock(sim)
    _run(sim, clk, 2.0)
    before = clk.seconds()
    sim.t += 22.8                                   # una syscall larga: nadie lee el reloj
    assert abs(clk.seconds() - before - 22.8) < 0.05      # 4 vueltas + 4,05 s de resto
    assert clk.recovered_wraps == 4
    # hueco cuyo resto es pequeño (< 1 s): se corrige en la siguiente comprobación
    sim.t += 3 * 4.6875 + 0.3
    mid = clk.seconds()
    _run(sim, clk, 1.5)
    assert abs(clk.seconds() - (2.0 + 22.8 + 3 * 4.6875 + 0.3 + 1.5)) < 0.05
    assert clk.recovered_wraps == 7 and mid <= clk.seconds()


def test_huecos_repetidos_y_cortos():
    sim = _Sim(t=5.0)
    clk = _clock(sim)
    real = 0.0
    for gap in (0.5, 4.0, 4.8, 9.5, 14.1, 0.2, 30.0):
        sim.t += gap
        real += gap
        clk.seconds()
        _run(sim, clk, 1.2)
        real += 1.2
    assert abs(clk.seconds() - real) < 0.05


def test_monotono_y_sin_hora_de_pared():
    sim = _Sim()
    clk = WrappingClock(sim.counter, HZ, 24, None)
    prev = 0.0
    for _ in range(500):
        sim.t += 0.013
        now = clk.seconds()
        assert now >= prev
        prev = now


def test_cambio_de_hora_no_se_toma_por_un_hueco():
    sim = _Sim()
    clk = _clock(sim)
    _run(sim, clk, 2.0)
    sim.off += 3600.0                               # alguien adelanta la hora una hora
    _run(sim, clk, 2.0)
    assert abs(clk.seconds() - 4.0) < 0.05 and clk.recovered_wraps == 0
    sim.off -= 7200.0                               # o la atrasa
    _run(sim, clk, 2.0)
    assert abs(clk.seconds() - 6.0) < 0.05


def test_hora_de_pared_que_falla_desactiva_la_correccion():
    sim = _Sim()
    calls = [0]

    def bad_wall():
        calls[0] += 1
        if calls[0] > 1:
            raise OSError("sin RTC")
        return 0.0
    clk = WrappingClock(sim.counter, HZ, 24, bad_wall)
    _run(sim, clk, 3.0)
    assert clk.wall is None and abs(clk.seconds() - 3.0) < 0.02


def test_comprueba_la_pared_como_mucho_una_vez_por_segundo():
    sim = _Sim()
    n = [0]

    def wall():
        n[0] += 1
        return sim.wall()
    clk = WrappingClock(sim.counter, HZ, 24, wall)
    _run(sim, clk, 10.0, step=0.001)                # 10 000 lecturas del reloj
    assert n[0] <= 12
