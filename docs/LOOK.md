# PyOS LOOK

Entorno gráfico de PyOS: escritorio, barra de tareas, menú, ventanas que se mueven,
redimensionan, maximizan y minimizan, y aplicaciones. Todo en Python: el kernel maneja
la pantalla y el ratón; LOOK es un proceso normal de la PVM que usa sus syscalls.

## Cómo se arranca
* En el selector de arranque: **1. PyOS LOOK** (`mode=look`). Si LOOK no está instalado
  o la pantalla no se puede usar, init lo dice y arranca PyOS Term.
* Desde PyOS Term: `look`. Al salir (menú PyOS → *Salir a PyOS Term*) vuelves a la shell.
* Es un paquete: `pkg remove look` / `pkg install look`. Viene instalado.

## Qué incluye

| Aplicación | Qué hace |
|---|---|
| **Terminal** | Shell real de PyOS en una ventana (tuberías al proceso `sh`): edición de línea, historial desplazable (RePág/AvPág), secuencias ANSI. Los programas a pantalla completa (`arcade`, `snake`...) funcionan dentro: el kernel les da un tamaño de terminal virtual y el teclado vuelve a LOOK al salir. |
| **Archivos** | Navegar, abrir, nueva carpeta, renombrar, borrar, "Terminal aquí". Los `.py` de `/bin` se ejecutan en una Terminal; el resto se abre en Notas. |
| **Notas** | Editor de texto: abrir, guardar (Ctrl+S), guardar como, flechas, Inicio/Fin, autoindentado. |
| **Procesos** | Lista de `/proc` cada 2 s; Terminar (SIGTERM) y Matar (SIGKILL). |
| **Aplicaciones** | Interfaz de `pkg`: instalar y desinstalar paquetes del repositorio local. |
| **Ajustes** | Tema (Azul, Bosque, Grafito), teclado es/us, servicios (`svc`), información del sistema, corrección horaria. Se guardan en `/etc/look.conf`. |
| **Navegador** | HTTP/1.0 sobre la pila TCP/IP de PyOS, en un proceso aparte (`/lib/look/fetch.py`): el escritorio no se congela mientras carga; Esc o X cancelan. También `file:///ruta`. HTML básico (títulos, párrafos, listas, negrita, enlaces, `<pre>`, entidades), Ctrl+L, historial (Retroceso), RePág/AvPág y rueda. Sin TLS, JS, CSS ni imágenes. Ver [`NET.md`](NET.md). |
| **Paint** | Lienzo de 640x400: lápiz, goma, línea, rectángulo, caja, cubo de pintura; 4 grosores, 16 colores, deshacer (Ctrl+Z), abrir y guardar BMP (Ctrl+O / Ctrl+S). |
| **Imágenes** | BMP (1/4/8/24/32 bits sin comprimir), PPM y PGM binarios. Ajustar, zoom, arrastrar para desplazar, ← → recorren la carpeta, "Editar" la abre en Paint. Ejemplos en `/usr/share/images`. |
| **Calculadora** | + − × ÷ % ^ y paréntesis con precedencia correcta (analizador propio, sin `eval`); teclado o ratón. |
| **Juegos** | Lanzador (5.0.0): todos los juegos instalados (registro `.game`), con tu mejor marca, favoritos, ocultos y puntuaciones. Ver [`JUEGOS.md`](JUEGOS.md). |
| **Acerca de** | Versión, adaptador de vídeo y resolución. |

Ratón: clic, doble clic (iconos, abrir, maximizar con doble clic en el título),
arrastrar títulos, esquina inferior derecha para redimensionar, clic derecho en el
escritorio para el menú contextual.
Teclado: **F1** o tecla **Windows** abren el menú PyOS; **Alt+Tab** cambia de ventana;
**Alt+W** o **F4** cierra la ventana activa; **Alt+T** abre una terminal; sin ventanas,
flechas + Intro recorren los iconos. Se puede usar LOOK entero sin ratón.

## Cómo funciona

