# /lib/look/kit.py — kit de componentes de LOOK 4.0 (Control Center y apps del sistema).
# include("/lib/look/kit.py") después de core.py. Todo se dibuja con los colores del tema (T) y
# respeta la accesibilidad (d_focus, line_h, letter_space): con el tema de contraste o el foco
# muy visible, los componentes cambian solos.
#
#   k_sidebar(g, x, y, w, h, items, sel, focused)      items: [(texto, icono)]
#   k_card(g, x, y, w, h, title, value, sub, state)     state: "ok" | "aviso" | "mal" | "?"
#   k_list(g, x, y, w, h, rows, sel, top, focused)      rows: [texto] o [(texto, color)]
#   k_state(g, x, y, w, h, kind, text)                  kind: "cargando" | "error" | "vacio"
#   k_search(g, x, y, w, h, text, focused)
#   k_confirm(wm, title, text, action, danger=True)     diálogo; el botón seguro tiene el foco
#   k_ask(chan, op, args, timeout_ms)                   petición v1 a un servicio, sin colgar LOOK

K_STATE_COL = {"ok": 0x15803D, "aviso": 0xB45309, "mal": 0xC81E1E, "?": 0x5B6270}   # 4,5:1 con blanco
K_STATE_TXT = {"ok": "OK", "aviso": "!", "mal": "X", "?": "?"}


def k_state_color(state):
    if acc("contraste"):
        return {"ok": 0xFFFFFF, "aviso": 0xFFD400, "mal": 0xFF3B30}.get(state, 0xE5E5E5)
    return K_STATE_COL.get(state, K_STATE_COL["?"])


def k_sidebar_first(h, n, sel):
    """5.0.0: primera fila visible para que `sel` se vea cuando no caben todas (zoom 150 %, el CC
    con las secciones de Ajustes)."""
    rh = max(30, line_h() + 10)
    rows = max(1, (h - 6) // rh)
    return 0 if n <= rows else max(0, min(sel - rows + 1, n - rows))


def k_sidebar(g, x, y, w, h, items, sel, focused):
    g.append(("rect", x, y, w, h, T["field"]))
    g.append(("rect", x + w - 1, y, 1, h, T["line"]))
    rh = max(30, line_h() + 10)
    first = k_sidebar_first(h, len(items), sel)
    if first:
        g.append(("text", x + w - 18, y, "^", T["muted"], None))
    for i, (label, icon) in enumerate(items):
        if i < first:
            continue
        ry = y + 6 + (i - first) * rh
        if ry + rh > y + h:
            g.append(("text", x + w - 18, y + h - FH, "v", T["muted"], None))
            break
        on = i == sel
        if on:
            g.append(("rect", x + 4, ry, w - 9, rh - 4, T["sel"]))
            g.append(("rect", x + 4, ry, 4, rh - 4, T["accent"]))
        pair = ICONS.get(icon, ICONS["app"])
        g.append(("bitmap", x + 14, ry + (rh - 4 - 16) // 2, pair[0], pair[1], 1))
        g.append(("text", x + 38, ry + (rh - 4 - FH) // 2, clip_text(label, w - 46),
                  T["sel_text"] if on else T["text"], None))
        if on and focused:
            d_focus(g, x + 4, ry, w - 9, rh - 4)


def k_sidebar_hit(y0, y, n, first=0):
    rh = max(30, line_h() + 10)
    i = (y - y0 - 6) // rh + first
    return i if first <= i < n else None


def k_card(g, x, y, w, h, title, value, sub, state):
    g.append(("rect", x, y, w, h, T["field"]))
    g.append(("frame", x, y, w, h, T["line"], 1))
    col = k_state_color(state)
    g.append(("rect", x, y, 5, h, col))
    g.append(("text", x + 14, y + 8, clip_text(title, w - 60), T["muted"], None))
    badge = tr(K_STATE_TXT.get(state, "?"))
    bw = text_w(badge) + 12
    g.append(("rect", x + w - bw - 8, y + 8, bw, FH + 2, col))
    g.append(("text", x + w - bw - 2, y + 9, badge, 0x000000 if acc("contraste") else 0xFFFFFF, None))
    g.append(("text", x + 14, y + 12 + FH, clip_text(value, w - 24), T["text"], None))
    if sub:
        g.append(("text", x + 14, y + 16 + 2 * FH, clip_text(sub, w - 24), T["muted"], None))


def k_list(g, x, y, w, h, rows, sel, top, focused):
    g.append(("rect", x, y, w, h, T["field"]))
    g.append(("frame", x, y, w, h, T["accent"] if focused else T["line"], 1))
    rh = line_h()
    n = max(1, (h - 8) // rh)
    for i, row in enumerate(rows[top:top + n]):
        text, col = (row, T["text"]) if type(row) is str else row
        ry = y + 4 + i * rh
        if top + i == sel:
            g.append(("rect", x + 2, ry - 1, w - 16, rh, T["sel"]))
            col = T["sel_text"]
        g.append(("text", x + 6, ry, clip_text(text, w - 24), col, None))
    d_scrollbar(g, x + w - 12, y + 2, h - 4, len(rows), n, top)
    return n


def k_state(g, x, y, w, h, kind, text):
    col = {"error": T["danger"], "cargando": T["accent"]}.get(kind, T["muted"])
    mark = {"error": "X", "cargando": "...", "vacio": "-"}.get(kind, "")
    g.append(("rect", x, y, w, h, T["field"]))
    g.append(("frame", x, y, w, h, col, 1))
    yy = y + 12
    for line in wrap_text("%s %s" % (mark, text), w - 24)[:max(1, (h - 16) // FH)]:
        g.append(("text", x + 12, yy, line, col if kind == "error" else T["text"], None))
        yy += FH + 2


def k_search(g, x, y, w, h, text, focused):
    d_field(g, x, y, w, h, text if (text or focused) else tr("Buscar ( / )"), focused,
            len(text) if focused else None)


def k_confirm(wm, title, text, action):
    """Confirmación de una acción con consecuencias: «Cancelar» tiene el foco (Intro no la
    dispara por accidente)."""
    return wm.message(title, text, [(tr("Cancelar"), None), (tr("Continuar"), action)], default=0)


def k_ask(chan, op, args=None, timeout_ms=1500):
    """Petición v1 a un servicio sin bloquear LOOK más de timeout_ms. Devuelve (resultado, error):
    resultado es el dict sin "v"/"ok"; error es el texto si algo falla (servicio caído, colgado,
    versión...)."""
    try:
        fd = chan_connect(chan)
    except OSError as e:
        return None, tr("el servicio %s no está en marcha (%s)") % (chan, e)
    try:
        msg = {"v": 1, "op": op}
        for k in (args or {}):
            msg[k] = args[k]
        chan_send(fd, msg)
        r, _ = poll([fd], [], timeout_ms)
        if not r:
            return None, tr("el servicio %s no contestó en %d ms") % (chan, timeout_ms)
        rep = chan_recv(fd)
    except (OSError, EOFError) as e:
        return None, tr("el servicio %s falló: %s") % (chan, e)
    finally:
        close(fd)
    if type(rep) is not dict or rep.get("v") != 1:
        return None, tr("respuesta sin contrato de %s") % chan
    if not rep.get("ok"):
        err = rep.get("error") or {}
        return None, "%s (%s)" % (err.get("msg", "?"), err.get("code", "?"))
    out = {}
    for k in rep:
        if k not in ("v", "ok"):
            out[k] = rep[k]
    return out, None
