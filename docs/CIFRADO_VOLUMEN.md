# Cifrado del volumen de datos de PyOS 3.0 — especificación y estado

> **Estado: NO VALIDADO CRIPTOGRÁFICAMENTE.** El cifrado de bloque descrito aquí es una
> construcción propia de PyOS hecha con primitivas estándar. Nadie ajeno al proyecto la ha
> revisado, no tiene prueba de seguridad propia y no sigue ningún estándar de cifrado de disco.
> No debe presentarse como seguro frente a un atacante competente hasta que se sustituya por un
> modo estándar o pase una revisión externa (ver §8). Este documento describe exactamente lo que
> hace el código (`pyos/kernel/crypto/volcrypt.py`, `pyos/kernel/fs/cryptvol.py`), qué se
> pretende, qué no y qué riesgos se conocen.

Versión del formato: `PYOSCRYPT 1`, cifrado `wb4-shake256-blake2b`. Fecha: 2026-11-28; decisiones
del cierre de la 3.0.0: 2026-11-29 (§9).

> **En la 3.0.0 es opcional y experimental:** no se activa solo; un administrador lo activa con
> `usuarios cifrar` después de un aviso, y solo en un equipo con entropía de hardware (§6.1).

## 1. Alcance y modelo de amenazas

**Se pretende:** que quien obtenga una copia del disco (o de `disk.img` y la ESP) en un momento
dado, sin la contraseña de ninguna cuenta ni la clave de recuperación, no pueda leer el contenido
del volumen de datos de PyOS (ficheros, `/etc/pyos/users`, la semilla de entropía).

**Fuera del modelo** (no se protege, igual que BitLocker o LUKS sin TPM):
- un atacante que modifique el disco y espere a que se vuelva a usar (sin autenticación por
  bloque: §5.2);
- quien observe varias copias del disco en momentos distintos (§5.3);
- atacantes con acceso al equipo encendido y desbloqueado, a la memoria o a canales laterales
  de tiempo o de caché;
- el volumen de sistema (público, verificado por verity) y la ESP (bootloader, estado).

## 2. Notación

- `||` concatenación; `LE64(n)` = `n` en 8 bytes little-endian; `XOR` byte a byte.
- `SHAKE256(x, L)` = los `L` primeros bytes de SHAKE256 (FIPS 202).
- `BLAKE2b(x; key=k, out=L, person=p)` (RFC 7693; parámetro `person` de 16 bytes, relleno con ceros).
- `HMAC-SHA256` (RFC 2104/FIPS 198-1), `PBKDF2-HMAC-SHA256` (RFC 8018).
- Todas las primitivas son las de `hashlib`/`hmac` de CPython (en Python.efi: 3.6.8, edk2-libc).

## 3. Claves

| Clave | Tamaño | Origen | Dónde está |
|---|---|---|---|
| `VK` (clave del volumen) | 32 B | `EntropyPool.random_bytes(32)` del kernel al activar, justo después de mezclar 64 B frescos de EFI_RNG o RDRAND (§6.1) | solo en memoria del kernel |
| `k1..k4` | 32 B c/u | `BLAKE2b(VK; out=32, person="pyos-vol-k" || i)`, i = 0..3 | memoria |
| `MK` (MAC de la cabecera) | 32 B | `HMAC-SHA256(VK, "pyos-vol-cabecera-v1")` | memoria |
| `KEK` de una cuenta | 32 B | `PBKDF2-HMAC-SHA256(contraseña UTF-8, sal 16 B, 600 000 it.)` (3.0.0; mínimo del kernel para entradas nuevas) | la calcula authd (syscall `crypto`), se pasa al kernel y se descarta |
| `KEK` de recuperación | 32 B | `PBKDF2-HMAC-SHA256("pyos-recuperacion:" || R, sal 16 B, 1 000 it.)` | ídem, en el kernel |
| `R` (clave de recuperación) | 125 bits | 16 B del depósito, 25 símbolos del alfabeto `ABCDEFGHJKLMNPQRSTUVWXYZ23456789` | se enseña una vez; no se guarda |

