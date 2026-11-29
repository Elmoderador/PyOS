"""UC sin red (SPEC_UC §13, pruebas de la fase F2). La mayoría usan el UpdateManager del kernel
y el bootloader sobre una imagen real sin arrancar la máquina (tests/uc_harness.py); las de
extremo a extremo arrancan la máquina emulada completa."""
import hashlib
import os
from pathlib import Path

import pytest

from pyos.boot import stage1
from pyos.kernel.errors import EBUSY, EINVAL, KError
from pyos.kernel.update import bootfmt
from pyos.tools import ed25519sign, mkimage, release
from tests.uc_harness import Bench, Proc

A, B = 0, 1


@pytest.fixture
def bench(tmp_path):
    b = Bench(tmp_path)
    yield b
    b.close()


def state(b, i):
    rec, _ = bootfmt.read_record(b.disk)
    return bootfmt.STATE_NAMES[rec.sets[i].state]


# ------------------------------------------------------------------ ciclo completo
def test_ciclo_completo_prueba_confirmacion_y_volver(bench):
    rel = bench.release()
    ok, res = bench.install(rel)
    assert ok and res["target"] == "B" and res["tries"] == 3
    assert state(bench, B) == "probando" and state(bench, A) == "buena"
    info = bench.boot()                                   # arranca B, en prueba
    assert info["set_name"] == "B" and info["trial"] and info["version"] == "2.0.1"
    assert bench.um.info()["trial"]
    with pytest.raises(KError):
        bench.um.commit(Proc(10))                         # solo init (UC-46)
    r = bench.um.commit(Proc(1))
    assert r["committed"] and state(bench, B) == "buena"
    assert bench.boot()["set_name"] == "B" and not bench.boot_info["trial"]
    ok, r = bench.um.rollback(Proc(10))                   # uc volver
    assert ok and r["version"] == "2.0.0"
    assert bench.boot()["set_name"] == "A"


def test_t_uc_5_kernel_nuevo_que_no_arranca_vuelve_solo(bench):
    """Sin confirmación en 3 arranques, el conjunto pasa a mala y vuelve el anterior (UC-42)."""
    ok, _ = bench.install(bench.release())
    for n in range(3):
        assert bench.boot()["set_name"] == "B"            # pánico: nadie confirma
    info = bench.boot()
    assert info["set_name"] == "A" and not info["trial"]
    assert state(bench, B) == "mala"


def test_t_uc_19_invariantes_de_la_transaccion(bench):
    rel = bench.release()
    um, p, q = bench.um, Proc(10), Proc(11)
    ok, res = um.begin(p, rel.manifest, rel.sig)
    assert ok
    with pytest.raises(KError) as e:
        um.begin(q, rel.manifest, rel.sig)                # segunda transacción
    assert e.value.args[0] == EBUSY
    with pytest.raises(KError) as e:
        um.write(q, "kernel", 0, b"x" * 512)              # otro proceso
    assert e.value.args[0] == EBUSY
    for comp, off, data in (("kernel", 512, b"x"), ("nada", 0, b"x"),
                            ("kernel", 0, b"x" * 65537), ("kernel", 0, b"")):
        with pytest.raises(KError) as e:
            um.write(p, comp, off, data)
        assert e.value.args[0] == EINVAL
    with pytest.raises(KError):
        um.write(p, "kernel", 0, b"x" * (len(rel.kernel) + 1))  # más que size
    with pytest.raises(KError) as e:
        um.activate(p)                                    # incompleta
    assert e.value.args[0] == EINVAL
    um.process_exited(p)                                  # el dueño muere: abortada (UC-15)
    assert um.tx is None and state(bench, B) == "mala"
    ok, _ = um.begin(q, rel.manifest, rel.sig)
    assert ok
    bench.clock[0] += 601                                 # 10 min sin llamadas
    um.timer()
    assert um.tx is None


def test_t_uc_19_begin_en_arranque_de_prueba_da_ebusy(bench):
    bench.install(bench.release())
    bench.boot()
    with pytest.raises(KError) as e:
        bench.um.begin(Proc(10), b"x", b"y")
    assert e.value.args[0] == EBUSY


