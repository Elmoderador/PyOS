# Security

*Español: [SECURITY.es.md](SECURITY.es.md).*

## Supported versions

Only the latest U.P release receives security fixes (the S number in U.P.S.; see
[CHANGELOG.md](CHANGELOG.md)). Today that is **4.0.x**; 3.x, 2.0.x and 1.x do not receive fixes.

## Reporting a vulnerability

Do not open a public issue. Use **"Report a vulnerability"** in the repository's *Security* tab
([direct link](https://github.com/Elmoderador/PyOS/security/advisories/new), GitHub Private
Vulnerability Reporting). Include:

- the PyOS version (`pyos` in PyOS Term, or LOOK's *Acerca de* / About window),
- what the flaw allows and how to reproduce it,
- whether you tried it in QEMU, VirtualBox, VMware or in the test suite's emulated machine.

You can write in English or Spanish.

## Scope

PyOS is an experimental, educational project. Some limits are known and are **not** new
vulnerabilities, because they are documented in [docs/LIMITATIONS.md](docs/LIMITATIONS.md): there
TLS only exists in the update client (`/lib/tls.py`), with the limits described in
[docs/security/v2.0.0](docs/security/v2.0.0/README.md) §6 and
[docs/security/v2.0.1](docs/security/v2.0.1/README.md).

The accounts, permissions and elevation model of 3.0 is described in
[docs/SEGURIDAD_3.0.md](docs/SEGURIDAD_3.0.md) (Spanish). These known limits are not
vulnerabilities either, for now:

- **System services keep uid 0.** authd, init, svcd, login and the secure screen run as uid 0
  (the other services have their own users); during the trial boot that comes from a 2.x, ucd
  does too.
- **LOOK isolation is per session, not per window**: LOOK apps (`/usr/share/look/apps`) run
  inside the LOOK process, with its permissions; install only those you know.
- **Language and accessibility are system-wide**: any account can change them.
- **The secure attention key** (Ctrl+Alt+Del) only works from the physical PS/2 keyboard, not
  over the serial line. Elevated commands are not interactive (input `/dev/null`, output
  delivered when they finish).
- **Data encryption is experimental, optional and not validated**: PyOS's own construction,
  without external review and without per-block authentication (it does not detect a block
  being rolled back to older contents). It cannot be turned on in a machine updated from 2.0.1.
  Details and measured risks: [docs/CIFRADO_VOLUMEN.md](docs/CIFRADO_VOLUMEN.md).

- **Memory quotas are checked, not guaranteed to the byte.** Large allocations are refused before
  they happen, but what a process accumulates little by little is measured between time slices:
  it can exceed its quota briefly (by what it creates until the next measurement) before it
  receives SIGKILL. Kernel buffers (sockets, pipes, screen) don't count towards the process's
  quota; they have their own caps.
- **Bounded, not zero, cost per instruction.** No PVM instruction keeps the scheduler from
  regaining control for more than ~0.2 s on native CPython 3.6 (more on slow or emulated
  machines): a process can still cause short, repeated pauses. Without `ulimit -t`, a process can
  use its whole share of CPU indefinitely (the scheduler is round-robin).
- **`httpd` serves 32 connections at once.** With more, it evicts the oldest one that hasn't
  finished its request: an attacker with many connections can evict a slow legitimate client,
  although it can no longer delay clients that send their request in time.
- **Update Center (2.0):** what decides whether something is installed is the manifest's
  signature. Since 2.0.1, a signed timestamp seal (TUF-style) detects a server hiding a new
  version, if the server serves the seal. It is still a known limit that a server (or a changed
  `uc.api`, or a root added to `/etc/pyos/roots`) can deny updates entirely, also hide the seal
  (there is only a warning, "sin confirmar" / unconfirmed) or serve an old, unexpired seal (35
  days at most). The cryptography is pure Python and not constant-time.

These **are** vulnerabilities, for example: a user program escaping the PVM sandbox and running
host Python, reading or writing kernel memory, a malformed network packet crashing the kernel,
a single PVM instruction leaving the scheduler without control for seconds, or a process
exhausting the whole system's memory. In 3.0, also: a process getting capabilities it was not
given without an administrator approving an elevation, reading or changing another account's
files against their permissions, a login or elevation accepting a wrong password, or a program
faking PyOS's secure screen in a way that survives Ctrl+Alt+Del. Since 2.0, also: installing or booting something not signed
by a key in the key store, a program without `update.stage` being able to change the A/B slots,
writing to the system volume, or an interrupted update leaving the machine without a bootable
slot.

## Security reports

Each security release ships a report with measured before-and-after results:
[docs/security](docs/security/) (index in [docs/README.md](docs/README.md#security-reports--informes-de-seguridad)).
