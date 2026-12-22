# PyOS 5.0.0 «FUN Update» — Fase 1: auditoría del repositorio

Base auditada: `main` en `7c5bce0` (fusión de la 4.0.0, 8 dic 2026). Fase sin cambios de código:
este documento es lo único escrito.

**Resultado:** de las 20 funciones propuestas, 7 ya existen en LOOK, el Control Center o el sistema
(a veces con otro nombre), 9 tienen una base parcial y solo 4 no existen. Lo que de verdad falta es poco y
concreto: un registro de juegos instalados, una API de juegos documentada, un centro de
configuración único, perfiles, iconos personalizables, atajos con modificadores y las dos opcionales
visuales. La 5.0.0 debería ser sobre todo **integración y huecos**, no subsistemas nuevos.

## 1. Qué implementa PyOS hoy (resumen de arquitectura)

| Capa | Dónde | Qué hace | Notas para la 5.0.0 |
|---|---|---|---|
| Arranque | `pyos/uefi/start.py` (etapa 1, fija), `pyos/boot/` | Selector, cargador A/B verificado, kernel en `bootloader.zip` | La etapa 1 no se actualiza por UC: nada de la 5.0.0 puede depender de cambiarla |
| Kernel | `pyos/kernel/` (CPython 3.6.8 sobre Python.efi) | Memoria, procesos, planificador, syscalls (ABI 4), PyFS, red e1000, KCFS, drivers PS/2, framebuffer | Cambios aquí = riesgo alto; solo donde sea imprescindible (teclado) |
| PVM | `pyos/kernel/cpu/` | Intérprete en Python que ejecuta todo el espacio de usuario | 50–100× más lento que CPython; sin `import`, generadores ansiosos (`LIMITATIONS.md` §4). **Todo LOOK y todos los juegos corren aquí** |
| Espacio de usuario | `pyos/userland/` | `init`, `login`, `authd`, `svcd`, `eventd`, `confd`, `pkg`, 66 órdenes | Multiusuario desde 3.0 (sesión con el uid de la cuenta, elevación por `authd`) |
| LOOK (GUI) | `pyos/packages/look/` (`core.py` 2 022 líneas, `apps*.py`, `cc.py`, `games.py`, `fondos.py`, `icons.py`) | Gestor de ventanas, escritorio, 20+ apps, Control Center, accesibilidad, 14 idiomas | Dos modelos de app: dentro del proceso de LOOK (`LOOK_API` 1, `/usr/share/look/apps`) y en un proceso propio con ventana de LOOK (`LOOK_API` 2, `/lib/look2.py`) |
| Juegos | `pyos/packages/arcade/` (7 juegos de terminal + `lib/tui.py`), `pyos/packages/juegos/` (2), `look/lib/look/games.py` (Buscaminas, Serpiente gráfica, `GameCenter`) | Lista fija en código; un récord por juego en `/var/games/<juego>` | Ver §3 |
| Paquetes | `pyos/userland/sbin/pkg.py` (`PYOSPKG 1/2/3`) | Instalar/desinstalar; terceros (`3`) firmados y limitados | Base natural para «juegos instalados» |
| Coste gráfico | `docs/LOOK.md`, «Rendimiento» | El coste en UEFI es el número de `edk2.writemem` (uno por tramo de color) | Limita animaciones y fondos dinámicos |

Pruebas: 130 ficheros en `tests/`; la suite completa tarda ~57 min (994 pasadas, 3 omitidas el
8 dic sobre este mismo código). Hay pruebas de LOOK con máquina emulada (`lookdriver.py`,
`look_fuzz.py`, `test_look*.py`, `test_cc.py`, `test_games.py`, `test_a11y_i18n.py`), validación de
arranque en QEMU + OVMF (`scripts/validate_boot_qemu.py`, 6 criterios) y en VirtualBox
(`tests/qa/vbox_validate.ps1`, la ejecuta el propietario).

## 2. Las 20 funciones frente a lo que ya existe

Estado: **Existe** (falta poco o nada), **Parcial** (hay base útil), **No existe**.
Complejidad estimada: S (días), M (una semana), L (más).

