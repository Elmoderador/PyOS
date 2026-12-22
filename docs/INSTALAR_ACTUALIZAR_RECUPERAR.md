# PyOS 2.0, 3.0 y 4.0 — Instalar, actualizar y recuperar

Procedimiento completo para el propietario y para quien pruebe la versión (QA). Todo lo que
aquí aparece está implementado y cubierto por las pruebas que se citan; lo que no se ha podido
probar en este entorno está marcado como **sin probar aquí**.

## 0b. PyOS 4.0.0: lo que cambia aquí

- **Instalación nueva**: igual que la 3.0 (primer arranque → cuenta de administrador). Nuevo
  en el escritorio: el Control Center (**Alt+C**).
- **Actualizar desde la 3.1.0.** La 4.0.0 es una versión U: el Update Center de la 3.1.0 la
  anuncia pero no la instala solo. En la 3.1.0: `uc buscar`, `elevar uc instalar` (o
  `elevar uc importar <.ucb>`) y `reboot`. El primer arranque es de prueba; si `netd` y los
  demás servicios esenciales van bien, se confirma solo; si no, vuelve a la 3.1.0 con los datos
  intactos. Probado con el código publicado de la 3.1.0 en la máquina emulada
  (`tests/test_migracion_400.py`, también con un fallo forzado). **Desde la 3.0.0: sin probar**
  (actualiza antes a la 3.1.0). En QEMU/VirtualBox con imágenes firmadas: **sin probar aquí**
  (`docs/PUBLICAR_4.0.0.md`, paso 3).
- **Volver a la 3.1.0**: `elevar uc volver` y `reboot`, o «PyOS (versión anterior)» en el
  selector. Los ficheros nuevos de la 4.0 (`/etc/pyos/apps.policy`, `quotas`, `pkgkeys`,
  `repos`, `firewall.rules` y `state/kcfs.*` en la ESP) los ignora la 3.1.0.
- **Si la 4.0.0 entra en pánico**: la pantalla de KCFS lo dice; al arrancar otra vez,
  `cat /proc/kcfs` muestra el informe guardado en la ESP.
- **Hardware físico**: sin probar. Guía y lista de comprobación: `docs/qa/HARDWARE_4.0.0.md`.

## 0. PyOS 3.0.0: lo que cambia aquí

- **Primer arranque.** PyOS pide crear la cuenta de administrador: nombre y una contraseña de
  **12 caracteres como mínimo** (vale una frase: «mi perro come pizza»). Si `/root` tiene datos
  de una 2.x, pasan a esa cuenta. Desde entonces cada arranque pide usuario y contraseña, y lo
  que cambia el sistema se pide con `elevar` (p. ej. `elevar uc instalar`).
  5.0.0: en esa pantalla, **F4** elige el idioma del sistema y **F3** muestra u oculta la
  contraseña; el inicio de sesión propone el último usuario que entró (Intro lo acepta).
- **Cifrado: opcional y EXPERIMENTAL.** No se activa solo. Para activarlo:
  `usuarios cifrar` (pide la contraseña de un administrador tras un aviso) y apunta la clave de
  recuperación que enseña. Necesita entropía de hardware (RDRAND o `EFI_RNG_PROTOCOL`; ver el
  README): sin ella se niega. `usuarios cifrado` dice el estado. No está validado: no es la
  única protección para datos sensibles (`docs/CIFRADO_VOLUMEN.md`).
- **Actualizar desde la 2.0.1.** La 3.0.0 es una versión U: el Update Center de la 2.0.1 la
  anuncia pero nunca la instala solo (`uc.tipos` por defecto es `S,P`). En la 2.0.1:
  `uc buscar`, `uc instalar` (o `uc importar` con el `.ucb`) y `reboot`. El primer arranque de
  la 3.0.0 es de prueba: crea la cuenta de administrador (tus datos de `/root` pasan a ella) y,
  si los servicios esenciales van bien, se confirma solo; si no, vuelve a la 2.0.1.
  Probado con el código publicado de la 2.0.1 (`tests/test_compat_201.py`, máquina emulada).
  **Límite:** el Update Center no cambia `\EFI\Tools\Python.efi`, así que un equipo
  actualizado sigue con el de la 2.0.1, que no tiene entropía de hardware: funciona igual
  (`tests/uefi_python_antiguo.py`, QEMU+OVMF), pero **no puede activar el cifrado**. Para
  cifrar, instala la 3.0.0 desde la imagen. (Copiar a mano el Python.efi de la 3.0.0 a un
  equipo actualizado: **sin probar aquí**.)
- **Con los datos cifrados no se vuelve a una 2.x** (`uc volver` se niega): la 2.x no sabría
  abrirlos.

## 1. Qué hay en un disco de PyOS 2.0

