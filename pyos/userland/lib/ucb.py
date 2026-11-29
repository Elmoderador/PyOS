# /lib/ucb.py — paquetes de actualización PYOSUCB 1 (SPEC_UC §6.2). include("/lib/ucb.py")
#
# Formato: "PYOSUCB 1\n", registros "<nombre> <tamaño>\n<bytes>" y "end\n". Orden fijo:
# registros de claves (keyrec-<seq> y keyrec-<seq>.sig), manifest, manifest.sig, los assets
# en el orden de las líneas component (y sus .partN), changelog. Se lee EN FLUJO: nunca se
# guarda el paquete entero, así que no le afecta el límite de ~4 MiB por fichero de PyFS.
# Los hashes los calcula el kernel (hash_open); la firma la verifica el kernel (manifest_check).
SYS_HASH_OPEN, SYS_MANIFEST_CHECK = 90, 91
UCB_NAME_MAX = 160
UCB_META_MAX = 64 * 1024
UCB_KEYRECS_MAX = 64                   # 2.0.1: registro de claves + firma, como mucho 32 pares


def hash_open(alg="sha256"):
    return _check(syscall(SYS_HASH_OPEN, alg))


def manifest_check(manifest, sig=None, keys=None):
    """(True, manifiesto analizado) o (False, motivo). keys: {key_id: (pubkey, [canales])}."""
    return _check(syscall(SYS_MANIFEST_CHECK, manifest, sig, keys))


class UcbReader:
    def __init__(self, fd):
        self.fd = fd
        self.buf = b""
        self.pos = 0

    def _fill(self, n):
        while len(self.buf) - self.pos < n:
            chunk = read(self.fd, 65536)
            if not chunk:
                raise ValueError(tr("paquete truncado"))
            self.buf = self.buf[self.pos:] + chunk
            self.pos = 0

    def line(self):
        while True:
            i = self.buf.find(b"\n", self.pos)
            if i >= 0:
                out = self.buf[self.pos:i]
                self.pos = i + 1
                return out
            if len(self.buf) - self.pos > UCB_NAME_MAX + 32:
                raise ValueError(tr("cabecera de registro demasiado larga"))
            chunk = read(self.fd, 65536)
            if not chunk:
                raise ValueError(tr("paquete truncado"))
            self.buf = self.buf[self.pos:] + chunk
            self.pos = 0

    def header(self):
        if self.line() != b"PYOSUCB 1":
            raise ValueError(tr("no es un paquete PYOSUCB 1"))

    def record(self):
        """(nombre, tamaño) del siguiente registro, o (None, 0) al llegar a 'end'."""
        h = self.line().decode("ascii", "replace")
        if h == "end":
            return None, 0
        parts = h.split(" ")
        if len(parts) != 2 or not parts[1].isdigit() or not 0 < len(parts[0]) <= UCB_NAME_MAX:
            raise ValueError(tr("cabecera de registro no válida: ") + h[:60])
        return parts[0], int(parts[1])

    def take(self, n):
        """Lee exactamente n bytes (para registros pequeños: claves, manifiesto, firma)."""
        if n > UCB_META_MAX:
            raise ValueError(tr("registro de metadatos demasiado grande"))
        self._fill(n)
        out = self.buf[self.pos:self.pos + n]
        self.pos += n
        return out

    def stream(self, n, sink):
        """Pasa n bytes a sink(chunk) sin guardarlos."""
        while n > 0:
            if self.pos >= len(self.buf):
                self.buf = read(self.fd, min(65536, max(n, 1)))
                self.pos = 0
                if not self.buf:
                    raise ValueError(tr("paquete truncado"))
            c = self.buf[self.pos:self.pos + n]
            self.pos += len(c)
            n -= len(c)
            sink(c)

    def end(self):
        if self.pos < len(self.buf) or read(self.fd, 1):
            raise ValueError(tr("hay datos después de 'end'"))


def ucb_scan(fd, keys=None, on_asset=None):
    """Lee y comprueba un paquete entero. Devuelve un dict con "manifest", "keyrecs",
    "signature" (None si no se dieron claves, o (ok, motivo)) y "checks" [(asset, ok, motivo)].
    Lanza ValueError si el paquete está mal formado o el manifiesto no es válido."""
    r = UcbReader(fd)
    r.header()
    keyrecs = []
    name, size = r.record()
    while name is not None and name.startswith("keyrec-"):
        if len(keyrecs) >= UCB_KEYRECS_MAX:
            raise ValueError(tr("demasiados registros de claves"))
        keyrecs.append((name, r.take(size)))
        name, size = r.record()
    if name != "manifest":
        raise ValueError(tr("se esperaba el manifiesto y llegó '%s'") % name)
    manifest = r.take(size)
    name, size = r.record()
    if name != "manifest.sig":
        raise ValueError(tr("falta manifest.sig"))
    sig = r.take(size)
    ok, m = manifest_check(manifest)
    if not ok:
        raise ValueError(tr("manifiesto no válido: ") + m)
    signature = manifest_check(manifest, sig, keys) if keys is not None else None
    checks = []
    for comp in m["order"]:
        c = m["components"][comp]
        names = [c["asset"]] if c["parts"] == 1 else \
            ["%s.part%d" % (c["asset"], i) for i in range(1, c["parts"] + 1)]
        h = hash_open("sha256")
        total = [0]

        def sink(chunk):
            write(h, chunk)
            total[0] += len(chunk)
            if on_asset is not None:
                on_asset(comp, chunk)

        for want in names:
            name, size = r.record()
            if name != want:
                close(h)
                raise ValueError(tr("se esperaba '%s' y llegó '%s'") % (want, name))
            if total[0] + size > c["size"]:            # 2.0.1: no se lee de más
                close(h)
                raise ValueError(tr("%s: más datos de los que dice el manifiesto") % want)
            r.stream(size, sink)
        digest = read(h, 64).decode()
        close(h)
        if total[0] != c["size"]:
            checks.append((comp, False, tr("tamaño %d, el manifiesto dice %d") % (total[0], c["size"])))
        elif digest != c["sha256"]:
            checks.append((comp, False, tr("SHA-256 distinto")))
        else:
            checks.append((comp, True, tr("%d bytes") % total[0]))
    name, size = r.record()
    if name != "changelog":
        raise ValueError(tr("falta el changelog"))
    h = hash_open("sha256")
    text = r.take(size)
    write(h, text)
    ok_ch = read(h, 64).decode() == m["changelog"]["sha256"]
    close(h)
    checks.append(("changelog", ok_ch, tr("SHA-256 %s") % ("correcto" if ok_ch else "distinto")))
    if r.record()[0] is not None:
        raise ValueError(tr("registro de más antes de 'end'"))
    r.end()
    return {"manifest": m, "keyrecs": [n for n, _ in keyrecs], "signature": signature,
            "checks": checks, "changelog": text}
