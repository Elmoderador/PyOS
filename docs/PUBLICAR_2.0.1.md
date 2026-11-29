# Publicar PyOS 2.0.1 (y renovar el sello cada mes)

Lo mismo que [`PUBLICAR_2.0.0.md`](PUBLICAR_2.0.0.md), con tres cosas nuevas:

1. **Clave de sello de tiempo** (`timestamp.key` + `timestamp.pub`), junto a las otras tres.
   Solo firma «la última versión es la X» y no puede firmar versiones. Hace falta cada mes, así
   que se guarda con `release.key`, no fuera de línea.
2. **La Release lleva el Update Center**: además de las 5 imágenes, el manifiesto firmado, los
   componentes, el `.ucb` y el changelog, todos de la **misma** build que las imágenes, con un solo
   `SHA256SUMS`.
3. **El sello se publica después de la Release**, en una Release aparte con etiqueta
   `uc-timestamp` (prerelease). Si fuera antes, anunciaría una versión que GitHub todavía no
   ofrece y las máquinas 2.0.1 avisarían de un ataque de congelación.

## Parámetros de la 2.0.1

| Parámetro | Valor | Por qué |
|---|---|---|
| `--cambios` | `kernel=S,system=S,bootloader=none` | Solo seguridad; el cargador no cambia (sus fuentes son las de la 2.0.0 y el zip es reproducible) |
| `--antirretroceso` | `kernel=2,system=2` | Una vez confirmada, no se puede volver a la 2.0.0, que tiene los fallos |
| `--desde` | `2.0.0` | Se actualiza desde la 2.0.0 |

`verificar_release.py --anterior pyos-v2.0.0.img.gz` comprueba que el `bootloader.zip` de la
imagen nueva es byte a byte el de la 2.0.0, porque el manifiesto promete que no cambia.

## Paso a paso (Windows + WSL2)

Todo lo hace `publicar-pyos-v2.0.1.ps1` (va con la entrega, fuera del `.zip`): crea la clave de
sello si no existe, construye, verifica (también el Update Center, el sello y el cargador),
arranca en QEMU y VirtualBox (1 CPU), publica main, la etiqueta y la Release, y por último el
sello. Se para en el primer fallo y antes de subir nada pide que escribas `PUBLICAR`.

A mano, las piezas son:

```
python3 -m pyos.tools.release keygen-timestamp <claves>          # solo la primera vez
python3 scripts/release/construir_release.py --claves <claves> --salida <nueva> --zip PyOS-v2.0.1.zip \
    --cambios kernel=S,system=S,bootloader=none --antirretroceso kernel=2,system=2 --desde 2.0.0
python3 scripts/release/verificar_release.py <nueva>/publicar --version 2.0.1 \
    --publicas <nueva>/claves_publicas.txt --con-uc --sello <nueva>/sello --anterior pyos-v2.0.0.img.gz
```

## Cada mes: renovar el sello

El sello caduca a los 35 días. Si caduca, nada se rompe, pero `uc estado` dice «sin confirmar»
y `uc buscar` avisa. Para renovarlo:

```
powershell -ExecutionPolicy Bypass -File scripts\release\renovar_sello.ps1 -Claves E:\claves-pyos `
    -Zip PyOS-v2.0.1.zip -Build $env:USERPROFILE\pyos-release\v2.0.1-oficial\publicar
```

Mira cuál es la última Release, baja su `uc-manifest`, comprueba que es el de tu build, firma el
sello en WSL (la clave se borra con `shred` al acabar), te lo enseña y, si escribes `RENOVAR`,
lo sube a la Release `uc-timestamp` y comprueba lo subido. Se niega a sellar una versión que no
sea la última: eso congelaría a quien no tenga la nueva.

Al publicar la 2.0.2 (o cualquier otra), el script de publicación de esa versión firma el sello
nuevo; a partir de ahí se renueva con la build de la versión nueva (`-Build` y `-Zip`).

### ¿Y automatizarlo con GitHub Actions?

Se puede (un flujo mensual con `timestamp.key` como secreto del repositorio), pero entonces
quien controle GitHub puede firmar sellos: el sello deja de proteger contra un GitHub
comprometido y solo protege contra quien se ponga en medio (una raíz TLS añadida o un `uc.api`
cambiado). Renovarlo a mano desde tu equipo mantiene las dos protecciones. Decisión tuya.

## Después de publicar

La prueba A/B de verdad, en una VM con la 2.0.0: `PRUEBA_AB.md` de la entrega. Resumen: apagar
tres veces durante el arranque de prueba → vuelve sola a la 2.0.0; dejarla un minuto → se
confirma la 2.0.1 y `uc volver` se niega (anti-retroceso).
