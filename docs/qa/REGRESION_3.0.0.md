# PyOS 3.0.0 — regresión del cierre y entorno (29 nov 2026)

**Código probado: `0b13dfd`** (rama `v3.0.0-dev`, `VERSION = "3.0.0"`), desde un *worktree*
congelado en ese commit. El commit final de la versión solo añade este documento al código
probado (compruébalo con `git diff --stat 0b13dfd <commit final>`). Incluye las tres decisiones
del cierre (cifrado opcional y experimental, entropía de hardware, contraseñas de 12 y PBKDF2
600 000). Nada firmado con claves definitivas, publicado ni subido; las claves de las pruebas
son efímeras (`BuildKeys.ephemeral`) y las del ensayo de publicación se borraron al terminar.

## Resultados del cierre (código `0b13dfd`)

| Prueba | Entorno | Resultado |
|---|---|---|
| `pytest tests research/cifrado/test_referencias.py` | CPython 3.13.18 | **856 passed**, 0 failed, 0 skipped (40 min 34 s) |
| `pytest tests research/cifrado/test_referencias.py` | CPython 3.6.15 + stub de `ctypes` (cryptography 40.0.2) | **855 passed, 1 skipped**, 0 failed (47 min 8 s) |
| aislamiento entre cuentas y sesiones, 10 vueltas seguidas a la vez en 3.13 y 3.6 (con QEMU en marcha): `test_aislamiento_entre_cuentas_y_sesiones`, `test_la_contrasena_tecleada_enseguida_no_se_ve_ni_se_pierde`, `test_v3_cifrado::test_clave_de_recuperacion_y_otras_cuentas` | 3.13 / 3.6 | **30/30** y **30/30** (51–61 s y 66–81 s por vuelta) |
| `tests/uefi_v3.py` (Term, cifrado activado a mano con aviso, otra cuenta, LOOK, recuperación, entrada vieja fuera del disco), VM con virtio-rng | QEMU+OVMF, imagen sha256 `5facbeba…4bc7e815` | **OK** (975 s); fuente `EFI_RNG_PROTOCOL` |
| `tests/uefi_cifrado_cortes.py` (corte con el 10 % cifrado, en la petición y escrito sin `sync`), VM con `-cpu max` | ídem | **OK** (726 s); fuente RDRAND |
| `tests/uefi_entropia.py`: VM con virtio-rng / con RDRAND / sin ninguna | ídem | **OK** las tres (272 s): la fuente se anuncia; sin ninguna, `usuarios cifrar` se niega y no se escribe cabecera |
| `tests/uefi_python_antiguo.py`: la imagen con el Python.efi de la 2.0.1 (`fe320b9a…`, nivel de parches 1) | ídem | **OK** (113 s): arranca, entra, dice por qué no hay entropía y no cifra |
| `tests/uefi_update.py` (T-UC-11, T-UC-13) con manifiesto `P`, `P+S` y `U+S` | ídem | **OK** las tres (el `type:` comprobado en cada `disk.img`) |
| `tests/test_compat_201.py`: código publicado de la 2.0.1 (`2f0d727`) → 3.0.0 | máquina emulada, 3.13 y 3.6 (en las suites) | **OK**: importa, prueba, primera cuenta con los datos de `/root`, confirmación; rechaza `U+P+S` |

`skipped` en 3.6: `tests/test_pvmcache.py:153` (se lanza desde un anfitrión 3.8+ contra 3.6; sí
corre en la pasada de 3.13).

### Mediciones

- **PBKDF2 a 600 000 iteraciones en Python.efi** (QEMU 8.2.2 sin KVM, TCG): abrir el volumen con
  la contraseña de una cuenta al arrancar, ~34 s desde que arranca el kernel (con 100 000 eran
  ~6 s); con la clave de recuperación (1 000 iteraciones), 0,8 s. Python.efi no tiene OpenSSL:
  `hashlib.pbkdf2_hmac` es el de Python puro. En un PC real **no se ha medido**.
- Python 3.6 de este anfitrión, también sin `_hashlib`: 0,59 s por PBKDF2 de 600 000; CPython
  3.13 con OpenSSL: 0,11 s.

### Reproducibilidad

