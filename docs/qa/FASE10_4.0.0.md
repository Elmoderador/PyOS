# PyOS 4.0.0 — Fase 10: pruebas de concepto (PyJIT, PyLang, Remote Access)

Las tres estaban condicionadas a una prueba de concepto. Aquí están los números y lo que
recomiendo. **La decisión es tuya**: ninguna de las tres se ha integrado en la 4.0.0.

## PyJIT

Medido con `research/pyjit_pares.py`. El script instrumenta una copia de la PVM en memoria
(la PVM no se toca) y cuenta las instrucciones y los pares de instrucciones seguidas.

Cargas: las cuatro del banco (bucles, llamadas, objetos, cadenas) y una del userland real
(analizar, formatear y describir 400 reglas del cortafuegos 20 veces con `/lib/fwrules.py`).
En total, 5 629 808 instrucciones.

| Par más frecuente | % de lo ejecutado |
|---|---|
| `JUMP → FOR_ITER` | 3,69 |
| `LOAD_GLOBAL → LOAD_GLOBAL` | 3,59 |
| `LOAD_GLOBAL → LOAD_CONST` | 3,46 |
| `LOAD_CONST → LOAD_CONST` | 3,46 |
| `LOAD_CONST → CALL` | 2,64 |
| `STORE_GLOBAL → LOAD_GLOBAL` | 2,51 |
| `LOAD_CONST → COMPARE_JUMP_FALSE` | 2,34 |
| `FOR_ITER → STORE_LOAD_FAST` | 2,31 |

Ningún par pasa del 4 %. Los que más salen con `GLOBAL` vienen de código a nivel de módulo
(el banco); los programas reales trabajan sobre todo dentro de funciones, con `LOAD_FAST`, y
la PVM ya tiene superinstrucciones para eso (`LOAD_FAST_ATTR`, `STORE_LOAD_FAST`,
`LOAD_FAST2`). La mejor candidata es saltar directamente a `FOR_ITER` al final de cada vuelta
de un bucle: ahorra un despacho por vuelta, como mucho el 3,7 % de las instrucciones de estas
cargas. Cuánto tiempo real ahorraría no está medido.

**Recomendación: no integrar en la 4.0.0.** La ganancia máxima posible es pequeña. Integrarla
cambia el compilador y la PVM (las dos piezas de las que depende el aislamiento), obliga a
cambiar la ABI de la caché de código precompilado y no está demostrada en tiempo real. Si
interesa, es un trabajo acotado para una 4.x: implementar ese salto en una rama, medirlo con
`tests/pvm_bench.py` y `tests/bench_sistema.py` y comprobar que pasan todas las pruebas de
límites de la PVM.

La opción «traducir código de la PVM a Python del anfitrión con `exec`» sigue descartada:
rompería el aislamiento.

## PyLang

Pregunta: ¿las políticas de las fases 5, 6 y 8 necesitan un lenguaje propio compilado a la
PVM?

| Política | Formato | ¿Le hace falta más? |
|---|---|---|
| Techo de capacidades (`/etc/pyos/apps.policy`) | `<programa> max=<caps>` | No: es un conjunto por programa |
| Cortafuegos (`/etc/pyos/firewall.rules`) | `<dir> <acción> <proto> [port=] [uid=] [remote=]` | No: gana la primera regla que coincide |
| Cuotas (`/etc/pyos/quotas`) | `<uid> <MiB>` | No |
| Claves de terceros (`/etc/pyos/pkgkeys`) | `key …` / `revoke …` | No |

Las cuatro son listas de datos que el kernel valida entera antes de aplicar (todo o nada).
Un lenguaje con condiciones o variables añadiría un intérprete más en el camino de seguridad y
haría más difícil saber qué permite una política. **Recomendación: no hacer PyLang.** No hay
código.

## Remote Access local

Comprobado en el código. La consola serie **ya existe** desde la 3.x: la UART entra en el
mismo TTY que el teclado (`drivers/tty.py`, IRQ 4). Para entrar se pasa por el login de
siempre (authd, contraseña, registro de sesión en la auditoría). Solo la usa quien tiene acceso
físico o del hipervisor al puerto serie.

No se ha implementado acceso por red, tampoco «solo anfitrión». Sin cifrado, la contraseña
viajaría en claro, y la única criptografía de transporte de PyOS (`/lib/tls.py`, cliente TLS
para UC) no tiene parte de servidor ni ha tenido una revisión independiente. Tu norma lo
prohíbe.

**Recomendación**:
- Documentar la consola serie como la vía de acceso remoto local (QEMU: `-serial stdio`;
  VirtualBox: puerto serie a un socket del anfitrión).
- Dejar el acceso por red para cuando haya un servidor TLS (o SSH) con revisión criptográfica
  independiente.
