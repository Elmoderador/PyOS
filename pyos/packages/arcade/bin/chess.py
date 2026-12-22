# chess — ajedrez contra la IA o entre dos personas en el mismo equipo (PyOS Arcade, 5.0.0).
# Flechas mueven el cursor, Intro elige pieza y casilla; también se puede escribir la jugada
# (e2e4, e7e8d). U deshace, V gira el tablero, R se rinde, N partida nueva, Q o Esc salen.
# Reglas e IA en /lib/chess.py; récords (ganar en menos jugadas) con /lib/games.py.

LEVEL_NAMES = (("facil", tr("Fácil")), ("medio", tr("Medio")), ("dificil", tr("Difícil")))
CMD_KEYS = "uvrnq"


def piece_letters():
    # rey, dama, torre, alfil, caballo, peón (cada idioma pone las suyas; 6 letras distintas)
    s = tr("RDTACP")
    return s if len(s) == 6 else "KQRBNP"


def glyph(p, letters):
    if p == 0 or p == OFF:
        return " "
    a = p if p > 0 else -p
    ch = letters[(KING, QUEEN, ROOK, BISHOP, KNIGHT, PAWN).index(a)]
    return ch.upper() if p > 0 else ch.lower()


class Game:
    def __init__(self, scr, rng, mode, color, level):
        self.scr = scr
        self.rng = rng
        self.mode = mode                    # "ia" o "dos"
        self.color = color                  # bando del jugador contra la IA
        self.level = level
        self.pos = Position()
        self.letters = piece_letters()
        self.flip = mode == "ia" and color == BLACK
        self.cur = 35 if not self.flip else 85      # e2 / e7
        self.sel = 0
        self.buf = ""
        self.msg = ""
        self.moves = []                     # (texto, bando)
        self.captured = []
        self.ch = 2 if scr.rows >= 23 else 1
        self.queue = []                     # teclas leídas de una vez (al escribir rápido)

    # ------------------------------------------------------------ dibujo
    def cell_at(self, row, col):
        """(fila, columna de pantalla) de la esquina de la casilla (fila 0..7, col 0..7 en pantalla)."""
        return 2 + row * self.ch, 3 + col * 5

    def screen_rc(self, sq):
        f = (sq - 21) % 10
        r = (sq - 21) // 10
        if self.flip:
            return r, 7 - f
        return 7 - r, f

    def sq_from_rc(self, row, col):
        if self.flip:
            return 21 + (7 - col) + 10 * row
        return 21 + col + 10 * (7 - row)

    def draw(self, thinking=False):
        scr = self.scr
        pos = self.pos
        scr.clear()
        scr.put(0, 3, tr("CHESS · PyOS Arcade"))
        last = self.pos.hist[-1][0] if self.pos.hist else 0
        lf, lt = (mv_from(last), mv_to(last)) if last else (0, 0)
        for row in range(8):
            y, _ = self.cell_at(row, 0)
            rank = self.sq_from_rc(row, 0)
            scr.put(y + self.ch - 1, 1, str((rank - 21) // 10 + 1))
            for col in range(8):
                sq = self.sq_from_rc(row, col)
                yy, x = self.cell_at(row, col)
                f = (sq - 21) % 10
                r = (sq - 21) // 10
                bg = SHADE if (f + r) % 2 == 0 else " "
                g = glyph(pos.b[sq], self.letters)
                if sq == self.cur:
                    mid = bg + RIGHT + g + LEFT + bg
                elif sq == self.sel:
                    mid = bg + "[" + g + "]" + bg
                elif g != " ":
                    mid = bg + " " + g + " " + bg
                else:
                    mid = bg * 5
                if self.ch == 2:
                    top = bg * 5
                    if sq == self.sel:
                        top = bg + "===" + bg
                    elif sq == lf or sq == lt:
                        top = bg + bg + "." + bg + bg
                    scr.put(yy, x, top)
                    scr.put(yy + 1, x, mid)
                else:
                    scr.put(yy, x, mid)
        files = "abcdefgh" if not self.flip else "hgfedcba"
        yb = 2 + 8 * self.ch
        scr.put(yb, 3, "".join("  %s  " % c for c in files))
        self.draw_panel(thinking)

    def draw_panel(self, thinking):
        scr = self.scr
        pos = self.pos
        x = 46
        w = scr.cols - x - 1
        y = 2
        side = tr("Blancas") if pos.side == WHITE else tr("Negras")
        scr.put(y, x, (tr("Turno: %s") % side)[:w])
        y += 1
        if self.mode == "ia":
            lv = [n for k, n in LEVEL_NAMES if k == self.level][0]
            you = tr("Blancas") if self.color == WHITE else tr("Negras")
            scr.put(y, x, (tr("Tú: %s · Nivel: %s") % (you, lv))[:w])
        else:
            scr.put(y, x, tr("Dos jugadores")[:w])
        y += 2
        if thinking:
            scr.put(y, x, tr("Pensando...")[:w])
        elif pos.in_check():
            scr.put(y, x, tr("¡Jaque!")[:w])
        y += 1
        if self.msg:
            scr.put(y, x, self.msg[:w])
        y += 2
        for s, label in ((WHITE, tr("Capturan blancas:")), (BLACK, tr("Capturan negras:"))):
            got = "".join(glyph(p, self.letters) for p in self.captured if (p > 0) != (s > 0))
            scr.put(y, x, (label + " " + got)[:w])
            y += 1
        y += 1
        n = len(self.moves)
        start = max(0, (n + 1) // 2 - 6)
        for i in range(start, (n + 1) // 2):
            w1 = self.moves[2 * i][0]
            b1 = self.moves[2 * i + 1][0] if 2 * i + 1 < n else ""
            scr.put(y, x, ("%3d. %-11s %s" % (i + 1, w1, b1))[:w])
            y += 1
        hy = scr.rows - 3
        scr.put(hy, 1, (tr("Jugada: ") + self.buf + "_")[:scr.cols - 2])
        scr.put(hy + 1, 1, tr("Flechas + Intro, o escribe e2e4 · U deshacer · V girar · R rendirse")[:scr.cols - 2])
        scr.put(hy + 2, 1, tr("N partida nueva · Q salir")[:scr.cols - 2])

    # ------------------------------------------------------------ jugadas
    def push(self, m):
        pos = self.pos
        txt = pos.notation(m, self.letters)
        cap = pos.b[mv_to(m)]
        if mv_kind(m) == 1:
            cap = -PAWN * pos.side
        self.captured.append(cap)
        self.moves.append((txt, pos.side))
        pos.make(m)
        if pos.in_check():
            self.moves[-1] = (txt + ("#" if not pos.legal() else "+"), self.moves[-1][1])

    def undo(self):
        if not self.pos.hist:
            return
        self.pos.unmake()
        self.moves.pop()
        self.captured.pop()

    def ai_turn(self):
        return self.mode == "ia" and self.pos.side != self.color

    def promo_choice(self):
        scr = self.scr
        opts = self.letters[1:5].lower()          # dama torre alfil caballo
        self.msg = tr("Promoción: %s") % " ".join(opts.upper())
        self.draw()
        scr.present()
        while True:
            k = self.key()
            if k in ("esc",):
                return 0
            if len(k) == 1 and k in opts:
                return (QUEEN, ROOK, BISHOP, KNIGHT)[opts.index(k)]
            if k == "enter":
                return QUEEN

    def try_move(self, frm, to, promo_letter=None):
        cands = [m for m in self.pos.legal() if mv_from(m) == frm and mv_to(m) == to]
        if not cands:
            return False
        if mv_promo(cands[0]):
            pr = promo_letter or self.promo_choice()
            if not pr:
                return False
            cands = [m for m in cands if mv_promo(m) == pr]
        self.push(cands[0])
        return True

    def typed(self):
        t = self.buf
        self.buf = ""
        frm = sq_parse(t[0:2])
        to = sq_parse(t[2:4])
        if frm is None or to is None:
            self.msg = tr("Jugada no válida: %s") % t
            return
        pr = None
        if len(t) > 4:
            opts = self.letters[1:5].lower()
            if t[4] in opts:
                pr = (QUEEN, ROOK, BISHOP, KNIGHT)[opts.index(t[4])]
            elif t[4] in "qrbn":
                pr = (QUEEN, ROOK, BISHOP, KNIGHT)["qrbn".index(t[4])]
        if not self.try_move(frm, to, pr):
            self.msg = tr("Jugada no válida: %s") % t
        else:
            self.msg = ""
            self.sel = 0

    def move_cursor(self, k):
        row, col = self.screen_rc(self.cur)
        if k == "up":
            row = max(0, row - 1)
        elif k == "down":
            row = min(7, row + 1)
        elif k == "left":
            col = max(0, col - 1)
        elif k == "right":
            col = min(7, col + 1)
        self.cur = self.sq_from_rc(row, col)

    def press(self):
        pos = self.pos
        p = pos.b[self.cur]
        if self.sel and self.cur != self.sel:
            if self.try_move(self.sel, self.cur):
                self.sel = 0
                self.msg = ""
                return
        if p != 0 and (p > 0) == (pos.side > 0):
            self.sel = 0 if self.sel == self.cur else self.cur
            self.msg = ""
        elif self.sel:
            self.msg = tr("No se puede mover ahí")

    def ask(self, question):
        self.msg = question
        self.draw()
        self.scr.present()
        k = self.key()
        self.msg = ""
        return k in ("s", "y", "o", "j", "b", "enter")

    def key(self):
        while not self.queue:
            self.queue = self.scr.keys()
            if not self.queue:
                sleep_ms(30)
        return self.queue.pop(0)

    # ------------------------------------------------------------ bucle
    def run(self):
        """'nueva', 'menu' o None (salir)."""
        scr = self.scr
        while True:
            st = self.pos.status()
            if st is not None:
                return self.finish(st)
            if self.ai_turn():
                self.draw(True)
                scr.present()
                m, s = best_move(self.pos, self.level, uptime_ms, self.rng.randint0)
                if m is not None:
                    self.push(m)
                continue
            if not self.queue:
                self.draw()
                scr.present()
            k = self.key()
            if k in ("up", "down", "left", "right"):
                self.move_cursor(k)
            elif k == "enter":
                if len(self.buf) >= 4:
                    self.typed()
                elif self.buf:
                    self.msg = tr("Jugada incompleta: %s") % self.buf
                else:
                    self.press()
            elif k == "space":
                self.press()
            elif k == "backspace":
                self.buf = self.buf[:-1]
            elif k == "esc":
                if self.buf or self.sel:
                    self.buf = ""
                    self.sel = 0
                    self.msg = ""
                elif self.ask(tr("¿Salir de la partida? (S/N)")):
                    return None
            elif len(k) == 1 and (self.buf or k not in CMD_KEYS):
                if len(self.buf) < 4 and k in "abcdefgh12345678":
                    self.buf += k
                elif len(self.buf) == 4 and k.isalpha():
                    self.buf += k
            elif k == "u":
                self.undo()
                if self.mode == "ia" and self.ai_turn() and self.pos.hist:
                    self.undo()
                self.sel = 0
                self.msg = ""
            elif k == "v":
                self.flip = not self.flip
            elif k == "r":
                if self.ask(tr("¿Rendirte? (S/N)")):
                    return self.finish("rendicion")
            elif k == "n":
                if self.ask(tr("¿Empezar otra partida? (S/N)")):
                    return "nueva"
            elif k == "q":
                if self.ask(tr("¿Salir de la partida? (S/N)")):
                    return None

    def finish(self, st):
        pos = self.pos
        scr = self.scr
        winner = 0
        if st == "mate":
            winner = -pos.side
            text = tr("Jaque mate: ganan las blancas.") if winner == WHITE else \
                tr("Jaque mate: ganan las negras.")
        elif st == "rendicion":
            winner = -self.color if self.mode == "ia" else -pos.side
            text = tr("Abandono: ganan las blancas.") if winner == WHITE else \
                tr("Abandono: ganan las negras.")
        elif st == "ahogado":
            text = tr("Tablas por ahogado.")
        elif st == "50":
            text = tr("Tablas por la regla de las 50 jugadas.")
        elif st == "repeticion":
            text = tr("Tablas por triple repetición.")
        else:
            text = tr("Tablas por material insuficiente.")
        extra = ""
        if self.mode == "ia" and st != "rendicion" and winner == self.color:
            mine = len([1 for t, s in self.moves if s == self.color])
            place = score_submit("chess-" + self.level, mine, "", "baja")
            best = score_best("chess-" + self.level, "baja")
            extra = tr("Has ganado en %d jugadas.") % mine
            if place == 1:
                extra += " " + tr("¡Nuevo récord!")
            elif best is not None:
                extra += " " + (tr("Récord: %d jugadas.") % best)
        self.sel = 0
        self.cur = 0
        self.msg = text
        self.draw()
        y = scr.rows - 6
        scr.put(y, 46, extra[:scr.cols - 47])
        scr.put(y + 1, 46, tr("Intro: otra · M: menú · Q: salir")[:scr.cols - 47])
        scr.present()
        sleep_ms(300)
        scr.keys()
        while True:
            k = scr.wait_key()
            if k in ("enter", "space"):
                return "nueva"
            if k == "m":
                return "menu"
            if k in ("q", "esc"):
                return None


def menu(scr):
    """(modo, color, nivel) o None."""
    opts = [("ia", WHITE), ("ia", BLACK), ("dos", WHITE)]
    labels = [tr("Contra la IA, con blancas"), tr("Contra la IA, con negras"),
              tr("Dos jugadores en este equipo")]
    sel = 0
    lvl = 1
    while True:
        scr.clear()
        top = max(1, (scr.rows - 16) // 2)
        scr.center(top, tr("CHESS · PyOS Arcade"))
        w = 50
        left = (scr.cols - w) // 2
        scr.box(top + 2, left, len(labels) + 6, w, True)
        for i, lab in enumerate(labels):
            scr.put(top + 4 + i, left + 3, (RIGHT if i == sel else " ") + " " + lab)
        lv = "  ".join(("[%s]" if i == lvl else " %s ") % n for i, (k, n) in enumerate(LEVEL_NAMES))
        scr.put(top + 5 + len(labels), left + 3, tr("Nivel:") + " " + lv)
        for i, (k, n) in enumerate(LEVEL_NAMES):
            best = score_best("chess-" + k, "baja")
            if best is not None:
                scr.put(top + 9 + len(labels) + i, left + 3,
                        tr("Récord en %s: %d jugadas") % (n, best))
        scr.center(top + 8 + len(labels), tr("↑/↓ modo · ←/→ nivel · Intro jugar · Q salir"))
        scr.present()
        k = scr.wait_key()
        if k in ("q", "esc"):
            return None
        if k == "up":
            sel = (sel - 1) % len(labels)
        elif k == "down":
            sel = (sel + 1) % len(labels)
        elif k == "left":
            lvl = (lvl - 1) % len(LEVEL_NAMES)
        elif k == "right":
            lvl = (lvl + 1) % len(LEVEL_NAMES)
        elif k in ("enter", "space"):
            mode, color = opts[sel]
            return mode, color, LEVEL_NAMES[lvl][0]


def play(scr):
    rng = Rng()
    rng.randint0 = lambda n: rng.next() % n
    choice = menu(scr)
    while choice is not None:
        mode, color, level = choice
        res = Game(scr, rng, mode, color, level).run()
        if res == "nueva":
            continue
        if res == "menu":
            choice = menu(scr)
        else:
            choice = None
    return 0


def main(argv):
    include("/lib/tui.py")
    include("/lib/chess.py")
    return run_game(play)
