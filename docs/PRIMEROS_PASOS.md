# Primeros pasos con PyOS

Esta guía te lleva de la descarga a PyOS funcionando en una máquina virtual. Describe **PyOS
2.0.1**, la versión publicada. *English version: [GETTING_STARTED.md](GETTING_STARTED.md).*

- [1. Descargar y comprobar](#1-descargar-y-comprobar)
- [2. Crear la máquina virtual](#2-crear-la-máquina-virtual)
- [3. Primer arranque](#3-primer-arranque)
- [4. Primeras órdenes](#4-primeras-órdenes)
- [5. Actualizar](#5-actualizar)
- [6. Si algo falla](#6-si-algo-falla)

## 1. Descargar y comprobar

Desde la [última versión](https://github.com/Elmoderador/PyOS/releases/latest), descarga la
imagen de disco de tu hipervisor y `SHA256SUMS`:

| Hipervisor | Fichero |
|---|---|
| QEMU + OVMF | `pyos-v2.0.1.img.gz` (descomprímelo: `gunzip pyos-v2.0.1.img.gz`) |
| VirtualBox | `pyos-v2.0.1.vdi` |
| Hyper-V (generación 2) | `pyos-v2.0.1.vhdx` |
| VMware | `pyos-v2.0.1.vmdk` |

No hay ISO: PyOS necesita una partición FAT con escritura para guardar tus datos, así que se
arranca directamente la imagen de disco.

Comprueba la descarga con `SHA256SUMS`:

```bash
sha256sum -c SHA256SUMS --ignore-missing          # Linux, WSL, Git Bash
```
```powershell
Get-FileHash .\pyos-v2.0.1.vdi -Algorithm SHA256   # Windows: compárala con su línea de SHA256SUMS
```

## 2. Crear la máquina virtual

Todos los hipervisores necesitan **firmware UEFI** y el **arranque seguro desactivado** (el UEFI
Shell que arranca PyOS no está firmado).

### QEMU + OVMF

```bash
qemu-system-x86_64 -m 512 -bios /usr/share/ovmf/OVMF.fd \
    -drive file=pyos-v2.0.1.img,format=raw -nic user,model=e1000
```

La ruta de OVMF depende de la distribución (`/usr/share/ovmf/OVMF.fd` en Debian y Ubuntu). Es la
configuración que usan las pruebas automáticas de arranque y actualización del proyecto.

### VirtualBox

| Ajuste | Valor |
|---|---|
| Tipo | Other / Other/Unknown (64-bit) |
| Firmware | **Enable EFI** marcado |
| Procesadores / memoria | **1 CPU** (mira [si algo falla](#6-si-algo-falla)), 4096 MB |
| Pantalla | **VBoxSVGA**, 32 MB de vídeo |
| Teclado y ratón | **PS/2** |
| Disco | `pyos-v2.0.1.vdi` en un controlador **SATA (AHCI)** |
| Red | NAT, **Intel PRO/1000 MT Desktop (82540EM)** |
| Puerto serie (recomendado) | COM1 → «Raw File»: el registro de arranque de PyOS |

Lo mismo por PowerShell, con el `.vdi` en Descargas:

```powershell
$vb = "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe"
& $vb createvm --name PyOS --ostype Other_64 --register
& $vb modifyvm PyOS --memory 4096 --cpus 1 --firmware efi64 --ioapic on `
      --graphicscontroller vboxsvga --vram 32 --mouse ps2 --keyboard ps2 `
      --nic1 nat --nictype1 82540EM `
      --uart1 0x3F8 4 --uartmode1 file "$env:USERPROFILE\Desktop\pyos-serie.log"
& $vb storagectl PyOS --name SATA --add sata --controller IntelAhci
& $vb storageattach PyOS --storagectl SATA --port 0 --device 0 --type hdd --medium "$env:USERPROFILE\Downloads\pyos-v2.0.1.vdi"
& $vb startvm PyOS
```

### Hyper-V

Generación **2** → Seguridad → desmarca **Habilitar arranque seguro** → conecta
`pyos-v2.0.1.vhdx`. Hyper-V no tiene tarjeta e1000, así que ahí PyOS funciona sin red. Sin
validar por el proyecto.

### VMware

Otro → Other 64-bit, firmware **UEFI** sin arranque seguro, disco existente `pyos-v2.0.1.vmdk`.
Para la red, pon `ethernet0.virtualDev = "e1000"` en el `.vmx`. Sin validar por el proyecto.

## 3. Primer arranque

1. El logo del firmware y el UEFI Shell, con una cuenta atrás de 5 segundos (pulsa cualquier
   tecla para saltarla).
2. «Buscando PyOS…» y luego «PyOS: iniciando máquina sobre UEFI».
3. Durante un instante, los banners del Shell: es PyOS pidiéndole al firmware que suelte el
   teclado y el puerto serie.
4. La BIOS de PyOS y el **selector de arranque**. No arranca nada solo: elige con las flechas e
   Intro o con el número:
   - `1` **PyOS LOOK**, el escritorio gráfico
   - `2` **PyOS Term**, la consola
   - `3…` las distribuciones Linux que encuentre en otros discos, si hay
5. El bootloader comprueba el manifiesto firmado y el SHA-256 del kernel, arranca el kernel y
   llegas al escritorio LOOK o al prompt `root@pyos:/root#`.

La interfaz empieza en español. Para cambiar de idioma: `idioma <código>` en PyOS Term (por
ejemplo `idioma en`) o *Ajustes → Idioma* en LOOK; en *Ajustes* también se cambian el tema y la
distribución del teclado.

## 4. Primeras órdenes

En PyOS Term, o en la aplicación *Terminal* de LOOK:

```
help                   # lista de órdenes
pyos                   # estado del sistema: versión, memoria, disco, servicios
arcade                 # juegos: snake, tetris, pong, breakout, invaders, 2048, minas
hwinfo                 # hardware real: CPU, temporizador ACPI, bus PCI
forktest               # fork() real con copia de memoria
sandbox                # 10 intentos de escapar de la CPU virtual (todos bloqueados)
spin 5 &               # un bucle infinito: la shell sigue respondiendo
top                    # instrucciones ejecutadas por proceso
cat /proc/1/stack      # pila de llamadas de init dentro de la PVM
edit /root/hola.py     # escribe un programa (a, líneas, '.', wq) y luego: sh /root/hola.py
dev kbd us             # cambia la distribución de teclado
ping 10.0.2.2          # red (puerta de enlace de QEMU y del NAT de VirtualBox)
halt                   # apagar
```

| Tecla | Acción |
|---|---|
| Ctrl+C | Interrumpe el programa en primer plano |
| Ctrl+D | Fin de entrada (en la shell: apaga) |
| Ctrl+U | Borra la línea |
| Ctrl+Alt+Supr | Reinicio ordenado |

## 5. Actualizar

PyOS se actualiza con el **Update Center** (`uc`) usando dos conjuntos A/B: la versión nueva
arranca en prueba, se confirma sola cuando los servicios esenciales están sanos y, si no arranca
tres veces seguidas, la máquina vuelve a la versión anterior.

```
uc estado              # versión instalada, conjuntos A/B, política de actualización
uc buscar              # consulta las Releases de GitHub (necesita red)
uc instalar            # descarga, verifica y prepara la versión nueva
reboot                 # arranque de prueba de la versión nueva
uc historial           # qué ha pasado
```

Sin red, descarga `pyos-update-vU.P.S.ucb` de la versión e impórtalo:
`uc importar <fichero.ucb>`. Detalles y recuperación:
[INSTALAR_ACTUALIZAR_RECUPERAR.md](INSTALAR_ACTUALIZAR_RECUPERAR.md).

Una imagen de disco nueva empieza vacía: tus archivos se quedan en la imagen vieja.

## 6. Si algo falla

| Síntoma | Qué mirar |
|---|---|
| VirtualBox se para antes de PyOS (pantalla negra o error del firmware) | Usa **exactamente 1 CPU**. Con 2 o más, el firmware EFI de VirtualBox 7.2.4 puede caer antes de cargar nada; le pasa también a una VM vacía. |
| «Secure Boot violation» o no arranca nada | Desactiva el arranque seguro. |
| LOOK no arranca o el ratón no se mueve | VirtualBox: pantalla VBoxSVGA y ratón PS/2 (con VMSVGA o «tableta USB», LOOK puede no funcionar; PyOS Term sí). |
| Sin red | La tarjeta tiene que ser una Intel e1000 (familia 82540EM); mira [NET.md](NET.md). |
| VirtualBox dice que el UUID no coincide | Has sobrescrito un `.vdi` con otro del mismo nombre: guarda cada versión con su nombre. |
| Cualquier otra cosa | El registro del puerto serie (COM1) dice dónde se para el arranque. [Abre una incidencia](https://github.com/Elmoderador/PyOS/issues/new/choose) con él. |

Más detalle por hipervisor: [VM.md](VM.md). Lo que PyOS no puede hacer y por qué:
[LIMITATIONS.md](LIMITATIONS.md).
