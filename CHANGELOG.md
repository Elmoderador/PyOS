# Changelog

## Versionado: U.P.S. (Update.Patch.Security)

Cada versión de PyOS es `U.P.S`:

| Número | Sube cuando… | Al subir… |
|---|---|---|
| **U** (Update) | hay una actualización funcional o evolutiva (funciones nuevas, cambios de comportamiento) | P y S vuelven a 0 |
| **P** (Patch) | hay correcciones generales de errores y mantenimiento que **no** son de seguridad, o contenido opcional nuevo (ver abajo) | S **no cambia** |
| **S** (Security) | hay correcciones o actualizaciones para resolver problemas de seguridad | P no cambia |

**Contenido opcional (desde la 3.1.0).** Añadir contenido que no cambia el comportamiento de
nada que ya exista y que solo se usa si alguien lo elige (fondos de escritorio, temas, imágenes
de ejemplo) cuenta como **P**, aunque venga con la pantalla mínima para elegirlo. Si además cambia
algo por defecto, una API (`LOOK_API`, syscalls) o el comportamiento de algo existente, es **U**.
Decisión del propietario del 4 dic 2026, para la 3.1.0 (101 fondos opcionales).

**P nunca reinicia S.** Cada número cuenta lo suyo y conserva su continuidad:

- Un Patch no incorpora correcciones de seguridad por definición. Si un Patch introduce sin
  querer una vulnerabilidad, sigue siendo un Patch: no es una actualización de seguridad ni la ha
  solucionado.
- Una corrección de seguridad cuenta en S aunque el código que cambia parezca un arreglo general.
- Una versión con correcciones generales **y** de seguridad sube P y S a la vez (cada componente
  del manifiesto de UC declara la suya, p. ej. `kernel=S,system=P`).
- Una versión con cambios funcionales sube U, lleve lo que lleve además.

Ejemplos: `2.0.0` → `2.0.1` (seguridad) → `2.1.1` (patch: S sigue en 1) → `2.1.2` (seguridad)
→ `2.2.3` (patch y seguridad) → `3.0.0` (update).

Lo comprueba `pyos/tools/ups.py`, y `scripts/release/construir_release.py --anterior <versión>`
se niega a construir una Release mal numerada (pruebas: `tests/test_ups.py`).

**Tipo en el manifiesto de UC (3.0).** `type` lista todos los tipos de la versión en el orden
U, P, S unidos con `+` (`type: P+S`), y es exactamente la unión de los `change` de sus
componentes, que admiten la misma forma (`change=P+S`). Una corrección de seguridad nunca queda
oculta por otro tipo: con `uc.tipos=S`, una versión `P+S` se instala sola. Compatibilidad:
- un manifiesto de un solo tipo se escribe igual que antes, byte a byte: los analizadores de la
  2.x (kernel y bootloader) lo leen. La 3.0.0 se anuncia como `type: U`;
- uno combinado lo rechaza un analizador 2.x (falla cerrado: nunca lo lee mal). El bootloader de
  la 3.0.0 lleva el analizador nuevo;
- un manifiesto antiguo con un solo `type` que era el mayor de sus componentes (p. ej. `type: P`
  con un componente `change=S`) se sigue aceptando, pero se lee por sus componentes (`P+S`).

Pruebas: `tests/test_uc_tipos.py`.

**Compatibilidad.** U.P.S. no dice por sí solo si algo deja de funcionar, así que las interfaces
de las que dependen otros llevan su propio número:

- `LOOK_API` (en `pyos/packages/look/lib/look/core.py`): la API de aplicaciones de terceros de
  LOOK (`Window`, `LOOK_APPS`, órdenes de dibujo, eventos).
- Las syscalls (`pyos/kernel/syscalls.py`): un número de syscall nunca se reutiliza para otra cosa.

Cuando una versión rompe alguna de ellas, su entrada empieza con **⚠ Cambio incompatible** y
dice qué hay que cambiar.

Las versiones se etiquetan en Git como `vU.P.S` y cada una tiene su Release con las imágenes de disco.

---

## 5.0.0 · Update «FUN Update»

U: funciones nuevas, sin cambios incompatibles. Las syscalls (ABI 4), los formatos de disco y de
paquete, los mensajes de los servicios y `LOOK_API = 2` no cambian. Lo que sí cambia de
comportamiento va marcado con ⚠ (idioma por defecto y textos del registro técnico). Se instala
por UC desde la 4.0.0, con arranque de prueba y vuelta atrás (probado con el código publicado de
la 4.0.0). Desde la 3.1.0 no está probado: primero, a la 4.0.0.

**Juegos (Bloque A)**
- Registro de juegos: un fichero `.game` por juego en `/usr/share/games` (o
  `/usr/local/share/games` los de paquetes opcionales). Tipos `terminal`, `ventana` (proceso
  propio con ventana de LOOK) y `look`. Ver `docs/JUEGOS.md`.
- API de juegos `/lib/games.py` (`GAMES_API = 1`): lista de juegos y récords **por usuario**
  (`~/.pyos/juegos`, las 10 mejores marcas). `highscore()` de `/lib/tui.py` y los récords de
  Buscaminas y Serpiente la usan; los récords de `/var/games` se importan solo si son tuyos.
- «Juegos» de LOOK es ahora un lanzador: todos los juegos instalados con tu mejor marca,
  puntuaciones, favoritos, ocultos y vista «Instalados». `arcade` lee el registro (mismo orden y
  números que antes; los nuevos, después).
- **Chess** en el Arcade: ajedrez con todas las reglas, contra la IA (tres niveles con tope de
  tiempo) o entre dos personas; récord = jugadas para ganar a la IA, por nivel.
- SDK: plantilla `juego` (`python3 -m pyos.tools.sdk nuevo <dir> juego`).
- Corregido (de la 3.x/4.0.0): con varias cuentas, un récord nuevo sobre el de otra cuenta
  cerraba el juego de terminal con `PermissionError` al terminar la partida.
- Corregido (de la 4.0.0): `pkg` instalaba los `usr/share/...` de un paquete opcional en
  `/usr/local/usr/share`, donde el kernel no los busca: sus apps de LOOK no aparecían. Ahora van a
  `/usr/local/share`. Lo ya instalado se quita igual.
- Paquetes: `arcade` 1.1.0, `juegos` 1.1.0.

**Arranque internacional y registro técnico (bloque UX, U1–U3)**
- La BIOS (selector de arranque, cargador, etapa 1 y la pantalla gráfica de pánico de KCFS) sale
  en el **idioma del sistema** (`sys.idioma`): el kernel lo guarda en la ESP (`state/lang`) al
  arrancar y al apagar, y el siguiente arranque ya lo usa. En un disco recién instalado, hasta el
  primer arranque, en inglés. El selector muestra el idioma y dónde se cambia.
- El **registro técnico va siempre en inglés**: mensajes del cargador, `dmesg` del kernel,
  líneas `svc:`/`svcd:`/`init:` y de los demonios, el texto de KCFS por la consola y el puerto
  serie, y `look: desktop ready in N ms`. Lo que lee una persona sigue en su idioma.
- ⚠ Para scripts que leen el registro: los textos han cambiado (p. ej. «init: lanzado» →
  «init: started», «Sistema detenido» → «System halted.», «escritorio listo» →
  «look: desktop ready»). Los validadores del repositorio aceptan los dos.
- No cambian (son datos, no mensajes): los estados del volumen cifrado, los nombres de los
  sucesos de auditoría ni el formato de `/proc/kcfs`.
- `start.py` y la etapa 1 son fijos (D13): Update Center no los cambia, así que sus mensajes en
  el idioma del sistema solo llegan a discos instalados con la 5.0.0. En discos actualizados
  siguen en castellano; el resto del arranque sí cambia.

**Idioma por defecto: inglés**
- ⚠ Sin `sys.idioma` en `/etc/pyos.conf`, PyOS sale ahora en **inglés** (hasta la 4.0.0, en
  castellano). Un disco nuevo empieza en inglés y la primera cuenta deja elegir (F4); al crearla,
  el idioma queda escrito.
