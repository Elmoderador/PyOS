# PyOS 2.0.0 — Registro de desarrollo

Rama local `v2-kernel`, sin commits ni operaciones remotas. Decisiones: `docs/DECISIONS.md`.
Plan aprobado: `ROADMAP_V2.md`, `ARCHITECTURE_V2.md`, `SPEC_UC.md` (fuera del árbol).
Procedimientos: `docs/INSTALAR_ACTUALIZAR_RECUPERAR.md`. Seguridad: `docs/security/v2.0.0/`.

## Componentes

Todos los componentes aprobados (D6: los 15, con la fase 5 completa) están implementados.

| Componente | Estado | Pruebas |
|---|---|---|
| 1a Refactorización del kernel | Hecho | `test_kernel_arch` |
| 1b Contrato HAL v1 | Hecho | `test_hal_contract` |
| 1c Registro de syscalls (80–112) | Hecho | `test_kernel_arch`, `test_pvm`, `sysfuzz` |
| 1d Capacidades (D2) | Hecho | `test_caps`, `test_uc_sys` (T-UC-8) |
| 1e Entropía | Hecho | `test_entropy` |
| 1f Arranque v2 A/B (D4, D13, D14, D17) | Hecho | `test_uc` (T-UC-4, 5, 22, 23, 24, 34, 35), `test_selector` |
| 1g Ed25519 / SHA-256 | Hecho | `test_crypto` |
| 2a Manifiesto, firma, claves, canales, anti-retroceso | Hecho | `test_manifest`, `test_uc` (T-UC-2, 9, 17, 25, 26) |
| 2b `kernel.update` (101–109) | Hecho | `test_uc` (T-UC-19, 20, 21) |
| 2c Volumen de sistema verity | Hecho | `test_uc` (T-UC-22), `test_g2_g3` |
| 2d pkg2 con PYOSPKG 2 firmado | Hecho | `test_pkg2`, `test_pkgsig` |
| 2e svc2, canales, eventd | Hecho; servicios no listos no cuentan como sanos | `test_svc2`, `test_ipc`, `test_uc_sys` (T-UC-7) |
| 2f ucd, uc, uc-lite | Hecho (sin red y en línea) | `test_uc_sys`, `test_uc_online` |
| 2g Actualización del bootloader | Hecho | `test_uc` (T-UC-23) |
| 2h Datos en la vuelta atrás (D16) | Hecho | `test_uc_sys` (T-UC-27) |
| 2i Herramienta de publicación | Hecho; publica también los registros de claves | `test_uc` |
| F3 UC en línea (D3) | Hecho: TLS 1.3, X.509, HTTPS, JSON, cliente de Releases, caché reanudable, política | `test_tls`, `test_uc_online` (T-UC-10, 12, 31, 33), `test_json_fuzz` |
| F4 Robustez | Hecho: T-UC-7, T-UC-11 en QEMU, T-UC-13, T-UC-32, `migrate` (D5), informe, docs, CI desactivada, guion de VirtualBox/Hyper-V | `test_uc_sys`, `tests/uefi_update.py`, `test_migrate`, `test_preempt_syscalls` |
| F5 G1–G9 | Hecho (specs en `docs/spec/FASE5.md`) | `test_term2`, `test_g2_g3`, `test_g6`, `test_desktop2`, `test_look`, `test_sdk` |

## Cambios de comportamiento respecto a 1.0.2 (intencionados)

Ver CHANGELOG.md, «⚠ Cambios incompatibles».

## Ajustes técnicos sobre la propuesta (reversibles)

- Manifiestos instalados en la cabecera de su conjunto (no en LBA 1..62): dos de 16 KiB no caben.
- Ranuras de sistema de 16 MiB (no 48): el sistema ocupa ~2,4 MiB.
- Revocar una clave impide instalar con ella, pero el bootloader sigue arrancando lo ya
  instalado con ella.
- Pánico en un arranque de prueba: reinicio automático.
- Decisiones T1–T7 de `DECISIONS.md` (medida de T-UC-13, vía en línea en `uc-lite`, etc.).

