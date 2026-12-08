# PyOS 3.0 — usuarios, permisos y elevación

Este documento describe lo que hace la 3.0 tal como está implementado (no lo que se planea).
Las decisiones de fondo están en el ADR (D18–D20, E12–E14) y en `docs/DECISIONS.md`.

## Modelo

| Qué | Quién decide | Dónde |
|---|---|---|
| Ficheros del volumen de datos | el **uid** del proceso y los permisos del fichero | `kernel/fs/vfs.py` |
| Operaciones del sistema (red, servicios, actualizaciones…) | las **capacidades** del proceso | `kernel/caps.py`, `kernel/syscalls.py` |
| Conseguir capacidades que no se tienen | **authd**, tras la contraseña de un administrador | `/sbin/authd.py` |

- Cada sesión (`login`) es una sesión del kernel nueva, con el uid de la cuenta y solo las
  capacidades de usuario (`power`, `lx`, `ipc.register:*`).
- La 3.0 no tiene un intérprete «root». Los servicios del sistema siguen con uid 0.
- Permisos al estilo Unix, con grupos (ver «Grupos»). También
  existe el bit pegajoso (`/tmp` es 1777). `fs.admin` se salta las comprobaciones.
- El volumen de sistema es de solo lectura y todo él legible: escribir en él da `EROFS`, como
  en la 2.x.
- Señales, `cred_info`, `cap_get` de otro proceso y `setpriority` con `sys.nice` solo actúan
  sobre procesos del mismo uid. Para otros hace falta `proc.admin`.
- La consola es de la sesión que la tiene (`tty_claim`). Un proceso de otra sesión no puede
  leer el teclado ni cambiar su modo, y sin `display` tampoco puede abrir la pantalla.
- `/dev/hda` (el disco en bruto) exige `disk.raw`: leerlo se saltaría los permisos.

## Cuentas

- `/etc/pyos/users` (uid 0, permisos 600) contiene `nombre:uid:rol:hash:casa`.
- El hash es PBKDF2-HMAC-SHA256 con **600 000 iteraciones** (3.0.0; antes 30 000) y una sal de
  16 bytes, calculado en el kernel por pasos. Los hashes ya guardados con otro número se siguen
  comprobando con el suyo.
- **Contraseñas: mínimo 12 caracteres** (decisión del propietario, 29 nov): primera cuenta,
  `usuarios crear`, `usuarios clave` y el modo recuperación. Sin cifrar, `/etc/pyos/users` está
  en claro en el disco; cifrado, la cabecera de la ESP se puede atacar sin conexión: en los dos
  casos lo que frena un ataque sin conexión es la longitud y PBKDF2. NIST SP 800-63B-4 pide 15
  cuando la contraseña es el único factor; 12 es el compromiso elegido para teclearla al
  arrancar.
- Roles: `admin` (puede aprobar elevaciones) y `usuario`.
- **Primer arranque de la 3.0:** login pide crear la cuenta de administrador. Si `/root` tiene
  datos de una 2.x, la cuenta se queda con ellos (`/root` pasa a ser su carpeta, con permisos
  700).
- **Invitado:** desactivado por defecto (`sesion.invitado = si` en `/etc/pyos.conf` lo activa).
  El invitado entra con el usuario `invitado` y sin contraseña. Usa una carpeta temporal con un
  uid ≥ 60000 que se borra al cerrar la sesión. 3.1.0: activado, la pantalla de inicio lo ofrece
  también con **F2** («F2 · ENTRAR COMO INVITADO (NO SE GUARDA NADA)»); desactivado, F2 no hace
  nada.
- **Entrada automática:** si `/etc/pyos/autologin` (uid 0, sin escritura para otros) nombra una
  cuenta, login entra en ella sin pedir contraseña. Es el modo de un solo usuario: al salir de
  la sesión, el equipo se apaga, como en la 2.x. Elevar sigue pidiendo la contraseña. Las
  imágenes de prueba lo usan (`mkimage.TEST_ACCOUNT`). Una imagen de publicación nunca lo lleva:
  `mkuefi --release` se niega a construirla.
- **Contraseña olvidada:** la entrada «PyOS (recuperación)» del menú de arranque
  (`mode=recuperacion`) deja poner una contraseña nueva a un administrador sin la anterior.
  Solo login puede pedirlo (capacidad `auth`) y authd solo lo acepta si el kernel arrancó en ese
  modo. Queda en la auditoría. Con los datos cifrados (ver «Cifrado del volumen de datos»),
  antes hay que abrirlos con la contraseña de otra cuenta o con la clave de recuperación: sin
  una de las dos, ese modo no sirve de nada.

