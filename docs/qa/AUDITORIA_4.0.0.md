# PyOS 4.0.0 · Auditoría integral de la candidata, reparación y validación

Fecha: 2026-12-05. Trabajo hecho sobre una copia independiente de la candidata
(`PyOS-v4.0.0-candidata.zip`); la rama original no se ha tocado. Sin commits, sin
publicaciones, sin claves nuevas ni cambiadas, sin pruebas en hardware real.

## 1. Resumen ejecutivo

- **Hallazgos**: 16 de la auditoría 1/5 (A1–A16) y 8 nuevos de las auditorías 2/5–5/5
  (B1–B8). De ellos, **22 defectos confirmados corregidos** (A1–A15, B1, B3–B8), **1 mejora
  preventiva aplicada** (B2) y **1 límite de diseño documentado sin cambiar** (A16).
- **Críticas abiertas: 0. Altas abiertas: 0.** A7 se ha tratado como CRÍTICA.
- **Suite completa**: dos pasadas de 996 pruebas. 1.ª: 992 pasadas, 1 fallada, 3 omitidas; el
  fallo (`test_tty_accion`) era una regresión de la corrección de A12 y está corregido.
  2.ª (final): 992 pasadas, **1 fallada**, 3 omitidas; el fallo
  (`test_elevar_programa_ajeno_avisa_y_tres_fallos_cancelan`) es **intermitente y sin causa
  identificada** (§7 bis).
- **QEMU + OVMF** (normal y con la página 0 protegida), imagen de desarrollo construida desde la
  copia corregida: los 6 criterios de arranque hasta LOOK, sin errores.
- **Decisión** (5 dic): sin vulnerabilidades críticas ni altas abiertas, pero **la validación no
  estaba completa** por ese fallo intermitente (§9).
- **Actualización (8 dic): causa encontrada y corregida** (§7 ter). Suite completa: 992
  pasadas, 0 falladas, 5 omitidas; el test intermitente, 20 de 20; QEMU + OVMF, los 6 criterios.

Tipos: **VC** vulnerabilidad confirmada (reproducida) · **DC** defecto confirmado ·
**S** sospecha · **MP** mejora preventiva · **O** observación.

## 2. Alcance de las cinco auditorías

| # | Áreas | Cómo |
|---|---|---|
| 1/5 | kernel, authd, capacidades, IPC, svcd | informe previo (A1–A16), reproducido otra vez aquí |
| 2/5 | memoria y cuotas de la PVM, planificador, syscalls, compilador, sandbox | batería de escapes y de coste de la PVM, ganchos de usuario llamados desde C |
| 3/5 | login, pantalla segura, cifrado, confd, eventd, ucd, netd | clientes que no leen, mensajes malformados, inundación de conexiones y de contraseñas |
| 4/5 | PyStorage y cuotas, PyPackage y firmas de terceros, PyNet y cortafuegos | paquetes firmados por un tercero fuera de su sitio, agotamiento de inodos, fuzz de reglas |
| 5/5 | LOOK y CC, actualizaciones y vuelta atrás, i18n y a11y, integración | suite completa, catálogos, arranque en QEMU |

No auditado a fondo (se cubre solo con la suite existente): el Update Center por dentro
(manifiestos, A/B, vuelta atrás), LOOK/CC como interfaz y la construcción criptográfica del
cifrado de volumen (sigue experimental y sin revisión externa).

## 3. Hallazgos

