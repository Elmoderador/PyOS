# /lib/uctime.py — sello de tiempo del Update Center (PyOS 2.0.1, SPEC_UC §5.6).
# include("/lib/uclib.py"); include("/lib/crypto.py"); include("/lib/uctime.py")
#
# Problema que resuelve: un servidor (o quien se ponga en medio) puede esconder las versiones
# nuevas y seguir sirviendo una lista vieja con manifiestos bien firmados ("congelación"). Las
# firmas de los manifiestos no lo detectan: lo que falta no tiene firma.
#
# El sello `UCTIME 1` dice, firmado con una clave de sello de tiempo, cuál es la última
# versión de un canal y hasta cuándo vale esa afirmación (se vuelve a firmar cada mes):
#
#   UCTIME 1
#   channel: stable
#   version: 2.0.1
#   manifest: <sha256 del uc-manifest-v2.0.1>
#   issued: 2026-11-24T18:00:00Z
#   expires: 2026-12-29T18:00:00Z
#   key_id: pyos-timestamp-1
#   end
#
# Las claves de sello de tiempo van en /usr/share/pyos/uc-timestamp.keys, dentro del volumen
# de sistema (verity + manifiesto firmado con la clave de release): solo valen para decir
# "esto es lo último", nunca para firmar una versión. Si una se filtra, lo peor que permite es
# congelar el sistema hasta la siguiente versión, que trae otras.
#
# Resultado de freshness(): {"estado": "ok" | "oculta" | "sin_confirmar", "motivo", ...}.
# "oculta" = el sello firmado anuncia una versión que el servidor no ofrece (o con otro
# manifiesto): el servidor está escondiendo algo.

TS_KEYS = "/usr/share/pyos/uc-timestamp.keys"
TS_TAG = "uc-timestamp"
TS_MAX = 1024
_TS_ORDER = ("channel", "version", "manifest", "issued", "expires", "key_id")
_HEXCH = "0123456789abcdef"
_IDCH = "abcdefghijklmnopqrstuvwxyz0123456789._-"
SKEW = 600                               # 10 min de tolerancia con el reloj del sello


def _is_hex(s, n):
    if len(s) != n:
        return False
    for c in s:
        if c not in _HEXCH:
            return False
    return True


def _is_id(s):
    if not 1 <= len(s) <= 64 or s[0] in "._-":
        return False
    for c in s:
        if c not in _IDCH:
            return False
    return True


def _is_date(s):
    """AAAA-MM-DDThh:mm:ssZ con valores dentro de rango (no valida días por mes)."""
    if len(s) != 20 or s[4] != "-" or s[7] != "-" or s[10] != "T" or s[13] != ":" \
            or s[16] != ":" or s[19] != "Z":
        return False
    for i in (0, 1, 2, 3, 5, 6, 8, 9, 11, 12, 14, 15, 17, 18):
        if s[i] not in "0123456789":
            return False
    mo, d, h, mi, se = int(s[5:7]), int(s[8:10]), int(s[11:13]), int(s[14:16]), int(s[17:19])
    return 1 <= mo <= 12 and 1 <= d <= 31 and h <= 23 and mi <= 59 and se <= 59


def _version(s):
    """'2.0.1' -> (2, 0, 1) o None. Mismas reglas que las etiquetas (sin ceros a la izquierda)."""
    parts = s.split(".")
    if len(parts) != 3:
        return None
    out = []
    for p in parts:
        if not p or len(p) > 5 or any(c not in "0123456789" for c in p) or (len(p) > 1 and p[0] == "0"):
            return None
        out.append(int(p))
    return tuple(out)


def _strict_lines(data, magic, maxb):
    if type(data) is not bytes or len(data) > maxb:
        raise ValueError(tr("%s: tamaño no válido") % magic)
    for b in data:
        if b != 10 and not 32 <= b <= 126:
            raise ValueError(tr("%s: carácter no permitido") % magic)
    text = data.decode("ascii")
    if not text.endswith("\nend\n"):
        raise ValueError(tr("%s: debe terminar en 'end'") % magic)
    lines = text.split("\n")[:-1]
    if lines[0] != magic or lines.count("end") != 1:
        raise ValueError(tr("%s: cabecera o final no válidos") % magic)
    return lines[1:-1]


def parse_timestamp(data):
    lines = _strict_lines(data, "UCTIME 1", TS_MAX)
    if len(lines) != len(_TS_ORDER):
        raise ValueError(tr("UCTIME 1: número de campos no válido"))
    f = {}
    for key, line in zip(_TS_ORDER, lines):
        k, sep, v = line.partition(": ")
        if k != key or not sep or not v or v != v.strip() or " " in v:
            raise ValueError(tr("UCTIME 1: se esperaba '%s: valor'") % key)
        f[key] = v
    if f["channel"] not in ("stable", "beta") or _version(f["version"]) is None:
        raise ValueError(tr("UCTIME 1: canal o versión no válidos"))
    if not _is_hex(f["manifest"], 64) or not _is_id(f["key_id"]):
        raise ValueError(tr("UCTIME 1: manifest o key_id no válidos"))
    if not _is_date(f["issued"]) or not _is_date(f["expires"]) or f["expires"] <= f["issued"]:
        raise ValueError(tr("UCTIME 1: fechas no válidas"))
    return f