- Actualizar no cambia el idioma: si un sistema ya tenía cuentas (o datos de la 2.x en `/root`) y
  nunca eligió idioma, init escribe `sys.idioma = es-ES` en el primer arranque de la 5.0.0.
- Los textos originales del código siguen en castellano (son las claves de los catálogos).

**Primera cuenta, PyOS Term y escritorio (bloque UX, U4–U6)**
- Primera cuenta: **F4** elige el idioma del sistema (la pantalla cambia al momento y la BIOS lo
  sigue desde el siguiente arranque). La barra es bilingüe («Idioma / Language») para que la
  encuentre quien no lee el idioma actual.
- Inicio de sesión, primera cuenta y recuperación: **F3** muestra u oculta las contraseñas del
  formulario (nunca empiezan visibles). El inicio de sesión propone el último usuario que entró
  (solo el nombre, en `/var/lib/login/ultimo`; el invitado no se recuerda): Intro lo acepta y lo
  primero que se teclea lo sustituye.
- Traducidas a los 8 idiomas las pantallas de inicio de sesión y las peticiones de permiso de
  authd (96 textos): desde la 3.0 solo estaban en castellano e inglés.
- `/lib/secureui.py` (aditivo): `values=`, `reveal=`, `choose()`; las flechas ↑/↓ ya no se
  descartan en `_keys_text` (en los formularios siguen sin hacer nada).
- PyOS Term: una orden que no existe sugiere la más parecida («¿quisiste decir «ls»?»); si la
  última orden falló, el prompt empieza por su código (`[127] `; el `# ` del final no cambia);
  Tab completa solo carpetas tras `cd` y órdenes tras `elevar`; al entrar dice versión e idioma.
- Escritorio: un icono por cosa (Monitor en el sitio de Procesos; fuera Explorador y Monitor
  repetidos al final; los cuatro siguen en el menú de inicio) y columnas algo más anchas, para que
  nombres como «Calculadora» no se partan.
- Selector: el lema usa «-» en vez de «—», que la consola de texto UEFI no tiene.

**Control Center y personalización (Bloque B)**
- El Control Center absorbe Ajustes: sus pestañas son secciones del Control Center. «Ajustes»
  sigue en el menú y abre la sección que toca.
- Secciones nuevas: **Iconos** (cambiar el icono de un acceso del escritorio), **Perfiles**
  (guardar y volver a aplicar con nombre la configuración de LOOK, `~/.pyos/perfiles/`) y
  **Atajos de teclado** (`atajo.<acción>=<tecla>`, con teclas reservadas y sin pisar otras).
- Temas en fichero `.tema` (`/usr/share/look/temas`, `/usr/local/share/look/temas`) con
  comprobación de contraste WCAG 4,5:1; los que no llegan no se ofrecen y se dice por qué.
  Incluidos «Atardecer» y «Océano». Las tarjetas de tema de Apariencia pasan a varias filas.
- La barra lateral del Control Center se desplaza (marcas ^/v) cuando no caben las 18 secciones.

**Escritorio (Bloque C)**
- Teclado PS/2 (aditivo): con LOOK en pantalla el kernel manda las combinaciones con
  modificadores (`ESC[1;mX`, `ESC[n;m~`) y Super suelta sola abre el menú. En consola no cambia.
- Super+flechas encaja ventanas (mitades, cuartos, maximizar, minimizar); arrastrar a una esquina
  deja un cuarto de pantalla.
- LOOK recuerda dónde dejaste cada ventana (`recordar_sitio=no` lo apaga).
- Panel «Todas las apps» (Alt+A y menú de inicio), por categorías y con filtro al escribir.

**Herramientas (Bloque D)**
- Archivos: orden por nombre/tamaño/fecha (F3), salto al escribir, Inicio/Fin, espacio libre del
  volumen; al subir de carpeta queda seleccionada la que dejas.
- Procesos: columnas UID y NICE, «Solo los míos», bajar y subir prioridad. Orden nueva `renice`.
- Avisos: silenciar por origen («Silenciar este tipo», `avisos_silenciados`); `notify --app`.

**BUS RUNNER**
- Juego nuevo de LOOK, propio de PyOS: un paquete de datos esquiva procesos zombi, interrupciones,
  cortafuegos y pánicos de KCFS por el bus; bytes, bloques de 4 KiB y mejoras (elevar, caché,
  sync). Récords por cuenta y entrada en el lanzador de Juegos. Ver `docs/JUEGOS.md`.
- Trae un huevo de pascua con el aspecto de la pantalla de pánico (código `EASTER EGG`). Es solo
  dibujo dentro de la ventana del juego: el kernel no interviene y no se guarda ningún informe.

**Movimiento y fondos (Bloque E)**
- Animaciones cortas al abrir, cerrar y minimizar (contorno en 4 pasos, ~120 ms, sin repintado
  continuo). Se apagan en Apariencia o con «Reducir movimiento».
- Fondo «Montes según la hora» (amanecer, día, atardecer, noche), que cambia al pasar de franja.
- LOOK envía en cuanto se dibuja cada región que lleva una imagen: con varias tiras dañadas
  (contorno, animaciones) Paint o Imágenes ya no juntan varias copias de su imagen en memoria.
- Los temas `.tema` se leen cuando hacen falta, no en cada arranque de LOOK.

**Idiomas y pruebas**
- Textos nuevos de los bloques B–E traducidos a los 8 idiomas. La bienvenida de PyOS Term y
  «¿quisiste decir…?» (bloque UX) no estaban traducidas: en un disco nuevo salían en castellano.
- Prueba de actualización desde el código publicado de la 4.0.0 (`tests/test_migracion_500.py`):
  se confirma con los datos y el castellano intactos, y con un fallo forzado vuelve sola a la 4.0.0.

## 4.0.0 · Update «Chaos Update»

U: funciones nuevas y cambio de API (ABI 4: syscalls 128–132). Sin cambios incompatibles: las
syscalls 0–127, los formatos de disco y de paquete 1/2 y los mensajes 3.x de los servicios
siguen igual. Se instala por UC desde la 3.1.0, con arranque de prueba y vuelta atrás (probado
con el código publicado de la 3.1.0). Desde la 3.0.0 no está probado: primero, a la 3.1.0.

**Kernel y base**
- PVM: el contador de instrucciones no contaba lo ejecutado antes de una syscall, de una
  excepción o del final. Un bucle de excepciones de cualquier usuario congelaba el sistema
  entero (corregido).
- KCFS: pánicos clasificados, informe acotado y protegido contra fallos propios, visible con
  LOOK en pantalla (antes el escritorio se quedaba congelado sin mensaje), guardado en la ESP
  (dos ranuras) y avisado en el arranque siguiente. `/proc/kcfs` y contador de oops.
- KCFS: pantalla de pánico gráfica (fondo de PyOS, qué ha pasado en palabras normales, qué
  hacer y un recuadro con los detalles técnicos) encima del texto de siempre. Si no hay
  framebuffer rápido o el dibujo falla, queda el texto.
- PyCore: latido de servicios (svcd reinicia un servicio colgado en ≤ 9,4 s). Proveedores de
  `/proc` separados del kernel principal.
- Contratos de servicios versionados (`/lib/svcapi.py`, `docs/API_SERVICIOS.md`).

**Seguridad**
- `httpd` ya no puede configurar la red (`net.bind`).
- authd ya no se queda bloqueado por un cliente que conecta y no envía nada.
- Pantalla de contraseña en modo texto (`elevar`, login, Ctrl+Alt+Supr): lo tecleado antes de
  que aparezca la petición se descarta siempre, y varias teclas que llegan en la misma lectura
  ya no se pierden (con «ana⏎clave⏎» de golpe, se perdía «clave»).
- Políticas por aplicación: techo de capacidades por programa (`/etc/pyos/apps.policy`).
- Cortafuegos con estado (entrada y salida; protocolo, puerto, uid y red), `netd` y
  `cortafuegos`. Por defecto, todo permitido, como en la 3.x.
