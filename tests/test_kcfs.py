"""4.0.0, fase 2: KCFS (kernel/kcfs.py).

Unitarias con un kernel de mentira (solo lo que KCFS toca) y de sistema en la máquina emulada:
pánico con LOOK en pantalla (consola con la semántica de UEFI: suspendida mientras LOOK tiene la
pantalla), pánico antes de montar PyFS, ningún acceso al disco durante el pánico, y un usuario
sin privilegios que intenta falsificar un informe, provocar uno o tocar /proc/kcfs."""
import os
import sys
import tempfile

from pyos.__main__ import run_machine
from pyos.boot import firmware
from pyos.hal.emulated import ScriptConsole
from pyos.kernel import kcfs
from pyos.kernel.errors import KernelPanic
from pyos.kernel.interrupts import IDT, IRQ_BASE, InterruptController
from pyos.kernel.klog import KernelLog
from pyos.kernel.mm.pmm import FrameAllocator
from pyos.tools import mkimage
from tests.sysfuzz import add_files


# ------------------------------------------------------------------ kernel de mentira
class Con(object):
    """Consola con la semántica de la de UEFI: mientras LOOK tiene la pantalla
    (suspended), lo que se escribe no se ve."""

    def __init__(self, fail=None):
        self.screen = b""
        self.suspended = False
        self.fail = fail

    def write(self, data):
        if self.fail is not None:
            self.fail(data)
        if not self.suspended:
            self.screen += data


class Uart(object):
    present = True

    def __init__(self):
        self.data = b""

    def write(self, data):
        self.data += data


class M(object):
    def __init__(self, con):
        self.console = con
        self.uart = Uart()
        self.restored = 0
        self.disk_writes = 0

    def clock(self):
        return 1.5

    def text_console_restore(self):
        self.restored += 1
        self.console.suspended = False


class Intc(object):
    enabled = True

    def cli(self):
        self.enabled = False


class Bi(object):
    kernel_sha256 = "ab" * 32

    def __init__(self, trial=False):
        self.boot = {"trial": trial}


class Proc(object):
    pid, name = 7, "look"


class K(object):
    def __init__(self, con=None, trial=False):
        self.m = M(con or Con())
        self.intc = Intc()
        self.bi = Bi(trial)
        self.log = KernelLog(self.m.console.write, lambda: 1.25)
        self.current = Proc()
        self.kcfs = kcfs.Kcfs()

    def clock(self):
        return 2.5

    def _screen(self, data):
        self.m.console.write(data.replace(b"\n", b"\r\n"))


def panic_of(fn):
    try:
        fn()
    except BaseException as e:      # noqa
        return e
    raise AssertionError("no lanzó")


def nivel3():
    raise ValueError("estado imposible en nivel3")


def nivel2():
    nivel3()


def screen(k):
    return k.m.console.screen.decode("utf-8").replace("\r\n", "\n")


# ------------------------------------------------------------------ 1. detección y 2. clasificación
def test_los_panicos_del_kernel_llevan_su_clase():
    from pyos.hal.emulated import RAM
    pmm = FrameAllocator(RAM(1 << 20))
    pfn = pmm.alloc()
    pmm.free(pfn)
    e = panic_of(lambda: pmm.free(pfn))
    assert isinstance(e, KernelPanic) and kcfs.classify(e) == ("panico", "memoria")
    assert "doble liberación" in str(e)                     # str(e) sigue siendo el mensaje
    e = panic_of(lambda: IDT().dispatch(IRQ_BASE + 9))
    assert kcfs.classify(e) == ("panico", "interrupcion")
    from tests.test_proc_contracts import Env
    env = Env()
    init = env.spawn()
    assert kcfs.classify(panic_of(lambda: env.pm.exit(init, 1))) == ("panico", "init")
    assert kcfs.classify(KernelPanic("x")) == ("panico", "kernel")          # 3.x: sin clase
    assert kcfs.classify(KernelPanic("x", "inventada")) == ("panico", "kernel")
    assert kcfs.classify(MemoryError()) == ("panico", "recursos")
    assert kcfs.classify(RecursionError()) == ("panico", "recursos")
    assert kcfs.classify(ValueError()) == ("panico", "excepcion")


