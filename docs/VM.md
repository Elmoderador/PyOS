# PyOS en una máquina virtual (sin Linux)

Usa el **disco** que corresponda a tu hipervisor. No hay ISO: PyOS necesita una
partición FAT con escritura para guardar tus datos.

## VirtualBox (`pyos-uefi.vdi`)

> **Estado en la 2.0.0: SIN VALIDAR.** El entorno de desarrollo no puede ejecutar VirtualBox
> (sin VT-x/AMD-V). Un paquete de QA de la 2.0.0 que incluya el `.vdi` solo se da por preparado
> cuando `tests/qa/vbox_validate.ps1` lo ha superado (ver
> [`VALIDACION_ARRANQUE.md`](VALIDACION_ARRANQUE.md)). La 2.0.0-dev entregada el 2026-11-23 se
> quedó en negro en VirtualBox (informe final, §0).

Configuración de referencia del QA:

| Ajuste | Valor |
|---|---|
| Tipo | Other / Other/Unknown (64-bit) |
| Firmware | **Enable EFI** marcado |
| Procesadores / memoria | **1 CPU**, 4096 MB (con 2 o más, el firmware EFI de VirtualBox 7.2.4 puede caer con un #GP antes de llegar a PyOS: le pasa también a una VM vacía) |
| Pantalla | **VBoxSVGA**, 32 MB de vídeo |
| Teclado y ratón | **PS/2** |
| Disco | `pyos-uefi.vdi` en un controlador **SATA (AHCI)** |
| Red | NAT, **Intel PRO/1000 MT Desktop (82540EM)** |
| Puerto serie (recomendado) | COM1 → «Raw File» a un fichero: es el registro de arranque de PyOS; si algo falla, dice dónde se para |

Lo más sencillo es dejar que el kit la cree, arranque, compruebe los seis criterios y guarde
las evidencias:

```powershell
powershell -ExecutionPolicy Bypass -File tests\qa\vbox_validate.ps1 -Vdi "$env:USERPROFILE\Downloads\pyos-uefi.vdi"
```

A mano, por PowerShell (con el `.vdi` en Descargas):
```powershell
$vb = "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe"
& $vb createvm --name PyOS --ostype Other_64 --register
& $vb modifyvm PyOS --memory 4096 --cpus 1 --firmware efi64 --ioapic on `
      --graphicscontroller vboxsvga --vram 32 --mouse ps2 --keyboard ps2 `
      --nic1 nat --nictype1 82540EM `
      --uart1 0x3F8 4 --uartmode1 file "$env:USERPROFILE\Desktop\pyos-serie.log"
& $vb storagectl PyOS --name SATA --add sata --controller IntelAhci
& $vb storageattach PyOS --storagectl SATA --port 0 --device 0 --type hdd --medium "$env:USERPROFILE\Downloads\pyos-uefi.vdi"
& $vb startvm PyOS
```

Con VMSVGA o «tableta USB», LOOK puede no funcionar (PyOS Term sí). Red: ver [`NET.md`](NET.md).

### Actualizar a una versión nueva
Cada versión trae su propio disco (`pyos-vU.P.S.vdi`) con un UUID distinto. Con la VM apagada,
cambia el disco por el nuevo (en este ejemplo, la 1.1.0):
```powershell
& $vb storageattach PyOS --storagectl SATA --port 0 --device 0 --medium none
& $vb storageattach PyOS --storagectl SATA --port 0 --device 0 --type hdd --medium "$env:USERPROFILE\Downloads\pyos-v1.1.0.vdi"
```
Si VirtualBox se queja de que *el UUID no coincide con el registrado*, es porque has
sobrescrito un `.vdi` con otro del mismo nombre: guarda cada versión con su nombre propio
(o quita el viejo del gestor de medios: `& $vb closemedium disk "ruta\al.vdi"`).
El disco nuevo empieza limpio: tus archivos de la versión anterior siguen en el `.vdi` viejo.

## Hyper-V (`pyos-uefi.vhdx`)
> **Estado en la 2.0.0: SIN VALIDAR** (no disponible en el entorno de desarrollo). Generación 2 = UEFI; sin el adaptador e1000, PyOS arranca sin red.

Generación **2** → Seguridad → desmarca **Habilitar arranque seguro** → conecta el `.vhdx`.

## VMware (`pyos-uefi.vmdk`)
> **Estado en la 2.0.0: SIN VALIDAR** (no disponible en el entorno de desarrollo).

Otro → Other 64-bit, firmware **UEFI** sin Secure Boot, disco existente `.vmdk`.

## QEMU (`pyos-uefi.img`)
> **Estado en la 2.0.0: validado** con `scripts/validate_boot_qemu.py` (ver el paquete de QA).

```bash
qemu-system-x86_64 -m 512 -bios /usr/share/ovmf/OVMF.fd -drive file=pyos-v1.0.0.img,format=raw \
    -nic user,model=e1000
```

## Qué verás
1. El logo del firmware y el UEFI Shell, con una cuenta atrás de 5 segundos (pulsa
   cualquier tecla para saltarla).
2. "Buscando PyOS..." y luego "PyOS: iniciando máquina sobre UEFI".
3. Durante un instante, los banners del Shell: es PyOS pidiéndole al firmware que
   suelte el teclado y el puerto serie.
4. BIOS PyOS → **selector de arranque**. No arranca nada solo: elige con las flechas
   + Intro o con el número:
   - `1` PyOS LOOK, el entorno gráfico (ver [`LOOK.md`](LOOK.md))
   - `2` PyOS Term
   - `3…` las distribuciones Linux que encuentre en otros discos
5. bootloader (SHA-256 OK) → mensajes del kernel → logo → `root@pyos:/root#`.

## Añadir Linux (opcional)
Crea un segundo disco en la VM e instala en él Ubuntu, Arch o Kali **en modo UEFI**
(con la VM ya en EFI, el instalador lo hace solo). Deja el disco de PyOS como primero
en el orden de arranque. El selector mostrará la distribución; al elegirla arranca su
kernel Linux. Detalles y límites: [`ARCHITECTURE.md`](ARCHITECTURE.md).

VirtualBox, con la VM apagada:
```powershell
& $vb createmedium disk --filename "$env:USERPROFILE\VirtualBox VMs\PyOS\linux.vdi" --size 30000
& $vb storageattach PyOS --storagectl SATA --port 1 --device 0 --type hdd --medium "$env:USERPROFILE\VirtualBox VMs\PyOS\linux.vdi"
& $vb storageattach PyOS --storagectl SATA --port 2 --device 0 --type dvddrive --medium "$env:USERPROFILE\Downloads\ubuntu.iso"
```
Para instalar, arranca desde el DVD (F12 / tecla del menú de arranque de EFI o
pulsa una tecla en la cuenta atrás del Shell y escribe `exit` → Boot Manager). Al
terminar, quita el DVD.

## Teclas
| Tecla | Acción |
|---|---|
| Ctrl+C | Interrumpe el programa en primer plano |
| Ctrl+D | Fin de entrada (en la shell: apaga) |
| Ctrl+U | Borra la línea |
| Ctrl+Alt+Supr | Pantalla segura de PyOS (3.0): volver, bloquear, cerrar sesión, reiniciar o apagar |
| Máquina → **Apagado ACPI** (VirtualBox) | Apagado ordenado por el botón de encendido ACPI |

## Prueba rápida
```
arcade                 # menú de juegos: snake, tetris, pong, breakout, invaders, 2048, minas
help
pyos                   # estado del sistema
pkg install juegos     # instala juegos (y su dependencia extras): tresenraya, adivina
svc list               # servicios
dev kbd us             # cambia la distribución de teclado
hwinfo                 # hardware real: CPU, temporizador ACPI, bus PCI
forktest               # fork() real con copia de memoria
sigtest                # manejadores de señales de usuario
sandbox                # 10 intentos de escape de la CPU virtual
spin 5 &               # bucle infinito: la shell sigue respondiendo
top                    # instrucciones ejecutadas por proceso
cat /proc/1/stack      # pila de llamadas de init dentro de la PVM
edit /root/hola.py     # escribe un programa (a, líneas, '.', wq) y ejecútalo: sh /root/hola.py
halt
```
Lo que guardes en `/root` o `/home` sigue ahí en el siguiente arranque.