| Id | Sev. | Tipo | Resumen | Estado |
|---|---|---|---|---|
| A1 | ALTA | VC | authd se cae con `{"op": []}` | Corregido |
| A2 | ALTA | VC | 16 conexiones mudas llenan la cola de authd | Corregido |
| A3 | ALTA | VC | Respuestas sin leer agotan el envío de authd: colgado | Corregido |
| A4 | ALTA | VC | Un cliente que no lee congela svcd | Corregido |
| A5 | ALTA | VC | Agotar descriptores de svcd ⇒ mata servicios sanos | Corregido |
| A6 | ALTA | VC | Llenar los 8 MiB de IPC ⇒ svcd mata los servicios con latido | Corregido |
| A7 | **CRÍTICA** | VC | `svc.admin` ⇒ código propio como uid 0 (`../` + `uid: 0`) | Corregido |
| A8 | ALTA | VC | La pantalla de aprobación no muestra argv ni cwd | Corregido |
| A9 | MEDIA | VC | Techo de `apps.policy` saltado elevando `/bin/python.py <app>` | Corregido |
| A10 | MEDIA | DC | `apps.policy` falla abierta | Corregido |
| A11 | MEDIA | DC | Dependencia circular ⇒ svcd muere | Corregido |
| A12 | MEDIA | DC | authd ocupado mientras dura lo elevado; pantalla sin plazo | Corregido |
| A13 | MEDIA | DC | Tabla de 64 procesos sin límite por usuario | Corregido |
| A14 | BAJA | DC | Salida elevada de 64 KiB no llega (EMSGSIZE) | Corregido |
| A15 | BAJA | S→DC | Reinicio de authd ⇒ no se borra la carpeta del invitado | Corregido |
| A16 | INFO | MP | Descendientes de lo elevado conservan las capacidades | Documentado (`LIMITATIONS.md` §6 ter) |
| B1 | ALTA | VC | Un cliente que no lee congela confd, ucd y netd; svcd los reinicia en bucle | Corregido |
| B2 | BAJA | MP | Muchas conexiones podían agotar los descriptores de un servicio | Mejora aplicada (no se reprodujo) |
| B3 | MEDIA | VC | `passwd` fallido en bucle ocupa authd (dormía en su bucle) | Corregido |
| B4 | ALTA | VC | `__index__` de una clase de usuario salta la cuota de memoria de la PVM | Corregido |
| B5 | MEDIA | VC | `expandtabs` contaba como mucho 1 MiB por carácter: 200 MB con cuota de 64 MiB | Corregido |
| B6 | ALTA | VC | Un paquete de terceros (PYOSPKG 3) deja `/etc/svc/*.svc` con el uid de netd y reescribe el cortafuegos sin `net.admin` | Corregido |
| B7 | MEDIA | VC | Con cuota de disco, un usuario agota los inodos de todos (root incluido) | Corregido |
| B8 | BAJA | DC | `poll()` sobre `/dev/tty` siempre «listo»: ningún plazo de lectura funcionaba | Corregido |

Observaciones sin defecto confirmado (O): ver §6.

## 4. Detalle de los hallazgos nuevos (B1–B8)

**B1 · ALTA · VC.** *Causa raíz*: confd, ucd y netd enviaban la respuesta con un `chan_send`
bloqueante y sin límite de clientes; un cliente que no lee llena la cola y el servicio queda
bloqueado; el latido falla y svcd lo reinicia en bucle. *Reproducción*: 80 peticiones sin leer
contra `config`, `uc` y `net` (eventd no se veía afectado). *Corrección*: admisión común
`svc_admit()` en `svcapi.py` (24 conexiones, 4 por persona), cierre de la conexión cuando el
envío falla y captura de cualquier excepción por petición. *Prueba*: `test_b1_*`.

**B2 · BAJA · MP.** Las mismas conexiones podrían agotar los 64 descriptores de un servicio; no
se reprodujo (los servicios ya cerraban). Queda cubierto por `svc_admit()`. *Prueba*: `test_b2_*`.

**B3 · MEDIA · VC.** *Causa raíz*: `op_passwd` dormía 1,5 s en el bucle de authd tras cada
contraseña antigua errónea: diez peticiones seguidas bloqueaban las elevaciones de todos.
*Corrección*: espera por uid (`COOLDOWN[("pw", uid)]`) que rechaza sin dormir. *Prueba*:
`test_b3_*` (10 consultas en menos de 3,5 s).

