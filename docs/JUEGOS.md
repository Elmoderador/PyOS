# Juegos en PyOS (API de juegos 1, desde la 5.0.0)

Un juego de PyOS es un programa normal más un fichero `.game` que lo registra. Con eso aparece
en el lanzador «Juegos» de LOOK y, si es de terminal, en el menú `arcade`; sus récords se guardan
por usuario con `/lib/games.py`. Sin dependencias: todo es Python dentro de la PVM.

## 1. El registro: un fichero `.game`

| Dónde | Quién lo pone |
|---|---|
| `/usr/share/games/<id>.game` | paquetes del sistema (`arcade`, `juegos`, `look`) |
| `/usr/local/share/games/<id>.game` | paquetes opcionales: en el paquete se declara como `usr/share/games/<id>.game` y `pkg` lo instala ahí |

El kernel enseña lo de `/usr/local/share/games` también dentro de `/usr/share/games` (ruta de
respaldo de solo lectura); si el mismo nombre está en los dos sitios, gana el del sistema y el
otro sale como «repetido» en «Juegos → Instalados».

```
# Comentarios con #. Texto UTF-8, como mucho 4 KiB.
formato: 1
id: holajuego
nombre: Hola juego
descripcion: adivina el número en los menos intentos posibles
tipo: terminal
orden: /bin/holajuego.py
paquete: holajuego
puntuacion: baja
unidad: intentos
```

| Clave | Obligatoria | Valor |
|---|---|---|
| `formato` | sí | `1` |
| `id` | sí | minúsculas, cifras y `-`, de 1 a 32; igual que el nombre del fichero |
| `nombre` | sí | se muestra con `tr()`: si el texto está en los catálogos, sale traducido |
| `tipo` | sí | `terminal`: pantalla completa en un terminal · `ventana`: proceso propio con una ventana de LOOK (`/lib/look2.py`) · `look`: ventana dentro del proceso de LOOK |
| `orden` | con `terminal` y `ventana` | un `.py` de `/bin/` o `/usr/local/bin/` (un paquete opcional que declara `bin/x.py` puede poner `/bin/x.py`: el kernel lo encuentra en `/usr/local/bin`) |
| `app` | con `look` | nombre de la app de LOOK (`LOOK_APPS`) que abre el juego |
| `descripcion` | no | una línea |
| `icono` | no | un icono de LOOK (`/lib/look/icons.py`); si no existe, `games` |
| `paquete` | no | el paquete que lo instala |
| `puntuacion` | no | `alta` (más es mejor, por defecto), `baja` (menos es mejor: tiempos, intentos) o `no` |
| `unidad` | no | solo para mostrar: `puntos`, `s`, `jugadas`… |
| `marcador` | no | la tabla de récords que enseña el lanzador (por defecto, el `id`) |

Claves desconocidas: se ignoran. Un fichero que no vale no rompe nada: sale en
«Juegos → Instalados» con el motivo.

Para juegos de terceros, `ventana` o `terminal` son mejores que `look`: un fallo se queda en
su proceso. `look` es para apps de LOOK que ya existen (`docs/LOOK.md`).

## 2. La API: `/lib/games.py`

```python
include("/lib/games.py")          # /lib/tui.py ya la incluye
```

| Función | Devuelve |
|---|---|
| `game_list()` | los juegos válidos (diccionarios con las claves del `.game` más `origen` y `fichero`), por nombre |
| `game_get(id)` | uno, o `None` |
| `game_program(juego)` | la ruta real del programa de un juego `terminal`/`ventana`, o `None` |
| `game_problems()` | `[(fichero, motivo)]` de los `.game` que no valen |
| `score_table(id, orden=None)` | las 10 mejores marcas del usuario: `[(valor, segundos, extra)]`, la mejor primero |
| `score_best(id, orden=None)` | la mejor, o `None` |
| `score_submit(id, valor, extra="", orden=None)` | guarda la marca si entra entre las 10 y devuelve el puesto (1–10), o 0. **No lanza `OSError`**: si no puede guardar, devuelve 0 |
| `score_date(segundos)` | la fecha de una marca, en el formato del idioma |
| `game_user_dir()` | `~/.pyos/juegos` (la crea): para otros datos del juego |

`orden` es `"alta"` o `"baja"`; si no se da, se toma del `.game` del juego (o del juego padre:
`chess-facil` → `chess`) y, si no hay, `"alta"`. `GAMES_API` vale `1`.

**Récords.** Son de cada cuenta: `~/.pyos/juegos/<id>.txt`, una marca por línea
(`valor<TAB>segundos<TAB>extra`). Un juego puede usar varias tablas (Chess usa `chess-facil`,
`chess-medio` y `chess-dificil`). Los récords de antes de la 5.0.0 (`/var/games/<id>`) se
importan la primera vez que se lee la tabla, **solo si el fichero es de esa cuenta**; `/var/games`
no se borra ni se cambia.

