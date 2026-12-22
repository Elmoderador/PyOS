"""4.0.0, fase 4: Control Center (/lib/look/cc.py) y kit de componentes (/lib/look/kit.py).

Unitarias: cc.py y kit.py se ejecutan en el anfitrión con las fuentes (snapshot, /proc, ucd,
klog_read) sustituidas por valores conocidos, y se comprueba que cada indicador dice lo que dice
su fuente, que una fuente caída se ve como «?» con su motivo, que las acciones administrativas
piden confirmación y pasan por elevar, y la navegación con teclado. De sistema: el CC se abre
desde el buscador de LOOK, se recorre con el teclado y se mide su apertura."""
import os
import re
import tempfile

from pyos.tools import mkimage

LOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pyos", "packages", "look", "lib", "look")


class FakeWindow(object):
    def __init__(self, title, w, h):
        self.title, self.w, self.h = title, w, h
        self.buttons, self.btn_focus, self.minimized, self.redraws = [], -1, False, 0

    def add_button(self, x, y, w, h, label, action, primary=False):
        b = type("B", (), {})()
        b.r, b.label, b.action, b.primary, b.enabled = (x, y, w, h), label, action, primary, True
        self.buttons.append(b)
        return b

    def redraw(self):
        self.redraws += 1


class WM(object):
    def __init__(self):
        self.messages, self.toasts, self.added = [], [], []

    def message(self, title, text, buttons=None, default=0):
        self.messages.append((title, text, buttons, default))

    def toast(self, t):
        self.toasts.append(t)

    def add(self, w):
        self.added.append(w)


class Runs(object):
    def __init__(self):
        self.started = []

    def make(self, outer):
        class AsyncRun(object):
            def __init__(self, path, argv):
                outer.started.append((path, list(argv)))
                self.status, self.out = 0, ["salida de %s\n" % " ".join(argv[1:] or argv)]

            def poll(self):
                return True

            def text(self):
                return "".join(self.out)
        return AsyncRun


class FakePane:
    """5.0.0: lo mínimo de SettingsPane (apps.py) para construir el CC sin LOOK."""
    TABS = ["Apariencia", "Idioma", "Accesibilidad", "Teclado", "Servicios", "Sistema", "Reloj"]

    def __init__(self, tab, host):
        self.host, self.tab, self.buttons = host, tab, []

    def tabs(self):
        return self.TABS

    def sync_host(self):
        pass

    def set_tab(self, i):
        self.tab = i
        self.buttons = [type("B", (), {"label": "pestaña %d" % i})()]
        self.host.buttons = self.buttons

    def draw_body(self, *a):
        pass

    def on_key(self, k):
        return False

    def on_mouse(self, *a):
        pass


def env(files=None, snap=None, ask=None, klog=None):
    files = files if files is not None else {}
    runs = Runs()
    g = {
        "tr": lambda s: s, "T": {k: 0 for k in ("field", "line", "sel", "accent", "text", "muted",
                                               "sel_text", "danger", "win")},
        "FW": 8, "FH": 19, "ICONS": {"app": ([], {})}, "acc": lambda k: False, "line_h": lambda: 21,
        "text_w": lambda s: 8 * len(s), "clip_text": lambda s, w: s, "wrap_text": lambda s, w: s.split("\n"),
        "d_focus": lambda *a: None, "d_field": lambda *a: None, "d_scrollbar": lambda *a: None,
        "printable": lambda k: len(k) == 1 and k >= " ", "status_text": lambda st: str(st),
        "Window": FakeWindow, "Prompt": lambda *a: ("prompt",) + a, "home_dir": lambda: "/home/prueba",
        "write_file": lambda *a: None, "klog": lambda m: g.setdefault("_klog", []).append(m),
        "uptime_ms": lambda: g.setdefault("_now", 1000), "include": lambda p: None,
        "AsyncRun": runs.make(runs), "snapshot": snap or (lambda prev=None: {"procs": [], "mem": {}, "vols": [],
                                                                               "svcs": [], "t": 0}),
        "klog_read": klog or (lambda since, n: ([], since, 0)),
        "listdir": lambda p: (_ for _ in ()).throw(OSError(2, "no existe")),
        "SettingsPane": FakePane, "SETTINGS_TAB_ICONS": ("app",) * 7, "TITLE_H": 26, "BORDER": 1,
    }

    def read_file(p):
        if p not in files:
            raise OSError(2, "no existe")
        return files[p].encode()
    g["read_file"] = read_file
    for name in ("kit.py", "../../../../userland/lib/fwrules.py", "cc.py"):
        src = open(os.path.join(LOOK, name), encoding="utf-8").read()
        exec(compile(src, name, "exec"), g)
    if ask is not None:
        g["k_ask"] = ask
    return g, runs


