# Contratos de los servicios de PyOS (4.0.0)

Los servicios del sistema se hablan por canales con nombre (`chan_connect`, `/lib/chan.py`). El
kernel sella la identidad del que pide (uid y capacidades) al conectar; los permisos los comprueba
cada servicio con esa identidad. Desde la 4.0.0 hay un **contrato versionado** común, implementado
en `/lib/svcapi.py`.

## Versión 1

Petición:

```
{"v": 1, "op": "<operación>", ...argumentos}
```

Respuesta correcta:

```
{"v": 1, "ok": true, ...resultado}
```

Respuesta de error:

```
{"v": 1, "ok": false, "error": {"code": "<código>", "msg": "<texto para personas>"}}
```

| Código | Cuándo |
|---|---|
| `peticion` | El mensaje no es un dict, `v` no es un entero o falta `op` |
| `version` | El servicio no entiende esa versión; `error.supported` lista las que sí |
| `op` | Operación desconocida |
| `permiso` | La identidad del que pide no tiene permiso (se pide con `elevar`) |
| `valor` | Un argumento no es válido |
| `ocupado` | El servicio está haciendo otra cosa; reintentar más tarde |
| `fallo` | La operación se intentó y no salió (el texto dice por qué) |
| `interno` | Fallo del propio servicio, o respuesta sin contrato |

Los códigos son datos del protocolo: no se traducen. `msg` sí sale en el idioma del sistema.

Todo servicio con contrato responde además a `contrato`:

```
{"v": 1, "ok": true, "service": "config", "versions": [1],
 "ops": [{"op": "get", "cap": null, "desc": "..."}, ...]}
```

`cap` es informativo (la capacidad que suele hacer falta); quien decide es el servicio.

### Desde un programa

```python
include("/lib/chan.py")
include("/lib/svcapi.py")

try:
    r = svc_call("config", "get", {"key": "sys.idioma"})      # {"value": "es"}
except SvcError as e:
    print(e.code, e.msg)
```

## Compatibilidad con la 3.x

Un mensaje **sin** `v` es del formato de la 3.x: el servicio lo atiende exactamente igual que en
la 3.x (mismas claves en la respuesta, sin `v`, sin `ok` y sin las claves internas que el servicio
usa para elegir el código). Los clientes de la 3.x (`conf`, `uc`, `usuarios`, `elevar`, `login`,
LOOK) no cambian. `tests/test_svcapi.py` comprueba los dos formatos en cada servicio.

Política de versiones: una versión nueva del contrato se añade a `SVC_VERSIONS` sin quitar las
anteriores mientras haya clientes que las usen. Un cambio que rompa la versión 1 exige versión 2.

## Servicios

### `config` (confd)

| Operación | Argumentos | Resultado | Capacidad |
|---|---|---|---|
| `get` | `key` | `value` (o `None`) | — |
| `list` | `prefix` | `values` | — |
| `set` | `key`, `value` | — | `config` (sin ella, solo `sys.idioma` y `acc.*`) |
| `unset` | `key` | — | `config` |

### `uc` (ucd)

| Operación | Argumentos | Resultado | Capacidad |
|---|---|---|---|
| `estado` | — | `info`, `history` | — |
| `historial` | `n` | `history` | — |
| `volver` | — | `ok`, `result` | `update.stage` |
| `buscar` | — | `status`, `output` (al terminar uc-lite) | — |
| `descargar` | — | `status`, `output` (al terminar uc-lite) | — |

`buscar` y `descargar` responden cuando termina el trabajo; mientras tanto, otra operación de ese
tipo responde `ocupado`.

### `auth` (authd)

Las 18 operaciones de la cabecera de `/sbin/authd.py` (`elevate`, `verify`, `setup`, `users`,
`passwd`, `user_add`, `user_del`, `guest`, `guest_end`, `recover`, `autologin`, `groups`,
`group_add`, `group_del`, `group_member`, `crypt`, `crypt_on`, `crypt_key`). Las de login piden la
capacidad `auth` y responden `permiso` a cualquier otro. Las que cambian cuentas, grupos o el
cifrado piden la contraseña de un administrador en la pantalla de confianza.

### `events` (eventd)

| Operación | Argumentos | Resultado |
|---|---|---|
| `pub` | `topic`, `data` | `seq` |
| `sub` | `topics` (lista de prefijos) | — |
| `history` | `n` | `lines` |

Con el contrato, `pub` y `sub` responden siempre (en la 3.x solo respondían si había error). Los
eventos de una suscripción llegan con el formato de siempre, `{"topic", "data", "from", "seq"}`:
se distinguen de las respuestas porque traen `topic` y no `v`. Publicar en `uc.` pide
`update.stage`; en `sys.`, ser init o un servicio del sistema (`permiso` si no).

### `net` (netd, 4.0.0)

Servicio obligatorio, con su propio uid (8), que solo tiene `net.admin` y su canal. El canal
`net` está reservado: ningún otro proceso puede registrarlo. Solo habla el contrato v1.

| Operación | Argumentos | Resultado | Capacidad |
|---|---|---|---|
| `estado` | — | `net` (como `net_info`), `rules`, `default_in`, `default_out`, `counts` | — |
| `reglas` | — | `rules` (con `hits`), `default_in`, `default_out`, `counts` | — |
| `aplicar` | `rules`, `default_in`, `default_out` | `rules` (cuántas), `saved` | `net.admin` |
| `diagnostico` | — | `checks`: `[{check, ok, detail}]` (interfaz, gateway, dns) | — |

`aplicar` sustituye todas las reglas: el kernel las valida todas y aplica o todas o ninguna
(`fw_set`). netd las guarda en `/etc/pyos/firewall.rules` y las vuelve a aplicar al arrancar.
La orden de usuario es `cortafuegos`.

### Latido (svcd, 4.0.0)

svcd envía `{"v": 1, "op": "contrato"}` cada 5 s a los servicios con `heartbeat=<canal>`
(confd, eventd, ucd, netd). Si un servicio no contesta en 2 s dos veces seguidas, svcd lo da
por colgado: publica `sys.service.hung`, lo mata y aplica su política `restart:`. Cualquier
servicio con contrato v1 lo soporta sin cambios.
