# Limitaciones y decisiones de diseño

## 1. Lo que sigue sin ser Python

| Pieza | Por qué | Escrito por nosotros |
|---|---|---|
| `Python.efi` (CPython 3.6.8 para UEFI) | Python necesita un intérprete; no hay otra forma de ejecutar Python en una CPU | No: TianoCore/Intel, compilado sin modificar |
| UEFI Shell (`BOOTX64.EFI`) | Lanzador del intérprete | No: TianoCore, sin modificar |
| Firmware UEFI de la VM | Viene con la máquina, como la BIOS de un PC | No |

Ningún fichero de este repositorio contiene C, C++, Rust ni ensamblador.

## 2. Interrupciones por sondeo
Para recibir una IRQ asíncrona de la CPU hace falta un manejador de interrupción en
código máquina, y eso no se puede escribir sin ensamblador. PyOS hace lo que haría un
kernel en modo *polling*: entre rodajas de 300 instrucciones de la PVM lee los
registros de estado del temporizador ACPI, el i8042, la UART y `PM1_STS`, y despacha
por la IDT los vectores de las líneas activas. La latencia es de una rodaja.

## 3. El firmware sigue activo
PyOS no llama a `ExitBootServices`, porque no puede hacerse desde Python. Mientras
PyOS corre, el firmware mantiene su temporizador interno. PyOS le **quita** el
teclado y el puerto serie (`disconnect`) para manejarlos él, y sigue usando del
firmware la pantalla (texto) y el acceso FAT al fichero `disk.img`.

## 4. La PVM frente a CPython
- Las expresiones generadoras se evalúan de forma ansiosa, como una lista.
- Las comprensiones no tienen ámbito propio: su variable se ve fuera.
- No existen `import`, `async/await`, `super()` sin argumentos, metaclases ni `:=`.
- Cuando el código del host llama a código de usuario (por ejemplo `sorted(key=...)`
  o `__eq__`), se ejecuta de forma anidada y no puede ser expulsado de la CPU. Las
  syscalls que bloquearían devuelven `EAGAIN` en ese contexto.
- En `fork()`, los objetos *clase* se comparten entre padre e hijo; las instancias
  y todo lo demás se copia.
- Rendimiento: la PVM es un intérprete escrito en Python que corre sobre otro
  intérprete. Va del orden de 50-100 veces más lenta que CPython nativo. En
  QEMU sin aceleración, `spin` hace unas 3.000 iteraciones por segundo.

## 5. Memoria
Las tablas de páginas y los marcos están en RAM física real, y los segmentos de
código se cargan en memoria virtual. Aun así, los objetos Python de cada programa
(listas, cadenas…) viven en el heap del intérprete. La memoria paginada cubre los
segmentos cargados, el heap (`sbrk`), `mmap` y todo acceso con `peek`/`poke`.

## 6. Otras
- Una sola CPU. Usuarios y permisos: ver el punto 6 bis.
- Red: solo e1000, IPv4; detalles en [`NET.md`](NET.md). TLS 1.3 solo como cliente
  (`/lib/tls.py`, una suite: ChaCha20-Poly1305 + X25519; sin reanudación, OCSP ni CRL), usado
  por el Update Center; no hay servidor TLS.
- Update Center: la prueba contra `api.github.com` real no se ha podido hacer en el entorno de
  desarrollo (proxy que intercepta TLS); se hizo contra un servidor OpenSSL que imita la API.
- Hyper-V: la generación 2 (UEFI) no ofrece el adaptador e1000 que conoce PyOS: sin red.
- PyFS no tiene journaling (lo compensa con fsck) y el tamaño máximo de fichero es de unos 4 MiB
  (`wget` acepta hasta 64 MiB, pero en PyFS no cabe más de ~4 MiB por fichero).
- 3.0: lo escrito sin `sync` llega al disco como mucho 5 s después; un corte de luz puede
  llevarse esos últimos segundos. Probado con tres cortes forzados en QEMU+OVMF (vídeo 01 de
  `social/`); no probado en hardware real, donde además cuenta la caché del propio disco: al
  cerrar el fichero, el driver FAT pide `FlushBlocks`, pero el driver ATA de edk2 la devuelve
  como hecha sin enviar FLUSH CACHE (`AtaBlockIoFlushBlocks`); con otros discos depende del
  firmware.
