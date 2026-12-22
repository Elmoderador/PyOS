# Validación de arranque obligatoria antes de entregar una build

Norma del propietario (2026-11-23): **ninguna build de PyOS se considera preparada para su QA
final sin haber superado antes una validación de arranque en cada hipervisor para el que el
paquete incluye una imagen.** Una prueba en otro hipervisor no cuenta: no se extrapola.

## Entornos

| Entorno | Imagen del paquete | Cómo se valida | Quién puede ejecutarla |
|---|---|---|---|
| QEMU + OVMF | `pyos-uefi.img` | `scripts/validate_boot_qemu.py` | El entorno de desarrollo |
| QEMU + OVMF con la página 0 protegida | `pyos-uefi.img` | Igual, con `--ovmf` del OVMF compilado con `PcdNullPointerDetectionPropertyMask=0x01` | El entorno de desarrollo. Es un firmware **más estricto**, no sustituye a ningún hipervisor |
| Oracle VirtualBox | `pyos-uefi.vdi` | `tests/qa/vbox_validate.ps1` | Un equipo con VirtualBox (hoy, solo el del propietario: el entorno de desarrollo no tiene VT-x/AMD-V ni puede cargar `vboxdrv`) |
| VMware | `pyos-uefi.vmdk` | Manual, con la misma lista | El propietario |
| Hyper-V (generación 2) | `pyos-uefi.vhdx` | `tests/qa/vm_matrix.ps1` + la misma lista | El propietario |

## Criterios de aceptación (los seis, todos)

1. El firmware detecta el disco.
2. Se ejecuta el cargador (etapa 1 → `bootloader.zip` → «jumping to kernel_main»; «saltando a kernel_main» antes de 5.0.0).
3. El kernel se inicializa (`init` lanzado).
4. El sistema llega a LOOK (escritorio dibujado: «look: desktop ready» —«escritorio listo» antes de 5.0.0— y captura con la barra de tareas).
5. La interfaz responde al teclado (F1 abre el menú de LOOK; flechas + Intro salen a PyOS Term).
6. Sin bloqueos críticos (ninguna excepción de CPU, Oops ni pánico; cada fase dentro de su plazo).

Una pantalla negra no es un arranque. Una fase que no llega es un fallo, aunque las demás pasen.

## Qué se registra (`registro.json` de cada ejecución)

Versión del hipervisor; configuración de la VM (RAM, CPU, gráfica, controlador de disco, red,
teclado y ratón, puerto serie); firmware (y su SHA-256 cuando es un fichero); imagen probada y su
SHA-256; tiempo de cada fase y hasta LOOK; errores y avisos; y las evidencias: capturas de
pantalla de cada fase, el registro del puerto serie completo y, en VirtualBox, `VBox.log` y la
configuración de la VM (`vm-config.txt`).

## La compuerta del paquete

`scripts/qa_package.py` busca los registros en `build/validacion/<entorno>/registro.json` y
comprueba, para cada imagen que incluye, que haya un registro `SUPERADA` **de esa misma imagen**
(mismo SHA-256). Si falta alguno, el paquete se genera igualmente para poder hacer la validación,
pero `LEEME-QA.md` y `VALIDACION.md` dicen **NO PREPARADO PARA EL QA FINAL** y qué falta. Solo
con todos superados dice que está preparado.

Configuración del QA: 2 CPU, 4096 MB, firmware UEFI, VirtualBox con VBoxSVGA y PS/2 (ver
[`VM.md`](VM.md)).
