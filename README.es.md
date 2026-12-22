<p align="center">
  <img src="docs/media/brand/pyos-banner.es.svg" alt="PyOS — un sistema operativo escrito en Python que arranca sobre el firmware UEFI" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Elmoderador/PyOS/releases/latest"><img alt="Última versión" src="https://img.shields.io/github/v/release/Elmoderador/PyOS?label=versi%C3%B3n"></a>
  <a href="LICENSE"><img alt="Licencia: Apache-2.0" src="https://img.shields.io/github/license/Elmoderador/PyOS?label=licencia"></a>
  <a href="https://github.com/Elmoderador/PyOS/actions/workflows/codeql.yml"><img alt="CodeQL" src="https://github.com/Elmoderador/PyOS/actions/workflows/codeql.yml/badge.svg"></a>
  <a href="https://github.com/Elmoderador/PyOS/actions/workflows/docs.yml"><img alt="Enlaces de la documentación" src="https://github.com/Elmoderador/PyOS/actions/workflows/docs.yml/badge.svg"></a>
</p>

<p align="center">
  <a href="https://github.com/Elmoderador/PyOS/releases/latest"><b>Descargar</b></a> ·
  <a href="docs/PRIMEROS_PASOS.md"><b>Primeros pasos</b></a> ·
  <a href="docs/README.md">Documentación</a> ·
  <a href="CHANGELOG.md">Cambios</a> ·
  <a href="SECURITY.es.md">Seguridad</a> ·
  <a href="https://github.com/Elmoderador/PyOS/discussions">Debates</a> ·
  <a href="README.md">English</a>
</p>