```
 proceso LOOK (PVM)                      kernel PyOS                       hardware
 ───────────────────                     ───────────                       ────────
 WM: ventanas, daños ─ gfx_draw(lista) ─► Painter (recorte, texto, rects,  ─► framebuffer lineal
 apps (Terminal...)                       degradados, mapas de bits)           del adaptador (BAR PCI)
 bucle de eventos ◄── gfx_poll(timeout) ─ eventos de ratón (IRQ 12)       ◄── i8042 puerto AUX
                                          + teclas (consola en modo crudo) ◄── i8042 teclado
                                          cursor del ratón (lo mueve el kernel)
```

* **Syscalls** 58–62: `gfx_open`, `gfx_draw`, `gfx_poll`, `gfx_close`, `gfx_cursor`.
  Un solo dueño de la pantalla; si muere, el kernel devuelve la consola de texto.
  Las órdenes se validan (tipos, rangos, tamaño de la lista): un proceso no puede pasar
  al kernel nada que no sean enteros, colores, cadenas y listas acotadas.
* **Redibujado por daños**: LOOK acumula los rectángulos que cambian, los fusiona y
  para cada uno pinta escritorio → ventanas (de abajo arriba) → barra → menú, con el
  recorte del kernel. Solo se redibuja lo que cambia.
* **Cursor**: el kernel lo dibuja guardando los píxeles de debajo (lectura rápida del
  framebuffer) y lo mueve en la interrupción del ratón, sin esperar a LOOK.
* **Doble clic**: se mide con la marca de tiempo del kernel de cada paquete del ratón,
  no con la hora a la que LOOK procesa el evento.
* **Fuente**: la 8×19 de la consola gráfica de edk2 (`LaffStd.c`, BSD), extraída como
  datos por `pyos/tools/mkfont.py`: ASCII, Latin-1 completo, cajas y flechas.

### Pantalla real sin GOP
Python sobre UEFI no puede llamar a protocolos del firmware (no hay `ctypes`), así que
no se usa GOP. Se usa el modo que el firmware ya dejó puesto y se escribe en la memoria
de vídeo:

* **Bochs/QEMU std-VGA, VirtualBox VBoxVGA/VBoxSVGA**: registros VBE DISPI (puertos
  0x1CE/0x1CF) para leer resolución, bpp y ancho virtual; dirección del framebuffer en
  el BAR de memoria del dispositivo PCI de vídeo.
* **VMware SVGA II** (QEMU `-vga vmware`, VMSVGA): registros SVGA por su BAR de E/S.
  En QEMU el firmware lo deja en modo VBE y se usa ese camino (probado); el camino SVGA
  nativo está escrito pero **sin probar**.
* Solo modos de 32 bpp.

### Copia rápida: el fallo de `edk2.writemem`
`writemem_dword` escribe 4 bytes por llamada: una pantalla de 1024×768 serían ~786.000
llamadas. `edk2.writemem` está roto en edk2-libc: con `PY_SSIZE_T_CLEAN` el formato
`s#` escribe una longitud de 64 bits sobre un `int`, y la mitad alta (cero) pisa la
mitad baja del puntero al búfer. Como los objetos de Python están por debajo de 4 GiB,
el resultado es una copia **desde la dirección física 0** hacia el destino, con la
longitud correcta. Es determinista (mismo binario siempre), así que LOOK lo usa:

1. Se guarda la página física 0 (en UEFI es la página "nula": la reserva el núcleo DXE
   como `BS_Code` para detectar punteros nulos; nadie la usa).
2. Para un color, se escribe un píxel en la dirección 0 y se duplica con `writemem`
   desde 0 hacia 4·L (1 + log₂ n llamadas).
3. Cada tramo horizontal de ese color es **una** llamada a `writemem`, de hasta 1024
   píxeles. Un rectángulo de alto *h* cuesta *h* llamadas; un glifo, 1 por tramo.
4. Al cerrar LOOK la página 0 se restaura.

