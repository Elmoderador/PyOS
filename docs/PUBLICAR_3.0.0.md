# Publicar PyOS 3.0.0 (cuando se autorice)

Lo mismo que [`PUBLICAR_2.0.1.md`](PUBLICAR_2.0.1.md), con lo que cambia en la 3.0.0: las claves
`.key` definitivas, la comprobación de que las máquinas 2.0.1 aceptan la nueva y la
reproducibilidad. **Nada de esto se ha hecho con las claves definitivas**: se ensayó entero con
claves desechables (ver «Ensayo» al final) y el resultado del ensayo no se publica.

## Parámetros de la 3.0.0

| Parámetro | Valor | Por qué |
|---|---|---|
| `--cambios` | `U` | Versión U; el manifiesto sale con `type: U` (un solo tipo: lo lee el UC de la 2.0.1) |
| `--anterior` | `2.0.1` | U.P.S.: 2.0.1 → 3.0.0 (U reinicia P y S) |
| `--desde` | `2.0.1` | Se actualiza desde la 2.0.1 |
| `--imagen-anterior` | `pyos-v2.0.1.img.gz` **publicada** (de su Release) | Se comprueba que una máquina 2.0.1 acepta las claves y el manifiesto |
| `--antirretroceso` | (vacío: 1) | Opcional. Subirlo impide volver a la 2.0.1 una vez confirmada la 3.0.0 |

## Paso 1. Las claves `.key` definitivas

La carpeta de claves tiene `root.key`, `recovery.key`, `release.key`, `timestamp.key` (o
`timestamp.pub`) y, si hace falta, `keychain.ucb`. Ponlas tú; ningún script las crea ni las copia
fuera de la carpeta temporal de WSL (que se borra con `shred`).

Lo que puedes cambiar respecto de la 2.0.1 y lo que no (lo hace cumplir el código):

| Clave | ¿Se puede sustituir para la 3.0.0? | Qué hay que hacer |
|---|---|---|
| `root.key` | **No** | Las máquinas 2.0.1 solo aceptan registros firmados por la raíz que llevan dentro. `release keychain` se niega y `verificar_release --anterior` falla («misma clave raíz»). Rotar la raíz (`replace-root`) no está soportado en este cierre. |
| `recovery.key` | **No** | Las máquinas 2.0.1 seguirían confiando en la vieja: dos anclas distintas. `verificar_release --anterior` falla («misma clave de recuperación»). |
| `release.key` | **Sí** | Con la misma raíz: `keychain.ucb` (abajo). Sin él, las 2.0.1 rechazarían la 3.0.0 (lo detecta el verificador). |
| `timestamp.key` | Sí, pero **mejor no** | Cada máquina comprueba el sello con las claves de sello de su versión instalada. Con una nueva, las que sigan en la 2.0.1 verán el sello «sin confirmar: clave de sello de tiempo desconocida» hasta actualizar: no les impide actualizar, pero el aviso contra la congelación deja de protegerlas justo a ellas (`pyos/userland/lib/ucnet.py`, `freshness`). Las que ya tengan la 3.0.0 usan la nueva. |

### Si `release.key` es la misma que en la 2.0.1

No hay que hacer nada: la cadena es la de siempre (`seq 1`, alta de esa clave).

### Si `release.key` es nueva

1. Baja de la Release de la 2.0.1 los ficheros `keyrec-1` y `keyrec-1.sig` (y cualquier otro
   `keyrec-N`) a una carpeta, p. ej. `~/pyos-release/keyrecs-2.0.1`.
2. En el equipo de las claves (con `root.key`):
   ```
   python3 -m pyos.tools.release keychain <claves> --anterior ~/pyos-release/keyrecs-2.0.1
   ```
   Escribe `<claves>/keychain.ucb`: la cadena de la 2.0.1 tal cual y el alta de la nueva
   `release.key` con `seq 2`, firmada con `root.key`. Con `--retirar-anterior` añade además la
   baja de la clave de release de la 2.0.1 (`seq 3`): ya no se podrá instalar nada nuevo
   firmado con ella; lo ya instalado sigue arrancando. No pisa un `keychain.ucb` existente.
