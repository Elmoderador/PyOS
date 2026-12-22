# KCFS — Kernel Crash Failure System (PyOS 4.0.0)

Lo que hace el kernel de PyOS cuando el que falla es él. Código: `pyos/kernel/kcfs.py`.
Pruebas: `tests/test_kcfs.py`. Medidas: `tests/bench_kcfs.py`.

## 1. Dos gravedades

| Gravedad | Qué es | Qué pasa después |
|---|---|---|
| **oops** | Un manejador de IRQ o una syscall lanza una excepción inesperada | Lo que ya hacía el kernel: la IRQ se sigue sondeando; el proceso de la syscall recibe `SIGKILL`. KCFS lo cuenta y guarda un resumen en un anillo fijo de 8 entradas (`/proc/kcfs`) |
| **pánico** | `KernelPanic`, o cualquier excepción que llegue a `Kernel.run` | KCFS clasifica el fallo, captura un informe acotado, lo muestra y el kernel termina con el código de siempre: 2 (`EXIT_PANIC`, sistema detenido) o 1 (`EXIT_REBOOT`) si era el arranque de prueba de una actualización, para que el cargador vuelva a la versión anterior |

Un error de un programa (una excepción en el código del usuario, un `segfault`, falta de memoria
del proceso) no es un fallo del kernel. Lo gestiona el ejecutor y KCFS no interviene.

## 2. Clasificación de los pánicos

La clase es un dato estable (no se traduce). Cada `raise KernelPanic(msg, clase)` del kernel
lleva la suya. Las excepciones que no son `KernelPanic` se clasifican por su tipo.

| Clase | Origen |
|---|---|
| `hal` | La máquina no cumple el contrato de la HAL (`main.py`, al arrancar) |
| `memoria` | Estado imposible del gestor de marcos (`mm/pmm.py`: doble liberación, marco inválido, bitmap incoherente) o RAM insuficiente para él |
| `init` | init (pid 1) terminó fuera de un apagado (`proc/manager.py`) |
| `almacenamiento` | Volumen de sistema dañado o cifrado del volumen de datos que no se puede abrir (`main.py`); también un `KError(EIO)` que nadie atendió durante el arranque (p. ej. verity al montar el volumen de sistema) |
| `interrupcion` | Interrupción sin manejador (`interrupts.py`) |
| `recursos` | `MemoryError` o `RecursionError` en el código del kernel |
| `excepcion` | Cualquier otra excepción en el código del kernel (un fallo de programación) |
| `kernel` | `KernelPanic` sin clase (código de la 3.x) o con una clase desconocida |

## 3. Qué hace un pánico, paso a paso

1. Comprueba si KCFS ya estaba gestionando un pánico. Si es así, escribe una línea fija en la
   consola y termina (protección frente a la recursión).
2. Deshabilita las interrupciones (`intc.cli()`).
3. Construye el informe:
   - gravedad, clase, tipo de excepción y mensaje (como mucho 400 caracteres, sin caracteres
     de control);
   - los 12 marcos más recientes de la pila del kernel, como `ruta:línea función`, sin
     variables locales;
   - hora del kernel, pid y nombre del proceso en curso, versión y huella del kernel, y si era un
     arranque de prueba.
4. Lo anota en el registro del kernel con nivel `err` y subsistema `kcfs`. Esta línea no se
   repite en la pantalla, porque el paso 6 ya la escribe.
5. Si LOOK tenía la pantalla, le devuelve la consola de texto (`text_console_restore` de la
   HAL), sin llamar a procesos.
6. Escribe el informe en la consola (como mucho 4 KiB). Añade las 8 últimas líneas del
   registro, recortadas a 160 caracteres, y los fallos secundarios. Si la consola falla, sale
   por la UART.
7. Deja el texto también en el anillo de `dmesg`, como en la 3.x.
8. Guarda el informe en la ESP (sección 4).
9. Dibuja encima la **pantalla de pánico** de PyOS (desde la 4.0.0, ver abajo).

Cada paso va por separado: si uno lanza una excepción, se anota como **fallo secundario** (paso
y tipo, como mucho 4 nombrados; el resto se cuenta) y se sigue con el siguiente. KCFS no
propaga excepciones salvo `KeyboardInterrupt`, que en la máquina emulada es el corte de
corriente.

Desde la 5.0.0 este texto es registro técnico y va **siempre en inglés** (hasta la 4.0.0, en
castellano: «Sistema detenido.», «clase», «Pila del kernel»…). La descripción de la clase y el
mensaje del error siguen siendo los del kernel:

```
*** KERNEL PANIC: <mensaje>
*** System halted.
*** KCFS: class almacenamiento (el volumen de sistema o de datos no se puede usar) · KError · t=0.003 s
*** PyOS 5.0.0 · kernel e36128218563b91e
*** Kernel stack (most recent last):
***   kernel/main.py:135 run
***   ...
***   kernel/fs/verity.py:74 _fail
*** Last lines of the kernel log:
***   [   0.0026] pyfs: data mounted on / (1978/2048 blocks free)
***   [   0.0032] kcfs: panic (almacenamiento): EIO: verity: bloque 0 del nivel 1 ...
```