## Pruebas registradas

| Fecha | Qué | Resultado |
|---|---|---|
| 2026-11-23 | `test_tls` (7) en 3.13 y 3.6 | Pasan. Encontró 1 fallo (MAC al final tratado como cierre) |
| 2026-11-23 | `test_uc_online` (5) en 3.13 y 3.6 | Pasan |
| 2026-11-23 | `test_json_fuzz` (4) en 3.13 y 3.6 | Pasan. Encontró 2 fallos (escape `\u`, gramática de números) |
| 2026-11-23 | Fuzzer X.509 (1 500 certificados) y de handshake (40) | Pasan. Encontró 1 fallo (fechas no ASCII) |
| 2026-11-23 | `test_migrate` (4) en 3.13 y 3.6, con un disco hecho por PyOS 1.0.1 | Pasan; el disco 1.x no cambia (SHA-256) |
| 2026-11-23 | T-UC-7, T-UC-32 (`test_uc_sys`) | Pasan. T-UC-7 encontró el fallo de salud de svcd |
| 2026-11-23 | T-UC-13 en CPython 3.6 nativo, 3 ejecuciones | 62–122 ms (límite 200 ms) |
| 2026-11-23 | T-UC-11 en QEMU + OVMF (`tests/uefi_update.py`) | Pasa. La medida informativa destapó la regresión de expropiación: hueco de 3,3 s → 0,28 s tras el arreglo (la syscall más lenta) |
| 2026-11-23 | `test_preempt_syscalls` | Pasa; falla sin el arreglo (5,7 s) |
| 2026-11-24 | 2.1 `pvmcode`: LOOK en QEMU + OVMF (QA), 2.0.0 frente a 2.1 | 8565 ms → 1475 ms; escritorio a los 13,5 s → 4,7 s de kernel. En la integración: 1333 ms (OVMF) y 1437 ms (OVMF estricto) |
| 2026-11-24 | `test_pvmcache` (24): pvmcode del host = compilar en 3.6, campo a campo (110 ficheros + corpus) | Pasan. Encontró que 3.6 y 3.8+ numeraban distinto docstrings, tuplas, genexp y decoradores |
| 2026-11-24 | Integración `build/integrate-2.1.0-cache-2` | 3.13: 578; 3.6: 577 + 1 omitida (la cruzada, que corre desde 3.13); sysfuzz, humo UEFI, actualización, OVMF normal y estricto: OK |
| 2026-11-23 | Primera integración tras el arreglo de expropiación | 11 fallos en 3.13 y en 3.6: 9 por el eco duplicado del shell (fallo destapado por el arreglo, corregido), la tabla de syscalls del SDK sin la 112 (corregida) y 2 de tiempo real bajo carga. Además, 3 QEMU huérfanos de ejecuciones fallidas de `uefi_update.py` comían CPU y falsearon los tiempos UEFI de esa ronda (LOOK 24 s); los guiones ahora matan siempre QEMU |
| 2026-11-23 | A/B del arreglo en UEFI, mismo árbol, máquina sin otra carga | LOOK listo 8,65 s (con) / 9,06 s (sin); humo 282 s / 288 s |
| 2026-11-23 | Bucle de 300 000 `getpid()` nativo, 2 ejecuciones por variante | sin arreglo 4,3–4,8 s (hueco 4,3–4,8 s); sondeo tras cada syscall +15 %; presupuesto + disco +5 %, hueco ~11 ms |
| 2026-11-23 | Integración completa final (`scripts/integrate.sh`) | Ver «Integración final» |
| 2026-11-23 | `sysinfo()["abi"]` devolvía 1 con syscalls de ABI 2 (lo vio `diag` en el disco del paquete de QA). Arreglado tras la integración final: una constante, sin más consumidores que `diag`; `test_ipc`, `test_g2_g3`, `test_sdk`, `test_kernel_arch`, `test_pvm` en 3.13 y 3.6 | 61 + 61 pasan. No se repite la integración completa: el cambio no lo justifica |
| 2026-11-23 | Comprobación de cobertura T-UC-1…35 contra `SPEC_UC.md`: faltaban T-UC-3 (`.sig`, `UCKEYREC`, `.ucb`), 29 y 30. Escritas después de la integración final (solo pruebas, sin cambios de código); `test_uc` + `test_uc_sys` en 3.13 y 3.6 | 33 + 33 pasan. T-UC-14 queda parcial (ver informe final §4) |

