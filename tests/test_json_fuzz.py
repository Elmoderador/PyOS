"""/lib/json.py: diferencial contra el json de CPython y mutaciones aleatorias. El archivo es
Python corriente (sin syscalls), así que se ejecuta también en el anfitrión."""
import json
import random
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "pyos" / "userland" / "lib" / "json.py"
NS = {"tr": lambda s: s, "trn": lambda n, a, b: a if n == 1 else b}
exec(compile(SRC.read_text(encoding="utf-8"), str(SRC), "exec"), NS)
loads, JsonError = NS["json_loads"], NS["JsonError"]


def rand_value(r, depth=0):
    k = r.randrange(8 if depth < 5 else 5)
    if k == 0:
        return None
    if k == 1:
        return r.random() < 0.5
    if k == 2:
        return r.randrange(-10 ** 12, 10 ** 12)
    if k == 3:
        return round(r.uniform(-1e6, 1e6), r.randrange(6))
    if k == 4:
        return "".join(r.choice('abc ñ"\\/\n\té€\U0001F600') for _ in range(r.randrange(12)))
    if k in (5, 6):
        return [rand_value(r, depth + 1) for _ in range(r.randrange(5))]
    return {rand_value(r, 9) if False else str(r.randrange(100)): rand_value(r, depth + 1)
            for _ in range(r.randrange(5))}


def test_diferencial_con_cpython():
    r = random.Random(2026)
    for _ in range(3000):
        v = rand_value(r)
        for text in (json.dumps(v), json.dumps(v, ensure_ascii=False), json.dumps(v, indent=2)):
            assert loads(text) == json.loads(text)


def test_mutaciones_no_rompen_el_analizador():
    r = random.Random(7)
    base = [json.dumps(rand_value(r)) for _ in range(200)]
    for _ in range(20000):
        s = list(r.choice(base))
        for _ in range(r.randrange(1, 4)):
            op = r.randrange(3)
            i = r.randrange(len(s) + 1)
            if op == 0 and s:
                del s[min(i, len(s) - 1)]
            elif op == 1:
                s.insert(i, r.choice('{}[]",:\\0123456789eE.-+tfnu \x00\x1f'))
            elif s:
                s[min(i, len(s) - 1)] = r.choice('{}[]",:\\x')
        text = "".join(s)
        try:
            mine = loads(text)
        except JsonError:
            mine = JsonError
        try:
            ref = json.loads(text)
        except ValueError:
            ref = JsonError
        if mine is JsonError or ref is JsonError:
            continue                    # rechazos: el nuestro puede ser más estricto
        assert mine == ref or repr(mine) == repr(ref), text


def test_limites():
    import pytest
    with pytest.raises(JsonError):
        loads("[" * 40 + "]" * 40)                       # profundidad
    with pytest.raises(JsonError):
        loads("[" + ",".join(["1"] * 100001) + "]")      # número de valores
    with pytest.raises(JsonError):
        loads('"' + "a" * (2 * 1024 * 1024) + '"')       # tamaño
    with pytest.raises(JsonError):
        loads("1" * 65)
    assert loads('"\\ud83d\\ude00"') == "\U0001F600"


def test_gramatica_estricta():
    import pytest
    for bad in ("+1", "01", ".5", "1.", "1e", "-", "1e+", "--1", "0x10", "1_0", '"\\ud800\\u:de0"x'):
        with pytest.raises(JsonError):
            loads(bad)
    assert loads('"\\ud800\\u0041"') == "\ud800A"
    for ok in ("0", "-0", "1.5e-3", "10E2", "-12.0"):
        assert loads(ok) == json.loads(ok)