Antes de usarlo, una autoprueba en RAM propia comprueba que `writemem` copia de verdad
desde la página 0 y respeta la longitud. Si no (otro binario, otro firmware), se usa el
camino lento píxel a píxel, que siempre funciona. `/proc/gfx` dice cuál está activo.
No se ha escrito ni parcheado código C para esto.

## Requisitos y configuración de la VM

* Adaptador de vídeo con VBE: QEMU `-vga std` (por defecto) o `-vga vmware`;
  VirtualBox **VBoxSVGA** o **VBoxVGA**. Con VMSVGA (lo que VirtualBox pone por defecto
  para "Linux 64") puede no funcionar: cámbialo.
* Ratón **PS/2** (no "tableta USB"): PyOS no tiene driver USB. Sin ratón LOOK sigue
  siendo usable con el teclado.
* `gfxtest` (en PyOS Term) muestra una carta de ajuste y el adaptador detectado.

VirtualBox, con la VM apagada:
```powershell
& $vb modifyvm PyOS-v3 --graphicscontroller vboxsvga --vram 32 --mouse ps2 --keyboard ps2
```
Con ratón PS/2, VirtualBox "captura" el puntero al hacer clic dentro de la VM; se
suelta con la tecla anfitrión (Ctrl derecho).

## Limitaciones
* Velocidad: el kernel dibuja en Python y LOOK corre en la PVM (un intérprete dentro de
  otro). En QEMU sin aceleración abrir una ventana tarda segundos; con virtualización
  por hardware es mucho más rápido, pero no es un escritorio de 60 fps. Mover ventanas
  redibuja la zona afectada en cada evento del ratón.
* Las aplicaciones de LOOK (`LOOK_API` 1) son parte del proceso LOOK; otros procesos pueden
  abrir ventanas con `/lib/look2.py` (`LOOK_API` 2, desde la 2.0) y los programas de terminal
  se usan en ventanas de Terminal.
* Varias Terminales comparten la consola en modo crudo: Ctrl+C va al último programa en
  primer plano que fijó cualquiera de ellas.
* Sin aceleración gráfica, sin transparencias ni suavizado, una sola pantalla, fuente
  fija 8×19, sin portapapeles.
* La hora es la del reloj del firmware (RTC); se corrige en Ajustes → Reloj.
* En VirtualBox **no lo he podido probar** (solo QEMU+OVMF y la máquina emulada).


## Ratón, ventanas e imágenes

* **Rueda del ratón.** El kernel prueba la secuencia IntelliMouse (frecuencias 200/100/80 e ID 3)
  y, si el ratón la acepta, lee paquetes de 4 bytes. `/proc/gfx` muestra "PS/2 con rueda". La rueda
  desplaza Terminal (historial), Archivos, Notas, Procesos, Aplicaciones, Navegador, Paint y el
  visor, y mueve la selección de los menús.
* **Encajar ventanas.** Arrastrar una ventana al borde izquierdo o derecho la deja en media pantalla;
  al borde superior, maximizada. Se ve un marco de previsualización. Al volver a arrastrarla recupera
  su tamaño.
* **Imágenes en el kernel.** Nueva orden gráfica `("image", x, y, w, h, rgb, escala)`: se convierte
  solo lo que cae en el recorte, y los tramos de un mismo color van como un solo `span` (una sola
  llamada a `writemem` en UEFI). Lo que no se repite va píxel a píxel (`writemem_dword`), así que en
  UEFI una foto se dibuja mucho más despacio que un dibujo de colores planos.
* **Navegador asíncrono:** la descarga va en un proceso propio conectado por una tubería no bloqueante.

### Límites
* El cubo de pintura usa búsquedas galopantes con comparaciones de bytes nativas; aun así, en áreas muy
  fragmentadas es lento en la PVM.
* Paint y el visor guardan la imagen entera en memoria del proceso: máximo 1 Mpx para editar, 4 Mpx para ver.
* No hay compresión: ni PNG ni JPEG (harían falta zlib/Huffman en Python puro dentro de la PVM).

### Portapapeles, archivos, juegos y fallos aislados