def card(g, title):
    for c in g["_cc"].sections[0].cards:
        if c[0] == title:
            return c
    raise KeyError(title)


def open_cc(g):
    cc = g["ControlCenter"]()
    cc.wm = WM()
    g["_cc"] = cc
    return cc


# ------------------------------------------------------------------ cada indicador, su fuente
SNAP = {"t": 2000, "mem": {"MemTotal": 65536, "MemUsed": 32768},
        "procs": [{"pid": 1, "cpu": 20}, {"pid": 2, "cpu": 15}],
        "vols": [{"path": "/", "free": 100, "blocks": 1000, "bsize": 4096}],
        "svcs": [{"name": "confd", "state": "activo:6"}, {"name": "httpd", "state": "fallido"},
                 {"name": "ucd", "state": "activo:8"}]}


def test_el_panel_dice_lo_que_dicen_sus_fuentes():
    files = {"/proc/version": "PyOS 4.0.0 (CPython 3.6.8, uefi) kernel-sha256 x\n",
             "/proc/uptime": "3725.40 1.0\n", "/proc/kcfs": "oops_irq: 2\noops_syscall: 1\npanico: no\n"}
    asks = []

    def ask(chan, op, args=None, timeout_ms=1500):
        asks.append((chan, op))
        return {"info": {"version": "4.0.0", "channel": "stable", "active": "A", "trial": False},
                "history": []}, None
    g, _ = env(files, snap=lambda prev=None: dict(SNAP), ask=ask)
    cc = open_cc(g)
    dash = cc.sections[0]
    dash.refresh()
    assert card(g, "Sistema")[1:] == ("PyOS 4.0.0", "encendido hace 1 h 02 min", "ok")
    assert card(g, "Procesador")[1] == "..."                 # primera lectura: no hay % todavía
    dash.refresh()
    assert card(g, "Procesador")[1:] == ("35 %", "2 procesos", "ok")
    assert card(g, "Memoria")[1:] == ("32 / 64 MiB (50 %)", "/proc/meminfo", "ok")
    assert card(g, "Disco (datos)")[1:] == ("10 % libre", "0 MiB libres", "aviso")
    assert card(g, "Servicios")[1:] == ("2 en marcha", "con problemas: httpd", "mal")
    assert card(g, "Actualizaciones")[1:] == ("PyOS 4.0.0 (stable)", "conjunto activo A", "ok")
    assert card(g, "KCFS")[1:] == ("3 fallos contenidos (oops)", "desde el arranque · ver Registros", "aviso")
    assert ("uc", "estado") in asks


def test_una_fuente_caida_se_ve_como_desconocida_con_su_motivo():
    def snap(prev=None):
        raise OSError(5, "sin /proc")
    g, _ = env({}, snap=snap, ask=lambda *a, **k: (None, "el servicio uc no contestó en 1500 ms"))
    cc = open_cc(g)
    cc.sections[0].refresh()
    assert card(g, "Procesos")[3] == "?" and "sin /proc" in card(g, "Procesos")[2]
    assert card(g, "Sistema")[1:] == ("?", "?", "?")
    assert card(g, "Actualizaciones")[1:] == ("?", "el servicio uc no contestó en 1500 ms", "?")
    assert card(g, "KCFS")[1:] == ("?", "/proc/kcfs no está", "?")


def test_servicios_sin_svcd():
    s = dict(SNAP, svcs=None)
    g, _ = env({}, snap=lambda prev=None: dict(s), ask=lambda *a, **k: (None, "x"))
    open_cc(g).sections[0].refresh()
    assert card(g, "Servicios")[1:] == ("?", "svcd no contesta", "?")


