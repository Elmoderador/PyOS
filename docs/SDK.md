# SDK de PyOS 4.0

Cómo escribir programas, servicios y apps de escritorio para PyOS 4.0 (y 3.x), y cómo empaquetarlos.
Herramientas del anfitrión: `python3 -m pyos.tools.sdk` (plantillas, paquetes, tabla de la ABI).

## 1. Programas

Un programa es un fichero `.py` con `main(argv)` que devuelve el estado de salida. Se ejecuta en
la CPU virtual de PyOS (PVM) con una biblioteca estándar sin `import`: `print`, `read_file`,
`write_file`, `spawn`, `waitpid`, `poll`, `syscall`... (`/lib/libpy.py`). Las bibliotecas de la
2.0 se cargan con `include()`:

| Biblioteca | Para qué |
|---|---|
| `/lib/chan.py` | `sysinfo()` y canales con nombre (`chan_listen/accept/connect/send/recv`) |
| `/lib/events.py` | Bus de eventos (`ev_connect`, `ev_publish`, `ev_subscribe`, `ev_next`) |
| `/lib/caps.py` | Capacidades (`cap_get`, `cap_drop`, `cap_keep`, `spawn_caps`) |
| `/lib/look2.py` | Ventanas de LOOK desde otro proceso (`LookWindow`), `LOOK_API` 2 |
| `/lib/games.py` | 5.0.0: registro de juegos (`game_list`, `game_get`) y récords por usuario (`score_submit`, `score_table`); ver [`JUEGOS.md`](JUEGOS.md) |
| `/lib/conf.py` | Configuración del sistema (`confd`) |
| `/lib/uclib.py` | Update Center (estado, importar paquetes `.ucb`; necesita `update.stage`) |
| `/lib/sysmon.py` | Datos del monitor (procesos, memoria, volúmenes, servicios) |
| `/lib/jobs.py` | Grupos de procesos y trabajos |
| `/lib/tls.py`, `/lib/x509.py` | Cliente TLS 1.3 (`tls_connect`, `TLSError`) y certificados X.509 |
| `/lib/https.py` | HTTP/1.1 sobre TLS (`https_get`, `https_download` con `Range`) |
| `/lib/json.py` | Analizador JSON con límites (`json_loads`, `JsonError`) |
| `/lib/ucnet.py` | Vía en línea del Update Center (necesita `update.stage`) |

Límites que el programa debe respetar (si no, el kernel lo para): cuota de memoria (64 MB por
defecto), límite de CPU si se fija con `ulimit -t`, enteros de 131 072 bits, 1 000 000 de
elementos por builtin de C, ficheros de como mucho 256 KiB para compilar (16 KiB por
sentencia). No hay `getattr`/`setattr`/`hasattr` ni acceso a atributos internos (`__x__`):
la PVM es un entorno aislado.

Plantilla: `python3 -m pyos.tools.sdk nuevo holamundo texto`.

## 2. Llamadas al sistema (ABI 4)

Un número de syscall nunca cambia de significado (política U.P.S., `docs/DECISIONS.md` D11).
Las 0–79 son de la 1.x; de la 80 a la 113, de la 2.0; de la 114 a la 127, de la 3.0; de la 128
en adelante, de la 4.0 (cortafuegos, cuotas, paquetes de terceros). Si una
syscall necesita una capacidad y el proceso no la tiene, devuelve `-EPERM` (-1).

**3.0: usuarios.** Tu programa corre con el uid de la cuenta que lo lanza y solo con las
capacidades de usuario (`power`, `lx`, `ipc.register:*`). Los ficheros se comprueban con su
dueño y sus permisos (`-EACCES`, -13, si no puedes): escribe en la carpeta de la cuenta
(`home_dir()` en `/lib/chan.py`) o en `/tmp`, no en `/etc` ni en `/var`. Para algo del sistema,
pide permiso con `elevate(ruta, argv, capacidades, motivo)` de `/lib/auth.py` (lo aprueba un
administrador en una pantalla de confianza; la orden elevada no es interactiva). Detalles en
`docs/SEGURIDAD_3.0.md`. `spawn` (3.0) acepta, tras `groups`, `limits = {"mem": bytes, "cpu": s}`:
los límites del hijo desde que empieza (solo más bajos que los propios, si no `-EPERM`). Tabla generada desde el registro del kernel
(`python3 -m pyos.tools.sdk abi`; una prueba comprueba que coincide):

