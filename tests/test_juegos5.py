"""5.0.0 (Bloque A): registro de juegos (.game), API de juegos (/lib/games.py), récords por
usuario y Chess (reglas, IA y partida en la máquina emulada)."""
import os
import re

import pytest

from pyos.__main__ import run_machine
from pyos.hal.emulated import Raw
from pyos.tools import mkimage
from tests.gamescreen import GameConsole
from tests.sysfuzz import add_files

PKG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pyos", "packages")
LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pyos", "userland", "lib")
MEM = 16 << 20


def chess_ns():
    ns = {}
    with open(os.path.join(PKG, "arcade", "lib", "chess.py"), encoding="utf-8") as f:
        exec(compile(f.read(), "chess.py", "exec"), ns)
    return ns


def games_ns(files):
    """games.py en CPython con un sistema de ficheros de mentira ({ruta: bytes})."""
    ns = {"tr": lambda s: s}

    local = "/usr/local/share"

    def alt(p):                           # ruta de respaldo del kernel (fs/volumes.py)
        return local + p[len("/usr/share"):] if p.startswith("/usr/share/") else None

    def listdir(d):
        names = {p[len(d) + 1:].split("/")[0] for p in files if p.startswith(d + "/")}
        a = alt(d + "/")
        if a:
            names |= {p[len(a):].split("/")[0] for p in files if p.startswith(a)}
        if not names:
            raise OSError(2, "no existe")
        return [(n, "file") for n in sorted(names)]

    def read_file(p):
        if p in files:
            return files[p]
        if alt(p) in files:
            return files[alt(p)]
        raise OSError(2, "no existe")
    ns.update(listdir=listdir, read_file=read_file)
    with open(os.path.join(LIB, "games.py"), encoding="utf-8") as f:
        exec(compile(f.read(), "games.py", "exec"), ns)
    return ns


def perft(p, d):
    if d == 0:
        return 1
    n = 0
    for m in p.legal():
        p.make(m, False)
        n += perft(p, d - 1)
        p.unmake()
    return n


# ------------------------------------------------------------------ reglas (CPython)
@pytest.mark.parametrize("fen,depth,nodes", [
    ("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", 3, 8902),
    ("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", 2, 2039),
    ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", 3, 2812),
    ("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", 3, 9467),
    ("rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", 2, 1486),
])
def test_perft_posiciones_de_referencia(fen, depth, nodes):
    """Cuenta de posiciones legales conocidas: enroque, al paso, promociones y clavadas."""
    c = chess_ns()
    p = c["Position"]()
    p.load_fen(fen)
    assert perft(p, depth) == nodes


def test_hacer_y_deshacer_deja_la_posicion_igual():
    c = chess_ns()
    p = c["Position"]()
    p.load_fen("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1")
    k0 = p.key()
    for m in p.legal():
        p.make(m)
        for m2 in p.legal():
            p.make(m2)
            p.unmake()
        p.unmake()
    assert p.key() == k0 and p.keys == [k0] and not p.hist


@pytest.mark.parametrize("fen,moves,want", [
    ("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", ["f2f3", "e7e5", "g2g4", "d8h4"], "mate"),
    ("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1", [], "ahogado"),
    ("8/8/8/4k3/8/8/2K5/6B1 w - - 0 1", [], "material"),
    ("8/8/8/4k3/8/8/2K5/6R1 w - - 100 80", [], "50"),
    ("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
     ["g1f3", "g8f6", "f3g1", "f6g8", "g1f3", "g8f6", "f3g1", "f6g8"], "repeticion"),
    ("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", ["e2e4"], None),
])
def test_final_de_partida(fen, moves, want):
    c = chess_ns()
    p = c["Position"]()
    p.load_fen(fen)
    for t in moves:
        m = p.find(t)
        assert m is not None, t
        p.make(m)
    assert p.status() == want