**Envoltura de `VK` por cada entrada:** `WK = BLAKE2b(KEK; out=32, person="pyos-vol-wrap")`,
`CK = BLAKE2b(KEK; out=32, person="pyos-vol-check")`; se guarda `wrapped = VK XOR WK` y
`check = BLAKE2b(VK; key=CK, out=16)`. Abrir = recalcular `KEK`, `VK' = wrapped XOR WK`, aceptar
si `check` coincide. (Es una envoltura XOR con una clave de un solo uso por entrada y una
comprobación con clave; no es AES-KW ni un AEAD estándar.)

## 4. Cifrado de un bloque (4 096 bytes)

Bloque `P` de 4 096 B con número `n` (0 = primer bloque del volumen). `L = P[0:64]`,
`Rr = P[64:4096]`, `t = LE64(n)`:

```
Rr ← Rr XOR SHAKE256(k1 || t || L, 4032)
L  ← L  XOR BLAKE2b(t || Rr; key=k2, out=64)
Rr ← Rr XOR SHAKE256(k3 || t || L, 4032)
L  ← L  XOR BLAKE2b(t || Rr; key=k4, out=64)
C  = L || Rr
```

Descifrar aplica las cuatro vueltas al revés. Vector de prueba (el kernel lo comprueba antes de
abrir el volumen): `VK = 00 01 … 1f`, `n = 7`, `P[i] = i mod 256` →
`SHA-256(C) = a56d633cd148718f6eb4c4d4550033f39656c0ae863780b67d3aca422ec8303e`, el mismo en
CPython 3.13 y en Python.efi 3.6.8 (QEMU+OVMF).

**Propiedad pretendida:** una permutación pseudoaleatoria fuerte con tweak sobre 4 096 bytes
(cambiar un bit del claro o del cifrado cambia todo el bloque), por analogía con la red de Feistel
de 4 vueltas de Luby–Rackoff y su versión desequilibrada (Naor–Reingold). Que esa analogía se
cumpla con estas funciones de vuelta (SHAKE256 con clave por prefijo, BLAKE2b con clave) y con
mitades de 64 y 4 032 bytes **no está demostrado** para esta construcción concreta.

## 5. Limitaciones (por diseño)

1. **Determinista:** el mismo contenido en el mismo bloque da el mismo cifrado. Quien vea dos
   copias del disco sabe qué bloques cambiaron y cuáles volvieron a un valor anterior.
2. **Sin autenticación por bloque:** cambiar un bloque cifrado produce basura al descifrar, sin
   aviso; devolver un bloque a una versión anterior pasa desapercibido. PyFS puede tratar esa
   basura como datos o «repararla» con fsck.
3. **Tamaño preservado:** no hay sitio para nonce ni etiqueta (de ahí 1 y 2).
4. **Sin tiempo constante:** Python puro; las primitivas de `hashlib` sí están en C.
5. **La clave vive en objetos de Python:** no se puede borrar de la memoria de forma fiable.

## 6. Riesgos conocidos

### 6.1 Entropía de la clave del volumen (ALTO, medido) — **corregido en la 3.0.0 (§9)**
En UEFI, la fuente de la HAL (`Machine.random_bytes`) es SHA-256 de un contador, del
temporizador ACPI y de los ticks: no aporta entropía demostrable. El depósito del kernel mezcla
además los instantes de las interrupciones (temporizador ACPI, 3,58 MHz) y la semilla guardada,
que **no existe** en el primer arranque, justo cuando se crea `VK`. Python.efi no da acceso a
RDRAND ni a `EFI_RNG_PROTOCOL`. Medido en QEMU+OVMF sin KVM: 20 000 diferencias del TSC
(`rdmsr 0x10`) dieron **1 solo valor** (entropía mínima estimada 0 bits; SP 800-90B §6.3.1). La
entropía real de `VK` y de `R` está **sin cuantificar**; el kernel ahora deja en el registro
cuántos sucesos se habían mezclado al crearla. Arreglo propuesto en §8.

### 6.2 Ataque sin conexión a las contraseñas (ALTO) — **mitigado en la 3.0.0 (§9)**
La cabecera está en claro en la ESP. Cada entrada se puede atacar sin el equipo con
PBKDF2-HMAC-SHA256 a 100 000 iteraciones (OWASP 2023 recomienda 600 000) y las cuentas
admiten contraseñas de **4 caracteres**: 4 minúsculas son ~4,6·10⁵ candidatos, que una GPU actual
recorre en segundos o minutos. `scrypt` no existe en Python.efi (sin OpenSSL) y Argon2 en Python
puro no es viable.