* **Portapapeles.** Notas: selección con el ratón (doble clic = palabra), Ctrl+A/C/X/V, buscar
  (Ctrl+F, F3). Terminal: seleccionar con el ratón copia y el clic derecho pega (como en X11);
  Ctrl+C copia si hay selección y, si no, interrumpe el programa en marcha *de esa terminal*.
  Campos de texto y barra del Navegador: Ctrl+V/Ctrl+C.
  Para eso la consola tiene un modo crudo sin señales (`ttyctl("raw", "nosig")`, como `cfmakeraw`)
  y `ttyctl("fg")` devuelve los procesos en primer plano; cada terminal de LOOK solo interrumpe
  los hijos de su shell (`PPid` en `/proc/<pid>/status`).
* **Archivos.** Menú contextual (clic derecho): abrir, abrir con Notas/Navegador/Imágenes/Paint,
  copiar, cortar, pegar, renombrar, borrar, propiedades. Ctrl+C/X/V con archivos y carpetas (copia
  recursiva; "nombre (2)" si ya existe), borrado recursivo con confirmación que dice cuánto se borra,
  Ctrl+L o clic en la ruta para ir a una carpeta, Supr, F2, F5.
* **Juegos.** "Juegos" es un lanzador (5.0.0) que lee el registro de juegos (`.game`, ver
  [`JUEGOS.md`](JUEGOS.md)): lista con icono, descripción y tu mejor marca; Intro o doble clic
  juega, «Puntuaciones» enseña tus 10 mejores, «Favorito» los pone arriba, «Ocultar» los quita de
  la lista y «Instalados» enseña de qué paquete es cada uno y los `.game` que no valen. Una letra
  salta al juego que empieza por ella. Incluye **Buscaminas** (3 niveles, primer clic seguro,
  bandera con clic derecho, doble clic en un número despeja alrededor), **Serpiente** gráfica y
  **BUS RUNNER** (5.0.0, ver [`JUEGOS.md`](JUEGOS.md)), y
  los de terminal (Chess incluido) se abren en una Terminal. Los récords son de cada cuenta
  (`~/.pyos/juegos`). Solo se repintan las casillas que cambian.
* **Clic derecho en ventanas.** El WM entrega `"right"` a la aplicación que hay debajo.
* **Fallos aislados.** Si una aplicación lanza una excepción, LOOK no se cae: muestra el error
  (`repr` de la excepción), lo apunta en `/var/log/look.log` y, si falló al dibujarse o en segundo
  plano, cierra solo esa ventana.

### Escritorio
* **Fondo de escritorio** con imagen (Ajustes → Apariencia): BMP/PPM escalado por un entero hasta
  cubrir la pantalla. Con dibujos de colores planos es rápido también en UEFI; una foto se pinta
  píxel a píxel y cuesta más al mover ventanas.
* **Fondos de PyOS** (3.1.0, todos opcionales): 101 fondos incluidos en Ajustes → Apariencia →
  «Fondos de PyOS...», con galería por páginas (ratón o teclado). Son recetas de capas en
  `/lib/look/fondos.py` que se dibujan a 1/4 de la pantalla al elegirlos, fila a fila (sin bucles
  por píxel, por la PVM), y se pintan igual que un fondo de imagen. El 100 es «Orgullo LGTBIQ+ y
  trans» (arcoíris con un corazón trans, diseño propio) y el 101, «Orgullo femboy».
* **Calendario** al pulsar el reloj; **menú de cada tarea** con clic derecho en la barra
  (minimizar, maximizar, cerrar); en los menús una **letra salta** a la opción que empieza por ella.
* **Avisos** (notificaciones) abajo a la derecha: Paint al guardar, Archivos al pegar, el Navegador
  cuando termina una página que está en segundo plano. Las apps pueden usar `self.wm.toast(texto)`.
* **Ayuda** (menú PyOS → Ayuda): todos los atajos de teclado y ratón.

## Novedades de escritorio en 5.0.0