# ------------------------------------------------------------------ acciones administrativas
def test_instalar_y_volver_piden_confirmacion_y_pasan_por_elevar():
    g, runs = env({}, ask=lambda *a, **k: ({"info": {}, "history": []}, None))
    cc = open_cc(g)
    cc.select(10)
    upd = cc.current()
    labels = [b.label for b in cc.buttons]
    assert labels == ["Buscar", "Descargar", "Instalar", "Volver a la anterior"]
    cc.buttons[2].action()                                      # Instalar
    title, text, buttons, default = cc.wm.messages[-1]
    assert buttons[default][0] == "Cancelar" and runs.started == []   # nada sin confirmar
    buttons[1][1]()                                             # Continuar
    assert runs.started[-1] == ("/bin/elevar.py", ["elevar", "-c", "update.stage", "uc", "instalar"])
    upd.tick(0)
    cc.buttons[3].action()                                      # Volver
    cc.wm.messages[-1][2][1][1]()
    assert runs.started[-1] == ("/bin/elevar.py", ["elevar", "-c", "update.stage", "uc", "volver"])
    upd.tick(0)
    cc.buttons[0].action()                                      # Buscar: sin privilegios
    assert runs.started[-1] == ("/bin/uc.py", ["uc", "buscar"])
    upd.tick(0)
    assert upd.result[0] == "Buscando actualizaciones" and upd.result[1] == 0


def test_no_se_lanzan_dos_operaciones_a_la_vez():
    g, runs = env({}, ask=lambda *a, **k: ({"info": {}, "history": []}, None))
    cc = open_cc(g)
    cc.select(10)
    upd = cc.current()
    upd.start("uno", "/bin/uc.py", ["uc", "buscar"])
    upd.start("dos", "/bin/uc.py", ["uc", "descargar"])
    assert len(runs.started) == 1 and cc.wm.toasts == ["Ya hay una operación en curso"]


# ------------------------------------------------------------------ registros
RECS = [{"seq": 1, "t": 0.5, "level": "info", "sub": "mm", "pid": 0, "msg": "mm: listo"},
        {"seq": 2, "t": 0.6, "level": "warn", "sub": "net", "pid": 0, "msg": "net: sin tarjeta"},
        {"seq": 3, "t": 0.7, "level": "err", "sub": "kcfs", "pid": 0, "msg": "Oops in syscall spawn"}]


def test_registros_filtran_por_nivel_y_busqueda():
    g, _ = env({"/proc/kcfs": "oops_irq: 0\noops_syscall: 1\npanico: no\n"},
               klog=lambda since, n: ([r for r in RECS if r["seq"] > since], 3, 0))
    cc = open_cc(g)
    cc.select(16)
    logs = cc.current()
    logs.tick(10 ** 6)
    assert len(logs.rows()) == 3
    logs.cycle_level()
    assert [r[0].split()[1] for r in logs.rows()] == ["warn", "err"]
    logs.cycle_level()
    assert len(logs.rows()) == 1 and "Oops" in logs.rows()[0][0]
    logs.cycle_level()
    cc.query = "sin tarj"
    assert len(logs.rows()) == 1
    logs.kcfs()
    assert logs.rows() == []                                    # la búsqueda sigue activa
    cc.query = ""
    assert "oops_syscall: 1" in logs.rows()


# ------------------------------------------------------------------ teclado y búsqueda
def test_navegacion_con_teclado_y_busqueda_de_secciones():
    g, _ = env({}, ask=lambda *a, **k: (None, "x"))
    cc = open_cc(g)
    assert cc.current().title == "Panel" and cc.zone == "nav"
    cc.on_key("down")                                          # 5.0.0: luego, lo de Ajustes
    assert cc.current().title == "Apariencia" and [b.label for b in cc.buttons] == ["pestaña 0"]
    titles = [s.title for s in cc.visible()]
    assert titles == ["Panel", "Apariencia", "Iconos", "Perfiles", "Idioma", "Accesibilidad", "Teclado",
                      "Atajos de teclado", "Reloj", "Servicios",
                      "Actualizaciones", "Seguridad", "Red y cortafuegos", "Almacenamiento",
                      "Desarrollo y paquetes", "Monitor", "Registros y diagnóstico", "Sistema"]
    for _ in range(9):
        cc.on_key("down")
    assert cc.current().title == "Actualizaciones" and [b.label for b in cc.buttons][0] == "Buscar"
    for _ in range(9):
        cc.on_key("down")                                      # no pasa del final
    assert cc.current().title == "Sistema"
    cc.on_key("enter")
    assert cc.zone == "body"
    cc.on_key("esc")
    assert cc.zone == "nav"
    for k in "/histor":
        cc.on_key(k)
    assert [s.title for s in cc.visible()] == ["Actualizaciones", "Seguridad", "Desarrollo y paquetes",
                                              "Monitor", "Registros y diagnóstico"]
    cc.on_key("enter")
    assert cc.current().title == "Actualizaciones" and not cc.searching
    cc.on_key("/")
    cc.on_key("esc")
    assert cc.query == "" and len(cc.visible()) == 18
    cc.goto_settings(2)                                        # «Ajustes» > Accesibilidad
    assert cc.current().title == "Accesibilidad" and cc.pane.tab == 2