def test_un_error_de_es_sin_atender_es_de_almacenamiento():
    from pyos.kernel.errors import KError
    e = KError(5, "verity: bloque 3 no coincide")
    assert kcfs.classify(e) == ("panico", "almacenamiento")
    assert kcfs.describe(e) == "EIO: verity: bloque 3 no coincide"
    assert kcfs.classify(KError(22, "x")) == ("panico", "excepcion")
    assert kcfs.short_path("pyos-image:/fs/verity.py") == "kernel/fs/verity.py"
    assert kcfs.short_path("/home/alguien/proyecto/pyos/kernel/main.py") == "pyos/kernel/main.py"


# ------------------------------------------------------------------ 3. captura
def test_captura_del_informe_y_salida_compatible_con_la_3x():
    k = K()
    k.log("net: algo antes del fallo")
    k.m.console.screen = b""                        # solo lo que escribe KCFS
    rc = k.kcfs.panic(k, panic_of(nivel2))
    assert rc == 2 and k.intc.enabled is False
    t = screen(k)
    assert t.startswith("\n*** KERNEL PANIC: estado imposible en nivel3\n*** Sistema detenido.\n")
    assert "clase excepcion" in t and "ValueError" in t and "pid 7 (look)" in t
    rep = k.kcfs.report
    assert rep["kind"] == "excepcion" and rep["frames"][-1].endswith(" nivel3")
    assert rep["frames"][-2].endswith(" nivel2") and rep["t"] == 2.5
    assert "net: algo antes del fallo" in t                         # cola del registro
    assert k.kcfs.secondary_count == 0
    # registro estructurado, sin volver a escribirlo en la pantalla
    recs = [r for r in k.log.read(0)[0] if r["sub"] == "kcfs"]
    assert len(recs) == 1 and recs[0]["level"] == "err" and recs[0]["pid"] == 0
    assert t.count("kcfs: pánico") == 1                              # solo en la cola del informe
    assert any("*** KERNEL PANIC" in x for x in k.log.buf)          # como en la 3.x, en dmesg


def test_arranque_de_prueba_reinicia_como_antes():
    k = K(trial=True)
    assert k.kcfs.panic(k, KernelPanic("x", "almacenamiento")) == 1
    assert "*** Arranque de prueba de una actualización: reiniciando" in screen(k)


def test_panic_screen_de_la_3x_sigue_funcionando():
    from pyos.kernel.main import Kernel
    k = K()
    assert Kernel._panic_screen(k, "mensaje viejo") == 2
    assert screen(k).startswith("\n*** KERNEL PANIC: mensaje viejo\n*** Sistema detenido.\n")


# ------------------------------------------------------------------ 4. recursión
def test_reentrada_en_kcfs_no_recurre():
    k = K()
    llamadas = []

    def write_que_vuelve_a_entrar(data):
        llamadas.append(1)
        if len(llamadas) == 1:
            assert k.kcfs.panic(k, KernelPanic("dentro")) == 2       # reentrada: línea fija
    k.m.console.fail = write_que_vuelve_a_entrar
    assert k.kcfs.panic(k, KernelPanic("fuera")) == 2
    t = screen(k)
    assert "KCFS: fallo al gestionar el panico" in t and "KERNEL PANIC: fuera" in t
    assert "dentro" not in t and len(llamadas) == 2


def test_recursion_error_del_kernel_queda_acotado():
    def r(n):
        return r(n + 1)
    k = K()
    old = sys.getrecursionlimit()
    sys.setrecursionlimit(400)
    try:
        e = panic_of(lambda: r(0))
    finally:
        sys.setrecursionlimit(old)
    assert k.kcfs.panic(k, e) == 2
    assert k.kcfs.report["kind"] == "recursos"
    assert len(k.kcfs.report["frames"]) == kcfs.MAX_FRAMES
    assert len(k.m.console.screen) <= kcfs.MAX_SCREEN + 200