> [!NOTE]
> **Hecho con IA, y dicho desde el principio.** La mayor parte del código y de la documentación de
> PyOS la ha escrito Claude, el modelo de IA de Anthropic, trabajando bajo mi dirección. Yo marqué
> los objetivos y las reglas del proyecto (todo en Python, nada simulado), tomé las decisiones de
> diseño, de seguridad y de publicación, y decidí qué se publicaba. No presento como escrito a mano
> el código que escribió la IA. Lo que respalda el proyecto se puede comprobar: más de 600 pruebas
> automáticas, un informe por cada versión de seguridad y un
> [documento con lo que no funciona](docs/LIMITATIONS.md). Las preguntas sobre cómo funciona
> cualquier parte son bienvenidas en [Discussions](https://github.com/Elmoderador/PyOS/discussions).

**PyOS** es un sistema operativo experimental con el kernel escrito en **Python**. Arranca en una
máquina virtual **sin Linux ni ningún otro sistema operativo debajo**: solo el firmware UEFI de
la máquina, una versión de CPython 3.6.8 para UEFI y PyOS.

Los programas de usuario no los ejecuta el intérprete anfitrión: PyOS los compila al juego de
instrucciones de su propia CPU virtual (la **PVM**), así que el kernel puede quitarle la CPU a
cualquier programa a las N instrucciones, aislarlo y darle un `fork()` de verdad. Encima hay un
sistema de archivos en disco, drivers de hardware real (virtual), una pila TCP/IP, un escritorio
gráfico, cuentas de usuario con permisos y actualizaciones A/B firmadas: todo en Python.

> **Estado:** experimental y educativo. La versión publicada es la **5.0.0**. PyOS funciona en
> máquinas virtuales; no se ha probado en hardware físico. Los límites están documentados, no
> escondidos: mira [qué funciona y qué no](#qué-funciona-hoy).

<p align="center">
  <img src="docs/media/pyos-look-lanzador-monitor.gif" alt="El escritorio PyOS LOOK: el lanzador abre el Monitor, con la memoria, los volúmenes, los servicios y los procesos PVM en directo" width="85%">
  <br><sub>Escritorio LOOK de PyOS 2.0 en QEMU + OVMF: el lanzador abre el Monitor con los procesos PVM (captura real).</sub>
</p>

## Contenido

- [Qué tiene de distinto](#qué-tiene-de-distinto)
- [Pruébalo en 3 pasos](#pruébalo-en-3-pasos)
- [Requisitos y compatibilidad](#requisitos-y-compatibilidad)
- [Cómo funciona](#cómo-funciona)
- [Qué funciona hoy](#qué-funciona-hoy)
- [Capturas](#capturas)
- [Seguridad y modelo de amenazas](#seguridad-y-modelo-de-amenazas)
- [Código fuente y desarrollo](#código-fuente-y-desarrollo)
- [Documentación](#documentación)
- [Contribuir y comunidad](#contribuir-y-comunidad)
- [Licencia y agradecimientos](#licencia-y-agradecimientos)

## Qué tiene de distinto

- **Sin sistema operativo anfitrión.** El firmware UEFI carga un UEFI Shell, el Shell carga
  `Python.efi` y desde ahí todo (selector de arranque, bootloader, kernel, drivers, escritorio)
  es código Python de PyOS.
- **Su propia CPU virtual.** Los programas se compilan al juego de instrucciones de la PVM y el
  kernel los ejecuta con marcos explícitos: apropiación exacta (también `while True: pass`),
  syscalls como trampas de verdad, objetos opacos, sin `import` en los programas de usuario.
  `sandbox` prueba 10 vías de escape y las 10 están bloqueadas.
- **Conceptos de kernel reales, código legible.** Paginación de dos niveles con las tablas en
  RAM física, paginación bajo demanda, `fork`/`exec`/`waitpid`, señales con manejadores de
  usuario, VFS con un sistema de archivos en disco (PyFS), tuberías y `/proc`.
- **Drivers en Python para hardware virtual.** Teclado y ratón PS/2, UART 16550, temporizador y
  botón de encendido ACPI, bus PCI, tarjeta de red Intel e1000 con anillos DMA y el framebuffer.
- **Cuentas y un camino de confianza.** Desde la 3.0: cuentas de usuario, permisos al estilo
  Unix con grupos, servicios que no van como root y elevación (`elevar`) que pide la contraseña
  de un administrador en una pantalla que ningún otro proceso puede leer. Ctrl+Alt+Supr lo
  recoge el kernel, nunca un programa, y abre la pantalla segura de PyOS (teclado PS/2 físico).
- **Actualizaciones A/B firmadas.** El Update Center verifica un manifiesto firmado con Ed25519
  y cada componente antes de prepararlo en el conjunto inactivo; si el arranque falla, vuelve
  solo al anterior. Una corrección de seguridad nunca queda oculta, aunque venga junto a otros
  cambios.
- **Sincero con sus límites.** Cada versión documenta qué está implementado, qué es experimental
  y qué es imposible con esta arquitectura, y por qué.

## Pruébalo en 3 pasos

1. **Descarga** la imagen de disco de tu hipervisor desde la
   [última versión](https://github.com/Elmoderador/PyOS/releases/latest) (`pyos-v5.0.0.vdi`,
   `.vhdx`, `.vmdk` o `.img.gz`) y compruébala con `SHA256SUMS`.
2. **Crea una máquina virtual UEFI** con el **arranque seguro desactivado** y ponle la imagen como
   disco (VirtualBox: EFI activado y **1 CPU**).
3. **Arráncala**, elige `1` (PyOS LOOK, el escritorio) o `2` (PyOS Term, la consola) en el
   selector de arranque y crea la cuenta de administrador (contraseña de 12 caracteres o más).
   Desde la 5.0.0, PyOS sale en inglés hasta que eliges otro idioma: en esa pantalla, **F4**
   elige uno de los 14 (castellano incluido). El selector de arranque sigue el idioma del sistema
   desde el siguiente arranque.

Paso a paso para cada hipervisor, primeras órdenes y cómo actualizar:
**[docs/PRIMEROS_PASOS.md](docs/PRIMEROS_PASOS.md)**.

Con QEMU, por ejemplo:

```bash
gunzip pyos-v5.0.0.img.gz
qemu-system-x86_64 -m 512 -bios /usr/share/ovmf/OVMF.fd \
    -drive file=pyos-v5.0.0.img,format=raw -nic user,model=e1000 -device virtio-rng-pci
```

## Requisitos y compatibilidad

| Requisito | |
|---|---|
| Arquitectura | Máquina virtual x86-64 con firmware **UEFI** |
| Arranque seguro | **Desactivado** (el UEFI Shell no está firmado) |
| CPU | Con 1 basta; en **VirtualBox, exactamente 1** (con 2 o más, el propio firmware EFI de VirtualBox 7.2.4 puede caer antes de cargar PyOS) |
| Red | Intel e1000 (familia 82540EM), opcional; sin ella PyOS funciona solo con loopback |
| Pantalla y entrada | Framebuffer (GOP) para LOOK; teclado y ratón PS/2 |
| Entropía de hardware | RDRAND o `EFI_RNG_PROTOCOL`; solo hace falta para activar el cifrado experimental de los datos (QEMU: `-device virtio-rng-pci` o `-cpu max`) |

| Hipervisor | Fichero | Notas | Cobertura |
|---|---|---|---|
| QEMU + OVMF | `pyos-vU.P.S.img.gz` | `-nic user,model=e1000` para la red | Pruebas automáticas de arranque, actualización, cifrado y cortes de luz |
| VirtualBox | `pyos-vU.P.S.vdi` | EFI, 1 CPU, VBoxSVGA, ratón PS/2, NAT con *Intel PRO/1000 MT Desktop* | Manual |
| Hyper-V (Gen 2) | `pyos-vU.P.S.vhdx` | Sin arranque seguro; no tiene e1000, así que **sin red** | Sin validar |
| VMware | `pyos-vU.P.S.vmdk` | UEFI, sin arranque seguro, `ethernet0.virtualDev = "e1000"` | Sin validar |

Hardware físico: sin probar.

## Cómo funciona

```mermaid
flowchart LR
    FW["Firmware UEFI<br/>+ UEFI Shell"] --> PE["Python.efi<br/>CPython 3.6.8"] --> ST["start.py · HAL<br/>BIOS PyOS"] --> SEL{"Selector de<br/>arranque"}
    SEL -->|"1 LOOK<br/>2 Term"| BL["Bootloader<br/>firma +<br/>SHA-256"] --> K["Kernel<br/>PyOS"] --> P["Procesos<br/>PVM"]
    SEL -->|"3+ Linux"| LX["Cargador EFI de la distro<br/>→ kernel Linux real"]
```

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 520}}}%%
flowchart TB
    U["<b>Espacio de usuario: procesos PVM</b><br/>init · svcd y servicios · sh y herramientas de PyOS Term · escritorio LOOK y apps · uc"]
    K["<b>Kernel PyOS</b> (Python)<br/>planificador y CPU PVM · paginación y VMA · VFS, PyFS, procfs, tuberías · TCP/IP · actualización A/B"]
    H["<b>Capa de abstracción del hardware</b> (drivers en Python)<br/>teclado y ratón PS/2 · UART 16550 · ACPI · PCI · e1000 · framebuffer"]
    F["<b>Firmware UEFI</b><br/>consola de texto · volumen FAT con disk.img · reinicio y apagado"]
    U -->|"syscalls (trampa 0x80)"| K --> H --> F
```

El firmware solo se usa para tres cosas: la consola de texto, el sistema de archivos FAT donde
está el `disk.img` de PyOS y el reinicio o apagado final, como hacía DOS con la BIOS. El mismo
kernel funciona también **alojado** sobre un Python normal (probado en 3.6 y 3.13) con una HAL
emulada: así funcionan las pruebas y el desarrollo; sobre Linux, `--linux` permite que los
procesos PVM lancen procesos Linux reales (`lx`).

`Python.efi` y el UEFI Shell se compilan desde las fuentes oficiales de TianoCore
([edk2](https://github.com/tianocore/edk2), [edk2-libc](https://github.com/tianocore/edk2-libc)).
PyOS aplica dos parches pequeños a `edk2module.c` de `edk2-libc`: `0001` corrige los tamaños de
los argumentos y `0002` (3.0) da acceso a RDRAND y a `EFI_RNG_PROTOCOL`, la entropía de hardware
que hace falta para crear claves. No llevan criptografía ni lógica propia; no hay más C, C++,
Rust ni ensamblador en el proyecto.

Descripción completa: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Qué funciona hoy

| Área | Estado en la 3.0.0 |
|---|---|
| Arranque UEFI sin sistema anfitrión, selector de arranque, arrancar Linux desde el selector | ✅ Implementado |
| Kernel: paginación, paginación bajo demanda, `mmap`/`mprotect`, planificador con apropiación, `fork`/`exec`/señales | ✅ Implementado |
| CPU virtual PVM y compilador (funciones, cierres, generadores, clases, `try`/`with`, comprensiones, f-strings) | ✅ Implementado; comparado con CPython 3.6 y 3.13 |
| Cuotas de CPU y memoria por proceso (`ulimit -t` / `ulimit -m`) | ✅ Implementado (la memoria se mide entre rodajas, no al byte) |
| Sistema de archivos PyFS en disco, VFS, devfs, procfs, tuberías | ✅ Implementado |
| Drivers: PS/2, UART, ACPI, PCI, e1000, framebuffer | ✅ Implementado (por sondeo, no con interrupciones del hardware) |
| TCP/IP: ARP, IPv4, ICMP, UDP, TCP, DHCP, DNS; `wget`, `nc`, `ping`, `httpd` | ✅ Implementado |
| Escritorio PyOS LOOK: ventanas, barra de tareas, aplicaciones, temas, alto contraste | ✅ Implementado y probado en QEMU + OVMF; otros hipervisores sin pruebas automáticas |
| Cuentas de usuario, inicio de sesión, permisos al estilo Unix y grupos (`usuarios`, `chmod`, `chgrp`) | ✅ Implementado (nuevo en la 3.0) |
| Elevación con petición de confianza (`elevar`), Ctrl+Alt+Supr como tecla de atención segura, servicios con su propio usuario | ✅ Implementado (nuevo en la 3.0) |
| PySecurity: sucesos de seguridad en `pysecurity` y en la ventana *Seguridad* de LOOK | ✅ Implementado (nuevo en la 3.0) |
| PyOS Term: shell con tuberías y trabajos, 64 programas en `/bin`, juegos | ✅ Implementado |
| Paquetes (`pkg`) y servicios (`svc`) | ✅ Implementado; el repositorio de paquetes es **local** |
| Update Center: manifiesto firmado, conjuntos A/B, verity, vuelta atrás automática, anti-retroceso, sello de tiempo, varios tipos de cambio a la vez (`P+S`) | ✅ Implementado |
| Cifrado del volumen de datos (`usuarios cifrar`) | 🧪 **Experimental, sin validar y opcional.** Construcción propia de PyOS, sin revisión externa ni autenticación por bloque; necesita entropía de hardware. No protege datos sensibles ([especificación y riesgos](docs/CIFRADO_VOLUMEN.md)) |
| Idiomas de la interfaz: español, inglés, catalán, euskera, gallego, francés, alemán, italiano, portugués | ✅ Implementado |
| Procesos Linux desde PyOS (`lx`) | 🧪 Solo con PyOS **alojado** sobre Linux con `--linux` |
| Camino nativo de pantalla VMware SVGA II | 🧪 Escrito, sin probar |
| Color en la consola de texto del firmware | ❌ Monocromo (Python no tiene acceso a `SetAttribute`) |
| Arranque seguro, USB, varias CPU, ejecutar binarios Linux de forma nativa | ❌ No soportado ([por qué](docs/ARCHITECTURE.md#4-limitaciones-reales-no-se-fingen)) |

Decisiones de diseño y los límites que quedan: [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

## Capturas

Capturas reales de la pantalla de la VM con la imagen UEFI de PyOS **2.0.0** en QEMU 8.2 + OVMF
(emulación TCG, sin KVM): la 3.0 se ve igual, más el inicio de sesión y las peticiones de
confianza. Nada está simulado ni retocado: se han recortado las esperas y quitado los fotogramas
capturados a mitad de repintado.

| Arranque: del firmware UEFI a LOOK | LOOK: escritorios virtuales y explorador |
|---|---|
| ![PyOS arrancando desde el firmware UEFI hasta el escritorio LOOK](docs/media/pyos-arranque-hasta-look.gif) | ![Escritorios virtuales y explorador de archivos de LOOK](docs/media/pyos-look-escritorios-explorador.gif) |

<details>
<summary><b>Más: terminal, PyOS Term, juegos y el Update Center</b></summary>

**Terminal de LOOK** con `uc estado`: versión instalada, conjuntos A/B y política de
actualización.

![Terminal de LOOK con uc estado](docs/media/pyos-look-terminal.gif)

**PyOS Term:** `uc estado`, `svc list` y `monitor` en la consola del firmware.

![Administración desde PyOS Term](docs/media/pyos-term-administracion.gif)

**Juegos:** `tetris` a pantalla completa en la consola del firmware.

![Tetris en PyOS Term](docs/media/pyos-term-tetris.gif)

**Update Center:** `uc importar` de un paquete 2.0.1 de prueba firmado con una clave de
desarrollo, reinicio, arranque de prueba en el otro conjunto, confirmación automática y
`uc historial`.

![Actualización A/B con el Update Center](docs/media/pyos-update-center.gif)

</details>

## Seguridad y modelo de amenazas

PyOS es un proyecto de investigación y aprendizaje. **No** está pensado para proteger datos
sensibles, y la criptografía es Python puro y no es de tiempo constante. Dentro de ese alcance,
estos son los límites que sí defiende y cuya ruptura cuenta como vulnerabilidad:

- **Cuentas y permisos (3.0):** un proceso actúa con el uid de su cuenta y solo con las
  capacidades que tiene; conseguir más exige la contraseña de un administrador en la petición de
  confianza; una sesión no puede leer el teclado de otra ni los ficheros para los que no tiene
  permiso.
- **El aislamiento de la PVM:** un programa de usuario no debe ejecutar Python del anfitrión,
  leer o escribir memoria del kernel ni dejar sin control al planificador.
- **El kernel frente a la red:** un paquete malformado no debe hacerlo caer.
- **La cadena de actualización:** no se instala ni arranca nada que no firme una clave del
  almacén del equipo; una actualización interrumpida deja un conjunto arrancable; un equipo se da
  cuenta de que un servidor le esconde una versión nueva, si el servidor sirve el sello de
  tiempo.

Lo que **no** es una garantía de seguridad: el **cifrado de los datos** es experimental y no está
validado (mira [docs/CIFRADO_VOLUMEN.md](docs/CIFRADO_VOLUMEN.md)). Los límites conocidos (las
apps de LOOK comparten el proceso de LOOK, algunos servicios del sistema siguen con uid 0, un
servidor todavía puede negar las actualizaciones del todo…) están en
[SECURITY.es.md](SECURITY.es.md) y en el modelo de seguridad,
[docs/SEGURIDAD_3.0.md](docs/SEGURIDAD_3.0.md). Cada versión de seguridad trae un informe que lanza
los mismos ataques contra la versión anterior y la nueva: [docs/security](docs/security/); la
auditoría de la 3.0.0 está en [docs/qa/AUDITORIA_3.0.0.md](docs/qa/AUDITORIA_3.0.0.md).

Informa de las vulnerabilidades en privado con el
[aviso privado de vulnerabilidades de GitHub](https://github.com/Elmoderador/PyOS/security/advisories/new).

## Código fuente y desarrollo

Todo está en este repositorio: el kernel ([`pyos/kernel`](pyos/kernel)), la PVM
([`pyos/vm`](pyos/vm)), los drivers y la HAL ([`pyos/hal`](pyos/hal)), la cadena de arranque
([`pyos/boot`](pyos/boot)), el userland y LOOK ([`pyos/userland`](pyos/userland),
[`pyos/packages`](pyos/packages)), las herramientas de construcción ([`pyos/tools`](pyos/tools)) y
las pruebas ([`tests`](tests)). `main` tiene el código de la última versión publicada; cada versión
lo lleva también como `PyOS-vU.P.S.zip`.

Con Python 3.6 o posterior (el proyecto prueba 3.6 y 3.13), sin VM:

```bash
python -m pyos mkimage pyos.img && python -m pyos run pyos.img   # máquina emulada
python -m pyos run pyos.img --linux        # sobre Linux: activa 'lx' (procesos Linux reales)
python -m pytest                           # todas las pruebas (3.13; el kernel corre también en 3.6)
sudo python -m pyos.tools.mkuefi build/uefi   # construye las imágenes de VM (Linux/WSL2)
```

Regla del proyecto: **todo en Python**; si se puede importar desde Python, está permitido. Mira
[CONTRIBUTING.md](CONTRIBUTING.md).

## Documentación

| Para | Empieza por |
|---|---|
| Usar PyOS | [Primeros pasos](docs/PRIMEROS_PASOS.md) · [Máquinas virtuales](docs/VM.md) · [Red](docs/NET.md) · [Instalar, actualizar, recuperar](docs/INSTALAR_ACTUALIZAR_RECUPERAR.md) |
| Entenderlo | [Arquitectura](docs/ARCHITECTURE.md) · [Limitaciones](docs/LIMITATIONS.md) · [Decisiones de diseño](docs/DECISIONS.md) · [Escritorio LOOK](docs/LOOK.md) |
| Escribir aplicaciones | [SDK de aplicaciones de LOOK](docs/SDK.md) |
| Seguridad | [SECURITY.es.md](SECURITY.es.md) · [Modelo de seguridad 3.0](docs/SEGURIDAD_3.0.md) · [Cifrado de los datos (experimental)](docs/CIFRADO_VOLUMEN.md) · [Informes de seguridad por versión](docs/security/) |
| Calidad | [Auditoría de la 3.0.0](docs/qa/AUDITORIA_3.0.0.md) · [Resultados de las pruebas de la 3.0.0](docs/qa/REGRESION_3.0.0.md) |
| Historia | [CHANGELOG.md](CHANGELOG.md) (versionado **U.P.S.**: Update.Patch.Security) |

El [índice de la documentación](docs/README.md) está en inglés y en español.

## Contribuir y comunidad

- **Dudas e ideas:** [Debates (Discussions)](https://github.com/Elmoderador/PyOS/discussions).
- **Fallos:** [abre una incidencia](https://github.com/Elmoderador/PyOS/issues/new/choose) con la
  versión, el hipervisor y, si puedes, el registro del puerto serie.
- **Código:** fork, cambio, `python -m pytest` y pull request; detalles en
  [CONTRIBUTING.md](CONTRIBUTING.md).
- Todo el que participa sigue el [código de conducta](CODE_OF_CONDUCT.md).

## Licencia y agradecimientos

PyOS tiene licencia [Apache 2.0](LICENSE).

Las imágenes de disco llevan además software de terceros, listado en [NOTICE](NOTICE) con sus
licencias en [`licenses/`](licenses): el UEFI Shell de [TianoCore edk2](https://github.com/tianocore/edk2),
CPython 3.6.8 para UEFI de [edk2-libc](https://github.com/tianocore/edk2-libc) y la
[Python Software Foundation](https://www.python.org/psf/), y la fuente de consola de edk2. Los
tamaños de letra grandes de LOOK derivan de Terminus Font, de Dimitar Toshkov Zhekov (SIL Open
Font License 1.1).

PyOS lo desarrolla [Elmoderador](https://github.com/Elmoderador) (SpectroDinner). No está
afiliado a la Python Software Foundation ni a TianoCore.
