# PyOS documentation · Documentación de PyOS

The documents describe **PyOS 3.0.0**, the current release, the same as the code in `main`. Most technical documents are written in Spanish.

*Los documentos describen **PyOS 3.0.0**, la versión publicada, igual que el código de `main`. Casi toda la documentación técnica está en español.*

## Start here · Empieza aquí

| Document | Language | What it covers |
|---|---|---|
| [GETTING_STARTED.md](GETTING_STARTED.md) | English | Download, verify, create the VM, first boot, first commands, update, troubleshooting |
| [PRIMEROS_PASOS.md](PRIMEROS_PASOS.md) | Español | Lo mismo, en español |

## Using PyOS · Usar PyOS

| Document | What it covers |
|---|---|
| [VM.md](VM.md) | Every hypervisor in detail (VirtualBox, Hyper-V, VMware, QEMU), adding Linux, keys · *Cada hipervisor en detalle, añadir Linux, teclas* |
| [NET.md](NET.md) | The e1000 driver, the TCP/IP stack and network programs · *Driver e1000, pila TCP/IP y programas de red* |
| [LOOK.md](LOOK.md) | The graphical desktop, its apps, languages and accessibility · *El escritorio, sus aplicaciones, idiomas y accesibilidad* |
| [INSTALAR_ACTUALIZAR_RECUPERAR.md](INSTALAR_ACTUALIZAR_RECUPERAR.md) | Installing, updating with the Update Center and recovering · *Instalar, actualizar y recuperar* |
| [PRUEBA_EN_HARDWARE.md](PRUEBA_EN_HARDWARE.md) | A first test on a real PC (**not validated on physical hardware yet**) · *Primera prueba en un PC de verdad (aún sin validar en hardware físico)* |

## Understanding PyOS · Entender PyOS

| Document | What it covers |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Boot chain, dual kernel, what is implemented, experimental or impossible · *Cadena de arranque, doble kernel, estado de cada pieza* |
| [LIMITATIONS.md](LIMITATIONS.md) | What is still not Python, polling, the PVM versus CPython, memory · *Limitaciones y decisiones de diseño* |
| [DECISIONS.md](DECISIONS.md) | Design decisions of PyOS 2.0 · *Registro de decisiones de la 2.0* |
| [SEGURIDAD_3.0.md](SEGURIDAD_3.0.md) | Accounts, permissions, groups, elevation, secure attention key, audit log · *Usuarios, permisos, grupos, elevación, tecla de atención segura, auditoría* |
| [CIFRADO_VOLUMEN.md](CIFRADO_VOLUMEN.md) | The **experimental, not validated** data-volume encryption: specification and measured risks · *El cifrado experimental y no validado del volumen de datos* |
| [VALIDACION_ARRANQUE.md](VALIDACION_ARRANQUE.md) | How boot is validated before a release · *Cómo se valida el arranque antes de publicar* |

## Developing for PyOS · Desarrollar

| Document | What it covers |
|---|---|
| [SDK.md](SDK.md) | Writing LOOK apps and packages · *Escribir aplicaciones de LOOK y paquetes* |
| [../CONTRIBUTING.md](../CONTRIBUTING.md) | How to contribute, run the tests and build the images · *Cómo contribuir, pasar las pruebas y construir las imágenes* |

## Project history · Historia del desarrollo

| Document | What it covers |
|---|---|
| [V2_STATUS.md](V2_STATUS.md) | Development log of 2.0.0 · *Registro de desarrollo de la 2.0.0* |
| [INFORME_FINAL_2.0.0.md](INFORME_FINAL_2.0.0.md) | Final technical report of 2.0.0 · *Informe técnico final de la 2.0.0* |
| [spec/FASE5.md](spec/FASE5.md) | Specification of 2.0.0's phase 5 · *Especificación de la fase 5* |
| [release-notes/](release-notes/) | Release notes · *Notas de versión* |
| [PUBLICAR_2.0.0.md](PUBLICAR_2.0.0.md) · [PUBLICAR_2.0.1.md](PUBLICAR_2.0.1.md) · [PUBLICAR_3.0.0.md](PUBLICAR_3.0.0.md) | How a release is built and signed with the owner's keys (no keys in the repository) · *Cómo se construye y firma una versión* |

## Security reports · Informes de seguridad

Every security release (the **S** in U.P.S.) ships a report that runs the same attacks against
the previous and the new version and compares the results.

*Cada versión de seguridad trae un informe que lanza los mismos ataques contra la versión
anterior y la nueva, y compara los resultados.*

| Version | Date | Scope · Alcance | Report |
|---|---|---|---|
| **v2.0.1** | 2026-11-24 | Timestamp seal against freeze attacks; network, HTTPS, TLS, X.509 and parser fixes · *Sello de tiempo contra la congelación; red, HTTPS, TLS, X.509 y formatos* | [security/v2.0.1](security/v2.0.1/README.md) |
| **v2.0.0** | 2026-11-23 | Update Center trust model: signatures, A/B boot, verity, what a malicious server can do · *Modelo de confianza del Update Center* | [security/v2.0.0](security/v2.0.0/README.md) |
| **v1.0.2** | 2026-11-22 | CPU and memory quotas, concurrent `httpd`, stateful network fuzzer · *Cuotas, `httpd` concurrente, fuzzer de red* | [security/v1.0.2](security/v1.0.2/README.md) |
| **v1.0.1** | 2026-11-21 | 13 of 13 attack scenarios closed · *13 de 13 escenarios cerrados* | [security/v1.0.1](security/v1.0.1/README.md) |

3.0.0 is a major (U) release, not a security release: its security review and regression
results are in [qa/AUDITORIA_3.0.0.md](qa/AUDITORIA_3.0.0.md) and
[qa/REGRESION_3.0.0.md](qa/REGRESION_3.0.0.md) · *La 3.0.0 es una versión mayor: su auditoría y su
regresión están en `qa/`.*

To report a vulnerability, see [SECURITY.md](../SECURITY.md) · [SECURITY.es.md](../SECURITY.es.md).

## Media

Screenshots and GIFs are real captures of PyOS **2.0.0** in QEMU + OVMF: [media/](media/). They
do not show 3.0's login screen. The logo and
banners in [media/brand/](media/brand/) are generated from PyOS LOOK's own logo bitmap and
theme colours by [make_brand.py](media/brand/make_brand.py).