### 6.3 Construcción no estándar (MEDIO, de fondo)
§4 y la envoltura de §3 no son modos estándar. Un fallo en su diseño no lo detectan las pruebas.

### 6.4 Copias antiguas de la cabecera (corregido el 28 nov, `7863a33`)
Antes, cambiar o quitar una contraseña dejaba la entrada vieja en la otra copia de la cabecera:
**seguía abriendo los datos** (prueba unitaria que fallaba). Ahora esos cambios reescriben las dos
copias. Además se reescriben en su sitio y con tamaño fijo, por si la FAT dejara copias viejas
en clústeres liberados; **ese riesgo no se ha reproducido**: en QEMU+OVMF el driver FAT reutiliza
los mismos clústeres también al truncar (`research/cifrado/run_fat.py`), así que es defensa en
profundidad para otros firmwares. `tests/uefi_v3.py` comprueba que la entrada vieja no aparece
en ningún byte del disco tras el cambio. Sigue sin proteger contra quien copió la cabecera
antes del cambio.

### 6.5 Integridad de la cabecera (corregido el 28 nov, `7863a33`)
La cabecera lleva `mac: HMAC-SHA256(MK, cuerpo)`; si no coincide tras abrir con una contraseña
buena, no se monta nada. Antes se podía cambiar la marca o el estado.

### 6.6 Journal de la conversión (corregido el 28 nov, `c538885` y `7863a33`)
La copia de cada tanda (`state/crypt.batch`) iba en claro en la ESP; ahora va cifrada con `VK`
(tweaks `2^62 + n`), es de tamaño fijo, se reescribe en su sitio y se borra al terminar.

## 7. Formato en disco y cortes de luz

- Cabecera: `\pyos\state\crypt.0` y `crypt.1`, texto ASCII relleno con ceros hasta 16 384 B:
  `PYOSCRYPT 1`, `seq`, `cipher`, `state` (`convirtiendo`|`cifrado`), `mark`, `nblocks`, `uuid`,
  una línea `slot: <quién> <iter> <sal> <wrapped> <check>` por entrada, `mac`, `sum` (SHA-256
  del resto, solo contra escrituras a medias) y `end`. Vale la copia válida de mayor `seq`.
- Conversión de un volumen con datos, por tandas de 32 bloques: (1) copia cifrada de la tanda en
  `crypt.batch`, (2) los bloques cifrados al disco y `flush`, (3) `mark` += 32 en la cabecera. Un
  corte entre (1) y (3) se termina al abrir con la copia de (1). Bloques `< mark` cifrados; el resto,
  en claro hasta que llegue su tanda.
- Probado: `tests/test_v3_cifrado_unit.py` (cortes en los tres puntos, escrituras durante la
  conversión, cabecera alterada, copias viejas), `tests/test_v3_cifrado.py` (máquina emulada) y
  `tests/uefi_cifrado_cortes.py` (corte con el 10 % cifrado y en la petición de contraseña, QEMU+OVMF).

## 8. Alternativas estándar (medidas) y propuesta

Medido dentro de Python.efi 3.6.8 en QEMU 8.2.2 + OVMF sin KVM
(`research/cifrado/medidas_uefi.json`); implementaciones comprobadas contra `cryptography` 50.0.1
y el KAT de Ascon (`research/cifrado/test_referencias.py`):

| Opción | ¿Estándar? | Integridad | ms por 4 KiB | KB/s |
|---|---|---|---|---|
| Actual (§4) | no | no | 2,4 | 1 683 |
| XTS-AES-256 (IEEE 1619, SP 800-38E; lo de LUKS) | sí | no | 364 | 11 |
| AES-256-GCM (SP 800-38D) | sí, AEAD | sí | 421 | 9,5 |
| ChaCha20-Poly1305 (RFC 8439; ya en el kernel para TLS) | sí, AEAD | sí | 381 | 10,5 |
| Ascon-128a v1.2 (coste ≈ Ascon-AEAD128, SP 800-232) | sí, AEAD | sí | 667 | 6 |