| Nº | Nombre | ABI | Capacidad |
|---|---|---|---|
| 0 | `exit` | 1 | — |
| 1 | `spawn` | 1 | — |
| 2 | `waitpid` | 1 | — |
| 3 | `getpid` | 1 | — |
| 4 | `getppid` | 1 | — |
| 5 | `kill` | 1 | — |
| 6 | `sleep` | 1 | — |
| 7 | `yield` | 1 | — |
| 8 | `fork` | 1 | — |
| 9 | `exec` | 1 | — |
| 10 | `open` | 1 | — |
| 11 | `close` | 1 | — |
| 12 | `read` | 1 | — |
| 13 | `write` | 1 | — |
| 14 | `lseek` | 1 | — |
| 15 | `pipe` | 1 | — |
| 16 | `dup2` | 1 | — |
| 17 | `stat` | 1 | — |
| 18 | `readdir` | 1 | — |
| 19 | `mkdir` | 1 | — |
| 20 | `rmdir` | 1 | — |
| 21 | `unlink` | 1 | — |
| 22 | `rename` | 1 | — |
| 23 | `chdir` | 1 | — |
| 24 | `getcwd` | 1 | — |
| 25 | `sync` | 1 | — |
| 26 | `statfs` | 1 | — |
| 30 | `sbrk` | 1 | — |
| 31 | `mmap` | 1 | — |
| 32 | `munmap` | 1 | — |
| 33 | `mprotect` | 1 | — |
| 34 | `peek` | 1 | — |
| 35 | `poke` | 1 | — |
| 40 | `uptime` | 1 | — |
| 41 | `time` | 1 | — |
| 42 | `uname` | 1 | — |
| 43 | `dmesg` | 1 | — |
| 44 | `setfg` | 1 | — |
| 45 | `reboot` | 1 | `power` |
| 46 | `signal` | 1 | — |
| 47 | `hwinfo` | 1 | — |
| 48 | `pycompile` | 1 | — |
| 49 | `kbdlayout` | 1 | — |
| 50 | `lx_available` | 1 | — |
| 51 | `lx_spawn` | 1 | `lx` |
| 52 | `lx_read` | 1 | — |
| 53 | `lx_write` | 1 | — |
| 54 | `lx_wait` | 1 | — |
| 55 | `lx_kill` | 1 | — |
| 56 | `lx_close` | 1 | — |
| 57 | `ttyctl` | 1 | — |
| 58 | `gfx_open` | 1 | — |
| 59 | `gfx_draw` | 1 | — |
| 60 | `gfx_poll` | 1 | — |
| 61 | `gfx_close` | 1 | — |
| 62 | `gfx_cursor` | 1 | — |
| 63 | `fdctl` | 1 | — |
| 64 | `net_info` | 1 | — |
| 65 | `net_config` | 1 | `net.admin` |
| 66 | `socket` | 1 | — |
| 67 | `connect` | 1 | — |
| 68 | `bind` | 1 | — |
| 69 | `listen` | 1 | — |
| 70 | `accept` | 1 | — |
| 71 | `sendto` | 1 | — |
| 72 | `recvfrom` | 1 | — |
| 73 | `ping` | 1 | — |
| 74 | `resolve` | 1 | — |
| 75 | `exctb` | 1 | — |
| 76 | `klog` | 1 | — |
| 77 | `setrlimit` | 1 | — |
| 78 | `getrlimit` | 1 | — |
| 79 | `poll` | 1 | — |
| 80 | `sysinfo` | 2 | — |
| 81 | `chan_listen` | 2 | — |
| 82 | `chan_accept` | 2 | — |
| 83 | `chan_connect` | 2 | — |
| 84 | `chan_send` | 2 | — |
| 85 | `chan_recv` | 2 | — |
| 86 | `chan_info` | 2 | — |
| 87 | `ed25519_verify` | 2 | — |
| 88 | `klog_read` | 2 | — |
| 89 | `fsck` | 2 | — |
| 90 | `hash_open` | 2 | — |
| 91 | `manifest_check` | 2 | — |
| 92 | `setpgid` | 2 | — |
| 93 | `getpgid` | 2 | — |
| 94 | `setsid` | 2 | — |
| 95 | `getsid` | 2 | — |
| 96 | `tty_setpgrp` | 2 | — |
| 97 | `setpriority` | 2 | — |
| 98 | `getpriority` | 2 | — |
| 99 | `cap_get` | 2 | — |
| 100 | `cap_drop` | 2 | — |
| 101 | `update_info` | 2 | — |
| 102 | `update_keyrec` | 2 | `update.stage` |
| 103 | `update_begin` | 2 | `update.stage` |
| 104 | `update_write` | 2 | `update.stage` |
| 105 | `update_finish` | 2 | `update.stage` |
| 106 | `update_activate` | 2 | `update.stage` |
| 107 | `update_abort` | 2 | `update.stage` |
| 108 | `update_commit` | 2 | `update.commit` |
| 109 | `update_rollback` | 2 | `update.stage` |
| 110 | `pkg_verify` | 2 | — |
| 111 | `system_verify` | 2 | — |
| 112 | `crypto` | 2 | — |
| 113 | `kbdopts` | 2 | — |
| 114 | `getuid` | 3 | — |
| 115 | `cred_info` | 3 | — |
| 116 | `tty_claim` | 3 | `auth` |
| 117 | `secure_begin` | 3 | `auth` |
| 118 | `secure_end` | 3 | `auth` |
| 119 | `chmod` | 3 | — |
| 120 | `chown` | 3 | `fs.admin` |
| 121 | `audit_read` | 3 | — |
| 122 | `audit_log` | 3 | `auth` |
| 123 | `chgrp` | 3 | — |
| 124 | `vol_info` | 3 | — |
| 125 | `vol_setup` | 3 | `auth` |
| 126 | `vol_slot` | 3 | `auth` |
| 127 | `vol_recovery` | 3 | `auth` |
| 128 | `fw_set` | 4 | `net.admin` |
| 129 | `fw_get` | 4 | — |
| 130 | `quota_set` | 4 | `fs.admin` |
| 131 | `quota_get` | 4 | — |
| 132 | `pkg_verify3` | 4 | — |

