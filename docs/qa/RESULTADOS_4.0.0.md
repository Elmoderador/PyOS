# PyOS 4.0.0 — registro de resultados de la candidata

Cada fila dice dónde se probó de verdad. Lo que no se ha ejecutado está marcado como
**pendiente** y no cuenta como superado.

| Ámbito | Estado |
|---|---|
| Implementado | Fases 0–11 (`docs/INFORME_FINAL_4.0.0.md`) |
| Probado en emulación (máquina emulada, CPython 3.13 del anfitrión) | Suite completa: ver «Suite» |
| Probado en QEMU + OVMF (UEFI, Python.efi = CPython 3.6.8, sin aceleración) | **Sí**, imagen de desarrollo: ver «QEMU» |
| Probado en VirtualBox | **Pendiente** (este entorno no puede ejecutar VirtualBox) |
| Build firmada con las claves del propietario | **Pendiente** (`docs/PUBLICAR_4.0.0.md`) |
| Probado en hardware físico | **Pendiente** (`docs/qa/HARDWARE_4.0.0.md`) |

## Suite

Ver `docs/qa/VALIDACION_FINAL_4.0.0.md`.

## QEMU + OVMF — pantalla de pánico gráfica de KCFS (8 dic, tarde)

Cambio tras la revisión del propietario: el pánico se veía solo como texto. Ahora KCFS dibuja
encima una pantalla de PyOS (`docs/KCFS.md`, «Pantalla de pánico»). Imagen de **desarrollo**
nueva del código con ese cambio; no sustituye la prueba con la imagen firmada.

| Dato | Valor |
|---|---|
| Imagen | `pyos-uefi.img` de desarrollo, SHA-256 `eba416fe80c0d1309b21137399b7aaabc18bc0dc4dc1123d1ca98a4ce6cf6dd6` |
| Hipervisor | QEMU 8.2.2, TCG, **sin KVM**; OVMF `OVMF_CODE_4M.fd` (`ad23261d…eccb083`) |
| Validación de arranque (6 criterios) | **SUPERADA**. Fases: disco 3,5 · selector 45,7 · cargador 59,0 · kernel 60,2 · primera cuenta 100,1 · LOOK 152,8 · teclado 184,5 s |
| Pánico forzado (copia dañada con `forzar_kcfs.py danar`, PyOS Term) | pánico `almacenamiento` (`EIO: verity…`); la pantalla gráfica sale a 1280×800, con «Se ha guardado un informe»; la línea de la etapa 1 («Pulsa una tecla para reiniciar») cae en las filas libres, sin desplazar el dibujo |
| Arranque siguiente (copia reparada con `forzar_kcfs.py reparar`) | «kcfs: el arranque anterior terminó con un pánico (almacenamiento, KError) … · cat /proc/kcfs» |

## QEMU + OVMF — imagen de desarrollo del código final (8 dic)

Tras corregir la pantalla de contraseña (`docs/qa/AUDITORIA_4.0.0.md` §7 ter). Es una imagen de
**desarrollo**, igual que la de abajo: no sustituye la prueba con la imagen firmada.

| Dato | Valor |
|---|---|
| Fecha | 2026-12-08 |
| Imagen | `pyos-uefi.img` de desarrollo, SHA-256 `0285dded0332b663b4f02edcf227018cef42464882273506cc63bdb00f3798f7` |
| Hipervisor | QEMU 8.2.2, TCG, **sin KVM**; OVMF `OVMF_CODE_4M.fd` (`ad23261d…eccb083`) |
| VM | 2 CPU, 4096 MB, std-VGA, IDE, e1000, PS/2, virtio-rng |
| Resultado | **SUPERADA: los seis criterios** |
| Fases (s desde el encendido) | disco 4,8 · selector 46,2 · cargador 62,4 · kernel 63,6 · primera cuenta 104,5 · LOOK 181,7 · teclado 211,9 |
| LOOK según LOOK | escritorio listo en 4736 ms (el anfitrión ejecutaba a la vez 20 repeticiones de una prueba) |

## QEMU + OVMF — imagen de desarrollo

**Importante:** es una imagen de **desarrollo** (claves de desarrollo de `mkimage`, no las tuyas)
construida con `mkuefi.build_disk` desde el código de esta candidata. La compuerta de
`docs/VALIDACION_ARRANQUE.md` exige repetirla con la imagen firmada (mismo SHA-256); este
resultado no la sustituye.

