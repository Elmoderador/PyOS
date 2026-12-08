# PyOS 4.0.0 — Fase 1: contratos de servicios versionados

Estado: **implementada y validada en la máquina emulada** (sección 4).

## 1. Qué hay

- `/lib/svcapi.py`: contrato v1 común. Petición `{"v": 1, "op", ...}`, respuesta
  `{"v": 1, "ok": true, ...}` o `{"v": 1, "ok": false, "error": {"code", "msg"}}`, 8 códigos
  estables (`peticion`, `version`, `op`, `permiso`, `valor`, `ocupado`, `fallo`, `interno`),
  operación `contrato` (descubrimiento) y `svc_call()` para los clientes.
- Versión desconocida → `version` con `supported`. Operación desconocida → `op`. Mensaje mal
  formado → `peticion`. Nunca se ejecuta una operación con un mensaje que no pasa `svc_check`.
- Servicios con contrato: `config` (confd), `uc` (ucd), `auth` (authd, 18 operaciones),
  `events` (eventd).
- Documentación: `docs/API_SERVICIOS.md`.

## 2. Compatibilidad

Los mensajes sin `v` (formato 3.x) se atienden igual que en la 3.1.0: los manejadores de la 3.x
no se han tocado salvo para marcar cada error con una clave interna `_code`, que `svc_legacy()`
quita antes de responder a un cliente 3.x. No se ha migrado ningún cliente existente: no hace
falta y así cada cliente 3.x sigue siendo una prueba de compatibilidad.

Decisión: no se migra `conf`, `uc` ni LOOK a `svc_call` en esta fase. Migrarlos no aporta nada
al usuario y quitaría la cobertura del formato antiguo; se hará cuando haya una v2 o cuando un
cliente necesite el código de error.

## 3. Ficheros

| Fichero | Cambio |
|---|---|
| `userland/lib/svcapi.py` | Nuevo |
| `userland/sbin/confd.py` | `OPS`, `_code` en errores, respuesta v1/legacy |
| `userland/sbin/ucd.py` | `OPS`, `_code`, clientes v1 en los trabajos `buscar`/`descargar` |
| `userland/sbin/authd.py` | `_code` en los 5 «no permitido», contrato de 18 operaciones |
| `userland/sbin/eventd.py` | `OPS`, `handle_v1` (`pub` devuelve `seq`) |
| `locale/{en,pt,ca,eu,gl,de,fr,it}/sistema.json` | 7 textos nuevos de `svcapi` |
| `docs/API_SERVICIOS.md` | Nuevo |
| `tests/test_svcapi.py` | Nuevo (6 pruebas) |

## 4. Pruebas

- `tests/test_svcapi.py`: 4 unitarias de la biblioteca (comprobación del mensaje, conversión
  v1↔3.x, despacho con el manejador 3.x, cliente `svc_call`), 1 que comprueba que el contrato de
  authd lista exactamente las operaciones que atiende, y 1 de sistema que habla v1 y 3.x con `config`, `uc`, `auth` y `events`
  dentro de la máquina emulada, incluidos versión no soportada, operación desconocida y
  `permiso` para un usuario normal. **6 pasan.**
- `python -m pyos.tools.i18n comprobar`: 0 problemas.
- Regresión de clientes 3.x (conf, uc, seguridad, IPC, servicios, i18n, chunkparse, cachés,
  todas las `test_v3_*`): ver resultado abajo.

26 ficheros de prueba (svcapi, conf, uc, uc_sys, uc_avisos, uc_tipos, sec, secureui_acciones, ipc,
svc2, a11y_i18n, chunkparse, inccompile, inccompile_sys, pvmcache y las 11 `test_v3_*`):
**341 pasan, 2 omitidas, 0 fallan** (19 min 27 s). Las omitidas no dependen de esta fase:
`test_pvmcache` necesita CPython 3.6 y `test_uc_tipos` la rama v2.0.1 del repositorio git, y
ninguna de las dos está en el entorno de pruebas.

Suite completa con las fases 0 y 1 (883 pruebas): **880 pasan, 3 omitidas, 0 fallan**
(39 min 39 s). Omitidas: `test_migrate` (faltan mtools/sgdisk/dosfstools), `test_pvmcache`
(sin CPython 3.6) y `test_uc_tipos` (sin la rama v2.0.1).

## 5. Pendiente

- Los servicios que no son del sistema base (httpd, demonios de paquetes) no tienen contrato; no
  hablan por canales con el formato dict, así que no aplica.
- `svc_call` no tiene tiempo de espera propio: depende de `chan_recv`, como los clientes 3.x.