- Paquetes de terceros (PYOSPKG 3) con un anillo de claves propio, separado del del sistema y
  que nunca vale para UC. Las capacidades declaradas las aplica el kernel.

**Almacenamiento**: cuotas por usuario sin cambiar el formato (`almacenamiento cuota`).

**LOOK y Control Center**
- Control Center (Alt+C): Panel, Actualizaciones, Seguridad, Red y cortafuegos,
  Almacenamiento, Desarrollo y paquetes, Monitor (con historial) y Registros. Todo con teclado;
  las acciones administrativas piden confirmación y elevar.
- Atajos configurables.
- El buscador global (Alt+L) encuentra las secciones del Control Center.
- Todos los temas cumplen WCAG 2.1 AA (el de contraste, AAA).

**Idiomas**: los textos nuevos de la 4.0 (186) están traducidos a todos los idiomas de PyOS
(en, pt, ca, eu, gl, de, fr e it), con sus variantes pt-BR, ca-valencia y es-419. Siguen en
castellano en pt, ca, eu, gl, de, fr e it unos 200 textos de cuentas, cifrado y seguridad que ya
lo estaban en la 3.x. Las traducciones no las ha revisado todavía ningún hablante nativo.

**Aplazado** (ver `docs/INFORME_FINAL_4.0.0.md`): IPv6, diario de PyFS, `pkgd`, PyJIT,
PyLang y acceso remoto por red.

## 3.1.0 · Patch

Versión P (`type: P` en el manifiesto de UC): 3.0.0 → 3.1.0, S sigue en 0. Contenido opcional,
según la nota de «Contenido opcional» de arriba, y un acceso directo a la sesión de invitado que
ya existía. Nada cambia si no lo eliges: el fondo por defecto sigue siendo el degradado del tema
y el invitado sigue desactivado.

### 101 fondos de escritorio
- **Ajustes → Apariencia → «Fondos de PyOS...»** abre una galería con miniaturas, por páginas.
  Clic o Intro pone el fondo; flechas, Re Pág / Av Pág, Inicio y Fin para moverse con el
  teclado; «Degradado del tema» vuelve al de siempre. Se guarda en `~/.look.conf` como
  `wallpaper=fondo:N`.
- Degradados, paisajes (montañas, mar, noche, desierto, ciudad...), geométricos (rayas,
  chevrones, anillos, tableros, Bauhaus, Mondrian, synthwave...), fondos de PyOS (núcleo,
  paginación, paquetes de red, actualización A/B...), estaciones y colores lisos tranquilos.
- **100 · Orgullo LGTBIQ+ y trans**: la bandera arcoíris de 6 franjas (Gilbert Baker) con un
  corazón con los colores de la bandera trans (Monica Helms). Es un diseño propio: no es la
  bandera Progress de Daniel Quasar, que tiene licencia CC BY-NC-SA 4.0 (no comercial) y no
  encaja con la Apache-2.0 de PyOS.
- **101 · Orgullo femboy**: la bandera femboy de 7 franjas.
- No son ficheros de imagen: cada fondo es una receta de capas
  (`pyos/packages/look/lib/look/fondos.py`) que se dibuja al elegirlo, a 1/4 de la resolución de
  la pantalla, y el kernel la amplía como cualquier fondo de imagen. Los 101 ocupan unos 35 KB de
  código en vez de unos 19 MB de BMP de 320x200.
- Se dibujan fila a fila con rebanadas de bytes, nunca píxel a píxel: un fondo típico son unas
  27.000 instrucciones de la PVM a 1024x768 (alrededor de 1 s en QEMU sin aceleración; mucho
  menos con KVM o VirtualBox) y ninguno pasa de 160.000. La galería dibuja 12 miniaturas por
  página.
- Nombres traducidos a todos los idiomas de PyOS (en, pt, ca, eu, gl, de, fr, it y variantes).

### Inicio de sesión: invitado con F2
- Con la sesión de invitado activada (`elevar conf set sesion.invitado si`; sigue
  **desactivada por defecto**), la pantalla de inicio muestra **«F2 · ENTRAR COMO INVITADO (NO
  SE GUARDA NADA)»**, en la consola y en la pantalla gráfica. Es la misma sesión de invitado de
  la 3.0 (usuario `invitado`, carpeta temporal que se borra al salir), a una tecla. Sin
  activarla no aparece y F2 no hace nada.
- Los formularios seguros (`/lib/secureui.py`) leen F1-F4: antes, F2 llegaba como Esc más dos
  letras y cancelaba el formulario. Una tecla de función sin uso ya no cancela ni escribe nada,
  tampoco en las peticiones de elevación de authd.
- La pantalla de inicio está traducida a todos los idiomas (en la 3.0.0 solo al inglés).

### Pruebas
- `tests/test_secureui_acciones.py` y
  `tests/test_v3_sesiones.py::test_f2_entra_como_invitado_y_sin_activarlo_no_aparece`.
- `tests/test_fondos.py`: los 101 a varios tamaños, la PVM da exactamente los mismos bytes que
  CPython, ninguno pasa del presupuesto de instrucciones, las banderas 100 y 101.
- `tests/test_look.py::test_galeria_de_fondos`: de punta a punta en la máquina emulada (abrir la
  galería, ir con el teclado al 101 y al 100, comprobar el escritorio y `~/.look.conf`).

## 3.0.0 · Update

Versión U (`type: U` en el manifiesto de UC). Incluye todo lo preparado para la 2.1.0, que no
llegó a publicarse por separado, y las correcciones de durabilidad que también afectan a la
2.0.1. Detalles del modelo de seguridad en `docs/SEGURIDAD_3.0.md`; límites conocidos al final
de esta sección.

### ⚠ Cambio incompatible: usuarios y permisos
- **Cuentas e inicio de sesión.** El primer arranque pide crear la cuenta de administrador (si
  `/root` tiene tus datos de la 2.x, pasan a ella). Después, cada arranque pide usuario y
  contraseña, en la consola o en una pantalla gráfica con LOOK. Hay sesión de invitado
  (desactivada por defecto), entrada automática opcional (un solo usuario, como la 2.x) y una
  entrada «PyOS (recuperación)» en el menú de arranque para una contraseña olvidada.
- **Lo que lanzas ya no es administrador.** Tus programas tienen solo `power`, `lx` e
  `ipc.register:*`. Configurar la red, arrancar o parar servicios, instalar paquetes o
  actualizaciones y cambiar la configuración del sistema se piden con
  **`elevar orden ...`**: authd pide la contraseña de un administrador en una pantalla de
  confianza (encima de LOOK, si está abierto) y ejecuta la orden. Qué cambiar en tus guiones:
  `svc start x` → `elevar svc start x`; `pkg install p` → `elevar pkg install p`;
  `uc instalar` → `elevar uc instalar`; `conf set uc.auto no` → `elevar conf set uc.auto no`.
  `uc buscar`, `uc descargar`, `uc estado` y cambiar el idioma o la accesibilidad siguen sin
  permiso.
- **Permisos en los ficheros.** Dueño y permisos al estilo Unix (con grupos: ver «Grupos» más abajo). Tu carpeta es solo
  tuya (700); `/etc`, `/var` y `/usr/local` son del sistema; `/tmp` es de todos con bit pegajoso.
  Los ficheros de una 2.x quedan como «heredados» (de uid 0, legibles por todos) y los de tu
  carpeta pasan a ti. Volver a la 2.0.1 y regresar no estropea nada.
- **ABI 3** (syscalls 114–122: getuid, cred_info, tty_claim, secure_begin, secure_end, chmod,
  chown, audit_read, audit_log). Ninguna syscall anterior cambia de número. `kill`,
  `cap_get` de otro proceso y `setfg` ya no actúan sobre procesos de otro usuario o sesión
  (`-EPERM`), y los ficheros ajenos dan `-EACCES`.
- **LOOK_API no cambia.** Las apps de terceros siguen funcionando; si guardaban algo en
  `/root` o `/etc`, deben usar `home_dir()`. Instalarlas en `/usr/local/share/look/apps` es
  cosa del administrador.

