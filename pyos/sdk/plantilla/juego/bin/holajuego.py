# holajuego — plantilla de juego del SDK de PyOS 5.0 (API de juegos 1, docs/JUEGOS.md).
# Pantalla completa con /lib/tui.py y récords del usuario con /lib/games.py.
# Adivina un número del 1 al 100: flechas arriba/abajo lo cambian, Intro lo prueba.


def partida(scr, rng):
    secreto = rng.randint(1, 100)
    valor = 50
    intentos = 0
    pista = "Elige un número y pulsa Intro"
    while True:
        scr.clear()
        scr.center(2, "HOLA JUEGO")
        scr.center(5, "Número: %3d" % valor)
        scr.center(7, pista)
        scr.center(9, "Intentos: %d" % intentos)
        mejor = score_best("holajuego")
        scr.center(11, "Tu récord: %s" % (mejor if mejor is not None else "-"))
        scr.center(scr.rows - 2, "↑/↓ cambiar · Intro probar · Q salir")
        scr.present()
        k = scr.wait_key()
        if k in ("q", "esc"):
            return None
        if k == "up":
            valor = min(100, valor + 1)
        elif k == "down":
            valor = max(1, valor - 1)
        elif k == "enter":
            intentos += 1
            if valor == secreto:
                return intentos
            pista = "Más alto" if valor < secreto else "Más bajo"


def jugar(scr):
    rng = Rng()
    while True:
        intentos = partida(scr, rng)
        if intentos is None:
            return 0
        puesto = score_submit("holajuego", intentos)   # "puntuacion: baja": menos es mejor
        scr.center(13, "¡Acertaste en %d intentos!%s" % (intentos, "  Nuevo récord." if puesto == 1 else ""))
        scr.center(15, "Intro: otra · Q: salir")
        scr.present()
        while True:
            k = scr.wait_key()
            if k in ("enter", "space"):
                break
            if k in ("q", "esc"):
                return 0


def main(argv):
    include("/lib/tui.py")                         # carga también /lib/games.py
    return run_game(jugar)