| Pieza | Resultado |
|---|---|
| Python.efi | Dos compilaciones con `SOURCE_DATE_EPOCH` (fecha del commit fijado de edk2-libc) dan **el mismo** fichero: `b6df3676f530eda45bf2f6bf08a5e0aa154906c4b50bec460f61928adb9cf325`. Sin fijarla, la única diferencia eran 5 bytes de `__DATE__`/`__TIME__`. |
| Shell.efi (`BOOTX64.EFI`) | `129f7bf38536fb6ede786d15138fafc845672d6b63f02faceb664aaf5c7aaf4f`, el mismo que en las builds anteriores |
| kernel, bootloader, volumen de sistema, manifiesto y firma | Iguales byte a byte entre dos construcciones con las mismas claves y la misma fecha `released`; kernel y bootloader se reconstruyen con solo las claves públicas (`verificar_release --reproducir`, `tests/test_release_claves.py`) |
| imágenes de disco | No son iguales byte a byte (marcas de tiempo de FAT y PyFS, `released`): se comprueban por contenido (`verificar_release`) |
| `PyOS-v3.0.0.zip` | `git archive` del commit: igual en cada generación (ver el informe de cierre) |

## Histórico: resultados sobre `803eed2` (28 nov, antes de las decisiones del cierre; no cuentan)

| Prueba | Entorno | Resultado |
|---|---|---|
| `pytest tests research/cifrado/test_referencias.py` | CPython 3.13.18 | **839 passed**, 0 failed, 0 skipped (39 min 0 s) |
| `pytest tests` | CPython 3.6.15 + stub de `ctypes` | **830 passed, 1 skipped**, 0 failed (44 min 42 s) |
| `pytest research/cifrado/test_referencias.py` | CPython 3.6.15 (cryptography 40.0.2) | **8 passed** |
| aislamiento entre cuentas y sesiones, 15 vueltas seguidas (las 3.13 y 3.6 a la vez, con carga): `test_aislamiento_entre_cuentas_y_sesiones`, `test_la_contrasena_tecleada_enseguida_no_se_ve_ni_se_pierde`, `test_v3_cifrado::test_clave_de_recuperacion_y_otras_cuentas` | 3.13 / 3.6 | **45/45** y **45/45** (15 × 3 en cada una; 39–42 s y 45–48 s por vuelta) |
| `tests/uefi_v3.py` (Term, LOOK, recuperación, cifrado, entrada vieja fuera del disco) | QEMU+OVMF, imagen `pyos-uefi.img` sha256 `2b8233da…6553379` | **OK** (693 s) |
| `tests/uefi_cifrado_cortes.py` (corte con el 10 % cifrado, en la petición y escrito sin `sync`) | QEMU+OVMF, misma imagen | **OK** (604 s) |
| `tests/uefi_update.py` (T-UC-11, T-UC-13), manifiesto `type: P` | QEMU+OVMF | **OK** |
| ídem con `PYOS_UC_CHANGE=kernel=S,system=P,bootloader=none` (`type: P+S`) | QEMU+OVMF | **OK** |
| ídem con `PYOS_UC_CHANGE=kernel=U,system=S,bootloader=none` (`type: U+S`) | QEMU+OVMF | **OK** |

El `type:` de los dos últimos se comprobó en el `disk.img` de cada imagen (`P+S` y `U+S`): el
bootloader de Python.efi y el kernel aceptaron, verificaron y arrancaron esos manifiestos.

El único `skipped` en 3.6 es `tests/test_pvmcache.py:153`: se lanza desde un anfitrión 3.8+
contra 3.6 y sí corre en la pasada de 3.13. **Corrección:** la versión anterior de este
documento decía que `cryptography` no estaba instalada para 3.6; sí lo está (40.0.2) y
`test_referencias.py` pasa también ahí (fila de arriba).

### Correcciones S en versiones combinadas con U (Update Center y avisos)

Al revisar los avisos con una versión `U+S` apareció un hueco: el recuadro de Term y la ventana
de LOOK ya ponían la seguridad la primera, pero **la línea del centro de avisos de LOOK** (lo
único que se ve con «avisos tranquilos») y **el texto de `notify --historial`** (eventd) solo
decían «versión nueva». Corregido en `d3b1a92`: los dos añaden «(trae arreglos de seguridad)»
cuando el tipo incluye S. `tests/test_uc_avisos.py` (`803eed2`, 18 pruebas) cubre:

- Term (`update_box`): con `U+S`, `P+S`, `U+P+S` y `S` la línea de seguridad va la primera;
  sin S no aparece.
- LOOK: el tipo leído del manifiesto en caché (`U+S`, y un manifiesto antiguo `type: U` con un
  componente `change=S`, que se lee como `U+S`); la ventana de aviso (seguridad primero, y
  «Es un cambio grande» si hay que confirmarla); la línea del centro de avisos, en los dos
  caminos (aviso por el bus y aviso encontrado al abrir LOOK).