### Nuevo
- **PySecurity**: `pysecurity` y la ventana *Seguridad* de LOOK (Sistema…). Muestran el estado
  de verificación, el anti-retroceso, el sello de tiempo de UC y las alertas, y los sucesos de
  seguridad (denegaciones, elevaciones, sesiones, contraseñas fallidas) que guarda el kernel.
- `usuarios` (crear, quitar, cambiar la contraseña) y `elevar`.
- LOOK: «Cerrar sesión» en el menú PyOS; ajustes, ventanas abiertas y registro por cuenta
  (`~/.look.conf`, `~/.look.workspace`, `~/.look.log`).
- `wget` con `https://` y para ficheros grandes (hasta 64 MiB, escribe según llega, muestra el
  progreso y no deja ficheros a medias). Antes, más de 1 MiB fallaba.

### Seguridad
- **Cifrado de los datos: EXPERIMENTAL, NO VALIDADO y opcional.** `usuarios cifrar` (con un
  administrador, tras un aviso) cifra el volumen de datos con su contraseña y da una clave de
  recuperación (hay que apuntarla). Al encender, el kernel pide la contraseña de cualquier
  cuenta o la clave antes de montar nada. Lo que ya había se cifra en segundo plano y aguanta
  cortes de luz. `usuarios cifrado | cifrar | clave-recuperacion`. Con los datos cifrados no se
  puede volver a una 2.x. Syscalls 124–127 (`vol_info`, `vol_setup`, `vol_slot`,
  `vol_recovery`). La construcción (`wb4-shake256-blake2b`) es propia de PyOS, sin revisión
  externa ni autenticación por bloque: **no la uses como única protección de datos sensibles**
  (especificación y riesgos: `docs/CIFRADO_VOLUMEN.md`).
- **Entropía de hardware.** Python.efi lleva un parche nuevo (`rdrand64`, `efi_rng`) y el kernel
  mezcla EFI_RNG_PROTOCOL o RDRAND en su depósito al arrancar. Las claves del cifrado solo se
  crean con entropía fresca de hardware: sin ella, `usuarios cifrar` se niega.
- **Contraseñas de 12 caracteres como mínimo** (antes 4) y PBKDF2-HMAC-SHA256 con 600 000
  iteraciones (antes 30 000 en las cuentas y 100 000 en el cifrado). Las cuentas ya creadas
  siguen entrando con su contraseña.
- **Servicios sin root.** eventd, confd, logd, httpd y ucd corren cada uno con su usuario y solo
  son dueños de lo que escriben; los de `/etc/svc` usan `uid:` o el 99. Antes eran uid 0 y un
  fallo en uno (httpd atiende la red) daba escritura sobre `/etc/pyos/users` y todo lo de root.
  `spawn` acepta `limits` (`mem`, `cpu`; solo más bajos).
- **La copia de /etc de una actualización dejaba leer las contraseñas** (en el desarrollo de la
  3.0, con el código de copia heredado de la 2.x; la 2.0.1 no tiene cuentas y no le afecta):
  se hacía sin permisos, así que hasta confirmar la versión nueva cualquiera leía los hashes de
  `/etc/pyos/users`, y tras una vuelta atrás ese fichero quedaba con 644. Ahora la hace init al
  empezar la prueba, solo para root y con dueños y permisos, y la restauración los conserva.
- Credenciales selladas en los canales: confd, svcd, ucd, eventd y authd saben quién les habla
  sin poder ser engañados con un pid reutilizado (antes `cap_get(pid)`); confd ya no deja
  cambiar la configuración del sistema a cualquiera.
- `/dev/hda` (el disco en bruto) exige la capacidad `disk.raw`.
- `uc volver` exige permiso de administrador; uc-lite ya no gana `update.stage` al ejecutarse.
- El volumen de sistema ocupa un 36 % menos (3,8 MiB → 2,4 MiB con el mismo contenido): cabe de sobra en un fichero
  de PyFS y se descarga antes.

### Grupos
- Cada cuenta con su grupo propio (gid = uid) y grupos compartidos en `/etc/pyos/groups`; el
  VFS aplica los bits de grupo. Órdenes nuevas `chgrp` y `chmod`; `usuarios grupos` y
  `usuarios grupo crear|quitar|añadir|sacar` (con administrador); `ls -l` enseña el gid.
- Syscall 123 `chgrp`; `spawn` acepta grupos (sin `auth`, solo los propios).

### Tecla de atención segura (Ctrl+Alt+Supr)
- Ctrl+Alt+Supr ya no reinicia: abre la **pantalla segura** de PyOS (volver, bloquear, cerrar la
  sesión, reiniciar, apagar), a la que el kernel da teclado y pantalla antes de que corra nada
  más. Durante una petición de authd, la marca como comprobada.
- Durante el modo seguro, nadie más escribe en la consola (antes, solo se impedía leer).
- El log del kernel limpia los caracteres de control: una ruta denegada con secuencias ANSI ya
  no llega a la consola (permitía pintar una petición falsa a través del kernel).

### Durabilidad (prueba de los tres apagones en QEMU+OVMF)
- **`sync` no llegaba al disco en UEFI (también en 2.0.1).** El driver FAT del firmware guarda
  las escrituras en su caché del volumen hasta `Flush()`/`Close()` y `FatFileDisk.flush()` solo
  hacía `fflush`: un fichero guardado con `sync` desapareció tras un corte. Ahora `flush`
  cierra y reabre `disk.img` (FatClose vacía esa caché).
- **La caché de bloques se escribe cada 5 s** aunque nadie haga `sync` (antes, solo al apagar o
  al llenarse: un corte a los 5 s de crear la primera cuenta la perdía y el siguiente arranque
  volvía a ofrecer el asistente). Las cuentas se guardan con `sync` antes y después del
  `rename`.
- Pruebas: `test_v3_apagones.py` (corte de luz en el guion emulado) y `test_uefi_disk_flush.py`.

### Mejorado
- **LOOK abre 5,8 veces más rápido: 8,6 s → 1,5 s** (QEMU con OVMF, la configuración del QA;
  el escritorio queda listo a los 4,7 s de arrancar el kernel en vez de a los 13,5 s). El código
  del sistema ya no se compila cada vez que se abre: `mkimage` lo compila al construir la
  imagen y lo guarda en `/lib/pyos/pvmcode`, dentro del volumen de sistema verificado y firmado.
  El kernel solo lo usa si la fuente es idéntica byte a byte; si falta, está dañado o es de
  otra versión del compilador, compila como antes. Tus propios programas se compilan igual
  que siempre.
- **Mismos números de línea en el host y en UEFI.** El AST de CPython 3.6 (el de UEFI) y el de
  3.8+ numeraban distinto docstrings, tuplas y decoradores; ahora el compilador da lo mismo en
  los dos, y los errores señalan la misma línea en el emulador y en la máquina real.
- **Catálogos de idioma un 39 % más pequeños** (521 KB → 319 KB): los textos originales van una
  sola vez en `/usr/share/locale/<dominio>.ids` y cada idioma guarda solo sus traducciones
  (formato `#PYOS-CAT 2`). Las actualizaciones pesan menos y se descargan antes. Si la lista y
  un catálogo no coinciden, ese catálogo se ignora: mejor en castellano que traducido mal.
- **Estados de los procesos traducidos** en Procesos y en `monitor` (antes salían `running`,
  `blocked`... en inglés). La línea de memoria de Procesos sale en el idioma del usuario.
- **Nombres de los iconos del escritorio en dos líneas** cuando no caben, en vez de pisar el
  icono de al lado (pasaba en euskera, alemán...).
- **Teclas fijas con indicador:** la barra de tareas enseña qué modificadores esperan a la
  próxima tecla («Ctrl + Mayús +»). Era una de las limitaciones de la 2.0.0.

### Update Center
- **Varios tipos a la vez** en el manifiesto (`type: P+S`) y `uc.tipos=S` instala una versión
  con correcciones de seguridad aunque traiga también un Patch; un U nunca se instala solo.
  Term, LOOK (ventana, centro de avisos) y `notify --historial` dicen siempre si trae arreglos
  de seguridad. Ver «Tipo en el manifiesto de UC» arriba.
