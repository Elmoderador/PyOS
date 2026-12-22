"""Análisis sintáctico por trozos (cpu/chunkparse.py): el árbol debe ser EXACTAMENTE el de
ast.parse del fichero entero (tipos, valores y posiciones), y los programas que fallan deben
seguir fallando al cargar."""
import ast
import glob
import os
import random

import pytest

import pyos.kernel.cpu.chunkparse as cp
from pyos.kernel.cpu.compiler import _run

ROOT = os.path.join(os.path.dirname(__file__), "..")


def _dump(tree):
    return ast.dump(tree, include_attributes=True)


def _chunked(src, target, max_atomic=cp.MAX_ATOMIC):
    return _run(cp.gparse(src, "<t>", target=target, max_atomic=max_atomic))


def _corpus():
    files = glob.glob(os.path.join(ROOT, "pyos", "**", "*.py"), recursive=True)
    files += glob.glob(os.path.join(ROOT, "tests", "*.py"))
    # pyos/locale/fuentes: traducciones (una lista enorme por fichero) que solo lee la herramienta
    # i18n en el anfitrión; no van a la imagen ni las compila la PVM
    files = [f for f in files if os.sep + os.path.join("locale", "fuentes") + os.sep not in f]
    out = []
    for f in sorted(files):
        src = open(f, encoding="utf-8").read()
        try:
            ref = _dump(ast.parse(src, "<t>"))
        except SyntaxError:
            continue
        out.append((f, src, ref))
    return out


CORPUS = _corpus()


@pytest.mark.parametrize("target", [1, 700, cp.CHUNK_TARGET])
def test_arbol_identico_en_todo_el_codigo_del_repositorio(target):
    checked = 0
    for f, src, ref in CORPUS:
        try:
            got = _dump(_chunked(src, target))
        except cp.TooBig:
            assert "/kernel/" in f, f           # solo dos ficheros del kernel, no de usuario
            continue
        assert got == ref, f
        checked += 1
    assert checked > 150


def test_arbol_identico_renumerando_en_vez_de_rellenar(monkeypatch):
    monkeypatch.setattr(cp, "PAD_MAX", 0)
    for f, src, ref in CORPUS[::4]:
        try:
            assert _dump(_chunked(src, 1)) == ref, f
        except cp.TooBig:
            pass


TRICKY = [
    # líneas en columna 0 dentro de cadenas y paréntesis
    'x = """\ndef f():\n    pass\n"""\ny = 1\n',
    "x = [\n1,\n2,\n]\nz = (\n'a'\n'b')\n",
    "s = '''\nclass A:\n'''\nclass B:\n    '''doc\nclass C:\n'''\n    x = 1\n",
    # continuación con barra invertida (en 3.6, 'x = 1 \\' solo se acepta)
    "x = 1 \\\n+ 2\ny = 3 \\\n\nz = 4\n",
    # decoradores de varias líneas y cabeceras partidas
    "@dec(\n  1,\n)\n@other\ndef f(a,\n      b=(1,\n2)):\n    return a\n",
    "class A(\n    object):\n    @staticmethod\n    def m(x):\n        return x\n    y = 2\n",
    # cláusulas en la misma columna
    "if a:\n    x = 1\nelif b:\n    x = 2\nelse:\n    x = 3\n",
    "try:\n    x = 1\nexcept E as e:\n    x = 2\nelse:\n    x = 3\nfinally:\n    x = 4\n",
    "for i in r:\n    pass\nelse:\n    pass\nwhile x:\n    pass\nelse:\n    y = 1\n",
    "elsewhere = 1\nexcepted = 2\nfinally_ = 3\n",
    # comentarios con cualquier sangría, líneas en blanco, punto y coma, sin salto final
    "def f():\n# columna 0\n    x = 1\n\n        # muy dentro\n    return x; y = 2\nz = 3",
    # tabuladores
    "class T:\n\tdef m(self):\n\t\treturn 1\n\tx = 2\n",
    # CRLF y CR sueltos, dentro y fuera de cadenas
    "x = 1\r\ny = '''a\r\nb'''\r\nz = 3\rw = 4\r\n",
    # cuerpo de una línea seguido de más sentencias
    "class A: pass\nclass B: x = 1\ndef f(): return 2\ng = 3\n",
    # docstrings con texto sin sangría
    'class A:\n    def m(self):\n        """doc\nsin sangria\n        """\n        return 1\n',
    # unicode y números
    "nombre = 'ñandú'\nπ = 3.14\nx = 0x1F + 1_000 + 1e-3j\n",
    # async (en 3.6 'await' solo es palabra clave dentro de async def)
    "async def f():\n    await x\n    return 1\nawait_ = 2\n",
    # lambdas, comprensiones y f-strings de varias líneas
    "f = lambda x: (x,\n1)\ny = [i for i in (\n1, 2)]\nz = f'{x}' f'''\n{y}'''\n",
]


