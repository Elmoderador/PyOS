# PyOS 2.0.0 — Informe técnico final de desarrollo

Fecha: 2026-11-23 (revisado tras la incidencia de VirtualBox). Estado: **NO preparada para el QA
final** — falta la validación de arranque en VirtualBox, VMware y Hyper-V (§0). Nada publicado: sin commits,
push, etiquetas ni Releases; la línea 1.x no se ha tocado. Ninguna clave real se ha generado ni
usado (todas las pruebas usan claves desechables en memoria).

## 0. Incidencia del QA: pantalla negra en VirtualBox (2026-11-23)

El propietario arrancó `pyos-uefi.vdi` del primer paquete en VirtualBox (EFI, 2 CPU, 4096 MB,
configuración gráfica documentada) y la máquina se quedó en negro. El paquete se había entregado
probado solo en QEMU + OVMF: **eso fue un error de proceso**, y el paquete no debía haberse
presentado como preparado para el QA.

**1. Causa raíz: no determinada con evidencia de VirtualBox.** El entorno de desarrollo no puede
ejecutar VirtualBox 7.0.16 (instalado para intentarlo): `VBoxHeadless` falla con
`Error -1908 in suplibOsInit: Kernel driver not installed`, porque la CPU virtual no tiene
VT-x/AMD-V y el kernel (6.18, Firecracker) no admite el módulo `vboxdrv`. Lo que sí se ha
establecido:

- En QEMU + OVMF, con la configuración de VirtualBox que QEMU puede imitar (4096 MB, 2 CPU, sin
  puerto serie, gráfica VMware SVGA II como VMSVGA, disco en SATA AHCI, e1000 82540EM), la
  pantalla muestra todas las fases y LOOK se dibuja. El fallo no es del hardware emulado.
- La diferencia que queda es **el firmware EFI de VirtualBox**. Revisando qué depende del
  firmware en el camino de arranque, apareció un **defecto real de PyOS**: la copia rápida de
  LOOK leía y escribía **la página física 0** (truco sobre un fallo de `edk2.writemem`) y
  suponía los objetos de Python por debajo de 4 GiB. En un OVMF compilado con la protección de
  la página 0 de edk2, **el disco entregado se cuelga al iniciar LOOK** (`#PF`, `CR2 = 0`, en
  `Python.dll`), reproducido y registrado.
- **No se puede afirmar que sea la causa en VirtualBox**: no se sabe si su firmware protege la
  página 0, y el síntoma no es idéntico (en la reproducción queda el texto del arranque; en
  VirtualBox se vio todo negro, lo que podría indicar un fallo anterior).

**2. Ficheros modificados:** `pyos/hal/uefi_gfx.py`, `pyos/uefi/patches/0001-edk2module-tamanos-ssize.patch`
(nuevo), `pyos/tools/mkuefi.py`, `pyos/kernel/drivers/gfx.py`, `pyos/packages/look/lib/look/core.py`
y `PKGINFO` (versión), `scripts/qa_package.py`, `scripts/integrate.sh`; nuevos
`scripts/validate_boot_qemu.py`, `scripts/build_ovmf_estricto.sh`, `tests/qa/vbox_validate.ps1`,
`tests/test_uefi_gfx.py`, `docs/VALIDACION_ARRANQUE.md`; documentación (`VM.md`, CHANGELOG,
DECISIONS T9–T10, este informe, V2_STATUS).

**3. Corrección:** el `Python.efi` de PyOS lleva un parche que arregla `edk2.writemem` (y los
demás tamaños `s#`/`u#`/`y#` del módulo `edk2`) y lo anuncia con `edk2.PYOS_PATCH_LEVEL`. La HAL
copia ahora desde el búfer de Python, solo si el módulo está parcheado y una autoprueba en una
página propia lo confirma; si no, píxel a píxel. Nada toca ya la página 0. `mkuefi` aplica el
parche y recompila un `Python.efi` que no lo lleve.

**4. Pruebas de regresión:** `tests/test_uefi_gfx.py` (módulo `edk2` simulado con la página 0
protegida: la HAL no la toca, con o sin parche) y la validación hasta LOOK en el OVMF estricto
dentro de `scripts/integrate.sh` (el disco entregado: NO SUPERADA; el corregido: SUPERADA), y
`tests/test_qa_gate.py` (la compuerta del paquete no puede declarar «preparado» sin una validación
superada de cada imagen, con su mismo SHA-256).