# ------------------------------------------------------------------ 5. errores secundarios
class StrRoto(Exception):
    def __str__(self):
        raise RuntimeError("str roto")


def test_errores_secundarios_no_impiden_el_informe():
    k = K()
    k.log = None                        # el registro ya no sirve
    del k.intc                          # ni el controlador de interrupciones
    rc = k.kcfs.panic(k, StrRoto())
    t = screen(k)
    assert rc == 2 and "*** KERNEL PANIC: <str() falló: RuntimeError>" in t
    pasos = [p for p, _ in k.kcfs.secondary]
    assert "interrupciones" in pasos and "registro" in pasos
    assert "Fallos durante la captura" in t


def test_si_la_pantalla_falla_sale_por_la_uart():
    def rota(data):
        raise OSError("pantalla rota")
    k = K(Con(fail=rota))
    assert k.kcfs.panic(k, KernelPanic("sin pantalla", "hal")) == 2
    assert b"*** KERNEL PANIC: sin pantalla" in k.m.uart.data and b"\r\n" in k.m.uart.data
    assert ("pantalla", "OSError") in k.kcfs.secondary


# ------------------------------------------------------------------ 9. LOOK (unitaria)
def test_con_look_en_pantalla_se_devuelve_la_consola_de_texto():
    k = K()
    k.m.console.suspended = True        # LOOK tiene la pantalla
    k.kcfs.panic(k, KernelPanic("con LOOK"))
    assert k.m.restored == 1 and "KERNEL PANIC: con LOOK" in screen(k)


def test_sin_restauracion_de_consola_tambien_se_ve():
    k = K()
    k.m.text_console_restore = None
    k.m.console.suspended = True
    k.kcfs.panic(k, KernelPanic("sin restore"))
    assert "KERNEL PANIC: sin restore" in screen(k)


# ------------------------------------------------------------------ 10. tamaños
def test_mensajes_y_registros_enormes_quedan_acotados():
    k = K()
    for i in range(50):
        k.log("x" * 5000)
    k.m.console.screen = b""
    k.kcfs.panic(k, KernelPanic("M" * (1 << 20)))
    data = k.m.console.screen
    assert len(data) <= kcfs.MAX_SCREEN + 200
    assert len(k.kcfs.report["msg"]) <= kcfs.MAX_MSG
    rec = [r for r in k.log.read(0)[0] if r["sub"] == "kcfs"][0]
    assert len(rec["msg"]) < kcfs.MAX_MSG + 100


def test_el_anillo_de_oops_tiene_tamano_fijo():
    c = kcfs.Kcfs()
    for i in range(10000):
        c.oops("irq", "irq 7 (x)" * 50, RuntimeError("y" * 10000), 0, float(i))
    c.oops("syscall", "spawn", TypeError(), 12, 1.0)
    c.oops("raro", "?", None, "no es un número")    # no lanza nunca
    assert c.oops_count == {"irq": 10000, "syscall": 2}
    assert len(c.oops_last) == kcfs.OOPS_KEEP
    assert len(c.proc_text()) < 2000 and "panico: no" in c.proc_text()


def test_oops_de_irq_llega_a_kcfs():
    vistos = []
    intc = InterruptController(IDT(), lambda *a: None)
    intc.on_oops = lambda irq, name, e: vistos.append((irq, name, type(e).__name__))

    def mal():
        raise RuntimeError("driver")
    intc.request_irq(5, mal, "malo", lambda: True)
    intc.sti()
    intc.service()
    intc.on_oops = lambda *a: 1 / 0     # un fallo de KCFS no tumba el servicio de IRQ
    intc.service()
    assert vistos == [(5, "malo", "RuntimeError")] and intc.errors[5] == 2


