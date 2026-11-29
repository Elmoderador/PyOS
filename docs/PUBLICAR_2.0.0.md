# Publicar PyOS 2.0.0 con las claves del propietario

Todo lo que se podía preparar sin las claves privadas está hecho y comprobado. Lo que queda
necesita **tu equipo**, porque es el único sitio donde existen las claves:

| Paso | ¿Necesita tu equipo? | Por qué |
|---|---|---|
| 1. Preparar WSL2 / Linux | Sí (una vez) | edk2 y las herramientas de disco son de Linux |
| 2. Poner las claves en su sitio | **Sí** | Las claves privadas no salen de tu equipo |
| 3. Construir y firmar | **Sí** | Firmar el manifiesto necesita `release.key` (y `root.key` para dar de alta la clave de release) |
| 4. Verificar los artefactos | Sí | Lo hace el paso 3 solo; se puede repetir |
| 5. Arrancar la imagen (QEMU y VirtualBox) | Sí | Las imágenes nuevas solo existen en tu equipo |
| 6. Publicar en GitHub | Sí | Lo haces tú, a mano |

Nada de esto pide ni muestra las claves privadas: los scripts las leen como ficheros, solo en
memoria, y lo único que escriben es `claves_publicas.txt` (las públicas).

**No se pisa nada:** `construir_release` se niega a escribir en una carpeta que ya exista.

## Qué se reconstruye y qué no

| Fichero | |
|---|---|
| `pyos-v2.0.0.img.gz`, `.vdi`, `.vhdx`, `.vmdk` | **Se reconstruyen** con tus claves |
| `SHA256SUMS` | **Se regenera** (las imágenes cambian) |
| `PyOS-v2.0.0.zip` | No: es el código, no lleva claves. El script lo copia tal cual y comprueba que el código con el que construye es idéntico |
| `RELEASE_NOTES.md` | No |

Usa el `PyOS-v2.0.0.zip` de la entrega «lista para publicar» (el que trae `scripts/release/`),
no el anterior.

---

## Opción A — Windows (PowerShell + WSL2)

### 1. Preparar WSL2 (una vez)
```powershell
wsl --install -d Ubuntu          # si no lo tienes; reinicia si lo pide
wsl -- bash -lc "sudo apt update && sudo apt install -y build-essential nasm uuid-dev acpica-tools git python3 unzip mtools dosfstools gdisk qemu-utils qemu-system-x86 ovmf"
```

### 2. Claves
Déjalas donde las tengas (p. ej. un USB `E:\claves-pyos` con `root.key`, `recovery.key` y
`release.key`). El script las copia a una carpeta temporal dentro del disco de WSL con
permisos 700/600 y la borra (`shred`) al acabar, también si algo falla.

### 3. Construir, firmar y verificar
```powershell
cd C:\Users\oierp\Downloads
Get-FileHash .\PyOS-v2.0.0.zip -Algorithm SHA256      # compara con la suma de la entrega
Expand-Archive .\PyOS-v2.0.0.zip -DestinationPath .\pyos-src
powershell -ExecutionPolicy Bypass -File .\pyos-src\PyOS-v2.0.0\scripts\release\construir_release.ps1 `
    -Claves "E:\claves-pyos" -Zip ".\PyOS-v2.0.0.zip" -Salida "C:\Users\oierp\pyos-release\v2.0.0-oficial"
```
La primera vez descarga y compila edk2 (Python.efi con el parche de PyOS): necesita internet y
tarda. Termina con «Todo correcto» o con la lista de lo que falla.

### 4. Volver a verificar (cuando quieras, p. ej. justo antes de subir)
```powershell
powershell -ExecutionPolicy Bypass -File .\pyos-src\PyOS-v2.0.0\scripts\release\verificar_release.ps1 `
    -Carpeta "C:\Users\oierp\pyos-release\v2.0.0-oficial\publicar" -Version 2.0.0 `
    -Publicas "C:\Users\oierp\pyos-release\v2.0.0-oficial\claves_publicas.txt" `
    -Codigo ".\pyos-src\PyOS-v2.0.0"
```