**5–6. Hipervisores:** ver §0.1. **7. Limitaciones pendientes:** VirtualBox, VMware y Hyper-V sin
validar; la causa de la pantalla negra en VirtualBox sin confirmar. **8. ¿Preparado para el QA
final?** **No.** El paquete nuevo es un paquete **de validación**: lleva el kit de VirtualBox
para obtener la evidencia que falta; la compuerta de `qa_package.py` lo marca NO PREPARADO hasta
que cada imagen que incluye tenga su validación superada.

### 0.1 Validación de arranque por entorno

| Entorno | Versión | Configuración | Imagen (SHA-256) | Resultado | Hasta LOOK | Evidencia |
|---|---|---|---|---|---|---|
| QEMU + OVMF | QEMU emulator version 8.2.2 (Debian 1:8.2.2+ds-0ubuntu1.18) | 4096 MB, 2 CPU, std-VGA, IDE, e1000, PS/2; OVMF de Ubuntu (`ad23261d4311…`) | `pyos-uefi.img` `b8c20076e1548663…` | **SUPERADA** (6/6) | 66.4 s (TCG, sin KVM) | `validacion/qemu-ovmf/` |
| QEMU + OVMF, página 0 protegida (adicional) | igual | igual; OVMF propio con `PcdNullPointerDetectionPropertyMask=0x01` (`e1b3ace2aaa2…`) | misma | **SUPERADA** (6/6) | 66.6 s | `validacion/qemu-ovmf-estricto/` |
| Oracle VirtualBox | — | — | `pyos-uefi.vdi` `9e29d7b84c259748…` | **SIN VALIDAR**: no se puede ejecutar aquí (sin VT-x/AMD-V, `vboxdrv` no carga) | — | `incidencia-virtualbox/virtualbox-en-desarrollo.txt`; kit `vbox_validate.ps1` |
| Hyper-V | — | — | `pyos-uefi.vhdx` `080e608f33f2f397…` | **SIN VALIDAR**: no disponible | — | — |
| VMware | — | — | `pyos-uefi.vmdk` `d812b71b0a560208…` | **SIN VALIDAR**: no disponible | — | — |

Ningún resultado de QEMU se ha extrapolado a otro hipervisor. Integración completa tras la
corrección (`scripts/integrate.sh`): 514/514 en CPython 3.13 y 3.6, fuzzer de syscalls limpio,
humo UEFI correcto (LOOK listo en 8,3 s), validación hasta LOOK en OVMF normal y estricto
superada, actualización UEFI correcta.

## 1. Resumen

PyOS 2.0.0 está implementado con el alcance completo aprobado (D6): kernel, Update Center
(sin red y en línea por TLS 1.3, D3) y la fase 5 completa (G1–G9). Todas las pruebas de la
especificación de UC están automatizadas salvo T-UC-15 (VirtualBox, manual por definición, con
guion). La integración local (CPython 3.13 y 3.6, fuzzer de syscalls, disco UEFI en QEMU + OVMF
con prueba de humo y actualización completa) se resume en §4.

Durante esta última fase las pruebas encontraron **9 fallos reales**, todos corregidos y con
prueba de regresión; el más grave es una regresión de la rama 2.0 en el planificador (§3).

## 2. Qué se ha hecho en esta fase

| Bloque | Entregado |
|---|---|
| F3 · UC en línea | `/lib/json.py` (límites de tamaño, profundidad y número de valores), `/lib/https.py` (HTTP/1.1, redirecciones solo a https, `chunked`, `Range`), `/lib/ucnet.py` (cliente de Releases con filtro UC-1, verificación del manifiesto antes de descargar, caché reanudable con partes de 4 MiB, comprobación de espacio, límites de GitHub), `uc buscar / descargar / instalar`, política `uc.auto` / `uc.tipos` desde `ucd`, raíces TLS en el volumen de sistema, registros de claves publicados por `release.py` |
| F4 · Robustez | T-UC-7 (servicio colgado), T-UC-11 en QEMU + OVMF, T-UC-13 en 3.6 nativo, T-UC-32 (sin `ucd` y desde el selector), `migrate` (D5) con discos 1.x reales, informe de seguridad, procedimiento de instalación/actualización/recuperación, CI escrita y desactivada (D8), guion de VirtualBox/Hyper-V (E3), integración reproducible `scripts/integrate.sh`, paquete de QA `scripts/qa_package.py` |
| Diagnóstico | Con `kdiag=1`, `/proc/latency` informa de la syscall, la rodaja y la medida de memoria más lentas |
| Documentación | `CHANGELOG.md` 2.0.0, `SECURITY.md`, `docs/ARCHITECTURE.md` §0, `docs/LIMITATIONS.md`, `docs/LOOK.md`, `docs/DECISIONS.md` (T1–T7), `docs/V2_STATUS.md`, `docs/INSTALAR_ACTUALIZAR_RECUPERAR.md`, `docs/security/v2.0.0/` |

