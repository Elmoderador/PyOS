# PyOS 5.0.0 — Bloques B, C, D y E: resultado

Pedido por el propietario el 19 dic 2026: «Seguimos con la fase B, C, D... sin parar, cuando
termines la v5.0.0 hacemos la revisión exhaustiva». Aprobaciones de partida: D5-3 (el Control
Center absorbe Ajustes y Ajustes queda como acceso compatible), D5-5 (cambio aditivo en PS/2 para
combinaciones con modificadores), D5-6 (animaciones cortas y desactivables, fondos según la hora).

**Resultado:** los cuatro bloques están hechos y probados en la máquina emulada. Resultados de la
suite y de QEMU en §5. Sin probar en VirtualBox ni en hardware real (los prueba el propietario).

## 1. Qué se ha hecho

| Bloque | Qué hay | Dónde |
|---|---|---|
| B Control Center | Ajustes pasa a ser secciones del CC (`SettingsPane` dentro del CC; `Settings()` y «Ajustes» abren el CC en la sección que toca). Secciones nuevas: Iconos, Perfiles, Atajos de teclado. Temas `.tema` con contraste WCAG 4,5:1 comprobado («Atardecer», «Océano»). Barra lateral con desplazamiento | `look/lib/look/apps.py`, `apps3.py`, `cc.py`, `kit.py`, `core.py`, `usr/share/look/temas/` |
| C Escritorio | PS/2: secuencias xterm con modificadores (`ESC[1;mX`, `ESC[n;m~`) solo con la pantalla gráfica tomada; Super suelta abre el menú. Super+flechas (mitades, cuartos, maximizar, minimizar); arrastre a la esquina = cuarto. Recordar el sitio de cada ventana. Panel «Todas las apps» (Alt+A) | `kernel/drivers/ps2kbd.py`, `gfx.py`, `look/lib/look/core.py`, `panel.py` (nuevo), `games.py` |
| D Herramientas | Archivos: orden (F3), salto al escribir, Inicio/Fin, espacio libre, selección al subir. Procesos: UID, NICE, «Solo los míos», prioridad (syscall 97 o `elevar -c sys.nice renice`). Orden `renice`. Avisos silenciables por origen; `notify --app` | `apps.py`, `apps3.py`, `core.py`, `userland/bin/renice.py` (nuevo), `notify.py` |
| E Movimiento y fondos | Animación de contorno al abrir, cerrar y minimizar (4 pasos × 30 ms). Fondo «Montes según la hora» (4 franjas), recargado al cambiar de franja | `core.py`, `fondos.py`, `apps.py` |
| Idiomas | ~95 textos nuevos traducidos a en, pt, ca, eu, gl, de, fr, it (+ en-GB, pt-BR, valenciano donde cambian). Corrige también un hueco del bloque UX: la bienvenida de PyOS Term y «¿quisiste decir…?» no estaban traducidas, así que en un disco nuevo (inglés) salían en castellano | `pyos/locale/*` |
| Versión | `VERSION = "5.0.0"` y `look` 5.0.0 | `kernel/version.py`, `look/PKGINFO` |

### BUS RUNNER (añadido el 19 dic por decisión del propietario: «dentro de la 5.0.0»)

Juego propio de LOOK (`/lib/look/busrunner.py`, `.game` en el paquete `look`): tres carriles,
obstáculos con nombres de PyOS, bytes y mejoras, récords por cuenta. Se compila al abrirlo por
primera vez. Coste medido en la máquina emulada: ~5 000 instrucciones de la PVM por paso, del
orden de la Serpiente (~36 000 instrucciones por segundo jugando, frente a 31 600). Cada paso
repinta el bus y la línea de puntos, no la ventana entera. Sin medir en UEFI real.

Huevo de pascua (escribir `panic` durante la partida): la pantalla de pánico de KCFS imitada
dentro de la ventana del juego, con los textos reales de la pantalla en cada idioma y el código
`EASTER EGG`. No hay llamada al sistema nueva: el kernel no interviene, no se escribe informe
(la prueba comprueba `/proc/kcfs`) y una tecla devuelve a la partida en pausa. Diferencia con la
real: el título no está a doble tamaño (LOOK no tiene texto ampliado; se dibuja en «negrita»).