`highscore(juego, puntos)` de `/lib/tui.py` sigue funcionando igual (más es mejor) y usa esta API.

## 3. Un juego nuevo en cinco minutos

```
python3 -m pyos.tools.sdk nuevo holajuego juego     # bin/holajuego.py + usr/share/games/holajuego.game
python3 -m pyos.tools.sdk empaquetar holajuego      # holajuego-1.0.0.pkg (o «firmar» con tu clave)
```

En PyOS: `elevar pkg install /root/holajuego-1.0.0.pkg`. Aparece en «Juegos» y en `arcade`.

## 4. Lo que trae PyOS

| Juego | Tipo | Récord |
|---|---|---|
| Snake, Tetris, Pong, Breakout, Invaders, 2048, Minas | terminal (`arcade`) | puntos (más es mejor) |
| **Chess** (5.0.0) | terminal (`arcade`) | jugadas para ganar a la IA, por nivel (menos es mejor) |
| Adivina, Tres en raya | terminal (`juegos`) | — |
| Buscaminas, Serpiente | look | segundos (menos es mejor) / puntos |
| **BUS RUNNER** (5.0.0) | look | puntos (más es mejor) |

### BUS RUNNER

Juego propio de PyOS: eres un paquete de datos que corre por el bus. Tres carriles vistos desde
arriba; lo que viene baja hacia ti y cada vez más deprisa (de 150 a 70 ms por paso).

- **Teclas:** ← → cambian de carril, ↑ salta, ↓ se agacha, espacio pausa, Intro (o un clic)
  empieza otra al acabar.
- **Obstáculos:** los procesos zombi (Z) se saltan; las interrupciones (IRQ) se pasan agachado;
  el cortafuegos (tapa dos carriles) y los pánicos de KCFS solo se esquivan cambiando de carril.
  Nunca salen tres carriles cerrados a la vez.
- **Bytes y mejoras:** cada byte recogido son 64 bytes; cada 4 KiB, 100 puntos. **elevar**: un rato
  inmune. **caché**: imán (recoge los bytes de los tres carriles). **sync**: una vida más (al
  chocar sigues, con lo que tenías cerca despejado).
- **Puntos:** uno por fila recorrida más los premios de 4 KiB. Récords por cuenta (`look-busrunner`).
- **Rendimiento:** en cada paso se repintan el bus y la línea de puntos (y el panel lateral solo si
  cambia), no la ventana entera. En la máquina emulada cuesta unas 5 000 instrucciones de la PVM
  por paso, del orden de la Serpiente.
- **Código:** `/lib/look/busrunner.py`, que se compila la primera vez que se abre.
- **Huevo de pascua:** existe. Imita la pantalla de pánico de KCFS dentro de la ventana del juego,
  con el código `EASTER EGG`: no detiene nada, no escribe informes y una tecla vuelve a la partida.
  Cómo se encuentra queda para quien juegue.

### Chess

Ajedrez con todas las reglas (enroque, al paso, promoción a elegir, jaque mate, ahogado, 50
jugadas, triple repetición, material insuficiente), contra la IA (con blancas o negras) o entre
dos personas en el mismo equipo.

- **Mover:** flechas e Intro (pieza y casilla), o escribir la jugada: `e2e4`, `e7e8d` (la
  quinta letra elige la promoción; vale también `q r b n`). U deshace (contra la IA, tu jugada y
  la suya), V gira el tablero, R se rinde, N partida nueva, Q o Esc salen.
- **Pantalla:** letras de pieza (blancas en mayúscula, negras en minúscula; en castellano R D T
  A C P), casillas oscuras con `░`, la última jugada marcada con un punto, coordenadas, piezas
  capturadas y lista de jugadas. La consola de UEFI no tiene colores.
- **IA:** negamax con poda alfa-beta, valor del material y de la posición, capturas primero y
  profundidad que crece mientras quede tiempo. Tope por nivel: Fácil 0,3 s (y algo de azar),
  Medio 1,5 s, Difícil 4 s. Siempre contesta con una jugada legal. Su fuerza depende de la
  velocidad de la máquina: en la máquina emulada, Medio llega a profundidad 2–3; en QEMU sin
  aceleración, mucho menos.
- **Récords:** solo al ganar a la IA: las jugadas que has necesitado, en la tabla de ese nivel.
- **Código:** `/lib/chess.py` (reglas e IA, sin llamadas al sistema; probado con `perft` en cinco
  posiciones de referencia) y `/bin/chess.py` (pantalla).