def test_promocion_al_paso_y_enroque_en_notacion():
    c = chess_ns()
    p = c["Position"]()
    p.load_fen("4k3/1P6/8/8/8/8/8/R3K2R w KQ - 0 1")
    assert p.notation(p.find("b7b8n"), "RDTACP") == "b7-b8=C"
    assert p.notation(p.find("e1g1"), "RDTACP") == "O-O"
    assert p.notation(p.find("e1c1"), "RDTACP") == "O-O-O"
    p.load_fen("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 2")
    m = p.find("e5d6")
    assert m is not None and c["mv_kind"](m) == 1
    assert p.notation(m, "RDTACP") == "e5xd6"


def test_la_ia_ve_el_mate_y_respeta_el_tiempo():
    c = chess_ns()
    p = c["Position"]()
    p.load_fen("r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 2 3")
    t = [0]

    def clock():                         # cada consulta del reloj = 1 ms
        t[0] += 1
        return t[0]
    for level in ("facil", "medio", "dificil"):
        m, s = c["best_move"](p, level, clock, lambda n: 0)
        assert p.notation(m) == "Qh5xf7"
    p = c["Position"]()                  # sin tiempo: sigue dando una jugada legal
    t[0] = 0

    def frozen_late():
        t[0] += 10 ** 6
        return t[0]
    m, s = c["best_move"](p, "dificil", frozen_late)
    assert m in p.legal()


# ------------------------------------------------------------------ registro (CPython)
GOOD = (b"formato: 1\nid: demo\nnombre: Demo\ntipo: terminal\norden: /usr/local/bin/demo.py\n"
        b"puntuacion: baja\nunidad: s\nclave-nueva: se ignora\n")


def test_registro_valida_los_ficheros_game():
    files = {
        "/usr/share/games/snake.game": b"formato: 1\nid: snake\nnombre: Snake\ntipo: terminal\norden: /bin/snake.py\n",
        "/usr/local/share/games/demo.game": GOOD,
        "/usr/local/share/games/snake.game": b"formato: 1\nid: snake\nnombre: Otra\ntipo: terminal\norden: /bin/x.py\n",
        "/usr/local/share/games/malo.game": b"formato: 1\nid: otro\nnombre: X\ntipo: terminal\norden: /bin/x.py\n",
        "/usr/local/share/games/ruta.game": b"formato: 1\nid: ruta\nnombre: X\ntipo: terminal\norden: /tmp/../bin/x.py\n",
        "/usr/local/share/games/tipo.game": b"formato: 1\nid: tipo\nnombre: X\ntipo: web\n",
        "/usr/local/share/games/look.game": b"formato: 1\nid: look\nnombre: X\ntipo: look\n",
        "/usr/local/share/games/grande.game": b"formato: 1\n" + b"#" * 5000,
    }
    g = games_ns(files)
    ids = [x["id"] for x in g["game_list"]()]
    assert ids == ["demo", "snake"]
    demo = g["game_get"]("demo")
    assert demo["origen"] == "tercero" and demo["puntuacion"] == "baja" and demo["marcador"] == "demo"
    assert g["game_get"]("snake")["nombre"] == "Snake"            # gana el del sistema
    bad = dict(g["game_problems"]())
    assert set(bad) == {"/usr/local/share/games/" + n for n in
                        ("snake.game", "malo.game", "ruta.game", "tipo.game", "look.game", "grande.game")}
    for bad_id in ("../etc", "a/b", "", "-x", "Mayus", "x" * 33):
        assert not g["_gm_valid_id"](bad_id)
        assert g["game_get"](bad_id) is None


def test_los_juegos_del_sistema_tienen_un_game_valido():
    files = {}
    for pkg in ("arcade", "juegos", "look"):
        d = os.path.join(PKG, pkg, "usr", "share", "games")
        for n in os.listdir(d):
            with open(os.path.join(d, n), "rb") as f:
                files["/usr/share/games/" + n] = f.read()
    g = games_ns(files)
    assert g["game_problems"]() == []
    ids = {x["id"] for x in g["game_list"]()}
    assert ids == {"snake", "tetris", "pong", "breakout", "invaders", "2048", "minas", "chess",
                   "adivina", "tresenraya", "buscaminas", "serpiente", "busrunner"}   # 5.0.0: BUS RUNNER
    for x in g["game_list"]():
        if x["tipo"] == "terminal":
            prog = x["orden"].rsplit("/", 1)[1]
            assert any(os.path.exists(os.path.join(PKG, p, "bin", prog)) for p in ("arcade", "juegos")), prog