## 3. Capacidades (D2)

Cada proceso tiene un conjunto de capacidades; los hijos lo heredan y solo pueden reducirlo
(`cap_drop`, `spawn_caps(..., caps=[...])`). Desde la 3.0, lo que lanza el usuario tiene solo `ipc.register:*`, `lx` y `power`; el resto se pide con `elevar -c <capacidad> orden` (authd pide la contraseña de un administrador).

| Capacidad | Permite |
|---|---|
| `update.stage` | Instalar actualizaciones firmadas (syscalls 102–107, 109) |
| `update.commit` | Confirmar un arranque de prueba: solo init (PID 1) |
| `system.write` | Reservada al kernel |
| `disk.raw` | Operaciones de bloque |
| `net.admin` | Configurar la red (syscall 65) y escuchar en puertos < 1024 |
| `net.bind` | (4.0.0) Solo escuchar en puertos < 1024 (`bind`), sin poder configurar la red: la que tiene `httpd`. `net.admin` también lo permite |
| `power` | Apagar y reiniciar |
| `sys.nice` | Subir la prioridad, también de otros procesos |
| `config` | Escribir la configuración del sistema |
| `svc.admin` | Arrancar y parar servicios |
| `lx` | Subsistema Linux (modo alojado) |
| `ipc.register:*` | Registrar canales no reservados |
| `ipc.register:<n>` | Registrar el canal reservado `<n>`: uc, config, events, svc, notify, desktop |