- La 3.0.0 se publica como `type: U` (un solo tipo): la lee el UC de la 2.0.1.

### Límites conocidos de la 3.0.0
- El cifrado es experimental (ver Seguridad). Un equipo que se **actualiza desde la 2.0.1** por
  UC conserva su Python.efi (UC no lo cambia), sin entropía de hardware: en él no se puede
  activar el cifrado hasta instalar la 3.0.0 desde la imagen.
- Los equipos sin RDRAND ni EFI_RNG_PROTOCOL no pueden cifrar.
- Con 600 000 iteraciones, comprobar una contraseña dentro de Python.efi es lento sin
  aceleración (medido en QEMU sin KVM: `docs/qa/REGRESION_3.0.0.md`); en un PC real no se ha
  medido.

---

## 2.0.1 — 2026-11-24 · Seguridad

Solo arreglos de seguridad (S de U.P.S.): ninguna función nueva para el usuario, ningún cambio de
syscalls ni de `LOOK_API`. Se actualiza desde la 2.0.0 con el Update Center (`uc buscar` →
`uc instalar` → reiniciar) o con el paquete `.ucb`.

**Anti-retroceso.** La 2.0.1 sube el índice de anti-retroceso del kernel y del sistema. Una vez
confirmada (el primer arranque bueno), **`uc volver` ya no puede volver a la 2.0.0**: es a
propósito, para que nadie pueda devolver la máquina a una versión con estos fallos. Mientras
la 2.0.1 no esté confirmada, si no arranca bien, la máquina vuelve sola a la 2.0.0 como siempre.

### Update Center: sello de tiempo contra la congelación
Hasta ahora, un servidor (o una raíz TLS añadida, o `uc.api` cambiado) podía esconder una versión
nueva y la máquina se quedaba para siempre en la vieja creyéndose al día (límite conocido de la
2.0.0, «ataque de congelación»).

- **Sello de tiempo firmado `UCTIME 1`** (tipo TUF, formato en `docs/SDK.md`): dice cuál es la
  última versión de cada canal, con el hash de su manifiesto, y caduca a los 35 días. Lo firma
  una clave de sello aparte (la parte pública va en el volumen de sistema verificado,
  `/usr/share/pyos/uc-timestamp.keys`) y se renueva cada mes en la Release `uc-timestamp`.
- `uc buscar` **se para** si el sello firmado anuncia una versión que el servidor no ofrece, o la
  ofrece con otro manifiesto: «posible ataque de congelación».
- Si no se puede confirmar (no hay sello, está caducado, es del futuro o es más viejo que uno ya
  visto), **avisa y sigue**: nunca instala nada sin firma, igual que antes, y `uc estado` lo
  enseña como «sin confirmar». Dicho claro: quien controle el servidor todavía puede esconder
  el sello entero (y entonces solo hay aviso) o servir uno viejo pero sin caducar (congelación
  de 35 días como mucho). Es la misma garantía que da TUF con su rol de *timestamp*.
- Si el sello no se renueva en 35 días, todas las máquinas pasan a «sin confirmar».
- `uc estado` dice si la última versión está **confirmada**, **sin confirmar** o si el servidor
  **esconde versiones**.
- La 2.0.0 ignora la Release `uc-timestamp` (no es una versión), así que publicarla no le afecta.

### Red y HTTPS (`/lib/https.py`)
- **URL:** se rechazan caracteres de control y espacios (antes se podían inyectar cabeceras en la
  petición), puertos fuera de 1–65535 y hosts con `@`, `\`, `?` o `#`.
- **Redirecciones:** solo `https://…` o rutas que empiezan por `/` (en el mismo host y puerto).
  Antes, una relativa rara como `evil.test/x` acababa pidiendo a otro host.
- **`chunked`:** tamaño de trozo en hexadecimal de hasta 8 cifras, línea de hasta 64 bytes, límite
  comprobado **antes** de leer y CRLF obligatorio tras cada trozo. Antes, un trozo anunciado de
  2 GiB se iba acumulando en memoria.
- **Descargas reanudadas:** solo se acepta `206` si `Content-Range` empieza donde se pidió, o un
  `200` que reescribe el fichero desde cero. Antes, un `206` de otro trozo dejaba el fichero
  mezclado y un `200` se añadía al final.
- Cifras de estado, tamaños y versiones: solo cifras ASCII (`'³00'` hacía caer el cliente con una
  excepción no controlada).
- **`Retry-After`:** como mucho 24 horas. Antes, un servidor podía bloquear el Update Center
  durante años.
- **DNS** (kernel): solo se aceptan respuestas que vienen del servidor DNS configurado, desde el
  puerto 53, con una sola pregunta, el bit de respuesta y **la misma pregunta que se hizo**
  (RFC 5452). Lo demás se descarta sin cerrar la consulta.

### TLS y certificados
- TLS 1.3: los mensajes del servidor tienen que llegar en orden (EncryptedExtensions →
  Certificate → CertificateVerify → Finished), cada uno una vez.
- Un mensaje después del handshake que anuncia más del máximo se rechaza al ver la longitud
  (antes esperaba a juntar hasta 16 MiB en memoria).
- Un handshake mal formado da `TLSError`, no una excepción cualquiera.
- X.509: una extensión **crítica** desconocida (p. ej. `nameConstraints`) hace rechazar el
  certificado, como pide RFC 5280. Antes, una CA limitada a ciertos dominios se aceptaba como CA
  sin límites.

### Formatos
- `json`: UTF-8 no válido da `JsonError` (antes, `UnicodeDecodeError` sin controlar); el tope de
  tamaño se mide en bytes.
- `.ucb`: como mucho 64 registros de claves, y una parte más grande de lo que queda del tamaño
  declarado se rechaza. Antes leía miles de registros antes de fallar.
- Releases: como mucho 32 registros de claves por Release, en línea y en `.ucb`.
- `pkg`: cabeceras con bytes no válidos dan «paquete no válido»; el tamaño solo admite cifras
  ASCII (aceptaba `+1`).

### Pruebas
- Banco de ataques `tests/secbench201.py`: los **mismos 14 ataques** contra el código de la 2.0.0
  y de la 2.0.1. En la 2.0.0 funcionan los 14; en la 2.0.1 se bloquean los 14.
- Fuzzer con estado de las syscalls `update_*` (con la capacidad `update.stage`): el conjunto A
  no cambia nunca por una secuencia hostil.
- Pruebas nuevas: `test_uctime` (sello, de extremo a extremo con un GitHub falso),
  `test_https_hardening`, `test_tls_hardening`, `test_x509_hardening`, DNS suplantado.
- Informe: `docs/security/v2.0.1/README.md`.

### Kit de publicación
- Clave nueva de sello de tiempo: `release.py keygen-timestamp` y `release.py timestamp`.
- `construir_release.py` construye imágenes y assets del Update Center desde la **misma**
  compilación, con un solo `SHA256SUMS`; `verificar_release.py --con-uc --sello` comprueba que el
  manifiesto de las imágenes es el de los assets y que el sello es válido.

---

## 2.0.0 — 2026-11-23 · Born from Update Center

Syscalls nuevas a partir de la 80 (ABI 2: `sysinfo()["abi"]` vale 2 y `sysinfo()["since"]` dice desde qué
ABI existe cada una); las 0–79 no cambian de significado (la 26, `statfs`, acepta ahora una ruta
opcional).

### ⚠ Cambios incompatibles
- **Un disco 1.x no arranca con la 2.0.** Disco nuevo + `python3 -m pyos migrate` (copia `/root`
  y `/etc`; el disco 1.x solo se lee). Ver `docs/INSTALAR_ACTUALIZAR_RECUPERAR.md`.
- **`/bin`, `/sbin`, `/lib` y `/usr` son de solo lectura** (volumen de sistema verificado):
  escribir ahí da `EROFS`. Lo del usuario va a `/usr/local` (`pkg` lo hace solo) y las rutas de
  `/bin`, `/sbin`, `/lib` y `/usr/share` lo encuentran ahí.
