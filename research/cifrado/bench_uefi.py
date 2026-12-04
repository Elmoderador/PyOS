"""Medidas dentro de Python.efi (CPython 3.6.8, edk2-libc) en QEMU+OVMF. Imprime líneas
"R clave valor" que recoge research/cifrado/run_qemu.py. También vale en el anfitrión.
Coste por bloque de 4 KiB de cada opción, entropía de la fluctuación del TSC y del temporizador
PM, y coste de PBKDF2."""
import hashlib
import sys
import time

sys.path.insert(0, ".")
try:
    import chacha          # noqa: F401  (en Python.efi, copiados junto a este fichero)
except ImportError:        # en el anfitrión: los del repositorio
    import os
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../pyos/kernel/crypto"))
import aes_puro            # noqa: E402
import ascon_ref_v12 as ascon  # noqa: E402
import chacha              # noqa: E402
import volcrypt            # noqa: E402

try:
    import edk2
except ImportError:
    edk2 = None

BLK = bytes(range(256)) * 16
KEY32, KEY64, KEY16 = bytes(range(32)), bytes(range(64)), bytes(range(16))
NONCE12, NONCE16 = bytes(12), bytes(16)


def R(k, v):
    print("R %s %s" % (k, v))


def per_call(fn, min_s=4.0):
    t0 = time.time()
    while time.time() == t0:
        pass
    t0 = time.time()
    n = 0
    while time.time() - t0 < min_s:
        fn()
        n += 1
    return (time.time() - t0) / n


print("PY", sys.version.split()[0])
R("python", sys.version.split()[0])
R("hashlib_scrypt", hasattr(hashlib, "scrypt"))
R("hashlib_algos", ",".join(sorted(hashlib.algorithms_available)))

wb = volcrypt.WideBlock(KEY32)
xts = aes_puro.XTS(KEY64)
gcm = aes_puro.GCM(KEY32)
cases = [
    ("actual_wb4", lambda: wb.encrypt(7, BLK)),
    ("xts_aes256", lambda: xts.encrypt(7, BLK)),
    ("gcm_aes256", lambda: gcm.seal(NONCE12, BLK)),
    ("chacha20poly1305", lambda: chacha.seal(KEY32, NONCE12, b"", BLK)),
    ("ascon128a_v12", lambda: ascon.ascon_encrypt(KEY16, NONCE16, b"", BLK, "Ascon-128a")),
]
for name, fn in cases:
    s = per_call(fn, 4.0 if name == "actual_wb4" else 8.0)
    R("ms_por_4KiB_" + name, "%.2f" % (s * 1000))
    R("kBps_" + name, "%.1f" % (4.0 / s))

for it in (100000, 600000):
    t0 = time.time()
    hashlib.pbkdf2_hmac("sha256", b"clave1", bytes(16), it, 32)
    R("pbkdf2_s_%d" % it, "%.2f" % (time.time() - t0))


# ---------------------------------------------------------------- entropía de fluctuación
def mcv_min_entropy(samples):
    """SP 800-90B §6.3.1 (valor más común), con el límite superior del 99 %."""
    import math
    n = len(samples)
    counts = {}
    for s in samples:
        counts[s] = counts.get(s, 0) + 1
    p = max(counts.values()) / float(n)
    pu = min(1.0, p + 2.576 * math.sqrt(p * (1 - p) / (n - 1)))
    return -math.log(pu, 2), len(counts)


def collect(read, n=20000):
    prev = read()
    out = []
    acc = 0
    for i in range(n):
        acc = (acc * 31 + i) & 0xFFFF            # un poco de trabajo entre lecturas
        cur = read()
        out.append((cur - prev) & 0xFF)          # 8 bits bajos de la diferencia
        prev = cur
    return out


if edk2 is not None:
    def tsc():
        lo, hi = edk2.rdmsr(0x10)
        return (hi << 32) | lo
    pm_port = None
    try:
        sys.path.insert(0, ".")
    except Exception:
        pass
    sources = [("tsc", tsc)]
else:
    sources = [("perf_counter_ns", time.perf_counter_ns if hasattr(time, "perf_counter_ns")
                else (lambda: int(time.perf_counter() * 1e9)))]
for name, read in sources:
    try:
        s = collect(read)
        h, distinct = mcv_min_entropy(s)
        R("entropia_mcv_bits_por_muestra_" + name, "%.3f" % h)
        R("valores_distintos_" + name, distinct)
    except Exception as e:
        R("entropia_error_" + name, repr(e))
print("FIN")
