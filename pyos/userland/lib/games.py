# /lib/games.py — API de juegos de PyOS (5.0.0). Se carga con include("/lib/games.py").
#
# Registro: un fichero .game por juego en /usr/share/games (paquetes del sistema) o en
# /usr/local/share/games (paquetes opcionales; pkg los pone ahí y el kernel los enseña también
# en /usr/share/games, por la ruta de respaldo). Formato y ejemplos: docs/JUEGOS.md.
# Tipos: «terminal» (pantalla completa en un terminal), «ventana» (proceso propio con una
# ventana de LOOK, /lib/look2.py) y «look» (ventana dentro del proceso de LOOK).
# Puntuaciones: por usuario, en ~/.pyos/juegos/<id>.txt (las 10 mejores marcas).
#
#   game_list()                         juegos válidos (dicts), por nombre
#   game_get(id)                        uno, o None
#   game_problems()                     [(fichero, motivo)] de los .game que no valen
#   game_program(juego)                 ruta del programa de un juego terminal/ventana, o None
#   game_user_dir()                     ~/.pyos/juegos (para los datos propios de un juego)
#   score_date(segundos)                fecha corta de una marca, en el formato del idioma
#   score_table(id, order=None)         [(valor, fecha, extra)] del usuario, la mejor primero
#   score_best(id, order=None)          la mejor marca o None
#   score_submit(id, valor, extra="", order=None)
#                                       guarda si entra en las 10; devuelve el puesto o 0.
#                                       Nunca lanza OSError: si no se puede guardar, 0.
# order: "alta" (más es mejor) o "baja" (menos es mejor); por defecto, lo que diga el .game
# del juego (o el del juego padre: "chess-facil" -> "chess") y si no hay, "alta".

GAMES_API = 1
GAME_DIRS = ("/usr/share/games", "/usr/local/share/games")
GAME_MAX_FILES = 200
GAME_MAX_BYTES = 4096
SCORE_KEEP = 10
_GM_ID_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789-"


def _gm_catalog_texts():
    """Nunca se llama: deja en los catálogos los textos de los .game del sistema (nombre,
    descripción y unidad), que se traducen con tr() al mostrarlos."""
    return (tr("ajedrez contra la IA o entre dos personas"), tr("Adivina"),
            tr("adivina el número del 1 al 100"), tr("Tres en raya"),
            tr("contra el ordenador, que no pierde nunca"), tr("tres niveles, primer clic seguro"),
            tr("la serpiente gráfica de LOOK"), tr("puntos"), tr("jugadas"),
            tr("eres un paquete de datos: esquiva procesos por el bus de PyOS"))


def _gm_valid_id(s):
    if type(s) is not str or not 1 <= len(s) <= 32 or s[0] == "-":
        return False
    for ch in s:
        if ch not in _GM_ID_CHARS:
            return False
    return True


def _gm_parse(name, data):
    """(dict, None) si el .game vale; (None, motivo) si no."""
    if len(data) > GAME_MAX_BYTES:
        return None, tr("demasiado grande")
    try:
        text = data.decode("utf-8")
    except ValueError:
        return None, tr("no es UTF-8")
    g = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        k, v = line.split(":", 1)
        g[k.strip().lower()] = v.strip()
    if g.get("formato") != "1":
        return None, tr("falta «formato: 1»")
    gid = g.get("id", "")
    if not _gm_valid_id(gid) or name != gid + ".game":
        return None, tr("«id» no válido o distinto del nombre del fichero")
    if not g.get("nombre"):
        return None, tr("falta «nombre»")
    kind = g.get("tipo")
    if kind in ("terminal", "ventana"):
        cmd = g.get("orden", "")
        if not (cmd.startswith("/bin/") or cmd.startswith("/usr/local/bin/")) or \
                not cmd.endswith(".py") or ".." in cmd:
            return None, tr("«orden» tiene que ser un .py de /bin o /usr/local/bin")
    elif kind == "look":
        if not g.get("app"):
            return None, tr("falta «app»")
    else:
        return None, tr("«tipo» tiene que ser terminal, ventana o look")
    if g.get("puntuacion", "alta") not in ("alta", "baja", "no"):
        return None, tr("«puntuacion» tiene que ser alta, baja o no")
    if "marcador" in g and not _gm_valid_id(g["marcador"]):
        return None, tr("«marcador» no válido")
    g.setdefault("marcador", gid)
    g.setdefault("puntuacion", "alta")
    g.setdefault("icono", "games")
    g.setdefault("descripcion", "")
    g.setdefault("paquete", "")
    g.setdefault("unidad", "")
    return g, None


def _gm_read(nm):
    """(datos, origen, fichero) de un .game. /usr/share/games ya mezcla lo de
    /usr/local/share/games (ruta de respaldo del kernel): si las dos copias son iguales, solo
    está la de terceros; si son distintas, la del sistema tapa a la otra."""
    data = read_file(GAME_DIRS[0] + "/" + nm)
    try:
        local = read_file(GAME_DIRS[1] + "/" + nm)
    except OSError:
        local = None
    if local is not None and local == data:
        return data, "tercero", GAME_DIRS[1] + "/" + nm, False
    return data, "sistema", GAME_DIRS[0] + "/" + nm, local is not None