## 3. Fallos encontrados y corregidos en esta fase

| # | Fallo | Gravedad | Cómo apareció |
|---|---|---|---|
| 1 | **Planificador:** un proceso que encadenaba syscalls rápidas no se expropiaba nunca (sin IRQ de temporizador mientras durase). Regresión de la rama 2.0; 1.0.1 no la tiene (medido) | Alta (DoS local) | La medida informativa de `uefi_update.py` dio un hueco de 3,3 s sin ninguna syscall ni rodaja lenta; la instrumentación nueva lo acotó y un bucle de `getpid()` lo reprodujo en el anfitrión (4,3–4,8 s). Tras el arreglo: ~11 ms en el anfitrión |
| 2 | **Shell:** escribía el prompt antes de pasar el terminal a modo crudo; lo tecleado en ese instante salía dos veces (eco del modo canónico + editor de línea). El fallo 1 lo tapaba (no se atendía el teclado en ese hueco) | Baja (cosmético; rompía 9 pruebas al arreglar el 1) | Batería completa tras el arreglo 1; era también el «eco duplicado» visto en QEMU |
| 3 | `sysinfo()` decía ABI 1 teniendo syscalls de ABI 2 (un programa que comprobase `abi >= 2` no usaría las nuevas) | Baja | `diag` en el disco del paquete de QA |
| 4 | `svcd`: un servicio esencial colgado contaba como sano; `init` habría confirmado una actualización con `ucd` sin responder | Media | T-UC-7 |
| 5 | `tls.py`: MAC incorrecto en el último registro tratado como cierre limpio | Media | `test_tls` (registro manipulado) |
| 6 | `json.py`: excepción fuera de `JsonError` con un escape `\u` malformado | Baja | Fuzzer diferencial |
| 7 | `json.py`: aceptaba números no válidos | Baja | Fuzzer diferencial |
| 8 | `x509.py`: `UnicodeDecodeError` con fechas no ASCII | Baja | Fuzzer de certificados dentro de PyOS |
| 9 | `eventd`: avisos perdidos de emisores de vida corta (lee los permisos al aceptar) | Baja | T-UC-31 |

Además, cuatro pruebas antiguas esperaban comportamientos de la 1.x o de borradores de la 2.0
(`test_conf::test_uc_estado`, `test_pvm::test_numeros_de_syscall...`, `test_look` y
`uefi_smoke.py` con el píxel del botón PyOS, ahora con las marcas de escritorio dentro): se han
adaptado al diseño aprobado, no relajado.

## 4. Resultados de las pruebas

Integración local final (`scripts/integrate.sh`, sin otra carga en la máquina); salidas completas
en el paquete de QA (`integracion/`):

| Prueba | Resultado |
|---|---|
| Batería en CPython 3.6 (el intérprete de UEFI) | **514 de 514** |
| Batería en CPython 3.13 | **514 de 514** |
| Fuzzer de syscalls (`sysfuzz`, 106 syscalls × 160 llamadas hostiles) | Sin pánicos ni procesos colgados |
| Disco UEFI + prueba de humo en QEMU + OVMF (CPython 3.6.8) | OK en 280 s; LOOK listo en 8,3 s |
| Validación de arranque hasta LOOK (6 criterios), OVMF normal y OVMF con la página 0 protegida | Superadas las dos |
| T-UC-11 en QEMU + OVMF (`uefi_update.py`) | Las 9 comprobaciones OK; hueco máximo durante la actualización 287 ms en emulación TCG |

(Integración del 2026-11-23, 11:38–12:30, tras la corrección de la incidencia de VirtualBox. En
la anterior, 3.13 tuvo 504/505 por `test_snake` bajo carga; esta vez pasó.)

Cobertura de las pruebas de la especificación de UC (T-UC-1 a T-UC-35), comprobada prueba a
prueba contra `SPEC_UC.md`:

- **Automatizadas (33):** T-UC-1 (`test_crypto`, RFC 8032), 2, 4, 5, 8, 9, 17, 19–26, 28, 29,
  30, 34, 35 (`test_uc`), 3 (`test_manifest` + `test_uc`), 16 y 18 (`test_manifest`), 6, 7, 11,
  13, 24, 27, 28, 30, 32 (`test_uc_sys`), 10, 12, 23, 31, 33 (`test_uc_online`), 11 también en
  QEMU + OVMF (`uefi_update.py`). T-UC-3, 29 y 30 se escribieron en esta fase al comprobar la
  cobertura: no tenían prueba.
- **Manual (1):** T-UC-15 (VirtualBox), por definición; guion `tests/qa/vm_matrix.ps1`.
- **Parcial (1):** T-UC-14 («la batería de la 1.0.2 sigue pasando en el sistema actualizado»).
  Las pruebas de la 1.x forman parte de la batería de la 2.0 y pasan, pero varias se adaptaron a
  cambios de diseño aprobados (sistema de solo lectura, capacidades, arranque v2, `LOOK_API` 2);
  no se ha ejecutado la batería de la 1.0.2 tal cual contra un sistema actualizado.

## 5. Riesgos que quedan

| Riesgo | Probabilidad | Impacto | Mitigación / siguiente paso |
|---|---|---|---|
| La consulta a `api.github.com` real se comporta distinto del simulador (cabeceras, tamaños, redirecciones de `release-assets.githubusercontent.com`) | Media | `uc buscar` falla con un error claro; la vía sin red sigue | QA §7 paso 3 con red real; el cliente ya sigue redirecciones y `chunked` |
| VirtualBox / Hyper-V no probados aquí | Media | Problemas de arranque o de periféricos específicos | `tests/qa/vm_matrix.ps1`; QEMU + OVMF sí probado de extremo a extremo |
| Rendimiento en hipervisores lentos: en QEMU sin KVM, `update_begin` tarda 0,28 s y una lectura de 64 KiB de la FAT 0,25 s (3 ms nativo) | Baja | Pausas cortas durante la actualización | Son syscalls acotadas; con KVM/VirtualBox el coste es ~nativo |
| Coste del arreglo de expropiación (~5 % en el peor caso sintético, nativo) | Baja | Programas que hacen muchísimas syscalls algo más lentos | En UEFI, A/B con el mismo árbol: LOOK listo en 8,65 s con el arreglo y 9,06 s sin él; prueba de humo 282 s y 288 s (dentro del ruido) |
| Criptografía en Python puro sin tiempo constante | Baja | Solo afecta a la confidencialidad de la sesión TLS (datos públicos) | Documentado en el informe de seguridad |
| Ataque de congelación (servidor que oculta versiones nuevas) | Baja | Sin actualizaciones; nunca instala nada no firmado | Documentado; un rol de sello de tiempo (tipo TUF) sería trabajo de 2.x |

## 6. Decisiones pendientes del propietario

E2 (1.0.3 en la línea 1.x), D10 (zip de v1.0.1), claves reales y firma de la build de
publicación (E6), y cualquier publicación (push, etiqueta, Release, CI activa). Detalle en
`docs/DECISIONS.md`. El tráiler se prepara después del QA, sin publicar nada.

## 7. Paquete de QA

`build/qa-2.0.0/` (`python3 scripts/qa_package.py build`, y `estado` tras cada validación):
árbol fuente, disco UEFI en los cuatro formatos firmado con claves de prueba, actualización 2.0.1
de prueba (también en el disco, `/root/up.ucb`), `VALIDACION.md` y `validacion/` con las
evidencias de cada validación de arranque, el kit `vbox_validate.ps1`, `incidencia-virtualbox/`,
resultados de la integración, `SHA256SUMS` y `LEEME-QA.md`.

**Estado: NO PREPARADO PARA EL QA FINAL.** Solo `pyos-uefi.img` está validado (QEMU + OVMF). Para
completar: ejecutar `vbox_validate.ps1` con el `pyos-uefi.vdi` de este paquete y enviar el `.zip`
que genera; con su `registro.json` en `validacion/virtualbox/`, `qa_package.py estado` recalcula
la compuerta sin tocar las imágenes. VMware y Hyper-V, igual con su lista, o retirarlos de las
plataformas declaradas.

No hay bundle de git: todo el trabajo de la 2.0 está **sin confirmar** en la rama local
`v2-kernel` (su último commit es el de la 1.0.2, del 2026-11-22) y un bundle exigiría un commit,
que no está autorizado.