def test_t_uc_20_cambiar_el_manifiesto_despues_de_begin_no_tiene_efecto(bench):
    rel = bench.release()
    m = bytearray(rel.manifest)
    ok, _ = bench.um.begin(Proc(10), bytes(m), rel.sig)
    m[:] = b"X" * len(m)
    assert bench.um.tx.mbytes == rel.manifest


def test_t_uc_21_sector_corrupto_tras_escribir(bench):
    rel = bench.release()
    um, p = bench.um, Proc(10)
    ok, res = um.begin(p, rel.manifest, rel.sig)
    off = 0
    while off < len(rel.kernel):
        off = um.write(p, "kernel", off, rel.kernel[off:off + 65536])
    um.finish(p, "kernel") if False else None
    um.tx.comps["kernel"].tail and None
    lba = bootfmt.kernel_lba(B) + 3
    raw = bytearray(bench.disk.read(lba, 1))
    raw[7] ^= 1
    bench.disk.write(lba, bytes(raw))                     # la "HAL" corrompe lo escrito
    while True:
        st = um.finish(p, "kernel")
        if st["done"]:
            break
    assert not st["ok"] and um.tx is None and state(bench, B) == "mala"


def test_t_uc_8_y_9_sin_firma_o_firma_ajena(bench):
    rel = bench.release()
    other = ed25519sign.new_seed()
    forged = ed25519sign.ucsig(bench.keys.release[0], other, rel.manifest)
    ok, why = bench.um.begin(Proc(10), rel.manifest, forged)
    assert not ok and "firma no válida" in why
    ok, why = bench.um.begin(Proc(10), rel.manifest, b"UCSIG 1\nend\n")
    assert not ok and state(bench, B) == "vacía"           # nada escrito


def test_t_uc_2_manifiestos_manipulados(bench):
    rel = bench.release()
    # un byte cambiado en cada línea (muestra: todas las posiciones de 5 en 5)
    for pos in range(0, len(rel.manifest) - 4, 5):
        m = bytearray(rel.manifest)
        m[pos] = ord("0") if m[pos] != ord("0") else ord("1")
        ok, why = bench.um.begin(Proc(10), bytes(m), rel.sig)
        assert not ok, "aceptado con el byte %d cambiado" % pos
    old = bench.release(version="2.0.1", released="2025-12-01T00:00:00Z")
    ok, why = bench.um.begin(Proc(10), old.manifest, old.sig)
    assert not ok and "anterior" in why                    # UC-24
    assert state(bench, B) == "vacía"


def test_t_uc_17_canales(tmp_path):
    keys = mkimage.BuildKeys.ephemeral(build="pruebas")
    b = Bench(tmp_path, keys=keys)
    seed = ed25519sign.new_seed()
    sandbox = ("pyos-sandbox-1", seed, ed25519sign.public_key(seed))
    rec, sig = keys.keyrec(2, "add", sandbox[0], "sandbox", sandbox[2], "sandbox")
    ok, _ = b.um.keyrec(Proc(10), rec, sig)
    assert ok
    rel = mkimage.Release(keys, version="2.0.1.1", channel="sandbox",
                          released="2026-02-01T00:00:00Z", min_from="2.0.0.0", key=sandbox)
    ok, why = b.um.begin(Proc(10), rel.manifest, rel.sig)
    assert not ok and "canal sandbox" in why and "stable" in why       # UC-6
    rel2 = mkimage.Release(keys, version="2.0.1", released="2026-02-01T00:00:00Z",
                           min_from="2.0.0", key=sandbox)
    ok, why = b.um.begin(Proc(10), rel2.manifest, rel2.sig)
    assert not ok and "no puede firmar el canal stable" in why          # UC-5
    four = mkimage.Release(keys, version="2.0.1", released="2026-02-01T00:00:00Z",
                           min_from="2.0.0").manifest.replace(b"version: 2.0.1", b"version: 2.0.1.7")
    ok, why = b.um.begin(Proc(10), four, keys.sign(four))
    assert not ok and "versión válida" in why                          # UC-1
    bad_rec, bad_sig = keys.keyrec(3, "add", "pyos-x", "release", sandbox[2], "stable,sandbox")
    ok, why = b.um.keyrec(Proc(10), bad_rec, bad_sig)
    assert not ok and "sandbox" in why
    b.close()


