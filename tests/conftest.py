"""Configuración común de pytest.

PYOS_KCOV=1: cobertura real del kernel ARRANCADO. El kernel se importa desde la imagen
(bootloader.ImageImporter) con nombres "pyos-image:/...", que coverage no relaciona con el
código fuente. Con esta variable, cada módulo de la imagen se compila con su ruta real en
pyos/kernel/, pero solo si su texto es idéntico al del fichero (si no, se deja como está).
Uso:  PYOS_KCOV=1 python3 -m coverage run --source=pyos -m pytest
"""
import os
from pathlib import Path

if os.environ.get("PYOS_KCOV"):
    import linecache

    from pyos.hal import emulated

    KERNEL_SRC = Path(__file__).resolve().parent.parent / "pyos" / "kernel"

    def _kcov_hook(module, cand, src, run):
        real = KERNEL_SRC / cand
        if real.is_file() and real.read_text(encoding="utf-8") == src:
            path = str(real)
            linecache.cache[path] = (len(src), None, src.splitlines(True), path)
            module.__file__ = path
            exec(compile(src, path, "exec"), module.__dict__)
        else:
            run()

    emulated.Machine.kernel_loader_hook = staticmethod(_kcov_hook)