Los programas del volumen de sistema pueden tener capacidades de fichero
(`/lib/pyos/filecaps`); los de terceros, no.

## 4. Canales con nombre y servicios del sistema

| Canal | Servicio | Mensajes |
|---|---|---|
| `svc` | svcd | `{"op": "status"}`, `start`/`stop`/`restart` (necesita `svc.admin`), `health` |
| `config` | confd | `get`, `set` (necesita `config`), `list`, suscripción |
| `events` | eventd | `pub`, `sub`, `history` |
| `uc` | ucd | `estado`, `historial`, `volver` |
| `net` | netd (4.0) | `estado`, `reglas`, `aplicar` (necesita `net.admin`), `diagnostico` |
| `desktop` | LOOK | `open`, `draw`, `title`, `close` (ver §6) |

4.0: todos estos servicios (menos `svc` y `desktop`) hablan el contrato versionado de
`docs/API_SERVICIOS.md` (`{"v": 1, "op": ...}`, errores con código); `/lib/svcapi.py` trae
`svc_call(canal, op, args)`.

Un servicio propio se define en `/etc/svc/<nombre>.svc` (`name`, `exec`, `args`, `description`,
`requires`, `restart`, `ready: chan <canal>`, `mem`, `cpu`, y desde la 4.0 `heartbeat: <canal>`:
svcd le pide `contrato` cada 5 s y lo reinicia si se cuelga) y se habilita en `/etc/svc/enabled`.
Recibe las capacidades de usuario.

## 5. Bus de eventos

Temas con puntos (`a-z0-9_.`). `uc.*` solo los publica quien tiene `update.stage`; `sys.*`, init
y los servicios del sistema; el resto, cualquiera. `notify.<algo>` con `{"text": "..."}` aparece
como aviso en LOOK y en `notify --historial`.

## 6. LOOK

**`LOOK_API` 1** (apps dentro del proceso de LOOK, sin cambios desde la 1.x): un fichero en
`/usr/local/share/look/apps/` que añade `(nombre, icono, constructor)` a `LOOK_APPS`; el
constructor devuelve una subclase de `Window` (`draw_content`, `on_key`, `on_mouse`, `tick`).

**`LOOK_API` 2** (ventanas de otros procesos):

```python
include("/lib/look2.py")
w = LookWindow("Mi app", 400, 300)
w.draw([("rect", 0, 0, w.w, w.h, 0xFFFFFF), ("text", 10, 10, "hola", 0x000000)])
for ev in w.events(1000):     # key, mouse, resize, close
    ...
```

Órdenes: `rect`, `frame`, `text`, `vgrad` (coordenadas del contenido, colores `0xRRGGBB`), como
mucho 2000 por dibujo. Si la app muere, LOOK cierra su ventana; si no lee sus eventos, se
pierden. Plantilla: `python3 -m pyos.tools.sdk nuevo holaventana ventana`.

**Juegos** (5.0.0): un programa más un fichero `.game` que lo registra en el lanzador y en
`arcade`; récords por usuario con `/lib/games.py`. Plantilla: `python3 -m pyos.tools.sdk nuevo
holajuego juego`. Todo en [`JUEGOS.md`](JUEGOS.md).

## 7. Paquetes

**`PYOSPKG 1`** (sin firma): cabecera `PYOSPKG 1`, líneas `name:`, `version:`, `description:`,
`depends:`, y por cada fichero `file <ruta> <tamaño>` + bytes + `\n`; termina en `end`.
`python3 -m pyos.tools.sdk empaquetar <dir>`.

**`PYOSPKG 2`** (firmado, SPEC_UC §8.2): `PYOSPKG 2`, `manifest <n>` + un manifiesto `UCPKG 1`
(`name`, `version`, `channel`, `key_id`, `depends`, y `file: <ruta> sha256=<hex> size=<n>` por
fichero), `sig <n>` + su firma `UCSIG 1`, `description:` opcional y los ficheros como en la v1.
El kernel verifica la firma con el almacén de claves (syscall 110) y pkg comprueba cada fichero.
`python3 -m pyos.tools.sdk firmar <dir> <clave>`: el sistema solo lo acepta si la clave está en
su almacén (la añade la raíz). Si no, distribuya el paquete sin firma.

