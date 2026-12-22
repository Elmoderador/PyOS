"""5.0.0, Bloque D: Archivos más cómodo (escribir para ir a un nombre, ordenar por tamaño o fecha,
Inicio/Fin, espacio libre, volver a la carpeta de la que se viene), Procesos (solo los míos,
prioridad), «renice» y silenciar avisos por fuente o por app."""
import time

from tests.sysfuzz import add_files
from tests.test_look import ICON, LookSession, exit_look, image, menu_pick, save  # noqa: F401
from tests.test_term import boot


def test_archivos_escribir_ordenar_y_fin(image):
    add_files(image, {"/root/zeta.txt": b"z" * 3000, "/root/beta.txt": b"b", "/root/gamma.txt": b"g" * 50,
                      "/root/alfa/x.txt": b"x"})
    S = LookSession(image)

    def script(s):
        s.click(*ICON(1), double=True)                  # Archivos en /root
        time.sleep(0.8)
        s.keys(b"zet", 0.6)                             # salta a zeta.txt
        s.keys(b"\x1bOQ", 0.6)                          # F2: renombrar
        s.keys(b"\x7f" * 20 + b"grande.txt\r", 0.8)
        s.keys(b"\x1bOR", 0.6)                          # F3: por tamaño
        s.keys(b"\x1b[F", 0.4)                          # Fin: el más pequeño (beta.txt)
        s.keys(b"\x1bOQ", 0.6)
        s.keys(b"\x7f" * 20 + b"chico.txt\r", 0.8)
        s.keys(b"\x1b[H\r", 0.8)                        # Inicio (la carpeta alfa) e Intro: entra
        s.keys(b"\x7f", 0.8)                            # Retroceso: sube, con «alfa» marcada
        s.keys(b"\x1bOQ", 0.6)
        s.keys(b"\x7f" * 20 + b"alfa2\r", 0.8)
        s.shot("d5_archivos")
        exit_look(s)
    S.after = ["ls /root", "halt"]
    t = S.run(script)
    assert not S.errors, S.errors
    save(S, "d5_archivos")
    tail = t.split("ls /root", 1)[-1]
    assert "grande.txt" in tail and "chico.txt" in tail and "alfa2" in tail
    assert "zeta.txt" not in tail and "beta.txt" not in tail and "gamma.txt" in tail


def test_renice(image):
    rc, out = boot(image, ["renice", "renice 25 1", "renice 3 1", "halt"])
    assert "uso: renice 0..19 pid" in out
    assert "la prioridad va de 0 (más) a 19 (menos)" in out
    assert "renice: pid 1: [Errno 3]" in out             # no es hijo suyo (ni tiene sys.nice)


def test_silenciar_avisos_de_una_app_y_procesos(image):
    S = LookSession(image)

    def script(s):
        s.click(*ICON(0), double=True)                  # Terminal
        time.sleep(0.8)
        s.keys(b"notify --app copias 'copia hecha'\r", 1.5)
        s.keys(b"\x1bn", 1.0)                           # Alt+N: avisos
        s.keys(b"\t\t\r", 0.8)                          # Tab, Tab: «Silenciar este tipo»
        s.shot("d5_avisos")
        s.keys(b"\x1bw", 0.6)
        s.keys(b"notify --app copias 'otra'\r", 1.5)    # ya no salta (queda en el panel)
        s.shot("d5_silencio")
        s.keys(b"\x1bw", 0.6)
        s.keys(b"\x1ba", 1.5)                           # todas las apps -> Procesos
        s.keys(b"Procesos\r", 1.5)
        s.keys(b"\t\t\t\t\r", 1.0)                      # «Solo los míos»
        s.shot("d5_procesos")
        exit_look(s)
    S.after = ["cat /root/.look.conf", "cat /root/.look.log", "halt"]
    t = S.run(script)
    assert not S.errors, S.errors
    for n in S.shots:
        save(S, n)
    tail = t.split("cat /root/.look.conf", 1)[-1]
    assert "avisos_silenciados=notify.copias" in tail
    assert "No such file" in tail.split("cat /root/.look.log", 1)[1].split("prueba@pyos:")[0]