- eventd: el historial de un `U+S` dice versión mayor y seguridad.
- Política: con `uc.tipos=S` un `U+S` **no** se instala solo (un U nunca va sin `U` en la
  lista), con `S,P` tampoco; con `U,S` sí.
- De extremo a extremo (API de Releases simulada por TLS, `uc.auto=instalar`, `uc.tipos=S`,
  versión 3.0.0 `U+S`): no se instala (sigue la 2.0.0), `notify --historial` muestra
  «PyOS 3.0.0 disponible… (trae arreglos de seguridad)» y `uc buscar` muestra `tipo U+S` y
  «uc: trae correcciones de seguridad».

## Histórico (anterior a `7ff5c17`: no cuenta para el cierre)

| Prueba | Código | Resultado |
|---|---|---|
| `pytest` 3.13 / 3.6 | `a9e9056` | 820 passed / 810 passed, 1 skipped, **1 failed** (el fallo de `usuarios` de abajo) |
| `pytest` 3.13 / 3.6 | `3cb9aed` | 785 passed / 776 passed, 1 skipped |
| `uefi_v3.py`, `uefi_update.py` con `P+S` | `a9e9056` | OK (709 s) / OK |
| `uefi_v3.py`, `uefi_cifrado_cortes.py`, `uefi_update.py` | imagen de `ee8d666` | OK (789 s) / OK (679 s) / OK |
| `research/cifrado/run_qemu.py`, `run_fat.py` | `ee8d666` | medidas en `research/cifrado/medidas_uefi.json`; ninguna marca vieja en la FAT |

**Fallos intermitentes que resultaron ser un fallo real (corregido en `7ff5c17`).**
`test_v3_cifrado.py::test_clave_de_recuperacion_y_otras_cuentas` y
`test_v3_sesiones.py::test_aislamiento_entre_cuentas_y_sesiones` fallaban a veces; se habían
anotado como sensibles a la carga. Al repetir la segunda en aislado hasta que falló, la
transcripción mostró `Contraseña nueva: clave2`: `usuarios` escribía la petición antes de poner
la consola en modo crudo, así que lo tecleado enseguida **se veía en pantalla** y la orden se
quedaba esperando. Prueba nueva (`test_la_contrasena_tecleada_enseguida_no_se_ve_ni_se_pierde`,
6 intentos): falla con el código anterior y pasa con el arreglo. Tras el arreglo, las 15
vueltas de la tabla principal (a la vez en 3.13 y 3.6) no han fallado ninguna vez.

## Durabilidad: la 2.0.1 frente a la 3.0.0 (control)

Los dos arreglos de durabilidad de la 3.0.0 (`b12c942`: `sync` en UEFI cierra y reabre
`disk.img`; `22b94c4`: escritura periódica de la caché cada 5 s) corrigen fallos que también
tiene la 2.0.1 publicada. Para demostrarlo se aplicaron sobre la 2.0.1 en una rama de pruebas
(`v2.0.2-dev`, **archivada: no se publica**; todo esto es de la 3.0.0) y se midió en el mismo
entorno:

| Prueba | Imagen | Resultado |
|---|---|---|
| `tests/control_2x/uefi_cortes_2x.py` (corte en seco en QEMU+OVMF tras `sync` y tras escribir sin `sync`) | 2.0.1 publicada (`v2.0.1`, `2f0d727`) | **falla**: «se perdió lo guardado con sync» |
| ídem | 2.0.1 + los dos arreglos | OK: los dos ficheros siguen (102 s) |
| `tests/test_uefi_disk_flush.py` | 2.0.1 / + arreglo | falla / pasa |
| emulada: escrito sin `sync` + corte (`test_v3_apagones.py` en la 3.0; su copia para 2.x en la rama archivada) | 2.0.1 / + arreglo | falla / pasa |
| suite completa de la 2.0.1 + arreglos | CPython 3.13 y 3.6 | 668 passed en las dos; QEMU smoke y T-UC-11/13 OK |
| `tests/uefi_cifrado_cortes.py` (3.0.0, con cifrado, con y sin `sync`) | 3.0.0 | **OK** (655 s): los dos ficheros siguen y ninguno aparece en claro en el disco |

La exposición de hashes de la copia de `/etc` **no** afecta a la 2.0.1 (no tiene cuentas): solo
existió en el desarrollo de la 3.0.0.