```
Disco UEFI (GPT)                             \pyos\disk.img (dentro de la partición EFI)
└─ Partición EFI (FAT32)                     ├─ LBA 0 y 63   registro de arranque v2 (doble)
   ├─ EFI\BOOT\BOOTX64.EFI  Shell de edk2    ├─ LBA 1–62     almacén de claves (doble, firmado)
   ├─ EFI\Tools\Python.efi  CPython 3.6.8    ├─ LBA 64 / 4160 conjuntos A y B: manifiesto firmado + kernel
   ├─ startup.nsh                            ├─ LBA 8192…    volumen de SISTEMA A y B (16 MiB c/u,
   └─ pyos\                                  │               solo lectura, verificado con dm-verity)
      ├─ start.py, pyos\boot\stage1.py       └─ resto        volumen de DATOS (PyFS): /, /root, /etc,
      │      etapa 1 fija (D13)                              /var, /usr/local
      ├─ boot\A, boot\B   bootloader.zip (copias A/B)
      ├─ state\boot.0/1   estado de la etapa 1 (doble)
      └─ disk.img
```

`/bin`, `/sbin`, `/lib` y `/usr` vienen del volumen de sistema del conjunto que arrancó y no se
pueden modificar (EROFS). Lo que instale el usuario va a `/usr/local` (`pkg` lo hace solo).

## 2. Instalación nueva

1. Usa el disco de la Release para tu hipervisor (`pyos-uefi.vdi`, `.vhdx`, `.vmdk` o `.img`).
   Los pasos de VirtualBox, Hyper-V, VMware y QEMU están en [`VM.md`](VM.md); en todos hay que
   activar **EFI**.
2. Primer arranque: el selector ofrece PyOS LOOK y PyOS Term. El sistema arranca el conjunto A
   (2.0.0, estado *buena*).
3. Comprueba la instalación: `uc estado` (versión, conjuntos, claves) y `diag` (verificación del
   volumen de sistema y del arranque).

Construir el disco desde el código (desarrollo, con claves de prueba desechables):

```sh
python3 -m pyos.tools.mkuefi build/uefi          # compila Python.efi la primera vez (edk2)
```

Un disco de **publicación** exige las claves del propietario (decisión E6): `mkuefi --release`
se niega a construir sin ellas. Ver §6.

## 3. Migrar desde PyOS 1.x (decisión D5)

PyOS 2.0 no arranca un disco 1.x (el bootloader lo detecta y lo dice). Se instala un disco 2.0
nuevo y se copian los datos del usuario con la herramienta `migrate`, en el equipo anfitrión,
con las dos máquinas virtuales **apagadas**:

```sh
# 1. Discos en bruto (si son .vdi/.vhdx/.vmdk):
qemu-img convert -O raw pyos-v1.0.2.vdi v1.img
qemu-img convert -O raw pyos-uefi.vdi   v2.img
# 2. Ver qué se copiaría, sin escribir nada:
python3 -m pyos migrate v1.img v2.img --simular
# 3. Copiar:
python3 -m pyos migrate v1.img v2.img
# 4. Volver al formato del hipervisor y usar v2 como disco de la VM:
qemu-img convert -O vdi v2.img pyos-2.0-migrado.vdi
```

- El disco 1.x **solo se lee** (se abre en modo lectura y su sistema de archivos se monta de
  solo lectura); la prueba `test_migrate` comprueba que su SHA-256 no cambia.
- Se copian `/root` y `/etc`. Las unidades de los servicios de sistema (`/etc/svc/ucd.svc`,
  etc.) se quedan las de la 2.0; `/etc/svc/enabled` se fusiona.
- Los programas y paquetes instalados en 1.x no se copian (en 2.0 van a `/usr/local`): la
  herramienta los lista para reinstalarlos con `pkg install`.
- Acepta tanto la imagen interna (`disk.img`) como el disco UEFI completo en bruto (necesita
  `mtools`).

## 4. Actualizar (Update Center)

Cada actualización es un conjunto completo (kernel + sistema + bootloader) firmado con Ed25519.
Se escribe en el conjunto que **no** está en uso; el que funciona no se toca hasta que la versión
nueva se confirma.

### 4.1 Con red (vía en línea, D3)

```
uc buscar        consulta las Releases de GitHub (Elmoderador/PyOS) y muestra la candidata
uc descargar     descarga sus assets a /var/lib/uc/cache (se reanuda si se corta)
uc instalar      descarga si hace falta, instala y la deja EN PRUEBA
reboot
```

- Solo se ofrecen Releases publicadas (ni borradores ni prereleases) con etiqueta `vU.P.S`
  más nueva que la instalada (T-UC-10).
- Antes de descargar nada grande, el manifiesto se verifica con las claves del sistema. Lo que
  manda es esa firma: TLS (1.3, en Python puro) solo protege la consulta (UC-23).
- La política automática la decide `conf`: `uc.auto = no | avisar | descargar | instalar`
  (por defecto `descargar`) y `uc.tipos = S,P` (qué tipos de cambio puede instalar solo). Nunca
  reinicia por su cuenta (UC-43): avisa de que hay que reiniciar.
