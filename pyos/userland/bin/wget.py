# /bin/wget URL [-O fichero] [-q] — descarga por HTTP o HTTPS.
# 3.0: escribe según llega (ficheros grandes: hasta 64 MiB), muestra el progreso cada 256 KiB
# (salvo -q) y acepta https:// (TLS 1.3 con las raíces del sistema, /lib/https.py).
# Si la descarga falla a medias, no deja el fichero a medio escribir con el nombre final.
LIMIT = 64 * 1024 * 1024
STEP = 256 * 1024


def main(argv):
    args = argv[1:]
    out = None
    quiet = "-q" in args
    args = [a for a in args if a != "-q"]
    if "-O" in args:
        i = args.index("-O")
        if i + 1 >= len(args):
            print(tr("uso: wget URL [-O fichero] [-q]"))
            return 2
        out = args[i + 1]
        del args[i:i + 2]
    if len(args) != 1:
        print(tr("uso: wget URL [-O fichero] [-q]"))
        return 2
    url = args[0]
    if out is None:
        name = url.split("?", 1)[0].rstrip("/").split("/")[-1]
        out = name if name and "." in name and ":" not in name else "index.html"
    t0 = uptime_ms()
    shown = [0]

    def progress(n):
        if not quiet and out != "-" and n - shown[0] >= STEP:
            shown[0] = n
            write(STDERR, "\r" + tr("%d KiB") % (n // 1024))

    tmp = out + ".parte" if out != "-" else None
    fd = STDOUT if out == "-" else open(tmp, O_WRONLY | O_CREAT | O_TRUNC)

    def sink(chunk):
        i = 0
        while i < len(chunk):
            i += write(fd, chunk[i:])

    try:
        if url.startswith("https://"):
            include("/lib/https.py")
            n = [0]

            def sink_tls(chunk):
                sink(chunk)
                n[0] += len(chunk)
                progress(n[0])
            status, hdrs, total = _request(url, {}, sink_tls, LIMIT)
        else:
            include("/lib/http.py")
            status, hdrs, total, url = http_stream(url, sink, LIMIT, progress)
    except Exception as e:                 # OSError, HTTPError, TLSError...
        if tmp is not None:
            close(fd)
            try:
                unlink(tmp)
            except OSError:
                pass
        if shown[0]:
            write(STDERR, "\n")
        print(tr("wget: %s") % e)
        return 1
    if tmp is None:
        return 0 if status == 200 else 1
    close(fd)
    if exists(out):
        unlink(out)
    rename(tmp, out)
    if shown[0]:
        write(STDERR, "\n")
    dt = max(1, uptime_ms() - t0)
    if not quiet:
        print(tr("HTTP %d — %d bytes en %.1f s (%.1f KiB/s) -> %s")
              % (status, total, dt / 1000.0, total / 1.024 / dt, out))
    return 0 if status == 200 else 1