# ------------------------------------------------------------------ sistema
def _img(size=8, files=None):
    img = os.path.join(tempfile.mkdtemp(), "k.img")
    mkimage.build(img, size_mb=size)
    if files:
        add_files(img, files)
    return img


def test_panico_antes_de_pyfs_por_la_hal():
    """8: sin sistema de archivos (la HAL falla el contrato antes de montar nada)."""
    img = _img()
    seen = {}

    def setup(machine, esp):
        machine.random_bytes = lambda n: b""            # incumple el contrato
        seen["m"] = machine
    con = ScriptConsole([], timeout=60)
    rc = run_machine(img, 32 << 20, lambda: con, max_reboots=1, setup=setup)
    t = con.transcript
    assert rc == firmware.EXIT_PANIC
    assert "*** KERNEL PANIC: la HAL no cumple el contrato" in t and "clase hal" in t
    k = seen["m"].kernel
    assert k.kcfs.report["kind"] == "hal" and getattr(k, "rootfs", None) is None


def test_volumen_de_sistema_danado_panico_de_almacenamiento_sin_escribir_en_disco():
    """8: PyFS no está disponible (el volumen de sistema no pasa verity al montarlo)."""
    from pyos.hal.emulated import FileDisk
    from pyos.kernel.update import bootfmt
    img = _img()
    d = FileDisk(img)
    rec = bootfmt.read_record(d)
    rec = rec[0] if isinstance(rec, tuple) else rec
    lba0 = rec.sets[rec.active].sys_lba
    for lba in range(lba0 + 64, lba0 + rec.sys_sectors - 64, 64):
        d.write(lba, b"\xa5" * 512 * 64)
    d.flush()
    d.close()
    seen = {"escrituras": 0, "flush": 0}

    def en_panico(m):
        # el kernel se carga de la imagen (su propio módulo kcfs): se mira su estado
        k = getattr(m, "kernel", None)
        return k is not None and getattr(getattr(k, "kcfs", None), "depth", 0) > 0

    def setup(m, esp):
        seen["m"] = m
        w, fl = m.disk.write, m.disk.flush

        def write(lba, data):
            seen["escrituras"] += en_panico(m)
            return w(lba, data)

        def flush():
            seen["flush"] += en_panico(m)
            return fl()
        m.disk.write, m.disk.flush = write, flush
    con = ScriptConsole([], timeout=60)
    rc = run_machine(img, 32 << 20, lambda: con, max_reboots=1, setup=setup)
    t = con.transcript
    assert rc == firmware.EXIT_PANIC
    assert "*** KERNEL PANIC: EIO: verity:" in t and "clase almacenamiento" in t
    assert "kernel/fs/verity.py" in t
    assert seen["m"].kernel.kcfs.report["kind"] == "almacenamiento"
    assert seen["m"].kernel.kcfs.depth == 1                 # pasó por KCFS una vez
    assert seen["escrituras"] == 0 and seen["flush"] == 0


def test_panico_con_look_en_pantalla_se_ve_y_no_escribe_en_disco(monkeypatch):
    """9: la consola descarta lo que se escribe mientras LOOK tiene la pantalla (como la de
    UEFI). Se provoca un fallo en el bucle principal con LOOK dibujando."""
    import tests.conftest  # noqa: F401  (cuenta con entrada automática, como en el resto)
    from tests import lookdriver

    Base = lookdriver.InjectConsole

    class Inject(Base):
        suspended = False
        visible = b""

        def write(self, data):
            if not self.suspended:
                self.visible += data
            Base.write(self, data)
    monkeypatch.setattr(lookdriver, "InjectConsole", Inject)
    img = _img(16)
    S = lookdriver.LookSession(img, timeout=120)
    info = {}

    def script(s):
        m = s.machine
        k = m.kernel
        assert m.console.suspended is True                  # LOOK tiene la pantalla
        writes = [0]
        orig_write, orig_panic = m.disk.write, k.kcfs.panic
        state = {"panic": False}

        def write(lba, data):
            if state["panic"]:
                writes[0] += 1
            return orig_write(lba, data)

        def panic(kk, e):
            state["panic"] = True
            return orig_panic(kk, e)
        m.disk.write = write
        k.kcfs.panic = panic

        def boom():
            raise RuntimeError("fallo inyectado en el bucle principal")
        info["k"], info["writes"] = k, writes
        m.idle = boom
        import time
        time.sleep(3)
    S.after = []
    S.run(script)
    assert not S.errors, S.errors
    assert S.rc == firmware.EXIT_PANIC
    vis = S.con.visible.decode("utf-8", "replace")
    assert "*** KERNEL PANIC: fallo inyectado en el bucle principal" in vis
    assert "clase excepcion" in vis and "RuntimeError" in vis
    assert info["writes"][0] == 0                       # KCFS no escribe en el disco
    assert info["k"].kcfs.report["kind"] == "excepcion"


