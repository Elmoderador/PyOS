# PyOS 4.0.0 — Fase 0: base técnica y correcciones

Estado: **implementada y validada en la máquina emulada**. Falta la medida en QEMU+OVMF (en el
equipo del propietario) del efecto de la corrección del contador sobre el sondeo del hardware.

## 1. Contador de instrucciones de la PVM (`kernel/cpu/vm.py`)

**Defecto (3.1.0 y anteriores).** `PVM._run` solo sumaba lo que devolvía `_exec`. Si `_exec`
terminaba con una excepción, lo ejecutado en esa llamada se perdía:

| Ruta | Efecto en la 3.1.0 |
|---|---|
| `_Done` (fin del programa) | Un programa que acababa en una sola rodaja contaba 0 instrucciones |
| `_Trap` (syscall) | Las instrucciones antes de cada syscall no se contaban: el ejecutor sumaba solo `SYSCALL_COST` (32) por syscall, así que sondeaba las interrupciones mucho más tarde de lo previsto en procesos que alternan cálculo y syscalls; `/proc/stat` y `pvm_bench.py` daban cifras falsas |
| Excepción del programa capturada por él mismo | La cuenta de la rodaja volvía al valor anterior: **un bucle `try: raise … except: …` no agotaba nunca el presupuesto, `run()` no volvía y el sistema entero (una sola CPU) se congelaba**. Lo podía provocar cualquier usuario sin privilegios |
| Excepción no capturada | Lo ejecutado en la última llamada no se contaba |

Comprobado antes de corregir: con `run(300)`, el bucle de excepciones dio 566 528 vueltas en 5 s
sin devolver el control, con `icount = 0`.

**Corrección.** `_exec` deja lo ejecutado en `self._partial` antes de propagar cualquier
excepción, y `_run` lo recoge en las cuatro rutas. Después de deshacer una excepción capturada,
`_run` comprueba el presupuesto antes de volver a entrar en `_exec`.

La cuota de CPU (`ulimit -t`) nunca se pudo eludir por este defecto: se mide en ticks del
temporizador, no en instrucciones. Lo que fallaba es que el temporizador no llegaba a sondearse.

## 2. `httpd` sin `net.admin`

`httpd` tenía `net.admin` solo para escuchar en el puerto 80, y esa capacidad también permite
`net_config` (syscall 65): un `httpd` comprometido podía reconfigurar la red.

- Capacidad nueva `net.bind`: escuchar en puertos < 1024 y nada más. `net.admin` la sigue
  incluyendo (compatibilidad).
- `httpd` (`/lib/pyos/services`) pasa a `caps=net.bind`. authd la tiene para poder concederla
  con `elevar -c net.bind`.
- Ficheros: `kernel/caps.py`, `kernel/syscalls.py` (bind), `userland/lib/pyos/services`,
  `userland/lib/caps.py`, `userland/sbin/authd.py` (texto de la capacidad), `docs/SDK.md`.

## 3. Banco de la PVM y banco de sistema

- `tests/pvm_bench.py`: mide con el contador corregido; cada carga se repite (3 por defecto) y
  se imprime mediana, mínimo y máximo; se para si las instrucciones cambian entre repeticiones.
- `tests/bench_sistema.py` (nuevo): arranca la máquina emulada hasta el escritorio y anota el
  tiempo de LOOK, el tiempo real, los sondeos de interrupciones y las instrucciones.

## 4. Pruebas

| Prueba | Qué comprueba |
|---|---|
| `tests/test_pvm_contador.py` (nuevo, 10) | Misma cuenta con rodajas de 10⁷, 997, 50 y 3 (bucle, syscalls, excepciones, funciones); programa de una rodaja; instrucciones antes de una syscall; error no capturado; el bucle de excepciones se expulsa en su presupuesto; el banco mide; en el sistema, el bucle no congela y `ulimit -t 1` lo mata |
| `tests/test_v3_sesiones.py::test_net_bind_…` (nueva) | Con `net.bind`, escuchar en el 80 funciona y `net_config` se deniega; `httpd` corre con `net.bind` y sin `net.admin` |

Con el `vm.py` de la 3.1.0, las 9 pruebas de la PVM de `test_pvm_contador.py` fallan (la de
sistema no se ejecutó: se habría colgado).

Pruebas de regresión ejecutadas tras la corrección (161 pasadas, 1 omitida por no haber
CPython 3.6): `test_quota`, `test_preempt_syscalls`, `test_nice`, `test_ticks`, `test_pvm`,
`test_pvmcache`, `test_pvm_contador`, `test_caps`, `test_v3_servicios`, `test_v3_sesiones`,
`test_sec`, `test_proc_contracts`, `test_kernel_arch`, `test_deadline`, `test_poll`,
`test_jobs`.

Suite completa con la Fase 0: **881 pasan, 3 omitidas, 1 falla** (39 min 37 s). La que falló,
`test_sdk::test_la_tabla_de_syscalls_del_sdk_esta_al_dia`, fue culpa de esta fase: la fila de
`bind` de `docs/SDK.md` se había editado a mano y esa tabla se genera con `pyos.tools.sdk`. Se
dejó la fila generada y la nota de `net.bind` pasó a la tabla de capacidades; `test_sdk` pasa.

## 5. Medidas (antes y después, mismas condiciones)

Máquina emulada sobre CPython 3.13 del anfitrión, mismo equipo, sin carga en paralelo. No son
cifras de UEFI.

`tests/bench_sistema.py` (arranque hasta el escritorio de LOOK):

| Métrica | 3.1.0 (3 rep.) | Fase 0 (5 rep.) |
|---|---|---|
| LOOK listo, ms del reloj de la máquina: mediana (mín.–máx.) | 40 (39–43) | 41 (33–51) |
| Tiempo real hasta el escritorio, s | 0,87 (0,86–0,87) | 0,87 (0,86–0,92) |
| Sondeos de interrupciones | 719 (708–727) | 739 (725–771) |
| Instrucciones PVM contadas | 24 623 (24 129–25 860; cuenta de menos) | 60 172 (60 172–60 172) |

`tests/pvm_bench.py` (CPython 3.13, 3 repeticiones):

| Carga | 3.1.0 | Fase 0 |
|---|---|---|
| bucles | 0 instr. (falso), 0,233 s | 885 015 instr., 0,218 s, 4 060 kinstr/s (4 049–4 084) |
| llamadas | 1 000 000 instr. (falso), 0,286 s | 1 140 015 instr., 0,269 s, 4 235 kinstr/s (3 904–4 339) |
| objetos | 2 instr. (falso), 0,200 s | 634 231 instr., 0,202 s, 3 144 kinstr/s (3 077–3 196) |
| cadenas | 0 instr. (falso), 0,153 s | 594 016 instr., 0,159 s, 3 746 kinstr/s (3 628–3 847) |
| Total | 0,872 s | 0,848 s |

Lectura: el tiempo de la PVM no cambia; la cuenta pasa a ser exacta y repetible. Los sondeos
suben ~3 % en la máquina emulada, dentro de la variación. En UEFI cada sondeo toca el
temporizador ACPI, el i8042, la UART y la NIC: hay que medir en QEMU si el arranque de LOOK
cambia (`tests/uefi_smoke.py`, en el equipo del propietario).

## 6. Pendiente

- Medida en QEMU+OVMF del arranque de LOOK con la corrección.
- Prueba con CPython 3.6 (`test_pvmcache::test_pvmcode_del_host_es_lo_que_compila_36`), que
  necesita la variable `PY36`.