**B4 · ALTA · VC.** *Causa raíz*: las guardas de `limits.py` (`g_mul`, `g_imul`, `center`,
`ljust`, `rjust`, `zfill`, `expandtabs`, `to_bytes`, `round`, `replace`) solo comprobaban el
tamaño si el operando era `int`; un objeto con `__index__` no lo es, pero C lo convierte después.
*Reproducción*: `class A: __index__ → 10**8`; `[0] * A()` con cuota de 64 MiB reservaba 800 MB
(RSS del anfitrión 791 MB). Con 10**10 el kernel entero se quedaría sin memoria (UEFI comparte
un único espacio de direcciones). *Corrección*: `_index()` llama al gancho **una sola vez**,
comprueba el entero resultante y es ese entero el que llega a C (un gancho con estado no puede
devolver primero un valor pequeño y después uno enorme); si el gancho existe y falla, el error se
propaga. `__rmul__` y los usos legítimos siguen funcionando. Verificado también con CPython
3.6.15 (el intérprete de UEFI). *Pruebas*: `test_b4_*` (15).

**B5 · MEDIA · VC.** *Causa raíz*: `expandtabs` reservaba `len × min(tabsize, 1 MiB)`; con
`('\t'*20).expandtabs(10**7)` salían 200 MB. Existía también con enteros normales.
*Corrección*: se cuenta `tabuladores × tabsize + len`. *Prueba*: `test_b4_expandtabs_*`.

**B6 · ALTA · VC.** *Causa raíz*: `parse_files` de pkg solo prohibía `/var/pkg`, `/boot`,
`/proc`, `/dev`; un paquete firmado por un tercero (con techo `max=-`) podía crear cualquier
fichero que no existiera, de root: `/etc/svc/fw.svc` con `uid: 8` (el de netd). Al arrancarlo,
reescribió `/etc/pyos/firewall.rules` sin `net.admin`. También `/etc/pyos/repos`,
`/etc/pyos/quotas` o `/home/<persona>/...`. *Corrección*: un `PYOSPKG 3` solo admite rutas en
`/bin`, `/sbin`, `/lib`, `/usr/share`, `/usr/local` y `/opt` (documentado en `SDK.md`).
PYOSPKG 1/2 (los instala root a sabiendas) no cambian. Se probó además impedir en svcd que una
definición que no es la del sistema use el uid de un servicio del sistema, pero rompía
`test_matriz_de_permisos_entre_servicios` (que simula así un servicio comprometido): se
descartó y se documenta. *Prueba*: `test_b6_*`.

**B7 · MEDIA · VC.** *Causa raíz*: las cuotas de PyStorage contaban solo bloques; un fichero
vacío no ocupa bloques. *Reproducción*: con cuota de 8 bloques, el uid 1000 creó 253 ficheros
vacíos y agotó los 256 inodos: root ya no podía crear ficheros. *Corrección*: contabilidad de
inodos por uid en memoria (sin cambiar el formato) con límite proporcional a la cuota
(`inode_count × cuota / total_blocks`, mínimo 16), mantenida en crear, liberar y `chown`.
*Prueba*: `test_b7_*` (300 operaciones al azar con `iusage == scan_inodes()`).

**B8 · BAJA · DC.** *Causa raíz*: `_TTYOps.poll` devolvía siempre «legible», así que ni la
pantalla segura ni ningún lector de la consola podían tener plazo. Se encontró al corregir A12.
*Corrección*: `TTY.readable_for(proc)` (modo crudo o línea completa). *Prueba*:
`test_a12_la_pantalla_de_confianza_tiene_plazo`.

## 5. Correcciones de A1–A15 (causa raíz)

- **IPC** (`channels.py`): las respuestas sin leer de un extremo que se cierra pasan a cuenta
  del receptor (`hand_over`) y se descartan si a esa persona no le caben (A3); límites por uid
  ≥ 1000 de 2 MiB y 4 MiB para todas las personas (A6) y 4 conexiones pendientes por persona en
  cada canal (A2).
