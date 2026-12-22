"""5.0.0, Bloque B: centro de configuración único (9), perfiles (13), temas en fichero (12) e
iconos personalizables (14).
- «Ajustes» abre el Control Center en Apariencia; sus 7 pestañas son secciones del CC.
- Perfiles: guardar los ajustes de LOOK con nombre y volver a ellos.
- Temas en fichero (.tema) con comprobación de contraste WCAG AA.
- Iconos del escritorio elegidos por la cuenta."""
import os
import time

from tests.sysfuzz import add_files
from tests.test_look import ICON, LookSession, W, H, exit_look, image, save  # noqa: F401

LOOK = os.path.join(os.path.dirname(__file__), "..", "pyos", "packages", "look")
CORE = open(os.path.join(LOOK, "lib", "look", "core.py"), encoding="utf-8").read()


def themes_ns():
    g = {"tr": lambda s: s}
    exec(CORE[CORE.index("THEMES = {"):CORE.index("def load_theme_files")], g)
    return g


def test_temas_en_fichero_se_comprueban():
    g = themes_ns()
    for n in ("atardecer", "oceano"):                       # los dos de ejemplo del paquete look
        text = open(os.path.join(LOOK, "usr", "share", "look", "temas", n + ".tema"), encoding="utf-8").read()
        th, why = g["theme_parse"](text)
        assert why is None and th["name"] in ("Atardecer", "Océano")
    th, why = g["theme_parse"]("nombre = Gris\ntext = #777777\nwin = #888888\n")
    assert th is None and "poco contraste entre text y win" in why
    assert g["theme_parse"]("nombre = X\nnoexiste = #000000\n")[1].startswith("línea 2: clave desconocida")
    assert g["theme_parse"]("nombre = X\ntext = rojo\n")[1].startswith("línea 2: color no válido")
    assert g["theme_parse"]("text = #000000\n")[1] == "falta «nombre = ...»"
    th, why = g["theme_parse"]("# comentario\nnombre = Casi azul\naccent = #1D4ED8\n")
    assert why is None and th["accent"] == 0x1D4ED8 and th["win"] == g["THEMES"]["azul"]["win"]
    # los temas de fábrica cumplen la misma regla
    for key, th in g["THEMES"].items():
        for a, b in g["THEME_PAIRS"]:
            assert g["contrast"](th[a], th[b]) >= 4.5, (key, a, b)


def test_ajustes_en_el_cc_perfiles_iconos_y_tema_en_fichero(image):
    add_files(image, {"/root/.pyos/temas/malo.tema": b"nombre = Malo\ntext = #777777\nwin = #888888\n",
                      "/root/.look.conf": b"theme=f:oceano\n"})
    S = LookSession(image)
    cx, cy = (W - 900) // 2 + 1, (H - 34 - 600) // 2 + 26         # contenido del CC

    def script(s):
        s.click(*ICON(5), double=True)                  # «Ajustes» -> CC en Apariencia
        time.sleep(1.5)
        s.shot("apariencia")
        s.keys(b"\x1b[B", 0.5)                          # Iconos
        s.keys(b"\r", 0.4)                              # al cuerpo
        s.keys(b"\x1b[C", 0.8)                          # → : otro icono para «Terminal»
        s.shot("iconos")
        s.keys(b"\x1b[D", 0.4)                          # ← vuelve a la lista
        s.keys(b"\x1b[B", 0.5)                          # Perfiles
        s.keys(b"\r\t\r", 0.8)                          # cuerpo, Tab: «Guardar...», Intro
        s.keys(b"trabajo\r", 1.0)
        s.shot("perfil")
        exit_look(s)
    S.after = ["cat /root/.look.conf", "ls /root/.pyos/perfiles", "cat /root/.pyos/perfiles/trabajo.conf",
               "cat /root/.look.log", "halt"]
    t = S.run(script)
    assert not S.errors, S.errors
    for n in S.shots:
        save(S, n)
    tail = t.split("PyOS LOOK")[-1]
    conf = tail.split("cat /root/.look.conf", 1)[1].split("ls /root", 1)[0]
    assert "theme=f:oceano" in conf                      # el tema en fichero se cargó y se quedó
    assert "icono.terminal=" in conf                     # el icono elegido
    assert "trabajo.conf" in tail
    prof = tail.split("cat /root/.pyos/perfiles/trabajo.conf", 1)[1].split("cat /root/.look.log", 1)[0]
    assert "theme=f:oceano" in prof and "icono.terminal=" in prof
    assert "No such file" in tail.split("cat /root/.look.log", 1)[1].split("prueba@pyos:")[0]
    assert S.shots["apariencia"] != S.shots["iconos"]