def parse_ts_sig(data):
    lines = _strict_lines(data, "UCSIG 1", 512)
    if len(lines) != 2 or not lines[0].startswith("key_id: ") or not lines[1].startswith("ed25519: "):
        raise ValueError(tr("UCSIG 1: formato no válido"))
    kid, sig = lines[0][8:], lines[1][9:]
    if not _is_id(kid) or not _is_hex(sig, 128):
        raise ValueError(tr("UCSIG 1: key_id o firma no válidos"))
    return kid, bytes.fromhex(sig)


def load_ts_keys(path=TS_KEYS):
    """{key_id: (pubkey, [canales])}. Fichero ausente -> {} (sistema sin claves de sello)."""
    try:
        data = read_file(path)
    except OSError:
        return {}
    out = {}
    for line in _strict_lines(data, "UCTSKEYS 1", 4096):
        parts = line.split(" ")
        if len(parts) != 4 or parts[0] != "key:" or not _is_id(parts[1]) or not _is_hex(parts[2], 64):
            raise ValueError(tr("UCTSKEYS 1: línea no válida"))
        chans = parts[3].split(",")
        for c in chans:
            if c not in ("stable", "beta"):
                raise ValueError(tr("UCTSKEYS 1: canal no válido"))
        out[parts[1]] = (bytes.fromhex(parts[2]), chans)
    return out


def verify_timestamp(data, sig_data, keys, channel):
    """El sello analizado si la firma es de una clave de sello de tiempo de este canal; si no,
    ValueError con el motivo. No mira fechas (eso lo hace freshness, con el reloj)."""
    ts = parse_timestamp(data)
    kid, sig = parse_ts_sig(sig_data)
    if kid != ts["key_id"]:
        raise ValueError(tr("el sello lo firma %s y dice ser de %s") % (kid, ts["key_id"]))
    if kid not in keys:
        raise ValueError(tr("clave de sello de tiempo desconocida: %s") % kid)
    pub, chans = keys[kid]
    if ts["channel"] != channel or channel not in chans:
        raise ValueError(tr("el sello es del canal %s y este sistema es %s") % (ts["channel"], channel))
    if not ed25519_verify(pub, data, sig):
        raise ValueError(tr("firma del sello de tiempo no válida"))
    return ts


def judge(ts, now_iso, last_issued, offered, installed):
    """Decide con un sello YA verificado. offered: {(U,P,S): sha256 del manifiesto | None}
    (lo que ofrece el servidor y más nuevo que lo instalado; None = no se ha mirado el
    manifiesto). installed: (U,P,S). Devuelve (estado, motivo)."""
    if last_issued and ts["issued"] < last_issued:
        return "sin_confirmar", tr("el sello es más antiguo (%s) que uno ya visto (%s)") % (
            ts["issued"], last_issued)
    if ts["expires"] <= now_iso:
        return "sin_confirmar", tr("el sello caducó el %s") % ts["expires"]
    if _shift(ts["issued"], -SKEW) > now_iso:
        return "sin_confirmar", tr("el sello es del futuro (%s): ¿reloj atrasado?") % ts["issued"]
    latest = _version(ts["version"])
    if latest <= installed:
        return "ok", tr("al día según el sello del %s") % ts["issued"][:10]
    if latest not in offered:
        return "oculta", tr("el sello firmado anuncia PyOS %s y el servidor no la ofrece") % ts["version"]
    sha = offered[latest]
    if sha is not None and sha != ts["manifest"]:
        return "oculta", tr("el servidor ofrece PyOS %s con un manifiesto distinto del sellado") % ts["version"]
    return "ok", tr("PyOS %s confirmada por el sello del %s") % (ts["version"], ts["issued"][:10])


def _shift(iso, secs):
    """Suma segundos a una fecha AAAA-MM-DDThh:mm:ssZ (solo para la tolerancia del reloj)."""
    t = _epoch(iso) + secs
    days, s = divmod(t, 86400)
    z = days + 719468
    era = z // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + 3 if mp < 10 else mp - 9
    return "%04d-%02d-%02dT%02d:%02d:%02dZ" % (yoe + era * 400 + (m <= 2), m, d, s // 3600,
                                                s // 60 % 60, s % 60)


def _epoch(iso):
    y, m, d = int(iso[0:4]), int(iso[5:7]), int(iso[8:10])
    y -= m <= 2
    era = y // 400
    yoe = y - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    days = era * 146097 + doe - 719468
    return days * 86400 + int(iso[11:13]) * 3600 + int(iso[14:16]) * 60 + int(iso[17:19])