def test_k_ask_no_cuelga_y_comprueba_el_contrato():
    g, _ = env({})
    st = {"poll": [[1]], "reply": {"v": 1, "ok": True, "info": {"x": 1}}}
    g["chan_connect"] = lambda c: 1
    g["chan_send"] = lambda fd, m: st.setdefault("sent", m)
    g["poll"] = lambda r, w, t: (st["poll"].pop(0) if st["poll"] else [], [])
    g["chan_recv"] = lambda fd: st["reply"]
    g["close"] = lambda fd: None
    assert g["k_ask"]("uc", "estado") == ({"info": {"x": 1}}, None)
    assert st["sent"] == {"v": 1, "op": "estado"}
    rep, err = g["k_ask"]("uc", "estado", timeout_ms=10)        # sin respuesta: no espera más
    assert rep is None and "no contestó en 10 ms" in err
    st["poll"] = [[1]]
    st["reply"] = {"error": "viejo"}
    assert g["k_ask"]("uc", "estado")[1] == "respuesta sin contrato de uc"
    st["poll"] = [[1]]
    st["reply"] = {"v": 1, "ok": False, "error": {"code": "permiso", "msg": "no"}}
    assert g["k_ask"]("uc", "volver")[1] == "no (permiso)"

    def down(c):
        raise OSError(2, "no hay nadie")
    g["chan_connect"] = down
    assert "no está en marcha" in g["k_ask"]("uc", "estado")[1]


# ------------------------------------------------------------------ en LOOK
def test_el_cc_se_abre_en_look_y_se_recorre_con_el_teclado(tmp_path):
    import tests.conftest  # noqa: F401
    from tests.lookdriver import LookSession
    img = str(tmp_path / "pyos.img")
    mkimage.build(img, size_mb=16)
    S = LookSession(img, timeout=120)
    info = {}

    def script(s):
        s.shot("antes")
        s.keys(b"\x1bl", 0.8)                                    # buscador (Alt+L)
        s.keys(b"Control", 0.6)
        s.keys(b"\r", 4.0)
        s.shot("panel", 1.0)
        for k in (b"\x1b[B", b"\x1b[B", b"\r", b"\x1b[B", b"\x1b[B"):   # ↓ ↓ Intro ↓ ↓
            s.keys(k, 0.5)
        s.keys(b"/kcfs", 0.8)
        s.shot("registros", 1.0)
        k = s.machine.kernel
        info["log"] = "\n".join(str(x) for x in list(k.log.buf))
    S.after = ["halt"]
    S.run(script)
    assert not S.errors, S.errors
    log = info["log"]
    m = re.search(r"look: Control Center opened in (\d+) ms", log)
    assert m, log[-3000:]
    info["ms"] = int(m.group(1))
    print("CC_ABIERTO_MS", info["ms"])
    assert "Oops" not in log and "falló" not in log.split("Control Center opened", 1)[1]
    a, b = S.shots["antes"], S.shots["panel"]
    from tests.test_v3_look import px
    changed = sum(1 for y in range(100, 560, 20) for x in range(150, 900, 20) if px(a, x, y) != px(b, x, y))
    assert changed > 200
    assert S.shots["panel"] != S.shots["registros"]


def test_seguridad_lee_sus_fuentes_sin_privilegios():
    g, runs = env({"/etc/pyos/apps.policy": "/root/x.py max=-\n"}, ask=lambda *a, **k: (None, "x"))
    cc = open_cc(g)
    cc.select(11)
    sec = cc.current()
    assert sec.title == "Seguridad" and runs.started[-1] == ("/bin/pysecurity.py", ["pysecurity"])
    sec.tick(0)
    assert sec.lines[0] == "salida de pysecurity"  # argv sin argumentos
    cc.buttons[1].action()
    assert runs.started[-1] == ("/bin/pysecurity.py", ["pysecurity", "sucesos", "100"])
    sec.tick(0)
    cc.buttons[2].action()
    assert runs.started[-1] == ("/bin/usuarios.py", ["usuarios"])
    sec.tick(0)
    cc.buttons[3].action()
    assert sec.lines[0] == "/root/x.py max=-"
    assert all(p != "/bin/elevar.py" for p, a in runs.started)     # nada se eleva desde aquí
    assert sec.on_key("down") is True and sec.sel == 1