@pytest.mark.parametrize("src", TRICKY)
@pytest.mark.parametrize("target", [1, 8, 64])
def test_casos_dificiles(src, target):
    ref = _dump(ast.parse(src, "<t>"))
    sep = "" if src.endswith("\n") or src.endswith("\r") else "\n"
    big = src + sep + "\n".join("v%d = %d" % (i, i) for i in range(40)) + "\n"   # varios trozos
    assert _dump(_chunked(src, target)) == ref
    assert _dump(_chunked(big, target)) == _dump(ast.parse(big, "<t>"))


def test_clase_grande_se_parte_por_dentro():
    src = "class Big(object):\n" + "".join(
        "    def m%d(self, a):\n        if a > %d:\n            return a\n        return [a] * 3\n"
        % (i, i) for i in range(400))
    sizes = []
    orig = cp._Parser._parse

    def spy(self, a, b, indent):
        sizes.append(self._size(a, b))
        return orig(self, a, b, indent)
    cp._Parser._parse, saved = spy, orig
    try:
        tree = _chunked(src, 2048)
    finally:
        cp._Parser._parse = saved
    assert _dump(tree) == _dump(ast.parse(src, "<t>"))
    assert len(src) > 30000 and max(sizes) < 4096          # nunca la clase entera de una vez


@pytest.mark.parametrize("src", ["x = 1\0\n" + "y = 2\n" * 2000,
                                 "from __future__ import barry_as_FLUFL\n" + "x = 1\n" * 100])
def test_casos_que_se_analizan_enteros(src):
    try:
        ref = ("ok", _dump(ast.parse(src, "<t>")))
    except (SyntaxError, ValueError) as e:
        ref = (type(e).__name__, str(e))
    try:
        got = ("ok", _dump(_chunked(src, 64, max_atomic=1 << 20)))
    except (SyntaxError, ValueError) as e:
        got = (type(e).__name__, str(e))
    assert got == ref


def test_sentencia_indivisible_mayor_que_el_tope():
    src = "x = [\n" + "1,\n" * 9000 + "]\ny = 2\n"
    with pytest.raises(cp.TooBig):
        _chunked(src, 2048, max_atomic=16384)
    assert _dump(_chunked(src, 2048, max_atomic=1 << 20)) == _dump(ast.parse(src, "<t>"))


def _outcome(fn):
    try:
        return ("ok", _dump(fn()))
    except SyntaxError as e:
        return ("syntax", e.lineno, e.msg)
    except cp.TooBig:
        return ("toobig",)


def test_mutaciones_los_mismos_programas_fallan():
    """Programas reales con fallos inyectados: el troceado acepta exactamente los mismos y,
    salvo casos acotados (ver chunkparse), da el mismo error en la misma línea."""
    files = sorted(glob.glob(os.path.join(ROOT, "pyos", "packages", "look", "lib", "look", "*.py")))
    srcs = [open(f, encoding="utf-8").read() for f in files]
    toks = ["(", ")", "[", "]", ":", "'''", '"""', "'", "\\\n", "\n", "    ", "\t", "def ",
            "class ", "@x\n", "else:", "if x", ",", "=", "#", "\n\n"]
    rnd = random.Random(12345)
    same = differ = toobig = 0
    for _ in range(150):
        src = rnd.choice(srcs)
        for _ in range(rnd.randint(1, 3)):
            pos = rnd.randrange(len(src))
            if rnd.random() < 0.5:
                src = src[:pos] + src[pos + rnd.randint(1, 4):]
            else:
                src = src[:pos] + rnd.choice(toks) + src[pos:]
        a = _outcome(lambda: ast.parse(src, "<t>"))
        b = _outcome(lambda: _chunked(src, cp.CHUNK_TARGET))
        if b[0] == "toobig":
            assert a[0] != "ok"                 # nunca se rechaza un programa válido
            toobig += 1
            try:
                _chunked(src, cp.CHUNK_TARGET)
            except cp.TooBig as e:              # y la pista lleva el error de sintaxis
                assert "error de sintaxis en la línea" in str(e) or e.size > cp.MAX_ATOMIC
        elif a == b:
            same += 1
        else:
            assert a[0] != "ok" and b[0] != "ok", (a, b)    # válido <=> válido
            differ += 1
    # Mismo resultado en la gran mayoría. El resto son programas inválidos con otro texto de
    # error: TooBig (algo abierto más allá del tope) o, en 3.10+, un error de tokenizador
    # mucho más adelante que el analizador entero habría preferido.
    # 5.0.0: el corpus son las fuentes de LOOK, que cambian con cada versión; con las de la 5.0
    # salen 6 casos con otra línea de error (todos cadenas sin cerrar o paréntesis cruzados: los
    # casos acotados de chunkparse). Lo que no se relaja: válido <=> válido (arriba).
    assert same >= 120 and differ <= 8, (same, differ, toobig)