| # | Función | Estado | Lo que ya hay | Lo que falta | Compl. |
|---|---|---|---|---|---|
| 1 | Lanzador de juegos | Parcial | `GameCenter` (3 botones fijos), menú `arcade` de terminal con récords | Lanzador que lea los juegos instalados; un solo sitio para los gráficos y los de terminal | M |
| 2 | Gestión de juegos instalados | Parcial | `pkg` y la app Aplicaciones instalan y quitan paquetes | Saber qué paquete es un juego: hoy la lista está escrita a mano en `arcade.py` y `games.py` | M |
| 3 | API de desarrollo de juegos | Parcial | `tui.py` (pantalla, bucle con ritmo fijo, `highscore`, `game_over`) para terminal; `Window` + `tick` para gráficos; plantillas `texto` y `ventana` del SDK | Documentarla como API estable, plantilla de juego, registro y récords por la API | M |
| 4 | Gestor de ventanas mejorado | Parcial | Encajar a izquierda/derecha/arriba con vista previa, 4 escritorios (Alt+1…4), minimizar, maximizar, Alt+Tab, modo concentración | Encajar con teclado y en cuartos, recordar tamaño/posición por app, «organizar ventanas» | M |
| 5 | Panel de aplicaciones | Parcial | Menú PyOS (F1/Super), buscador Alt+L (apps, órdenes, ficheros, secciones del CC) | Vista de todas las apps (incluidas las de terceros) por categorías | S–M |
| 6 | Atajos de teclado | Parcial | Tabla `SHORTCUTS` configurable con `atajo.<acción>=` en `~/.look.conf`; los conflictos se resuelven (gana el primero) | Pantalla para cambiarlos; combinaciones con Ctrl/Mayús/Super + flechas: **el driver PS/2 hoy no las envía** | M |
| 7 | Escalado de la interfaz | Existe | `zoom` 1 / 1,5 / 2 con fuentes Terminus 12×24 y 16×32 | La Terminal de LOOK no se amplía (8×19); revisar apps y juegos a 150 % | S |
| 8 | Modo de alto contraste | Existe | Tema `contraste`, `foco`, `daltonismo` | Revisar que lo respeten el Control Center, los juegos y los fondos | S |
| 9 | Centro de configuración único | Parcial | Control Center (8 secciones, Alt+C) y Ajustes (7 pestañas) **por separado**; el buscador ya indexa el CC | Unirlos: un solo punto de entrada sin perder ninguna opción ni los atajos actuales | M–L |
| 10 | Puntuaciones | Parcial | Un récord por juego (entero) en `/var/games` | Tabla de mejores puntuaciones por usuario, visible en el lanzador, vía API | S–M |
| 11 | Notificaciones | Existe | `eventd` (bus por temas, historial de 200), `notify`, avisos en LOOK, panel (Alt+N), «avisos tranquilos» y «fijos» | Opcional: silenciar por aplicación | S |
| 12 | Temas visuales | Existe | Azul, Bosque, Grafito + Calma y Alto contraste | Opcional: más temas o temas en fichero | S |
| 13 | Perfiles de configuración | No existe | — | Guardar y cambiar conjuntos de ajustes por usuario | M |
| 14 | Iconos personalizables | No existe | Iconos de vectores en `icons.py` | Elegir icono por app/acceso directo | S–M |
| 15 | Opciones de legibilidad | Existe | Lectura fácil, espaciado, guía de lectura, zoom | Comprobar cobertura en lo nuevo | S |
| 16 | Monitor de recursos | Existe | App Monitor, sección Monitor del CC, `top`, `free`, `df`, `monitor` | Nada imprescindible | S |
| 17 | Gestor de procesos | Existe | App Procesos (lista, terminar, matar), `ps`, `kill`, `nice`, `top` | Opcional: filtrar por usuario, prioridad desde la ventana | S |
| 18 | Mejoras del sistema de archivos | Parcial | PyStorage 4.0 (cuotas, `fsck`), Archivos con menú, copiar/cortar/pegar | Alcance sin definir. Límites conocidos: sin journaling, ~4 MiB por fichero (`LIMITATIONS.md` §6) | M–L |
| 19 | Animaciones | No existe | La opción `movimiento` ya quita efectos | Animaciones baratas y desactivables | M |
| 20 | Fondos dinámicos | No existe | 101 fondos estáticos (recetas dibujadas a 1/4) | Cambio según la hora con respaldo estático; nada animado de forma continua | S–M |

## 3. Qué necesita infraestructura nueva

1. **Registro de juegos.** Un fichero de descripción por juego que instale su paquete (por
   ejemplo `/usr/share/games/<id>.game`: nombre, tipo terminal o ventana, orden o app, icono).
   Lo leen el lanzador, el menú `arcade` y el panel de apps. Sustituye las dos listas fijas.
2. **Puntuaciones por usuario.** Hoy `highscore()` escribe en `/var/games`, que crea el primer juego
   que bate un récord. Desde la 3.0 la sesión corre con el uid de la cuenta, no con root. **Hipótesis
   sin confirmar:** en una sesión normal, `mkdir("/var/games")` o la escritura podrían fallar sin
   capturarse y cerrar el juego al batir el récord. `tests/test_games.py` lo prueba en una sesión
   que no reproduce ese caso. Se confirma en la Fase 1 bis con una prueba en sesión de usuario,
   antes de tocar nada (política de regresión cero: primero el estado de partida).
3. **Teclas con modificadores.** `ps2kbd.py` manda flechas sin modificador y Super suelto
   (`ESC[29~`). Para Super/Ctrl+flechas hace falta que el driver envíe secuencias tipo xterm
   (`ESC[1;5D`…). Es el único cambio de kernel que pide esta versión.
4. **Perfiles.** Los ajustes viven en dos sitios: `~/.look.conf` (por usuario) y `acc.*` en
   `/etc/pyos.conf` (de todo el sistema, vía `confd`). Un perfil por usuario solo puede cubrir
   con seguridad lo primero; lo segundo necesita elevación o quedarse fuera.
