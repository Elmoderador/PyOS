# holamundo — plantilla de programa de texto del SDK de PyOS 2.0.
# Un programa de PyOS es un fichero .py con main(argv) -> estado de salida. Las funciones de
# la biblioteca estándar de PyOS (print, read_file, spawn, ...) están disponibles sin importar
# nada; las de 2.0 se cargan con include("/lib/<módulo>.py") (docs/SDK.md).


def main(argv):
    nombre = argv[1] if len(argv) > 1 else "mundo"
    print("hola, %s (PyOS %s)" % (nombre, uname()[2]))
    return 0