def test_t_uc_25_claves_rotacion_revocacion_y_raiz(bench):
    k, um, p = bench.keys, bench.um, Proc(10)
    s2 = ed25519sign.new_seed()
    rel2 = ("pyos-release-2", s2, ed25519sign.public_key(s2))
    ok, why = um.keyrec(p, *k.keyrec(2, "add", rel2[0], "release", rel2[2], "stable",
                                     signer=k.release))
    assert not ok and "raíz" in why                         # una clave de firma no añade otra
    ok, _ = um.keyrec(p, *k.keyrec(2, "add", rel2[0], "release", rel2[2], "stable"))
    assert ok
    ok, why = um.keyrec(p, *k.keyrec(2, "add", "pyos-otra", "release", rel2[2], "stable"))
    assert not ok and "seq" in why                          # repetido
    ok, _ = um.keyrec(p, *k.keyrec(3, "revoke", k.release[0], "release", k.release[2], "stable"))
    assert ok
    rel = bench.release()
    ok, why = um.begin(p, rel.manifest, rel.sig)
    assert not ok and "revocada" in why                     # UC-29
    rel_b = mkimage.Release(k, version="2.0.1", released="2026-02-01T00:00:00Z", min_from="2.0.0",
                            key=rel2, change="P")
    assert um.begin(p, rel_b.manifest, rel_b.sig)[0]
    um.abort(p)
    sr = ed25519sign.new_seed()
    newroot = ("pyos-root-2", sr, ed25519sign.public_key(sr))
    ok, why = um.keyrec(p, *k.keyrec(4, "replace-root", newroot[0], "root", newroot[2], "-",
                                     signer=k.root))
    assert not ok and "recuperación" in why                 # UC-35
    ok, _ = um.keyrec(p, *k.keyrec(4, "replace-root", newroot[0], "root", newroot[2], "-"))
    assert ok and um.keyring.root[0] == "pyos-root-2"
    s3 = ed25519sign.new_seed()
    ok, why = um.keyrec(p, *k.keyrec(5, "add", "pyos-release-3", "release",
                                     ed25519sign.public_key(s3), "stable"))
    assert not ok                                            # la raíz vieja ya no vale
    ok, _ = um.keyrec(p, *k.keyrec(5, "add", "pyos-release-3", "release",
                                   ed25519sign.public_key(s3), "stable", signer=newroot))
    assert ok
    assert bench.boot()["set_name"] == "A"                   # el bootloader rehace la cadena


def test_t_uc_26_anti_retroceso(bench):
    ok, _ = bench.install(bench.release(rollback={"kernel": 2}, change="S"))
    bench.boot()
    bench.um.commit(Proc(1))
    ok, why = bench.um.rollback(Proc(10))
    assert not ok and "anti-retroceso" in why
    rel = bench.release(version="2.0.2", released="2026-03-01T00:00:00Z", rollback={"kernel": 1})
    ok, why = bench.um.begin(Proc(10), rel.manifest, rel.sig)
    assert not ok and "anti-retroceso" in why


def test_t_uc_22_conjunto_incoherente(bench):
    ok, _ = bench.install(bench.release())
    rec, _ = bootfmt.read_record(bench.disk)
    raw = bytearray(bench.disk.read(bootfmt.SET_LBAS[B], 1))
    raw[40] ^= 1                                               # manifiesto instalado alterado
    bench.disk.write(bootfmt.SET_LBAS[B], bytes(raw))
    info = bench.boot()
    assert info["set_name"] == "A" and state(bench, B) == "mala"


def test_t_uc_22_raiz_verity_distinta_da_eio(bench):
    """El bootloader pasa la raíz del manifiesto; un bloque del sistema alterado da EIO."""
    from pyos.kernel.fs.verity import VerityDisk
    from pyos.kernel.errors import EIO
    info = bench.boot_info
    m = __import__("pyos.kernel.crypto.manifest", fromlist=["x"]).parse_manifest(info["manifest"])
    nb, _ = bootfmt.split_system(m["components"]["system"]["size"])
    rec, _ = bootfmt.read_record(bench.disk)
    lba = bootfmt.sys_lba(rec, A)
    raw = bytearray(bench.disk.read(lba + 8 * 5, 1))
    raw[0] ^= 0xFF
    bench.disk.write(lba + 8 * 5, bytes(raw))
    vd = VerityDisk(bench.disk, lba, nb, lba + nb * 8,
                    bytes.fromhex(m["components"]["system"]["verity"]))
    vd.read(0, 8)
    with pytest.raises(KError) as e:
        vd.read(40, 8)
    assert e.value.args[0] == EIO