### Control Center (absorbe Ajustes)
Las pestañas de Ajustes (Apariencia, Red, Servicios, Terminal, Procesos, Sistema, Reloj) son ahora
secciones del Control Center. «Ajustes» sigue en el menú y abre el Control Center en la sección
que corresponda, así que los atajos y costumbres de 4.0.0 siguen valiendo. Secciones nuevas:

* **Iconos**: cambia el icono de cualquier acceso del escritorio («Icono anterior/siguiente», «El de
  fábrica»). Se guarda como `icono.<original>=<icono>` en `~/.look.conf`.
* **Perfiles**: guarda con nombre todo lo de `~/.look.conf` (tema, fondo, accesibilidad de LOOK,
  atajos, iconos...) en `~/.pyos/perfiles/<nombre>.conf` y lo vuelve a aplicar (con confirmación)
  o lo borra. El idioma y lo de `/etc/pyos.conf` (lectura fácil, teclado) son del sistema y no entran.
* **Atajos de teclado**: cambia la tecla de cada acción (`atajo.<acción>=<tecla>` en `~/.look.conf`).
  Alt+1…4, Alt+Tab y Super+flechas están reservadas y no se pueden asignar; una tecla ya usada por
  otra acción se rechaza.

### Temas en fichero (`.tema`)
LOOK carga los temas de `/usr/share/look/temas` y `/usr/local/share/look/temas`. Formato:
`clave = #RRGGBB` por línea, `#` para comentarios y una línea `nombre = ...` obligatoria; las claves
que falten se toman del tema claro. Antes de aceptarlo se comprueba el contraste WCAG (4,5:1) de las
parejas texto/fondo principales; si no llega, el tema no se ofrece y Apariencia dice por qué. Se
incluyen «Atardecer» y «Océano» como ejemplo.

### Teclado y ventanas
* **Super** solo abre el menú PyOS; **Super+←/→** encaja a media pantalla, **Super+↑** maximiza (o,
  desde una mitad, pasa a un cuarto de arriba), **Super+↓** restaura, baja a un cuarto o minimiza.
  Arrastrar a una esquina deja la ventana en un cuarto de pantalla.
  Requiere teclado PS/2: el kernel solo manda las combinaciones con modificadores
  (`ESC[1;mX`) mientras un programa tiene la pantalla gráfica; en consola no cambia nada.
* **Recordar el sitio**: al cerrar una ventana que has movido o redimensionado, LOOK guarda su
  posición (`ventana.<icono>.<ancho>x<alto>`) y la vuelve a abrir ahí. `recordar_sitio=no` lo apaga.
* **Todas las apps (Alt+A)**: panel con las apps por categorías (PyOS, Sistema, Juegos, De
  terceros); escribir filtra, Intro abre.
* **Animaciones**: abrir, cerrar y minimizar dibujan un contorno que crece o se encoge en 4 pasos
  (unos 120 ms). No hay repintado continuo: cada paso repinta las cuatro tiras del contorno, como
  al mover una ventana en modo contorno.
  Se apagan en Apariencia (`animaciones=no`) o con Accesibilidad → «Reducir movimiento».
* **Fondo según la hora** (Apariencia → «Según la hora»): el fondo «Montes» cambia entre amanecer
  (6–9 h), día (9–18 h), atardecer (18–21 h) y noche. Se comprueba al cambiar el reloj de la barra,
  no hay temporizador aparte. `wallpaper=dinamico:montes` en `~/.look.conf`.

### Herramientas
* **Archivos**: F3 cambia el orden (nombre, tamaño, fecha); escribir salta al archivo que empieza
  así; Inicio/Fin; al subir de carpeta queda seleccionada la carpeta de la que vienes; la barra de
  estado dice el espacio libre del volumen.
* **Procesos**: columnas UID y NICE, «Solo los míos», «Menos prioridad» y «Más prioridad». Subir la
  prioridad pide `elevar` (permiso `sys.nice`). En terminal: `renice N PID`.
* **Avisos**: en el panel de avisos, «Silenciar este tipo» deja de mostrar los de ese origen
  (`avisos_silenciados` en `~/.look.conf`); siguen en el historial. `notify --app NOMBRE` publica
  avisos con origen propio.