- **Procesos** (`table.py`, `manager.py`): 32 por persona y 12 reservados al sistema (A13).
- **authd**: rechaza peticiones con tipos inesperados y captura todo error por petición (A1);
  bucle concurrente con plazo por conexión, límites por uid y envíos no bloqueantes (A2, A3);
  lo elevado corre en un proceso hijo y la respuesta llega al terminar, hasta 4 a la vez (A12);
  salida recortada a 48 KiB contando bytes codificados (A14); la pantalla muestra la orden
  (argv entre comillas, saneada), la carpeta de trabajo y el techo de `apps.policy`, y el motivo
  marcado como texto de quien pide (A8); el techo del script se aplica al elevar un intérprete
  (A9); plazo de 2 min y espera creciente tras cancelar o agotar el plazo (A12); la carpeta del
  invitado se deduce de su uid, sin depender de la memoria de authd (A15).
- **svcd/svc**: nombres de servicio validados; una definición de `/etc/svc` solo cuenta si es
  de root y no la puede escribir nadie más, y nunca con `uid: 0` (A7); detección de ciclos
  (A11); clientes no bloqueantes con límite y cierre por inactividad (A4); un `EMFILE`/`ENOBUFS`
  propio de svcd ya no se atribuye al servicio vigilado (A5, A6).
- **apps.policy** (kernel y userland, mismo análisis): falla cerrada y avisa por línea (A10).

## 6. Sospechas y observaciones (sin cambio)

- **O1** · `''.join(x for ...)` con un generador por comprensión recorre el iterable entero
  antes de cortar a 200 000 elementos (1 s por millón). Es CPU del propio proceso, expropiable
  (peor rodaja 0,00 s), equivalente a un bucle infinito: no es una vulnerabilidad.
- **O2** · `uc descargar` no pide capacidad: cualquiera puede lanzar la descarga y verificación
  (no la instalación). Consume red y el espacio de `/var/lib/uc`, siempre el de una versión.
- **O3** · `PYOSPKG 1/2` pueden escribir en `/etc` (los instala root). Documentado.
- **O4** · Una definición de `/etc/svc` escrita por root puede usar el uid de un servicio del
  sistema (ver B6). Documentado.
- **A16** · Los descendientes de un programa elevado heredan sus capacidades sin caducidad
  (modelo tipo `sudo`). Documentado en `LIMITATIONS.md` §6 ter.
- Sin escape encontrado de la PVM: batería de 60+ intentos (atributos dunder, `format`,
  `str.format` anidado, marcos y generadores, tipos opacos); solo se exponen tipos y builtins
  permitidos. Fuzz del cortafuegos (`Firewall.load` con tipos al azar): solo `FirewallError`.

## 7. Validación

| Comprobación | Resultado |
|---|---|
| Referencia (candidata, antes de la auditoría) | 947 pasadas, 1 omitida, 0 falladas |
| Suite completa, 1.ª pasada sobre la copia corregida | 992 pasadas, 1 fallada (`test_tty_accion`), 3 omitidas, 50 min 36 s |
| `test_tty_accion` tras corregir `secureui.py` | pasa (con `test_auditoria_400` y `test_v3_sesiones`: 60 pasadas) |
| Suite completa, 2.ª pasada (final, con todos los cambios) | 992 pasadas, 1 fallada, 3 omitidas, 52 min 20 s |
| Omitidas de más (2) | `test_compat_201` necesita el historial git (la copia no es un repositorio). Ejecutadas en un clon de la rama original con los cambios encima: pasan (36 pasadas, 1 omitida, la misma que en la referencia) |
| Pruebas nuevas | `tests/test_auditoria_400.py`: 48 |
| Antes/después | las 48 sobre el código original: 40 fallan; las 8 que pasan son B2 (4, preventiva), B1[events] (no afectado), dos de B4 (usos legítimos) y A5 |
| A5 sobre el original | la prueba de sistema depende del momento del latido: falla 2 de 4 veces en el original y pasa 3 de 3 en la copia corregida; la reproducción determinista es la del informe 1/5 (`exp_svcd.py e4`) |
| B4 con CPython 3.6.15 | correcto (script directo: pytest no arranca en ese 3.6 de este entorno) |
| Catálogos | `i18n comprobar`: 0 problemas; 412,4 KiB (< 460 KiB). 10 textos nuevos traducidos a en, pt, ca, eu, gl, de, fr, it; «Motivo: %s» retirado. Tras la 2.ª pasada los ficheros se reescribieron conservando el orden de claves original (mismo contenido; `i18n comprobar` y `test_a11y_i18n` repetidos: 34 pasadas). Los ~200 textos de la 3.x siguen sin aplicar (no se ha tocado el límite) |
| QEMU 8.2.2 + OVMF | imagen de desarrollo desde la copia corregida, 6/6 criterios, sin errores (LOOK a 116,6 s, TCG sin KVM) |
| QEMU + OVMF con la página 0 protegida | 6/6 criterios, sin errores |
| Servicios, capacidades, autenticación, KCFS, paquetes, cortafuegos, CC/LOOK, actualización y vuelta atrás | cubiertos por la suite completa (`test_svc2`, `test_v3_servicios`, `test_caps`, `test_pysecurity4`, `test_v3_sesiones`, `test_kcfs*`, `test_pypackage`, `test_pkg*`, `test_netsec`, `test_v3_look`, `test_uc*`, …) |

