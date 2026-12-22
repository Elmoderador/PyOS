# arcade — menú de los juegos de PyOS.
# 5.0.0: la lista sale del registro de juegos (/usr/share/games/*.game, docs/JUEGOS.md): los de
# tipo «terminal». Si el registro estuviera vacío, se usa la lista de siempre.
GAMES = [
    ("snake", tr("Snake"), tr("come y crece sin morderte")),
    ("tetris", tr("Tetris"), tr("encaja piezas, haz líneas")),
    ("pong", tr("Pong"), tr("contra la máquina, a 7")),
    ("breakout", tr("Breakout"), tr("rompe el muro de ladrillos")),
    ("invaders", tr("Invaders"), tr("oleadas de alienígenas")),
    ("2048", "2048", tr("suma fichas hasta 2048")),
    ("minas", tr("Minas"), tr("buscaminas clásico")),
]


def catalog():
    """[(ruta, nombre, descripción, marcador, orden)] de los juegos de terminal registrados."""
    classic = [p for p, n, d in GAMES]
    found = [g for g in game_list() if g["tipo"] == "terminal"]
    # el orden de siempre (y sus números) primero; luego los del Arcade y después el resto
    found.sort(key=lambda g: (classic.index(g["id"]) if g["id"] in classic else len(classic),
                              0 if g["paquete"] == "arcade" else 1, tr(g["nombre"]).lower()))
    out = []
    for g in found:
        path = game_program(g)
        if path is not None:
            out.append((path, tr(g["nombre"]), tr(g["descripcion"]), g["marcador"], g["puntuacion"]))
    if not out:
        out = [("/bin/" + p + ".py", n, d, p, "alta") for p, n, d in GAMES]
    return out


LOGO = [
    " ___  _  _  ___  ___     _   ___  ___   _   ___  ___ ",
    "| _ \\| || |/ _ \\/ __|   /_\\ | _ \\/ __| /_\\ |   \\| __|",
    "|  _/ \\_, | (_) \\__ \\  / _ \\|   / (__ / _ \\| |) | _| ",
    "|_|   |__/ \\___/|___/ /_/ \\_\\_|_\\\\___/_/ \\_\\___/|___|",
]


def menu(scr, games):
    sel = 0
    first = 0
    while True:
        scr.clear()
        room = max(3, scr.rows - 13)              # filas para la lista (logo, marco y ayuda)
        n = min(len(games), room)
        top = max(1, (scr.rows - (n + 12)) // 2)
        for i, line in enumerate(LOGO):
            scr.center(top + i, line)
        w = 60
        left = (scr.cols - w) // 2
        if sel < first:
            first = sel
        if sel >= first + n:
            first = sel - n + 1
        scr.box(top + 6, left, n + 4, w, True)
        for i in range(first, first + n):
            path, name, desc, mark, order = games[i]
            pick = RIGHT if i == sel else " "
            best = score_best(mark, order) if order != "no" else None
            line = "%s %2d. %-10s %-28s %8s" % (pick, i + 1, name[:10], desc[:28],
                                                best if best is not None else "-")
            scr.put(top + 8 + i - first, left + 2, line)
        scr.put(top + 7, left + 48, tr("récord"))
        scr.center(top + n + 11, tr("↑/↓ elegir · Intro jugar · número directo · Q salir"))
        scr.present()
        k = scr.wait_key()
        if k in ("q", "esc"):
            return None
        if k in ("up", "w"):
            sel = (sel - 1) % len(games)
        elif k in ("down", "s"):
            sel = (sel + 1) % len(games)
        elif k in ("enter", "space"):
            return games[sel][0]
        elif len(k) == 1 and "1" <= k <= "9" and int(k) <= len(games):
            return games[int(k) - 1][0]


def main(argv):
    include("/lib/tui.py")
    games = catalog()
    while True:
        path = run_game(lambda scr: menu(scr, games))
        if path is None:
            return 0
        prog = path.rsplit("/", 1)[-1][:-3]
        pid = spawn(path, [prog])
        setfg([pid])
        waitpid(pid)
        setfg([getpid()])