### 5. Arrancar
```powershell
# QEMU + OVMF, dentro de WSL:
wsl -- bash -lc "cd /mnt/c/Users/oierp/Downloads/pyos-src/PyOS-v2.0.0 && gunzip -c /mnt/c/Users/oierp/pyos-release/v2.0.0-oficial/publicar/pyos-v2.0.0.img.gz > /tmp/pyos-v2.0.0.img && python3 scripts/validate_boot_qemu.py /tmp/pyos-v2.0.0.img ~/pyos-release/validacion-qemu-oficial"
# VirtualBox:
powershell -ExecutionPolicy Bypass -File .\pyos-src\PyOS-v2.0.0\tests\qa\vbox_validate.ps1 `
    -Vdi "C:\Users\oierp\pyos-release\v2.0.0-oficial\publicar\pyos-v2.0.0.vdi"
```
Dentro de PyOS, `uc estado` debe mostrar tu `key_id` de release (el de `claves_publicas.txt`).

---

## Opción B — Linux (o WSL2 a mano)

### 1. Preparar (una vez)
```bash
sudo apt update
sudo apt install -y build-essential nasm uuid-dev acpica-tools git python3 unzip mtools dosfstools gdisk qemu-utils qemu-system-x86 ovmf
```

### 2. Claves (en un disco con permisos de Linux; en WSL, NO bajo /mnt/c)
```bash
install -d -m 700 ~/pyos-claves
cp /RUTA/DE/TUS/CLAVES/{root,recovery,release}.key ~/pyos-claves/
chmod 600 ~/pyos-claves/*.key
```

### 3. Construir, firmar y verificar
```bash
mkdir -p ~/pyos-release && cd ~/pyos-release
cp /RUTA/PyOS-v2.0.0.zip . && sha256sum PyOS-v2.0.0.zip       # compara con la entrega
unzip -q PyOS-v2.0.0.zip && cd PyOS-v2.0.0
python3 scripts/release/construir_release.py --claves ~/pyos-claves \
    --salida ~/pyos-release/v2.0.0-oficial --zip ~/pyos-release/PyOS-v2.0.0.zip
```
Se para antes de construir nada si: la versión lleva `-dev`, el código no es el del `.zip`,
las claves están dentro del código o en `/mnt/...`, los permisos no son 700/600, falta una
clave, alguna es de desarrollo o `--salida` ya existe.

### 4. Volver a verificar
```bash
python3 scripts/release/verificar_release.py ~/pyos-release/v2.0.0-oficial/publicar \
    --version 2.0.0 --publicas ~/pyos-release/v2.0.0-oficial/claves_publicas.txt
```

### 5. Arrancar
```bash
gunzip -c ~/pyos-release/v2.0.0-oficial/publicar/pyos-v2.0.0.img.gz > /tmp/pyos-v2.0.0.img
python3 scripts/validate_boot_qemu.py /tmp/pyos-v2.0.0.img ~/pyos-release/validacion-qemu-oficial
```
Y `vbox_validate.ps1` con el `.vdi` en Windows (ver la opción A, paso 5).

### 6. Al terminar
```bash
shred -u ~/pyos-claves/*.key && rmdir ~/pyos-claves     # solo si el original está guardado fuera de línea
```

---

## Qué comprueba `verificar_release`

1. `SHA256SUMS` lista justo los 5 ficheros y todas las sumas coinciden.
2. El `.img.gz` descomprime a una imagen GPT con la partición EFI de PyOS.
3. `.vdi`, `.vhdx` y `.vmdk` tienen exactamente el mismo contenido que la `.img` (`qemu-img compare`).
4. Las anclas de confianza de los dos bootloaders y del kernel instalado son TUS claves raíz y
   de recuperación, y la build es de «publicación».
5. El almacén de claves del disco, reproducido desde esas anclas con la misma lógica que el
   kernel, da de alta TU clave de release para `stable`.
6. El manifiesto instalado está firmado por TU clave de release, verifica y es la 2.0.0 stable.
7. No hay ninguna clave de desarrollo (`*-dev`).
8. El `.zip` es de la 2.0.0 y no lleva `.key`, `build/` ni `__pycache__`.

Lo que no puede comprobar: que la imagen arranque. Eso es el paso 5.

## Guardar las claves

- `root.key` y `recovery.key`: fuera de línea y por separado. Solo hacen falta para dar de
  alta, rotar o revocar claves.
- `release.key`: firma cada versión. Si se pierde, las instalaciones no reciben más
  actualizaciones hasta que des de alta otra con `root.key`. Si se filtra, revócala con `root.key`.