# ------------------------------------------------------------------ en la máquina (PVM)
@pytest.fixture(scope="module")
def image(tmp_path_factory):
    p = str(tmp_path_factory.mktemp("j5") / "pyos.img")
    mkimage.build(p, size_mb=8)
    return p


def play(image, steps, timeout=60):
    con = GameConsole(steps, timeout=timeout)
    run_machine(image, MEM, lambda: con, max_reboots=1)
    assert "Traceback" not in con.transcript, con.transcript[con.transcript.find("Traceback"):]
    return con


PROBE = b'''
include("/lib/games.py")
def main(argv):
    print("JUEGOS", " ".join(g["id"] for g in game_list()))
    print("ANTIGUO", score_best("antiguo"), score_best("ajeno"))
    print("PUESTOS", score_submit("prueba", 50), score_submit("prueba", 70), score_submit("prueba", 10))
    print("TABLA", [v for v, t, e in score_table("prueba")])
    for i in range(12):
        score_submit("tiempos", 100 - i, "", "baja")
    print("BAJA", [v for v, t, e in score_table("tiempos", "baja")])
    print("MALO", score_submit("../x", 5), score_best("../x"))
    include("/lib/tui.py")
    print("AJENO", highscore("ajeno", 99), score_best("ajeno"))
    return 0
'''


def test_api_de_juegos_en_la_pvm(image):
    """Récords por usuario; lo antiguo de /var/games solo si es propio; un récord de otro
    usuario ya no rompe el juego (fallo de la línea base de la 5.0.0)."""
    add_files(image, {"/root/api.py": PROBE, "/var/games/ajeno": b"40\n"})       # de root
    con = play(image, ["echo 30 > /var/games/antiguo", "/root/api.py",
                       "cat /root/.pyos/juegos/prueba.txt", "halt"])
    t = con.transcript
    juegos = re.search(r"JUEGOS (.*)", t).group(1).split()
    assert "chess" in juegos and "buscaminas" in juegos and "snake" in juegos
    assert "ANTIGUO 30 None" in t                   # el suyo sí, el de root no
    assert "PUESTOS 1 1 3" in t
    assert "TABLA [70, 50, 10]" in t
    assert "BAJA [89, 90, 91, 92, 93, 94, 95, 96, 97, 98]" in t
    assert "MALO 0 None" in t
    assert "AJENO 0 99" in t                        # guarda el suyo, no toca el de root
    assert re.search(r"^70\t\d+\t$", t, re.M)


def test_arcade_lista_chess_desde_el_registro(image):
    con = play(image, ["arcade", Raw(b"q", 2.0), "halt"])
    assert con.find("Snake", "Tetris", "Minas", "Chess", "récord")


def test_chess_mate_del_loco_entre_dos(image):
    steps = ["chess", Raw(b"\x1b[B", 1.5), Raw(b"\x1b[B", 0.3), Raw(b"\r", 0.3)]
    for t in ("f2f3", "e7e5", "g2g4", "d8h4"):
        steps.append(Raw(t.encode() + b"\r", 0.6))
    steps += [Raw(b"q", 1.0), "halt"]
    con = play(image, steps)
    snap = con.find("Jaque mate")
    assert snap and "ganan las negras" in snap and "h4#" in snap


def test_chess_contra_la_ia_responde_con_una_jugada_legal(image):
    steps = ["chess", Raw(b"\x1b[D", 1.5), Raw(b"\r", 0.3), Raw(b"e2e4\r", 4.0), Raw(b"q", 0.5),
             Raw(b"s", 1.0), "halt"]
    con = play(image, steps, timeout=90)
    snap = con.find("1. e2-e4")
    assert snap, con.snapshots[-1] if con.snapshots else con.transcript[-2000:]
    line = [l for l in snap.splitlines() if "1. e2-e4" in l][0]
    assert len(line.split("e2-e4", 1)[1].strip()) >= 4    # la IA (nivel fácil) ya ha contestado