Órdenes: `usuarios` (lista), `usuarios yo`, `usuarios crear NOMBRE [admin]`,
`usuarios quitar NOMBRE`, `usuarios clave`.

## Elevación (D20)

`elevar [-c cap,cap] orden [args...]` pide a authd que ejecute la orden con capacidades extra.
authd:

1. Comprueba que las capacidades están en `ELEVATABLE`. `update.commit`, `system.write` y
   `auth` no se pueden pedir nunca.
2. Muestra una **petición de confianza**. `secure_begin` da el teclado solo a authd; ningún otro
   proceso puede leerlo ni cambiar el modo de la consola mientras tanto. Con LOOK en marcha,
   authd dibuja encima de todo el escritorio y LOOK queda en espera; al terminar, LOOK lo
   redibuja todo (`expose`). La petición indica:
   - el programa;
   - si viene del volumen de sistema verificado o es un fichero que cualquiera ha podido escribir;
   - quién lo pide;
   - qué permisos quiere.
3. Si se aprueba, lanza un proceso **nuevo** con el uid del que lo pidió y las capacidades
   aprobadas. authd ya tiene esas capacidades: el kernel sigue sin dar a ningún proceso
   capacidades que su padre no tenga.
4. Devuelve la salida (hasta 64 KiB). La orden elevada **no es interactiva**: su entrada es
   `/dev/null` (para una tubería, se eleva un guion: `elevar sh guion.sh`).
5. Registra `elevacion` o `elevacion_rechazada` en la auditoría.

Tres contraseñas mal y se cancela; cada fallo espera 1,5 s × intento.

**Dueño de lo creado por un proceso elevado.** Lo elevado conserva el uid de quien lo pidió,
así que, hasta este cambio, lo que un administrador creaba con `elevar` en `/etc` o `/usr/local`
quedaba como suyo y un programa de esa cuenta, sin permisos, podía cambiarlo después para todo
el sistema (hallazgo en la grabación de los vídeos: una raíz TLS en `/etc/pyos/roots`). Ahora,
con `fs.admin`, lo que se crea en una carpeta ajena y sin bit pegajoso toma el dueño de la
carpeta. Además, x509 ignora en `/etc/pyos/roots` las raíces que no son de uid 0 o que otros
pueden escribir. Límite: mover (`rename`) con `elevar` un fichero propio a una carpeta del
sistema conserva su dueño.

## Credenciales selladas (E14)

Al conectar a un canal, el kernel guarda el pid, uid, sid y capacidades de cada extremo.
`chan_info` los devuelve. confd, svcd, ucd, eventd y authd deciden con esos datos, no con
`cap_get(pid)`, que se podía engañar si el pid cambiaba de dueño.

- **confd:** cambiar la configuración necesita `config`, salvo `sys.idioma` y `acc.*`.
- **svcd:** `svc start/stop/boot` necesita `svc.admin`. authd es **obligatorio**: siempre
  arranca, con su definición del volumen de sistema (no la de `/etc/svc`), y no se puede parar.
- **ucd:** `uc volver` necesita `update.stage`. `uc buscar` y `uc descargar` los puede pedir
  cualquiera: los hace ucd (consultar y bajar una versión firmada no instala nada). uc-lite ya
  no gana `update.stage` por capacidad de fichero: instalar a mano es `elevar uc instalar`, y
  las comprobaciones automáticas las lanza ucd.
- **pkg:** instalar y quitar paquetes es `elevar pkg ...`; una operación cortada la termina
  init al arrancar (`pkg recuperar`).

## Auditoría (PySecurity)

- El kernel guarda los últimos 512 sucesos: denegaciones, elevaciones (aprobadas y rechazadas),
  sesiones, contraseñas fallidas, cambios de cuentas y migración. También van al registro del
  kernel (`seg: ...`).
- Cada usuario ve los suyos; con la capacidad `audit`, todos.
- `pysecurity` (y la ventana *Seguridad* de LOOK, en Sistema…) muestra:
  - versión y conjunto;
  - anti-retroceso y claves;
  - el sello de tiempo de UC;
  - si la entrada automática está activada;
  - las capacidades propias;
  - las **alertas**.