## Integración final

`scripts/integrate.sh`, 2026-11-23 09:47–10:40, sin otra carga en la máquina (2 núcleos).
Salidas completas en el paquete de QA (`integracion/`).

| Prueba | Resultado |
|---|---|
| Batería en CPython 3.6 (el intérprete de UEFI) | **505 de 505** |
| Batería en CPython 3.13 | **504 de 505**. Falla `test_games::test_snake_choca_y_guarda_record`: da 4 s de tiempo real a la serpiente para chocar sola y, con las dos baterías ocupando los dos núcleos, no llegó. Pasa 8 de 8 veces al repetirla (5 de ellas con QEMU cargando la máquina). Se deja documentada como sensible a la carga, sin relajarla |
| Fuzzer de syscalls (`sysfuzz`, 106 syscalls × 160 llamadas hostiles) | Sin pánicos ni procesos colgados |
| Disco UEFI + prueba de humo en QEMU + OVMF (CPython 3.6.8) | OK en 289 s; LOOK listo en 9,0 s |
| T-UC-11 en QEMU + OVMF (`uefi_update.py`) | Las 9 comprobaciones OK: importar, arranque de prueba, confirmación, `novedad`, historial, `uc volver`, vuelta a 2.0.0. Hueco máximo durante la actualización 285 ms en emulación TCG (= la syscall más lenta, una lectura de 64 KiB de la FAT: 278 ms; 117 ms en reposo) |


## Incidencia del QA: pantalla negra en VirtualBox (2026-11-23)

| Hora | Qué | Resultado |
|---|---|---|
| 10:50 | QEMU, 4096 MB y 2 CPU, capturas de PANTALLA en cada fase (antes solo se leía el puerto serie) | Shell, «Buscando PyOS», selector y LOOK visibles. No reproduce |
| 10:58 | Igual sin puerto serie (como una VM de VirtualBox) | No reproduce |
| 11:00 | Igual con VMware SVGA II (≈ VMSVGA), SATA AHCI, 82540EM, sin puerto serie | No reproduce |
| 11:01 | VirtualBox 7.0.16 instalado en el entorno de desarrollo | No puede arrancar VMs: `Kernel driver not installed` (-1908); sin VT-x/AMD-V y sin módulo para el kernel 6.18 de Firecracker. **Bloqueo real** |
| 11:04 | OVMF compilado con la página 0 protegida; disco entregado | Cuelgue al iniciar LOOK: `#PF`, `CR2 = 0` en `Python.dll` (copia rápida sobre la página 0) |
| 11:15–11:30 | Parche de `Python.efi` (`edk2.writemem`) + HAL sin página 0; disco nuevo | OVMF normal: SUPERADA. OVMF estricto: SUPERADA. Disco entregado en OVMF estricto: NO SUPERADA |
| 11:38–12:30 | Integración completa (`scripts/integrate.sh`, ahora con las dos validaciones hasta LOOK) | 514/514 en 3.13 y 3.6; sysfuzz limpio; humo UEFI OK; validaciones OK; actualización UEFI OK |
| 12:35–12:50 | Paquete nuevo; validación de SU `pyos-uefi.img` en OVMF normal y estricto; ciclo de actualización sobre ese disco | Superadas; actualización OK. VirtualBox, Hyper-V y VMware: SIN VALIDAR → paquete NO PREPARADO para el QA final |

## Idiomas y accesibilidad (2026-11-23)

Petición del propietario: aviso de actualización «más visual y accesible para todos» y los
idiomas nuevos dentro de la 2.0.0.

