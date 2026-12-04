"""Código PVM precompilado del sistema (2.1, cpu/pvmcache) y numeración de líneas como 3.6.

Garantías que se comprueban:
- lo que sale de pvmcode es el MISMO Code que compilar la fuente (campo a campo);
- el pvmcode construido en el host (3.8+) es el mismo Code que compila el CPython 3.6 de UEFI;
- un pvmcode dañado, de otro ABI o con referencias que no cuadran no se usa: se compila;
- el kernel lo usa al arrancar y, si falta o no vale, el sistema arranca igual.
"""
import hashlib
import json
import os
import struct
import subprocess
import sys
import zlib
import marshal
from pathlib import Path

import pytest

from pyos.kernel.cpu import pvmcache
from pyos.kernel.cpu.compiler import _run, compile_incremental, compile_source
from pyos.kernel.cpu.isa import Code, NUM_OPS
from pyos.tools import mkimage

ROOT = Path(__file__).resolve().parent.parent
PY36 = os.environ.get("PY36", "/opt/py36/bin/python3.6")

# Hash del código que genera el compilador para el corpus fijo de abajo, por ABI de pvmcode.
# Si cambia, el compilador genera otro código: sube PVMC_ABI en cpu/pvmcache.py y añade aquí
# el hash nuevo (los pvmcode de imágenes anteriores dejarán de usarse, que es lo correcto).
GOLDEN = {1: "8ded789b76cb2a98"}

# Casos donde el ast de 3.6 y el de 3.8+ numeran distinto (cpu/compiler._lines_as_36).
LINE_CASES = {
    "docstring": 'def f():\n    """a\n    b\n    c"""\n    return 1\n',
    "concat": 'x = ("a\\n"\n     "b"\n     "c")\n',
    "concat_ml": 'x = ("""a\nb"""\n     "c"\n     """d\ne""")\n',
    "call_ml": 'f("""a\nb""", 3)\n',
    "attr_ml": '"""a\nb""".join(x)\n',
    "fstring_ml": 'y = 1\nx = f"""a{y}\nb"""\n',
    "bytes_ml": 'x = b"""a\nb"""\n',
    "binop_ml": 'y = "c"\nx = """a\nb""" + y\n',
    "list_ml": 'x = [1,\n """a\nb""",\n 2]\n',
    "continuation": 'x = "a\\\nb"\n',
    "genexp_call": 'y = [1]\nx = sorted(\n  n for n in y)\n',
    "genexp_paren": 'y = [1]\nx = (\n  n for n in y)\n',
    "listcomp": 'y = [1]\nx = [\n  n for n in y]\n',
    "tuple": 'x = (\n  1, 2)\n',
    "tuple_nested": 'x = (\n (1,\n 2), 3)\n',
    "tuple_call": 'f((\n 1, 2))\n',
    "tuple_return": 'def f():\n return (\n 1, 2)\n',
    "genexp_str": 'y = [1]\nx = (\n """a\nb""" for k in y)\n',
    "slice": 'y = [1, 2]\nx = y[:\n 2]\n',
    "decorators": 'def a(f):\n return f\nb = a\n@a\n@b\ndef f():\n pass\n@a\nclass K:\n pass\n',
    "dict": 'x = {\n 1: 2}\n',
    "dictcomp": 'y = {}\nx = {\n k: v for k, v in y}\n',
    "setcomp": 'y = []\nx = {\n k for k in y}\n',
    "for_tuple": 'for (a,\n b) in []: pass\n',
    "kwargs": 'f(\n x=\n 1)\n',
}


_CANON = """
def canon(v):
    \"\"\"Forma comparable (y con repr estable entre versiones) de un Code y de lo que lleva.\"\"\"
    t = type(v)
    if t is Code:
        return ("C",) + tuple((a, canon(getattr(v, a))) for a in Code.__slots__)
    if t is list or t is tuple:
        return (t.__name__,) + tuple(canon(x) for x in v)
    if t is float:
        return ("f", struct.pack("<d", v).hex())
    return (t.__name__, v)
"""
exec(_CANON)                    # la misma función aquí y en el script que corre en 3.6