## 7 bis. Fallo intermitente sin resolver

`tests/test_v3_sesiones.py::test_elevar_programa_ajeno_avisa_y_tres_fallos_cancelan` falló en
la 2.ª pasada completa: tras dos «Contraseña incorrecta.» no apareció la tercera petición y la
máquina llegó al plazo de 90 s de la prueba (en una ejecución normal termina a los 9,3 s).
Pasó en la 1.ª pasada y en todas las repeticiones posteriores: 4 + 15 seguidas en el mismo
proceso, 3 con el fichero entero, 3 con dos núcleos saturados (en la copia y en la candidata
original, con los mismos tiempos) y 8 haciendo que un programa elevado termine justo durante la
pantalla de contraseña (hipótesis de interferencia de los procesos auxiliares de authd: no se
confirma). pytest recortó la salida y no hay más datos. **Causa no identificada.** Pasa por
código que ha cambiado en esta auditoría (pantalla de confianza con plazo, `poll` del tty,
authd concurrente), así que no se puede descartar que lo haya introducido ella.

## 7 ter. Causa del fallo intermitente (8 dic) y corrección

**Causa (confirmada, se reproduce siempre).** `TtyUI.ask` (`/lib/secureui.py`, pantalla de
contraseña en modo texto) leía el teclado en bloques de hasta 64 bytes y, al encontrar Intro,
**tiraba el resto del bloque**. Además usaba lo tecleado antes de que apareciera la petición,
según el momento. La prueba esperaba «Contrase», que también aparece en «Contraseña
incorrecta.», así que a veces tecleaba la siguiente contraseña antes de que saliera la
petición. Si esa pulsación y la siguiente acababan en la misma lectura, se perdía una: dos
«Contraseña incorrecta.» y la máquina esperando la tercera hasta el plazo de 90 s. Es lo que
se vio. Se reproduce siempre tecleando dos contraseñas de golpe: 2 intentos en vez de 3.

**Corrección.**
- `TtyUI.ask` descarta lo tecleado **antes** de mostrar la petición (`_drain`): lo que llega
  antes de verla no va dirigido a ella, como en las pantallas seguras de otros sistemas.
- Lo que llega **después** se reparte entre los campos: «ana⏎clave⏎» de golpe ya no pierde la
  contraseña.
- La prueba espera ahora a la petición («Contraseña de ana: »).
- Prueba nueva: `test_secureui_acciones.py::test_tty_lo_tecleado_antes_se_descarta_y_lo_de_despues_no_se_pierde`.
  Falla con el código anterior (sale usuario «tecleado-antes» y contraseña «ana») y pasa con el
  nuevo.