- `pysecurity sucesos [N]` lista los sucesos; `pysecurity alertas` sale con 1 si hay alguna.
- Las alertas avisan de:
  - un arranque de prueba sin confirmar;
  - un conjunto malo;
  - un sello que no confirma que el sistema esté al día;
  - `/etc/pyos/users` legible por otros;
  - repeticiones de contraseñas fallidas o de elevaciones rechazadas.

## Compatibilidad y migración (D16)

- La extensión de propietario va en los bytes 80–93 del inodo, que la 2.x no usa. Un kernel 2.x
  los pone a cero al reescribir un inodo, y ese inodo se lee como «heredado»: uid 0, 755/644,
  legible y no escribible por los usuarios. **Nunca** queda abierto a todos.
- authd repite la migración en cada arranque y no hace nada si ya está hecha:
  - `/tmp` 1777, `/home` 755, `/var/games` 1777;
  - `/etc/pyos/users` 600;
  - lo heredado dentro de la carpeta de cada cuenta pasa a su dueño, y la carpeta vuelve a 700.

  Por eso volver a una 2.0.1 y regresar no rompe nada.
- Los ajustes de LOOK son ahora de cada cuenta (`~/.look.conf`, `~/.look.workspace`).
  `/etc/look.conf` da los valores de partida. El registro de errores de LOOK es `~/.look.log` y
  el historial del intérprete, `~/.sh_history`.

## Grupos

- Cada cuenta tiene su **grupo propio** (gid = uid); lo que crea es de ese grupo. Los grupos
  compartidos están en `/etc/pyos/groups` (uid 0, 644): `PYOSGROUPS 1` y `nombre:gid:miembros`,
  con gid desde 5000. Lo heredado de una 2.x es del grupo 0.
- El VFS aplica los bits de grupo como Unix: si eres el dueño cuentan los tuyos; si no, y eres
  del grupo, los del grupo; si no, los de los demás.
- Los grupos de un proceso los fija solo un `spawn` con `auth` (login y authd, desde
  `/etc/pyos/groups`); sin `auth`, un proceso no puede darse grupos que no tiene. Cuentan desde
  la siguiente sesión, como en Unix.
- `usuarios grupos`, `usuarios grupo crear|quitar G`, `usuarios grupo añadir|sacar G U` (piden
  un administrador por authd); `chgrp G FICHERO` (el dueño, a uno de sus grupos; con `fs.admin`,
  a cualquiera) y `chmod 640 FICHERO`. Pruebas: `tests/test_v3_grupos.py`.

## Tecla de atención segura (Ctrl+Alt+Supr)

Ctrl+Alt+Supr no llega a ningún programa: la recoge el driver de teclado del kernel.
- Si authd está pidiendo una contraseña, el kernel le pone una marca en su propia entrada (que
  nadie más lee) y la petición muestra «Comprobado con Ctrl+Alt+Supr: esta petición es de PyOS».
- Si no, el kernel lanza `/sbin/sak.py` (volumen de sistema) y le da el teclado y la pantalla
  **antes de que corra nada más**: volver, bloquear (pide la contraseña de la sesión), cerrar la
  sesión (termina todos sus procesos), reiniciar o apagar. Lo que hubiera en pantalla —una
  petición falsa, por ejemplo— deja de poder leer el teclado y de escribir en la consola.
- Durante el modo seguro, solo quien lo tiene escribe en la consola (antes, cualquier proceso
  podía escribir encima de la petición de authd).
- Las líneas del log del kernel se limpian de caracteres de control: antes, una ruta denegada
  con secuencias ANSI llegaba tal cual a la consola y un programa sin permisos podía borrar la
  pantalla y pintar una petición falsa a través de las líneas «seg: denegado».
- Si no se puede lanzar la pantalla segura (arranque temprano), Ctrl+Alt+Supr reinicia.
- Límites: la tecla es la del teclado físico (PS/2; por la línea serie no existe). Los drivers de
  teclado del firmware reinician con Ctrl+Alt+Supr antes de que PyOS tome el teclado.
  Pruebas: `tests/test_v3_sak.py`.

## Cifrado del volumen de datos

> **No validado criptográficamente.** Especificación, riesgos medidos (entropía de la clave,
> ataque sin conexión a contraseñas cortas) y alternativas estándar en `docs/CIFRADO_VOLUMEN.md`.

