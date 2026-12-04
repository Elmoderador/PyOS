# /lib/ucnet.py — vía en línea de UC (SPEC_UC §6.1, §7, §11; decisión D3).
# include("/lib/uclib.py"); include("/lib/ucnet.py")
#
# Fuente de versiones: GET <uc.api>/repos/<uc.repo>/releases (HTTPS con /lib/tls.py).
# Lo único de confianza es el manifiesto firmado (UC-23): el JSON de GitHub, los tamaños de
# los assets, SHA256SUMS y TLS solo sirven para encontrar y traer bytes, que después se
# comprueban contra el manifiesto (y el kernel vuelve a verificarlo todo en update_begin).
#
# Caché: /var/lib/uc/cache/<versión>/ con el manifiesto, su firma, los registros de claves,
# el changelog y los assets (o sus partes de 4 MiB, UC-45). Las descargas se reanudan con
# Range (UC-40) y no tocan los conjuntos: nada se escribe en ellos hasta update_begin.
include("/lib/https.py")
include("/lib/json.py")
include("/lib/conf.py")
include("/lib/crypto.py")
include("/lib/uctime.py")

CACHE = UC_DIR + "/cache"
ONLINE = UC_DIR + "/online"            # estado de la consulta: last, next, retry, available
SMALL_MAX = 64 * 1024                  # manifiesto, firmas, registros y changelog
SAFE_NAME = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"


class RateLimited(Exception):
    pass


def parse_version(tag, four=False):
    """'v2.0.1' -> (2, 0, 1). Cuatro componentes solo con four (canal sandbox, UC-1)."""
    if type(tag) is not str or not tag.startswith("v"):
        return None
    parts = tag[1:].split(".")
    if len(parts) != 3 and not (four and len(parts) == 4):
        return None
    out = []
    for p in parts:
        if not _num(p) or len(p) > 5 or (len(p) > 1 and p[0] == "0"):
            return None
        n = int(p)
        if n > 65535:
            return None
        out.append(n)
    return tuple(out)


def _safe_name(n):
    if type(n) is not str or not 1 <= len(n) <= 100 or n[0] == ".":
        return False
    for c in n:
        if c not in SAFE_NAME:
            return False
    return True


def online_state():
    try:
        return dict(l.split(": ", 1) for l in read_file(ONLINE).decode().splitlines() if ": " in l)
    except OSError:
        return {}


def online_save(st):
    _mkdirs(UC_DIR)
    write_file(ONLINE, "".join("%s: %s\n" % kv for kv in sorted(st.items())))


RATE_MAX = 24 * 3600                   # 2.0.1: un servidor no puede bloquear UC para siempre


def _rate_wait(hdrs):
    ra = hdrs.get("retry-after", "")
    if _num(ra):
        return max(1, min(RATE_MAX, int(ra)))
    rs = hdrs.get("x-ratelimit-reset", "")
    if _num(rs):
        return max(60, min(RATE_MAX, int(rs) - int(time())))
    return 3600


def gh_releases(api, repo):
    """Lista de Releases (la primera página, 30 entradas). RateLimited(segundos) con 403/429."""
    if not _safe_name(repo.replace("/", "")) or repo.count("/") != 1:
        raise HTTPError(tr("uc.repo no válido: %s") % repo)
    st, hdrs, body = https_get("%s/repos/%s/releases?per_page=30" % (api.rstrip("/"), repo),
                               {"Accept": "application/vnd.github+json"})
    if st in (403, 429):
        raise RateLimited(_rate_wait(hdrs))
    if st != 200:
        raise HTTPError(tr("GitHub respondió %d") % st)
    v = json_loads(body)
    if type(v) is not list:
        raise HTTPError(tr("respuesta de GitHub inesperada"))
    return v


def _assets(r):
    """{nombre: (url https, tamaño)} de una Release del JSON de GitHub (lo raro se descarta)."""
    assets = {}
    for a in r.get("assets") if type(r.get("assets")) is list else []:
        if type(a) is not dict:
            continue
        n, u, s = a.get("name"), a.get("browser_download_url"), a.get("size")
        if _safe_name(n) and type(u) is str and u.startswith("https://") and type(s) is int:
            assets[n] = (u, s)
    return assets


