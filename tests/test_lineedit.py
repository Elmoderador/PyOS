"""Editor de línea de la shell (Term 2.0): teclas, historial y que Ctrl+C siga funcionando."""
from pyos.hal.emulated import Raw

from tests.secbench import _image
from tests.test_sec import boot

L, R, U, D = b"\x1b[D", b"\x1b[C", b"\x1b[A", b"\x1b[B"


def _run(steps):
    return boot(_image(), steps + ["halt"], timeout=60).replace("\r", "")


def test_edicion_en_medio_de_la_linea():
    # "eco hola" -> mover a la izquierda 5 y corregir "eco" por "echo"
    out = _run([Raw(b"eco hola" + L * 5 + b"\x7f\x7fcho" + R * 2 + b"\n", 0.4), "echo fin"])
    assert "\nhola\n" in out and "fin" in out and "?" not in out.split("# echo fin")[0][-200:]


def test_inicio_fin_supr_y_ctrl_u():
    out = _run([Raw(b"xx echo A\x01\x1b[3~\x1b[3~\x05B\n", 0.4),     # borra "xx" desde el inicio
                Raw(b"basura\x15echo C\n", 0.4)])                       # Ctrl+U borra lo escrito
    assert "\nAB\n" in out and "\nC\n" in out and "basura: no se encontró" not in out


def test_historial_con_flechas_y_esc_suelto():
    out = _run(["echo primero", "echo segundo", Raw(U + U + b"\n", 0.4),
                Raw(U + D + D + b"echo tras\n", 0.4), Raw(b"\x1bzecho z\n", 0.4)])
    assert out.count("\nprimero\n") == 2               # ↑↑ recupera "echo primero"
    assert "\ntras\n" in out                           # ↓ más allá del final: línea vacía
    assert "zecho" in out                              # Esc + z: la z no se pierde


def test_ctrl_c_descarta_la_linea_y_sigue_interrumpiendo_ordenes():
    out = _run([Raw(b"esto no se ejecuta\x03", 0.4), "spin", Raw(b"\x03", 0.5), "echo vivo"])
    assert "esto no se ejecuta^C" in out and "no se encontró" not in out
    assert out.count("^C") == 2 and "\nvivo\n" in out


def test_autocompletado_con_tab():
    from tests.sysfuzz import add_files
    img = _image()
    add_files(img, {"/root/informe_largo.txt": b"contenido\n", "/root/infierno.txt": b"x\n"})
    out = boot(img, [Raw(b"ech\t ok\n", 0.4),                 # orden: "echo "
                     Raw(b"cat /root/informe_l\t\n", 0.4),     # ruta única
                     Raw(b"cat /root/inf\t\t\x15\n", 0.6),     # dos opciones: se listan
                     "halt"], timeout=60).replace("\r", "")
    assert "\nok\n" in out and "\ncontenido\n" in out
    assert "infierno.txt  informe_largo.txt" in out
