"""Transacciones de actualización del kernel (SPEC_UC §4, §5, §7.1, §8.4 y §9).

El kernel es el MECANISMO: verifica él mismo cada manifiesto y registro de claves, escribe solo
el conjunto que no está en uso y solo dentro de una transacción abierta con un manifiesto
verificado (UC-10, UC-11), relee lo escrito (UC-18) y lleva los estados de los conjuntos. La
política (qué instalar y cuándo) es de `ucd`/`uc-lite`; confirmar un arranque, de `init` (D17).

Estados de la transacción: NINGUNA -> ABIERTA -> COMPLETA -> ACTIVADA (SPEC_UC §4.1).
"""
import hashlib

from ..crypto.manifest import ManifestError, parse_manifest, verify_manifest, version_tuple
from ..errors import KError, EBUSY, EINVAL, EIO, ENODEV, EPERM
from . import bootfmt, trust

CHUNK_MAX = 64 * 1024                 # UC-17
FINISH_STEP = 256 * 1024              # bytes releídos por llamada a update_finish (UC-12)
ORPHAN_S = 600.0                      # UC-15: 10 min sin llamadas
WATCHDOG_S = 600.0                    # UC-47
BOOTLOADER_MAX = 4 * 1024 * 1024
NONE, OPEN, COMPLETE, ACTIVATED = "ninguna", "abierta", "completa", "activada"


class _Comp(object):
    def __init__(self, name, spec, dest_lba=None):
        self.name, self.spec, self.dest_lba = name, spec, dest_lba
        self.size = spec["size"]
        self.written = 0
        self.tail = b""                 # bytes que aún no completan un sector
        self.buf = bytearray() if dest_lba is None else None    # bootloader: en memoria
        self.done = False
        self.checked = 0
        self.check_hash = None
        self.leaves = None


class Transaction(object):
    def __init__(self, owner, mbytes, sig, m, target, now):
        self.owner, self.mbytes, self.sig, self.m = owner, mbytes, sig, m
        self.target, self.last = target, now
        self.state = OPEN
        self.comps = {}
        self.warnings = []