3. `construir_release.ps1` copia `keychain.ucb` con las demás claves; `construir_release.py`
   lo lee de la carpeta de claves.

## Paso 2. Construir (Windows + WSL2)

Desde el `PyOS-v3.0.0.zip` preparado (su SHA-256 está en el informe de cierre y en
`docs/qa/REGRESION_3.0.0.md`; compruébalo antes):

```
powershell -ExecutionPolicy Bypass -File scripts\release\construir_release.ps1 `
    -Claves E:\claves-pyos -Zip .\PyOS-v3.0.0.zip -Salida $env:USERPROFILE\pyos-release\v3.0.0-oficial `
    -Cambios U -Desde 2.0.1 -Anterior 2.0.1 -ImagenAnterior .\pyos-v2.0.1.img.gz
```

O a mano en Linux/WSL, desde el código descomprimido del `.zip`:
```
python3 scripts/release/construir_release.py --claves ~/pyos-claves --salida ~/pyos-release/v3.0.0 \
    --zip ~/pyos-release/PyOS-v3.0.0.zip --cambios U --desde 2.0.1 --anterior 2.0.1 \
    --imagen-anterior ~/pyos-release/pyos-v2.0.1.img.gz
```

Se para en el primer problema. Al final ejecuta `verificar_release.py` con:
- `--reproducir`: el kernel y el bootloader se rehacen con este código y las claves públicas y
  tienen que dar los SHA-256 del manifiesto firmado;
- `--anterior pyos-v2.0.1.img.gz`: mismas raíz y recuperación; los registros de claves nuevos
  verifican sobre el almacén de la 2.0.1 (los conocidos se saltan, como hace UC); el manifiesto
  verifica con el anillo resultante; y es de un solo tipo.

Una build hecha con claves que no son las que se van a publicar **no se publica**: si cambias
alguna clave después de construir, vuelve a construir.

## Paso 3. Arrancar antes de publicar

Igual que en la 2.0.1 (QEMU y VirtualBox con 1 CPU). Además, en la 3.0.0:
- primer arranque: crea la cuenta (contraseña de 12 caracteres o más) y entra;
- `usuarios cifrado`: en una VM con RDRAND o virtio-rng debe decir que se puede activar
  («opcional y EXPERIMENTAL»);
- actualización desde la 2.0.1 publicada con el `.ucb` nuevo: `uc importar`, `reboot`, crear la
  cuenta, confirmación (`uc estado` dice 3.0.0).

## Paso 4. Publicar (solo con tu autorización, después del vídeo 5/5)

En este orden; ninguno de estos pasos se ha hecho:
1. `main` del repositorio: el commit aprobado (el del informe de cierre).
2. Etiqueta anotada `v3.0.0` sobre ese commit:
   `git tag -a v3.0.0 <commit> -m "PyOS 3.0.0"` y `git push origin v3.0.0`.
3. Release `v3.0.0` con los ficheros de `publicar/` (imágenes, Update Center, `SHA256SUMS`) y el
   `PyOS-v3.0.0.zip`. Texto: `docs/release-notes/v3.0.0.md`.
4. Después, el sello de tiempo en la Release `uc-timestamp` (como en la 2.0.1): si fuera antes,
   anunciaría una versión que GitHub todavía no ofrece.

## Ensayo (hecho, con claves desechables)

El procedimiento entero se ensayó en este entorno sobre el commit aprobado con claves
generadas para el ensayo (`*-ensayo`), borradas al terminar: construir, verificar con
`--reproducir` y `--anterior` (una imagen «2.0.1» firmada con las claves del ensayo), y la
rotación de `release.key` con y sin `keychain.ucb`. Resultados y sumas en
`docs/qa/REGRESION_3.0.0.md`. Lo que **no** se ha podido ensayar aquí: `construir_release.ps1`
(no hay PowerShell en este entorno) y la imagen 2.0.1 publicada de verdad (se usó el código
publicado de la 2.0.1 en la máquina emulada: `tests/test_compat_201.py`).
