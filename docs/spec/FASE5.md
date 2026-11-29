# PyOS 2.0.0 — Especificación de la fase 5 (G1–G9)

Escrita el 2026-11-23 a partir de los criterios aprobados en `ROADMAP_V2.md` §2 (F5), por
delegación del propietario (D6 = alcance completo). Cada componente lista sus criterios de
aceptación (AC), verificables por una prueba automática salvo donde se indica.

Reglas comunes: Python de la PVM (CPython 3.6 y 3.13); nada de bloqueos del planificador de
más de 0,2 s; las apps de LOOK son ventanas del proceso LOOK o, con `LOOK_API` 2, de procesos
aparte; los datos del usuario van en el volumen de datos (`/etc`, `/root`, `/var`).

## G1 · 5.1 Term 2.0

Entorno de texto con varias sesiones.

- AC1. `term` abre un multiplexor a pantalla completa: hasta 9 sesiones de shell
  independientes, cada una con su propio proceso `sh`, su sesión de procesos y su historial
  de pantalla. Alt+1..9 cambia de sesión, Alt+N abre una nueva, Alt+X cierra la actual; la
  línea inferior dice qué sesiones hay y cuál está activa.
- AC2. Ctrl+C solo llega al grupo en primer plano de la sesión activa; las demás siguen.
- AC3. Historial persistente de la shell (`/root/.sh_history`, ya existente) compartido.
- AC4. Órdenes unificadas: `pyos` (información y administración), `pkg`, `svc`, `uc`,
  `monitor`, `diag`, `notify` responden a `help`/sin argumentos con su uso.
- AC5. Al entrar, la shell avisa del estado de UC: versión en prueba, versión preparada que
  espera reinicio, o vuelta atrás reciente; y muestra en vivo los avisos `uc.*` del bus.

## G2 · 5.2 Monitor

- AC1. `monitor` (texto, se refresca cada segundo hasta `q`) y la app «Monitor» de LOOK
  muestran: CPU (ticks por proceso y % del último intervalo), memoria (`VmHeap` por proceso,
  total de `/proc/meminfo`), procesos, almacenamiento (`statfs` del volumen de datos y
  ocupación del sistema) y servicios (estado de svcd).
- AC2. Los datos salen de `/proc` y de svcd; una prueba comprueba que `monitor --una-vez`
  da los mismos números que `/proc` en el mismo instante (procesos, VmHeap, bloques libres).
- AC3. `k` mata el proceso seleccionado (con las capacidades del usuario).

## G3 · 5.3 Diagnostics

- AC1. `diag` (ampliado) comprueba: volumen de datos (fsck sin reparar), **integridad
  completa del volumen de sistema** (lee todos los bloques a través de verity), estado de los
  conjuntos A/B y del bootloader, almacén de claves (cadena verificada, errores), memoria,
  servicios, canales y log del kernel.
- AC2. `diag -o fichero` exporta el informe en texto; `diag` termina con 0 si todo está bien.
- AC3. Un bloque del sistema alterado aparece como fallo de integridad (prueba).
- AC4. App «Diagnóstico» en LOOK que ejecuta lo mismo y permite guardar el informe.

## G4 · 5.4 Package Manager (interfaz)

- AC1. App «Paquetes» de LOOK: lista disponibles e instalados (con [sistema] y firma),
  instala, quita y vuelve atrás llamando a `pkg` (la misma biblioteca y transacciones).
- AC2. Muestra si un paquete está firmado y por qué clave; los errores de `pkg` se ven tal
  cual.

## G5 · 5.5 Desktop 2.0 (`LOOK_API` 2)

- AC1. `LOOK_API = 2`. Las apps de `LOOK_API` 1 (en proceso, `LOOK_APPS`) funcionan sin
  cambios (pruebas de LOOK existentes).