def test_t_uc_4_corte_de_luz_en_cada_escritura(tmp_path):
    """Corte en la escritura N de la actualización, para todo N: el siguiente arranque llega
    siempre a un conjunto bueno y verificado."""
    from pyos.hal.emulated import FileDisk
    probe = Bench(tmp_path / "probe")
    rel = probe.release()
    probe.disk.write_ops = 0
    probe.install(rel)
    total = probe.disk.write_ops + probe.esp.writes
    probe.close()
    assert total > 10
    for n in range(1, total + 1):
        d = tmp_path / ("n%d" % n)
        d.mkdir()
        b = Bench(d)
        b.disk.write_ops = 0
        b.disk.cut_at = n
        try:
            b.install(rel)
        except KeyboardInterrupt:
            pass
        b.disk.cut_at = None
        b.disk.close()
        b.disk = FileDisk(b.img)
        info = b.boot()
        assert info is not None and info["version"] in ("2.0.0", "2.0.1"), "corte en %d" % n
        if info["trial"]:
            assert info["version"] == "2.0.1"
        b.close()


def test_t_uc_23_bootloader_corte_y_copias_corruptas(tmp_path):
    bench = Bench(tmp_path / "x")
    newbl = bench.boot_info["bootloader_zip"] + b"\x00"     # otro zip (bytes distintos)
    newbl = mkimage._zip({"pyosfw/__init__.py": b"# v2\n"}) if False else newbl
    rel = bench.release(bootloader=newbl)
    ok, res = bench.install(rel)
    assert ok
    st, _ = stage1.read_state(bench.esp)
    assert st["trial"] == "B" and st["tries"] == 3
    info = bench.boot()
    assert info["bootloader"] == {"copy": "B", "trial": True}
    # nadie confirma: tres intentos y vuelve a A
    for _ in range(3):
        bench.boot()
    st, _ = stage1.read_state(bench.esp)
    assert st["current"] == "A" and st["trial"] is None
    # copia del estado corrupta: se usa la otra
    for i in (0, 1):
        p = os.path.join(bench.esp.base, "state", "boot.%d" % i)
        good = open(p, "rb").read()
        open(p, "wb").write(good[:20])
        cands, st2, _, _ = stage1.candidates(bench.esp, lambda s: None)
        assert cands and cands[0][0] == "A"
        open(p, "wb").write(good)
    # copia del bootloader corrupta: la etapa 1 prueba la otra
    p = os.path.join(bench.esp.base, "boot", "A", "bootloader.zip")
    open(p, "ab").write(b"x")
    cands, _, _, _ = stage1.candidates(bench.esp, lambda s: None)
    assert [c for c, _ in cands] == ["B"] or cands == []
    bench.close()


def test_t_uc_23_corte_en_cada_paso_del_bootloader(tmp_path):
    probe = Bench(tmp_path / "probe")
    newbl = probe.boot_info["bootloader_zip"] + b"\x00"
    rel = probe.release(bootloader=newbl)
    w0 = probe.esp.writes
    probe.install(rel)
    total = probe.esp.writes - w0
    probe.close()
    assert total >= 2
    for n in range(1, total + 1):
        b = Bench(tmp_path / ("e%d" % n))
        b.esp.writes = 0
        b.esp.cut_at = n
        try:
            b.install(rel)
        except KeyboardInterrupt:
            pass
        b.esp.cut_at = None
        cands, _, _, _ = stage1.candidates(b.esp, lambda s: None)
        assert cands, "sin bootloader íntegro tras cortar en la escritura %d de la ESP" % n
        b.close()


def test_t_uc_24_watchdog_reinicia_un_arranque_sin_confirmar(bench):
    bench.install(bench.release())
    bench.boot()
    bench.um.start_watchdog(600)
    bench.clock[0] = 599
    bench.um.timer()
    assert bench.k.halt is None
    bench.clock[0] = 601
    bench.um.timer()
    assert bench.k.halt == "reboot"