def corpus():
    ns = {}
    exec(compile((ROOT / "tests" / "pvm_cases.py").read_text("utf-8"), "pvm_cases", "exec"), ns)
    out = dict(("case:" + k, v) for k, v in ns["CASES"].items())
    out.update(("line:" + k, v) for k, v in LINE_CASES.items())
    return out


@pytest.fixture(scope="module")
def sysfiles():
    files = mkimage.system_files()
    return files


def _prebuilt(blob):
    return pvmcache.Prebuilt.parse(lambda off, n: blob[off:off + n], len(blob))


# ------------------------------------------------------------------ equivalencia
def test_pvmcode_es_el_mismo_codigo_que_compilar(sysfiles):
    blob = sysfiles[pvmcache.PATH]
    pb = _prebuilt(blob)
    py = dict((p, d) for p, d in sysfiles.items() if p.endswith(".py"))
    assert len(pb.index) == len(set(hashlib.sha256(d).hexdigest() for d in py.values()))
    for path, src in sorted(py.items()):
        got = pb.get(hashlib.sha256(src).hexdigest())
        assert got is not None, path
        assert canon(got) == canon(compile_source(src.decode("utf-8"), path)), path
    assert pb.rejected == 0 and pb.hits == len(pb.index)


def test_compilar_por_pasos_da_lo_mismo_que_pvmcode(sysfiles):
    """El kernel compila con compile_incremental: comparamos con eso también (LOOK y libpy)."""
    pb = _prebuilt(sysfiles[pvmcache.PATH])
    for path in ("/lib/libpy.py", "/bin/look.py", "/lib/look/apps.py", "/lib/look/core.py"):
        src = sysfiles[path]
        inc = _run(compile_incremental(src.decode("utf-8"), path))
        assert canon(pb.get(hashlib.sha256(src).hexdigest())) == canon(inc), path


def test_el_pvmcode_es_reproducible(sysfiles):
    assert mkimage.build_pvmcode(sysfiles) == sysfiles[pvmcache.PATH]


def test_hash_del_compilador_ligado_al_abi():
    h = hashlib.sha256()
    for name, src in sorted(corpus().items()):
        h.update(name.encode("utf-8") + b"\0")
        h.update(repr(canon(compile_source(src, name))).encode("utf-8") + b"\0")
    got = h.hexdigest()[:16]
    assert GOLDEN.get(pvmcache.PVMC_ABI) == got, (
        "el compilador genera otro código (hash %s): sube PVMC_ABI en cpu/pvmcache.py y "
        "añade el hash nuevo a GOLDEN" % got)


_CROSS = r"""
import hashlib, json, struct, sys
sys.path.insert(0, sys.argv[1])
from pyos.kernel.cpu.isa import Code
from pyos.kernel.cpu import pvmcache
from pyos.kernel.cpu.compiler import compile_source
blob = open(sys.argv[2], "rb").read()
srcs = json.load(open(sys.argv[3], encoding="utf-8"))
pb = pvmcache.Prebuilt.parse(lambda o, n: blob[o:o + n], len(blob))
bad = []
for path, src in sorted(srcs.items()):
    got = pb.get(hashlib.sha256(src.encode("utf-8")).hexdigest())
    if got is None or canon(got) != canon(compile_source(src, path)):
        bad.append(path)
print(json.dumps({"n": len(srcs), "bad": bad, "version": sys.version.split()[0]}))
"""
_CROSS = _CROSS.replace("blob = open", _CANON + "blob = open", 1)


