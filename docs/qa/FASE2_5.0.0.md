# PyOS 5.0.0 «FUN Update» — Fase 2: diseño técnico

Decisiones D5-1 a D5-6 aprobadas por el propietario el 18 dic 2026, más **Chess** en el Arcade.
Este documento detalla el Bloque A (juegos y Chess), que es el siguiente en implementarse. Los
bloques B a E se diseñan aquí a grandes rasgos; cada uno se concreta antes de empezarlo.

## A. Juegos

### A1. Registro de juegos (`.game`) — funciones 1 y 2

Un fichero por juego, en texto `clave: valor` como `PKGINFO`. Lo instala el paquete del juego.

| Dónde | Quién |
|---|---|
| `/usr/share/games/<id>.game` | paquetes del sistema (`arcade`, `juegos`, `look`) |
| `/usr/local/share/games/<id>.game` | paquetes de terceros (`PYOSPKG 3` ya puede escribir en `/usr/local/`) |

| Clave | Obligatoria | Valor |
|---|---|---|
| `formato` | sí | `1` |
| `id` | sí | `[a-z0-9-]`, 1–32; igual al nombre del fichero |
| `nombre` | sí | texto en castellano (se traduce con `tr()`) |
| `tipo` | sí | `terminal` (programa aparte, pantalla completa), `ventana` (proceso propio con ventana de LOOK, `/lib/look2.py`) o `look` (ventana dentro del proceso de LOOK) |
| `orden` | si `terminal` o `ventana` | ruta del programa, solo bajo `/bin/` o `/usr/local/bin/` |
| `app` | si `look` | nombre de la ventana de juego registrada en LOOK |
| `descripcion`, `icono`, `paquete` | no | texto; clave de `ICONS` (si no existe, `games`); paquete dueño |
| `puntuacion` | no | `alta` (más es mejor, por defecto), `baja` (menos es mejor: tiempos, jugadas) o `no` |
| `unidad` | no | `puntos`, `s`, `jugadas`… (solo para mostrar) |
| `marcador` | no | tabla de récords que enseña el lanzador (por defecto, el `id`; Chess: `chess-medio`) |

*Cambios hechos al implementar (18 dic):* tipo `ventana` y clave `marcador`; `/usr/share/games` ya
mezcla `/usr/local/share/games` (ruta de respaldo del kernel), así que se lee una sola carpeta y
se distingue el origen comparando las dos copias; y `pkg` instalaba `usr/share/...` de los
paquetes opcionales fuera de esa ruta (defecto de la 4.0.0, corregido). Detalle en
`docs/JUEGOS.md`.

Reglas: claves desconocidas se ignoran (compatibilidad hacia delante); un fichero inválido no
rompe nada, aparece como «no válido» en la gestión de juegos con el motivo; como mucho 4 KiB por
fichero y 200 juegos; si un `id` está en los dos sitios, gana el del sistema.

### A2. API de juegos `/lib/games.py` (`GAMES_API = 1`) — función 3

Biblioteca de espacio de usuario que se carga con `include("/lib/games.py")`, dentro de los
límites de la PVM (sin `import`, sin generadores).

| Función | Qué hace |
|---|---|
| `game_list()` | lista de juegos válidos (diccionarios), ordenada por nombre |
| `game_get(id)` | un juego o `None` |
| `game_problems()` | ficheros `.game` no válidos y el motivo |
| `score_table(id)` | las 10 mejores marcas del usuario: `[(valor, fecha, extra)]`, en el orden del juego |
| `score_best(id)` | la mejor o `None` |
| `score_submit(id, valor, extra="")` | guarda si entra en las 10; devuelve el puesto (1–10) o 0. **Nunca lanza** `OSError`: si no puede guardar, devuelve 0 |

Puntuaciones (D5-2): `~/.pyos/juegos/<id>.txt`, una marca por línea (`valor␉fecha␉extra`), solo del
usuario de la sesión. El `id` se valida antes de formar la ruta (sin `/` ni `..`).

Compatibilidad (regresión cero):

- `highscore(game, score)` de `/lib/tui.py` y `best_get`/`best_put` de LOOK siguen existiendo con
  la misma firma; por dentro usan la API. Así se arregla el fallo de la línea base (récord de otro
  usuario → `PermissionError` sin capturar) sin tocar cada juego.
- `/var/games` no se borra ni se cambia. La primera vez que un usuario abre la tabla de un juego,
  si `/var/games/<id>` existe **y es suyo** (mismo uid), se importa como su marca.

Documentación: `docs/JUEGOS.md` (formato `.game`, API, ejemplos) y una plantilla `juego` en el SDK.

### A3. Lanzador de juegos — función 1

La ventana «Juegos» de LOOK (`GameCenter`) pasa a leer el registro: lista con icono, nombre,
descripción y mejor marca del usuario; Jugar (Intro o doble clic), Puntuaciones, Favorito.
Los juegos `terminal` se abren en una ventana Terminal con su `orden`; los `look`, como ventana.
Todo manejable con teclado, con el tema, el zoom y el alto contraste actuales.

