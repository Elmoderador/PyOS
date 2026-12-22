"""5.0.0 (U5): PyOS Term más fácil.
- Una orden que no existe sugiere la instalada más parecida («¿quisiste decir…?»).
- El prompt dice el código de la última orden si falló: «[127] prueba@pyos:/root# » (el «# » del
  final no cambia: lo usan los guiones y las pruebas).
- Tab: en «cd» solo completa carpetas; tras «elevar» (y «-c caps») completa órdenes.
- Al entrar: versión, idioma y una pista de Tab e «idioma»."""
from tests.test_term import boot, image  # noqa: F401  (fixture)


def test_sugerencias_prompt_y_tab(image):
    rc, out = boot(image, ["lss /", "uptme", "sl", "zzzzzz", "echo bien",
                           "cd /etc/py\t", "pwd", "cd /", "elevar uptim\t\x03", "halt"])
    assert "Tab completa órdenes y rutas" in out and "Español (España)" in out
    assert "lss: orden no encontrada (¿quisiste decir «ls»?)" in out
    assert "uptme: orden no encontrada (¿quisiste decir «uptime»?)" in out    # falta una letra
    assert "sl: orden no encontrada (¿quisiste decir «ls»?)" in out           # letras cambiadas
    assert "zzzzzz: orden no encontrada\n" in out.replace("\r", "")           # nada parecido
    assert "[127] prueba@pyos:/root# echo bien" in out                          # falló la anterior
    assert "\nprueba@pyos:/root# cd /etc/py" in out.replace("\r", "")            # tras un acierto, sin código
    assert "cd /etc/pyos/" in out and "\n/etc/pyos\n" in out.replace("\r", "")   # cd: solo carpetas
    assert "elevar uptime " in out                                            # tras elevar, órdenes