Decisión (sustituye a DP-1 a): **disco entero + clave de recuperación**, y en el cierre de la
3.0.0 (29 nov, propietario): **opcional y experimental** (opción D de `CIFRADO_VOLUMEN.md` §8).
Con el cifrado activado, quien se lleve el disco o copie `disk.img` sin la contraseña de una
cuenta ni la clave de recuperación no debería poder leer los ficheros ni `/etc/pyos/users`;
**no está validado** y no se presenta como seguro frente a un atacante con medios.

- **Cuándo.** Nunca solo. Un administrador lo activa con `usuarios cifrar`: la pantalla de
  confianza avisa de que es experimental y no validado y pide su contraseña; luego enseña la
  clave de recuperación (hay que escribir su primer grupo para seguir; no se vuelve a enseñar).
  Lo que ya había se cifra en segundo plano por tandas (`usuarios cifrado` dice cuánto va); un
  corte de luz en medio se termina al arrancar. Durante el arranque de prueba de una
  actualización se niega (si esa versión no se confirmara, la anterior —quizá una 2.x— no podría
  abrir los datos). `usuarios clave-recuperacion` crea otra clave (la anterior deja de servir).
- **Entropía de hardware (obligatoria).** La clave del volumen y la de recuperación solo se
  crean con entropía fresca de `EFI_RNG_PROTOCOL` o RDRAND (Python.efi con el parche 0002); sin
  ninguna de las dos, el kernel se niega y no escribe nada (`usuarios cifrado` lo explica y el
  registro del arranque dice por qué). Un equipo **actualizado desde la 2.0.1** conserva el
  Python.efi de la 2.0.1 (UC no lo cambia), así que no puede cifrar hasta que se instale la
  3.0.0 desde la imagen o se copie su `\EFI\Tools\Python.efi`.
- **Al encender.** Antes de montar nada, el kernel pide «la contraseña de cualquier cuenta o la
  clave de recuperación» por la consola, cuando aún no hay ningún proceso (nadie más lee esas
  teclas). Sin ella no arranca; el botón de encendido apaga. Luego login pide la cuenta como
  siempre (con entrada automática, entra solo).
- **Cuentas.** Cada cuenta tiene una entrada en la cabecera (PBKDF2-HMAC-SHA256, 600 000
  iteraciones —mínimo del kernel para las nuevas—, sal propia): se pone o cambia al poner su contraseña (crear la cuenta,
  `usuarios clave`, recuperación) y, si faltaba, la primera vez que inicia sesión; se quita al
  quitar la cuenta. authd calcula la clave derivada con la syscall `crypto` (por pasos) y se la
  pasa al kernel (`vol_setup`, `vol_slot`, `vol_recovery`, syscalls 125–127; `vol_info`, 124,
  para todos): la clave del volumen nunca sale del kernel.
- **Dónde.** La cabecera va en la ESP (`\pyos\state\crypt.0` y `crypt.1`, dos copias con
  secuencia y suma, como el estado del arranque); no tiene nada que sirva sin una contraseña.
- **Cifrado.** Cada bloque de 4 KiB entero, con su número como tweak: red de Feistel
  desequilibrada de 4 vueltas con SHAKE256 (expandir) y BLAKE2b con clave (comprimir), sobre una
  clave de volumen de 256 bits. Cambiar un byte de un bloque cambia todo el bloque cifrado.
  **No es un modo estándar**: AES-XTS o Adiantum en Python puro van a ~11 KB/s dentro de
  Python.efi (QEMU sin KVM), inservible; SHAKE256 y BLAKE2b están en C (hashlib) y esto va a
  ~2 MB/s ahí y ~66 MB/s en un PC. Las piezas son estándar, la combinación es de PyOS y nadie de
  fuera la ha revisado. Hay un vector de prueba que el kernel comprueba antes de abrir el volumen.
- **Actualizaciones.** Con los datos cifrados, UC no instala ni vuelve (`uc volver`) a una
  versión anterior a la 3.0.0. Si aun así arrancara una 2.x (p. ej. la otra copia del
  bootloader), ve un superbloque inválido y se detiene sin escribir nada.
- **Lo que no protege.** Igual que BitLocker o LUKS sin TPM: a alguien que cambie el disco a
  escondidas y espere a que lo vuelvas a usar (no hay autenticación por bloque: devolver un
  bloque a un contenido anterior no se detecta, y el mismo contenido en el mismo bloque da el
  mismo cifrado); una copia vieja de la cabecera se sigue abriendo con la contraseña que tenía
  entonces; el volumen de sistema no se cifra (es público y está verificado por verity).
  Las contraseñas débiles se pueden adivinar con la cabecera en la mano.