| Dato | Valor |
|---|---|
| Fecha | 2026-12-05 |
| Imagen | `pyos-uefi.img` de desarrollo, SHA-256 `cb37f426d47bf9858cbc4c070e948b729ccdaba70f64fb5af4330870d44096af` |
| Python.efi | CPython 3.6.8 de edk2-libc `b772bf0a…` sobre edk2 `edk2-stable202505`, compilado aquí de las fuentes oficiales (`mkuefi.build_python_efi`) |
| Hipervisor | QEMU 8.2.2 (Ubuntu 24.04), TCG, **sin KVM** |
| Firmware | OVMF de Ubuntu (`OVMF_CODE_4M.fd`, SHA-256 `ad23261d…eccb083`) |
| VM | 2 CPU, 4096 MB, std-VGA, IDE, e1000, PS/2, virtio-rng |
| Resultado | **SUPERADA: los seis criterios** |
| Fases (s de reloj real desde el encendido) | disco 3,0 · selector 41,0 · cargador 53,5 · kernel 54,5 · primera cuenta 91,9 · LOOK 137,7 · teclado 169,4 |
| LOOK según LOOK | escritorio listo en 2848 ms |
| Evidencias | `registro.json`, `serie.log` y capturas (selector, primera cuenta, escritorio, menú F1) en la entrega, `validacion/qemu/` |

El anfitrión estaba ejecutando a la vez la suite completa (2 núcleos): los tiempos son
peores que en una máquina libre, no mejores.

### Control Center en QEMU (objetivo ≤ 3 s sin aceleración)

Apertura en frío con Alt+C justo después de llegar al escritorio, medida por el propio CC
(«look: Control Center abierto en N ms»), 3 arranques independientes:

| Arranque | 1 | 2 | 3 |
|---|---|---|---|
| CC abierto en | 1105 ms | 934 ms | 752 ms |

**Cumple** (≤ 3000 ms) en las tres, con el anfitrión cargado.

### Impacto de netd en el arranque (QEMU, 3 arranques de cada versión)

Misma máquina, mismo Python.efi; 3.1.0 construida desde el código publicado. Reloj del
invitado (marcas de la consola serie), de «init lanzado» a «pantalla de inicio de sesión»:

| Versión | Arranque 1 | 2 | 3 | Mediana |
|---|---|---|---|---|
| 3.1.0 | 3,65 s | 3,48 s | 4,04 s | 3,65 s |
| 4.0.0 | 4,31 s | 4,71 s | 4,65 s | 4,65 s |

Unos **+1,0 s** (≈ +27 %) en TCG. Causa, comprobada en el código y en el registro: `svcd`
arranca los servicios obligatorios **en serie** y espera a que cada uno registre su canal
(`wait_ready`); `netd` va el segundo y registra el canal `net` después de cargar el
cortafuegos (marca `seg: … cortafuegos: 0 reglas` a +2,0–2,4 s de init), así que su arranque
se suma al de todos los que vienen detrás. LOOK en sí no es más lento («escritorio listo»
1785–2668 ms en la 4.0; la 3.1.0 no da esa cifra en su registro salvo en un arranque: 2159
ms). No es un fallo; reducirlo (registrar el canal antes o no esperar a netd) cambiaría el
comportamiento de arranque y no se ha tocado en la candidata.

## QEMU + OVMF con la página 0 protegida

Firmware más estricto (detección de punteros nulos de edk2), compilado aquí desde el mismo
`edk2-stable202505` con `PcdNullPointerDetectionPropertyMask=0x01`
(`OVMF_CODE.fd` SHA-256 `1acea4f5340fb01d…`). No sustituye a ningún hipervisor.

| Dato | Valor |
|---|---|
| Imagen | la misma de desarrollo (`cb37f426…`) |
| Resultado | **SUPERADA: los seis criterios** |
| Fases (s) | disco 2,0 · selector 40,3 · cargador 51,6 · kernel 52,4 · primera cuenta 88,3 · LOOK 122,1 · teclado 153,5 |
| LOOK según LOOK | escritorio listo en 2146 ms |
| Evidencias | `validacion/qemu-estricto/` en la entrega |

## VirtualBox

**Pendiente.** Este entorno no tiene VT-x/AMD-V ni puede cargar `vboxdrv`. Procedimiento:
`tests/qa/vbox_validate.ps1` con el `.vdi` de la build firmada (UEFI, 2 CPU, 4096 MB,
VBoxSVGA, PS/2). Una imagen sin cuentas pide crear la de administrador antes del escritorio:
créala a mano (o con la misma secuencia de teclas que usa `scripts/validate_boot_qemu.py`).

| Dato | Valor |
|---|---|
| Fecha | |
| Imagen y SHA-256 | |
| Versión de VirtualBox | |
| Criterios 1–6 | |
| CC abierto en | |
| Observaciones | |

## Hardware físico

**Pendiente.** Lista y procedimiento: `docs/qa/HARDWARE_4.0.0.md`, sección D.

| Dato | Valor |
|---|---|
| Fecha | |
| PC (marca, modelo, CPU, RAM, firmware) | |
| Imagen y SHA-256 | |
| A1–A10 | |
| B (actualización desde la 3.1.0) | |
| C (recuperación) | |
| Observaciones | |