| Qué | Estado |
|---|---|
| 9 idiomas, 14 variantes (`es-ES` original; `es-419`, `en`, `en-GB`, `pt`, `pt-BR`, `ca`, `ca-valencia`, `ca-AD`, `eu`, `gl`, `de`, `fr`, `it`) | Hecho. Base: 562/595 textos de sistema y 463/466 de LOOK por idioma (lo que falta son textos sin palabras: nombres de juegos, cabeceras técnicas, formatos). Variantes: solo diferencias. `ca-AD` = catalán estándar (catálogo vacío a propósito) |
| Lectura fácil (`facil`) | 23 mensajes clave (actualización, errores, preguntas) en los 9 idiomas |
| Accesibilidad en LOOK (5 grupos, 17 opciones), zoom 150/200 % con Terminus, teclas fijas y teclado lento (syscall 113) | Hecho |
| Aviso de actualización con botones (Instalar / Más tarde / Qué trae) | Hecho; capturas en alemán y euskera revisadas |
| Revisión por hablantes nativos | **Pendiente** (traducciones hechas por Claude) |

Arreglos encontrados por el camino: la comprobación de marcadores ignoraba el **orden** de los
`%s` (ahora lo exige: con `%` posicional, cambiar el orden intercambia valores); la extracción de
textos daba catálogos vacíos con CPython 3.6 (usaba `ast.Constant`; ahora convierte `Str`/`Num`);
`staticmethod` no existe en la PVM (lo usé en LOOK y no arrancaba: corregido, función normal).

**Entorno:** en este entorno `import ctypes` de `/opt/py36` da un fallo de segmento (antes de
ejecutar nada de PyOS; también desde `/tmp` y con `python3.6 -c "import ctypes"`). La batería en
3.6 se ejecuta con `PY36PATH=/home/claude/py36shim`, un paquete `ctypes` que solo lanza
`ImportError` (uuid y la librería `py` de pytest lo importan de forma opcional). PyOS no usa
ctypes y el CPython 3.6 de edk2-libc tampoco lo tiene.

Integración del árbol final (`OUT=build/integrate-i18n-2`): **543/543 en 3.13 y 543/543 en 3.6**,
sysfuzz limpio, humo UEFI OK, validación hasta LOOK en OVMF normal y estricto OK, actualización
UEFI (T-UC-11/13) OK. Paquete nuevo en `build/qa-2.0.0-i18n` (el de `build/qa-2.0.0` no se ha
tocado): `pyos-uefi.img` SUPERADA en QEMU+OVMF y OVMF estricto; VirtualBox, Hyper-V y VMware **sin
validar** → NO PREPARADO para el QA final. Capturas en UEFI real (alemán con zoom 150 % y aviso;
euskera con alto contraste) en `capturas-idiomas/`.

Coste medido: el volumen de sistema pasa de 2,46 MB a 3,53 MB (catálogos: 0,52 MB más bloques y
árbol de verity) y descargar la actualización en la máquina emulada tarda ~30 s en vez de ~22 s.
T-UC-31 esperaba 90 s con la política lanzada a los 60 s; ahora espera 120 s (comentado en la
prueba). Reducirlo (claves compartidas entre catálogos, ~−45 %) queda como mejora posible.

## Bloqueos reales

- **VirtualBox no se puede ejecutar en el entorno de desarrollo** (ni VMware ni Hyper-V, que
  además no son Linux). La validación de esas imágenes solo puede hacerse en el equipo del
  propietario, con `tests/qa/vbox_validate.ps1`.


Ninguno. Pendiente de autorización (no bloquea): E2, D10, claves reales, publicación.

## Problemas conocidos

- Prueba contra `api.github.com` real: no se puede hacer aquí (proxy con TLS interceptado).
- VirtualBox y Hyper-V: sin probar aquí (no hay Windows); guion en `tests/qa/vm_matrix.ps1`.
  Hyper-V de generación 2 no tiene e1000: PyOS arranca sin red.
- `eventd` lee los permisos del emisor al aceptar la conexión (carrera documentada; los
  emisores de vida corta usan `ev_publish_wait`).
- El arreglo de expropiación cuesta ~5 % en un bucle que solo hace `getpid()` (nativo).