- **Coste medido.** Máquina emulada (`social/tools/perf_cifrado.py`, 3 repeticiones, medianas):
  escribir 6 MiB y sincronizar, 48 → 146 ms; leer 6 MiB sin caché, 21 → 151 ms (~40 MB/s
  cifrado). QEMU+OVMF sin KVM: abrir el volumen al arrancar ~6 s con contraseña (PBKDF2) y
  <1 s con la clave; cifrar en segundo plano 48 MiB, ~15 min usando un tercio de la CPU (en un
  PC con KVM o real, del orden de 30 veces menos).
- **Herramientas.** `mkimage` no toca los datos de una imagen cifrada sin una contraseña
  (`_mount(disk, contraseña)`): escribir en claro encima los estropearía.
- Pruebas: `tests/test_v3_cifrado_unit.py`, `tests/test_v3_cifrado.py`, `tests/uefi_v3.py`,
  `tests/uefi_entropia.py` (EFI_RNG, RDRAND y ninguna en QEMU+OVMF),
  `tests/uefi_python_antiguo.py` (3.0.0 con el Python.efi de la 2.0.1).

## Servicios con su propio usuario

Hasta ahora eventd, confd, logd, httpd y ucd corrían con uid 0. El kernel no da nada especial al
uid 0, pero todo lo de root (`/etc/pyos/users`, `/etc/svc`, `/var`...) era suyo: un fallo en
httpd, que atiende la red, daba escritura sobre todo eso. En la 3.0 cada uno tiene su uid y solo
es dueño de lo que escribe (`uid=` y `owns=` en `/lib/pyos/services`, del volumen de sistema):

| Servicio | uid | Lo suyo |
|---|---|---|
| authd | 0 | (guarda las cuentas) |
| eventd | 3 | `/var/lib/notify/`, `/var/run/eventd.stats` |
| confd | 4 | `/etc/pyos.conf`, `/var/lib/confd/` |
| logd | 5 | `/var/log/kernel.log` y `.1` |
| httpd | 6 | nada (lee `/var/www`) |
| ucd | 7 | `/var/lib/uc/` |
| de `/etc/svc` | `uid:` del .svc, si no 99 | nada |

svcd prepara esas rutas antes de lanzar cada servicio y lo lanza con su uid y sus límites
(`spawn` acepta ahora `limits`: ya no hace falta `fork` para poner `mem:`/`cpu:`). Ninguna de esas
rutas está dentro de algo que sea de un servicio, así que un servicio no puede cambiar a qué
apuntan. confd y logd ya no son dueños de su carpeta: confd reescribe `/etc/pyos.conf` en el
sitio después de dejar el texto entero en `/var/lib/confd/pyos.conf.nuevo` (si un corte lo deja a
medias, lo termina al arrancar; si la copia es la que quedó a medias, la descarta), y logd rota
copiando y vaciando. Siguen con uid 0: init, svcd, login, authd y la pantalla segura.
Pruebas: `tests/test_v3_servicios.py`.

**Revisión (28 nov).** `test_matriz_de_permisos_entre_servicios` lanza una sonda con el uid de
cada servicio (3–7 y 99), como si ese servicio estuviera comprometido, contra 13 rutas: cada uno
escribe solo lo suyo; ninguno escribe `/etc/pyos/users`, `/etc/svc`, `/etc`, `/var/lib` ni
`/var/www`, ni lee las cuentas, ni puede enviar señales a authd ni a servicios de otro uid. En el
código anterior (`fdd126f`) la misma prueba falla. httpd rechaza `..` en las rutas. Lo que queda:
- confd es dueño de `/etc/pyos.conf`: comprometido, puede cambiar cualquier clave, también
  `sesion.invitado` (activar la sesión de invitado, sin acceso a datos de nadie). Ya podía antes.
- Los servicios de `/etc/svc` sin `uid:` comparten el 99: se pueden señalar entre ellos.
- `/var/log/kernel.log` y los registros de los servicios son legibles por todos (como `dmesg`);
  llevan los sucesos de seguridad (nombres de cuenta y rutas denegadas), no contraseñas.

## Copia de /etc de una actualización