GfxUI (la pantalla gráfica) no cambia: lee un evento cada vez.

**Validación.**
- `test_elevar_programa_ajeno_avisa_y_tres_fallos_cancelan`: 20 de 20, con QEMU ocupando a la
  vez el otro núcleo.
- Pantalla segura, sesiones, Ctrl+Alt+Supr, grupos, apagones, cifrado, auditoría y
  compatibilidad 2.0.1: 82 pasadas.
- Suite completa: **992 pasadas, 0 falladas, 5 omitidas** (56 min). Las 5 omitidas:
  - `test_compat_201` (2) y `test_uc_tipos` (1): necesitan el historial git de la 2.0.1;
  - `test_migracion_400` y `test_pvmcache`: necesitan el código de la 3.1.0 y CPython 3.6.
  Esas dos se han ejecutado aparte con `PYOS_SRC_310` y `PY36`: **26 pasadas**.
- QEMU + OVMF con una imagen de desarrollo construida desde este código: los 6 criterios
  (`docs/qa/RESULTADOS_4.0.0.md`).

## 7 quater. Pantalla de pánico gráfica (8 dic, tarde)

Al revisar KCFS en VirtualBox, el propietario pidió una pantalla en vez de solo texto. Cambio en
`kernel/kcfs.py` (`_gfx_screen`, paso nuevo del pánico, después de guardar el informe en la ESP);
diseño y reglas en `docs/KCFS.md`, «Pantalla de pánico». Lo que se ha comprobado:

- `tests/test_kcfs_pantalla.py` (8 nuevas) y `tests/test_kcfs.py`: 31 pasadas. Cubren: dibujo
  encima del texto sin escrituras en disco, filas inferiores libres en 640×480, 800×600 y
  1024×768, framebuffer lento (no dibuja), fallo del framebuffer y plazo agotado (fallo
  secundario, queda el texto), sin framebuffer, arranque de prueba.
- Suite completa con el paso nuevo: **994 pasadas, 0 falladas, 3 omitidas** (57 min, con
  `PYOS_SRC_310` y `PY36`; las 3 omitidas necesitan el historial git). Después solo cambió la
  colocación del pie y el formato de la pila en la pantalla, probado con las 31 de arriba y en QEMU.
- QEMU + OVMF: validación de arranque SUPERADA (6 criterios) y pánico forzado con la pantalla
  nueva (`docs/qa/RESULTADOS_4.0.0.md`).
- Sin probar: VirtualBox y hardware físico. En un arranque de prueba de una actualización la
  máquina se reinicia enseguida y la pantalla apenas se ve (no se ha añadido ninguna espera).

## 8. Limitaciones del entorno

- Sin hardware UEFI físico, sin VirtualBox, sin build firmada (la imagen de QEMU es de
  desarrollo, con claves desechables de pruebas). No se ha generado ni tocado ninguna clave.
- QEMU sin KVM (emulación TCG): los tiempos de arranque no son representativos.
- La suite corre con CPython 3.13 en la máquina emulada; el pytest de CPython 3.6 de este
  entorno no arranca (ctypes roto), así que 3.6 solo se ha usado para B4 y en el arranque UEFI.

## 9. Decisión sobre la RC

No quedan vulnerabilidades críticas ni altas conocidas sin resolver y el arranque en QEMU llega
a LOOK. Pero **no declaro la validación completa**: la última pasada de la suite tiene un fallo
intermitente sin causa identificada en el camino de la elevación, que esta auditoría ha
modificado. **Decisión (5 dic): todavía no apta para etiquetar la RC.** Pasos para que lo sea
(el 1 está hecho el 8 dic, §7 ter):

1. Aclarar el fallo del §7 bis (repetir la suite completa varias veces; si vuelve a fallar,
   capturar la salida entera de la máquina y no la que recorta pytest).
2. Que el propietario revise y confirme los cambios (parche adjunto).
3. Antes de la versión final, como ya estaba previsto: hardware físico, VirtualBox y build
   firmada con sus claves.