@pytest.mark.skipif(sys.version_info < (3, 8), reason="se lanza desde el host (3.8+) contra 3.6")
@pytest.mark.skipif(not os.path.exists(PY36), reason="sin CPython 3.6 (variable PY36)")
def test_pvmcode_del_host_es_lo_que_compila_36(tmp_path, sysfiles):
    """El host construye pvmcode; el kernel de UEFI corre en 3.6. Deben ser el mismo Code: las
    fuentes del sistema y el corpus (con los casos de numeración de líneas)."""
    srcs = dict((p, d.decode("utf-8")) for p, d in sysfiles.items() if p.endswith(".py"))
    srcs.update(corpus())
    blob = pvmcache.build(dict((p, s.encode("utf-8")) for p, s in srcs.items()), compile_source)
    (tmp_path / "pvmcode").write_bytes(blob)
    (tmp_path / "srcs.json").write_text(json.dumps(srcs), "utf-8")
    (tmp_path / "cross.py").write_text(_CROSS, "utf-8")
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    shim = os.environ.get("PY36PATH")
    if shim:
        env["PYTHONPATH"] = shim
    out = subprocess.run([PY36, str(tmp_path / "cross.py"), str(ROOT),
                          str(tmp_path / "pvmcode"),
                          str(tmp_path / "srcs.json")],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=600)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")[-2000:]
    res = json.loads(out.stdout.decode("utf-8").strip().splitlines()[-1])
    assert res["version"].startswith("3.6")
    assert res["n"] == len(srcs) and res["bad"] == []


# ------------------------------------------------------------------ lo que no se usa
def _one(src=b"x = 1\nprint(x)\n", path="/bin/x.py"):
    return pvmcache.build({path: src}, compile_source), hashlib.sha256(src).hexdigest()


def _rebuild(entry_obj):
    """pvmcode de una sola entrada con el contenido que se quiera (para casos malformados)."""
    data = zlib.compress(marshal.dumps(entry_obj, 4), 9)
    key = "ab" * 32
    head = ("PYOS-PVMC %d\n1\n%s 0 %d\n" % (pvmcache.PVMC_ABI, key, len(data))).encode("ascii")
    return head + data, key


def test_abi_o_cabecera_distintos_no_se_usan():
    blob, _ = _one()
    bad = blob.replace(b"PYOS-PVMC %d" % pvmcache.PVMC_ABI, b"PYOS-PVMC 999", 1)
    with pytest.raises(ValueError, match="ABI"):
        _prebuilt(bad)
    with pytest.raises(ValueError):
        _prebuilt(b"no es esto\n")
    with pytest.raises(ValueError, match="fuera"):
        _prebuilt(blob[:-5])                     # la entrada se sale del fichero


def test_entrada_danada_se_ignora_y_no_se_reintenta():
    blob, key = _one()
    pb = _prebuilt(blob)
    off, n = pb.index[key]
    i = pb.base + off + n // 2
    pb2 = _prebuilt(blob[:i] + bytes([blob[i] ^ 0xFF]) + blob[i + 1:])
    assert pb2.get(key) is None and pb2.rejected == 1
    assert key not in pb2.index and pb2.get(key) is None and pb2.rejected == 1
    assert pb.get(key) is not None and pb.get("00" * 32) is None


def _record(**over):
    c = compile_source("x = 1\n", "/bin/x.py")
    blob = zlib.decompress(pvmcache.encode(c))
    abi, recs = marshal.loads(blob)
    rec = list(recs[-1])
    for k, v in over.items():
        rec[int(k[1:])] = v
    recs[-1] = tuple(rec)
    return (abi, recs)


@pytest.mark.parametrize("entry", [
    "no-tupla",
    (pvmcache.PVMC_ABI, []),                                    # sin módulo
    (pvmcache.PVMC_ABI + 1, []),
    _record(f3=bytes([NUM_OPS])),                               # opcode fuera del ISA
    _record(f5=[]),                                             # líneas que no cuadran
    _record(f2="otra"),                                         # tipo de código
    _record(f8=[1]),                                            # nombres que no son str
    _record(f7=-1),
    _record(f15=1),                                             # is_gen no es bool
    _record(f19=((0, 0, 0),)),                                  # referencia a un código inexistente
    _record(f19=((99, 0, 0),)),
], ids=lambda e: str(e)[:40])
def test_estructura_malformada_se_rechaza(entry):
    blob, key = _rebuild(entry)
    pb = _prebuilt(blob)
    assert pb.get(key) is None and pb.rejected == 1