El menú `arcade` de terminal lista los juegos `terminal` del registro (con su récord). Si el
registro estuviera vacío, usa la lista fija de antes.

### A4. Gestión de juegos instalados — función 2

Dentro de «Juegos», vista «Instalados»: juego, paquete, origen (sistema o tercero), ficheros no
válidos con su motivo. Desinstalar lleva a «Aplicaciones» con el paquete seleccionado (misma
lógica de `pkg` que hoy; los paquetes del sistema no se quitan). Favoritos y ocultos, por usuario,
en `~/.pyos/juegos/lanzador.conf`.

### A5. Chess (ajedrez) — en el paquete `arcade`

**Base reutilizable comprobada:** no hay nada de ajedrez en el repositorio. Se reutiliza
`/lib/tui.py` (pantalla con doble búfer, teclado crudo, `game_over`), la API de A2 y el registro
de A1. Sin motor externo ni dependencias.

| Parte | Diseño |
|---|---|
| Ficheros | `arcade/bin/chess.py` (interfaz), `arcade/lib/chess.py` (reglas e IA, sin syscalls), `arcade/usr/share/games/chess.game` |
| Reglas | completas: enroque, captura al paso, promoción a elegir, jaque, mate, ahogado, 50 jugadas, triple repetición, material insuficiente |
| Tablero | buzón 10×12 (lista de 120); generación pseudolegal + comprobación de rey atacado |
| IA | negamax con poda alfa-beta, material + tablas de posición, ordenación de capturas (MVV-LVA), profundización iterativa con **tope de tiempo**: Fácil (profundidad 1 con azar), Medio (≈1,5 s), Difícil (≈4 s). Siempre responde con una jugada legal aunque se acabe el tiempo |
| Modos | contra la IA (elegir color y nivel) o 2 jugadores en el mismo equipo |
| Interfaz | terminal, sin colores (la consola UEFI es monocroma): letras de pieza (blancas mayúsculas, negras minúsculas, letras traducibles: en castellano R D T A C P), casillas oscuras con `░`, coordenadas, última jugada, jaque, piezas capturadas, lista de jugadas. Flechas + Intro, o escribir la jugada (`e2e4`). Deshacer, girar tablero, rendirse, nueva, salir |
| Puntuaciones | solo al ganar a la IA: tablas `chess-facil`, `chess-medio`, `chess-dificil`, `puntuacion: baja`, `unidad: jugadas` (ganar en menos jugadas es mejor). Las partidas de 2 jugadores no puntúan |
| Recursos | sin hilos ni servicios; la IA solo calcula en su turno, en el proceso del juego (LOOK no se congela: es otro proceso) |

Pruebas: reglas probadas con `perft` en CPython del anfitrión (posición inicial, profundidad 3 =
8 902 nodos; «Kiwipete», profundidad 2 = 2 039), mate del pastor, ahogado, enroque, al paso y
promoción; partida en la máquina emulada (PVM) hasta un mate; velocidad de la IA medida en la PVM.

### Riesgos del Bloque A

| Riesgo | Control |
|---|---|
| La IA es lenta en la PVM (QEMU sin aceleración: ~3 000 iteraciones/s de `spin`) | Tope de tiempo y profundidad iterativa; se mide y se documenta lo que alcanza cada nivel |
| Romper los récords existentes | Firmas de `highscore`/`best_*` intactas, importación de `/var/games` solo de lo propio |
| Textos nuevos sin traducir | Catálogos de los 14 idiomas, como en la 4.0.0 |

## B–E. Resto de bloques (resumen)

| Bloque | Funciones | Enfoque |
|---|---|---|
| B. Configuración | 9, 13, 12, 14, 7, 8, 15 | El Control Center absorbe las 7 pestañas de Ajustes como secciones; «Ajustes» abre esas secciones (D5-3). Perfiles por usuario solo con lo de `~/.look.conf`. Iconos por app en `~/.look.conf`. Repaso de escalado, contraste y legibilidad en lo nuevo |
| C. Escritorio | 4, 6, 5 | Driver PS/2: secuencias xterm con modificador (`ESC[1;<m><letra>`), aditivas (D5-5). Encajar con Super+flechas y en cuartos, recordar posición por app, pantalla de atajos, panel de todas las apps |
| D. Herramientas | 16, 17, 11, 18 | Retoques en Procesos/Monitor (filtro por usuario, prioridad), silenciar avisos por app, mejoras de uso de Archivos sin cambiar PyFS (D5-4) |
| E. Opcional | 20, 19 | Fondos por hora del día (se redibuja solo al cambiar de franja) y animaciones cortas al abrir/cerrar/minimizar, desactivadas con `movimiento` (D5-6) |
