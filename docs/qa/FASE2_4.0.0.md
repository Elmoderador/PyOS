# PyOS 4.0.0 — Fase 2: KCFS (Kernel Crash Failure System)

Estado: **implementado y validado en la máquina emulada** (sección 7). No se ha validado en
QEMU ni en hardware físico.

Arquitectura, clasificación, interfaces, límites y procedimiento de diagnóstico:
`docs/KCFS.md`. Este informe recoge qué se ha hecho, por qué y con qué resultados.

## 1. Resumen

| Cambio | Motivo |
|---|---|
| Módulo `kernel/kcfs.py`: clasificación, informe acotado, pasos aislados, fallos secundarios, protección frente a la reentrada | El pánico de la 3.x era un `print` de dos líneas. Si fallaba la consola, el error salía del kernel como «Triple fault» del firmware |
| **Con LOOK en pantalla, el pánico ahora se ve** | Defecto de la 3.x (abajo): la consola de UEFI está suspendida mientras LOOK tiene la pantalla y el texto del pánico solo salía por la UART. El escritorio se quedaba congelado sin ningún mensaje |
| Clase en cada `KernelPanic` del kernel (`hal`, `memoria`, `init`, `almacenamiento`, `interrupcion`) | Diagnóstico sin leer la pila |
| Un `KError(EIO)` sin atender en el arranque se clasifica como `almacenamiento` y se muestra como `EIO: texto` | En la 3.x, un volumen de sistema dañado al montar salía como `KERNEL PANIC: (5, 'verity: …')` más una traza completa de Python |
| Contador y anillo fijo de oops (IRQ y syscalls); `/proc/kcfs` | Hasta ahora solo quedaban en el registro |
| Sin persistencia en disco | Evaluada: no es segura sobre PyFS (sección 4 de `docs/KCFS.md`) |

### Defecto encontrado y corregido

`gfx.open` pone `console.suspended = True` y la consola de UEFI (`hal/uefi.py`) solo escribe
en la UART mientras está suspendida. `_panic_screen` no la restauraba. Comprobado con el mismo
guion (fallo inyectado en el bucle principal con LOOK dibujando y una consola con la semántica
de la de UEFI):

| Árbol | Código de salida | Texto del pánico en pantalla | En la UART |
|---|---|---|---|
| 3.1.0 | 2 | **no** | sí |
| Fase 2 | 2 | sí | sí |

En la máquina emulada no se veía porque sus consolas no hacen caso de `suspended`. La prueba
usa una consola que sí lo hace.

## 2. Ficheros

| Fichero | Cambio |
|---|---|
| `pyos/kernel/kcfs.py` | Nuevo |
| `pyos/kernel/main.py` | `self.kcfs` en `__init__`; `run()` pasa todo pánico a KCFS; `_panic_screen` delega en KCFS; oops de syscall a KCFS; `on_oops` del controlador de interrupciones; `proc_kcfs`; clase en los 3 `KernelPanic` |
| `pyos/kernel/errors.py` | `KernelPanic(msg, kind="kernel")` con `kcfs_kind`; `str(e)` no cambia |
| `pyos/kernel/interrupts.py` | `on_oops` (opcional; si falla, no afecta a la IRQ); clase `interrupcion` |
| `pyos/kernel/klog.py` | Parámetro opcional `echo` |
| `pyos/kernel/mm/pmm.py` | Clase `memoria` en los 4 `KernelPanic` |
| `pyos/kernel/proc/manager.py` | Clase `init` |
| `pyos/kernel/fs/procfs.py` | `kcfs` en la lista de `/proc` |
| `docs/KCFS.md` | Nuevo |
| `tests/test_kcfs.py` | Nuevo (18 pruebas) |
| `tests/bench_kcfs.py` | Nuevo (medidas) |

No se ha tocado nada de las fases 0 y 1, ni del userland, ni del formato del disco.

## 3. Decisiones técnicas