- 3.0: una versión puede traer varios tipos a la vez (`type: P+S`). Con `uc.tipos = S` se
  instala sola toda versión que traiga S aunque traiga también P (una corrección de seguridad
  no queda bloqueada por los arreglos que la acompañan); una que traiga U nunca va sola si U no
  está en `uc.tipos`, aunque traiga S (el aviso dice que trae seguridad).
- GitHub limita las consultas sin autenticar; si responde 403/429, UC espera el plazo que
  indica antes de volver a consultar.

**Sin probar aquí:** la consulta a `api.github.com` real. El entorno de desarrollo sale a
Internet por un proxy que intercepta TLS, así que la prueba de extremo a extremo se hizo contra
un servidor OpenSSL local que imita la API (`tests/test_uc_online.py`). Hay que repetir
`uc buscar` en el QA con red real (§7).

### 4.2 Sin red (vía local)

Descarga `pyos-update-vX.Y.Z.ucb` de la Release, cópialo al disco de PyOS (o pásalo por la red
con `wget`/`nc`) y:

```
uc importar /root/pyos-update-v2.0.1.ucb     (o: cat paquete.ucb | uc importar -)
reboot
```

### 4.3 Qué pasa al reiniciar

1. El bootloader arranca el conjunto nuevo en **prueba** (3 intentos).
2. `init` lo confirma cuando los servicios esenciales (`eventd`, `confd`, `ucd`) llevan
   `uc.stable` segundos sanos (60 por defecto) — un servicio que arranca pero no responde no
   cuenta como sano (T-UC-7).
3. Si no se confirma (pánico, servicio caído o colgado, nada responde), el *watchdog* del kernel
   reinicia (`uc.watchdog`, 600 s por defecto); al agotarse los intentos el bootloader vuelve
   solo a la versión anterior y `init` restaura la copia de `/etc` (D16).

## 5. Volver atrás y recuperar

| Situación | Qué hacer | Prueba |
|---|---|---|
| La versión nueva funciona pero no te gusta | `uc volver` y `reboot` | T-UC-11 |
| `ucd` no responde o está parado | `uc volver` usa `uc-lite` directamente (syscall `update_rollback`) | T-UC-7, T-UC-32 |
| El sistema no llega a la shell | En el selector de arranque, entrada **«PyOS (versión anterior)»** | T-UC-32 |
| La versión nueva no arranca | Nada: tras 3 intentos vuelve sola; si se cuelga, el watchdog reinicia | T-UC-5, 6, 24 |
| Corte de luz durante la actualización | Nada: cada escritura es atómica o se repite (registro y estado dobles) | T-UC-4, 23 |
| El volumen de datos está dañado | Con la VM apagada: `python3 -m pyos fsck disk.img` | `test_fsck` |
| Las dos copias del bootloader están dañadas | La etapa 1 lo dice; reinstala el disco y usa `migrate` desde una copia | T-UC-23 |

`uc historial` muestra todas las actualizaciones, confirmaciones y vueltas atrás.

## 6. Publicar una versión (solo el propietario)

Se hace en el equipo del propietario, nunca en PyOS ni en un asistente. Ninguna herramienta de
este repositorio sube nada.

```sh
python3 -m pyos.tools.release keygen ~/pyos-claves          # una vez; guárdalas fuera de línea
python3 -m pyos.tools.release pubkeys ~/pyos-claves         # claves públicas (anclas del bootloader)
python3 -m pyos.tools.release image ~/pyos-claves pyos.img  # disco de instalación con esas claves
python3 -m pyos.tools.release build ~/pyos-claves out --version 2.0.1 --change P
```

`build` genera los assets de la Release: kernel, sistema (en partes de 4 MiB si hace falta),
bootloader, `uc-manifest-vX` y su `.sig`, los registros de claves `keyrec-N` (+ `.sig`), el
changelog, `SHA256SUMS` y el paquete `.ucb` para la vía sin red. Se suben a mano a una Release
`vX.Y.Z` (ni borrador ni prerelease para que UC la ofrezca).

## 7. Lista de comprobación del QA

1. Instalar en VirtualBox y Hyper-V con `tests/qa/vm_matrix.ps1` (T-UC-15, E3).
2. `uc estado`, `diag`, `svc list`, `monitor`, LOOK (ventanas, escritorios Alt+1..4, lanzador
   Alt+L, Monitor, Diagnóstico, Actualizaciones, Avisos, Editor, Explorador).
3. Con red real: `uc buscar` contra GitHub (sin Release 2.x publicada debe decir «al día»).
4. Actualización 2.0.0 → 2.0.1 con un `.ucb` de prueba: `uc importar`, `reboot`, confirmación,
   `uc volver`, `reboot`.
5. Elegir «versión anterior» en el selector de arranque.
6. `migrate` desde un disco 1.0.2 real del propietario.
