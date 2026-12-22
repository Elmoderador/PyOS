# /lib/chess.py — reglas de ajedrez e IA para Chess (PyOS Arcade, 5.0.0).
#
# Sin syscalls ni import: se carga con include("/lib/chess.py") y también se prueba en CPython.
# Límites de la PVM: sin generadores ni import; todo con listas y enteros.
#
# Tablero de buzón 10x12 (lista de 120): a1 = 21, h1 = 28, a8 = 91, h8 = 98; las casillas de
# fuera valen OFF. Piezas: blancas positivas, negras negativas.
#   1 peón · 2 caballo · 3 alfil · 4 torre · 5 dama · 6 rey
# Jugada = entero: origen | destino << 7 | promoción << 14 | tipo << 17
#   tipo: 0 normal · 1 al paso · 2 enroque · 3 avance doble del peón

CHESS_API = 1
OFF = 99
PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING = 1, 2, 3, 4, 5, 6
WHITE, BLACK = 1, -1
KNIGHT_D = (-21, -19, -12, -8, 8, 12, 19, 21)
BISHOP_D = (-11, -9, 9, 11)
ROOK_D = (-10, -1, 1, 10)
KING_D = (-11, -10, -9, -1, 1, 9, 10, 11)
VALUE = (0, 100, 320, 330, 500, 900, 0)
MATE = 100000
# castling: 1 = blancas corto, 2 = blancas largo, 4 = negras corto, 8 = negras largo
CASTLE_MASK = [15] * 120
CASTLE_MASK[21] = 13
CASTLE_MASK[25] = 12
CASTLE_MASK[28] = 14
CASTLE_MASK[91] = 7
CASTLE_MASK[95] = 3
CASTLE_MASK[98] = 11

# Tablas de posición (desde las blancas, fila 8 arriba). Valores pequeños: solo desempatan.
_PST_RAW = {
    PAWN: [0, 0, 0, 0, 0, 0, 0, 0,
           50, 50, 50, 50, 50, 50, 50, 50,
           10, 10, 20, 30, 30, 20, 10, 10,
           5, 5, 10, 25, 25, 10, 5, 5,
           0, 0, 0, 20, 20, 0, 0, 0,
           5, -5, -10, 0, 0, -10, -5, 5,
           5, 10, 10, -20, -20, 10, 10, 5,
           0, 0, 0, 0, 0, 0, 0, 0],
    KNIGHT: [-50, -40, -30, -30, -30, -30, -40, -50,
             -40, -20, 0, 0, 0, 0, -20, -40,
             -30, 0, 10, 15, 15, 10, 0, -30,
             -30, 5, 15, 20, 20, 15, 5, -30,
             -30, 0, 15, 20, 20, 15, 0, -30,
             -30, 5, 10, 15, 15, 10, 5, -30,
             -40, -20, 0, 5, 5, 0, -20, -40,
             -50, -40, -30, -30, -30, -30, -40, -50],
    BISHOP: [-20, -10, -10, -10, -10, -10, -10, -20,
             -10, 0, 0, 0, 0, 0, 0, -10,
             -10, 0, 5, 10, 10, 5, 0, -10,
             -10, 5, 5, 10, 10, 5, 5, -10,
             -10, 0, 10, 10, 10, 10, 0, -10,
             -10, 10, 10, 10, 10, 10, 10, -10,
             -10, 5, 0, 0, 0, 0, 5, -10,
             -20, -10, -10, -10, -10, -10, -10, -20],
    ROOK: [0, 0, 0, 0, 0, 0, 0, 0,
           5, 10, 10, 10, 10, 10, 10, 5,
           -5, 0, 0, 0, 0, 0, 0, -5,
           -5, 0, 0, 0, 0, 0, 0, -5,
           -5, 0, 0, 0, 0, 0, 0, -5,
           -5, 0, 0, 0, 0, 0, 0, -5,
           -5, 0, 0, 0, 0, 0, 0, -5,
           0, 0, 0, 5, 5, 0, 0, 0],
    QUEEN: [-20, -10, -10, -5, -5, -10, -10, -20,
            -10, 0, 0, 0, 0, 0, 0, -10,
            -10, 0, 5, 5, 5, 5, 0, -10,
            -5, 0, 5, 5, 5, 5, 0, -5,
            0, 0, 5, 5, 5, 5, 0, -5,
            -10, 5, 5, 5, 5, 5, 0, -10,
            -10, 0, 5, 0, 0, 0, 0, -10,
            -20, -10, -10, -5, -5, -10, -10, -20],
    KING: [-30, -40, -40, -50, -50, -40, -40, -30,
           -30, -40, -40, -50, -50, -40, -40, -30,
           -30, -40, -40, -50, -50, -40, -40, -30,
           -30, -40, -40, -50, -50, -40, -40, -30,
           -20, -30, -30, -40, -40, -30, -30, -20,
           -10, -20, -20, -20, -20, -20, -20, -10,
           20, 20, 0, 0, 0, 0, 20, 20,
           20, 30, 10, 0, 0, 10, 30, 20],
}