- **Sin persistencia.** PyFS no puede escribir de forma segura durante un fallo: no tiene
  diario, el fallo puede estar en él o en el disco y el volumen de datos puede estar cifrado.
  La alternativa viable (zona fija de sectores fuera de PyFS con dos ranuras alternas) cambia
  la disposición del disco. Queda para PyStorage y necesita tu autorización.
- **No se sincroniza la caché de bloques en el pánico.** Escribir bloques sucios con un estado
  a medias puede dañar el volumen. Se pierde lo no escrito, como en la 3.x.
- **Ninguna capacidad ni syscall nueva.** `/proc/kcfs` es de solo lectura, como todo `/proc`.
- **El registro de KCFS no se repite en la pantalla** (`echo=False`): el informe ya lo escribe.
- **Compatibilidad**: mismas dos primeras líneas, mismos códigos de salida (2 o 1),
  `str(KernelPanic)` igual, `_panic_screen` disponible y el texto también en `dmesg`.
- **La pila se lee con `extract_tb(tb, -12)`**: solo lee el código fuente de los 12 marcos
  que se muestran. Con un `RecursionError`, leerlos todos tardaba el doble.

## 4. Problemas encontrados durante el desarrollo

- El kernel se carga de la imagen con su propio módulo `kcfs` (origen `pyos-image:/…`). Por eso
  parchear la clase del anfitrión no afecta al kernel de la máquina emulada. Las pruebas de
  sistema miran el estado del objeto `machine.kernel.kcfs`.
- Las rutas de la pila salían como `main.py` sin directorio. Ahora salen como
  `kernel/fs/verity.py`.
- La primera versión de la prueba del volumen dañado comparaba el disco entero antes y
  después, pero el arranque escribe antes del pánico. Ahora cuenta las escrituras y los `flush`
  solo mientras KCFS está activo.

## 5. Pruebas

`tests/test_kcfs.py`, 18 pruebas. Todas comprueban comportamiento: provocan el fallo real
(doble liberación de un marco, interrupción sin manejador, init que termina, contrato de la HAL
incumplido, verity al montar, `RecursionError` real) o inyectan uno en la HAL.

| # (encargo) | Prueba |
|---|---|
| 1, 2 | `test_los_panicos_del_kernel_llevan_su_clase` (PMM real, IDT real, `ProcessManager` real), `test_un_error_de_es_sin_atender_es_de_almacenamiento` |
| 3 | `test_captura_del_informe_y_salida_compatible_con_la_3x` (pila, pid, cola del registro, registro `kcfs` estructurado sin eco) |
| 4 | `test_reentrada_en_kcfs_no_recurre`, `test_recursion_error_del_kernel_queda_acotado` |
| 5 | `test_errores_secundarios_no_impiden_el_informe` (`__str__` que falla, sin registro, sin controlador de interrupciones), `test_si_la_pantalla_falla_sale_por_la_uart` |
| 6, 7 | `test_un_usuario_no_puede_falsificar_ni_provocar_un_panico` (de sistema: `klog` falso, `KernelPanic` propio, escribir en `/proc/kcfs`, `kill(1, 9)`; el sistema sigue vivo y no hay ningún registro `kcfs`) |
| 8 | `test_panico_antes_de_pyfs_por_la_hal`, `test_volumen_de_sistema_danado_panico_de_almacenamiento_sin_escribir_en_disco` (de sistema: 0 escrituras y 0 `flush` durante el pánico) |
| 9 | `test_panico_con_look_en_pantalla_se_ve_y_no_escribe_en_disco` (de sistema, LOOK real), `test_con_look_en_pantalla_se_devuelve_la_consola_de_texto`, `test_sin_restauracion_de_consola_tambien_se_ve` |
| 10 | `test_mensajes_y_registros_enormes_quedan_acotados` (mensaje de 1 MiB, líneas de 5000 caracteres), `test_el_anillo_de_oops_tiene_tamano_fijo` (10 000 oops) |
| 11 | `test_captura_…_compatible_con_la_3x`, `test_arranque_de_prueba_reinicia_como_antes`, `test_panic_screen_de_la_3x_sigue_funcionando` |
| — | `test_oops_de_irq_llega_a_kcfs` (un fallo de KCFS no tumba el servicio de IRQ) |
| 12 | Suite completa (sección 7) |