### Pantalla de pánico

El texto de arriba sale siempre (consola, UART y `dmesg`). Después, si hay framebuffer, KCFS
dibuja encima una pantalla completa con el fondo de PyOS, en el **idioma del sistema** (5.0.0:
el que el kernel leyó de `sys.idioma` al arrancar; si el pánico llega antes, en inglés). Los
textos están en `kernel/kcfsmsg.py`, dentro de la imagen del kernel: en un pánico no se lee nada
del disco. En castellano:

- título «PyOS se ha detenido» y qué ha pasado en palabras normales, según la clase;
- qué hacer: pulsar una tecla para reiniciar, elegir la entrada anterior si el selector la
  ofrece (con el mismo nombre que le da el selector en ese idioma: «PyOS (versión anterior)»), y si el informe se ha guardado en la ESP (lo dice solo si el paso 8 ha ido bien).
  En un arranque de prueba dice que el equipo vuelve solo a la versión anterior;
- un recuadro «Detalles técnicos (KCFS)» con clase, excepción, mensaje, versión, huella del
  kernel y las 3 funciones más recientes de la pila. Son datos que ya estaban en el texto: la
  pantalla no muestra nada nuevo.

Reglas, comprobadas en `tests/test_kcfs_pantalla.py` y `tests/test_kcfs_idioma.py`:

- Usa el framebuffer que tenía LOOK o, si no, el de la HAL. Solo dibuja si la copia rápida
  funciona (`fast`): píxel a píxel tardaría minutos.
- Tiene un plazo de 3 s desde el inicio del pánico; si se pasa, para y queda lo dibujado.
- Si algo falla, es un fallo secundario más y queda el texto, como hasta ahora.
- No escribe en disco y no llama a procesos: usa `Painter` del driver gráfico del kernel. Si
  LOOK no había cargado la fuente grande del título, se carga en ese momento (un módulo más del
  kernel; es la única reserva que no es pequeña).
- Deja libres las 3 últimas filas de texto y coloca ahí el cursor del firmware: la etapa 1
  (fija, no se actualiza) escribe después «The PyOS machine stopped (code 2). Press a key to restart.» (en el
  idioma del sistema en discos instalados con la 5.0.0; en castellano en los anteriores), y así
  esa línea no desplaza ni tapa el dibujo.

Probado en QEMU + OVMF con una copia dañada a propósito (`forzar_kcfs.py`): sale la pantalla
en 1280×800 y, tras reparar la copia, el arranque siguiente avisa del pánico anterior. En un
arranque de prueba la máquina se reinicia enseguida, así que la pantalla apenas se ve.

### Lo que KCFS no hace durante un pánico, a propósito

- **No escribe en los volúmenes de PyFS ni sincroniza la caché de bloques** (el único fichero que
  escribe es su informe en la ESP, sección 4). El fallo puede estar en el
  sistema de archivos o en el disco, y PyFS no tiene diario. Volcar bloques sucios con el estado
  a medias puede dañar lo que hoy está bien. Se pierde lo que no se había escrito, igual que en
  la 3.x. Las pruebas comprueban que durante el pánico no hay ni una escritura ni un `flush`.
- No avisa a procesos ni servicios, no envía mensajes por canales y no espera a que nadie
  responda. LOOK no puede ayudar: es un proceso, y después de un pánico ningún proceso se
  ejecuta.
- No reserva memoria grande: los textos del informe están acotados.

## 4. Persistencia

**PyFS: descartado.** No puede escribir de forma segura durante un fallo:

- no tiene diario, y el pánico puede llegar con la caché, el mapa de bloques o un directorio a
  medio actualizar;
- varios pánicos de `almacenamiento` llegan con el volumen ilegible o sin montar;
- el volumen de datos puede ir cifrado con una clave que vive en el kernel que ha fallado.

**ESP: implementado en la fase 7.** No cambia el formato del disco y se puede deshacer
borrando los ficheros.

- Al final del pánico, KCFS escribe el informe en una de dos ranuras alternas de la ESP,
  `state/kcfs.0` y `state/kcfs.1`: siempre en la que no tiene el último. Cada ranura lleva
  número mágico, secuencia y SHA-256 del contenido, y ocupa como mucho 4 KiB.
- Es el mismo patrón que `state/boot.N`, que el cargador ya escribe en la ESP en cada arranque.
  La escritura la hace el driver FAT del firmware en UEFI (o el anfitrión, en la máquina
  emulada), no el código del kernel que acaba de fallar.
- Si la escritura se corta, esa ranura no pasa la suma y la otra sigue entera. Hay una prueba
  con corte de luz durante la escritura.