- **`LOOK_API` vale 2.** La API de apps dentro de LOOK no cambia (las de la 1.x funcionan igual)
  y la 2 añade ventanas de otros procesos. Lo que se rompe es la comprobación que recomendaba
  `docs/LOOK.md` en la 1.x (`if LOOK_API != 1: raise ...`): cámbiala por `if LOOK_API < 1`.
- **Capacidades por proceso:** la shell, LOOK y los programas del usuario ya no pueden usar
  `update.*`, `disk.raw` ni `sys.nice` (bajar la prioridad sigue permitido).
- LOOK y arcade son parte del sistema: se actualizan con UC y `pkg remove look` lo rechaza.

### Update Center y arranque A/B
- Arranque en dos conjuntos A/B (kernel + volumen de sistema) con manifiesto firmado
  (Ed25519); etapa 1 fija y `bootloader.zip` en dos copias en la ESP; registro de arranque,
  almacén de claves y estado de la etapa 1 por duplicado; 3 intentos para una versión nueva,
  *watchdog* del kernel y vuelta atrás automática con restauración de `/etc`.
- Volumen de sistema de solo lectura verificado por bloques (árbol de hashes tipo dm-verity).
- Almacén de claves con registros firmados: rotación y revocación sin reinstalar.
- `uc estado | buscar | descargar | instalar | importar | historial | volver`; `uc-lite`
  (siempre disponible, también sin `ucd`); `ucd` (estado, historial, política automática).
- **En línea (D3):** cliente de Releases de GitHub con TLS 1.3 en Python puro
  (`TLS_CHACHA20_POLY1305_SHA256`, X25519, certificados ECDSA P-256/P-384 y RSA), HTTP/1.1 con
  redirecciones, `chunked` y descargas reanudables; solo instala lo que esté firmado con una
  clave del sistema. Política `uc.auto` / `uc.tipos`; nunca reinicia por su cuenta.
- **Sin red:** paquete `.ucb` (`uc importar fichero` o `-` desde la entrada estándar).
- Herramienta del propietario `pyos/tools/release.py` (claves, assets de la Release, `.ucb`).
- Entrada «PyOS (versión anterior)» en el selector de arranque.

### Sistema
- Capacidades por proceso (`cap_get`/`cap_drop`, herencia, capacidades de fichero del sistema,
  canales reservados). `/proc/<pid>/status` muestra `Caps:`.
- Paquetes firmados `PYOSPKG 2` (syscall 110) en el repositorio del sistema.
- `svcd`: salud de los servicios esenciales; un servicio que arranca pero no responde no cuenta
  como sano (no se confirma una actualización con `ucd` colgado).
- `eventd`: permisos por tema y historial de avisos en `/var/lib/notify/history`.
- Criptografía en el kernel (syscall 112, por pasos para no parar el planificador):
  ChaCha20-Poly1305, X25519, ECDSA P-256/P-384, RSA PKCS#1 v1.5/PSS, SHA-2, HMAC.
- Con `kdiag=1` en la línea del kernel, `/proc/latency` informa también de la llamada más lenta
  de cada syscall (`slow_syscalls`) y de la rodaja y la medida de memoria más lentas.
- Corregido antes de publicar (regresión de la rama, no está en 1.x): un proceso que solo hacía
  syscalls rápidas no se expropiaba nunca (ver el informe de seguridad).

### Programas
- **Term 2.0** (`term`): hasta 9 sesiones (Alt+1..9, Alt+N, Alt+X); la shell avisa del estado
  de UC al entrar.
- `monitor` (CPU, memoria, procesos, almacenamiento, servicios), `diag` ampliado (integridad
  completa del sistema, arranque, claves; `-o fichero`), `notify`.
- **LOOK (Desktop 2.0):** 4 escritorios (Alt+1..4 o las marcas del botón PyOS), ventanas de
  otros procesos (`/lib/look2.py`), lanzador con búsqueda (Alt+L), Monitor, Diagnóstico,
  Actualizaciones, centro de avisos, Explorador (pestañas, búsqueda, vista previa), editor con
  resaltado de Python, interfaz de Paquetes, «Recordar ventanas» en Ajustes.
- **SDK:** `docs/SDK.md` (tabla de syscalls generada y comprobada), plantillas de programa y de
  ventana, `python3 -m pyos.tools.sdk nuevo | empaquetar | firmar`.

### Arranque UEFI
- **Python.efi con parches de PyOS** (`pyos/uefi/patches/`): `edk2.writemem` copiaba desde una
  dirección equivocada (longitud de 8 bytes escrita en un `int`), y PyOS lo aprovechaba copiando
  desde la página física 0. En un firmware que protege la página 0, LOOK se quedaba colgado con
  un fallo de página al arrancar. Ahora la copia rápida usa `writemem` corregido y nunca toca la
  página 0; sin el parche, el camino lento.
- LOOK muestra su versión real (2.0.0; ponía 1.0.0).
- Validación de arranque por hipervisor antes de entregar (`docs/VALIDACION_ARRANQUE.md`,
  `scripts/validate_boot_qemu.py`, `tests/qa/vbox_validate.ps1`).

### Idiomas
- **PyOS habla 9 idiomas (14 variantes):** castellano de España (el original) y de Latinoamérica,
  inglés de EE. UU. y del Reino Unido, portugués de Portugal y de Brasil, catalán (central,
  valenciano y de Andorra), euskera, gallego, alemán, francés e italiano. Se elige en
  Ajustes > Idioma o con la orden nueva `idioma <código>` (`idioma lista` los enseña).
- Todo lo que ve el usuario está traducido: LOOK, sus aplicaciones, la shell, las órdenes, los
  juegos, el Update Center y los mensajes de `init`. **El registro del kernel sigue en
  castellano** (es para diagnosticar) y los textos de error del sistema (`strerror`) siguen en
  inglés, como en Linux.
- Catálogos en `/usr/share/locale/<código>/<dominio>.cat`; la clave es el texto original
  (`tr()` / `trn()` en libpy, también para apps de terceros). Las variantes solo guardan lo que
  cambia respecto a su idioma base. Herramienta `python3 -m pyos.tools.i18n` (candidatos,
  extraer, comprobar, estado) que comprueba marcadores `%s` en orden, glifos y saltos de línea.
- Las traducciones no las ha revisado todavía ningún hablante nativo.

### Accesibilidad
- **Ajustes > Accesibilidad**, en cinco grupos con una explicación por opción:
  - *Ver mejor:* tamaño de todo al 100/150/200 % (texto con letra Terminus más grande, nítida,
    no escalada a bloques), puntero grande o muy grande, marca del teclado muy visible.
  - *Colores:* alto contraste (negro, blanco y amarillo), colores suaves (tema «Calma», sin
    blanco que deslumbre) y colores para daltonismo (paleta Okabe-Ito: nada depende de
    distinguir rojo y verde).
  - *Lectura:* lectura fácil (los mensajes importantes en frases cortas y palabras sencillas),
    espaciado amplio entre letras y líneas (dislexia) y guía de lectura en Notas, Ayuda e
    informes.
  - *Atención:* reducir movimiento, avisos tranquilos (no salen encima: se guardan y la barra
    dice cuántos hay), avisos que no se van solos y modo concentración (solo la ventana activa).
  - *Movilidad:* teclas fijas (Ctrl/Alt/Mayús de una en una), teclado lento (retardo, repetición
    y rebote), velocidad del doble clic y abrir con un solo clic.
- Todos los diálogos se manejan con el teclado: Tab / Mayús+Tab mueven el foco entre botones e
  Intro pulsa el que lo tiene. Los botones tienen el ancho de su texto en cualquier idioma.
- **Aviso de actualización nuevo:** ventana con «Instalar», «Más tarde» y «Qué trae», explicada
  en frases sencillas (qué trae, que no se pierde nada si falla) y que no se cierra sola.
