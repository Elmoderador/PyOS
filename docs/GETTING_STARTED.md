# Getting started with PyOS

This guide takes you from the download to a running PyOS in a virtual machine. It describes
**PyOS 5.0.0**, the current release. *Versión en español: [PRIMEROS_PASOS.md](PRIMEROS_PASOS.md).*

- [1. Download and verify](#1-download-and-verify)
- [2. Create the virtual machine](#2-create-the-virtual-machine)
- [3. First boot](#3-first-boot)
- [4. First commands](#4-first-commands)
- [5. Updating](#5-updating)
- [6. Data encryption (experimental)](#6-data-encryption-experimental)
- [7. Troubleshooting](#7-troubleshooting)

## 1. Download and verify

From the [latest release](https://github.com/Elmoderador/PyOS/releases/latest), download the disk
image for your hypervisor and `SHA256SUMS`:

| Hypervisor | File |
|---|---|
| QEMU + OVMF | `pyos-v3.0.0.img.gz` (decompress it: `gunzip pyos-v3.0.0.img.gz`) |
| VirtualBox | `pyos-v3.0.0.vdi` |
| Hyper-V (Generation 2) | `pyos-v3.0.0.vhdx` |
| VMware | `pyos-v3.0.0.vmdk` |

There is no ISO: PyOS needs a writable FAT partition to keep your data, so you boot the disk
image directly.

Check the download against `SHA256SUMS`:

```bash
sha256sum -c SHA256SUMS --ignore-missing          # Linux, WSL, Git Bash
```
```powershell
Get-FileHash .\pyos-v3.0.0.vdi -Algorithm SHA256   # Windows: compare with the line in SHA256SUMS
```

## 2. Create the virtual machine

Every hypervisor needs **UEFI firmware** and **Secure Boot off** (the UEFI Shell that starts
PyOS is not signed).

### QEMU + OVMF

```bash
qemu-system-x86_64 -m 512 -bios /usr/share/ovmf/OVMF.fd \
    -drive file=pyos-v3.0.0.img,format=raw -nic user,model=e1000 -device virtio-rng-pci
```

The OVMF path depends on your distribution (`/usr/share/ovmf/OVMF.fd` on Debian and Ubuntu).
`-device virtio-rng-pci` gives the firmware a hardware entropy source (`EFI_RNG_PROTOCOL`); you only
need it to turn on the experimental data encryption (`-cpu max`, with RDRAND, works too). This is
the configuration the project's automated tests use.

### VirtualBox

| Setting | Value |
|---|---|
| Type | Other / Other/Unknown (64-bit) |
| Firmware | **Enable EFI** |
| Processors / memory | **1 CPU** (see [troubleshooting](#7-troubleshooting)), 4096 MB |
| Display | **VBoxSVGA**, 32 MB of video memory |
| Keyboard and mouse | **PS/2** |
| Disk | `pyos-v3.0.0.vdi` on a **SATA (AHCI)** controller |
| Network | NAT, **Intel PRO/1000 MT Desktop (82540EM)** |
| Serial port (recommended) | COM1 → "Raw File": PyOS's boot log |

The same from PowerShell, with the `.vdi` in your Downloads folder:

```powershell
$vb = "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe"
& $vb createvm --name PyOS --ostype Other_64 --register
& $vb modifyvm PyOS --memory 4096 --cpus 1 --firmware efi64 --ioapic on `
      --graphicscontroller vboxsvga --vram 32 --mouse ps2 --keyboard ps2 `
      --nic1 nat --nictype1 82540EM `
      --uart1 0x3F8 4 --uartmode1 file "$env:USERPROFILE\Desktop\pyos-serial.log"
& $vb storagectl PyOS --name SATA --add sata --controller IntelAhci
& $vb storageattach PyOS --storagectl SATA --port 0 --device 0 --type hdd --medium "$env:USERPROFILE\Downloads\pyos-v3.0.0.vdi"
& $vb startvm PyOS
```

### Hyper-V

Generation **2** → Security → untick **Enable Secure Boot** → attach `pyos-v3.0.0.vhdx`.
Hyper-V has no e1000 network card, so PyOS runs without network there. Not validated by the
project.

### VMware

Other → Other 64-bit, **UEFI** firmware without Secure Boot, existing disk `pyos-v3.0.0.vmdk`.
For networking, set `ethernet0.virtualDev = "e1000"` in the `.vmx` file. Not validated by the
project.

## 3. First boot

1. The firmware logo and the UEFI Shell, with a 5-second countdown (press any key to skip it).
2. "Buscando PyOS…" and then "PyOS: iniciando máquina sobre UEFI".
3. For an instant, the Shell's banners: that is PyOS asking the firmware to release the keyboard
   and the serial port.
4. The PyOS BIOS and the **boot selector**. Nothing boots on its own: choose with the arrow keys
   and Enter, or with the number:
   - `1` **PyOS LOOK**, the graphical desktop
   - `2` **PyOS Term**, the console
   - `3…` Linux distributions found on other disks, if any
5. The bootloader checks the signed manifest and the kernel's SHA-256 and the kernel starts.
6. **The first time**, PyOS asks you to create the administrator account: a name and a password
   of **at least 12 characters** (a phrase works: "my dog eats pizza"). If the disk has data from
   a 2.x in `/root`, it moves to that account. From then on, every boot asks for your user and
   password, and you get the LOOK desktop or your user's prompt.

What you run is **not** administrator: anything that changes the system is requested with
`elevar` (for example `elevar uc instalar`), which asks for an administrator's password on a
trusted screen. Ctrl+Alt+Del always brings up PyOS's own secure screen.

Since 5.0.0 a new install starts in English. Press **F4** on the first-account screen to pick
one of the 14 languages; later, type `idioma <code>` in PyOS Term (for example `idioma es-ES`; `idioma lista` shows them) or
use LOOK's *Control Center → Language*. Systems updated from 4.0.0 or earlier keep Spanish.

## 4. First commands

In PyOS Term, or in LOOK's *Terminal* app:

```
idioma en              # switch the interface to English
help                   # list of commands
pyos                   # system status: version, memory, disk, services
arcade                 # games: snake, tetris, pong, breakout, invaders, 2048, minas
hwinfo                 # real hardware: CPU, ACPI timer, PCI bus
forktest               # real fork() with memory copy
sandbox                # 10 attempts to escape the virtual CPU (all blocked)
spin 5 &               # an infinite loop: the shell keeps responding
top                    # instructions executed per process
cat /proc/1/stack      # init's call stack inside the PVM
edit hello.py          # write a program (a, lines, '.', wq), then: sh hello.py
usuarios yo            # your account, groups and capabilities
pysecurity             # security events (logins, elevations, denials)
dev kbd us             # switch the keyboard layout
ping 10.0.2.2          # network (QEMU and VirtualBox NAT gateway)
halt                   # power off
```

| Key | Action |
|---|---|
| Ctrl+C | Interrupt the foreground program |
| Ctrl+D | End of input (in the shell: power off) |
| Ctrl+U | Erase the line |
| Ctrl+Alt+Del | PyOS's secure screen: back, lock, log out, reboot or power off |

## 5. Updating

PyOS updates itself through the **Update Center** (`uc`) using A/B slots: the new version boots
on trial, confirms itself when the essential services are healthy, and if it fails to boot three
times the machine goes back to the previous version.

```
uc estado              # installed version, A/B slots, update policy
uc buscar              # check GitHub Releases (needs network)
elevar uc instalar     # download, verify and stage the new version (asks for the admin password)
reboot                 # trial boot of the new version
uc historial           # what happened
```

Without network, download `pyos-update-vU.P.S.ucb` from the release and import it:
`elevar uc importar <file.ucb>`. Details, recovery and a forgotten password:
[INSTALAR_ACTUALIZAR_RECUPERAR.md](INSTALAR_ACTUALIZAR_RECUPERAR.md) (Spanish).

A fresh disk image of a new version starts empty: your files stay on the old image.

### Updating from 2.0.1

3.0.0 is a major (U) version: 2.0.1's Update Center announces it but never installs it on its
own. In 2.0.1 (which has no accounts): `uc buscar`, `uc instalar`, `reboot`. The first boot of
3.0.0 is a trial: it asks you to create the administrator account (your `/root` files move to
it) and confirms itself if everything starts; otherwise the machine goes back to 2.0.1.

A machine updated this way keeps 2.0.1's `Python.efi` (the Update Center doesn't replace it),
which has no access to hardware entropy: it works normally, but **cannot turn on encryption**.
To use encryption, install 3.0.0 from the disk image.

## 6. Data encryption (experimental)

PyOS 3.0 can encrypt the data volume, but the encryption is **experimental, not validated and
optional**: it is PyOS's own construction, without external review or per-block authentication.
It makes a copy of the disk harder to read; do not use it as the only protection for sensitive
data. Specification and risks: [CIFRADO_VOLUMEN.md](CIFRADO_VOLUMEN.md) (Spanish).

```
usuarios cifrado       # state, and whether this machine can encrypt
usuarios cifrar        # turn it on (administrator; warns first, then shows a recovery key)
```

It needs a hardware entropy source (RDRAND or `EFI_RNG_PROTOCOL`); without one PyOS refuses
instead of creating a key that could be guessed. **Write down the recovery key**: it is shown
once. With the data encrypted, every boot asks for a password before mounting anything, and the
machine can no longer go back to a 2.x.

## 7. Troubleshooting

| Symptom | What to check |
|---|---|
| VirtualBox stops before PyOS (black screen or firmware error) | Use **exactly 1 CPU**. With 2 or more, VirtualBox 7.2.4's EFI firmware can crash before loading anything — it happens with an empty VM too. |
| "Secure Boot violation" or nothing boots | Turn Secure Boot off. |
| LOOK doesn't start or the mouse doesn't move | VirtualBox: VBoxSVGA display and PS/2 mouse (with VMSVGA or a USB tablet, LOOK may not work; PyOS Term does). |
| No network | The card must be an Intel e1000 (82540EM family); see [NET.md](NET.md) (Spanish). |
| `usuarios cifrar` refuses: no hardware entropy | The VM has neither RDRAND nor `EFI_RNG_PROTOCOL` (QEMU: add `-device virtio-rng-pci`), or the machine was updated from 2.0.1 (see above). |
| Forgot the password | [INSTALAR_ACTUALIZAR_RECUPERAR.md](INSTALAR_ACTUALIZAR_RECUPERAR.md) (Spanish): recovery with another administrator or the recovery key. |
| VirtualBox complains that the UUID doesn't match | You overwrote a `.vdi` with another of the same name: keep each version under its own name. |
| Anything else | The serial log (COM1) says where boot stops. [Open an issue](https://github.com/Elmoderador/PyOS/issues/new/choose) with it. |

More detail per hypervisor: [VM.md](VM.md) (Spanish). What PyOS can't do and why:
[LIMITATIONS.md](LIMITATIONS.md) (Spanish).