- Al arrancar, el kernel lee el informe válido más reciente. Avisa en el registro **una vez**
  (`state/kcfs.visto` guarda la secuencia ya avisada) y lo muestra en `/proc/kcfs` como
  `panico_anterior`.
- Solo se guarda lo no sensible, porque la ESP no va cifrada: gravedad, clase, tipo de
  excepción, el mensaje solo si es del kernel (`KernelPanic` o `KError`), la pila, la hora, la
  versión, la huella del kernel y si era un arranque de prueba. Nunca el registro ni el nombre
  del proceso.
- Sin ESP (máquinas de prueba antiguas), no se guarda nada y todo lo demás funciona igual.

## 5. Seguridad

- **Nadie fuera del kernel crea un informe.** Los pánicos solo salen de `Kernel.run`. Los oops
  solo salen de las rutas de Oops de la IRQ y de las syscalls. Un programa que define su propia
  clase `KernelPanic` y la lanza solo termina él mismo.
- **Un programa no puede falsificar uno en el registro.** La syscall `klog` pone siempre nivel
  `info`, subsistema `user:<programa>` y el prefijo `programa[pid]:`, y limpia los caracteres de
  control (ya era así en la 3.x). Las líneas de KCFS tienen nivel `err` y subsistema `kcfs`.
  Probado: `klog("*** KERNEL PANIC: …")` desde un usuario no produce ningún registro `kcfs`.
- **Sin capacidades nuevas ni syscalls nuevas.** La única interfaz es `/proc/kcfs`, de solo
  lectura como todo `/proc`: abrirlo para escribir falla (probado). KCFS no da permisos a nadie y
  no reinicia nada que se salte los controles. Tras un pánico solo se detiene o reinicia la
  máquina, y el reinicio pasa por el cargador y el arranque normales, con la contraseña de
  siempre y el cifrado sin cambios.
- **Información mínima.** No hay variables locales, argumentos ni memoria de procesos. Del
  proceso en curso solo se guardan el pid y el nombre (los mismos que ve `ps`). Las rutas de la
  pila son relativas al kernel (`kernel/fs/verity.py`), sin directorios del equipo. Las líneas
  del registro que salen en la pantalla son las mismas que ya muestra `dmesg`.
- El usuario no puede provocar un pánico matando a init: `kill(1, 9)` desde un usuario
  devuelve error (probado).

## 6. Interfaces

| Interfaz | Contrato |
|---|---|
| `KernelPanic(msg, kind="kernel")` | `str(e) == msg`, como en la 3.x; `e.kcfs_kind` es la clase |
| `/proc/kcfs` | Texto: `oops_irq: N`, `oops_syscall: N`, hasta 8 líneas `oops: t=… irq\|syscall <dónde> <tipo> pid=N` y `panico: no\|<clase>` |
| Registro del kernel | Un registro con nivel `err` y subsistema `kcfs` por pánico (`klog_read`, `dmesg`) |
| Código de salida del kernel | 2 tras un pánico, 1 si era un arranque de prueba (sin cambios) |
| `Kernel._panic_screen(msg)` | Se mantiene por compatibilidad; ahora pasa por KCFS |
| `KernelLog(..., echo=True)` | Parámetro nuevo opcional: `echo=False` registra sin escribir en la consola |

PyMonitor no se ha modificado: puede leer `/proc/kcfs` como lee el resto de `/proc`.

## 7. Límites conocidos

- KCFS **no recupera** el sistema después de un pánico: lo detiene o lo reinicia. Lo que no se
  había escrito en el disco se pierde, como en la 3.x.
- Un oops de IRQ que se repite (por ejemplo, el temporizador fallando en cada tic) no se
  convierte en pánico. Se cuenta y el registro lo anota con la limitación de siempre (las 3
  primeras veces y cada 1000).
- El código de KCFS corre en el mismo intérprete que acaba de fallar. Si el intérprete no puede
  ejecutar nada (memoria del anfitrión agotada del todo), ni KCFS ni nada escrito en Python
  puede actuar. En ese caso el firmware informa de un «Triple fault».
- Persistencia solo en la ESP (sección 4). Sin ESP no queda nada tras reiniciar.
- Validado en la máquina emulada. No se ha validado en QEMU ni en hardware físico; la primera
  validación física será la de la candidata de lanzamiento.

## 8. Diagnóstico

1. Anota o fotografía la pantalla. Si hay un cable o un terminal serie, la UART tiene el mismo
   texto.
2. La clase dice dónde mirar (sección 2). La pila dice el fichero y la línea del kernel.
3. `almacenamiento` al arrancar: arranca «PyOS (versión anterior)» o la recuperación desde el
   menú (`docs/INSTALAR_ACTUALIZAR_RECUPERAR.md`).
4. Con el sistema en marcha, `cat /proc/kcfs` dice si ha habido oops desde el arranque. Su
   traza completa está en `dmesg` (líneas «Oops en …»).