5. **Ventanas de otros procesos.** *Corrección del 18 dic:* sí existen desde la 2.0
   (`/lib/look2.py`, `LOOK_API` 2); `LIMITATIONS.md` §7 y una línea de `LOOK.md` estaban
   desfasados. Los juegos gráficos pueden ser apps de LOOK (dentro de su proceso) o procesos
   propios con ventana; el registro admite los dos (Fase 2).

## 4. Problemas de compatibilidad a vigilar

- **PVM:** nada de `import`, `super()` sin argumentos ni metaclases en código de usuario; los
  generadores se evalúan enteros. Una API de juegos tiene que vivir dentro de esos límites.
- **`LOOK_API = 2`:** lo nuevo debe ser aditivo (subir a 3 sin romper las apps de la 2) y quedar
  documentado en el CHANGELOG.
- **Configuración existente:** claves de `~/.look.conf` y `/etc/pyos.conf` intactas; atajos
  personalizados (`atajo.*`) respetados.
- **Paquetes de terceros (`PYOSPKG 3`):** un juego de terceros solo puede instalar en sus rutas
  permitidas; el registro de juegos tiene que caber ahí.
- **Idiomas:** cada texto nuevo va a los catálogos de los 14 idiomas, como en la 4.0.0
  (`pyos/locale/`, `python3 -m pyos.tools.i18n extraer`).
- **Migración 4.0.0 → 5.0.0:** como en la 4.0.0, actualización U por Update Center con vuelta
  atrás; nada que cambie el formato del disco salvo decisión expresa (ver 18).

## 5. Riesgos para estabilidad y rendimiento

| Riesgo | Por qué | Cómo se controla |
|---|---|---|
| Animaciones y fondos dinámicos | Cada fotograma cuesta llamadas a `writemem`; la PVM es lenta | Opcionales, apagadas con `movimiento`; medir con el banco de LOOK antes y después |
| `core.py` monolítico (2 022 líneas) | Tocar el WM afecta a todas las apps | Cambios pequeños, `look_fuzz.py` y `test_look*` tras cada bloque |
| Driver de teclado | Afecta a todas las terminales y programas | Secuencias nuevas solo con modificador; lo que ya existe no cambia; pruebas del driver |
| Unir CC y Ajustes | Riesgo de perder opciones o atajos | Inventario de opciones antes; Ajustes sigue abriéndose (compatibilidad) |
| Sistema de archivos | Un cambio de formato pide migración y vuelta atrás | Fuera, salvo decisión explícita; preferir mejoras de uso (Archivos) |
| Memoria de LOOK | Apps nuevas cargadas al arrancar | Carga perezosa: cada app se crea al abrirla, como hoy |

## 6. Orden recomendado

1. **Fase 1 bis — línea base:** suite completa y QEMU sobre `main`; confirmar o descartar el fallo de
   `/var/games`. Medir el arranque de LOOK y la memoria como referencia.
2. **Fase 2 — diseño:** las decisiones de §7 y el diseño por función.
3. **Bloque A, juegos** (1, 2, 3, 10): registro → API y plantilla → puntuaciones → lanzador.
4. **Bloque B, configuración** (9, 13, 12, 14, 7, 8, 15): centro único → perfiles → temas e iconos →
   repaso de escalado, contraste y legibilidad.
5. **Bloque C, escritorio** (4, 6, 5): teclas con modificador en el kernel → atajos y su pantalla →
   gestor de ventanas → panel de apps.
6. **Bloque D, herramientas** (16, 17, 11, 18): retoques pequeños y mejoras de uso de Archivos.
7. **Bloque E, opcional** (20, 19): fondos por hora y animaciones, solo si no retrasan.
8. **Fases 4 y 5:** suite completa, `look_fuzz`, banco de LOOK, QEMU (6 criterios), documentación,
   CHANGELOG y notas. VirtualBox y hardware real los prueba el propietario.

## 7. Decisiones que tiene que tomar el propietario

| Id | Decisión | Propuesta |
|---|---|---|
| D5-1 | Cómo se declara un juego instalado | Fichero `.game` por juego en `/usr/share/games` (y `/usr/local/share/games` para terceros) |
| D5-2 | Dónde van las puntuaciones | Por usuario en su carpeta (`~/.pyos/juegos`); sin tabla común entre usuarios en esta versión |
| D5-3 | Centro de configuración único | El Control Center absorbe las pestañas de Ajustes como secciones; «Ajustes» sigue existiendo como acceso directo a esas secciones |
| D5-4 | Alcance de la función 18 | Solo mejoras de uso y fiabilidad sin cambiar el formato de PyFS (nada de journaling ni de ficheros > 4 MiB en esta versión) |
| D5-5 | Cambio en el driver de teclado | Sí, aditivo: secuencias con modificador para flechas, Inicio/Fin y Super |
| D5-6 | Animaciones y fondos dinámicos | Fondos que cambian con la hora del día (sin animación continua); animaciones solo al abrir/cerrar/minimizar, cortas y apagadas con `movimiento` |
