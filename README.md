<p align="center">
  <img src="docs/media/brand/pyos-banner.svg" alt="PyOS — an operating system written in Python that boots on bare UEFI firmware" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Elmoderador/PyOS/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/Elmoderador/PyOS?label=release"></a>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/github/license/Elmoderador/PyOS"></a>
  <a href="https://github.com/Elmoderador/PyOS/actions/workflows/codeql.yml"><img alt="CodeQL" src="https://github.com/Elmoderador/PyOS/actions/workflows/codeql.yml/badge.svg"></a>
  <a href="https://github.com/Elmoderador/PyOS/actions/workflows/docs.yml"><img alt="Docs links" src="https://github.com/Elmoderador/PyOS/actions/workflows/docs.yml/badge.svg"></a>
</p>

<p align="center">
  <a href="https://github.com/Elmoderador/PyOS/releases/latest"><b>Download</b></a> ·
  <a href="docs/GETTING_STARTED.md"><b>Getting started</b></a> ·
  <a href="docs/README.md">Documentation</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="SECURITY.md">Security</a> ·
  <a href="https://github.com/Elmoderador/PyOS/discussions">Discussions</a> ·
  <a href="README.es.md">Español</a>
</p>

> [!NOTE]
> **Built with AI, and said up front.** Most of PyOS's code and documentation was written by
> Claude, Anthropic's AI model, working under my direction. I set the goals and the project's
> rules (everything in Python, nothing faked), made the design, security and release decisions,
> and decided what got published. I don't present AI-written code as hand-written. What backs the
> project up can be checked: more than 600 automated tests, a security report for every security
> release, and a [document listing what doesn't work](docs/LIMITATIONS.md). Questions about how
> anything works are welcome in [Discussions](https://github.com/Elmoderador/PyOS/discussions).

**PyOS** is an experimental operating system whose kernel is written in **Python**. It boots in
a virtual machine with **no Linux or any other operating system underneath**: just the
machine's UEFI firmware, a UEFI build of CPython 3.6.8, and PyOS.

User programs don't run on the host interpreter: PyOS compiles them to the instruction set of
its own virtual CPU (the **PVM**), so the kernel can preempt any program after N instructions,
isolate it, and give it a real `fork()`. On top of that there is a disk file system, drivers for
real (virtual) hardware, a TCP/IP stack, a graphical desktop, user accounts with permissions,
and signed A/B updates — all in Python.

> **Status:** experimental and educational. Version **5.0.0** is the current release. PyOS runs
> in virtual machines; it has not been tested on physical hardware. Limitations are documented,
> not hidden: see [what works and what doesn't](#what-works-today).

<p align="center">
  <img src="docs/media/pyos-look-lanzador-monitor.gif" alt="The PyOS LOOK desktop: the launcher opens the Monitor app, which lists memory, volumes, services and live PVM processes" width="85%">
  <br><sub>PyOS 2.0 LOOK desktop in QEMU + OVMF: the launcher opens the Monitor, which lists the PVM processes (real capture).</sub>
</p>

## Contents

- [Why PyOS is different](#why-pyos-is-different)
- [Try it in 3 steps](#try-it-in-3-steps)
- [Requirements and compatibility](#requirements-and-compatibility)
- [How it works](#how-it-works)
- [What works today](#what-works-today)
- [Screenshots](#screenshots)
- [Security and threat model](#security-and-threat-model)
- [Source code and development](#source-code-and-development)
- [Documentation](#documentation)
- [Contributing and community](#contributing-and-community)
- [License and acknowledgements](#license-and-acknowledgements)

## Why PyOS is different

- **No host OS.** The UEFI firmware loads a UEFI Shell, the Shell loads `Python.efi`, and from
  there everything — boot selector, bootloader, kernel, drivers, desktop — is PyOS's Python code.
- **Its own virtual CPU.** Programs are compiled to the PVM instruction set and executed by the
  kernel with explicit frames: exact preemption (even `while True: pass`), syscalls as real
  traps, opaque objects, no `import` in user programs. `sandbox` tries 10 escape routes; all
  are blocked.
- **Real kernel concepts, readable code.** Two-level paging with page tables in physical RAM,
  demand paging, `fork`/`exec`/`waitpid`, signals with user handlers, a VFS with an on-disk file
  system (PyFS), pipes and `/proc`.
- **Python drivers for virtual hardware.** PS/2 keyboard and mouse, 16550 UART, ACPI PM timer
  and power button, PCI enumeration, Intel e1000 network card with DMA rings, and the
  framebuffer.
- **Accounts and a trusted path.** Since 3.0: user accounts, Unix-style permissions and groups,
  services that don't run as root, and elevation (`elevar`) that asks for an administrator's
  password on a screen no other process can read. Ctrl+Alt+Del is caught by the kernel, never
  by a program, and brings up PyOS's own secure screen (physical PS/2 keyboard).
- **Signed A/B updates.** The Update Center verifies an Ed25519-signed manifest and every
  component before staging it in the inactive slot; a failed boot rolls back on its own. A
  security fix is never hidden, even when it ships together with other changes.
- **Honest about limits.** Every release documents what is implemented, what is experimental
  and what is impossible with this architecture, and why.

## Try it in 3 steps

1. **Download** the disk image for your hypervisor from the
   [latest release](https://github.com/Elmoderador/PyOS/releases/latest) (`pyos-v5.0.0.vdi`,
   `.vhdx`, `.vmdk` or `.img.gz`) and check it against `SHA256SUMS`.
2. **Create a UEFI virtual machine** with **Secure Boot off** and attach the image as its disk
   (VirtualBox: EFI enabled and **1 CPU**).
3. **Boot it**, choose `1` (PyOS LOOK, the desktop) or `2` (PyOS Term, the console) in the boot
   selector, and create the administrator account (password of at least 12 characters).
   Since 5.0.0, PyOS is in English until you choose another language: press **F4** on that
   screen to pick one of the 14. The boot menu follows the system language from the next boot.

Step-by-step instructions for each hypervisor, first commands and updating:
**[docs/GETTING_STARTED.md](docs/GETTING_STARTED.md)**.

QEMU, for example:

```bash
gunzip pyos-v5.0.0.img.gz
qemu-system-x86_64 -m 512 -bios /usr/share/ovmf/OVMF.fd \
    -drive file=pyos-v5.0.0.img,format=raw -nic user,model=e1000 -device virtio-rng-pci
```

## Requirements and compatibility

| Requirement | |
|---|---|
| Architecture | x86-64 virtual machine with **UEFI** firmware |
| Secure Boot | **Off** (the UEFI Shell is not signed) |
| CPUs | 1 is enough; on **VirtualBox use exactly 1** (with 2 or more, VirtualBox 7.2.4's own EFI firmware can crash before PyOS loads) |
| Network | Intel e1000 (82540EM family) — optional; without it PyOS runs with loopback only |
| Display and input | Framebuffer (GOP) for LOOK; PS/2 keyboard and mouse |
| Hardware entropy | RDRAND or `EFI_RNG_PROTOCOL` — only needed to turn on the experimental data encryption (QEMU: `-device virtio-rng-pci` or `-cpu max`) |

| Hypervisor | File | Notes | Coverage |
|---|---|---|---|
| QEMU + OVMF | `pyos-vU.P.S.img.gz` | `-nic user,model=e1000` for networking | Automated boot, update, encryption and power-cut tests |
| VirtualBox | `pyos-vU.P.S.vdi` | EFI on, 1 CPU, VBoxSVGA, PS/2 mouse, NAT with *Intel PRO/1000 MT Desktop* | Manual |
| Hyper-V (Gen 2) | `pyos-vU.P.S.vhdx` | Secure Boot off; no e1000, so **no network** | Not validated |
| VMware | `pyos-vU.P.S.vmdk` | UEFI, no Secure Boot, `ethernet0.virtualDev = "e1000"` | Not validated |

Physical hardware: not tested.

## How it works

```mermaid
flowchart LR
    FW["UEFI firmware<br/>+ UEFI Shell"] --> PE["Python.efi<br/>CPython 3.6.8"] --> ST["start.py · HAL<br/>PyOS BIOS"] --> SEL{"Boot<br/>selector"}
    SEL -->|"1 LOOK<br/>2 Term"| BL["Bootloader<br/>signature +<br/>SHA-256"] --> K["PyOS<br/>kernel"] --> P["PVM<br/>processes"]
    SEL -->|"3+ Linux"| LX["Distro's EFI loader<br/>→ real Linux kernel"]
```

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 520}}}%%
flowchart TB
    U["<b>User space: PVM processes</b><br/>init · svcd and services · sh and PyOS Term tools · LOOK desktop and apps · uc"]
    K["<b>PyOS kernel</b> (Python)<br/>scheduler and PVM CPU · paging and VMAs · VFS, PyFS, procfs, pipes · TCP/IP · A/B updates"]
    H["<b>Hardware abstraction layer</b> (Python drivers)<br/>PS/2 keyboard and mouse · UART 16550 · ACPI · PCI · e1000 · framebuffer"]
    F["<b>UEFI firmware</b><br/>text console · FAT volume holding disk.img · reset and power-off"]
    U -->|"syscalls (trap 0x80)"| K --> H --> F
```

The firmware is used for only three things: the text console, the FAT file system that holds
PyOS's `disk.img`, and the final reboot or power-off — much as DOS used the BIOS. The same
kernel also runs **hosted** on a normal Python (tested on 3.6 and 3.13) with an emulated HAL, which is how
the test suite and development work; on a Linux host, `--linux` lets PVM processes start real
Linux processes (`lx`).

`Python.efi` and the UEFI Shell are built from TianoCore's official sources
([edk2](https://github.com/tianocore/edk2), [edk2-libc](https://github.com/tianocore/edk2-libc)).
PyOS applies two small patches to `edk2-libc`'s `edk2module.c`: `0001` fixes argument sizes and
`0002` (3.0) exposes RDRAND and `EFI_RNG_PROTOCOL`, the hardware entropy needed to create keys.
They contain no cryptography and no logic of their own; there is no other C, C++, Rust or
assembly in the project.

Full description: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (in Spanish).

## What works today

| Area | Status in 3.0.0 |
|---|---|
| UEFI boot with no host OS, boot selector, Linux chainload from the selector | ✅ Implemented |
| Kernel: paging, demand paging, `mmap`/`mprotect`, preemptive scheduler, `fork`/`exec`/signals | ✅ Implemented |
| PVM virtual CPU and compiler (functions, closures, generators, classes, `try`/`with`, comprehensions, f-strings) | ✅ Implemented; checked against CPython 3.6 and 3.13 |
| CPU and memory quotas per process (`ulimit -t` / `ulimit -m`) | ✅ Implemented (memory is checked between time slices, not to the byte) |
| PyFS on-disk file system, VFS, devfs, procfs, pipes | ✅ Implemented |
| Drivers: PS/2, UART, ACPI, PCI, e1000, framebuffer | ✅ Implemented (polling, not hardware interrupts) |
| TCP/IP: ARP, IPv4, ICMP, UDP, TCP, DHCP, DNS; `wget`, `nc`, `ping`, `httpd` | ✅ Implemented |
| PyOS LOOK desktop: windows, taskbar, apps, themes, high contrast | ✅ Implemented and tested in QEMU + OVMF; other hypervisors not covered by automated tests |
| User accounts, login, Unix-style permissions and groups (`usuarios`, `chmod`, `chgrp`) | ✅ Implemented (new in 3.0) |
| Elevation with a trusted prompt (`elevar`), Ctrl+Alt+Del as secure attention key, services with their own users | ✅ Implemented (new in 3.0) |
| PySecurity: security events in `pysecurity` and LOOK's *Seguridad* window | ✅ Implemented (new in 3.0) |
| PyOS Term: shell with pipes and jobs, 64 programs in `/bin`, games | ✅ Implemented |
| Packages (`pkg`) and services (`svc`) | ✅ Implemented; package repository is **local** |
| Update Center: signed manifest, A/B slots, verity, automatic rollback, anti-rollback, timestamp seal, several change types at once (`P+S`) | ✅ Implemented |
| Data volume encryption (`usuarios cifrar`) | 🧪 **Experimental, not validated, opt-in.** PyOS's own construction, no external review, no per-block authentication; needs hardware entropy. Not a protection for sensitive data ([spec and risks](docs/CIFRADO_VOLUMEN.md)) |
| Interface languages: Spanish, English, Catalan, Basque, Galician, French, German, Italian, Portuguese | ✅ Implemented |
| Linux processes from PyOS (`lx`) | 🧪 Only when PyOS runs **hosted** on Linux with `--linux` |
| Native VMware SVGA II display path | 🧪 Written, not tested |
| Colour in the firmware text console | ❌ Monochrome (Python has no access to `SetAttribute`) |
| Secure Boot, USB, multiple CPUs, running Linux binaries natively | ❌ Not supported ([why](docs/ARCHITECTURE.md#4-limitaciones-reales-no-se-fingen)) |

Design decisions and the remaining limits: [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

## Screenshots

Real captures of the VM screen with the PyOS **2.0.0** UEFI image in QEMU 8.2 + OVMF (TCG emulation,
no KVM): 3.0 looks the same, plus the login and the trusted prompts. Nothing is simulated or
retouched; waits were trimmed and frames captured mid-repaint were removed. The interface is in
Spanish (English is one of the available languages).

| Boot: from the UEFI firmware to LOOK | LOOK: virtual desktops and file explorer |
|---|---|
| ![PyOS booting from the UEFI firmware to the LOOK desktop](docs/media/pyos-arranque-hasta-look.gif) | ![LOOK virtual desktops and file explorer](docs/media/pyos-look-escritorios-explorador.gif) |

<details>
<summary><b>More: terminal, PyOS Term, games and the Update Center</b></summary>

**LOOK terminal** running `uc estado`: installed version, A/B slots and update policy.

![LOOK terminal running uc estado](docs/media/pyos-look-terminal.gif)

**PyOS Term:** `uc estado`, `svc list` and `monitor` in the firmware console.

![Administration from PyOS Term](docs/media/pyos-term-administracion.gif)

**Games:** full-screen `tetris` in the firmware console.

![Tetris in PyOS Term](docs/media/pyos-term-tetris.gif)

**Update Center:** `uc importar` of a 2.0.1 test package signed with a development key, reboot,
trial boot in the other slot, automatic confirmation and `uc historial`.

![A/B update with the Update Center](docs/media/pyos-update-center.gif)

</details>

## Security and threat model

PyOS is a research and teaching project. It is **not** meant to protect sensitive data, and the
cryptography is pure Python and not constant-time. Within that scope, these are the boundaries
it does defend, and that count as vulnerabilities if broken:

- **Accounts and permissions (3.0):** a process acts with its account's uid and only the
  capabilities it holds; getting more requires an administrator's password on the trusted
  prompt; one session can't read another's keyboard or files it has no permission for.
- **The PVM sandbox:** a user program must not run host Python, read or write kernel memory, or
  starve the scheduler.
- **The kernel against the network:** malformed packets must not crash it.
- **The update chain:** nothing unsigned by a key in the device's key store may be installed or
  booted; an interrupted update must leave a bootable slot; a machine detects a server that hides
  a newer version, provided it serves the timestamp seal.

What is **not** a security guarantee: the **data encryption** is experimental and not validated
(see [docs/CIFRADO_VOLUMEN.md](docs/CIFRADO_VOLUMEN.md)). Known limits (LOOK apps share the LOOK
process, some system services still run as uid 0, a server can still withhold updates entirely,
…) are listed in [SECURITY.md](SECURITY.md) and in the security model,
[docs/SEGURIDAD_3.0.md](docs/SEGURIDAD_3.0.md). Each security release ships a report that runs
the same attacks against the previous and the new version: [docs/security](docs/security/); the
3.0.0 audit is in [docs/qa/AUDITORIA_3.0.0.md](docs/qa/AUDITORIA_3.0.0.md).

Report vulnerabilities privately through
[GitHub private vulnerability reporting](https://github.com/Elmoderador/PyOS/security/advisories/new).

## Source code and development

Everything is in this repository: the kernel ([`pyos/kernel`](pyos/kernel)), the PVM
([`pyos/vm`](pyos/vm)), the drivers and HAL ([`pyos/hal`](pyos/hal)), the boot chain
([`pyos/boot`](pyos/boot)), the userland and LOOK ([`pyos/userland`](pyos/userland),
[`pyos/packages`](pyos/packages)), the build tools ([`pyos/tools`](pyos/tools)) and the test
suite ([`tests`](tests)). `main` holds the code of the latest release; each release also ships it
as `PyOS-vU.P.S.zip`.

With Python 3.6 or newer (the project tests 3.6 and 3.13), no VM needed:

```bash
python -m pyos mkimage pyos.img && python -m pyos run pyos.img   # emulated machine
python -m pyos run pyos.img --linux        # on a Linux host: enables 'lx' (real Linux processes)
python -m pytest                           # full test suite (3.13; the kernel also runs on 3.6)
sudo python -m pyos.tools.mkuefi build/uefi   # build the VM images (Linux/WSL2)
```

Project rule: **everything in Python** — if it can be imported from Python, it is allowed. See
[CONTRIBUTING.md](CONTRIBUTING.md).

## Documentation

| For | Start here |
|---|---|
| Running PyOS | [Getting started](docs/GETTING_STARTED.md) · [Virtual machines](docs/VM.md) · [Network](docs/NET.md) · [Install, update, recover](docs/INSTALAR_ACTUALIZAR_RECUPERAR.md) |
| Understanding it | [Architecture](docs/ARCHITECTURE.md) · [Limitations](docs/LIMITATIONS.md) · [Design decisions](docs/DECISIONS.md) · [LOOK desktop](docs/LOOK.md) |
| Writing apps | [LOOK app SDK](docs/SDK.md) |
| Security | [SECURITY.md](SECURITY.md) · [Security model 3.0](docs/SEGURIDAD_3.0.md) · [Data encryption (experimental)](docs/CIFRADO_VOLUMEN.md) · [Security reports per version](docs/security/) |
| Quality | [3.0.0 audit](docs/qa/AUDITORIA_3.0.0.md) · [3.0.0 test results](docs/qa/REGRESION_3.0.0.md) |
| History | [CHANGELOG.md](CHANGELOG.md) (versioning: **U.P.S.**, Update.Patch.Security) |

The technical documentation is written in Spanish; the [index](docs/README.md) is bilingual.

## Contributing and community

- **Questions and ideas:** [Discussions](https://github.com/Elmoderador/PyOS/discussions).
- **Bugs:** [open an issue](https://github.com/Elmoderador/PyOS/issues/new/choose) with the
  version, the hypervisor and, if you can, the serial log.
- **Code:** fork, change, run `python -m pytest`, open a pull request — details in
  [CONTRIBUTING.md](CONTRIBUTING.md).
- Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md).

## License and acknowledgements

PyOS is licensed under the [Apache License 2.0](LICENSE).

The disk images also contain third-party software, listed in [NOTICE](NOTICE) with its
licenses in [`licenses/`](licenses): the UEFI Shell from [TianoCore edk2](https://github.com/tianocore/edk2),
CPython 3.6.8 for UEFI from [edk2-libc](https://github.com/tianocore/edk2-libc) and the
[Python Software Foundation](https://www.python.org/psf/), and the edk2 console font. LOOK's large
text sizes are derived from Terminus Font by Dimitar Toshkov Zhekov (SIL Open Font License 1.1).

PyOS is developed by [Elmoderador](https://github.com/Elmoderador) (SpectroDinner). It is not
affiliated with the Python Software Foundation or TianoCore.