- Syscall nueva **113 `kbdopts`** (teclas fijas y teclado lento en el driver PS/2) y
  `gfx_open(opts)` admite `zoom` y `cursor`. Distribuciones de teclado nuevas: `latam`, `gb`,
  `de`, `fr`, `it`, `pt`, `br`. Alt+número cambia de escritorio también con distribución
  española y Mayús+Tab llega a las aplicaciones.
- Fuentes grandes derivadas de Terminus Font (licencia SIL OFL 1.1 en
  `licenses/Terminus-Font-OFL-1.1.txt`; no se usa el nombre reservado).
- Límites, dichos claramente: no hay lector de pantalla (PyOS no tiene audio); el terminal de
  LOOK no se amplía; las teclas fijas no tienen indicador en pantalla; el 200 % necesita una
  pantalla de al menos 1600x1000; en QEMU la repetición de teclas la hace también el anfitrión,
  así que el teclado lento se nota menos que en hardware real.

### Otros
- LOOK pinta con doble búfer: cada fotograma se compone en memoria y se copia entero a la
  pantalla, con el cursor ya encima. Se acaba el parpadeo de ver las ventanas a medio pintar.
- Orden `turbo` (huevo de pascua, en los 9 idiomas; en `help`: «turbo: Baja 1ms»): «activa» el modo turbo, tarda
  ~1,6 s en ahorrarte 1 ms y reconoce que ese milisegundo no se puede medir.
- Kit de publicación (`scripts/release/`, `docs/PUBLICAR_2.0.0.md`): construye las imágenes con
  las claves del propietario en su equipo (Linux o Windows + WSL2), regenera `SHA256SUMS` y
  verifica sin claves privadas que las imágenes llevan sus claves y que la firma es válida.

### Seguridad
Informe: `docs/security/v2.0.0/README.md` (modelo de confianza de UC, fuzzers, fallos
encontrados durante el desarrollo y límites conocidos).

### Fallos que también tiene la 1.0.2 (reproducidos contra `v1.0.2`, corregidos aquí)
Ninguno se ha llevado a la rama 1.x: decidir si merecen una 1.0.3 es cosa del propietario.

- **Red: inundación de SYN.** Las conexiones semiabiertas no tenían tope (20 000 SYN → 20 000
  conexiones en el kernel). Ahora: 64 por puerto en escucha (cae la más vieja) y 1024 en total.
- **Red: tabla ARP y destinos sin resolver** sin tope; ahora 256 y 64.
- **DNS:** una consulta abandonada por una señal retenía un puerto 6 s, sin límite (un bucle
  agotaba los 16 384 puertos efímeros de todo el sistema); puerto de origen secuencial
  (RFC 5452 pide azar); caché sin tope; etiquetas de más de 63 bytes generaban paquetes mal
  formados.
- **ping:** las peticiones no tenían dueño. Otro proceso podía leer o pisar la respuesta, y
  entonces una señal al dueño acababa en un Oops que lo mataba.
- **Plazos heredados:** tras un `sleep` desde código llamado por el anfitrión, el siguiente
  `sleep_ms(1000)` dormía 3 s (o se acortaba).
- **Teclado PS/2:** el Mayús falso (`E0 2A`/`E0 AA`) soltaba el Mayús real; Pausa activaba
  Ctrl; el bloque numérico no escribía; Bloq Mayús no afectaba a ñ ni a ç.
- **Subsistema Linux (modo alojado):** `lx_spawn` no tenía tope de procesos del anfitrión;
  ahora 8 por proceso y 32 en total.
- **Reloj en UEFI:** el temporizador ACPI PM (24 bits) da la vuelta cada 4,69 s; si una
  syscall larga no lo leía en ese tiempo, el reloj del kernel se atrasaba 4,69 s por vuelta
  (medido: 25 s reales contados como 4). Ahora se recuperan contra el RTC del firmware.
- **Límite de CPU esquivable:** tras una syscall larga solo se cobraban 50 ticks (0,5 s); una
  compilación de 3,2 s contaba 0 s de CPU. Ahora se cobran todos, y `uptime_ms` sale del reloj
  (LOOK decía "escritorio listo en 2,1 s" en UEFI; en realidad eran 5,1 s).
- **Compilar congelaba el sistema** (no se podía expropiar): en QEMU, 64 KiB ~6 s y 256 KiB
  ~23 s; `exec` aceptaba ficheros de hasta ~4 MiB. Ahora se compila por pasos (abajo), con
  un tope de 256 KiB por fichero.

### Compilación por pasos
- El análisis sintáctico se hace por trozos de sentencias completas (también dentro de
  `class`/`def`) y el árbol es idéntico al de `ast.parse` entero, posiciones incluidas; los
  ámbitos y la generación de código ceden el control tras cada sentencia. Bytecode idéntico
  byte a byte al compilador anterior (copia congelada en `tests/ref/compiler_ref.py`).
- `exec`, `spawn`, `include` y `pycompile` avanzan unos milisegundos por turno y ceden la CPU
  (`Yield`). Una señal la cancela (`EINTR`); la muerte del proceso la libera; lo que se compila
  a la vez está acotado (512 KiB de fuente; quien no cabe espera).
- Nuevo `/proc/latency`: hueco más largo entre sondeos de interrupciones (total y por segundo)
  y paso de compilación más largo.
- Medido en QEMU (UEFI): hueco máximo compilando LOOK ~0,1 s (antes ~4,5 s); 180 KiB ~0,3 s
  (antes ~10 s). Coste: LOOK carga un 10–30 % más despacio.

### Recolector de basura
- La colección completa (generación 2) ya no cae en mitad del trabajo de un proceso: se hace en
  reposo, y con carga continua se fuerza espaciada (≤ ~5 % del tiempo). En QEMU, el paso de
  compilación más largo bajó de 250–300 ms a ~70 ms. `/proc/latency` informa de las colecciones.

### Rendimiento
- Compilar LOOK en el arranque UEFI: de ~5,8 s a ~4,3 s (−27 %), con salida idéntica byte a byte.

---

## 1.0.2 — 2026-11-22 · Security (Shield Update II)

Cierra los tres límites que la 1.0.1 dejó documentados. `LOOK_API` sigue en 1 y ninguna
syscall cambia de significado. Para poder imponer los límites hay **interfaces nuevas**
(syscalls 77–79, un argumento opcional de `uptime`, `ulimit` en la shell) y **programas que
antes funcionaban pueden fallar ahora con un error claro** (ver "Límites nuevos").

### CPU: ninguna instrucción puede congelar el planificador
El planificador solo expulsa a un proceso entre instrucciones de la PVM, y una instrucción podía
ejecutar C del anfitrión sin fin. En 3.6 (el intérprete del arranque UEFI), 9 de 10 ataques
congelaban el sistema en la 1.0.1; en la 1.0.2 ninguno lo deja sin control más de ~0,2 s.
- Enteros de como mucho 131 072 bits (`10 ** 10 ** 8`, `1 << (1 << 40)`, `int.from_bytes`),
  `pow()` con módulo con un modelo de coste, `round(x, -10 ** 8)` sin calcular la potencia.
- Las builtins de C (`sum`, `max`, `sorted`, `list`, `str.join`, `[*x]`...) recorren como mucho
  1 000 000 de elementos por llamada, o 200 000 si vienen de un iterador perezoso.
- **Código de usuario llamado desde C** (`sorted(key=...)`, `__hash__`, un generador que
  consume `sum()`) se ejecutaba sin expropiación: ahora comparte un presupuesto de 250 000
  instrucciones por rodaja y, si lo agota, falla con `TimeoutError`.
- Anchos y precisiones de formato de como mucho 1 048 576 (`'{:>1000000000}'`, `'%*d'`, f-strings).

### Memoria: cuota por proceso
- Cada proceso tiene una cuota (64 MB por defecto; `memquota=` en la línea del kernel). Las
  reservas grandes (`bytes(n)`, `'x' * n`, `ljust`, `replace`, `join`...) se comprueban **antes**
  de reservar (`MemoryError` en el programa); lo que se acumula poco a poco lo mide un recorrido
  del heap por partes entre rodajas, y el proceso que se pasa recibe SIGKILL.
