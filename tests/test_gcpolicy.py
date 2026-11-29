"""Política del recolector (2.0): la colección completa (generación 2) no ocurre sola en mitad
del trabajo; se hace en reposo o, si nunca lo hay, tras FORCE_GEN1 colecciones de la 1."""
import gc

from pyos.kernel import gcpolicy as gp


class _Clock(object):
    t = 100.0

    def __call__(self):
        return self.t


def _churn_cycles(n):
    for _ in range(n):
        a = []
        a.append(a)                     # basura con ciclo: solo la libera el recolector


def test_sin_colecciones_completas_automaticas_y_restaura():
    saved = gc.get_threshold()
    clk = _Clock()
    pol = gp.GCPolicy(clk)
    pol.install()
    try:
        assert gc.get_threshold()[2] == gp.NEVER and gc.get_threshold()[:2] == saved[:2]
        starts = []
        cb = lambda phase, info: phase == "start" and starts.append(info["generation"])
        gc.callbacks.append(cb)
        try:
            _churn_cycles(200000)
        finally:
            gc.callbacks.remove(cb)
        assert 2 not in starts and 1 in starts
    finally:
        pol.uninstall()
    assert gc.get_threshold() == saved


def test_en_reposo_recoge_y_como_mucho_una_vez_por_segundo():
    clk = _Clock()
    pol = gp.GCPolicy(clk)
    pol.install()
    try:
        while gc.get_count()[2] < gp.IDLE_MIN_GEN1:
            _churn_cycles(5000)
        clk.t += 2
        pol.idle()
        assert pol.idle_runs == 1 and gc.get_count()[2] == 0
        while gc.get_count()[2] < gp.IDLE_MIN_GEN1:
            _churn_cycles(5000)
        pol.idle()                      # menos de un segundo después: no
        assert pol.idle_runs == 1
        clk.t += 1.5
        pol.idle()
        assert pol.idle_runs == 2
        clk.t += 5
        pol.idle()                      # poco pendiente: no recorre el montón en vano
        assert pol.idle_runs == 2
    finally:
        pol.uninstall()


def test_tope_de_seguridad_sin_reposo():
    clk = _Clock()
    pol = gp.GCPolicy(clk)
    pol.install()
    try:
        for _ in range(5000):                # el umbral de la generación 0 varía por versión
            _churn_cycles(2000)
            clk.t += 0.01
            pol.tick()
            if pol.forced_runs >= 2:
                break
        assert pol.forced_runs >= 2 and "forced" in pol.text()
    finally:
        pol.uninstall()


def test_las_forzadas_se_espacian_segun_lo_que_tardo_la_anterior():
    clk = _Clock()
    pol = gp.GCPolicy(clk)
    pol.install()
    try:
        pol.last_s = 2.0                     # la última completa tardó 2 s
        pol.last_full = clk.t
        while gc.get_count()[2] < gp.FORCE_GEN1:
            _churn_cycles(5000)
        clk.t += 2.0 / gp.MAX_SHARE - 1      # aún no: más del 5 % del tiempo
        pol.tick()
        assert pol.forced_runs == 0
        clk.t += 2
        pol.tick()
        assert pol.forced_runs == 1
    finally:
        pol.uninstall()