def test_red_lee_netd_y_cambia_reglas_solo_con_elevar():
    answers = {"estado": {"net": {"ip": "10.0.2.15", "mask": "255.255.255.0", "gw": "10.0.2.2",
                                  "dns": "10.0.2.3", "method": "dhcp", "link": True, "driver": "e1000",
                                  "mac": "52:54:00:12:34:56"},
                          "rules": 1, "default_in": "allow", "default_out": "allow",
                          "counts": {"in_deny": 4, "out_deny": 0}},
               "reglas": {"rules": [{"dir": "in", "action": "deny", "proto": "tcp", "port": 22,
                                     "uid": None, "remote": None, "hits": 4}],
                          "default_in": "allow", "default_out": "allow"}}
    g, runs = env({}, ask=lambda chan, op, args=None, timeout_ms=1500: (answers[op], None))
    cc = open_cc(g)
    cc.select(12)
    net = cc.current()
    assert net.title == "Red y cortafuegos"
    assert net.lines() == ["  1  bloquear entrada tcp puerto 22  (4)"]
    cc.buttons[3].action()                                      # Borrar regla: confirma primero
    assert runs.started == []
    cc.wm.messages[-1][2][1][1]()
    assert runs.started[-1] == ("/bin/elevar.py", ["elevar", "-c", "net.admin", "cortafuegos", "borrar", "1"])


def test_almacenamiento_y_cuota_con_elevar():
    g, runs = env({}, ask=lambda *a, **k: (None, "x"))
    cc = open_cc(g)
    cc.select(13)
    st = cc.current()
    assert st.title == "Almacenamiento" and runs.started[-1] == ("/bin/almacenamiento.py", ["almacenamiento"])
    st.tick(0)
    cc.buttons[1].action()
    prompt = cc.wm.added[-1]
    prompt[-1]("1000 5")                                        # callback del Prompt
    assert runs.started[-1] == ("/bin/elevar.py", ["elevar", "-c", "fs.admin", "almacenamiento", "cuota", "1000", "5"])


def test_desarrollo_lee_pkg_e_instala_con_elevar():
    g, runs = env({}, ask=lambda *a, **k: (None, "x"))
    cc = open_cc(g)
    cc.select(14)
    dev = cc.current()
    assert dev.title == "Desarrollo y paquetes" and runs.started[-1] == ("/sbin/pkg.py", ["pkg", "list"])
    dev.tick(0)
    cc.buttons[1].action()
    assert runs.started[-1] == ("/sbin/pkg.py", ["pkg", "claves"])
    dev.tick(0)
    cc.buttons[4].action()
    cc.wm.added[-1][-1]("/root/app.pkg")
    assert runs.started[-1] == ("/bin/elevar.py", ["elevar", "-c", "fs.admin", "pkg", "install", "/root/app.pkg"])
    dev.tick(0)
    cc.buttons[5].action()
    cc.wm.added[-1][-1]("dev.editor " + "a" * 64 + " Editor")
    assert runs.started[-1][1][:7] == ["elevar", "-c", "fs.admin", "pkg", "clave", "añadir", "dev.editor"]


def test_monitor_guarda_dos_minutos_de_historial_de_sus_fuentes():
    n = [0]

    def snap(prev=None):
        n[0] += 1
        procs = [{"pid": 1, "name": "init", "rss_kb": 10, "cpu": 0}, {"pid": 9, "name": "spin", "rss_kb": 50,
                                                                       "cpu": 1 + (n[0] * 7) % 99}]
        return {"t": n[0], "procs": procs, "mem": {"MemTotal": 1000, "MemUsed": 10 * (n[0] % 50)},
                "vols": [], "svcs": []}
    g, runs = env({}, snap=snap, ask=lambda *a, **k: (None, "x"))
    g["getpid"] = lambda: 5
    killed = []
    g["kill"] = lambda pid, sig: killed.append(pid)
    g["SIGTERM"] = 15
    cc = open_cc(g)
    cc.select(15)
    mon = cc.current()
    assert mon.title == "Monitor"
    for t in range(200):
        mon.tick(10 ** 6 + t * 1000)
    assert len(mon.cpu) == len(mon.mem) == g["CC_HIST"] == 120
    assert mon.cpu[-1] == 1 + (200 * 7) % 99 and mon.mem[-1] == 10 * (200 % 50) * 100 // 1000
    assert mon.rows()[0].split()[-1] == "spin"                    # el que más CPU gasta, primero
    mon.term()
    assert killed == [] and cc.wm.messages[-1][3] == 0            # confirma antes; foco en Cancelar
    cc.wm.messages[-1][2][1][1]()
    assert killed == [9]
