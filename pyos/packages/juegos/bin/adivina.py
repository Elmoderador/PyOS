# adivina — adivina el número (1..100); usa /dev/random
def main(argv):
    fd = open("/dev/random")
    r = read(fd, 2)
    close(fd)
    secret = (r[0] * 256 + r[1]) % 100 + 1
    print(tr("He pensado un número del 1 al 100."))
    for intento in range(1, 8):
        s = input(tr("intento %d/7> ") % intento)
        if not s:
            return 1
        try:
            n = int(s)
        except ValueError:
            print(tr("eso no es un número"))
            continue
        if n == secret:
            print(tr("¡Correcto en %d intentos!") % intento)
            return 0
        print(tr("más alto") if n < secret else tr("más bajo"))
    print(tr("Se acabaron los intentos: era %d") % secret)
    return 1