def candidates(rels, info):
    """Filtro UC-1 y UC-30: ni drafts ni prereleases (D9), etiqueta vU.P.S (vU.P.S.B solo en
    sandbox), más nueva que la instalada. Devuelve [{tag, version, assets}] de más a menos nueva."""
    chan = info.get("channel") or "stable"
    four = chan == "sandbox"
    cur = parse_version("v" + (info.get("version") or "0.0.0"), True) or (0, 0, 0)
    out = []
    for r in rels:
        if type(r) is not dict or r.get("draft") is not False or r.get("prerelease") is not False:
            continue
        ver = parse_version(r.get("tag_name"), four)
        if ver is None or ver <= cur:
            continue
        out.append({"tag": r["tag_name"], "version": ver, "assets": _assets(r)})
    out.sort(key=lambda c: c["version"], reverse=True)
    return out


def _small(cand, name):
    if name not in cand["assets"]:
        raise ValueError(tr("a la Release %s le falta el asset %s") % (cand["tag"], name))
    st, hdrs, body = https_get(cand["assets"][name][0])
    if st != 200:
        raise HTTPError(tr("%s: HTTP %d") % (name, st))
    if len(body) > SMALL_MAX:
        raise ValueError(tr("%s demasiado grande") % name)
    return body


def _keyring(info):
    kr = info.get("keyring") or {}
    return dict((k, (bytes.fromhex(v["pubkey"]), list(v["channels"])))
                for k, v in (kr.get("keys") or {}).items() if "pubkey" in v)


def cache_dir(tag):
    return CACHE + "/" + tag[1:]


def check_release(cand, info, say):
    """Trae el manifiesto (y los registros de claves) de la Release y lo comprueba ANTES de
    descargar nada grande: firma con el anillo de claves del sistema, canal y versión. Los
    registros de claves los verifica y aplica el kernel (update_keyrec). Devuelve el manifiesto
    analizado, y deja manifiesto, firma, registros y changelog en la caché."""
    v = cand["tag"][1:]
    d = cache_dir(cand["tag"])
    _mkdirs(d)
    recs = sorted((n for n in cand["assets"] if n.startswith("keyrec-") and not n.endswith(".sig")
                   and _num(n[7:]) and len(n) <= 12), key=lambda n: int(n[7:]))
    if len(recs) > 32:                          # 2.0.1: el almacén admite 28 registros
        raise ValueError(tr("la Release %s trae demasiados registros de claves") % cand["tag"])
    for n in recs:
        apply_keyrec(n, _small(cand, n), _small(cand, n + ".sig"), say)
    info = update_info()                       # el anillo puede haber cambiado
    manifest = _small(cand, "uc-manifest-v" + v)
    sig = _small(cand, "uc-manifest-v%s.sig" % v)
    ok, m = manifest_check(manifest, sig, _keyring(info))
    if not ok:
        raise ValueError(tr("manifiesto de %s rechazado: %s") % (cand["tag"], m))
    if m["version"] != v:
        raise ValueError(tr("el manifiesto dice %s y la Release es %s") % (m["version"], cand["tag"]))
    if m["channel"] != info.get("channel"):
        raise ValueError(tr("la Release es del canal %s y este sistema es %s (UC-6)")
                         % (m["channel"], info.get("channel")))
    text = _small(cand, m["changelog"]["asset"])
    if sha256_hex(text) != m["changelog"]["sha256"]:
        raise ValueError(tr("el changelog no coincide con el manifiesto"))
    write_file(d + "/manifest", manifest)
    write_file(d + "/manifest.sig", sig)
    write_file(d + "/changelog", text)
    return m


def _file_size(path):
    try:
        return stat(path)["size"]
    except OSError:
        return -1


def _hash_files(paths):
    h = hash_open("sha256")
    for p in paths:
        fd = open(p)
        try:
            while True:
                b = read(fd, 65536)
                if not b:
                    break
                write(h, b)
        finally:
            close(fd)
    out = read(h, 64).decode()
    close(h)
    return out


def _part_sizes(c):
    if c["parts"] == 1:
        return [c["size"]]
    sizes = []
    left = c["size"]
    for i in range(c["parts"]):
        n = min(left, 4 * 1024 * 1024) if i < c["parts"] - 1 else left
        sizes.append(n)
        left -= n
    return sizes


