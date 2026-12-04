# Contributing to PyOS

*Español más abajo: [Contribuir a PyOS](#contribuir-a-pyos).*

Thanks for your interest. PyOS welcomes bug reports, testing on hypervisors the project hasn't
validated, documentation fixes, ideas and code.

## How to take part

| You want to… | Do this |
|---|---|
| Ask a question or share an idea | [Discussions](https://github.com/Elmoderador/PyOS/discussions) |
| Report a bug | [Open an issue](https://github.com/Elmoderador/PyOS/issues/new/choose) (bug report form) |
| Report a vulnerability | **Privately**, as described in [SECURITY.md](SECURITY.md) — never in a public issue |
| Fix the documentation | A pull request |
| Change the code | For anything beyond a small fix, open an issue first so we can agree on the approach; then a pull request |

### Code changes

1. Fork the repository and clone your fork. `main` holds the code of the latest release
   (the same as its `PyOS-vU.P.S.zip`, plus later documentation fixes).
2. Make your change, with tests for what it adds or fixes, and run the suite (Python 3.6 or
   newer; the project tests 3.6 and 3.13):
   ```sh
   python -m pip install pytest cryptography
   python -m pytest                 # whole suite, emulated machine, no VM needed
   python tests/look_fuzz.py 1 80   # optional: LOOK fuzzer, if you touch the desktop
   ```
   If you touch UEFI boot, the real-hardware drivers or LOOK, test in QEMU + OVMF too:
   ```sh
   python -m pyos.tools.mkuefi build/uefi
   python tests/uefi_smoke.py build/uefi/pyos-uefi.img
   ```
3. Open a pull request against `main` and fill in the template.

## The project's rule

Everything in Python. **If it can be imported from Python, it is allowed**; no C, C++, Rust or
assembly is written directly. A driver has to do the real thing (nothing simulated to look good),
and its limits are documented in [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

The one exception is the two small patches PyOS applies to `edk2-libc`'s `edk2module.c` (the module
that gives Python access to the hardware), in [`pyos/uefi/patches`](pyos/uefi/patches): `0001` fixes
size types and `0002` exposes hardware entropy (RDRAND and `EFI_RNG_PROTOCOL`). They only exist to
give Python something it cannot get any other way, with no logic of their own.

## Guidelines

- One change per pull request, with tests.
- Code and interface texts are in Spanish (interface translations live in `pyos/locale`); keep
  messages clear for people who aren't experts.
- If a change breaks `LOOK_API` or reuses a syscall's behaviour, say so: it forces a new U number
  and an incompatible-change note in the CHANGELOG.
- Don't present something as finished or secure if it isn't: say what is tested and what isn't.

Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md).

## License

By contributing you agree that your contribution is published under the project's Apache-2.0
license.

---

# Contribuir a PyOS

Gracias por tu interés. PyOS agradece los informes de fallos, las pruebas en hipervisores que el
proyecto no ha validado, los arreglos de la documentación, las ideas y el código.

## Cómo participar

| Quieres… | Haz esto |
|---|---|
| Preguntar o compartir una idea | [Debates (Discussions)](https://github.com/Elmoderador/PyOS/discussions) |
| Informar de un fallo | [Abre una incidencia](https://github.com/Elmoderador/PyOS/issues/new/choose) (formulario de fallo) |
| Informar de una vulnerabilidad | **En privado**, como dice [SECURITY.es.md](SECURITY.es.md); nunca en una incidencia pública |
| Arreglar la documentación | Un pull request |
| Cambiar el código | Para algo más que un arreglo pequeño, abre antes una incidencia para acordar el enfoque; luego un pull request |

### Cambios de código

1. Haz un fork del repositorio y clónalo. `main` tiene el código de la última versión publicada
   (el mismo que su `PyOS-vU.P.S.zip`, más los arreglos de documentación posteriores).
2. Haz el cambio, con pruebas para lo que añade o arregla, y pasa la batería (Python 3.6 o
   posterior; el proyecto prueba 3.6 y 3.13):
   ```sh
   python -m pip install pytest cryptography
   python -m pytest                 # toda la batería (máquina emulada, sin VM)
   python tests/look_fuzz.py 1 80   # opcional: fuzzer de LOOK, si tocas el entorno gráfico
   ```
   Si tocas el arranque UEFI, los drivers reales o LOOK, prueba también en QEMU + OVMF:
   ```sh
   python -m pyos.tools.mkuefi build/uefi
   python tests/uefi_smoke.py build/uefi/pyos-uefi.img
   ```
3. Abre un pull request contra `main` y rellena la plantilla.

## La regla del proyecto

Todo en Python. **Si se puede importar desde Python, está permitido**; no se escribe C, C++,
Rust ni ensamblador directamente. Lo que haga un driver tiene que ser real (nada simulado para
aparentar), y sus límites se documentan en [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

La única excepción son los dos parches pequeños que PyOS aplica a `edk2module.c` de `edk2-libc` (el
módulo que da a Python acceso al hardware), en [`pyos/uefi/patches`](pyos/uefi/patches): `0001`
corrige tipos de tamaño y `0002` da acceso a la entropía de hardware (RDRAND y
`EFI_RNG_PROTOCOL`). Solo existen para dar a Python algo que no puede conseguir de otra forma, sin
lógica propia.

## Pautas

- Un cambio por pull request, con pruebas.
- El código y los textos de la interfaz van en español (las traducciones de la interfaz están en
  `pyos/locale`); mensajes claros para quien no es experto.
- Si rompes `LOOK_API` o reutilizas el comportamiento de una syscall, dilo: obliga a subir el
  número U y a marcarlo como cambio incompatible en el CHANGELOG.
- No presentes algo como terminado o seguro si no lo es: di qué está probado y qué no.

Todo el que participa sigue el [código de conducta](CODE_OF_CONDUCT.md).

## Licencia

Al contribuir aceptas que tu aportación se publique bajo la licencia Apache-2.0 del proyecto.