- El CPython del arranque UEFI está compilado sin pymalloc, así que la señal de "este proceso
  crece" sale de los contadores del recolector de basura. Sin ella, en la prueba UEFI un
  proceso llegó a dejar sin memoria la VM de 512 MB antes de que se le midiera (encontrado y
  corregido antes de publicar; `tests/test_quota.py` simula ahora ese CPython).
- `setrlimit`/`getrlimit` (77, 78) y `ulimit [-m MB] [-t S]` en la shell: límites de memoria y de
  tiempo de CPU que heredan los hijos y que solo se pueden bajar.
- `/proc/<pid>/status`: `VmHeap`, `VmHeapPeak`, `MemQuota`, `CpuLimit`.

### httpd concurrente
- Nueva syscall `poll()` (79): espera en varios descriptores a la vez (sockets, tuberías).
- `httpd` es un bucle de eventos: atiende hasta 32 conexiones a la vez; con todas ocupadas,
  expulsa a la más antigua que aún no ha terminado de enviar su petición. Con 40 conexiones
  Slowloris abiertas, una petición legítima tarda lo mismo que sin ellas (dentro del ruido de
  medida); en la 1.0.1 cada una le añadía 10 s.
- `uptime(True)` / `uptime_us()`: microsegundos del reloj monótono, para medir latencias.

### Fuzzer de red con estado
- `tests/netfuzz.py` graba una sesión como guion y lleva la pila al estado exacto en que espera
  cada trama (arranque DHCP, consulta DNS abierta, conexión enviando), muta esa trama con
  mutaciones que entienden el protocolo y comprueba cuelgues e invariantes (direcciones de 4
  bytes, MSS válido), no solo excepciones. Contra el código de la 1.0.0 encuentra 10 fallos
  distintos —las cinco clases de fallo de red de la 1.0.1— donde el fuzzer anterior encontraba 0.
- **Corregido en el fuzzer de la 1.0.1:** `fix_checksums` sumaba el relleno Ethernet y rompía la
  suma de toda trama TCP de menos de 60 bytes (SYN, SYN-ACK, ACK): sus mutaciones nunca pasaban
  de la comprobación de la suma.
- `tests/sysfuzz.py` cubre también las syscalls nuevas: encontró que `uptime` evaluaba
  `if precise:` sobre un objeto del usuario (código del usuario dentro del kernel). Corregido
  antes de publicar.

### Límites nuevos (pueden romper programas)
- `sum(range(2_000_000))` y similares fallan con `OverflowError`: hay que recorrer con un bucle.
- Enteros de más de 131 072 bits, anchos de formato de más de 1 048 576, `sorted(key=...)` con
  más de ~10 000 elementos (presupuesto anidado): errores en lugar de congelar el sistema.
- Coste: la PVM es un ~8 % más lenta en el banco de pruebas (`tests/pvm_bench.py`, CPython 3.6).

### Herramientas
- `tests/secbench.py`: ataques de CPU, memoria, latencia de `httpd` y comparación de fuzzers.
- `tests/test_quota.py`, `tests/test_poll.py`, `tests/uefi_quota.py` (cuotas en el arranque UEFI real).

---

## 1.0.1 — 2026-11-21 · Security

Solo arreglos de seguridad, encontrados en una auditoría con fuzzers (red, syscalls, interfaz)
y revisión manual. Sin funciones nuevas; `LOOK_API` sigue en 1 y ninguna syscall cambia de
significado (se añaden constantes de errno a libpy).

### Red (remoto)
- **Cuelgue del kernel con un SYN.** Un MSS de 0 en las opciones TCP dejaba el bucle de envío
  troceando en segmentos de 0 bytes para siempre. Ahora el MSS se acota a [88, 1460].
- **Caída del kernel con DHCP.** La opción 53 vacía lanzaba `IndexError` durante el arranque;
  un servidor DHCP falso en la red local bastaba. Las opciones de direcciones más cortas de
  4 bytes se descartan y la concesión exige 4 bytes.
- TCP con *data offset* imposible (menor que 20 o mayor que el segmento) se descarta.
- DNS: un registro A truncado ya no entra en el resultado como una dirección de 2 bytes.
- **Defensa en profundidad:** una trama que haga fallar a la pila se descarta y se registra, y
  un fallo en el manejador de cualquier IRQ se registra sin tumbar el kernel (`KernelPanic`
  sigue deteniéndolo).

### PVM (aislamiento)
- **Lectura de memoria del anfitrión con `str.format`.** `'{0.__class__.__init__.__globals__}'`
  recorría atributos en C sin pasar por el filtro de la PVM. Ahora `str.format` usa un
  formateador que valida cada atributo, incluidos los campos anidados.

### Servicios
- `httpd`: XSS reflejado en la página 404 (la ruta se escapa); rutas sin `/` inicial leían
  ficheros hermanos de `/var/www`; plazos de 10 s para recibir la petición y 20 s para enviarla
  (antes, un cliente callado bloqueaba el servidor para siempre).
- `pkg`: el nombre del paquete se usaba como ruta (`../../sbin/init.py` sobrescribía ficheros
  protegidos); un paquete ya no puede pisar ficheros que no sean suyos (como dpkg), ni tocar
  `/var/pkg/`, `/boot/`, `/proc/` o `/dev/`; tamaños negativos (bucle infinito) y
  dependencias con nombres no válidos se rechazan.
- `klog`: el texto se sanea (sin control, ESC ni sustitutos sueltos); un sustituto suelto
  dejaba `dmesg` roto para todos y ESC permitía secuencias ANSI y líneas falsas.

### Otros
- El banner de `/etc/motd` aún decía "PyOS 2.1"; ya no lleva número de versión.
- Nuevos: `tests/netfuzz.py`, `tests/sysfuzz.py`, `tests/test_netsec.py`, `tests/test_sec.py`.

---

## 1.0.0 — 2026-11-21

Primera versión pública. Reúne todo el trabajo anterior a la publicación (las numeraciones
internas previas, como "kernel 2.1.0" o "LOOK 1.1", desaparecen: todo pasa a ser 1.0.0).

### Kernel
- Kernel escrito solo en Python: procesos, planificador, memoria, señales, tuberías, VFS
  con PyFS (sistema de archivos propio con diario), procfs y devfs.
- PVM: CPU virtual con bytecode propio compilado desde el AST de Python, superinstrucciones
  y aislamiento de los programas de usuario.
- Arranque real en UEFI sobre CPython 3.6.8 (edk2-libc), en QEMU, VirtualBox y VMware.
- Drivers en Python: consola UEFI con ANSI, teclado PS/2 con distribuciones, ratón PS/2
  con rueda (IntelliMouse), framebuffer Bochs/VBE, disco, Intel e1000.
- Red: ARP, IPv4, ICMP, UDP, TCP, DHCP (con renovación), DNS y loopback, en Python.
- Subsistema Linux: selector de arranque y chainload de una distribución instalada.
- Syscalls `exctb` (traza de una excepción) y `klog` (escribir en el log del kernel).

### Userland
- PyOS Term: shell, servicios (`svc`), paquetes (`pkg`), herramientas de red
  (`ifconfig`, `ping`, `nslookup`, `wget`, `nc`), servidor web `httpd`.
- Arcade: 8 juegos de terminal.

### PyOS LOOK (entorno gráfico)
- Escritorio, ventanas, barra de tareas, menús, temas (incluido alto contraste), fondo con imagen.
- Aplicaciones: Terminal, Archivos, Notas, Procesos, Navegador, Paint, Imágenes, Calculadora,
  Calendario, Aplicaciones, Ajustes, Juegos (Buscaminas, Serpiente), Ayuda.
- Portapapeles, menús contextuales, encaje de ventanas, avisos, aplicaciones de terceros
  (`/usr/share/look/apps`, `LOOK_API = 1`) y fallos aislados por aplicación.
- Optimizado para framebuffers lentos (oclusión, repintado parcial, movimiento con contorno).
