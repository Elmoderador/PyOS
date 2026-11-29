# turbo — el modo turbo de PyOS (huevo de pascua). En 'help': «turbo: Baja 1ms».
# Lo pidió el propietario: «que abra 1 ms más rápido, pero 1 ms eh, no más». Como el arranque
# no tiene ninguna espera fija y su duración varía cientos de ms entre una vez y otra, ese
# milisegundo no se puede medir; turbo lo dice tal cual, después de tardar más de lo que ahorra.

def barra(i, n, ancho=24):
    llenos = ancho * i // n
    return "[" + "#" * llenos + "." * (ancho - llenos) + "]"


def main(argv):
    pasos = [tr("Calentando el intérprete"), tr("Alineando los bits"),
             tr("Quitando un milisegundo"), tr("Puliendo el milisegundo quitado")]
    t0 = uptime_ms()
    for i, paso in enumerate(pasos):
        write(1, ("\r%s %s...            " % (barra(i, len(pasos)), paso)).encode("utf-8"))
        sleep_ms(400)
    write(1, ("\r%s %s                         \n" % (barra(1, 1), tr("Listo."))).encode("utf-8"))
    print()
    print(tr("MODO TURBO ACTIVADO: PyOS ahora arranca 1 ms más rápido.*"))
    print()
    print(tr("Este comando ha tardado %d ms en ahorrarte 1 ms.") % (uptime_ms() - t0))
    print(tr("* De una vez a otra el arranque varía cientos de ms: ese milisegundo no se "
             "puede medir, así que no se puede demostrar ni desmentir."))
    print(tr("  (turbo no toca nada del sistema. Pero oye, ¿quién lo va a notar?)"))
    return 0