def _build_pst():
    """PST[pieza con signo + 6][casilla]: puntos desde el punto de vista de las blancas."""
    out = [None] * 13
    for p in range(1, 7):
        w = [0] * 120
        b = [0] * 120
        raw = _PST_RAW[p]
        for r in range(8):
            for f in range(8):
                sq = 21 + f + 10 * r
                w[sq] = VALUE[p] + raw[(7 - r) * 8 + f]
                b[sq] = -(VALUE[p] + raw[r * 8 + f])
        out[6 + p] = w
        out[6 - p] = b
    return out


PST = _build_pst()


def sq_name(sq):
    return "abcdefgh"[(sq - 21) % 10] + str((sq - 21) // 10 + 1)


def sq_parse(s):
    """'e2' -> 35; None si no es una casilla."""
    if len(s) != 2 or s[0] not in "abcdefgh" or s[1] not in "12345678":
        return None
    return 21 + "abcdefgh".index(s[0]) + 10 * (int(s[1]) - 1)


def mv(frm, to, promo=0, kind=0):
    return frm | (to << 7) | (promo << 14) | (kind << 17)


def mv_from(m):
    return m & 127


def mv_to(m):
    return (m >> 7) & 127


def mv_promo(m):
    return (m >> 14) & 7


def mv_kind(m):
    return m >> 17


class Position:
    """Una posición con su historia (para deshacer y para la triple repetición)."""

    def __init__(self):
        self.reset()

    def reset(self):
        b = [OFF] * 120
        for f in range(8):
            b[21 + f] = (ROOK, KNIGHT, BISHOP, QUEEN, KING, BISHOP, KNIGHT, ROOK)[f]
            b[31 + f] = PAWN
            for r in range(2, 6):
                b[21 + f + 10 * r] = 0
            b[81 + f] = -PAWN
            b[91 + f] = -(ROOK, KNIGHT, BISHOP, QUEEN, KING, BISHOP, KNIGHT, ROOK)[f]
        self.b = b
        self.side = WHITE
        self.castle = 15
        self.ep = 0
        self.half = 0
        self.full = 1
        self.kings = [0, 25, 95]          # [_, blancas, negras] (índice 1 y -1)
        self.hist = []
        self.keys = [self.key()]

    def load_fen(self, fen):
        parts = fen.split()
        b = [OFF] * 120
        for r in range(8):
            for f in range(8):
                b[21 + f + 10 * r] = 0
        rows = parts[0].split("/")
        letters = "pnbrqk"
        for i in range(8):
            f = 0
            r = 7 - i
            for ch in rows[i]:
                if ch.isdigit():
                    f += int(ch)
                else:
                    p = letters.index(ch.lower()) + 1
                    b[21 + f + 10 * r] = p if ch.isupper() else -p
                    f += 1
        self.b = b
        self.side = WHITE if parts[1] == "w" else BLACK
        c = 0
        if len(parts) > 2:
            for ch, bit in (("K", 1), ("Q", 2), ("k", 4), ("q", 8)):
                if ch in parts[2]:
                    c |= bit
        self.castle = c
        self.ep = sq_parse(parts[3]) if len(parts) > 3 and parts[3] != "-" else 0
        self.ep = self.ep or 0
        self.half = int(parts[4]) if len(parts) > 4 else 0
        self.full = int(parts[5]) if len(parts) > 5 else 1
        self.kings = [0, b.index(KING), b.index(-KING)]
        self.hist = []
        self.keys = [self.key()]

    def key(self):
        """Clave de la posición para la triple repetición."""
        return "%s|%d|%d|%d" % (",".join(str(x) for x in self.b[21:99]), self.side, self.castle, self.ep)

    def king(self, side):
        return self.kings[side]

    # ------------------------------------------------------------ ataques
    def attacked(self, sq, by):
        """¿Está `sq` atacada por el bando `by`?"""
        b = self.b
        # peones
        if by == WHITE:
            if b[sq - 9] == PAWN or b[sq - 11] == PAWN:
                return True
        else:
            if b[sq + 9] == -PAWN or b[sq + 11] == -PAWN:
                return True
        n = KNIGHT * by
        for d in KNIGHT_D:
            if b[sq + d] == n:
                return True
        k = KING * by
        for d in KING_D:
            if b[sq + d] == k:
                return True
        bq = BISHOP * by
        q = QUEEN * by
        for d in BISHOP_D:
            t = sq + d
            while b[t] == 0:
                t += d
            if b[t] == bq or b[t] == q:
                return True
        rq = ROOK * by
        for d in ROOK_D:
            t = sq + d
            while b[t] == 0:
                t += d
            if b[t] == rq or b[t] == q:
                return True
        return False

    def in_check(self, side=None):
        s = self.side if side is None else side
        return self.attacked(self.kings[s], -s)

    # ------------------------------------------------------------ generación
    def pseudo(self, captures_only=False):
        b = self.b
        s = self.side
        out = []
        for frm in range(21, 99):
            p = b[frm]
            if p == 0 or p == OFF or (p > 0) != (s > 0):
                continue
            a = p * s
            if a == PAWN:
                fwd = 10 * s
                last = (frm + fwd) // 10 == (9 if s > 0 else 2)
                t = frm + fwd
                if not captures_only and b[t] == 0:
                    if last:
                        for pr in (QUEEN, ROOK, BISHOP, KNIGHT):
                            out.append(mv(frm, t, pr))
                    else:
                        out.append(mv(frm, t))
                        start = frm // 10 == (3 if s > 0 else 8)
                        if start and b[t + fwd] == 0:
                            out.append(mv(frm, t + fwd, 0, 3))
                elif captures_only and last and b[t] == 0:
                    out.append(mv(frm, t, QUEEN))
                for t in (frm + fwd - 1, frm + fwd + 1):
                    c = b[t]
                    if c != OFF and c != 0 and (c > 0) != (s > 0):
                        if last:
                            for pr in (QUEEN, ROOK, BISHOP, KNIGHT):
                                out.append(mv(frm, t, pr))
                        else:
                            out.append(mv(frm, t))
                    elif t == self.ep and self.ep:
                        out.append(mv(frm, t, 0, 1))
            elif a == KNIGHT or a == KING:
                for d in (KNIGHT_D if a == KNIGHT else KING_D):
                    t = frm + d
                    c = b[t]
                    if c == OFF:
                        continue
                    if c == 0:
                        if not captures_only:
                            out.append(mv(frm, t))
                    elif (c > 0) != (s > 0):
                        out.append(mv(frm, t))
                if a == KING and not captures_only:
                    self._castles(out)
            else:
                dirs = BISHOP_D if a == BISHOP else (ROOK_D if a == ROOK else KING_D)
                for d in dirs:
                    t = frm + d
                    while True:
                        c = b[t]
                        if c == OFF:
                            break
                        if c == 0:
                            if not captures_only:
                                out.append(mv(frm, t))
                        else:
                            if (c > 0) != (s > 0):
                                out.append(mv(frm, t))
                            break
                        t += d
        return out

    def _castles(self, out):
        b = self.b
        s = self.side
        if s == WHITE:
            if self.castle & 1 and b[26] == 0 and b[27] == 0 and b[28] == ROOK and b[25] == KING:
                if not self.attacked(25, BLACK) and not self.attacked(26, BLACK) and not self.attacked(27, BLACK):
                    out.append(mv(25, 27, 0, 2))
            if self.castle & 2 and b[24] == 0 and b[23] == 0 and b[22] == 0 and b[21] == ROOK and b[25] == KING:
                if not self.attacked(25, BLACK) and not self.attacked(24, BLACK) and not self.attacked(23, BLACK):
                    out.append(mv(25, 23, 0, 2))
        else:
            if self.castle & 4 and b[96] == 0 and b[97] == 0 and b[98] == -ROOK and b[95] == -KING:
                if not self.attacked(95, WHITE) and not self.attacked(96, WHITE) and not self.attacked(97, WHITE):
                    out.append(mv(95, 97, 0, 2))
            if self.castle & 8 and b[94] == 0 and b[93] == 0 and b[92] == 0 and b[91] == -ROOK and b[95] == -KING:
                if not self.attacked(95, WHITE) and not self.attacked(94, WHITE) and not self.attacked(93, WHITE):
                    out.append(mv(95, 93, 0, 2))

    def legal(self):
        out = []
        s = self.side
        for m in self.pseudo():
            self.make(m, False)
            if not self.attacked(self.kings[s], -s):
                out.append(m)
            self.unmake()
        return out

    # ------------------------------------------------------------ hacer y deshacer
    def make(self, m, record=True):
        b = self.b
        frm = m & 127
        to = (m >> 7) & 127
        promo = (m >> 14) & 7
        kind = m >> 17
        p = b[frm]
        cap = b[to]
        self.hist.append((m, cap, self.castle, self.ep, self.half, record))
        b[to] = p
        b[frm] = 0
        s = self.side
        if kind == 1:                       # al paso
            cap = b[to - 10 * s]
            b[to - 10 * s] = 0
            self.hist[-1] = (m, cap, self.castle, self.ep, self.half, record)
        elif kind == 2:                     # enroque: mover la torre
            if to == frm + 2:
                b[frm + 1] = b[frm + 3]
                b[frm + 3] = 0
            else:
                b[frm - 1] = b[frm - 4]
                b[frm - 4] = 0
        if promo:
            b[to] = promo * s
        if p == KING * s:
            self.kings[s] = to
        self.castle &= CASTLE_MASK[frm] & CASTLE_MASK[to]
        self.ep = (frm + to) // 2 if kind == 3 else 0
        self.half = 0 if (p == PAWN * s or cap) else self.half + 1
        if s == BLACK:
            self.full += 1
        self.side = -s
        if record:
            self.keys.append(self.key())

    def unmake(self):
        m, cap, castle, ep, half, record = self.hist.pop()
        b = self.b
        frm = m & 127
        to = (m >> 7) & 127
        promo = (m >> 14) & 7
        kind = m >> 17
        self.side = -self.side
        s = self.side
        p = b[to]
        if promo:
            p = PAWN * s
        b[frm] = p
        if kind == 1:
            b[to] = 0
            b[to - 10 * s] = cap
        else:
            b[to] = cap
        if kind == 2:
            if to == frm + 2:
                b[frm + 3] = b[frm + 1]
                b[frm + 1] = 0
            else:
                b[frm - 4] = b[frm - 1]
                b[frm - 1] = 0
        if p == KING * s:
            self.kings[s] = frm
        self.castle = castle
        self.ep = ep
        self.half = half
        if s == BLACK:
            self.full -= 1
        if record:
            self.keys.pop()

    # ------------------------------------------------------------ estado de la partida
    def status(self):
        """None si sigue; si no: 'mate', 'ahogado', '50', 'repeticion' o 'material'."""
        if not self.legal():
            return "mate" if self.in_check() else "ahogado"
        if self.half >= 100:
            return "50"
        if self.keys.count(self.keys[-1]) >= 3:
            return "repeticion"
        if self.insufficient():
            return "material"
        return None

    def insufficient(self):
        minors = []
        for sq in range(21, 99):
            p = self.b[sq]
            if p == OFF or p == 0 or p == KING or p == -KING:
                continue
            a = p if p > 0 else -p
            if a in (PAWN, ROOK, QUEEN):
                return False
            minors.append((a, ((sq % 10) + (sq // 10)) % 2))
        if len(minors) <= 1:
            return True
        # solo alfiles, todos en casillas del mismo color
        return all(a == BISHOP for a, c in minors) and len(set(c for a, c in minors)) == 1

    def evaluate(self):
        """Puntos desde el punto de vista del bando que mueve."""
        b = self.b
        score = 0
        for sq in range(21, 99):
            p = b[sq]
            if p != 0 and p != OFF:
                score += PST[6 + p][sq]
        return score * self.side

    # ------------------------------------------------------------ notación
    def find(self, text):
        """Jugada legal a partir de 'e2e4', 'e7e8q' (o la letra de la pieza traducida). None si no."""
        t = text.strip().lower().replace("-", "").replace("x", "")
        if len(t) < 4:
            return None
        frm = sq_parse(t[0:2])
        to = sq_parse(t[2:4])
        if frm is None or to is None:
            return None
        promo_ch = t[4:5]
        for m in self.legal():
            if mv_from(m) == frm and mv_to(m) == to:
                pr = mv_promo(m)
                if not pr:
                    return m
                if (promo_ch == "" and pr == QUEEN) or promo_ch == "qrbn"[(QUEEN, ROOK, BISHOP, KNIGHT).index(pr)]:
                    return m
        return None

    def notation(self, m, letters="KQRBNP"):
        """Notación larga: 'Cg1-f3', 'e7xe8=D', 'O-O'. `letters` = rey dama torre alfil caballo peón."""
        frm = mv_from(m)
        to = mv_to(m)
        kind = mv_kind(m)
        if kind == 2:
            return "O-O" if to > frm else "O-O-O"
        p = self.b[frm]
        a = p if p > 0 else -p
        lead = "" if a == PAWN else letters[(KING, QUEEN, ROOK, BISHOP, KNIGHT).index(a)]
        sep = "x" if self.b[to] != 0 or kind == 1 else "-"
        s = lead + sq_name(frm) + sep + sq_name(to)
        if mv_promo(m):
            s += "=" + letters[(KING, QUEEN, ROOK, BISHOP, KNIGHT).index(mv_promo(m))]
        return s


# ---------------------------------------------------------------- IA
class Search:
    """Negamax con alfa-beta, profundización iterativa y tope de tiempo.
    `clock()` devuelve milisegundos; `budget_ms` es el tope (la profundidad 1 termina siempre)."""

    def __init__(self, pos, clock, budget_ms, max_depth=6, rng=None, qdepth=3):
        self.pos = pos
        self.qdepth = qdepth
        self.clock = clock
        self.deadline = clock() + budget_ms
        self.hard = self.deadline + budget_ms // 2   # la profundidad 1 también se corta, algo más tarde
        self.max_depth = max_depth
        self.nodes = 0
        self.stop = False
        self.rng = rng
        self.depth_done = 0

    def order(self, moves):
        b = self.pos.b
        scored = []
        for m in moves:
            cap = b[mv_to(m)]
            s = 0
            if cap != 0:
                ca = cap if cap > 0 else -cap
                pa = b[mv_from(m)]
                pa = pa if pa > 0 else -pa
                s = 10 * VALUE[ca] - VALUE[pa] + 1000
            if mv_promo(m):
                s += VALUE[mv_promo(m)] + 900
            scored.append((s, m))
        scored.sort(key=lambda x: -x[0])
        return [m for s, m in scored]

    def time_up(self):
        if (self.nodes & 7) == 0:               # en QEMU sin aceleración van ~20 nodos/s
            now = self.clock()
            if now > (self.deadline if self.depth_done >= 1 else self.hard):
                self.stop = True
        return self.stop

    def quiesce(self, alpha, beta, qd):
        self.nodes += 1
        stand = self.pos.evaluate()
        if stand >= beta:
            return beta
        if alpha < stand:
            alpha = stand
        if qd <= 0 or self.time_up():
            return alpha
        pos = self.pos
        s = pos.side
        for m in self.order(pos.pseudo(True)):
            pos.make(m, False)
            if pos.attacked(pos.kings[s], -s):
                pos.unmake()
                continue
            v = -self.quiesce(-beta, -alpha, qd - 1)
            pos.unmake()
            if self.stop:
                return alpha
            if v >= beta:
                return beta
            if v > alpha:
                alpha = v
        return alpha

    def negamax(self, depth, alpha, beta, ply):
        if depth <= 0:
            return self.quiesce(alpha, beta, self.qdepth)
        self.nodes += 1
        if self.time_up():
            return 0
        pos = self.pos
        s = pos.side
        best = -MATE
        any_legal = False
        for m in self.order(pos.pseudo()):
            pos.make(m, False)
            if pos.attacked(pos.kings[s], -s):
                pos.unmake()
                continue
            any_legal = True
            v = -self.negamax(depth - 1, -beta, -alpha, ply + 1)
            pos.unmake()
            if self.stop:
                return 0
            if v > best:
                best = v
            if v > alpha:
                alpha = v
            if alpha >= beta:
                break
        if not any_legal:
            return -MATE + ply if pos.in_check() else 0
        return best

    def run(self):
        """Mejor jugada (o None si no hay ninguna legal)."""
        pos = self.pos
        moves = self.order(pos.legal())
        if not moves:
            return None
        best_move = moves[0]
        depth = 1
        while depth <= self.max_depth and not self.stop:
            alpha = -MATE - 1
            cur_best = None
            scored = []
            for m in moves:
                pos.make(m, False)
                v = -self.negamax(depth - 1, -MATE - 1, -alpha, 1)
                pos.unmake()
                if self.stop:
                    break
                scored.append((v, m))
                if v > alpha:
                    alpha = v
                    cur_best = m
            if self.stop:
                if depth == 1 and scored:           # sin tiempo ni para la 1: lo mejor visto
                    scored.sort(key=lambda x: -x[0])
                    best_move = scored[0][1]
                break
            if cur_best is not None:
                best_move = cur_best
                self.depth_done = depth
                if self.rng is not None and depth == 1:
                    # nivel fácil: elegir entre las jugadas buenas, con algo de azar
                    scored.sort(key=lambda x: -x[0])
                    top = [m2 for v2, m2 in scored if v2 >= scored[0][0] - 120]
                    best_move = top[self.rng(len(top))]
                # la mejor jugada primero en la siguiente vuelta
                moves = [best_move] + [m2 for m2 in moves if m2 != best_move]
            if alpha >= MATE - 100:
                break
            depth += 1
        return best_move


# nivel: (tope en ms, profundidad máxima, profundidad de capturas al final)
LEVELS = {"facil": (300, 1, 1), "medio": (1500, 3, 2), "dificil": (4000, 6, 3)}


def best_move(pos, level, clock, rng=None):
    """Jugada de la IA para `level` ('facil', 'medio', 'dificil')."""
    budget, depth, qdepth = LEVELS.get(level, LEVELS["medio"])
    s = Search(pos, clock, budget, depth, rng if level == "facil" else None, qdepth)
    m = s.run()
    return m, s
