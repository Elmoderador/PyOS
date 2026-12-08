"""Reglas de estructura del kernel 2.0 (ARCHITECTURE_V2.md §3.1).

El grafo de `import` se calcula con `ast` sobre el código fuente, igual que en la auditoría,
e incluye los `import` hechos dentro de funciones: también cuentan como dependencia.
"""
import ast
import os
from pathlib import Path

KERNEL = Path(__file__).resolve().parent.parent / "pyos" / "kernel"
PKG = "kernel"

# Subsistemas extraídos de main.py: no pueden conocer la raíz de composición ni la tabla de
# syscalls (dependen de interfaces que se les pasan al construirlos).
SUBSYSTEMS = ("kernel.proc.table", "kernel.proc.signals", "kernel.proc.image",
              "kernel.proc.manager", "kernel.proc.waits", "kernel.proc.executor",
              "kernel.ipc.channels", "kernel.proc.accounting")
FORBIDDEN_FOR_SUBSYSTEMS = ("kernel.main", "kernel.syscalls")


def _modname(path):
    rel = path.relative_to(KERNEL).with_suffix("")
    parts = [PKG] + list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _resolve(mod, is_pkg, level, name):
    base = mod.split(".") if is_pkg else mod.split(".")[:-1]
    if level > 1:
        base = base[:len(base) - (level - 1)]
    return ".".join(base + ([name] if name else []))


def import_graph():
    mods = {}
    for path in sorted(KERNEL.rglob("*.py")):
        mods[_modname(path)] = path
    graph = {}
    for mod, path in mods.items():
        is_pkg = path.name == "__init__.py"
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        deps = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level:
                target = _resolve(mod, is_pkg, node.level, node.module)
                for alias in node.names:
                    sub = target + "." + alias.name
                    deps.add(sub if sub in mods else target)
            elif isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("pyoskernel"):
                deps.add(PKG + node.module[len("pyoskernel"):])
        graph[mod] = set(d for d in deps if d in mods and d != mod)
    return graph


def cycles(graph):
    """Componentes fuertemente conexos de más de un nodo (Tarjan, iterativo)."""
    index, low, on, stack, out = {}, {}, set(), [], []
    counter = [0]
    for root in graph:
        if root in index:
            continue
        work = [(root, iter(sorted(graph[root])))]
        index[root] = low[root] = counter[0]
        counter[0] += 1
        stack.append(root)
        on.add(root)
        while work:
            node, it = work[-1]
            for nxt in it:
                if nxt not in index:
                    index[nxt] = low[nxt] = counter[0]
                    counter[0] += 1
                    stack.append(nxt)
                    on.add(nxt)
                    work.append((nxt, iter(sorted(graph[nxt]))))
                    break
                if nxt in on:
                    low[node] = min(low[node], index[nxt])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    comp = []
                    while True:
                        w = stack.pop()
                        on.discard(w)
                        comp.append(w)
                        if w == node:
                            break
                    if len(comp) > 1:
                        out.append(sorted(comp))
    return out


def test_el_grafo_de_import_del_kernel_no_tiene_ciclos():
    assert cycles(import_graph()) == []


def test_el_detector_encuentra_ciclos():
    g = {"a": {"b"}, "b": {"c"}, "c": {"a"}, "d": {"a"}}
    assert cycles(g) == [["a", "b", "c"]]


def test_los_subsistemas_no_dependen_de_main_ni_de_syscalls():
    graph = import_graph()

    def reach(start):
        seen, todo = set(), [start]
        while todo:
            m = todo.pop()
            for d in graph.get(m, ()):
                if d not in seen:
                    seen.add(d)
                    todo.append(d)
        return seen

    for sub in SUBSYSTEMS:
        assert sub in graph, "falta el subsistema %s" % sub
        bad = reach(sub) & set(FORBIDDEN_FOR_SUBSYSTEMS)
        assert not bad, "%s depende de %s" % (sub, sorted(bad))


def test_una_sola_fuente_de_version():
    """P2: el paquete toma la versión de pyos/kernel/version.py y nadie más la fija."""
    import re
    from pyos.kernel.version import VERSION
    root = os.path.join(os.path.dirname(__file__), "..")
    toml = open(os.path.join(root, "pyproject.toml"), encoding="utf-8").read()
    assert 'dynamic = ["version"]' in toml
    assert 'version = {attr = "pyos.kernel.version.VERSION"}' in toml
    assert not re.search(r'^version\s*=\s*"', toml, re.M)
    assert re.match(r"^\d+\.\d+\.\d+(-dev)?$", VERSION)     # E1: "-dev" hasta publicar


def test_version_de_look_coincide_con_su_pkginfo():
    root = os.path.join(os.path.dirname(__file__), "..", "pyos", "packages", "look")
    info = dict(l.split(":", 1) for l in open(os.path.join(root, "PKGINFO"), encoding="utf-8").read().splitlines() if ":" in l)
    core = open(os.path.join(root, "lib", "look", "core.py"), encoding="utf-8").read()
    import re
    m = re.search(r'^VERSION = "([^"]+)"', core, re.M)
    assert m and m.group(1) == info["version"].strip()


def test_registro_de_syscalls_declara_version_y_nombres_unicos():
    from pyos.kernel import syscalls as sc
    names = [e[0] for e in sc._TABLE.values()]
    assert len(names) == len(set(names))
    assert set(sc._SINCE) == set(sc._TABLE)
    for num, since in sc._SINCE.items():
        assert since == (1 if num < sc.FIRST_V2 else 2 if num < sc.FIRST_V3 else
                         3 if num < sc.FIRST_V4 else 4)          # 4.0.0: FIRST_V4
    import pytest
    with pytest.raises(RuntimeError):
        sc.syscall(max(sc._TABLE) + 1000, names[0])(lambda k, p: None)
    assert max(sc._TABLE) + 1000 not in sc._TABLE


def test_el_cargador_mide_el_tiempo_de_compilar():
    from pyos.kernel.proc.loader import Loader
    t = [0.0]

    def clock():
        t[0] += 0.25
        return t[0]
    ld = Loader(clock=clock)
    ld.load(b"x = 1\n", "/a.py")
    assert ld.misses == 1 and ld.compile_ms == 250.0
    ld.load(b"x = 1\n", "/a.py")                   # acierto de caché: no compila ni suma
    assert ld.hits == 1 and ld.compile_ms == 250.0
    from pyos.kernel.errors import KError
    import pytest
    with pytest.raises(KError):
        ld.load(b"def (:\n", "/b.py")
    assert ld.compile_ms == 500.0                  # un fallo de compilación también cuenta
    assert Loader().compile_ms == 0.0              # sin reloj no mide


def test_abi_es_el_mayor_since_de_la_tabla():
    from pyos.kernel import syscalls
    assert syscalls.ABI_VERSION == max(syscalls._SINCE.values())