- La distribución de teclado inicial va en la línea de comandos (`kbd=es`/`kbd=us`) y se
  cambia en caliente con `dev kbd`.
- PyOS LOOK y sus límites (velocidad, adaptadores soportados, uso del fallo de
  `edk2.writemem` como copia rápida): ver [`LOOK.md`](LOOK.md).
- Doble kernel, Linux y sus límites (sin virtualización, sin apps Linux en arranque
  nativo, Secure Boot): ver [`ARCHITECTURE.md`](ARCHITECTURE.md).
- **Secure Boot debe estar desactivado:** el UEFI Shell no está firmado por Microsoft.
- En VirtualBox con Hyper-V activo (modo "NEM"), cada acceso a un puerto de E/S
  cuesta más, pero funciona.
- Compilar es por pasos (rama 2.0, `cpu/chunkparse.py`, `proc/compilejobs.py`): `exec`,
  `spawn`, `include` y `pycompile` ceden la CPU entre pasos acotados y el resultado es byte a
  byte el de antes. Medido en QEMU (UEFI, TCG), hueco máximo del sistema mientras compila:
  LOOK ~0,1 s (antes ~4,5 s); 180 KiB ~0,3 s atribuibles a la compilación (antes ~10 s).
  Límites que siguen:
  - una sentencia indivisible (o una cabecera de `def`/`class`) de más de 16 KiB se rechaza
    (`EFBIG`): es lo que acota un paso. También algunos programas inválidos que dejan una
    cadena o un paréntesis abierto más de 16 KiB: el error lleva la línea como pista;
  - sigue el tope de 256 KiB por fichero: liberar lo que deja una compilación grande provoca
    en UEFI una pausa del asignador de memoria del firmware (abajo) que crece con el tamaño;
  - una señal interrumpe la compilación (`EINTR`), como las demás syscalls que esperan;
  - compilar por pasos cuesta más en total (LOOK: +10–30 % en QEMU).
- Código precompilado (2.1, `cpu/pvmcache.py`): los `.py` del sistema van ya compilados en
  `/lib/pyos/pvmcode`, dentro del volumen verificado. LOOK listo en 1,5 s en vez de 8,6 s
  (QEMU/OVMF). Límites:
  - solo cubre el sistema; un programa tuyo, o uno del sistema que hayas copiado y cambiado,
    se compila al abrirlo como antes;
  - va en formato `marshal` de CPython: el kernel solo lo lee del volumen de sistema (verity
    + manifiesto firmado), nunca de una ruta, y comprueba la estructura de cada código. Quien
    pudiera falsificarlo tendría ya la clave que firma el kernel;
  - cuesta ~0,6 MB más de volumen de sistema (y de cada actualización);
  - si cambia el compilador hay que subir `PVMC_ABI` (lo vigila `tests/test_pvmcache.py`);
    con otro ABI el kernel lo ignora y compila.
- Pausas de memoria en UEFI (CPython sin pymalloc), ajenas a compilar: crear y soltar del orden
  de 10⁵ objetos deja al sistema 0,4–0,6 s sin atender a otros; justo después de compilar
  180 KiB, ~0,75 s en el siguiente proceso. No es el recolector ni el reloj (medidos aparte):
  todo apunta al asignador de memoria de edk2, que no se puede instrumentar desde Python.
- Recolector de basura (rama 2.0, `kernel/gcpolicy.py`): una colección completa recorre todo
  el kernel (~36 000 objetos de base: 0,2–0,5 s en QEMU) y no se puede expropiar ni, en
  CPython 3.6, congelar. El kernel la hace cuando la CPU está ociosa; con carga continua la
  fuerza como mucho cada 50 colecciones de la generación 1 y sin pasar del ~5 % del tiempo.
  Quien empiece a trabajar justo durante una (una tecla) espera hasta que acabe. Efecto
  secundario medido: en UEFI, un proceso que llena su cuota de memoria tarda ~15 % más en ser
  detectado (la estimación ya no se reinicia en cada colección completa y mide más a menudo).
- Aleatoriedad (rama 2.0, `kernel/crypto/entropy.py`): el kernel mezcla la fuente de la
  HAL, el instante de las interrupciones (temporizador, teclado, ratón, UART, red) y una
  semilla guardada en `/var/lib/random-seed`, y genera con SHA-512. Límites: sin permisos,
  cualquier proceso puede leer esa semilla; en el primer arranque tras instalar, sin
  semilla, solo cuentan la HAL (en UEFI, predecible) y el ruido de las primeras
  interrupciones. No es un generador certificado: sirve para ISN de TCP, ids de DNS y
  puertos, no para generar claves.

