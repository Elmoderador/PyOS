"""Cifrado del volumen de datos (PyOS 3.0, «Disco + clave de recuperación»).

Qué protege: quien se lleve el disco (o copie disk.img) sin una contraseña de una cuenta ni la
clave de recuperación no lee los datos. Qué NO protege (como cualquier cifrado de disco sin
TPM): a alguien que pueda cambiar el disco a escondidas y que vuelvas a usarlo; volver a poner
una versión antigua de un bloque no se detecta (no hay autenticación por bloque), y una copia
antigua de la cabecera sigue abriéndose con la contraseña que tenía entonces.

Cifra cada bloque de 4 KiB entero (un cambio de un byte cambia todo el bloque cifrado), con el
número de bloque como «tweak». Es una red de Feistel desequilibrada de 4 vueltas (Luby-Rackoff,
con mitades de 64 y 4032 bytes):

    R ^= SHAKE256(k1 | n | L)[:4032]      L ^= BLAKE2b-512(clave=k2, n | R)
    R ^= SHAKE256(k3 | n | L)[:4032]      L ^= BLAKE2b-512(clave=k4, n | R)

Por qué así y no AES-XTS o Adiantum: en Python puro, dentro de Python.efi, ChaCha20 va a
~11 KB/s en QEMU sin KVM y AES iría peor; SHAKE256 y BLAKE2b están en C (hashlib) y esto va a
~2 MB/s ahí (~66 MB/s en un PC). Las piezas son estándar (SHA-3/SHAKE, BLAKE2, Feistel de 4
vueltas, PBKDF2), pero la combinación es de PyOS y no la ha revisado nadie de fuera: está
dicho en docs/SEGURIDAD_3.0.md. Igual que todo cifrado de disco del mismo tamaño, el mismo
contenido en el mismo bloque da el mismo cifrado (se ve si un bloque volvió a un valor anterior).

Claves: una clave de volumen de 256 bits, envuelta en la cabecera una vez por cuenta
(PBKDF2-HMAC-SHA256 de su contraseña) y otra por la clave de recuperación. La cabecera va en la
ESP (state/crypt.0 y crypt.1, dos copias con secuencia, suma y una MAC con la clave del volumen;
de tamaño fijo y reescritas en su sitio).

Cifrar un volumen que ya tiene datos se hace por tandas (Converter): copia de la tanda (cifrada
con la clave del volumen, otros tweaks) en state/crypt.batch, escribir la tanda cifrada, avanzar
la marca en la cabecera. Un corte en
medio se termina al arrancar (resume). Los bloques por debajo de la marca están cifrados; los
de encima, todavía en claro.
"""
import hashlib
import hmac
import os

BLOCK = 4096
LEFT = 64
CIPHER = "wb4-shake256-blake2b"
MAGIC = "PYOSCRYPT 1"
HEADER_FILES = ("state/crypt.0", "state/crypt.1")
BATCH_FILE = "state/crypt.batch"
BATCH_MAGIC = b"PYOSCRYPTBATCH1\n"
BATCH_BLOCKS = 32                       # 128 KiB por tanda
HEADER_SIZE = 16384                     # tamaño fijo: se reescribe en su sitio (ver _esp_put)
PBKDF2_MIN = 600000                     # 3.0: mínimo para las entradas NUEVAS de la cabecera
RECOVERY_ITERS = 1000                   # la clave de recuperación ya tiene 125 bits de azar
RECOVERY_LEN = 25
STATES = ("convirtiendo", "cifrado")
MAX_SLOTS = 64
RECOVERY = "recuperacion"
B32 = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sin I, O, 0, 1: no se confunden al copiarla


class CryptError(Exception):
    pass


def _xor(a, b):
    n = len(a)
    return (int.from_bytes(a, "little") ^ int.from_bytes(b[:n], "little")).to_bytes(n, "little")