def download(cand, m, say):
    """Descarga los assets del manifiesto a la caché, reanudando lo que ya haya (Range).
    Comprueba tamaño y SHA-256 de cada componente; si no coincide, lo borra y lo descarga
    una vez más; si se repite, error (SPEC_UC §11)."""
    d = cache_dir(cand["tag"])
    todo = 0
    for comp in m["order"]:
        c = m["components"][comp]
        for n, size in zip(asset_names(c), _part_sizes(c)):
            todo += max(0, size - max(0, _file_size(d + "/" + n)))
    try:
        sf = _check(syscall(SYS_STATFS, UC_DIR))
        free = sf["free_blocks"] * sf["block_size"] - 256 * 1024       # margen para metadatos
    except (OSError, KeyError, TypeError):
        free = None
    if free is not None and todo > free:
        raise ValueError(tr("no hay espacio en la caché: faltan %d bytes y quedan %d") % (todo, free))
    for comp in m["order"]:
        c = m["components"][comp]
        names = asset_names(c)
        sizes = _part_sizes(c)
        for attempt in (1, 2):
            for n, size in zip(names, sizes):
                if not _safe_name(n):
                    raise ValueError(tr("nombre de asset no válido"))
                if n not in cand["assets"]:
                    raise ValueError(tr("a la Release %s le falta el asset %s") % (cand["tag"], n))
                path = d + "/" + n
                have = _file_size(path)
                if have > size:
                    unlink(path)
                    have = -1
                if have == size:
                    continue
                say(tr("uc: descargando %s (%d de %d bytes%s)") % (
                    n, size - max(0, have), size, tr(", reanudando") if have > 0 else ""))
                st, hdrs, got = https_download(cand["assets"][n][0], path, max(0, have),
                                               limit=size)
                if st not in (200, 206) or _file_size(path) != size:
                    raise ValueError(tr("descarga incompleta de %s (HTTP %d, %d de %d bytes)")
                                     % (n, st, _file_size(path), size))
            if _hash_files([d + "/" + n for n in names]) == c["sha256"]:
                break
            for n in names:
                unlink(d + "/" + n)
            if attempt == 2:
                raise ValueError(tr("%s no coincide con el manifiesto tras repetir la descarga") % comp)
            say(tr("uc: %s no coincide con el manifiesto: se descarga otra vez") % comp)
    write_file(d + "/complete", "ok\n")
    for name, t in listdir(CACHE):                      # solo se guarda una versión
        if t == "dir" and name != cand["tag"][1:]:
            _rmtree(CACHE + "/" + name)


def install_cached(tag, say, snapshot=True):
    d = CACHE + "/" + tag[1:]
    if not exists(d + "/complete"):
        raise ValueError(tr("%s no está descargada") % tag)
    manifest = read_file(d + "/manifest")
    sig = read_file(d + "/manifest.sig")

    def feed(name, sink, need):
        if not need:
            return
        fd = open(d + "/" + name)
        try:
            while True:
                b = read(fd, CHUNK)
                if not b:
                    break
                sink(b)
        finally:
            close(fd)

    res = install_core(update_info(), manifest, sig, feed, lambda: read_file(d + "/changelog"),
                       say, snapshot)
    _rmtree(d)
    return res


def _ts_release(api, repo, rels):
    """Assets de la Release del sello de tiempo: de la lista si está, si no por su etiqueta."""
    for r in rels:
        if type(r) is dict and r.get("tag_name") == TS_TAG:
            return r
    st, hdrs, body = https_get("%s/repos/%s/releases/tags/%s" % (api.rstrip("/"), repo, TS_TAG),
                               {"Accept": "application/vnd.github+json"})
    if st in (403, 429):
        raise RateLimited(_rate_wait(hdrs))
    if st == 404:
        return None
    if st != 200:
        raise HTTPError(tr("GitHub respondió %d") % st)
    v = json_loads(body)
    return v if type(v) is dict else None