El código heredado de la 2.x copiaba `/etc` a `/var/lib/uc/etc-snapshot` al instalar, **sin
dueños ni permisos** (en la 2.x no importa: no hay cuentas ni permisos). Con las cuentas de la
3.0, mientras la versión nueva no se confirmaba, cualquier usuario podía leer `/etc/pyos/users`
(los hashes) en la copia, y si había vuelta atrás `/etc/pyos/users` volvía con permisos 644. En la
3.0 la copia la hace init al empezar el arranque de prueba (antes de que nada cambie `/etc`), en
`/var/lib/etc-snapshot` (700, de root, fuera de la carpeta de ucd) y con el dueño, el grupo y los
permisos de cada entrada; la restauración los conserva. La copia de una 2.x que actualiza a la
3.0 se respeta (la restauraría su init), pero init la cierra a 700 y, mientras no se confirma,
ucd sigue como root para no poder cambiarla.
Pruebas: `tests/test_v3_servicios.py`, `tests/test_uc_sys.py`.

## Límites conocidos

- Los programas de LOOK se ejecutan dentro del proceso de LOOK y heredan sus capacidades de
  fichero (`display`, `ipc.register:desktop`). El aislamiento es por sesión, no por ventana.
- authd, init, svcd, login y la pantalla segura siguen con uid 0 (los demás servicios tienen el
  suyo). Durante el arranque de prueba que viene de una 2.x, ucd también.
- El idioma y la accesibilidad son del sistema, no de cada cuenta (confd los deja cambiar a
  cualquiera).
- Los récords de juegos (`/var/games`, 1777) solo los actualiza quien creó cada fichero.
- Cifrado de los datos: **experimental y opcional**; sin autenticación por bloque y con una
  construcción propia sin revisión externa (ver «Cifrado del volumen de datos»). En un equipo
  actualizado desde la 2.0.1 no se puede activar (Python.efi sin entropía de hardware). La contraseña de arranque se pide en español
  con una línea en inglés: el idioma elegido está dentro del volumen cifrado.

## 4.0.0: lo que cambia

Resumen; el detalle está en `docs/INFORME_FINAL_4.0.0.md` (secciones 3 y 4) y en `CHANGELOG.md`.

- **Dos bloqueos de todo el sistema que podía provocar cualquier usuario, corregidos.** La PVM
  no contaba las instrucciones ejecutadas antes de una syscall, de una excepción o del final:
  un bucle `try/raise/except` congelaba el sistema (`tests/test_pvm_contador.py`). authd atendía
  de uno en uno sin tiempo límite: un cliente que conectaba y no enviaba nada bloqueaba el login
  y las elevaciones de todos.
- **httpd ya no tiene `net.admin`**: tiene la capacidad nueva `net.bind` (solo escuchar en
  puertos < 1024).
- **netd**: servicio obligatorio con uid 8, dueño de `/etc/pyos/firewall.rules`, en el canal
  reservado `net` (un usuario no puede suplantarlo). Cambiar reglas pide `net.admin` (elevar).
  El cortafuegos viene **abierto** (todo permitido, como en la 3.x).
- **Techo de capacidades por aplicación** (`/etc/pyos/apps.policy`) y **paquetes de terceros**
  (PYOSPKG 3) con su propio anillo de claves (`/etc/pyos/pkgkeys`), separado del del sistema y
  que **nunca** vale para el Update Center; las capacidades que declara un paquete las aplica el
  kernel. Estos ficheros, y `/etc/pyos/quotas` y `/etc/pyos/repos`, solo cuentan si son de root
  y nadie más puede escribirlos; si no, el kernel los ignora y lo avisa.
- **Auditoría de la candidata** (`docs/qa/AUDITORIA_4.0.0.md`): la pantalla de aprobación
  muestra la orden completa (argv), la carpeta de trabajo y el techo de `apps.policy`, y el
  «Motivo» se marca como texto de quien pide; tiene plazo (2 min) y espera creciente tras
  cancelar. authd atiende varias peticiones a la vez y ejecuta lo elevado en un proceso hijo.
  Límites por persona (uid ≥ 1000) en conexiones, mensajes de IPC y procesos; los servicios no
  se cuelgan con clientes que no leen. Un servicio de `/etc/svc` nunca corre como root y su
  definición solo cuenta si es de root. Un paquete de terceros solo instala en `/bin`, `/sbin`,
  `/lib`, `/usr/share` (→ `/usr/local`), `/usr/local` y `/opt`. La cuota de disco limita también
  los ficheros (inodos), en la misma proporción.
- **Sin cambios**: el modelo de cuentas, el cifrado (sigue siendo experimental y sin revisión
  externa) y el Update Center.
- **Aplazado**: acceso remoto por red (hasta una revisión criptográfica independiente).