## Rendimiento y robustez

**Rendimiento en hardware real.** El coste de dibujar en UEFI es el número de llamadas a
`edk2.writemem` (una por tramo de color). Medido con un banco de pruebas en la máquina emulada:

| Operación | Antes | Ahora |
|---|---:|---:|
| arrastrar una ventana (10 pasos) | 166 000 | 93 000 (contorno) / 125 000 (contenido) |
| abrir y cerrar el menú (con el ratón) | 44 000 | 26 000 |
| mover el ratón (por paquete) | ~450 | ~250 |
| teclear en la Terminal (por letra) | cientos | ~30 |
| teclear en Notas (por letra) | cientos | ~24 |

Cómo: oclusión (si una ventana o el menú tapan toda una región, no se pinta lo de debajo), daño
de ventanas como cuerpo + tiras de sombra, mover = daño de la posición nueva + lo que queda al
descubierto de la vieja, fusión de regiones solo si se solapan de verdad, degradados agrupados
por color en el kernel, cursor que solo toca los píxeles de la flecha y que no se borra en
fotogramas que no lo cruzan, repintado por filas en Terminal y Notas, y **contorno al mover**
(Ajustes → Apariencia; "Automático" = contorno en pantallas reales, contenido en la emulada).
LOOK anota en el log del kernel cuánto tarda en estar listo (`dmesg`): en QEMU sin aceleración,
2,3 s a 1280x800.

**Robustez.** `tests/look_fuzz.py` abre cada aplicación y le manda clics, dobles clics, clics
derechos, arrastres, rueda y teclas aleatorias; cualquier excepción queda en `/var/log/look.log`.
Encontró un fallo real (lista vacía + flecha abajo -> índice -1 en Archivos), ya corregido en todas
las listas. El registro de errores incluye ahora la traza de la PVM (fichero:línea y función),
gracias a la syscall `exctb`. Las terminales cerradas ya no dejan procesos zombi.

**Detalles.** Botones que se resaltan al pasar el ratón; diálogos manejables con Tab/flechas/Intro
y foco visible; en avisos que pueden perder trabajo el botón preseleccionado es "Cancelar";
Notas pregunta antes de cerrar con cambios, y salir de LOOK o apagar avisa de lo que no está
guardado; tema de **alto contraste**; mínimos de tamaño por aplicación; "+N" en la barra de
tareas cuando no caben todas las ventanas; ventanas centradas en pantallas pequeñas; etiquetas
del escritorio sin cortar; Ayuda que parte las líneas largas; Navegador con listas compactas
y una sola línea en blanco entre párrafos; LOOK no sondea cada 40 ms por tener una terminal abierta.

## Idiomas y accesibilidad

**Idioma.** Ajustes > Idioma (o `idioma <código>` en PyOS Term). Las ventanas que se abren a
partir de ese momento ya salen en el idioma nuevo; el botón «Volver a abrir LOOK» cambia también
las que estaban abiertas (LOOK se cierra con el estado 5, `init` lo vuelve a lanzar y las
ventanas que lo permiten se recuperan desde `/tmp/look.reabrir`). Idiomas: `es-ES` (original),
`es-419`, `en-US`, `en-GB`, `pt-PT`, `pt-BR`, `ca`, `ca-valencia`, `ca-AD`, `eu`, `gl`, `de`,
`fr`, `it`.

**Accesibilidad** (Ajustes > Accesibilidad; se guarda en `/etc/look.conf`, salvo lectura fácil,
teclas fijas y teclado lento, que son de todo el sistema y van en `/etc/pyos.conf` como
`acc.*`):

