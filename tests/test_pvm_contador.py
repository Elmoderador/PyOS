"""4.0.0, fase 0: el contador de instrucciones de la PVM (`PVM.icount`) y la apropiación.

Hasta la 3.1.0, lo ejecutado en una llamada a `_exec` que acababa en excepción se perdía:
  - una syscall (`_Trap`) o el final del programa (`_Done`) no sumaban su última rodaja: un
    programa que acababa en una sola rodaja contaba 0 instrucciones;
  - una excepción del programa capturada por él mismo reiniciaba la cuenta de la rodaja: un
    bucle `try: raise ... except: ...` no agotaba nunca el presupuesto, `run()` no volvía y el
    sistema entero (una CPU) se quedaba congelado.
Estas pruebas fallan con el código de la 3.1.0 (la del bucle, colgándose)."""
import threading

import pytest

from pyos.kernel.cpu.compiler import compile_source
from pyos.kernel.cpu.vm import PVM, Frame, SyscallGate, R_BUDGET, R_ERROR, R_EXIT, R_SYSCALL
from pyos.kernel.proc.loader import build_builtins


def vm_de(src):
    g = {}
    gate = SyscallGate(1)
    g["syscall"] = gate
    vm = PVM(build_builtins(), gate)
    vm.frames.append(Frame(compile_source(src, "<t>"), g))
    return vm, g


def hasta_el_final(src, rodaja, max_rodajas=10 ** 6):
    """Ejecuta con rodajas de `rodaja` instrucciones; las syscalls devuelven 7. -> (icount, códigos)"""
    vm, g = vm_de(src)
    codigos = []
    for _ in range(max_rodajas):
        code, val = vm.run(rodaja)
        codigos.append(code)
        if code == R_SYSCALL:
            vm.resume_with(7)
        elif code in (R_EXIT, R_ERROR):
            return vm.icount, codigos, g
    raise AssertionError("no terminó")


PROGRAMAS = {
    "bucle": "t = 0\nfor i in range(3000):\n    t += i\n",
    "syscalls": "t = 0\nfor i in range(400):\n    t += syscall(1, i) + i * 2\n",
    "excepciones": ("n = 0\nfor i in range(500):\n    try:\n        raise ValueError(i)\n"
                    "    except ValueError:\n        n += 1\n"),
    "funciones": "def f(x):\n    return x * 2 + 1\nt = 0\nfor i in range(800):\n    t = f(t) % 9973\n",
}


@pytest.mark.parametrize("nombre", sorted(PROGRAMAS))
def test_la_cuenta_no_depende_del_tamano_de_la_rodaja(nombre):
    """El mismo programa ejecuta las mismas instrucciones, en una rodaja o en mil."""
    src = PROGRAMAS[nombre]
    cuentas = {r: hasta_el_final(src, r)[0] for r in (10 ** 7, 997, 50, 3)}
    assert len(set(cuentas.values())) == 1, cuentas
    assert cuentas[3] > 0


def test_un_programa_de_una_sola_rodaja_cuenta_sus_instrucciones():
    n, codigos, g = hasta_el_final("x = 1\ny = x + 2\n", 10 ** 6)
    assert codigos == [R_EXIT] and n > 0 and g["y"] == 3


def test_las_instrucciones_antes_de_una_syscall_se_cuentan():
    vm, g = vm_de("a = 1\nb = a + 1\nc = b + 1\nr = syscall(5)\n")
    code, val = vm.run(10 ** 6)
    assert code == R_SYSCALL and val == (5,)
    assert vm.icount > 0


def test_un_error_no_capturado_cuenta_lo_ejecutado():
    n, codigos, g = hasta_el_final("a = 1\nb = a + 1\nraise KeyError('x')\n", 10 ** 6)
    assert codigos[-1] == R_ERROR and n > 0


def test_un_bucle_de_excepciones_capturadas_se_expulsa_en_su_rodaja():
    """El ataque de la 3.1.0: antes, run(300) no volvía nunca."""
    vm, g = vm_de("n = 0\nwhile True:\n    try:\n        raise ValueError()\n"
                  "    except ValueError:\n        n += 1\n")
    res = []
    th = threading.Thread(target=lambda: res.append([vm.run(300) for _ in range(5)]), daemon=True)
    th.start()
    th.join(10)
    assert res, "run() no devolvió el control: la apropiación no funciona"
    assert all(code == R_BUDGET for code, _ in res[0])
    assert 5 * 300 <= vm.icount < 5 * 300 + 5 * 40          # cada rodaja, su presupuesto
    assert 0 < g["n"] < 200


def test_el_banco_de_la_pvm_mide_instrucciones():
    from tests import pvm_bench
    for nombre, src in pvm_bench.PROGRAMS.items():
        n, dt = pvm_bench.run(src)
        assert n > 100000, (nombre, n)


# ------------------------------------------------------------------ en el sistema
def test_el_bucle_de_excepciones_no_congela_el_sistema_y_la_cuota_lo_mata():
    from tests.secbench import _image
    from tests.sysfuzz import add_files
    from tests.test_sec import boot
    img = _image()
    add_files(img, {"/bin/excbucle.py": (b"def main(argv):\n    n = 0\n    while True:\n"
                                         b"        try:\n            raise ValueError(n)\n"
                                         b"        except ValueError:\n            n += 1\n")})
    out = boot(img, ["ulimit -t 1", "excbucle", "echo VIVO", "halt"], timeout=120)
    assert "agotó su límite de CPU (1 s)" in out
    assert "VIVO" in out.split("excbucle", 1)[1]