def test_referencias_solo_a_codigos_anteriores():
    src = b"def f():\n    def g():\n        return 1\n    return g\n"
    c = compile_source(src.decode(), "/bin/x.py")
    abi, recs = marshal.loads(zlib.decompress(pvmcache.encode(c)))
    assert len(recs) == 3 and recs[-1][2] == "module"
    for k, rec in enumerate(recs):
        for i, j, child in rec[19]:
            assert child < k
    back = pvmcache.decode(pvmcache.encode(c))
    assert canon(back) == canon(c)


def test_lo_que_el_formato_no_admite_se_queda_fuera():
    c = compile_source("x = 1\n", "/bin/x.py")
    c.consts.append(frozenset([1]))
    with pytest.raises(pvmcache.Unsupported):
        pvmcache.encode(c)
    blob = pvmcache.build({"/bin/a.py": b"x = (\n", "/bin/b.py": b"y = 2\n"}, compile_source)
    assert len(_prebuilt(blob).index) == 1          # la que no compila no entra


# ------------------------------------------------------------------ kernel
def test_cargador_usa_pvmcode_y_cuenta_aciertos():
    from pyos.kernel.proc.loader import Loader
    src = b"x = 41 + 1\n"
    blob = pvmcache.build({"/bin/x.py": src}, compile_source)
    ld = Loader(clock=lambda: 0.0)
    ld.prebuilt = _prebuilt(blob)
    code = ld.load(src, "/bin/x.py")
    assert ld.hits == 1 and ld.misses == 0 and ld.compile_ms == 0 and ld.prebuilt.hits == 1
    assert ld.load(src, "/bin/x.py") is code and ld.prebuilt.hits == 1   # ya en memoria
    other = b"x = 2\n"
    ld.load(other, "/bin/y.py")
    assert ld.misses == 1


MEM = 16 << 20


def _boot(path, steps):
    from pyos.__main__ import run_machine
    from pyos.hal.emulated import ScriptConsole
    con = ScriptConsole(steps, timeout=60)
    rc = run_machine(path, MEM, lambda: con, max_reboots=1)
    return rc, con.transcript


def test_el_sistema_arranca_usando_pvmcode(tmp_path):
    from pyos.boot import firmware
    p = str(tmp_path / "pyos.img")
    mkimage.build(p, size_mb=8)
    rc, out = _boot(p, ["cat /proc/stat", "halt"])
    assert rc == firmware.EXIT_HALT
    assert "programas precompilados" in out
    line = [l for l in out.splitlines() if l.startswith("pvmcode ")][0]
    hits, total = map(int, line.split()[1].split("/"))
    assert hits >= 3 and total > 100            # init, sh, cat... sin compilar


@pytest.mark.parametrize("bad", [b"basura\n", None])
def test_sin_pvmcode_valido_arranca_compilando(tmp_path, monkeypatch, bad):
    from pyos.boot import firmware
    if bad is None:                              # entradas de otra fuente: no casan con nada
        monkeypatch.setattr(mkimage, "build_pvmcode", lambda files: pvmcache.build(
            {"/bin/otro.py": b"x = 1\n"}, compile_source))
    else:
        monkeypatch.setattr(mkimage, "build_pvmcode", lambda files: bad)
    p = str(tmp_path / "pyos.img")
    mkimage.build(p, size_mb=8)
    rc, out = _boot(p, ["echo sigue-vivo", "cat /proc/stat", "halt"])
    assert rc == firmware.EXIT_HALT and "sigue-vivo" in out
    line = [l for l in out.splitlines() if l.startswith("pvmcode ")][0]
    assert line.split()[1].startswith("0/")
    if bad is not None:
        assert "pvmcode: no se usa" in out