class WideBlock(object):
    """Cifrado de un bloque de 4 KiB con el número de bloque como tweak."""

    def __init__(self, key):
        if len(key) != 32:
            raise CryptError("la clave del volumen tiene 32 bytes")
        sub = [hashlib.blake2b(key, digest_size=32, person=b"pyos-vol-k%d" % i).digest()
               for i in range(4)]
        self.k1, self.k2, self.k3, self.k4 = sub

    @staticmethod
    def _tweak(n):
        return n.to_bytes(8, "little")

    def _f(self, k, t, left):
        return hashlib.shake_256(k + t + left).digest(BLOCK - LEFT)

    def _g(self, k, t, right):
        return hashlib.blake2b(t + right, key=k, digest_size=LEFT).digest()

    def encrypt(self, n, data):
        if len(data) != BLOCK:
            raise CryptError("bloque de %d bytes" % len(data))
        t = self._tweak(n)
        left, right = bytes(data[:LEFT]), bytes(data[LEFT:])
        right = _xor(right, self._f(self.k1, t, left))
        left = _xor(left, self._g(self.k2, t, right))
        right = _xor(right, self._f(self.k3, t, left))
        left = _xor(left, self._g(self.k4, t, right))
        return left + right

    def decrypt(self, n, data):
        if len(data) != BLOCK:
            raise CryptError("bloque de %d bytes" % len(data))
        t = self._tweak(n)
        left, right = bytes(data[:LEFT]), bytes(data[LEFT:])
        left = _xor(left, self._g(self.k4, t, right))
        right = _xor(right, self._f(self.k3, t, left))
        left = _xor(left, self._g(self.k2, t, right))
        right = _xor(right, self._f(self.k1, t, left))
        return left + right


# Vector de prueba: el kernel lo comprueba antes de abrir el volumen (si una versión de Python
# calculara distinto, se nota ahí y no corrompiendo datos).
_KAT_KEY = bytes(range(32))
_KAT_SHA = "a56d633cd148718f6eb4c4d4550033f39656c0ae863780b67d3aca422ec8303e"


def self_test():
    wb = WideBlock(_KAT_KEY)
    pt = bytes(i & 0xFF for i in range(BLOCK))
    ct = wb.encrypt(7, pt)
    if wb.decrypt(7, ct) != pt or wb.encrypt(8, pt) == ct or hashlib.sha256(ct).hexdigest() != _KAT_SHA:
        raise CryptError("el cifrado del volumen no pasa su prueba")
    return True


# ------------------------------------------------------------------ claves
def derive(secret, salt, iters):
    """KEK de 32 bytes: PBKDF2-HMAC-SHA256 (lo mismo que calcula la syscall crypto "pbkdf2" por
    pasos, así authd la calcula sin parar el kernel y se la pasa)."""
    return hashlib.pbkdf2_hmac("sha256", secret, salt, iters, 32)


def _kek_parts(kek):
    return (hashlib.blake2b(kek, digest_size=32, person=b"pyos-vol-wrap").digest(),
            hashlib.blake2b(kek, digest_size=32, person=b"pyos-vol-check").digest())


def wrap_kek(vk, kek):
    wk, ck = _kek_parts(kek)
    return _xor(vk, wk), hashlib.blake2b(vk, key=ck, digest_size=16).digest()


def unwrap_kek(slot, kek):
    wk, ck = _kek_parts(kek)
    vk = _xor(slot["wrapped"], wk)
    if hashlib.blake2b(vk, key=ck, digest_size=16).digest() != slot["check"]:
        return None
    return vk


def make_slot(who, vk, kek, salt, iters):
    wrapped, check = wrap_kek(vk, kek)
    return {"who": who, "iters": iters, "salt": salt, "wrapped": wrapped, "check": check}


def unwrap(slot, secret):
    return unwrap_kek(slot, derive(secret, slot["salt"], slot["iters"]))


