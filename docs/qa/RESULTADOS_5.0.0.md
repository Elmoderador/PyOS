# PyOS 5.0.0 — resultados de validación

Lo que está aquí se ha ejecutado de verdad. Lo que no, está marcado como **pendiente**.

## 1. Código final (candidata rc2, con BUS RUNNER)

| Prueba | Resultado | Fecha |
|---|---|---|
| Batería completa (`pytest tests`, con `PYOS_SRC_310` y `PYOS_SRC_400`) | **0 fallos**: 1072 pruebas en dos tandas (el entorno se reinició a mitad); las omitidas son las que necesitan la historia git de la 2.0.1 | 20 dic 2026 |
| Actualización emulada 4.0.0 → 5.0.0 con el código de la etiqueta `v4.0.0` (`tests/test_migracion_500.py`) | Se confirma, conserva los datos y el castellano; con `ucd` roto vuelve sola a la 4.0.0 | 20 dic 2026 |
| Catálogos (`python3 -m pyos.tools.i18n comprobar`) | 0 problemas | 20 dic 2026 |

## 2. Arranque en QEMU + OVMF (imagen de desarrollo del código final)

`scripts/validate_boot_qemu.py`, QEMU 8.2.2 sin KVM (TCG), OVMF 4M, 4096 MB, 2 CPU, std-VGA, IDE,
e1000, PS/2.

| Dato | Valor |
|---|---|
| Imagen (SHA-256) | `d66169a39b5053b8…` (`pyos-uefi.img`, claves de desarrollo) |
| Criterios | **6/6** (firmware, cargador, kernel, LOOK, teclado en LOOK, sin bloqueos) |
| Fases (s, emulación TCG) | selector 39,0 · kernel 52,9 · primera cuenta 89,6 · LOOK 125,8 · teclado 157,3 |
| `look: desktop ready` | 2248 ms (carga y compilación 1605 ms, primer dibujo 643 ms) |
| Idioma | Disco nuevo en inglés; prueba aparte (19 dic): elegir Deutsch con F4 en la primera cuenta → tras reiniciar, selector y login en alemán |

## 3. Rendimiento (máquina emulada, frente a la 4.0.0 publicada)

| Medida | 4.0.0 | 5.0.0 |
|---|---|---|
| Instrucciones de la PVM hasta el escritorio | 70 334 | 74 547 (+6 %) |
| Memoria de LOOK al arrancar | 340 KiB | 344 KiB |
| Memoria medida de LOOK en el fuzz corto | 6,2 MB | 4,9 MB |
| BUS RUNNER jugando | — | ~36 000 instrucciones/s (Serpiente: ~31 600) |

## 4. Pendiente (lo hace el propietario con la build firmada)

- **VirtualBox** con las imágenes firmadas de la Release: `tests/qa/vbox_validate.ps1` y la
  revisión a mano. **Pendiente.**
- **Actualización real** desde la 4.0.0 publicada con el `.ucb` firmado, vuelta atrás y otra vez
  adelante. **Pendiente.**
- **Hardware físico:** no probado.
