"""Compilación incremental (2.0): el resultado es byte a byte el del compilador anterior
(copia congelada en tests/ref/compiler_ref.py), los errores son los mismos, y el trabajo se
reparte en pasos pequeños."""
import glob
import os
import time

import pytest

from pyos.kernel.cpu.compiler import CompileError, compile_incremental, compile_source
from pyos.kernel.cpu.isa import Code
from tests.ref.compiler_ref import CompileError as RefCompileError
from tests.ref import compiler_ref as _ref


def ref_compile(src, f):
    """El compilador de referencia sobre el árbol con la numeración de 3.6 (2.1: el compilador
    actual renumera en 3.8+ para dar lo mismo que en UEFI; esa es la única diferencia)."""
    import ast
    from pyos.kernel.cpu.compiler import _NEW_AST, _lines_as_36
    try:
        tree = ast.parse(src, f)
    except SyntaxError as e:
        raise RefCompileError(f, e.lineno, "error de sintaxis: %s" % e.msg)
    if _NEW_AST:
        _lines_as_36(tree, src)
    return _ref.Compiler(f).compile_module(tree, _ref.ScopeBuilder(f).build(tree))

ROOT = os.path.join(os.path.dirname(__file__), "..")


def dump(c, out):
    """Todo lo que define un Code de la PVM, recursivamente (lo que ejecuta la VM)."""
    out.append(repr((c.name, c.kind, c.nlocals, c.varnames, c.cellvars, c.freevars, c.argcount,
                     c.kwonly, c.vararg, c.kwarg, c.is_gen, c.cell_of_arg, c.firstline, c.simple,
                     c.filename)))
    out.append(repr(list(zip(c.ops, [a if not isinstance(a, Code) else "<code>" for a in c.args],
                             c.lines))))
    for k in c.consts if hasattr(c, "consts") else ():
        if isinstance(k, Code):
            dump(k, out)
    for a in c.args:
        if isinstance(a, Code):
            dump(a, out)
        elif isinstance(a, tuple):
            for x in a:
                if isinstance(x, Code):
                    dump(x, out)
    return out


def run_steps(gen):
    steps = 0
    try:
        while True:
            next(gen)
            steps += 1
    except StopIteration as e:
        return e.value, steps


def _sources():
    files = glob.glob(os.path.join(ROOT, "pyos", "userland", "**", "*.py"), recursive=True)
    files += glob.glob(os.path.join(ROOT, "pyos", "packages", "**", "*.py"), recursive=True)
    out = [(f, open(f, encoding="utf-8").read()) for f in sorted(files)]
    from tests import pvm_cases
    for name, src in getattr(pvm_cases, "CASES", {}).items() if isinstance(
            getattr(pvm_cases, "CASES", None), dict) else ():
        out.append(("<case %s>" % name, src))
    parts = ["def f%d(a, b=2):\n    return [a * b + i for i in range(a)]\n" % i for i in range(1500)]
    out.append(("/synth.py", "".join(parts)))
    cls = ["class Big(object):\n"] + [
        "    def m%d(self, a):\n        try:\n            return a * %d\n        except E as e:\n"
        "            raise\n        finally:\n            x = [y for y in a if y]\n" % (i, i)
        for i in range(600)]
    out.append(("/bigclass.py", "".join(cls)))
    return out


SOURCES = _sources()


def test_identico_byte_a_byte_al_compilador_anterior():
    n = 0
    for f, src in SOURCES:
        ref = dump(ref_compile(src, f), [])
        inc, steps = run_steps(compile_incremental(src, f))
        assert dump(inc, []) == ref, f
        assert dump(compile_source(src, f), []) == ref, f
        n += 1
    assert n > 60


ERRORS = [
    "import os\n",
    "from x import y\n",
    "def f():\n    nonlocal q\n",
    "return 1\n",
    "break\n",
    "x = 1\nfor i in y:\n    pass\ncontinue\n",
    "class A(metaclass=M):\n    pass\n",
    "async def f():\n    pass\n",
    "def f():\n    await x\n",
    "x := 1\n" if False else "(x := 1)\n",
    "a, *b, *c = d\n",
    "def f():\n    x = 1\n    def g():\n        del x\n",
    "def f(\n",
    "x = (1,\n" + "y = 2\n" * 200,
    "def ok():\n    return 1\n" * 400 + "yield 1\n",
    "def ok():\n    return 1\n" * 400 + "class A(metaclass=M):\n    pass\n",
]


@pytest.mark.parametrize("src", ERRORS, ids=[str(i) for i in range(len(ERRORS))])
def test_mismos_errores_que_el_compilador_anterior(src):
    try:
        ref_compile(src, "/e.py")
        ref = None
    except RefCompileError as e:
        ref = (e.lineno, e.msg)
    try:
        run_steps(compile_incremental(src, "/e.py"))
        got = None
    except CompileError as e:
        got = (e.lineno, e.msg)
    assert got == ref


def test_algo_abierto_mas_alla_del_tope_es_toobig_con_pista():
    """Un paréntesis sin cerrar seguido de mucho código no se puede distinguir de una sentencia
    válida gigante sin analizarlo todo de una vez: se rechaza por tamaño, con el error como
    pista. El compilador anterior daba el error de sintaxis (el programa falla igual)."""
    from pyos.kernel.cpu.chunkparse import TooBig
    src = "x = [\n" + "1,\n" * 9000              # lista válida que nunca se cierra
    with pytest.raises(TooBig) as e:
        run_steps(compile_incremental(src, "/e.py"))
    assert "error de sintaxis en la línea" in str(e.value)
    assert "never closed" in str(e.value) or "EOF" in str(e.value)
    with pytest.raises(RefCompileError):
        ref_compile(src, "/e.py")


def test_el_trabajo_se_reparte_en_pasos_pequenos():
    """LOOK entero: el paso más largo es una fracción pequeña de compilarlo de una vez."""
    import gc
    srcs = [(f, open(f, encoding="utf-8").read())
            for f in sorted(glob.glob(os.path.join(ROOT, "pyos", "packages", "look", "lib", "look", "*.py")))]
    gc.collect()
    gc.disable()                      # las pausas del recolector no son de la compilación
    try:
        t0 = time.perf_counter()
        for f, src in srcs:
            compile_source(src, f)
        whole = time.perf_counter() - t0
        worst = 0.0
        for f, src in srcs:
            g = compile_incremental(src, f)
            t = time.perf_counter()
            try:
                while True:
                    next(g)
                    now = time.perf_counter()
                    worst = max(worst, now - t)
                    t = now
            except StopIteration:
                worst = max(worst, time.perf_counter() - t)
    finally:
        gc.enable()
    assert worst < whole / 10, (worst, whole)


def test_abandonar_a_medias_no_deja_nada():
    """Cancelar (no seguir el generador) no publica nada ni altera otra compilación."""
    f, src = SOURCES[-1]
    ref = dump(ref_compile(src, f), [])
    g = compile_incremental(src, f)
    for _ in range(500):
        next(g)
    g.close()                          # cancelada
    inc, _ = run_steps(compile_incremental(src, f))
    assert dump(inc, []) == ref
    # dos compilaciones entrelazadas paso a paso: cada una da su resultado exacto
    f2, src2 = SOURCES[-2]
    a, b = compile_incremental(src, f), compile_incremental(src2, f2)
    res = {}
    while len(res) < 2:
        for key, gen in (("a", a), ("b", b)):
            if key in res:
                continue
            try:
                next(gen)
            except StopIteration as e:
                res[key] = e.value
    assert dump(res["a"], []) == ref and dump(res["b"], []) == dump(ref_compile(src2, f2), [])
