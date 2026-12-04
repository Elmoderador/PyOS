# chmod PERMISOS FICHERO... — permisos de ficheros tuyos (3.0), en octal: 640, 750, 1777...
#   dueño / grupo / los demás; 1000 = bit pegajoso. Solo el dueño (o con fs.admin, vía elevar).
include("/lib/auth.py")


def main(argv):
    if len(argv) < 3:
        print(tr("uso: chmod PERMISOS FICHERO...   (en octal, p. ej. 640)"))
        return 2
    text = argv[1]
    if not text or any(c not in "01234567" for c in text) or len(text) > 4:
        print(tr("chmod: permisos no válidos: %s (en octal, p. ej. 640)") % text)
        return 2
    perm = int(text, 8)
    rc = 0
    for path in argv[2:]:
        try:
            chmod(path, perm)
        except OSError as e:
            print("chmod: %s: %s" % (path, e))
            rc = 1
    return rc
