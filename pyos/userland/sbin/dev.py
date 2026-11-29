# /sbin/dev — dispositivos y su configuración.
#   dev | dev list | dev pci | dev irq | dev kbd [es|latam|us|gb|de|fr|it|pt|br]
#   dev kbd fijas si|no | dev kbd lento si|no      (accesibilidad: teclas fijas, teclado lento)
KBD_LAYOUTS = "es, latam, us, gb, de, fr, it, pt, br"
def main(argv):
    cmd = argv[1] if len(argv) > 1 else "list"
    if cmd == "list":
        print(tr("MAJ,MIN NOMBRE   DESCRIPCIÓN"))
        print(read_file("/proc/devices").decode(), end="")
        info = hwinfo()
        for k in ("kbd", "uart", "timer"):
            if k in info:
                print("%-8s %s" % (k + ":", info[k]))
        return 0
    if cmd == "pci":
        print(read_file("/proc/pci").decode(), end="")
        return 0
    if cmd == "irq":
        print(read_file("/proc/interrupts").decode(), end="")
        return 0
    if cmd == "kbd":
        try:
            if len(argv) == 4 and argv[2] in ("fijas", "lento") and argv[3] in ("si", "no"):
                r = kbdopts({argv[2]: argv[3] == "si"})
                print(tr("teclado: teclas fijas %s, teclado lento %s") % (
                    tr("sí") if r["fijas"] else tr("no"), tr("sí") if r["lento"] else tr("no")))
            elif len(argv) > 2:
                print(tr("teclado: distribución '%s'") % kbdlayout(argv[2]))
            else:
                print(tr("teclado: distribución actual '%s' (disponibles: %s)") % (kbdlayout(), KBD_LAYOUTS))
        except OSError as e:
            if e.errno == 19:
                print(tr("dev: no hay teclado PS/2 que configurar (consola serie o máquina emulada)"))
            else:
                print(tr("dev: %s") % e)
            return 1
        return 0
    print(tr("uso: dev [list|pci|irq|kbd [distribución | fijas si|no | lento si|no]]"))
    return 2
