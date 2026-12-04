# PyOS 3.0.0 — auditoría de seguridad y compatibilidad (cierre, 29 nov 2026)

Alcance: lo que cambia de la 2.0.1 a la 3.0.0 y lo que la publicación necesita. Método: leer el
código, escribir una prueba que falle si el riesgo existe y, cuando falla, corregir. Los
resultados de las pruebas están en [`REGRESION_3.0.0.md`](REGRESION_3.0.0.md). «No validado»
significa exactamente eso: no hay revisión externa ni prueba de seguridad formal.

## 1. Seguridad

| Área | Estado | Evidencia |
|---|---|---|
| Cifrado del volumen de datos | **Experimental, NO VALIDADO, opcional** (decisión D). No se presenta como seguro. Riesgos que quedan: construcción propia (§6.3 de `CIFRADO_VOLUMEN.md`), determinista y sin autenticación por bloque (§5). | `docs/CIFRADO_VOLUMEN.md` §9; `test_v3_cifrado*.py`, `uefi_v3.py`, `uefi_cifrado_cortes.py` |
| Entropía de las claves | **Corregido.** RDRAND / EFI_RNG en el depósito; sin fuente de hardware no se crean claves. La calidad de esas fuentes no se ha evaluado (no es SP 800-90B). | `test_v3_cifrado_unit.py`, `test_v3_cifrado.py`, `uefi_entropia.py` (3 VM) |
| Contraseñas | **Mitigado.** Mínimo 12; PBKDF2 600 000 en cabecera y cuentas. Queda: sin lista de contraseñas comunes; una de 12 predecible se adivina sin conexión igual. | `test_v3_cifrado.py` (mínimo), `test_v3_sesiones.py` (hash 600000) |
| Firmas de UC y cadena de claves | Verificado. **Hallazgo del cierre:** una `release.key` nueva sin `keychain.ucb` se anunciaba con `seq 1` y las máquinas 2.0.1 rechazaban la versión; `construir_release.ps1` además no copiaba `keychain.ucb`. Corregido (`release keychain`, verificador `--anterior`, wrapper). Rotar raíz o recuperación: no soportado y bloqueado. | `test_release_claves.py` (incl. de extremo a extremo), `docs/PUBLICAR_3.0.0.md` |
| Tipos de cambio en el manifiesto | Verificado: `type` = unión exacta; analizador 2.x falla cerrado con combinados; la 3.0.0 sale `type: U`. Avisos de seguridad visibles en Term, LOOK (ventana y centro de avisos) e historial. | `test_uc_tipos.py`, `test_uc_avisos.py`, `test_compat_201.py` |
| Separación de servicios (uids) | Revisado el 28 nov: matriz de 6 uids × 13 rutas; cada servicio escribe solo lo suyo. Queda: confd es dueño de `/etc/pyos.conf`; servicios de `/etc/svc` sin `uid:` comparten el 99. | `test_v3_servicios.py` |
| Elevación, pantalla segura, Ctrl+Alt+Supr | Pruebas existentes en verde; la contraseña tecleada deprisa ya no se ve (arreglo `7ff5c17`). | `test_v3_sak.py`, `test_v3_sesiones.py` |
| Copia de `/etc` en actualizaciones | Corregido antes del cierre (dueños y permisos, 700). | `test_v3_servicios.py`, `test_uc_sys.py` |
| Durabilidad (también 2.0.1) | Corregido: `sync` cierra y reabre `disk.img`; caché cada 5 s. | `test_uefi_disk_flush.py`, `test_v3_apagones.py`, control en QEMU |
| TLS / X.509 / HTTPS | Sin cambios en el cierre; pruebas de endurecimiento existentes en verde. No re-auditado. | `test_tls*.py`, `test_x509_hardening.py` |
| Secretos en el repositorio | Sin claves privadas, `.key` ni líneas con formato de clave en ficheros versionados. Las claves de las pruebas son efímeras. | búsqueda con `git ls-files` / `git grep` (cierre) |
| Código C propio | Dos parches a `edk2module.c` (0001 tamaños; 0002 RDRAND/EFI_RNG, ~60 líneas). Sin criptografía. El README decía «sin modificar» desde la 2.0.0: corregido. | `pyos/uefi/patches/`, README, CONTRIBUTING |

## 2. Compatibilidad

| Caso | Resultado | Evidencia |
|---|---|---|
| 2.0.1 publicada (`2f0d727`) → 3.0.0 por UC | Importa, arranque de prueba, primera cuenta con los datos de `/root`, confirmación. | `test_compat_201.py` (código de la 2.0.1 por `git archive`, máquina emulada) |
| 2.0.1 ante un manifiesto `U+P+S` | Lo rechaza sin tocar nada. | `test_compat_201.py` |
| 3.0.0 con el Python.efi de la 2.0.1 (equipo actualizado) | Arranca y funciona; no puede cifrar y lo dice. | `uefi_python_antiguo.py` (QEMU+OVMF) |
| Volver a una 2.x con datos cifrados | Bloqueado por UC; una 2.x que arrancara se detiene sin escribir. | `test_v3_cifrado_unit.py` |
| CPython 3.6 (Python.efi 3.6.8) y 3.13 | Suites completas en las dos. | `REGRESION_3.0.0.md` |
| VirtualBox / Hyper-V / VMware / hardware real | **Sin probar en este cierre** (lo hace el propietario antes de publicar: `PUBLICAR_3.0.0.md` paso 3). | — |
| Imagen UEFI 2.0.1 publicada actualizando en QEMU | **Sin probar** (no tengo la imagen publicada ni su Python.efi exacto; cubierto por las dos filas emulada + Python.efi antiguo). | — |

## 3. Hallazgos del cierre (todos corregidos salvo los marcados)

1. `release.key` nueva rompería la actualización desde la 2.0.1 (seq repetido) — corregido.
2. `construir_release.ps1` no llevaba `keychain.ucb` a WSL — corregido; **sin ejecutar** (no hay
   PowerShell aquí).
3. `mkuefi.apply_patches` reaplicaba el primer parche cuando dos tocan el mismo fichero —
   corregido.
4. UC no actualiza `Python.efi`: un equipo actualizado no tiene entropía de hardware —
   **límite documentado** (cambiarlo sería una función nueva y arriesgada).
5. `timestamp.key` nueva dejaría a las máquinas 2.0.1 con el sello «sin confirmar» —
   documentado en `PUBLICAR_3.0.0.md` (recomendación: no cambiarla).
6. Python.efi no era reproducible: dos compilaciones de las mismas fuentes diferían en 5 bytes
   (`__DATE__`/`__TIME__` de `sys.version`), y `edk2-libc` se clonaba sin fijar (el HEAD del
   día: hoy importa CPython 3.12 y mañana podría no traer el 3.6.8 o no admitir los parches) —
   **corregido**: `SOURCE_DATE_EPOCH` sale del commit de edk2-libc y ese commit queda fijado
   (`EDK2_LIBC_COMMIT`, el probado). Dos compilaciones dan el mismo Python.efi. Además, el
   kernel y el bootloader se pueden rehacer y comparar sin claves privadas
   (`verificar_release --reproducir`). Las imágenes de disco no son reproducibles byte a byte
   (marcas de tiempo de FAT y PyFS, fecha `released` del manifiesto): se comprueban por su
   contenido (manifiesto firmado, sumas de cada componente, `qemu-img compare`).
7. README: «Python.efi sin modificar» era falso desde la 2.0.0 — corregido.
