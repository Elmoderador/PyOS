"""Syscall `crypto` (2.0, UC en línea, D3): primitivas de TLS 1.3 en trozos acotados.

Lo pesado (X25519, ECDSA, ChaCha20-Poly1305) son generadores: cada turno del proceso avanza
STEP_BUDGET_S y, si no ha terminado, lanza Yield (como la compilación por pasos), así un
handshake nunca deja el planificador parado (UC-12). Una señal cancela (EINTR); la muerte del
proceso libera el trabajo. Lo barato (hash, HMAC, RSA con e pequeño) se hace de una vez.

El kernel no guarda claves: el proceso le pasa su clave efímera X25519 y sus claves de sesión
en cada llamada. Nada de esto decide qué se instala: eso lo deciden las firmas (SPEC_UC §5).
"""
import hashlib
import hmac

from ..errors import KError, EINTR, EINVAL
from ..proc.process import Yield
from . import chacha, ecdsa, rsa, x25519

STEP_BUDGET_S = 0.010
RECORD_MAX = 16 * 1024 + 256          # un registro TLS 1.3 (cifrado) como mucho
HASHES = ("sha256", "sha384", "sha512")
PBKDF2_MIN, PBKDF2_MAX = 1000, 1000000
PBKDF2_CHUNK = 200                    # iteraciones por paso


def pbkdf2_steps(pw, salt, iterations, out):
    """PBKDF2-HMAC-SHA256 de 32 bytes (un bloque), por pasos (3.0: contraseñas de las cuentas).
    Da lo mismo que hashlib.pbkdf2_hmac("sha256", pw, salt, iterations, 32)."""
    mac = hmac.new(pw, None, hashlib.sha256)

    def prf(data):
        m = mac.copy()
        m.update(data)
        return m.digest()
    u = prf(salt + b"\x00\x00\x00\x01")
    acc = int.from_bytes(u, "big")
    done = 1
    while done < iterations:
        n = min(PBKDF2_CHUNK, iterations - done)
        for _ in range(n):
            u = prf(u)
            acc ^= int.from_bytes(u, "big")
        done += n
        yield
    out.append(acc.to_bytes(32, "big"))


def _b(v, maxlen, name):
    if isinstance(v, bytearray):
        v = bytes(v)
    if type(v) is not bytes or len(v) > maxlen:
        raise KError(EINVAL, "%s no válido" % name)
    return v


def _i(v, maxbits, name):
    if type(v) is not int or v < 0 or v.bit_length() > maxbits:
        raise KError(EINVAL, "%s no válido" % name)
    return v


class CryptoJobs(object):
    def __init__(self, clock):
        self.clock = clock
        self.jobs = {}                      # pid -> (clave, generador, resultado)
        self.max_step_s = 0.0
        self.done = 0

    def release(self, pid):
        job = self.jobs.pop(pid, None)
        if job is not None:
            job[1].close()

    def _run(self, p, key, make):
        job = self.jobs.get(p.pid)
        if job is None or job[0] != key:
            self.release(p.pid)
            out = []
            job = (key, make(out), out)
            self.jobs[p.pid] = job
        if p.pending_signals:
            self.release(p.pid)
            raise KError(EINTR)
        t_end = self.clock() + STEP_BUDGET_S
        gen = job[1]
        while True:
            t0 = self.clock()
            try:
                next(gen)
            except StopIteration:
                self.jobs.pop(p.pid, None)
                self.done += 1
                return job[2][0]
            except BaseException:
                self.jobs.pop(p.pid, None)
                raise
            t1 = self.clock()
            if t1 - t0 > self.max_step_s:
                self.max_step_s = t1 - t0
            if t1 >= t_end:
                raise Yield()

    def call(self, p, op, args):
        if type(args) not in (list, tuple):
            raise KError(EINVAL)
        a = list(args)
        if op == "x25519":
            k, u = _b(a[0], 32, "clave"), _b(a[1], 32, "punto")
            return self._run(p, ("x25519", k, u), lambda out: x25519.x25519_steps(k, u, out))
        if op == "ecdsa_verify":
            curve = a[0] if a[0] in ecdsa.CURVES else None
            if curve is None:
                raise KError(EINVAL, "curva no admitida")
            pub, dig = _b(a[1], 97, "clave"), _b(a[2], 64, "hash")
            r, s = _i(a[3], 384, "r"), _i(a[4], 384, "s")
            return self._run(p, ("ecdsa", curve, pub, dig, r, s),
                             lambda out: ecdsa.verify_steps(curve, pub, dig, r, s, out))
        if op in ("aead_seal", "aead_open"):
            key, nonce = _b(a[0], 32, "clave"), _b(a[1], 12, "nonce")
            aad, data = _b(a[2], 64, "aad"), _b(a[3], RECORD_MAX, "datos")
            fn = chacha.seal_steps if op == "aead_seal" else chacha.open_steps
            return self._run(p, (op, key, nonce, aad, len(data), hash(data)),
                             lambda out: fn(key, nonce, aad, data, out))
        if op == "rsa_verify":
            n, e = _i(a[0], rsa.MAX_BITS, "n"), _i(a[1], 32, "e")
            sig, dig = _b(a[2], 512, "firma"), _b(a[3], 64, "hash")
            alg, pad = a[4], a[5]
            if alg not in HASHES or pad not in ("pkcs1", "pss"):
                raise KError(EINVAL, "algoritmo no admitido")
            return (rsa.verify_pkcs1 if pad == "pkcs1" else rsa.verify_pss)(n, e, sig, dig, alg)
        if op == "pbkdf2":
            pw, salt = _b(a[0], 1024, "contraseña"), _b(a[1], 64, "sal")
            it = a[2]
            if type(it) is not int or not PBKDF2_MIN <= it <= PBKDF2_MAX:
                raise KError(EINVAL, "iteraciones fuera de rango")
            return self._run(p, ("pbkdf2", hash(pw), salt, it),
                             lambda out: pbkdf2_steps(pw, salt, it, out))
        if op == "hash":
            if a[0] not in HASHES:
                raise KError(EINVAL)
            return hashlib.new(a[0], _b(a[1], 1 << 20, "datos")).digest()
        if op == "hmac":
            if a[0] not in HASHES:
                raise KError(EINVAL)
            return hmac.new(_b(a[1], 128, "clave"), _b(a[2], 1 << 20, "datos"), a[0]).digest()
        raise KError(EINVAL, "operación desconocida")
