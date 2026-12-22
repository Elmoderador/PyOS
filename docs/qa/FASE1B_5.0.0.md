# PyOS 5.0.0 — Fase 1 bis: línea base

Medida el 18 dic 2026 sobre `main` en `7c5bce0` (PyOS 4.0.0 publicado), **antes de cambiar
código**. Es la referencia para la política de regresión cero: lo nuevo se compara con esto.

**Resultado:** la suite pasa entera y la imagen arranca en QEMU con los 6 criterios. El fallo
sospechado de `/var/games` **no es el que se pensaba**, pero hay otro real con varias cuentas;
y al preparar el Bloque A apareció un defecto de `pkg` que ya estaba en la 4.0.0.

## 1. Pruebas

| Prueba | Resultado |
|---|---|
| Suite completa (`pytest tests`, con `PYOS_SRC_310` y `PY36`) | **1002 pasadas, 0 falladas, 3 omitidas** (53 min). Las 3 omitidas necesitan el historial git completo |
| Validación de arranque, QEMU 8.2.2 + OVMF, sin KVM, imagen de desarrollo `830a88ad…` | **SUPERADA** (6 de 6 criterios). Fases: disco 3,7 s · selector 39,7 · cargador 51,5 · kernel 52,4 · primera cuenta 89,4 · LOOK 132,7 · teclado 164,0 s |

La validación de QEMU se hizo mientras corría la suite (2 CPU compartidas): sus tiempos son algo
peores que con la máquina libre. VirtualBox y hardware real: no se pueden ejecutar aquí.

## 2. Rendimiento y memoria

| Medida | Valor | Cómo |
|---|---|---|
| LOOK listo en QEMU (según LOOK) | 2 082 ms (carga y compilación 1 259 ms, primer dibujo 823 ms) | registro serie de la validación |
| LOOK listo, máquina emulada | mediana 54 ms (49–66), 3 arranques | `bench_base.py` (fuera del repositorio), reloj de la máquina emulada |
| Arranque hasta el escritorio, máquina emulada | mediana 0,98 s de reloj real | ídem |
| Instrucciones de la PVM hasta el escritorio | 70 334 (igual en los 3) | ídem |
| Memoria paginada (`VmRSS`) | LOOK 28 kB; total de los 10 procesos 340 kB; `MemUsed` 468 kB de 16 MiB | `/proc/<pid>/status` y `/proc/meminfo` |

Límite de la medida de memoria: `VmRSS` cuenta las páginas de la memoria virtual de cada
proceso (segmentos, heap con `sbrk`, `mmap`), no los objetos Python, que viven en el heap del
intérprete anfitrión (`LIMITATIONS.md` §5). Sirve para comparar versiones, no como consumo total.
Las cifras de la máquina emulada sirven para comparar versiones en el mismo equipo; las de UEFI
salen de QEMU.

## 3. Récords en `/var/games` con una sesión normal

Hipótesis de la Fase 1: en una sesión normal (uid 1000) guardar un récord fallaría.

| Caso (máquina emulada, sesión uid 1000) | Resultado |
|---|---|
| `/var/games` | ya existe con permisos `1777` (lo crea `authd` al arrancar) |
| Récord nuevo de un juego sin récord previo | se guarda bien: **la hipótesis no se cumple** |
| Récord nuevo cuando el fichero del juego es de **otra cuenta** (`0644`, de root en la prueba) | `PermissionError` (13). En `/lib/tui.py` no se captura: el juego de terminal **se cierra con un error** al acabar la partida |

Defecto confirmado (multiusuario, desde la 3.0): el récord de un juego es de quien lo batió
primero y las demás cuentas ya no pueden superarlo sin que el juego falle. Los juegos de LOOK
(Buscaminas, Serpiente) capturan el error: no fallan, pero tampoco guardan. Lo arregla D5-2
(récords por usuario).

## 4. Defecto encontrado al preparar el Bloque A

`pkg` instala los ficheros `usr/share/...` de un paquete opcional en `/usr/local/usr/share/...`,
pero el kernel los busca en `/usr/local/share/...` (ruta de respaldo, `fs/volumes.py`). Efecto:
una app de LOOK o un `.game` que llegue en un paquete opcional no aparece. Confirmado en `main`
con la prueba nueva `test_pkg_pone_usr_share_donde_lo_busca_el_kernel` (falla en `main`).
Se corrige en el Bloque A porque impide registrar juegos de terceros.

## 5. Corrección a la auditoría (Fase 1)

La Fase 1 decía que ningún otro proceso puede abrir ventanas en LOOK. Es falso: existe desde la
2.0 (`/lib/look2.py`, `LOOK_API` 2). La frase venía de `LIMITATIONS.md` §7 y de una línea de
`LOOK.md`, que estaban desfasadas; se corrigen en el Bloque A.