# ------------------------------------------------------------------ 6 y 7. privilegios y falsificación
PROG = b'''
def main(argv):
    klog("*** KERNEL PANIC: informe falso")
    print("ESCRIBIR", end=" ")
    try:
        write_file("/proc/kcfs", "panico: hal")
        print("SI")
    except OSError as e:
        print("NO", e.args[0])
    print("KILL1", end=" ")
    try:
        kill(1, 9)
        print("SI")
    except OSError as e:
        print("NO", e.args[0])
    print(read_file("/proc/kcfs").decode())
'''

FALSO = b'''
class KernelPanic(Exception):
    pass

def main(argv):
    raise KernelPanic("soy el kernel")
'''


def test_un_usuario_no_puede_falsificar_ni_provocar_un_panico():
    img = _img(files={"/root/kcfs.py": PROG, "/root/falso.py": FALSO})
    seen = {}
    con = ScriptConsole(["sleep 2", "/root/kcfs.py", "/root/falso.py", "echo SIGUE-VIVO",
                         "halt"], timeout=120)
    rc = run_machine(img, 64 << 20, lambda: con, max_reboots=1,
                     setup=lambda m, esp: seen.setdefault("m", m))
    out = con.transcript
    assert rc == firmware.EXIT_HALT and "SIGUE-VIVO" in out
    assert "ESCRIBIR NO" in out and "KILL1 NO" in out
    assert "panico: no" in out and "oops_syscall: 0" in out
    k = seen["m"].kernel
    assert k.kcfs.report is None
    recs = k.log.read(0, 1024)[0]
    falsos = [r for r in recs if "informe falso" in r["msg"]]
    assert falsos and all(r["sub"].startswith("user:") and r["level"] == "info" for r in falsos)
    assert not [r for r in recs if r["sub"] == "kcfs"]
    # la línea falsa no puede parecer del kernel: lleva delante el programa y su pid
    assert not any(str(x).startswith("*** KERNEL PANIC") for x in k.log.buf)


# ------------------------------------------------------------------ persistencia en la ESP (4.0, fase 7)
class Esp(object):
    def __init__(self):
        self.files = {}

    def read(self, rel):
        return self.files.get(rel)

    def write(self, rel, data):
        self.files[rel] = bytes(data)


def test_informe_en_dos_ranuras_alternas_y_sin_datos_sensibles():
    esp = Esp()
    k = K()
    k.m.esp = esp
    k.kcfs.panic(k, panic_of(nivel2))                           # excepción genérica: sin mensaje
    r = kcfs.read_reports(esp)
    assert r[1] == 0 and r[0]["seq"] == 1 and r[0]["kind"] == "excepcion" and r[0]["msg"] == "-"
    assert r[0]["frames"][-1].endswith(" nivel3") and "look" not in esp.files["state/kcfs.0"].decode()
    k2 = K()
    k2.m.esp = esp
    k2.kcfs.panic(k2, KernelPanic("doble liberación del marco 9", "memoria"))
    r = kcfs.read_reports(esp)
    assert r[1] == 1 and r[0]["seq"] == 2 and r[0]["msg"] == "doble liberación del marco 9"
    k3 = K()
    k3.m.esp = esp
    k3.kcfs.panic(k3, KernelPanic("tercero", "init"))
    assert kcfs.read_reports(esp)[1] == 0                       # vuelve a la ranura 0
    assert all(len(v) <= kcfs.REPORT_MAX for v in esp.files.values())