REG = b'''
include("/lib/games.py")
def main(argv):
    g = game_get("holajuego")
    print("REG", g["origen"], g["fichero"], game_program(g))
    return 0
'''


def test_plantilla_juego_del_sdk_se_instala_y_se_registra(tmp_path):
    """Un paquete local hecho con la plantilla «juego»: su .game va a /usr/local/share/games y
    el programa se lanza como /bin/holajuego.py (el kernel lo busca en /usr/local/bin)."""
    from pyos.hal.emulated import elevated
    from pyos.tools import sdk
    from tests.test_sec import boot
    img = str(tmp_path / "p.img")
    mkimage.build(img, size_mb=8)
    sdk.nuevo(str(tmp_path / "juego"), "juego")
    pkg = sdk.empaquetar(str(tmp_path / "juego"), str(tmp_path / "juego.pkg"))
    add_files(img, {"/root/juego.pkg": open(pkg, "rb").read(), "/root/reg.py": REG})
    out = boot(img, [*elevated("pkg install /root/juego.pkg"), "/root/reg.py", "halt"])
    assert "instalado holajuego 1.0.0 (2 ficheros" in out
    assert "REG tercero /usr/local/share/games/holajuego.game /bin/holajuego.py" in out   # respaldo


def test_pkg_pone_usr_share_donde_lo_busca_el_kernel(tmp_path):
    """Defecto de la 4.0.0 hallado en la 5.0.0: un paquete opcional con ficheros en usr/share
    los dejaba en /usr/local/usr/share, fuera de la ruta de respaldo (/usr/local/share): sus
    apps de LOOK y sus .game no aparecían."""
    from pyos.hal.emulated import elevated
    from pyos.tools import sdk
    from tests.test_sec import boot
    d = tmp_path / "app"
    (d / "usr" / "share" / "look" / "apps").mkdir(parents=True)
    (d / "PKGINFO").write_text("name: appdemo\nversion: 1.0.0\ndescription: demo\ndepends:\n")
    (d / "usr" / "share" / "look" / "apps" / "appdemo.py").write_text("LOOK_APPS.append(('Demo', 'app', None))\n")
    img = str(tmp_path / "p.img")
    mkimage.build(img, size_mb=8)
    pkg = sdk.empaquetar(str(d), str(tmp_path / "app.pkg"))
    add_files(img, {"/root/app.pkg": open(pkg, "rb").read()})
    out = boot(img, [*elevated("pkg install /root/app.pkg"), "ls /usr/share/look/apps",
                     "ls /usr/local/share/look/apps", *elevated("pkg remove appdemo"),
                     "ls /usr/local/share/look/apps", "halt"])
    assert out.count("appdemo.py") == 2, out[out.find("pkg install"):]
    assert "quitado appdemo" in out or "desinstalado appdemo" in out, out[-1500:]


def test_el_lanzador_de_look_abre_chess_en_una_terminal(tmp_path):
    """Juegos (LOOK) → C (Chess) → Intro: el juego corre en una Terminal de LOOK."""
    import time
    from tests.lookdriver import LookSession
    from tests.test_look import ICON, exit_look
    img = str(tmp_path / "l.img")
    mkimage.build(img, size_mb=16)
    S = LookSession(img)
    seen = {}

    def script(s):
        s.click(*ICON(6), double=True)                  # Juegos
        time.sleep(0.8)
        s.keys(b"c", 0.4)                               # Chess
        s.keys(b"\r", 2.5)
        seen["procs"] = sorted(p.name for p in s.machine.kernel.procs.values())
        s.keys(b"q", 0.8)                               # menú de Chess: salir
        exit_look(s)
    S.run(script)
    assert not S.errors, S.errors
    assert "chess.py" in seen["procs"], seen