class UpdateManager(object):
    def __init__(self, kernel, disk, boot, anchors_mod, clock, wall):
        self.k = kernel
        self.disk = disk
        self.boot = boot or {}
        self.clock, self.wall = clock, wall
        self.root, self.recovery = trust.anchors_from_module(anchors_mod)
        self.build = getattr(anchors_mod, "BUILD", "?")
        self.booted = self.boot.get("set")
        self.trial = bool(self.boot.get("trial"))
        self.committed = False
        self.tx = None
        self.watchdog_at = None
        self.esp = getattr(kernel.m, "esp", None)
        self.bl = self.boot.get("bootloader") or {}
        self.reload()

    # ------------------------------------------------------------ estado
    @property
    def available(self):
        return self.booted is not None and self.root is not None

    def reload(self):
        self.rec, _ = bootfmt.read_record(self.disk) if self.booted is not None else (None, [])
        chain, _ = bootfmt.read_keystore(self.disk) if self.booted is not None else ([], None)
        self.chain = list(chain)
        self.keyring, self.keyring_errors = trust.replay(self.chain, self.root, self.recovery)

    def _need(self):
        if not self.available:
            raise KError(ENODEV, "este sistema no arrancó con el formato v2")

    def start_watchdog(self, seconds=WATCHDOG_S):
        if self.trial and not self.committed:
            self.watchdog_at = self.clock() + seconds

    def timer(self):
        """Del temporizador del kernel: watchdog (UC-47) y transacción huérfana (UC-15)."""
        now = self.clock()
        if self.watchdog_at is not None and now >= self.watchdog_at and not self.committed:
            self.watchdog_at = None
            self.k.log("uc: arranque de prueba sin confirmar a tiempo (watchdog); reiniciando", "err")
            self.k.request_halt("reboot")
        if self.tx is not None and now - self.tx.last > ORPHAN_S:
            self.k.log("uc: transacción huérfana (10 min sin llamadas): abortada", "warn")
            self._abort()

    def process_exited(self, p):
        if self.tx is not None and self.tx.owner == p.pid:
            self.k.log("uc: el dueño de la transacción (pid %d) terminó: abortada" % p.pid, "warn")
            self._abort()

    def esp_state(self):
        if self.esp is None:
            return None, None
        from_esp = _read_bl_state(self.esp)
        return from_esp

    def info(self):
        rec = self.rec
        out = {"available": self.available, "build": self.build,
               "booted": bootfmt.SET_NAMES[self.booted] if self.booted is not None else None,
               "trial": self.trial and not self.committed, "committed": self.committed,
               "version": self.boot.get("version"), "channel": self.boot.get("channel"),
               "keyring": self.keyring.describe() if self.root else None,
               "keyring_errors": list(self.keyring_errors),
               "watchdog_s": (None if self.watchdog_at is None
                              else max(0, int(self.watchdog_at - self.clock())))}
        if rec is not None:
            out["active"] = bootfmt.SET_NAMES[rec.active]
            out["sets"] = dict((bootfmt.SET_NAMES[i], rec.sets[i].as_dict()) for i in (0, 1))
            out["rollback"] = dict(rec.rollback)
            out["last_released"] = rec.last_released
        st, _ = self.esp_state()
        if st is not None:
            out["bootloader"] = {"current": st["current"], "trial": st["trial"],
                                 "tries": st["tries"], "booted": self.bl.get("copy")}
        tx = self.tx
        if tx is not None:
            out["transaction"] = {
                "owner": tx.owner, "state": tx.state, "version": tx.m["version"],
                "target": bootfmt.SET_NAMES[tx.target], "warnings": list(tx.warnings),
                "components": dict((c.name, {"size": c.size, "written": c.written, "done": c.done})
                                   for c in tx.comps.values())}
        else:
            out["transaction"] = None
        return out

    # ------------------------------------------------------------ claves
    def keyrec(self, p, rec_bytes, sig_bytes):
        self._need()
        if len(self.chain) >= trust.MAX_CHAIN:
            return [False, "almacén de claves lleno (%d registros)" % trust.MAX_CHAIN]
        kr, errs = trust.replay(self.chain, self.root, self.recovery)
        try:
            rec = kr.apply(rec_bytes, sig_bytes)
        except ManifestError as e:
            return [False, str(e)]
        chain = self.chain + [(rec_bytes, sig_bytes)]
        bootfmt.write_keystore(self.disk, chain)
        self.chain = chain
        self.keyring = kr
        self.k.log("uc: almacén de claves: %s %s (seq %d)" % (rec["action"], rec["key_id"], rec["seq"]))
        return [True, {"seq": rec["seq"], "action": rec["action"], "key_id": rec["key_id"]}]

    # ------------------------------------------------------------ transacción
    def _owner(self, p):
        tx = self.tx
        if tx is None:
            raise KError(EINVAL, "no hay transacción abierta")
        if tx.owner != p.pid:
            raise KError(EBUSY, "la transacción es del pid %d" % tx.owner)
        tx.last = self.clock()
        return tx

    def _check(self, mbytes, sig):
        """Verificación completa de un manifiesto para ESTE sistema. Devuelve (m, avisos)."""
        try:
            m = verify_manifest(mbytes, sig, self.keyring.manifest_keys())
        except ManifestError as e:
            raise _Reject(str(e))
        cur = self.rec.sets[self.booted]
        if m["channel"] != cur.channel:                                         # UC-6
            raise _Reject("el manifiesto es del canal %s y este sistema es %s"
                          % (m["channel"], cur.channel))
        for c in ("kernel", "system"):
            if c not in m["set"]:
                raise _Reject("el conjunto de arranque debe incluir kernel y system (D4)")
        if "bootloader" in m["set"]:
            raise _Reject("el bootloader va fuera del conjunto de arranque (D14)")
        if self.rec.last_released and m["released"] < self.rec.last_released:     # UC-24
            raise _Reject("versión anterior a la instalada (released %s < %s)"
                          % (m["released"], self.rec.last_released))
        for c, spec in m["components"].items():                                 # UC-26
            if spec["rollback"] < self.rec.rollback.get(c, 0):
                raise _Reject("%s: índice anti-retroceso %d menor que el guardado %d"
                              % (c, spec["rollback"], self.rec.rollback[c]))
        try:
            if version_tuple(cur.version) < version_tuple(m["min_from"]):
                raise _Reject("esta versión necesita partir de la %s (instalada: %s)"
                              % (m["min_from"], cur.version))
        except ValueError:
            pass
        if m["boot_abi"] > self.boot.get("boot_abi", bootfmt.BOOT_ABI) \
                and "bootloader" not in m["components"]:
            raise _Reject("necesita boot_abi %d y el bootloader instalado no lo admite"
                          % m["boot_abi"])
        k = m["components"]["kernel"]
        tgt = 1 - self.booted
        if k["size"] > bootfmt.kernel_max(tgt):
            raise _Reject("el kernel (%d bytes) no cabe en su ranura" % k["size"])
        try:
            bootfmt.split_system(m["components"]["system"]["size"])
        except bootfmt.FormatError as e:
            raise _Reject(str(e))
        if m["components"]["system"]["size"] // 512 > self.rec.sys_sectors:
            raise _Reject("el sistema no cabe en su ranura")
        b = m["components"].get("bootloader")
        if b is not None and b["size"] > BOOTLOADER_MAX:
            raise _Reject("bootloader demasiado grande")
        warns = []
        now = self.wall()
        try:
            import time as _t
            if _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(now)) > m["expires"]:   # UC-25
                warns.append("el manifiesto caducó (%s) según el reloj; el reloj no es fiable"
                             % m["expires"])
        except (OverflowError, ValueError, OSError):
            pass
        return m, warns

    def begin(self, p, mbytes, sig):
        self._need()
        if self.tx is not None:
            if self.tx.owner in self.k.procs and self.clock() - self.tx.last <= ORPHAN_S:
                raise KError(EBUSY, "ya hay una transacción (pid %d)" % self.tx.owner)
            self._abort()
        if self.trial and not self.committed:                                   # UC-19
            raise KError(EBUSY, "el arranque actual es de prueba y no está confirmado")
        if type(mbytes) is not bytes or type(sig) is not bytes:
            raise KError(EINVAL)
        self.reload()
        if self.rec.active != self.booted:
            raise KError(EBUSY, "ya hay otro conjunto activado para el próximo arranque")
        mbytes, sig = bytes(mbytes), bytes(sig)                                 # UC-16: copia
        try:
            m, warns = self._check(mbytes, sig)
            self._crypt_ok(m["version"])
        except _Reject as e:
            self.k.log("uc: manifiesto rechazado: %s" % e, "warn")
            return [False, str(e)]
        tgt = 1 - self.booted
        rec = self.rec.copy()                       # el destino deja de ser arrancable YA
        rec.sets[tgt].state = bootfmt.STATE_EMPTY
        rec.sets[tgt].tries = 0
        self.rec = bootfmt.write_record(self.disk, rec)
        self.disk.write(bootfmt.SET_LBAS[tgt], bootfmt.pack_set_header(mbytes, sig))
        self.disk.flush()
        tx = Transaction(p.pid, mbytes, sig, m, tgt, self.clock())
        tx.warnings = warns
        for name in m["order"]:
            spec = m["components"][name]
            if name == "kernel":
                c = _Comp(name, spec, bootfmt.kernel_lba(tgt))
            elif name == "system":
                c = _Comp(name, spec, bootfmt.sys_lba(self.rec, tgt))
            else:
                c = _Comp(name, spec)
                st, _ = self.esp_state()
                if st is not None and st["sha"].get(st["current"]) == spec["sha256"]:
                    c.done = True               # ese bootloader ya es el vigente
            tx.comps[name] = c
        self.tx = tx
        self.k.log("uc: transacción abierta: %s %s -> conjunto %s (pid %d)"
                   % (m["version"], m["channel"], bootfmt.SET_NAMES[tgt], p.pid))
        return [True, {"version": m["version"], "target": bootfmt.SET_NAMES[tgt],
                       "warnings": warns, "need": [c.name for c in tx.comps.values() if not c.done]}]

    def write(self, p, name, offset, data):
        tx = self._owner(p)
        if tx.state != OPEN:
            raise KError(EINVAL, "la transacción no admite más escrituras")
        c = tx.comps.get(name)
        if c is None or c.done or c.checked:                                    # UC-17
            raise KError(EINVAL, "componente desconocido o ya terminado")
        if type(offset) is not int or offset != c.written:
            raise KError(EINVAL, "escritura no secuencial")
        if type(data) not in (bytes, bytearray) or not data or len(data) > CHUNK_MAX:
            raise KError(EINVAL, "trozo vacío o de más de 64 KiB")
        if c.written + len(data) > c.size:
            raise KError(EINVAL, "el trozo se pasa del tamaño declarado")
        data = bytes(data)
        if c.buf is not None:
            c.buf += data
        else:
            blob = c.tail + data
            full = len(blob) // 512 * 512
            if full:
                self.disk.write(c.dest_lba + (c.written - len(c.tail)) // 512, blob[:full])
            c.tail = blob[full:]
        c.written += len(data)
        return c.written

    def finish(self, p, name):
        """Relee lo escrito y comprueba tamaño, SHA-256 y (sistema) raíz verity. Trabajo acotado:
        devuelve {"done": False, ...} hasta terminar (UC-12, UC-18)."""
        tx = self._owner(p)
        c = tx.comps.get(name)
        if c is None:
            raise KError(EINVAL, "componente desconocido")
        if c.done:
            return {"done": True, "ok": True, "checked": c.size, "size": c.size}
        if c.written != c.size:
            raise KError(EINVAL, "faltan %d bytes de %s" % (c.size - c.written, name))
        if c.buf is not None:
            return self._finish_bootloader(tx, c)
        if c.tail:
            self.disk.write(c.dest_lba + (c.written - len(c.tail)) // 512, c.tail.ljust(512, b"\0"))
            c.tail = b""
            self.disk.flush()
        if c.check_hash is None:
            c.check_hash = hashlib.sha256()
            if name == "system":
                c.nblocks, _ = bootfmt.split_system(c.size)
                c.leaves = []
        step = min(FINISH_STEP, c.size - c.checked)
        if step:
            lba = c.dest_lba + c.checked // 512
            raw = bytes(self.disk.read(lba, (step + 511) // 512))[:step]
            c.check_hash.update(raw)
            if c.leaves is not None:
                start = c.checked // bootfmt.VBLOCK
                for j in range(0, len(raw), bootfmt.VBLOCK):
                    if start + j // bootfmt.VBLOCK < c.nblocks:
                        c.leaves.append(hashlib.sha256(raw[j:j + bootfmt.VBLOCK]).digest())
            c.checked += step
        if c.checked < c.size:
            return {"done": False, "checked": c.checked, "size": c.size}
        if c.check_hash.hexdigest() != c.spec["sha256"]:
            self._fail(tx, "%s: el SHA-256 releído del disco no coincide con el manifiesto" % name)
            return {"done": True, "ok": False, "error": "%s no coincide con su SHA-256" % name}
        if c.leaves is not None and _verity_root(c.leaves).hex() != c.spec["verity"]:
            self._fail(tx, "system: la raíz verity no coincide con el manifiesto")
            return {"done": True, "ok": False, "error": "la raíz verity del sistema no coincide"}
        c.done = True
        c.leaves = None
        self._maybe_complete(tx)
        return {"done": True, "ok": True, "checked": c.size, "size": c.size}

    def _finish_bootloader(self, tx, c):
        if self.esp is None:
            raise KError(ENODEV, "esta máquina no tiene ESP: no se puede actualizar el bootloader")
        data = bytes(c.buf)
        if hashlib.sha256(data).hexdigest() != c.spec["sha256"]:
            self._fail(tx, "bootloader: SHA-256 de lo recibido no coincide")
            return {"done": True, "ok": False, "error": "el bootloader no coincide con su SHA-256"}
        st, _ = self.esp_state()
        if st is None:
            raise KError(EIO, "fichero de estado del bootloader ilegible")
        other = "B" if st["current"] == "A" else "A"
        self.esp.write("boot/%s/bootloader.zip" % other, data)          # §8.4 paso 1
        back = self.esp.read("boot/%s/bootloader.zip" % other)           # paso 2 (UC-18)
        if back is None or hashlib.sha256(back).hexdigest() != c.spec["sha256"]:
            self._fail(tx, "bootloader: la relectura de la ESP no coincide")
            return {"done": True, "ok": False, "error": "la copia del bootloader en la ESP no coincide"}
        c.buf = None
        c.copy = other
        c.done = True
        c.checked = c.size
        self._maybe_complete(tx)
        return {"done": True, "ok": True, "checked": c.size, "size": c.size}

    def _maybe_complete(self, tx):
        if all(c.done for c in tx.comps.values()):
            tx.state = COMPLETE

    def activate(self, p):
        tx = self._owner(p)
        if tx.state != COMPLETE or not all(c.done for c in tx.comps.values()):  # UC-19
            raise KError(EINVAL, "faltan componentes por terminar")
        m, tgt = tx.m, tx.target
        b = tx.comps.get("bootloader")
        if b is not None and getattr(b, "copy", None):                          # §8.4 paso 3
            st, which = self.esp_state()
            st = dict(st, sha=dict(st["sha"]))
            st["trial"], st["tries"] = b.copy, bootfmt.TRIAL_TRIES
            st["sha"][b.copy] = b.spec["sha256"]
            _write_bl_state(self.esp, st, which)
        rec = self.rec.copy()
        s = rec.sets[tgt]
        s.state, s.tries = bootfmt.STATE_TRIAL, bootfmt.TRIAL_TRIES
        s.channel, s.version, s.released = m["channel"], m["version"], m["released"]
        s.kernel_size = m["components"]["kernel"]["size"]
        s.sys_lba = bootfmt.sys_lba(rec, tgt)
        rec.active = tgt
        self.rec = bootfmt.write_record(self.disk, rec)
        tx.state = ACTIVATED
        self.k.log("uc: conjunto %s (%s) en prueba para el próximo arranque"
                   % (bootfmt.SET_NAMES[tgt], m["version"]))
        self.tx = None
        return {"target": bootfmt.SET_NAMES[tgt], "version": m["version"], "tries": s.tries}

    def _fail(self, tx, why):
        self.k.log("uc: %s; transacción abortada" % why, "err")
        self._abort(bad=True)

    def _abort(self, bad=True):
        tx, self.tx = self.tx, None
        if tx is None:
            return
        rec = self.rec.copy()
        rec.sets[tx.target].state = bootfmt.STATE_BAD if bad else bootfmt.STATE_EMPTY
        rec.sets[tx.target].tries = 0
        if rec.active == tx.target:
            rec.active = self.booted
        self.rec = bootfmt.write_record(self.disk, rec)

    def abort(self, p):
        self._owner(p)
        self._abort()
        return 0

    # ------------------------------------------------------------ confirmación y vuelta atrás
    def commit(self, p):
        """Solo init (update.commit, D17). Marca `buena` el arranque de prueba y sube los
        índices anti-retroceso (UC-27). También confirma un bootloader en prueba (§8.4 paso 5)."""
        self._need()
        if p.pid != 1:
            raise KError(EPERM)
        if not self.trial or self.committed:
            return {"committed": False, "why": "no es un arranque de prueba"}
        self.reload()
        try:
            m = parse_manifest(self.boot["manifest"])
        except (ManifestError, KeyError):
            raise KError(EIO, "manifiesto del arranque ilegible")
        rec = self.rec.copy()
        s = rec.sets[self.booted]
        if s.state != bootfmt.STATE_TRIAL:
            return {"committed": False, "why": "el conjunto ya no está en prueba"}
        s.state, s.tries = bootfmt.STATE_GOOD, 0
        rec.active = self.booted
        for c, spec in m["components"].items():
            rec.rollback[c] = max(rec.rollback.get(c, 0), spec["rollback"])
        if m["released"] > rec.last_released:
            rec.last_released = m["released"]
        self.rec = bootfmt.write_record(self.disk, rec)
        if self.bl.get("trial"):
            st, which = self.esp_state()
            if st is not None and st["trial"] == self.bl.get("copy"):
                _write_bl_state(self.esp, dict(st, current=st["trial"], trial=None, tries=0), which)
        self.committed = True
        self.watchdog_at = None
        self.k.log("uc: arranque de prueba confirmado: %s es ahora la versión buena" % m["version"])
        return {"committed": True, "version": m["version"]}

    def _crypt_ok(self, version):
        """3.0: con el volumen de datos cifrado, nada de pasar a una versión que no sabe abrirlo
        (la 2.x vería un superbloque inválido y no arrancaría)."""
        crypt = getattr(self.k, "crypt", None)
        if crypt is not None and crypt.active and version_tuple(version) < CRYPT_SINCE:
            raise _Reject("los datos de este equipo están cifrados y PyOS %s no sabe abrirlos"
                          % version)

    def rollback(self, p):
        """`uc volver`: el próximo arranque usa el otro conjunto, si es `buena` y el
        anti-retroceso lo permite (UC-27, UC-61)."""
        self._need()
        if self.tx is not None:
            raise KError(EBUSY, "hay una transacción en curso")
        self.reload()
        other = 1 - self.booted
        if self.rec.sets[other].state != bootfmt.STATE_GOOD:
            return [False, "no hay otra versión buena a la que volver"]
        try:
            mb, sig = bootfmt.read_set_header(self.disk, other)
            m = verify_manifest(mb, sig, self.keyring.boot_keys())
        except (bootfmt.FormatError, ManifestError) as e:
            return [False, "la otra versión no verifica: %s" % e]
        try:
            self._crypt_ok(m["version"])
        except _Reject as e:
            return [False, str(e)]
        for c, spec in m["components"].items():
            if spec["rollback"] < self.rec.rollback.get(c, 0):
                return [False, "la versión %s tiene un fallo de seguridad corregido después "
                               "(índice anti-retroceso de %s): no se puede volver a ella"
                        % (m["version"], c)]
        rec = self.rec.copy()
        rec.active = other
        self.rec = bootfmt.write_record(self.disk, rec)
        self.k.log("uc: el próximo arranque usará la versión %s (conjunto %s)"
                   % (m["version"], bootfmt.SET_NAMES[other]), "warn")
        return [True, {"version": m["version"], "set": bootfmt.SET_NAMES[other]}]


class _Reject(Exception):
    pass


CRYPT_SINCE = (3, 0, 0)


def _verity_root(leaves):
    level = leaves
    while True:
        blocks = [b"".join(level[i:i + bootfmt.FANOUT]).ljust(bootfmt.VBLOCK, b"\0")
                  for i in range(0, len(level), bootfmt.FANOUT)]
        level = [hashlib.sha256(b).digest() for b in blocks]
        if len(level) == 1:
            return level[0]


# Fichero de estado de la etapa 1 (mismo formato que pyos/boot/stage1.py, que no se puede
# importar desde el kernel: va en la ESP, fuera de la imagen del kernel).
_STATE_MAGIC = "PYOSBLSTATE 1"


def _state_text(st):
    body = "%s\nseq: %d\ncurrent: %s\ntrial: %s\ntries: %d\nsha_A: %s\nsha_B: %s\n" % (
        _STATE_MAGIC, st["seq"], st["current"], st["trial"] or "-", st["tries"],
        st["sha"]["A"] or "-", st["sha"]["B"] or "-")
    return (body + "sum: " + hashlib.sha256(body.encode("ascii")).hexdigest() + "\nend\n").encode()


def _parse_state(data):
    if not data or len(data) > 1024:
        return None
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
    if not lines or lines[0] != _STATE_MAGIC:
        return None
    f = dict(line.split(": ", 1) for line in lines[1:] if ": " in line)
    try:
        st = {"seq": int(f["seq"]), "current": f["current"], "trial": f["trial"],
              "tries": int(f["tries"]), "sha": {"A": f["sha_A"], "B": f["sha_B"]}}
    except (KeyError, ValueError):
        return None
    if st["current"] not in ("A", "B") or st["trial"] not in ("A", "B", "-"):
        return None
    st["trial"] = None if st["trial"] == "-" else st["trial"]
    for c in ("A", "B"):
        if st["sha"][c] == "-":
            st["sha"][c] = None
    return st


def _read_bl_state(esp):
    best, which = None, None
    for i in (0, 1):
        st = _parse_state(esp.read("state/boot.%d" % i))
        if st is not None and (best is None or st["seq"] > best["seq"]):
            best, which = st, i
    return best, which


def _write_bl_state(esp, st, which):
    """UC-51: siempre la copia de MENOR secuencia (la que no es la vigente)."""
    st = dict(st, sha=dict(st["sha"]))
    st["seq"] += 1
    esp.write("state/boot.%d" % (1 - which if which is not None else 0), _state_text(st))