def test_una_ranura_cortada_o_alterada_no_cuenta():
    esp = Esp()
    for n in (1, 2):
        k = K()
        k.m.esp = esp
        k.kcfs.panic(k, KernelPanic("informe %d" % n, "hal"))
    good = esp.files["state/kcfs.1"]
    esp.files["state/kcfs.1"] = good[:len(good) // 2]          # escritura cortada
    assert kcfs.read_reports(esp)[0]["msg"] == "informe 1"
    esp.files["state/kcfs.1"] = good.replace(b"informe 2", b"informe 9")   # alterada
    assert kcfs.read_reports(esp)[0]["msg"] == "informe 1"
    esp.files["state/kcfs.0"] = b"basura"
    assert kcfs.read_reports(esp) is None


def test_al_arrancar_se_avisa_una_vez_y_proc_kcfs_lo_muestra():
    esp = Esp()
    k = K()
    k.m.esp = esp
    k.kcfs.panic(k, KernelPanic("init terminó", "init"))
    k2 = K()
    k2.m.esp = esp
    assert k2.kcfs.load_previous(k2)["kind"] == "init"
    warn = [r for r in k2.log.read(0)[0] if r["sub"] == "kcfs"]
    assert len(warn) == 1 and warn[0]["level"] == "warn" and "init terminó" in warn[0]["msg"]
    assert "panico_anterior: init (informe 1)" in k2.kcfs.proc_text()
    k3 = K()
    k3.m.esp = esp
    k3.kcfs.load_previous(k3)
    assert not [r for r in k3.log.read(0)[0] if r["sub"] == "kcfs"]   # ya avisado
    assert "panico_anterior: init" in k3.kcfs.proc_text()


def test_panico_real_guardado_en_la_esp_y_visto_al_arrancar_otra_vez():
    img = _img()
    con = ScriptConsole([], timeout=60)

    def setup(machine, esp):
        machine.random_bytes = lambda n: b""                    # pánico de la HAL
    assert run_machine(img, 32 << 20, lambda: con, max_reboots=1, setup=setup) == firmware.EXIT_PANIC
    con2 = ScriptConsole(["cat /proc/kcfs", "halt"], timeout=120)
    import tests.conftest  # noqa: F401
    run_machine(img, 32 << 20, lambda: con2, max_reboots=1)
    t = con2.transcript
    assert "kcfs: el arranque anterior terminó con un pánico (hal, KernelPanic)" in t
    assert "panico_anterior: hal (informe 1)" in t


def test_corte_de_luz_al_guardar_el_segundo_informe_deja_el_primero():
    img = _img()

    def boom_hal(machine, esp):
        machine.random_bytes = lambda n: b""
    run_machine(img, 32 << 20, lambda: ScriptConsole([], timeout=60), max_reboots=1, setup=boom_hal)

    def cut(machine, esp):
        boom_hal(machine, esp)
        orig = esp.write

        def write(rel, data):
            if rel.startswith("state/kcfs.") and rel != "state/kcfs.visto":
                orig(rel, data[:len(data) // 2])
                raise KeyboardInterrupt("corte de luz (ESP)")
            return orig(rel, data)
        esp.write = write
    rc = run_machine(img, 32 << 20, lambda: ScriptConsole([], timeout=60), max_reboots=1, setup=cut)
    assert rc == firmware.EXIT_POWER_CUT
    from pyos.boot import stage1
    esp = stage1.EspDir(mkimage.esp_dir(img))
    r = kcfs.read_reports(esp)
    assert r[0]["seq"] == 1 and r[0]["kind"] == "hal"            # el primero sigue entero