En el anfitrión (CPython 3.13, sin QEMU) la relación es la misma: el actual va a ~65 MB/s y los
estándar a 0,5–0,9 MB/s. En un PC real, Python.efi debería quedar cerca del anfitrión, es decir,
**~0,5–1 MB/s con un modo estándar**: unos segundos más al arrancar, ~1–2 min para cifrar 48 MiB
y lectura/escritura de ficheros grandes 50–100 veces más lenta que ahora. En QEMU sin KVM, horas.

Un AEAD (GCM, ChaCha20-Poly1305, Ascon) además **necesita guardar nonce y etiqueta por bloque**
(28–32 B): un área de metadatos aparte, cambiar el formato, y escribir bloque y etiqueta de forma
atómica (journal por escritura o aceptar que un corte deje un bloque ilegible).

Opciones, sin decidir (son del propietario):
- **A.** XTS-AES-256 en Python puro: estándar (mismo nivel que LUKS), sin integridad, mismo
  formato de tamaño preservado; muy lento (cifras de arriba).
- **B.** AEAD estándar (ChaCha20-Poly1305) con metadatos por bloque: confidencialidad e
  integridad estándar; el más lento y el cambio más grande (formato, atomicidad, fsck).
- **C.** AES con instrucciones AES-NI o el OpenSSL de edk2 (CryptoPkg) expuesto a Python.efi con
  un módulo en C: estándar y rápido, pero exige C escrito por el proyecto (choca con «todo en
  Python»).
- **D.** Mantener la construcción actual marcada como experimental y no validada.

Independiente de la elección: (E1) entropía — añadir a `edk2module` (ya hay un parche propio de
PyOS en `pyos/uefi/patches/`) `rdrand` y `EFI_RNG_PROTOCOL.GetRNG`, y negarse a crear `VK` sin una
fuente de hardware; (E2) contraseñas — mínimo de longitud mayor y 600 000 iteraciones (16 s por
intento en QEMU sin KVM, del orden de 0,5 s en un PC).

## 9. Decisiones del cierre de la 3.0.0 (propietario, 29 nov 2026)

| Punto | Decisión | Estado |
|---|---|---|
| Cifrado (§8) | **D**: se mantiene `wb4-shake256-blake2b`, marcado **experimental y no validado**, y pasa a ser **opcional**: no se activa con la primera cuenta, sino con `usuarios cifrar`, que avisa en la pantalla de confianza. A, B y C quedan para una versión futura (cambian el formato). | hecho (`2390eae`) |
| Entropía (E1, §6.1) | Parche `0002` de `edk2module`: `rdrand64()` (comprueba CPUID.1:ECX[30] antes, reintenta 10 veces) y `efi_rng(n)` (`EFI_RNG_PROTOCOL.GetRNG`). La HAL prueba primero EFI_RNG y luego RDRAND, y descarta salidas imposibles (todo igual, todo ceros o unos). El kernel mezcla 64 B al arrancar y otros 64 B frescos justo antes de crear `VK` o `R`; **sin fuente de hardware no se crean** (ENODEV) y no se escribe nada en la ESP. | hecho (`951f623`, `576e00e`); QEMU+OVMF con virtio-rng (EFI_RNG), `-cpu max` (RDRAND) y sin ninguna |
| Contraseñas (E2, §6.2) | **Mínimo 12 caracteres**; PBKDF2-HMAC-SHA256 **600 000** iteraciones en las entradas nuevas de la cabecera (mínimo del kernel) y en los hashes de cuentas nuevos. | hecho (`2390eae`) |

Lo que **no** cambia con estas decisiones: §4 sigue sin estar validada (§6.3), sin autenticación
por bloque y determinista (§5). RDRAND y EFI_RNG se usan como fuentes y se mezclan con las demás
en el depósito (SHA-512); no se ha evaluado la calidad de ninguna (no es una validación
SP 800-90B). Un equipo actualizado desde la 2.0.1 conserva su Python.efi (UC no lo actualiza) y
por tanto **no puede activar el cifrado**: se niega con un mensaje que lo dice
(`tests/uefi_python_antiguo.py`). Coste de 600 000 iteraciones: medido en `docs/qa/REGRESION_3.0.0.md`.