## 2. Compatibilidad

- **Ajustes:** el acceso del escritorio, la entrada del menú y `Settings(tab)` siguen existiendo;
  abren el CC. Los ajustes guardados (`~/.look.conf`) no cambian de formato; las claves nuevas
  (`icono.*`, `atajo.*`, `ventana.*`, `animaciones`, `recordar_sitio`, `avisos_silenciados`,
  `wallpaper=dinamico:montes`) se ignoran en una 4.0.0.
- **Teclado:** en consola de texto el driver PS/2 manda exactamente lo mismo que en 4.0.0; las
  secuencias con modificadores solo salen mientras un proceso tiene la pantalla gráfica.
- **Actualización 4.0.0 → 5.0.0:** prueba nueva `tests/test_migracion_500.py` con el código de la
  etiqueta `v4.0.0` (git archive) construyendo la máquina de partida: arranque de prueba,
  confirmación, datos intactos y el idioma se queda en castellano; y con `ucd` roto, vuelta sola
  a la 4.0.0. Necesita `PYOS_SRC_400`; sin él se omite.

## 3. Cambios hechos tras probar

- Arrastrar al borde: la zona de esquina medía 1/6 de la altura (122 px a 768) y una ventana
  soltada a 71 px del borde superior quedaba en un cuarto en vez de en media pantalla. Ahora es
  `min(40, alto/12)`, la esquina de verdad. Prueba unitaria nueva.
- Presupuesto de catálogos en la imagen: 460 → 520 KiB (medido: 493 KiB).
- **Memoria con animaciones (encontrado por el fuzz de LOOK):** cada paso daña 8 tiras y una
  ventana con imagen (Paint, Imágenes) mandaba su imagen entera en cada una; todo se juntaba
  antes de enviarlo. Con Paint abierto la memoria medida de LOOK subía a 18 MB y la estimada de
  la PVM rozaba la cuota (64 MB): `MemoryError` intermitente. Ahora una región con imagen se
  envía en cuanto se dibuja (pinta lo mismo). Medido con el fuzz corto: 4,9 MB (4.0.0: 6,2 MB;
  también mejora el arrastre en modo contorno). Prueba nueva que falla sin el arreglo (16,8 MB).
- **Arranque de LOOK:** los `.tema` se leían y se les comprobaba el contraste en cada arranque
  (+36 % de instrucciones hasta el escritorio). Ahora se leen al abrir Apariencia, al cambiar de
  tema desde el menú o si el tema guardado es de fichero. Máquina emulada: 70 334 instrucciones en
  4.0.0, 95 582 antes del cambio y 74 547 después (+6 %); memoria de LOOK al arrancar, igual (28 KiB
  de páginas del núcleo, 344 KiB en total frente a 340).
- **Buscador global del CC:** no conocía Iconos, Perfiles ni Atajos de teclado. Añadidos.
- **init y una configuración cortada:** si un corte dejó `/etc/pyos.conf` a medias justo en el
  primer arranque de la 5.0.0, init escribía `sys.idioma` encima antes de que confd terminara la
  escritura pendiente (se perdía lo que faltaba). Ahora espera a confd en ese caso.
- Pruebas que miraban textos en castellano en discos nuevos (que ahora salen en inglés) fijan
  `sys.idioma = es-ES`.

## 4. Lo que no está o no se ha comprobado

- **Traducciones:** euskera y gallego sin revisión nativa. ~95 textos de seguridad de la 3.x solo
  en castellano e inglés. La cadena de reserva de cada idioma no pasa por el inglés: un texto sin
  traducir se ve en castellano (cambiarlo a inglés es una decisión del propietario).
- **Super y combinaciones** solo con teclado PS/2 (o emulación PS/2 del firmware).
- **Zoom 1.5** no se aplica en la máquina emulada a 1024×768 (igual que en 4.0.0).
- **CITATION.cff y READMEs** siguen diciendo 4.0.0: se cambian al publicar.
- Colores ANSI en la Terminal de LOOK: no se han hecho.