def freshness(api, repo, rels, info, cand, st):
    """SPEC_UC §5.6: ¿confirma el sello firmado que no nos esconden ninguna versión?
    Actualiza `st` (estado en línea) y devuelve (estado, motivo)."""
    chan = info.get("channel") or "stable"
    installed = parse_version("v" + (info.get("version") or "0.0.0")) or (0, 0, 0)
    try:
        keys = load_ts_keys()
    except ValueError as e:
        return _fresh(st, "sin_confirmar", tr("claves de sello de tiempo dañadas: %s") % e)
    if not keys:
        return _fresh(st, "sin_confirmar", tr("este sistema no trae claves de sello de tiempo"))
    try:
        r = _ts_release(api, repo, rels)
        if r is None:
            return _fresh(st, "sin_confirmar", tr("la fuente no publica sello de tiempo"))
        tsc = {"tag": TS_TAG, "assets": _assets(r)}
        name = "uc-timestamp-" + chan
        ts = verify_timestamp(_small(tsc, name), _small(tsc, name + ".sig"), keys, chan)
    except (HTTPError, TLSError, JsonError, OSError, ValueError) as e:
        return _fresh(st, "sin_confirmar", tr("sello de tiempo no válido o inalcanzable: %s") % e)
    offered = {}
    if cand is not None:
        try:
            offered[cand["version"]] = sha256_hex(read_file(cache_dir(cand["tag"]) + "/manifest"))
        except OSError:
            offered[cand["version"]] = None
    for c in candidates(rels, info):
        offered.setdefault(c["version"], None)
    estado, why = judge(ts, _now(), st.get("ts_issued", ""), offered, installed)
    if estado != "sin_confirmar":
        st["ts_issued"] = ts["issued"]             # no se acepta después uno más antiguo
        st["ts_expires"] = ts["expires"]
    return _fresh(st, estado, why)


def _fresh(st, estado, why):
    st["fresh"] = estado
    st["fresh_why"] = why.replace("\n", " ")
    return estado, why


def find_update(say, force=False):
    """Consulta GitHub (como mucho una vez cada uc.intervalo s, salvo force; nunca antes del
    plazo que imponga un 403/429). Devuelve (candidata o None, manifiesto o None)."""
    st = online_state()
    now = int(time())
    if now < int(st.get("retry", "0")):
        raise RateLimited(int(st["retry"]) - now)
    vals = conf_load()[0]
    if not force and now < int(st.get("last", "0")) + int(vals.get("uc.intervalo", "21600")):
        return None, None
    info = update_info()
    st["last"] = str(now)
    try:
        rels = gh_releases(vals.get("uc.api", "https://api.github.com"),
                           vals.get("uc.repo", "Elmoderador/PyOS"))
    except RateLimited as e:
        st["retry"] = str(now + int(e.args[0]))
        online_save(st)
        raise
    online_save(st)
    api = vals.get("uc.api", "https://api.github.com")
    repo = vals.get("uc.repo", "Elmoderador/PyOS")
    cands = candidates(rels, info)
    cand, m = (cands[0], check_release(cands[0], info, say)) if cands else (None, None)
    st["available"] = cand["tag"] if cand else "-"
    try:
        estado, why = freshness(api, repo, rels, info, cand, st)
    except RateLimited as e:
        estado, why = _fresh(st, "sin_confirmar", tr("GitHub limita las consultas (%d s)") % e.args[0])
    online_save(st)
    if estado == "oculta":                       # congelación: no se confía en esta respuesta
        raise ValueError(tr("posible ataque de congelación: %s") % why)
    if estado != "ok":
        say(tr("uc: aviso: no se puede confirmar que esta sea la última versión (%s)") % why)
    return cand, m


def release_kinds(m):
    """Tipos de cambio de una versión (3.0: la unión de los componentes; sirve también para un
    manifiesto antiguo con un solo `type`, en el que un componente S no debe quedar oculto)."""
    if m.get("kinds"):
        return list(m["kinds"])
    out = []
    for comp in m["order"]:
        ch = m["components"][comp].get("change", "U")
        for k in ([] if ch == "none" else ch.split("+")):
            if k not in out:
                out.append(k)
    return [k for k in ("U", "P", "S") if k in out]


def changes_allowed(m, tipos):
    """UC-3 (3.0): ¿se puede instalar sola con la política uc.tipos (p. ej. "S" o "S,P")?
    - si todos sus tipos están permitidos, sí;
    - si S está permitido y la versión trae S, también aunque traiga además P: una corrección
      de seguridad no queda bloqueada (ni oculta) por los arreglos de fallos que la acompañan;
    - un U solo se instala solo si U está permitido (aunque traiga S: se avisa de que la trae).
    """
    allowed = [t.strip() for t in tipos.split(",") if t.strip()]
    kinds = release_kinds(m)
    if all(k in allowed for k in kinds):
        return True
    return "S" in allowed and "S" in kinds and all(k in ("P", "S") for k in kinds)
