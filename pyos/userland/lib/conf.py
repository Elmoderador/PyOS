# /lib/conf.py — configuración del sistema (PyOS 2.0).  Uso:  include("/lib/conf.py")
#
# Formato de /etc/pyos.conf y de /usr/share/pyos/defaults.conf:
#   [seccion]
#   clave = valor          -> "seccion.clave"
# Comentarios con '#'. Lo de /etc manda sobre los valores por defecto.
# conf_get/conf_set hablan con confd (canal "config") si está en marcha; si no, leen el
# fichero directamente (conf_set sin confd escribe el fichero igual que confd).
include("/lib/chan.py")

CONF_DEFAULTS = "/usr/share/pyos/defaults.conf"
CONF_FILE = "/etc/pyos.conf"
# 3.0: confd corre con su usuario y es dueño de /etc/pyos.conf, no de /etc, así que lo reescribe
# en el sitio. Para que un corte a medias no lo deje cortado, antes deja el texto entero en
# CONF_REDO (terminado en CONF_END); confd lo vuelve a aplicar al arrancar si quedó ahí.
CONF_REDO = "/var/lib/confd/pyos.conf.nuevo"
CONF_END = "# fin de pyos.conf\n"
CONF_KEY_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789_"


def conf_valid_key(key):
    if type(key) is not str or not 3 <= len(key) <= 64 or key.count(".") != 1:
        return False
    for part in key.split("."):
        if not part:
            return False
        for c in part:
            if c not in CONF_KEY_CHARS:
                return False
    return True


def conf_valid_value(v):
    if type(v) is not str or len(v) > 256 or v != v.strip():
        return False
    for c in v:
        if ord(c) < 32 or c == "\x7f":
            return False
    return True


def conf_parse(text):
    out, section = {}, None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            continue
        if "=" in line and section:
            k, v = line.split("=", 1)
            key = section + "." + k.strip()
            if conf_valid_key(key):
                out[key] = v.strip()
    return out


def conf_dump(values):
    sections = {}
    for key in sorted(values):
        s, k = key.split(".", 1)
        sections.setdefault(s, []).append("%s = %s" % (k, values[key]))
    return "".join("[%s]\n%s\n\n" % (s, "\n".join(lines)) for s, lines in sorted(sections.items()))


def conf_load_file(path):
    try:
        return conf_parse(read_file(path).decode("utf-8", "replace"))
    except OSError:
        return {}


def conf_load():
    """(valores efectivos, valores de /etc/pyos.conf)."""
    user = conf_load_file(CONF_FILE)
    vals = conf_load_file(CONF_DEFAULTS)
    vals.update(user)
    return vals, user


def conf_write(user):
    text = conf_dump(user) + CONF_END
    try:
        write_file(CONF_REDO, text)
        sync()
        redo = True
    except OSError:
        redo = False                    # sin /var/lib/confd (2.x a medio migrar): sin red de seguridad
    write_file(CONF_FILE, text)
    if redo:
        sync()
        unlink(CONF_REDO)


def conf_recover():
    """Al arrancar confd: termina una escritura que un corte dejó a medias."""
    try:
        text = read_file(CONF_REDO).decode("utf-8", "replace")
    except OSError:
        return False
    done = text.endswith(CONF_END)
    if done:
        write_file(CONF_FILE, text)
        sync()
    unlink(CONF_REDO)
    return done


def _conf_ask(msg):
    try:
        fd = chan_connect("config")
    except OSError:
        return None
    try:
        chan_send(fd, msg)
        return chan_recv(fd)
    finally:
        close(fd)


def conf_get(key, default=None):
    rep = _conf_ask({"op": "get", "key": key})
    if rep is None:
        return conf_load()[0].get(key, default)
    v = rep.get("value")
    return default if v is None else v


def conf_set(key, value):
    if not conf_valid_key(key) or not conf_valid_value(value):
        raise ValueError(tr("clave o valor no válidos"))
    rep = _conf_ask({"op": "set", "key": key, "value": value})
    if rep is None:
        vals, user = conf_load()
        user[key] = value
        conf_write(user)
        return
    if "error" in rep:
        raise ValueError(rep["error"])