| Grupo | Opción | Qué hace |
|---|---|---|
| Ver mejor | `zoom` 1 / 1.5 / 2 | Todo más grande; el texto usa Terminus 12x24 o 16x32, no bloques escalados. El 200 % solo se ofrece si la pantalla da al menos 1600x1000 |
| | `cursor` 1–3 | Puntero normal, grande o muy grande |
| | `foco` | Marco grueso amarillo y negro en el botón que pulsa Intro |
| Colores | `contraste` | Tema de alto contraste |
| | `calma` | Tema «Calma»: tonos tranquilos, sin blanco puro |
| | `daltonismo` | Paleta Okabe-Ito en lugar de rojo/verde |
| Lectura | `acc.lectura_facil` | Mensajes importantes en frases cortas (catálogo `facil`) |
| | `espaciado` | Más espacio entre letras y líneas en textos largos |
| | `guia` | Resalta la línea que se lee en Notas, Ayuda e informes |
| Atención | `movimiento` | Sin efectos al pasar el ratón; las ventanas se mueven con contorno |
| | `avisos_tranquilos` | Los avisos no salen encima: se cuentan en la barra |
| | `avisos_fijos` | Los avisos no se van solos |
| | `concentracion` | Solo se ve la ventana activa |
| Movilidad | `acc.teclas_fijas` | Ctrl, Alt y Mayús de una en una (syscall `kbdopts`) |
| | `acc.teclado_lento` | Retardo de 1 s, repetición cada 0,5 s y rebote de 0,3 s |
| | `doble`, `un_clic` | Velocidad del doble clic; abrir iconos con un clic |

En todos los diálogos, Tab / Mayús+Tab mueven el foco entre botones e Intro pulsa el que lo
tiene.

Límites: no hay lector de pantalla (PyOS no tiene audio); el terminal de LOOK no se amplía (usa
la letra 8x19); las teclas fijas no tienen indicador en pantalla; en QEMU el anfitrión también
repite las teclas, así que el teclado lento se nota menos que en hardware real.

**Apps de terceros.** `tr("texto")` y `trn(n, "uno", "varios")` están en libpy; el texto en
castellano es la clave. Para que una app salga en otros idiomas basta con añadir sus textos a
los catálogos (`python3 -m pyos.tools.i18n extraer` los encuentra). Usa `button_row()` en vez de
botones de ancho fijo: así caben en cualquier idioma.

## Crear aplicaciones para LOOK

Cualquier `.py` en `/usr/share/look/apps/` se carga al arrancar LOOK, en el mismo espacio de nombres
que LOOK: tiene `Window`, `T` (colores del tema), `FW`/`FH` (tamaño de letra), `d_button`, `d_field`,
`clip_text`, `clip_get`/`clip_set` y toda la libpy. Para salir en el menú PyOS basta con añadirse a
`LOOK_APPS`. Ejemplo completo: `/usr/share/look/apps/reloj.py` (reloj y cronómetro).

```python
class Hola(Window):
    def __init__(self):
        Window.__init__(self, "Hola", 300, 160)
        self.n = 0
        self.add_button(20, 80, 120, 30, "Púlsame", self.inc, True)

    def inc(self):
        self.n += 1
        self.redraw()

    def draw_content(self, g, x, y, w, h):
        g.append(("text", x + 20, y + 30, "Pulsado %d veces" % self.n, T["text"], None))

LOOK_APPS.append(("Hola", "app", Hola))
```

Coordenadas: `draw_content` recibe la esquina absoluta del contenido; `on_mouse(tipo, x, y, b)` recibe
coordenadas relativas al contenido y `tipo` es `down`, `up`, `drag`, `double`, `right` o `wheel` (con
`b` = pasos de rueda). Órdenes de dibujo: `rect`, `frame`, `text`, `vgrad`, `bitmap`, `image`.
Un plugin con errores de sintaxis no impide arrancar: LOOK avisa al inicio y sigue.

**Compatibilidad.** `LOOK_API` (hoy `2`) es la versión de esta interfaz. La 2 (PyOS 2.0) no
cambia nada de lo descrito aquí: añade ventanas de otros procesos (`/lib/look2.py`, ver
[`SDK.md`](SDK.md)). Un cambio que rompa plugins se anuncia en el CHANGELOG. Un plugin puede
protegerse así:

```python
if LOOK_API < 1:
    raise RuntimeError("este plugin necesita LOOK_API 1 o posterior")
```