**`PYOSPKG 3`** (4.0, paquetes de TERCEROS): como el 2, con un manifiesto `UCPKG 2`
(`name`, `version`, `issuer`, `key_id`, `depends`, `conflicts`, `caps`, `file: ...`). Se firma
con TU clave de editor, no con las de PyOS:

```
python3 -m pyos.tools.sdk clave mi.editor mi.key     # imprime «key mi.editor <pubkey hex>»
python3 -m pyos.tools.sdk firmar3 miapp mi.key       # PKGINFO: name, version, description,
                                                     # depends, conflicts, caps, issuer
```

El kernel lo verifica (syscall 132) solo con el anillo de claves de terceros de cada equipo
(`/etc/pyos/pkgkeys`), que mantiene su administrador: `elevar pkg clave añadir mi.editor <pubkey>
"Mi nombre"` / `pkg clave revocar mi.editor`. Ese anillo nunca vale para las actualizaciones
del sistema. `caps` son las capacidades que tus programas podrán tener como mucho (de las que
authd concede: nunca `auth`, `update.commit` ni `system.write`). pkg las escribe como techo en
`/etc/pyos/apps.policy` y el kernel lo aplica aunque el programa se eleve. Repositorio remoto:
una carpeta con `INDEX` (`<paquete> <versión> <fichero.pkg> <sha256>`) y los `.pkg`, servida por
https; el usuario la añade a `/etc/pyos/repos`.

pkg instala en `/usr/local/...` lo que el paquete declara en `/bin`, `/sbin`, `/lib` o
`/usr/share` (el sistema es de solo lectura) y el sistema lo encuentra en su sitio por la ruta
de respaldo. No puede tocar `/var/pkg`, `/proc`, `/dev` ni ficheros de otros paquetes. Un
paquete de terceros (`PYOSPKG 3`) solo puede traer ficheros en `/bin`, `/sbin`, `/lib`,
`/usr/share`, `/usr/local` y `/opt`: nada en `/etc` ni en `/home` (4.0.0: un `.svc` o un
`/etc/pyos/repos` de un paquete se saltaba el techo de lo que declaró). `PYOSPKG 1` y `2`
(locales sin firma o del sistema) los instala root a sabiendas y siguen como en la 3.x.

## 8. Actualizaciones del sistema

Formatos `UCMANIFEST 1`, `UCSIG 1`, `UCKEYREC 1` y `PYOSUCB 1`: `SPEC_UC.md` §5 y §6. Las
publica el propietario con `pyos/tools/release.py`; un tercero no puede firmar actualizaciones
del sistema.

**Sello de tiempo (2.0.1).** `UCTIME 1` dice cuál es la última versión de un canal. ASCII
imprimible, líneas con `\n`, como mucho 1024 bytes, campos en este orden exacto:

```
UCTIME 1
channel: stable
version: 2.0.1
manifest: <sha256 en hexadecimal del uc-manifest-v2.0.1>
issued: 2026-11-24T18:00:00Z
expires: 2026-12-29T18:00:00Z
key_id: pyos-timestamp-1
end
```

La firma es un `UCSIG 1` normal (`key_id` + `ed25519` de los bytes exactos del sello). Las claves
que pueden firmarlo están en `/usr/share/pyos/uc-timestamp.keys` (`UCTSKEYS 1`, una línea
`key: <key_id> <clave pública hex> <canales separados por comas>` por clave), dentro del volumen
de sistema verificado. Se publican como `uc-timestamp-<canal>` y `uc-timestamp-<canal>.sig` en la
Release con etiqueta `uc-timestamp`. `release.py keygen-timestamp <dir>` crea la clave y
`release.py timestamp <clave> <manifiesto> <salida>` firma el sello (35 días por defecto).
