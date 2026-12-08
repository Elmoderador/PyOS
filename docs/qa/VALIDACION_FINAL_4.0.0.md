# PyOS 4.0.0 — validación final (candidata)

Entorno: CPython 3.13 del anfitrión (Linux, 2 núcleos), máquina emulada de PyOS. Para esta
candidata se instalaron además en el entorno de trabajo (nunca en tu equipo): QEMU 8.2.2 y OVMF
de Ubuntu, mtools/sgdisk/dosfstools, Python.efi y el OVMF estricto compilados de las fuentes
oficiales de edk2, y un CPython 3.6.15 compilado aquí (solo para `test_pvmcache`).

## Suite completa

Con `PYOS_SRC_310` apuntando al código publicado de la 3.1.0 (las dos pruebas de migración).

| Pasada | Pasan | Omitidas | Fallan | Tiempo |
|---|---|---|---|---|
| Referencia (fin del desarrollo) | 945 | 3 | 0 | 46 min 48 s |
| Candidata, 1.ª | 945 | 2 | 1 | 47 min 25 s |
| Candidata, final | **947** | **1** | **0** | 46 min 30 s |

**La diferencia con la referencia** (+2 pasan, −2 omitidas) no es código nuevo: ahora se
ejecutan dos pruebas que antes se omitían por el entorno:

- `test_migrate` (faltaban mtools, sgdisk y dosfstools; instalados): pasa;
- `test_pvmcache` (faltaba CPython 3.6): pasa con un CPython **3.6.15** compilado aquí. El de
  `Python.efi` es el 3.6.8; el compilador de Python no cambia entre parches de la 3.6.

Sigue omitida `test_uc_tipos` (necesita la rama `v2.0.1` del repositorio, que no está aquí).

**El fallo de la 1.ª pasada** fue mío: cambié el texto de bienvenida de `login.py` («PyOS 3.0»
→ sin versión, ver `INFORME_FINAL_4.0.0.md` §4b) con la suite ya en marcha, y
`test_v3_sesiones` se ejecutó con el código nuevo y la aserción vieja. Arreglado y repetida
la suite entera: 0 fallos.

Avisos: 4 `SyntaxWarning` de `test_chunkparse` (programas mutados a propósito; ya salían antes).

## Comprobaciones de la candidata

- `python -m pyos.tools.i18n comprobar`: 0 problemas; catálogos en la imagen: 409 KiB
  (límite < 460 KiB); 39 catálogos JSON sin claves duplicadas.
- Versión: `VERSION = "4.0.0"`; el sistema y LOOK dicen 4.0.0 en QEMU (captura del escritorio:
  «LOOK v4.0.0»; registro: «PyOS 4.0.0 (stable)»).
- Integración de servicios, capacidades, actualizaciones y vuelta atrás, paquetes, KCFS,
  cuotas, cortafuegos, Control Center, compatibilidad de interfaces y traducciones: cubiertos
  por la suite (`test_v3_*`, `test_svcapi`, `test_pysecurity4`, `test_migracion_400`,
  `test_pypackage`, `test_kcfs`, `test_pystorage`, `test_pynet`, `test_cc`, `test_look4`,
  `test_a11y_i18n`...). Todas pasan.

## UEFI en QEMU

Imagen de **desarrollo** de la candidata: seis criterios superados en OVMF normal y en OVMF con
la página 0 protegida; Control Center abierto en 752–1105 ms. Detalle, evidencias e impacto de
netd: `docs/qa/RESULTADOS_4.0.0.md`.

## Lo que no se ha validado aquí

- VirtualBox (sin VT-x/AMD-V ni `vboxdrv` en este entorno).
- La build firmada con tus claves y su arranque (QEMU y VirtualBox con **esa** imagen).
- La actualización 3.1.0 → 4.0.0 en UEFI (sí en la máquina emulada).
- La suite completa bajo CPython 3.6 (la CI la ejecuta).
- Hardware físico.
- Repositorios de paquetes por https contra un servidor real.