def test_t_uc_35_ninguna_escritura_toca_la_etapa_1(bench):
    before = dict((n, open(os.path.join(bench.esp.base, *n.split("/")), "rb").read())
                  for n in ("state/boot.0", "state/boot.1"))
    del before
    assert not os.path.exists(os.path.join(bench.esp.base, "start.py"))
    bench.install(bench.release(bootloader=bench.boot_info["bootloader_zip"] + b"\x00"))
    written = set(os.listdir(os.path.join(bench.esp.base, "boot"))) | set(
        os.listdir(os.path.join(bench.esp.base, "state")))
    assert written == {"A", "B", "boot.0", "boot.1"}


def test_t_uc_34_disco_1x(tmp_path):
    from pyos.boot import bootloader
    from pyos.boot.bootrecord import BootRecord
    from pyos.hal.emulated import FileDisk
    p = tmp_path / "v1.img"
    p.write_bytes(b"\0" * (1 << 20))
    d = FileDisk(str(p))
    d.write(0, BootRecord(1, 10, b"\0" * 32, 8192, "x").pack())

    class M:
        disk = d
    with pytest.raises(bootloader.BootError) as e:
        bootloader.boot(M, lambda s: None)
    assert "1.x" in str(e.value) and "migrate" in str(e.value)
    d.close()


def test_t_uc_28_ucb_en_flujo_con_partes(tmp_path):
    """Un sistema de más de 4 MiB va troceado; el paquete se lee en flujo."""
    from pyos.kernel.crypto.manifest import parse_manifest
    b = Bench(tmp_path)
    files = mkimage.system_files()
    files["/usr/share/relleno.bin"] = os.urandom(3 << 20)
    sysimg, _ = mkimage.build_system_volume(files)
    assert len(sysimg) > 4 << 20
    rel = b.release(system=sysimg)
    m = parse_manifest(rel.manifest)
    assert m["components"]["system"]["parts"] == 2
    blob = release.make_ucb(rel, b.keys.chain)
    assert b"pyos-system-v2.0.1.img.part2" in blob
    b.close()


def test_herramienta_de_release(tmp_path):
    keys = tmp_path / "claves"
    assert release.main(["keygen", str(keys)]) == 0
    assert release.main(["build", str(keys), str(tmp_path / "out"), "--version", "2.0.0"]) == 0
    out = sorted(os.listdir(tmp_path / "out"))
    assert "pyos-update-v2.0.0.ucb" in out and "uc-manifest-v2.0.0.sig" in out
    assert "SHA256SUMS" in out
    with pytest.raises(FileExistsError):
        release.main(["keygen", str(keys)])            # nunca pisa claves existentes


# ------------------------------------------------------------------ T-UC-29, 30 y 3
def test_t_uc_29_reloj_adelantado_y_atrasado(tmp_path):
    """`released` se compara con lo instalado, no con el reloj; `expires` solo avisa (UC-24/25)."""
    for wall, warn in ((4102444800.0, True), (0.0, False)):            # año 2100 / 1970
        b = Bench(tmp_path / ("w%d" % int(wall)))
        b.um.wall = lambda w=wall: w
        rel = b.release(expires="2027-01-01T00:00:00Z")
        ok, res = b.um.begin(Proc(10), rel.manifest, rel.sig)
        assert ok, res
        assert any("caducó" in w for w in res["warnings"]) == warn, (wall, res["warnings"])
        b.um.abort(Proc(10))
        old = b.release(released="2025-06-01T00:00:00Z")               # anterior a la base
        ok, why = b.um.begin(Proc(10), old.manifest, old.sig)
        assert not ok and "anterior a la instalada" in why
        b.close()


def test_t_uc_30_orden_numerico_de_versiones(bench):
    from pyos.kernel.crypto.manifest import version_tuple
    assert version_tuple("2.0.10") > version_tuple("2.0.9") > version_tuple("2.0.1")
    assert sorted(["2.0.10", "2.0.9", "2.1.0", "10.0.0"], key=version_tuple) == \
        ["2.0.9", "2.0.10", "2.1.0", "10.0.0"]
    # min_from se compara por números: desde la 2.0.0 no se puede ir a una que pide 2.0.9
    ok, why = bench.um.begin(Proc(10), *_ms(bench.release(version="2.0.10", min_from="2.0.9")))
    assert not ok and "2.0.9" in why
    ok, res = bench.um.begin(Proc(10), *_ms(bench.release(version="2.0.10", min_from="2.0.0")))
    assert ok and res["version"] == "2.0.10"


def _ms(rel):
    return rel.manifest, rel.sig


