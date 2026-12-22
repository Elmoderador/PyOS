# Publicar PyOS 5.0.0 (cuando se autorice)

Lo mismo que [`PUBLICAR_4.0.0.md`](PUBLICAR_4.0.0.md), con los parámetros de la 5.0.0. **Nada
de esto se ha hecho con tus claves.** Las claves privadas no salen de tu carpeta de claves:
ningún script las imprime, las copia fuera de la carpeta temporal de WSL (que se borra con
`shred`) ni las escribe en un informe. Ninguna herramienta de este repositorio sube nada.

## Parámetros de la 5.0.0

| Parámetro | Valor | Por qué |
|---|---|---|
| `--cambios` | `U` | Versión U (ABI 4, funciones nuevas); el manifiesto sale con `type: U` |
| `--anterior` | `4.0.0` | U.P.S.: 4.0.0 → 5.0.0 (U reinicia P y S) |
| `--desde` | `4.0.0` | `min_from`. Es lo probado (`tests/test_migracion_500.py`, con el código publicado de la 4.0.0). Desde la 3.1.0 **no** está probado; si quieres `--desde 3.1.0`, antes hay que repetir esa prueba con el código publicado de la 3.1.0 |
| `--imagen-anterior` | `pyos-v4.0.0.img.gz` **publicada** (de su Release) | Se comprueba que una máquina 4.0.0 acepta las claves y el manifiesto |
| `--antirretroceso` | (vacío: 1) | Déjalo así: subirlo impediría volver a la 4.0.0, que es la red de seguridad de la 5.0.0 |

## Paso 0. Comprobar el código

1. Descomprime el `.zip` de la candidata en una carpeta nueva y compara su SHA-256 con el de
   `SHA256SUMS-candidata-5.0.0.txt` de la entrega (o, mejor, construye desde tu commit).
2. `pyos/kernel/version.py` dice `VERSION = "5.0.0"` (sin sufijo: `construir_release.py` se niega
   a construir una versión con «-dev»).
3. `python -m pytest tests` y, con la 4.0.0 publicada descomprimida,
   `PYOS_SRC_400=<carpeta> python -m pytest tests/test_migracion_500.py`.
4. Prepara el `PyOS-v5.0.0.zip` que vas a publicar: todo dentro de `PyOS-v5.0.0/`, sin `build/`,
   sin `.key` y sin `__pycache__`. `construir_release.py` comprueba que el código desde el que se
   ejecuta es idéntico al del `.zip`.

## Paso 1. Las claves

Las mismas reglas que en la 4.0.0 (tabla de `PUBLICAR_4.0.0.md`, paso 1), ahora respecto de la
4.0.0:

| Clave | ¿Se puede sustituir para la 5.0.0? |
|---|---|
| `root.key` | **No.** Las máquinas 4.0.0 solo aceptan registros firmados por su raíz |
| `recovery.key` | **No.** Serían dos anclas distintas |
| `release.key` | Sí, con `keychain.ucb` firmado con la raíz (`python3 -m pyos.tools.release keychain <claves> --anterior <keyrecs-4.0.0>`). Si es la misma de la 4.0.0, no hay que hacer nada |
| `timestamp.key` | Sí, pero mejor no (las máquinas que sigan en la 4.0.0 verían el sello «sin confirmar») |

No generes claves nuevas para sustituir las de la 4.0.0: `verificar_release --anterior` lo
detecta y la build no vale.

## Paso 2. Construir (Windows + WSL2)

```
powershell -ExecutionPolicy Bypass -File scripts\release\construir_release.ps1 `
    -Claves E:\claves-pyos -Zip .\PyOS-v5.0.0.zip -Salida $env:USERPROFILE\pyos-release\v5.0.0-oficial `
    -Cambios U -Desde 4.0.0 -Anterior 4.0.0 -ImagenAnterior .\pyos-v4.0.0.img.gz
```

O a mano en Linux/WSL, desde el código descomprimido del `.zip`:

```
python3 scripts/release/construir_release.py --claves ~/pyos-claves --salida ~/pyos-release/v5.0.0 \
    --zip ~/pyos-release/PyOS-v5.0.0.zip --cambios U --desde 4.0.0 --anterior 4.0.0 \
    --imagen-anterior ~/pyos-release/pyos-v4.0.0.img.gz
```

Se para en el primer problema. Al final ejecuta `verificar_release.py` con `--reproducir` y
`--anterior`. Para volver a verificar a mano (solo claves públicas):

```
python3 scripts/release/verificar_release.py ~/pyos-release/v5.0.0/publicar --version 5.0.0 \
    --publicas ~/pyos-release/v5.0.0/claves_publicas.txt --anterior ~/pyos-release/pyos-v4.0.0.img.gz \
    --reproducir
```

Tiene que salir con 0. Si cambias alguna clave después de construir, vuelve a construir.

## Paso 3. Validar la build firmada antes de publicar

La compuerta de `docs/VALIDACION_ARRANQUE.md` vale para **estas** imágenes (mismo SHA-256), no
para las de desarrollo:

1. QEMU + OVMF:
   `python3 scripts/validate_boot_qemu.py <salida>/publicar/pyos-v5.0.0.img build/validacion/qemu`
   (descomprime antes el `.img.gz`). Los seis criterios. Anota además, del `serie.log`, el
   «look: desktop ready in N ms» (desde la 5.0.0 el registro técnico va en inglés).
2. VirtualBox: `tests/qa/vbox_validate.ps1` con el `.vdi` (UEFI, 2 CPU, 4096 MB, VBoxSVGA, PS/2).
3. Actualización desde la 4.0.0 publicada con el `.ucb` firmado. Para meter el `.ucb` en una
   **copia** de `pyos-v4.0.0.img` sin red: `python3 scripts/qa/meter_fichero_uefi.py --codigo
   <código 4.0.0> <copia.img> /root/up.ucb <pyos-update-v5.0.0.ucb>` (necesita `mtools`). En una VM con la 4.0.0,
   `uc importar <ucb>`, `reboot`, comprobar `uc estado` (5.0.0, conjunto confirmado),
   `cat /etc/pyos.conf` (sigue `idioma = es-ES`: el sistema no cambia de idioma al actualizar), el lanzador de Juegos con BUS RUNNER, tus ficheros. Luego `uc volver`, `reboot`:
   vuelve a la 4.0.0 con los datos intactos. Y otra vez a la 5.0.0.
4. Rellena `docs/qa/RESULTADOS_5.0.0.md` (QEMU y VirtualBox) con lo que salga, también si falla.

## Paso 4. Publicar (solo con tu autorización)

En este orden; ninguno se ha hecho:

1. `main`: el commit aprobado.
2. `git tag -a v5.0.0 <commit> -m "PyOS 5.0.0"` y `git push origin v5.0.0`.
3. Release `v5.0.0` con los ficheros de `publicar/` y `PyOS-v5.0.0.zip`. Texto:
   `docs/release-notes/v5.0.0.md`.
4. Después, el sello de tiempo en la Release `uc-timestamp` (`scripts/release/renovar_sello.ps1`).
5. `README.md`, `README.es.md`, `docs/README.md`, las guías de inicio y el `CHANGELOG.md` ya
   dicen 5.0.0: se suben así en el commit de `main`. `CITATION.cff` va sin `date-released`
   (se pone el día que publicas, en el paso 4 de los pasos de PowerShell).
