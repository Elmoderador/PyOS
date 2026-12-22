"""4.0.0, fase 9 (LOOK 4.0 y accesibilidad): contraste WCAG 2.1 de todos los temas y de los
colores propios del Control Center, atajos configurables y buscador global con las secciones
del Control Center."""
import ast
import os

LOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pyos", "packages", "look", "lib", "look")


def _src(name):
    return open(os.path.join(LOOK, name), encoding="utf-8").read()


def themes():
    s = _src("core.py")
    g = {"tr": lambda x: x}
    exec(s[s.index("THEMES = {"):s.index("ACCESS_THEMES = (")], g)
    return g["THEMES"]


def lum(c):
    def ch(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch((c >> 16) & 255) + 0.7152 * ch((c >> 8) & 255) + 0.0722 * ch(c & 255)


def ratio(a, b):
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


PAIRS = [("text", "win"), ("muted", "win"), ("text", "field"), ("muted", "field"), ("text", "btn"),
         ("sel_text", "sel"), ("accent_text", "accent"), ("title_text", "title1"), ("title_text", "title2"),
         ("task_text", "task"), ("task_text", "task_btn"), ("task_text", "task_on"), ("danger", "win"),
         ("danger", "field"), ("text", "menu"), ("term_fg", "term_bg"), ("title_off_text", "title_off1"),
         ("title_off_text", "title_off2")]


def test_todos_los_temas_cumplen_wcag_aa_y_contraste_aaa():
    bad = []
    for name, t in themes().items():
        need = 7.0 if name == "contraste" else 4.5
        for a, b in PAIRS:
            r = ratio(t[a], t[b])
            if r < need:
                bad.append((name, a, b, round(r, 2)))
    assert bad == []


def test_colores_propios_del_cc_con_texto_blanco():
    g = {}
    src = _src("kit.py")
    exec(compile(src[src.index("K_STATE_COL"):src.index("K_STATE_TXT")], "kit", "exec"), g)
    for state, col in g["K_STATE_COL"].items():
        assert ratio(col, 0xFFFFFF) >= 4.5, (state, hex(col))
    assert ratio(0x15803D, 0xFFFFFF) >= 4.5 and ratio(0xB45309, 0xFFFFFF) >= 4.5


def shortcut_env(settings):
    s = _src("core.py")
    g = {"SETTINGS": settings}
    i = s.index("SHORTCUTS = ")
    exec(s[i:s.index("def save_settings")], g)
    return g["shortcut_map"]()


def test_atajos_de_fabrica_y_configurables_sin_pisarse():
    m = shortcut_env({})
    assert m["alt-l"] == "buscar" and m["f4"] == "cerrar" and m["alt-c"] == "control" and m["super"] == "menu"
    m = shortcut_env({"atajo.buscar": "alt-b", "atajo.control": "alt-l,f9"})
    assert m["alt-b"] == "buscar" and "alt-l" not in [k for k, v in m.items() if v == "buscar"]
    assert m["alt-l"] == "control" and m["f9"] == "control"
    m = shortcut_env({"atajo.avisos": "alt-l", "atajo.buscar": "alt-l"})   # la misma tecla: gana la primera
    assert m["alt-l"] == "buscar"
    m = shortcut_env({"atajo.cerrar": "q,ctrl-x"})                         # letras sueltas: no (escribirían)
    assert "q" not in m and "ctrl-x" not in m


def test_el_buscador_global_conoce_todas_las_secciones_del_cc():
    tree = ast.parse(_src("apps3.py"))
    index = None
    for n in tree.body:
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "CC_INDEX":
            index = [(e.elts[0].args[0].value, e.elts[1].args[0].value) for e in n.value.elts]
    cc = ast.parse(_src("cc.py"))
    sections = {}
    for n in cc.body:
        if isinstance(n, ast.ClassDef) and n.name.startswith("CC"):
            for f in n.body:
                if isinstance(f, ast.FunctionDef) and f.name == "__init__":
                    vals = {}
                    for st in ast.walk(f):
                        if isinstance(st, ast.Assign) and isinstance(st.targets[0], ast.Attribute) \
                                and st.targets[0].attr in ("title", "keywords") and isinstance(st.value, ast.Call):
                            vals[st.targets[0].attr] = st.value.args[0].value
                    if "title" in vals:
                        sections[vals["title"]] = vals.get("keywords")
    # 5.0.0 (D5-3): las pestañas de Ajustes son secciones del CC (CCSettings, título no literal)
    settings = {"Apariencia", "Idioma", "Accesibilidad", "Teclado", "Reloj", "Servicios", "Sistema"}
    assert sections and set(sections.items()) <= set(index)
    assert {t for t, _ in index} == set(sections) | settings and len(index) == len(set(index))
