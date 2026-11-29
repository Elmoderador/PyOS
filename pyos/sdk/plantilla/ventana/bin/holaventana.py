# holaventana — plantilla de app con ventana propia (LOOK_API 2) del SDK de PyOS 2.0.
# Es un proceso aparte: si se cuelga o falla, LOOK sigue funcionando y cierra su ventana.
include("/lib/look2.py")


def pintar(w, n):
    w.draw([("rect", 0, 0, w.w, w.h, 0xF4F6FA),
            ("text", 16, 16, "Hola desde otro proceso", 0x1F2937),
            ("text", 16, 40, "Teclas pulsadas: %d (q cierra)" % n, 0x4B5563)])


def main(argv):
    try:
        w = LookWindow("Hola ventana", 360, 120)
    except LookError as e:
        print("holaventana: %s" % e)
        return 1
    n = 0
    pintar(w, n)
    while not w.closed:
        for ev in w.events(1000):
            if ev["op"] == "key":
                if ev["key"] == "q":
                    w.close()
                    break
                n += 1
                pintar(w, n)
            elif ev["op"] == "resize":
                pintar(w, n)
    return 0