## 6 bis. Usuarios y permisos (3.0)
El detalle está en `docs/SEGURIDAD_3.0.md`. En resumen:
- **Tecla de atención segura (Ctrl+Alt+Supr)** solo desde el teclado físico, no por la línea
  serie.
- **Lo elevado no es interactivo**: su entrada es `/dev/null` y su salida llega al terminar
  (hasta 64 KiB). Para una tubería, se eleva un guion.
- **Aislamiento de LOOK por sesión**, no por ventana: las apps de LOOK corren dentro de su
  proceso.
- authd, init, svcd, login y la pantalla segura van con uid 0; los demás servicios, cada uno
  con el suyo (ver `docs/SEGURIDAD_3.0.md`).
- **Idioma y accesibilidad son del sistema**, no de cada cuenta.
- **Cifrado del volumen de datos** (disco + clave de recuperación): sin autenticación por bloque
  (no detecta que alguien devuelva un bloque a un contenido anterior) y con una construcción
  propia (SHAKE256 + BLAKE2b, Feistel de 4 vueltas) que nadie de fuera ha revisado: AES en
  Python puro es demasiado lento dentro de Python.efi. Ver `docs/SEGURIDAD_3.0.md`.

## 6 ter. Lo que deja la auditoría de la candidata 4.0.0
Detalle en `docs/qa/AUDITORIA_4.0.0.md`.
- **Lo elevado lo heredan sus descendientes** sin caducidad (como `sudo` con un programa que
  lanza otros): un programa elevado con `fs.admin` que deja un proceso hijo en marcha le pasa
  esa capacidad. Se muestra en la pantalla de aprobación; no se ha cambiado.
- **Cuota de ficheros proporcional**: quien tiene cuota de disco puede tener como mucho
  `inodos del volumen × su cuota / bloques del volumen` ficheros (al menos 16). Las entradas
  de directorio que crea en una carpeta común (`/tmp`) cuentan para el dueño de la carpeta.
- **Paquetes `PYOSPKG 1`/`2`** pueden escribir en `/etc`: los instala root a sabiendas. Solo los
  de terceros (`PYOSPKG 3`) están limitados.
- Una definición de `/etc/svc` escrita por root puede usar el uid de un servicio del sistema
  (las pruebas lo usan para simular un servicio comprometido): es configuración de root.

## 6 quater. Escritorio e idiomas en 5.0.0
- **Combinaciones de teclas**: Super, Super+flechas y los atajos con modificadores dependen del
  teclado PS/2 del kernel. Por la consola serie o la máquina emulada de las pruebas llegan como
  secuencias xterm, pero en un teclado USB sin emulación PS/2 del firmware no hay Super.
- **Animaciones**: son un contorno, no la ventana real escalada (no hay memoria ni CPU para eso
  en la PVM). En UEFI cada paso son cuatro tiras de framebuffer; con «Reducir movimiento» no hay.
- **Fondo según la hora**: usa la hora local de LOOK (`tz` de `~/.look.conf`); sin reloj fiable
  (RTC a cero) puede escoger la franja equivocada.
- **Traducciones**: euskera y gallego no los ha revisado ningún hablante nativo. Unos 95 textos de
  seguridad y administración de la 3.x (pysecurity, usuarios, elevar, cifrado) siguen solo en
  castellano e inglés; en portugués, catalán, euskera, gallego, alemán, francés e italiano se ven
  en castellano (la cadena de reserva de cada idioma no pasa por el inglés).
- **Perfiles** guardan solo `~/.look.conf`: el idioma y `/etc/pyos.conf` son del sistema.

## 7. Siguientes pasos posibles
- PyOS Term sobre el framebuffer (consola gráfica propia con colores), sin la consola
  de texto del firmware.
- (Hecho en 2.0: otros procesos abren ventanas en LOOK con `/lib/look2.py`, `LOOK_API` 2.)
- Driver ATA/AHCI en Python para leer el disco sin pasar por el firmware.
- Driver virtio-net (más rápido que e1000 en QEMU/KVM) y netvsc (red en Hyper-V gen. 2).
- (Hecho en 3.0: el kernel sella las credenciales del par al conectar a un canal, E14.)