def recovery_format(raw):
    """16 bytes -> 'ABCDE-FGHJK-LMNPQ-RSTUV-WXYZ2' (25 símbolos, 125 bits, en grupos de 5)."""
    v = int.from_bytes(raw, "big")
    out = []
    for _ in range(RECOVERY_LEN):
        out.append(B32[v & 31])
        v >>= 5
    s = "".join(out)
    return "-".join(s[i:i + 5] for i in range(0, RECOVERY_LEN, 5))


def recovery_normalize(text):
    """Lo que escribe la persona, sin guiones ni espacios y en mayúsculas; None si no tiene la
    forma de una clave de recuperación."""
    t = "".join(c for c in text.upper() if c.isalnum())
    return t if len(t) == RECOVERY_LEN and all(c in B32 for c in t) else None


def recovery_secret(normalized):
    return ("pyos-recuperacion:" + normalized).encode("ascii")


# ------------------------------------------------------------------ cabecera
def mac_key(vk):
    """Clave de la MAC de la cabecera: HMAC-SHA256(clave del volumen, etiqueta)."""
    return hmac.new(vk, b"pyos-vol-cabecera-v1", hashlib.sha256).digest()


def _body(h):
    lines = [MAGIC, "seq: %d" % h["seq"], "cipher: %s" % h["cipher"], "state: %s" % h["state"],
             "mark: %d" % h["mark"], "nblocks: %d" % h["nblocks"], "uuid: %s" % h["uuid"].hex()]
    for s in h["slots"]:
        lines.append("slot: %s %d %s %s %s" % (s["who"], s["iters"], s["salt"].hex(),
                                              s["wrapped"].hex(), s["check"].hex()))
    return "\n".join(lines) + "\n"


def header_text(h, mackey=None):
    """mackey: con ella, la cabecera lleva `mac:` (HMAC-SHA256 de todo lo demás). Sin la clave
    del volumen no se puede calcular: quien cambie la marca, el estado o las entradas a mano lo
    delata al abrir. La suma `sum:` solo detecta escrituras a medias."""
    body = _body(h)
    if mackey is not None:
        body += "mac: %s\n" % hmac.new(mackey, body.encode("ascii"), hashlib.sha256).hexdigest()
    return (body + "sum: " + hashlib.sha256(body.encode("ascii")).hexdigest() + "\nend\n").encode()


