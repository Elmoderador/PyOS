# PyOS 5.0.0 — Bloque A (juegos y Chess): resultado

Funciones 1, 2, 3 y 10 de la FUN Update, más Chess (decisión del propietario del 18 dic).
Diseño en `FASE2_5.0.0.md`; uso y API en `docs/JUEGOS.md`. Línea base en `FASE1B_5.0.0.md`.

**Resultado:** las cuatro funciones y Chess están hechos y probados en la máquina emulada y en
QEMU + OVMF. Sin regresiones en la suite. Dos defectos previos corregidos de paso.
Pendiente: VirtualBox y hardware real (los prueba el propietario).

## 1. Qué se ha hecho

| Función | Qué hay | Dónde |
|---|---|---|
| 1. Lanzador de juegos | «Juegos» de LOOK lee el registro: icono, descripción, tu mejor marca, Jugar (Intro/doble clic), una letra salta al juego. `arcade` también lee el registro | `look/lib/look/games.py`, `arcade/bin/arcade.py` |
| 2. Gestión de juegos | Vista «Instalados» (paquete, origen, `.game` no válidos con su motivo), favoritos y ocultos por usuario | `look/lib/look/games.py` |
| 3. API de juegos | Registro `.game` (tipos `terminal`, `ventana`, `look`), `/lib/games.py` (`GAMES_API = 1`), plantilla `juego` del SDK, `docs/JUEGOS.md` | `userland/lib/games.py`, `sdk/plantilla/juego` |
| 10. Puntuaciones | Las 10 mejores marcas por usuario y juego en `~/.pyos/juegos`; tabla en el lanzador; `highscore()` y Buscaminas/Serpiente las usan | `userland/lib/games.py` |
| Chess | Ajedrez completo en el Arcade, contra la IA (3 niveles) o entre dos; récord por nivel | `arcade/bin/chess.py`, `arcade/lib/chess.py` |

12 juegos registrados: los 8 del Arcade (con Chess), Adivina y Tres en raya, Buscaminas y
Serpiente. Textos nuevos traducidos a los 14 idiomas (`i18n comprobar`: 0 problemas); escritos a
mano, sin revisión de hablantes nativos. Las letras de pieza de Chess en euskera (`E D G A Z P`)
son las que me parecen correctas, pero no las he podido confirmar.

## 2. Defectos corregidos

| Defecto (desde) | Efecto | Arreglo | Prueba |
|---|---|---|---|
| Récord de otra cuenta en `/var/games` (3.0) | El juego de terminal se cerraba con `PermissionError` al batir el récord | Récords por usuario; `/var/games` solo se lee (lo propio) | `test_api_de_juegos_en_la_pvm` |
| `pkg` y `usr/share` (4.0.0) | Las apps de LOOK y los `.game` de un paquete opcional iban a `/usr/local/usr/share` y no aparecían | Van a `/usr/local/share`, donde los busca el kernel | `test_pkg_pone_usr_share_donde_lo_busca_el_kernel` (falla en `main`, pasa ahora) |

## 3. Pruebas

| Prueba | Resultado |
|---|---|
| `tests/test_juegos5.py` (nueva) | 23 pasadas: `perft` en 5 posiciones de referencia, finales de partida, notación, IA (mate en 1, sin tiempo sigue dando jugada legal), registro (validaciones, ruta de respaldo), API en la PVM, Arcade, mate del loco, partida contra la IA, plantilla del SDK instalada como paquete, `pkg` y `usr/share`, lanzador de LOOK abriendo Chess |
| `tests/test_term.py`, `tests/uefi_smoke.py` | Esperaban `juegos` 1.0.0 con 2 ficheros; ahora 1.1.0 con 4 (los dos `.game`) |
| `tests/test_look.py` | 3 pruebas cambiadas: hacían clic en los botones del centro de juegos antiguo; ahora usan el teclado del lanzador y comprueban lo mismo (Arcade en una Terminal y el teclado vuelve, Buscaminas y Serpiente, resaltado de un botón) |
| Suite completa (`PYOS_SRC_310`, `PY36`) | **1025 pasadas, 0 falladas, 3 omitidas** (54 min): las 1002 de la línea base más las 23 nuevas. Las 3 omitidas, como en la línea base, necesitan el historial git |
| QEMU + OVMF, imagen de desarrollo `c93d0512…` (código final del bloque) | **SUPERADA** (6 de 6). LOOK listo en 2 077 ms (línea base 2 082 ms): carga y compilación 1 236 ms (1 259), primer dibujo 841 ms (823) |
| QEMU + OVMF, imagen intermedia `ae74c5d1…` | también SUPERADA; 2 206 ms, con la suite corriendo a la vez |

## 4. Recursos frente a la línea base

| Medida | Línea base | Bloque A |
|---|---|---|
| LOOK listo, máquina emulada (mediana de 3) | 54 ms | 48 ms |
| Instrucciones de la PVM hasta el escritorio | 70 334 | 70 478 (+0,2 %) |
| `VmRSS` LOOK / total | 28 / 340 kB | 28 / 340 kB |
| Servicios nuevos | — | ninguno |

LOOK no carga la API de juegos al arrancar: la carga al abrir «Juegos» o un juego. Chess solo
gasta CPU mientras la IA piensa, en su propio proceso.

## 5. Chess: velocidad de la IA

Medida con una sonda que llama a la IA en tres posiciones (inicial, italiana, «Kiwipete»):

| Dónde | Nodos por segundo | Profundidad alcanzada (Fácil / Medio / Difícil) |
|---|---|---|
| Máquina emulada (PVM sobre CPython) | ~900 | 1 / 2–3 / 2–3 |
| QEMU sin aceleración (TCG) | ~20 | 0–1 / 0–1 / 0–1 |

En QEMU sin aceleración la IA juega poco más que capturas sueltas y se pasaba del tope de
tiempo (hasta 14 s en Difícil) porque miraba el reloj cada 32 nodos. Corregido: ahora mira cada 8 y
el margen para terminar la primera profundidad es la mitad del tope. Medido otra vez en QEMU:
Fácil 0,7–1,3 s, Medio 2,4–3,3 s, Difícil 4,1–6,1 s (antes, hasta 14 s). Una jugada del
jugador cuesta además ~0,25 s en QEMU (generar las jugadas legales).

Con virtualización por hardware (VirtualBox con VT-x/AMD-V) debería ir bastante más rápido, pero
no lo he podido medir aquí.

## 6. Limitaciones conocidas

- La IA de Chess es fuerte solo donde la PVM va rápida; es una IA para jugar tranquilamente,
  no un motor de competición.
- Chess es de terminal (consola UEFI monocroma): letras, no figuras.
- Un juego `look` de terceros corre dentro de LOOK; para terceros se recomienda `ventana`.
- Los récords anteriores de `/var/games` que eran de otra cuenta no se importan a nadie.