## Entorno

| Componente | Versión / huella |
|---|---|
| Anfitrión | Linux 6.18.44 x86_64, 2 CPU, **sin KVM** (`/dev/kvm` no existe): QEMU emula la CPU (TCG) |
| Python principal | CPython 3.13.18, pytest 9.1.1, cryptography 50.0.1 (solo en las pruebas, como referencia: TLS simulado, firmas, `test_referencias.py`; PyOS no la usa) |
| Python 3.6 | CPython **3.6.15** en `/opt/py36` (GCC 13.3.0), pytest 7.0.1, cryptography 40.0.2. Ojo: Python.efi es 3.6.8 |
| QEMU | 8.2.2 (Debian 1:8.2.2+ds-0ubuntu1.18), `-m 512`, e1000 |
| OVMF | paquete `ovmf` 2024.02-2ubuntu0.10; `OVMF_CODE_4M.fd` sha256 `ad23261d…eccb083`, `OVMF_VARS_4M.fd` `5d2ac383…15be5d1e` |
| Python.efi | CPython 3.6.8 de edk2-libc **`b772bf0`** (fijado en `mkuefi.EDK2_LIBC_COMMIT`), edk2 `edk2-stable202505`, parches `0001` y `0002` de `pyos/uefi/patches` (huella `5f5a0b32…af64b045`), `SOURCE_DATE_EPOCH=1795669252`; sha256 `b6df3676…6adb9cf325` (nivel de parches 2) |
| Shell.efi (`BOOTX64.EFI`) | sha256 `129f7bf3…af4f` |
| Herramientas FAT | mtools 4.0.43, dosfstools 4.2, sgdisk |

### El stub de `ctypes` en Python 3.6 (qué es y por qué no cambia nada de PyOS)

En este anfitrión `import ctypes` mata Python 3.6.15 (segmentation fault en
`ctypes/__init__.py:273, _reset_cache`, al crear el primer `CFUNCTYPE` con libffi 3.4.6). pytest
7.0.1 lo importa sin quererlo: `py/_path/local.py` importa `uuid`, y `uuid` hace
`try: import ctypes … except ImportError:` para un atajo opcional. Por eso la pasada de 3.6 se
ejecuta con:

```
PYTHONPATH=/home/claude/work/noctypes /opt/py36/bin/python3.6 -m pytest -q -p no:cacheprovider tests
```

donde `/home/claude/work/noctypes/ctypes.py` contiene una sola línea:

```
raise ImportError("ctypes desactivado (libffi falla en este entorno)")
```

Efecto: `uuid` sigue por su rama sin `ctypes`, que ya existe. **PyOS no usa `ctypes`** (en el
código solo aparece en la lista de módulos que `mkuefi` quita de la biblioteca estándar de
Python.efi, que por tanto tampoco lo tiene). Reproducir el fallo: `python3.6 -c "import ctypes"`
→ código de salida 139.

### Otros detalles

- Cada pasada usa su propio `TMPDIR` y se borra al acabar: las pruebas crean imágenes con
  `tempfile.mkdtemp()` y no las borran. Durante esta revisión el disco del entorno se llenó
  (12 GB de `pytest-of-root` y ~1 000 imágenes) y una pasada del control 2.x (abajo) se repitió entera.
- QEMU sin KVM es mucho más lento que un PC: los tiempos de QEMU de este documento no son
  representativos del hardware real (ver `docs/PRUEBA_EN_HARDWARE.md`).

## Cómo repetirlo

```
python3 -m pytest -q -p no:cacheprovider tests research/cifrado/test_referencias.py
PYTHONPATH=<dir con el ctypes.py de arriba> python3.6 -m pytest -q -p no:cacheprovider tests
python3 -m pyos.tools.mkuefi build/uefi      # o build_disk(..., formats=()) para no convertir
python3 tests/uefi_v3.py
python3 tests/uefi_cifrado_cortes.py
python3 tests/uefi_update.py /tmp/u30
python3 tests/uefi_entropia.py build/uefi/pyos-uefi.img
python3 tests/uefi_python_antiguo.py build/uefi/pyos-uefi.img <Python.efi de la 2.0.1>
PYOS_UC_CHANGE=kernel=S,system=P,bootloader=none python3 tests/uefi_update.py /tmp/u31
PYOS_UC_CHANGE=kernel=U,system=S,bootloader=none python3 tests/uefi_update.py /tmp/u32
python3 research/cifrado/run_qemu.py
python3 research/cifrado/run_fat.py
```