def mac_ok(h, mackey):
    if not h.get("mac"):
        return False
    want = hmac.new(mackey, _body(h).encode("ascii"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, h["mac"])


def header_parse(data):
    if not data or len(data) > 32768:
        return None
    data = data.rstrip(b"\0")
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        return None
    if not text.endswith("\nend\n"):
        return None
    body, sep, tail = text[:-4].rpartition("sum: ")
    if not sep or tail.strip() != hashlib.sha256(body.encode("ascii")).hexdigest():
        return None
    lines = body.splitlines()
    if not lines or lines[0] != MAGIC:
        return None
    h = {"slots": []}
    try:
        for line in lines[1:]:
            k, _, v = line.partition(": ")
            if k == "slot":
                who, iters, salt, wrapped, check = v.split()
                h["slots"].append({"who": who, "iters": int(iters), "salt": bytes.fromhex(salt),
                                   "wrapped": bytes.fromhex(wrapped), "check": bytes.fromhex(check)})
            elif k in ("seq", "mark", "nblocks"):
                h[k] = int(v)
            elif k == "uuid":
                h[k] = bytes.fromhex(v)
            else:
                h[k] = v
        if h["state"] not in STATES or h["cipher"] != CIPHER or len(h["slots"]) > MAX_SLOTS:
            return None
        if not 0 <= h["mark"] <= h["nblocks"]:
            return None
        for k in ("seq", "uuid"):
            h[k]
    except (KeyError, ValueError):
        return None
    return h


def _esp_put(esp, rel, data, size):
    """Escribe un fichero de la ESP de tamaño fijo EN SU SITIO si ya existe con ese tamaño: así la
    FAT reutiliza los mismos clústeres y no quedan copias viejas (entradas de contraseñas
    anteriores) en clústeres liberados. Si no, como siempre (crearlo)."""
    data = bytes(data)
    if len(data) > size:
        raise CryptError("%s no cabe en %d bytes" % (rel, size))
    data += b"\0" * (size - len(data))
    path = esp.path(rel) if hasattr(esp, "path") else None
    if path is not None:
        try:
            if os.path.getsize(path) == size:
                with open(path, "r+b") as f:
                    f.write(data)
                    f.flush()
                return
        except OSError:
            pass
    esp.write(rel, data)


def load_header(esp):
    """(cabecera válida de mayor secuencia, cuál de las dos copias) o (None, None)."""
    best, which = None, None
    for i, name in enumerate(HEADER_FILES):
        h = header_parse(esp.read(name))
        if h is not None and (best is None or h["seq"] > best["seq"]):
            best, which = h, i
    return best, which


def save_header(esp, h, which, mackey, both=False):
    """Escribe la copia que NO es la vigente (un corte deja la otra entera). both=True (cambió una
    contraseña, una cuenta o la clave de recuperación): después reescribe también la otra, para
    que ninguna copia conserve entradas viejas."""
    h["seq"] += 1
    target = 1 - which if which is not None else 0
    _esp_put(esp, HEADER_FILES[target], header_text(h, mackey), HEADER_SIZE)
    if both:
        h["seq"] += 1
        _esp_put(esp, HEADER_FILES[1 - target], header_text(h, mackey), HEADER_SIZE)
        target = 1 - target
    return target


# ------------------------------------------------------------------ disco
class CryptDisk(object):
    """El volumen de datos visto por la caché de bloques: descifra al leer y cifra al escribir
    los bloques por debajo de la marca; los de encima pasan tal cual (aún no convertidos, o
    volumen sin cifrar). Las direcciones son sectores relativos al principio del volumen."""

    def __init__(self, disk, base_lba, nblocks):
        self.disk = disk
        self.base = base_lba
        self.nblocks = nblocks
        self.spb = BLOCK // 512
        self.sectors = nblocks * self.spb
        self.wb = None
        self.mark = 0                    # bloques [0, mark) cifrados
        self.blocks_crypted = 0

    def enable(self, vk, mark):
        self.wb = WideBlock(vk)
        self.mark = mark

    def _blocks(self, lba, count):
        if lba % self.spb or count % self.spb:
            raise CryptError("acceso al volumen cifrado no alineado a bloques")
        return lba // self.spb, count // self.spb

    def read(self, lba, count):
        raw = self.disk.read(self.base + lba, count)
        if self.wb is None:
            return raw
        first, n = self._blocks(lba, count)
        if first >= self.mark:
            return raw
        out = bytearray()
        for i in range(n):
            chunk = bytes(raw[i * BLOCK:(i + 1) * BLOCK])
            if first + i < self.mark:
                chunk = self.wb.decrypt(first + i, chunk)
                self.blocks_crypted += 1
            out += chunk
        return bytes(out)

    def write(self, lba, data):
        if self.wb is not None:
            first, n = self._blocks(lba, len(data) // 512)
            if first < self.mark:
                out = bytearray()
                for i in range(n):
                    chunk = bytes(data[i * BLOCK:(i + 1) * BLOCK])
                    if first + i < self.mark:
                        chunk = self.wb.encrypt(first + i, chunk)
                        self.blocks_crypted += 1
                    out += chunk
                data = bytes(out)
        return self.disk.write(self.base + lba, data)

    def flush(self):
        return self.disk.flush()


# ------------------------------------------------------------------ conversión
JOURNAL_TWEAK = 1 << 62                 # la copia de la tanda: cifrada, con otros tweaks que el disco


def _batch_text(start, blocks, wb):
    """La copia de una tanda para terminarla tras un corte. Va CIFRADA con la clave del volumen
    (tweak JOURNAL_TWEAK + n): la ESP no está cifrada y no debe quedar nada en claro en ella."""
    body = b"".join(wb.encrypt(JOURNAL_TWEAK + start + i, b) for i, b in enumerate(blocks))
    head = BATCH_MAGIC + b"%d %d %s\n" % (start, len(blocks), hashlib.sha256(body).hexdigest().encode())
    return head + body


BATCH_SIZE = BATCH_BLOCKS * BLOCK + 128


def _batch_parse(data, wb):
    if not data or not data.startswith(BATCH_MAGIC):
        return None
    try:
        head, body = data[len(BATCH_MAGIC):].split(b"\n", 1)
        start, n, digest = head.split()
        start, n = int(start), int(n)
    except ValueError:
        return None
    body = body[:n * BLOCK]
    if len(body) != n * BLOCK or hashlib.sha256(body).hexdigest().encode() != digest:
        return None
    return start, [wb.decrypt(JOURNAL_TWEAK + start + i, body[i * BLOCK:(i + 1) * BLOCK])
                   for i in range(n)]


class Converter(object):
    """Cifra en su sitio, por tandas, un volumen que estaba en claro."""

    def __init__(self, esp, cdisk, header, which, mackey, log=None):
        self.esp, self.cd, self.h, self.which = esp, cdisk, header, which
        self.mackey = mackey
        self.log = log or (lambda msg: None)

    @property
    def done(self):
        return self.h["state"] == "cifrado"

    def resume(self):
        """Al abrir el volumen: si un corte dejó una tanda a medias, se termina con la copia en
        claro guardada (que es lo que había antes de empezar a cifrarla)."""
        if self.done:
            return False
        b = _batch_parse(self.esp.read(BATCH_FILE), self.cd.wb)
        if b is None or b[0] != self.h["mark"]:
            return False
        start, blocks = b
        self._commit(start, blocks)
        self.log("cifrado: terminada la tanda %d-%d que un corte dejó a medias"
                 % (start, start + len(blocks) - 1))
        return True

    def _commit(self, start, blocks):
        cd = self.cd
        out = b"".join(cd.wb.encrypt(start + i, b) for i, b in enumerate(blocks))
        cd.disk.write(cd.base + start * cd.spb, out)
        cd.flush()
        self.h["mark"] = start + len(blocks)
        cd.mark = self.h["mark"]
        if self.h["mark"] >= self.h["nblocks"]:
            self.h["state"] = "cifrado"
        self.which = save_header(self.esp, self.h, self.which, self.mackey, both=self.done)
        if self.done:
            self.drop_journal()

    def drop_journal(self):
        """Al terminar: la copia de la última tanda se pone a ceros en su sitio y se borra."""
        path = self.esp.path(BATCH_FILE) if hasattr(self.esp, "path") else None
        if path is not None:
            try:
                _esp_put(self.esp, BATCH_FILE, b"", BATCH_SIZE)
                os.remove(path)
            except OSError:
                pass
        elif hasattr(self.esp, "files"):            # pruebas
            self.esp.files.pop(BATCH_FILE, None)

    def step(self, nblocks=BATCH_BLOCKS):
        """Una tanda. Devuelve los bloques cifrados (0 si ya estaba todo)."""
        if self.done:
            return 0
        cd = self.cd
        start = self.h["mark"]
        n = min(nblocks, self.h["nblocks"] - start)
        raw = cd.disk.read(cd.base + start * cd.spb, n * cd.spb)
        blocks = [bytes(raw[i * BLOCK:(i + 1) * BLOCK]) for i in range(n)]
        _esp_put(self.esp, BATCH_FILE, _batch_text(start, blocks, cd.wb), BATCH_SIZE)
        self._commit(start, blocks)
        return n