- AC2. Ventanas de otros procesos: LOOK registra el canal reservado `desktop`; un programa
  con `/lib/look2.py` abre una ventana (`open`), dibuja (`draw`: rect, texto, línea, imagen
  pequeña) y recibe eventos (teclas, ratón, redimensionar, cerrar). Si el proceso muere, su
  ventana se cierra; si no responde, LOOK no se bloquea.
- AC3. Escritorios virtuales: 4; Alt+1..4 o las cuatro marcas del botón PyOS de la barra; el
  menú de una tarea mueve su ventana a otro escritorio. (Revisado al implementar: Ctrl+Alt+
  flechas no llegan como secuencia distinguible desde el teclado PS/2 de la consola, y unos
  botones aparte en la barra cambiaban el reparto de los botones de ventana de la 1.x.)
- AC4. Configuración persistente en `/etc/look.conf`: tema, fondo, escritorio activo,
  posición de iconos.

## G6 · 5.6 Notification Center

- AC1. LOOK se suscribe a `uc.*`, `sys.*` y `notify.*` del bus y muestra cada aviso como
  globo durante unos segundos y en un panel con historial (últimos 100), que se abre desde
  la barra de tareas.
- AC2. `notify "texto"` (orden) y `ev_publish(bus, "notify.app", {...})` publican avisos.
- AC3. El historial se guarda en `/var/lib/notify/history` y sobrevive al reinicio.

## G7 · 5.7 Explorer

- AC1. App «Explorador»: árbol de carpetas a la izquierda, lista a la derecha, pestañas
  (varias carpetas abiertas), barra de ruta.
- AC2. Operaciones: abrir, copiar, mover, renombrar, borrar (con confirmación), nueva
  carpeta; los errores del sistema (EROFS en `/bin`) se muestran.
- AC3. Búsqueda por nombre (subcadena, recursiva, acotada a 2000 entradas).
- AC4. Vista previa de texto e imágenes; propiedades (tamaño, tipo, fecha, volumen).
- AC5. Editor de texto con resaltado de sintaxis Python (palabras clave, cadenas,
  comentarios, números).

## G8 · 5.8 Launcher, Search, Workspace, Personalization

- Launcher. AC1: Alt+L o «Sistema… → Buscar» abre un lanzador con búsqueda incremental de
  apps (internas y de `LOOK_API` 1) y de órdenes de `/bin` y `/usr/local/bin`.
- Search. AC2: el lanzador busca también ficheros (nombre) en `/root` y `/etc`, acotado.
- Workspace. AC3: guardar al salir la disposición de las ventanas de las apps internas de cada
  escritorio (`/etc/look.workspace`) y restaurarla al entrar si el usuario lo activa en
  Ajustes → Apariencia («Recordar las ventanas»).
- Personalization. AC4: Ajustes → Apariencia (tema, fondo degradado o imagen, modo de mover
  ventanas, recordar ventanas) y Reloj (zona horaria), aplicado al momento y guardado en
  `/etc/look.conf`; el escritorio activo también se recuerda. (Revisado: «formato de hora» y
  «tamaño de iconos» se quitan del alcance de 2.0.0; no los pedía el plan aprobado.)

## G9 · 5.9 SDK

- AC1. `docs/SDK.md`: ABI de syscalls (tabla generada desde el registro del kernel y
  comprobada por una prueba), canales con nombre, bus de eventos, `LOOK_API` 1 y 2,
  `PYOSPKG` 1 y 2, capacidades.
- AC2. Plantilla de app (`pyos/sdk/plantilla/`) para programa de texto y app de `LOOK_API` 2.
- AC3. Herramienta `pyos/tools/sdk.py` (en el anfitrión): `nuevo`, `empaquetar` (PYOSPKG 1) y
  `firmar` (PYOSPKG 2 con una clave del desarrollador; para que el sistema lo acepte firmado,
  la clave tiene que estar en el almacén, es decir, autorizada por la raíz).
- AC4. Una prueba crea un paquete con la herramienta, lo instala y lo ejecuta en PyOS.
