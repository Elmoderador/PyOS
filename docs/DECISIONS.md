# PyOS 2.0.0 — Registro de decisiones

Resueltas el 2026-11-23 según la instrucción del propietario «Resolución de decisiones y autonomía
de desarrollo»: aplicar su intención ya expresada, aceptar la recomendación técnica cuando sea
compatible con ella, y elegir la alternativa más mantenible y segura cuando haya varias. Las que
exigen una autorización que el propietario no ha dado quedan **pendientes** al final.

Fuentes: `AUDIT_V2.md` §13, `ROADMAP_V2.md`, `SPEC_UC.md`, documento «Decisiones del propietario
(solicitud única)».

## Resueltas

| ID | Decisión | Elegida | Motivo |
|---|---|---|---|
| D6 | Alcance | **(a) los 15 componentes** (kernel, UC y fase 5 completa, G1–G9) | Instrucción expresa: versión completa, no variante B ni A |
| D3 | UC en línea / TLS | **(b) TLS 1.3 cliente en userland, primitivas en syscalls acotadas; dentro de 2.0.0** | La intención original es que UC actualice desde GitHub Releases, que exige HTTPS. La recomendación (c) contradecía esa intención. Se implementa después de F2 y F5; si no puede terminarse de forma responsable, se documenta motivo, impacto y alternativa y no se declara terminado |
| D9 | Prereleases | No: UC solo ve releases estables de tres números | Recomendación; sin conflicto |
| D11 | Política de interfaz | Interfaces versionadas (ABI de syscalls, `LOOK_API`, formatos `UC*`). Un cambio incompatible sube **U**; añadir sin romper sube **P**; una versión **S** solo puede añadir lo imprescindible para cerrar el fallo, documentado. UC usa `change` por componente | Recomendación; formaliza lo ya practicado en 1.0.2 |
| D5 | Migración desde 1.x | (a) disco nuevo + herramienta `migrate` que copia `/root` y `/etc` de un disco 1.x | No toca la línea 1.x |
| D10 | Zip de v1.0.1 | **Pendiente, no bloquea** (ver abajo) | Toca releases 1.x publicadas |
| E1 | Versión en desarrollo | `2.0.0-dev` hasta la publicación | Recomendación |
| D12 | Dónde vive el código | Rama local `v2-kernel`; se entrega como paquete local (árbol + bundle git) | Sin operaciones remotas (instrucción) |
| D8 | Integración continua | Workflow de GitHub Actions escrito y **desactivado**; la verificación se hace en local (`integrate.sh`) | Activarlo exige push, no autorizado |
| E3 | VirtualBox / Hyper-V | Matriz manual en el QA del propietario, con guion | Solo QEMU + OVMF es automatizable aquí |
| E4 | Informe de seguridad | `docs/security/v2.0.0/` | Recomendación |
| D1 | Modelo de firma | (b) raíz + claves delegadas | Recomendación; la más segura y mantenible |
| D1a | Clave raíz | Generada y custodiada **fuera de línea por el propietario**; solo firma registros de claves; su pública va en bootloader y kernel | Custodia reservada al propietario |
| D1b | Clave de releases | En el equipo de release del propietario; rotación por incidente o anual; canales `stable` | Ídem |
| D1c | Clave de recuperación | Existe, custodia aparte; solo puede sustituir la raíz | Ídem |
| D1d | Clave Sandbox | Aparte, solo canal `sandbox` | Ídem |
| D15 | Canales | (a) `stable`/`beta`/`sandbox` firmados en el manifiesto; el kernel comprueba el canal | Recomendación |
| E5 | Claves en tests | Claves Ed25519 desechables generadas en memoria por el propio test, nunca en disco ni en el árbol entregado | No son claves de publicación |
| E6 | Claves públicas reales | Las aporta el propietario en el QA. Una build de release sin ellas se niega a construirse (`mkuefi --release`) | Instrucción: sin claves reales sin su intervención |
| E7 | Herramienta de release (2i) | `pyos/tools/release.py`, Python 3 estándar, se ejecuta en el equipo del propietario | Recomendación |
| D2 | Permisos | (b) capacidades por proceso + (c) volumen de sistema de solo lectura | Recomendación |
| E8 | Capacidades | Nombres de `ARCHITECTURE_V2` §5.1: `update.stage`, `update.commit`, `system.write`, `disk.raw`, `net.admin`, `power`, `sys.nice`, `config`, `svc.admin`, `lx`, `ipc.register:*` / `ipc.register:<canal>`. init las tiene todas y es el único con `update.commit`; los servicios, las de usuario más las que les dé `/lib/pyos/services` (volumen de sistema); el shell y LOOK, las de usuario (sin `update.*`, `system.write`, `disk.raw`, `sys.nice`), como manda §5.1. `uc-lite` recibe `update.stage` por capacidad de fichero del sistema verificado | Se sigue la arquitectura aprobada en vez de «el shell, todas» de mi recomendación: es más segura y no quita nada al usuario (instala actualizaciones firmadas con `uc importar`) |
| E9 | Configuración | Escribir exige `config`; leer, libre salvo claves marcadas secretas | Recomendación |
| D4 | Arranque v2 | (b) A/B del kernel y del volumen de sistema, como conjunto | Recomendación |
| D13 | Etapa 1, `Python.efi`, Shell | (a) fuera de UC siempre; se corrigen reinstalando | Recomendación |
| D14 | Bootloader | (a) fuera del conjunto, transacción propia, `boot_abi` | Recomendación |
| D17 | Confirmación | (a) `init` tras ventana de estabilidad + watchdog del kernel | Recomendación |
| D16 | Datos en la vuelta atrás | (a) solo cambios compatibles + (b) instantánea de `/etc` | Recomendación |
| D7a | Paquetes grandes | Importación en flujo + partes de ≤ 4 MiB (ya implementado en `/lib/ucb.py`) | Técnica subordinada |
| D7b | PyFS | (b) mantener PyFS v1 en 2.0.0 | Ningún componente necesita ficheros > límite actual; UC usa D7a. PyFS v2 puede llegar en 2.x |
| E10 | Particiones | Dentro de `disk.img`: 4 MiB de arranque, sistema A y B de 16 MiB cada uno, datos 48 MiB en la imagen UEFI (≥ 4 MiB en imágenes de prueba). ESP de 160 MiB como en 1.x | Medido: el sistema ocupa ~2,1 MiB; 16 MiB deja 7× de margen. Ajuste técnico reversible |
| E11 | Valores de UC | 64 KiB, 3 intentos, 60 s / 10 min, 10 min, 16 KiB / 512 B / 32, 4 MiB, 6 h, LBA 1–62 | Técnica subordinada |
| F1–F7 | Cambios ya hechos | Aprobados: EINTR, tope 256 KiB (≤ 512 KiB exigido) y 16 KiB por sentencia, política de GC, syscalls 80–98 como ABI 2.0, servicios base, límites de red/TTY/Linux, compilación incremental | Instrucción: no optimizar más el compilador sin necesidad demostrable |
| G1–G9 | Specs de la fase 5 | Se escriben en `docs/spec/` partiendo de los criterios de `ROADMAP_V2.md` §2 F5 | Instrucción: preparar las specs que falten |