Resultado de `tests/test_kcfs.py`: **18 pasan**.

## 6. Rendimiento

Todas las cifras están medidas, no estimadas. Son del CPython 3.13 del anfitrión en el entorno de
pruebas, sin otra carga, y no son cifras de UEFI.

**Funcionamiento normal** (`tests/bench_sistema.py`, arranque hasta el escritorio de LOOK, 5
repeticiones; mediana, con mínimo y máximo entre paréntesis):

| Métrica | Fase 1 (sin KCFS) | Fase 2 |
|---|---|---|
| LOOK listo, ms del reloj de la máquina | 47 (37–56) | 39 (36–48) |
| Tiempo real hasta el escritorio, s | 0,87 (0,87–0,93) | 0,87 (0,86–0,87) |
| Sondeos de interrupciones | 731 (704–768) | 746 (694–768) |
| Instrucciones PVM | 61 596 (61 596–61 952) | 61 596 (61 596–61 596) |

Sin diferencia apreciable: los rangos se solapan. En la ruta normal KCFS no ejecuta nada,
salvo el parámetro `echo` en cada línea del registro: `klog()` tarda 1,405 µs con KCFS y
1,424 µs en la fase 1 (mediana de 7 × 20 000 llamadas).

**Detección, oops y captura** (`tests/bench_kcfs.py`, 7 repeticiones, mediana (mín.–máx.)):

| Medida | Resultado |
|---|---|
| Detección: `classify()` de un `KernelPanic` | 0,108 µs (0,077–0,116) |
| Detección: `classify()` de otra excepción | 0,178 µs (0,175–0,194) |
| Oops: `Kcfs.oops()` | 1,089 µs (1,071–1,143) |
| Captura y salida de un pánico típico | 125 µs (102–563); 736 bytes en pantalla |
| Peor caso: mensaje de 1 MiB y registro lleno (2000 líneas de 5000 caracteres) | 425 µs (379–591); 1997 bytes |
| Peor caso: `RecursionError` con ~1000 marcos | 834 µs (830–1082); 998 bytes |

El tiempo de un pánico real en UEFI dependerá sobre todo de la consola del firmware. No se ha
medido.

## 7. Validación

- `tests/test_kcfs.py`: 18 pasan.
- Suite completa (fases 0, 1 y 2, 901 pruebas): **898 pasan, 3 omitidas, 0 fallan** (40 min 27 s).
  Son las 880 de la fase 1 más las 18 de KCFS. Las fases 0 y 1 siguen pasando enteras
  (`test_pvm_contador`, `test_svcapi`, `test_v3_sesiones`, `test_sdk`…).
- Pruebas omitidas, las mismas que en la fase 1 y por el entorno: `test_migrate` (faltan
  mtools/sgdisk/dosfstools), `test_pvmcache` (sin CPython 3.6) y `test_uc_tipos` (sin la rama
  v2.0.1 en el repositorio).
- `python -m pyos.tools.i18n comprobar`: 0 problemas (KCFS escribe en el registro del kernel,
  que no se traduce, como el resto de mensajes del kernel).
- Sintaxis de los ficheros del kernel cambiados comprobada con `ast.parse(feature_version=(3, 6))`.
  CPython 3.6 no está en el entorno, así que no se han ejecutado con él.

## 8. Limitaciones pendientes

- Sin persistencia de informes. El de un arranque de prueba, que reinicia solo, solo queda en la
  UART.
- KCFS no recupera nada: detiene o reinicia, como la 3.x.
- Un oops de IRQ que se repite no escala a pánico.
- No se ha medido en QEMU ni en hardware.
- PyMonitor no muestra `/proc/kcfs` (no se ha tocado; puede leerlo como el resto de `/proc`).