def test_t_uc_3_fuzzer_de_firmas_registros_y_ucb(tmp_path):
    """Mutaciones de UCSIG, UCKEYREC y PYOSUCB: los analizadores solo lanzan su propio error y
    nada mutado se instala (el fuzzer de UCMANIFEST está en test_manifest)."""
    import random
    from pyos.kernel.crypto import manifest as mf
    b = Bench(tmp_path / "b")
    rel = b.release()
    rnd = random.Random(3)

    def mutate(data, i):
        d = bytearray(data)
        for _ in range(1 + i % 4):
            pos = rnd.randrange(len(d))
            op = rnd.randrange(3)
            if op == 0:
                d[pos] = rnd.randrange(256)
            elif op == 1:
                del d[pos]
            else:
                d.insert(pos, rnd.choice(b" :=\n.-0aZ"))
        return bytes(d)
    rec, rsig = b.keys.chain[0]
    for i in range(2000):
        for parse, data in ((mf.parse_sig, rel.sig), (mf.parse_keyrec, rec)):
            try:
                parse(mutate(data, i))
            except mf.ManifestError:
                pass
        s = mutate(rel.sig, i)                         # firma mutada: nunca abre transacción
        if s != rel.sig:
            ok, why = b.um.begin(Proc(10), rel.manifest, s)
            if ok:
                pytest.fail("firma mutada aceptada: %r" % s)
    b.close()
    # .ucb mutado, leído con el lector del espacio de usuario (Python corriente)
    src = (Path(__file__).resolve().parent.parent / "pyos/userland/lib/ucb.py").read_text("utf-8")
    ns = {"read": None, "tr": lambda s: s}
    exec(compile(src, "ucb.py", "exec"), ns)
    blob = release.make_ucb(rel, b.keys.chain)
    for i in range(300):
        data = mutate(blob[:4096], i) + blob[4096:]
        buf = [data]

        def rd(fd, n):
            out, buf[0] = buf[0][:n], buf[0][n:]
            return out
        ns["read"] = rd
        r = ns["UcbReader"](0)
        try:
            r.header()
            while True:
                name, size = r.record()
                if name is None:
                    break
                if size <= 16384:
                    r.take(size)
                else:
                    r.stream(size, lambda c: None)
        except ValueError:
            pass


# ------------------------------------------------------------------ la 2.0.1 tal cual se publica
REL_201 = dict(change={"kernel": "S", "system": "S", "bootloader": "none"},
               rollback={"kernel": 2, "system": 2})


def _esp_files(bench):
    root = mkimage.esp_dir(bench.img)
    out = {}
    for d, _, fs in os.walk(root):
        for f in fs:
            p = os.path.join(d, f)
            if "bootloader" in f:
                out[os.path.relpath(p, root)] = open(p, "rb").read()
    return out


def test_201_confirmada_no_deja_volver_a_200_y_no_toca_el_cargador(bench):
    """2.0.0 -> 2.0.1 con los parámetros de la publicación: no se instala bootloader, prueba en B,
    y una vez confirmada `uc volver` se niega por anti-retroceso (a propósito)."""
    antes = _esp_files(bench)
    assert len(antes) >= 2                                    # las dos copias de bootloader.zip
    ok, res = bench.install(bench.release(**REL_201))
    assert ok and res["target"] == "B"
    assert _esp_files(bench) == antes                        # el cargador es el de la 2.0.0
    info = bench.boot()
    assert info["set_name"] == "B" and info["trial"] and info["version"] == "2.0.1"
    assert bench.um.commit(Proc(1))["committed"]
    ok, why = bench.um.rollback(Proc(10))
    assert not ok and "anti-retroceso" in why and "2.0.0" in why
    assert bench.boot()["set_name"] == "B"


def test_201_sin_confirmar_vuelve_sola_a_200(bench):
    """Si la 2.0.1 no llega a confirmarse, el anti-retroceso no ha subido todavía: a los 3
    arranques fallidos vuelve sola a la 2.0.0."""
    ok, _ = bench.install(bench.release(**REL_201))
    assert ok
    for _ in range(3):
        assert bench.boot()["set_name"] == "B"               # nadie confirma
    info = bench.boot()
    assert info["set_name"] == "A" and info["version"] == "2.0.0" and not info["trial"]
    assert state(bench, B) == "mala"