## Decisiones técnicas tomadas durante la implementación (reversibles)

| ID | Decisión | Motivo |
|---|---|---|
| T1 | T-UC-13 (rodaja ≤ 0,2 s durante la actualización) se mide en **CPython 3.6 nativo** (`test_t_uc_13_*` en la batería de 3.6). En QEMU sin KVM (emulación TCG, 5–10× más lento) se registra como dato informativo frente al reposo | La especificación fija el umbral para CPython 3.6; el entorno de desarrollo no tiene KVM |
| T2 | La vía en línea la ejecuta `uc-lite` (que tiene `update.stage` por capacidad de fichero); `ucd` solo lanza `uc-lite auto` cada 10 min y sigue respondiendo | Un único camino de código para manual y automático; `ucd` no se bloquea durante una descarga |
| T3 | Los registros de claves de una Release se aplican al consultar (`uc buscar`) | Hacen falta para verificar el manifiesto antes de descargar nada grande; están firmados por la raíz o la recuperación (ver informe de seguridad §2) |
| T4 | Se descargan todos los componentes del manifiesto, también los que el kernel dirá que ya están | Saber cuáles hacen falta exige abrir la transacción (y vaciar el conjunto destino); el bootloader pesa ~20 KiB y kernel + sistema cambian en cada versión |
| T5 | Raíces TLS: las 6 que usan GitHub y sus servidores de assets (USERTrust ECC/RSA, DigiCert G2/G3, ISRG X1/X2), en el volumen de sistema | Lista mínima; `/etc/pyos/roots` para añadir otras |
| T6 | `migrate` acepta también el disco UEFI completo en bruto (con `mtools`) | Es lo que tiene el usuario; evita pasos manuales con desplazamientos de la FAT |
| T7 | Cada syscall cuenta como 32 instrucciones para el presupuesto de la rodaja, y tras una syscall que tocó el disco se sondea en seguida | Corrige la regresión de expropiación (informe de seguridad §3). Sondear tras cada syscall también la corregía, pero cuesta un 15 % en el anfitrión y en UEFI cada sondeo toca cinco dispositivos; así cuesta ~5 % (bucle de `getpid()`, nativo) con el mismo hueco máximo (~11 ms) |
| T9 | PyOS parchea su `Python.efi` (`pyos/uefi/patches/`): `edk2.writemem` y los tamaños de `s#`/`u#`/`y#` del módulo `edk2`, que eran `int`/`UINT32` con `PY_SSIZE_T_CLEAN`. `mkuefi` aplica los parches y recompila si el binario no los lleva; la HAL solo usa `writemem` si el módulo declara `PYOS_PATCH_LEVEL >= 1` | Quita la dependencia de la página física 0 (truco sobre el fallo), que bloquea LOOK en firmwares que la protegen (reproducido en OVMF con `PcdNullPointerDetectionPropertyMask=0x01`). `Python.efi` está fuera de UC (D13): llega con el disco nuevo |
| T10 | Validación de arranque obligatoria por hipervisor antes de declarar un paquete preparado para el QA final (`docs/VALIDACION_ARRANQUE.md`); `qa_package.py` lo comprueba por SHA-256 | Norma del propietario tras la pantalla negra en VirtualBox |
| T8 | El tiempo de cada syscall y de cada rodaja en `/proc/latency` solo se mide con `kdiag=1` en la línea del kernel | Leer el reloj en UEFI es un acceso a un puerto de E/S; sin la opción no cuesta nada |

## Pendientes de autorización expresa

| ID | Pendiente | Consecuencias | Recomendación | Trabajo que sigue mientras tanto |
|---|---|---|---|---|
| E2 | Publicar una 1.0.3 con los arreglos de seguridad encontrados en 1.0.2 (SYN, DNS, ping, TTY). La regresión de expropiación de la 2.0 **no** afecta a 1.x | Sí: usuarios 1.x protegidos, exige tocar la rama 1.x. No: 1.0.2 queda con fallos de denegación de servicio conocidos, documentados en el informe 2.0.0 | Sí, solo esos cuatro | Todo 2.0.0; no se toca 1.x |
| D10 | Sustituir el zip y `SHA256SUMS` de la Release v1.0.1 | Toca una release publicada | Tuya | Todo |
| Claves | Claves públicas reales (E6) y firma del paquete con la herramienta 2i | Sin ellas no hay build de release | En el QA | Todo, con claves de prueba en tests |
| Publicación | Push, tag, release, CI activa, tráiler publicado | — | Tras el QA | — |