def _gm_scan():
    good = {}
    bad = []
    try:
        names = sorted(nm for nm, t in listdir(GAME_DIRS[0]) if t != "dir" and nm.endswith(".game"))
    except OSError:
        names = []
    for i, nm in enumerate(names):
        if i >= GAME_MAX_FILES:
            bad.append((GAME_DIRS[0] + "/" + nm, tr("demasiados juegos instalados")))
            continue
        try:
            data, origin, path, shadowed = _gm_read(nm)
            g, why = _gm_parse(nm, data)
        except OSError as e:
            g, why, path, shadowed = None, str(e), GAME_DIRS[0] + "/" + nm, False
        if shadowed:
            bad.append((GAME_DIRS[1] + "/" + nm, tr("repetido: ya hay un juego con ese «id»")))
        if g is None:
            bad.append((path, why))
        else:
            g["origen"] = origin
            g["fichero"] = path
            good[g["id"]] = g
    return good, bad


def game_list():
    good, bad = _gm_scan()
    out = list(good.values())
    out.sort(key=lambda g: tr(g["nombre"]).lower())
    return out


def game_get(gid):
    if not _gm_valid_id(gid):
        return None
    try:
        data, origin, path, shadowed = _gm_read(gid + ".game")
    except OSError:
        return None
    g, why = _gm_parse(gid + ".game", data)
    if g is not None:
        g["origen"] = origin
        g["fichero"] = path
    return g


def game_program(g):
    """Ruta real del programa de un juego terminal/ventana: un paquete de terceros instala
    /bin/x.py en /usr/local/bin/x.py, así que se acepta cualquiera de las dos. None si no está."""
    cmd = g.get("orden") or ""
    for path in (cmd, "/usr/local" + cmd if cmd.startswith("/bin/") else None):
        if path and exists(path):
            return path
    return None


def game_problems():
    good, bad = _gm_scan()
    return bad


# ---------------------------------------------------------------- puntuaciones
def _gm_uid():
    return syscall(114)                     # getuid


def _gm_home():
    try:
        return home_dir()
    except NameError:
        include("/lib/chan.py")
        return home_dir()


def _gm_order(sid, order):
    if order in ("alta", "baja"):
        return order
    g = game_get(sid)
    if g is None and "-" in sid:
        g = game_get(sid.rsplit("-", 1)[0])
    if g is not None and g["puntuacion"] == "baja":
        return "baja"
    return "alta"


def _gm_score_path(sid):
    return _gm_home() + "/.pyos/juegos/" + sid + ".txt"


def _gm_sort(rows, order):
    if order == "baja":
        rows.sort(key=lambda r: (r[0], r[1]))
    else:
        rows.sort(key=lambda r: (-r[0], r[1]))
    return rows[:SCORE_KEEP]


def _gm_legacy(sid):
    """Récord de antes de la 5.0.0 en /var/games/<id>, solo si es de este usuario."""
    path = "/var/games/" + sid
    try:
        st = stat(path)
        if st.get("uid") != _gm_uid():
            return []
        v = int(read_file(path).decode().strip())
        return [(v, int(st.get("mtime") or 0), "")]
    except (OSError, ValueError):
        return []


def score_table(sid, order=None):
    if not _gm_valid_id(sid):
        return []
    try:
        data = read_file(_gm_score_path(sid)).decode("utf-8", "replace")
    except OSError:
        return _gm_legacy(sid)
    rows = []
    for line in data.splitlines():
        parts = line.split("\t")
        try:
            rows.append((int(parts[0]), int(parts[1]) if len(parts) > 1 else 0,
                         parts[2] if len(parts) > 2 else ""))
        except ValueError:
            continue
    return _gm_sort(rows, _gm_order(sid, order))


def score_best(sid, order=None):
    t = score_table(sid, order)
    return t[0][0] if t else None


def _gm_mkdirs(path):
    cur = ""
    for part in path.strip("/").split("/"):
        cur += "/" + part
        if not exists(cur):
            mkdir(cur)


def game_user_dir():
    """~/.pyos/juegos (la crea si hace falta). Puede lanzar OSError."""
    path = _gm_home() + "/.pyos/juegos"
    _gm_mkdirs(path)
    return path


def score_submit(sid, value, extra="", order=None):
    if not _gm_valid_id(sid) or type(value) is not int:
        return 0
    order = _gm_order(sid, order)
    extra = str(extra).replace("\t", " ").replace("\n", " ")[:60]
    rows = score_table(sid, order)
    now = int(time())
    rows.append((value, now, extra))
    rows = _gm_sort(rows, order)
    place = 0
    for i in range(len(rows)):
        if rows[i][0] == value and rows[i][1] == now and rows[i][2] == extra:
            place = i + 1
            break
    if place == 0:
        return 0
    try:
        game_user_dir()
        write_file(_gm_score_path(sid), "".join("%d\t%d\t%s\n" % r for r in rows))
        sync()
    except OSError:
        return 0
    return place


def _gm_civil(z):
    z += 719468
    era = (z if z >= 0 else z - 146096) // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    y = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + 3 if mp < 10 else mp - 9
    return (y + 1 if m <= 2 else y), m, d


def score_date(secs):
    """Fecha corta (en el formato del idioma) de una marca."""
    if not secs:
        return "-"
    y, m, d = _gm_civil(secs // 86400)
    return i18n_date(y, m, d)
