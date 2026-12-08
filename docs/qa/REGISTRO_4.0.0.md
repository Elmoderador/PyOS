# PyOS 4.0.0 — registro de implementación (fases 3 a 11)

Registro de trabajo continuo: qué se ha hecho en cada fase, los ficheros, las decisiones y lo
aplazado. Las pruebas de cada fase se ejecutaron sueltas; la suite completa se pasa al final
(fase 11).

## Fase 3 — PyCore

- Latido de servicios en svcd: `heartbeat=<canal>` en `/lib/pyos/services` (o
  `heartbeat: <canal>` en un `.svc`). Se sondea con `{"v": 1, "op": "contrato"}` sin bloquearse.
  Con 2 fallos seguidos, `sys.service.hung` + SIGKILL + la política `restart:` de siempre. Cota
  de detección: 9,4 s; medida: 9,37 s. Con latido: confd, eventd, ucd y netd. authd no tiene,
  porque su bucle espera a la pantalla de confianza.
- `svc status <servicio>` muestra el latido.
- Los proveedores de `/proc` pasan de `kernel/main.py` a `kernel/procinfo.py` (`class
  ProcInfo`, de la que hereda `Kernel`). Los 18 son idénticos en AST a los de la fase 1.
- `/proc/<pid>/status` ya tenía instrucciones, ticks y memoria; con la fase 0, las instrucciones
  son correctas.
- Pruebas: `tests/test_pycore.py` (3).

## Fase 4 — Control Center

- Decisión: app interna de LOOK (`/lib/look/cc.py`) y no proceso aparte por `look2`. `look2`
  solo dibuja primitivas, sin widgets, y LOOK ya aísla el fallo de una app (`report`,
  `reap_broken`). Se carga la primera vez que se abre, así que no alarga el arranque del
  escritorio.
- Kit de componentes `/lib/look/kit.py`: barra lateral, tarjetas, listas, estados de carga,
  error y vacío, búsqueda, confirmación con el foco en «Cancelar», y `k_ask` (petición v1 con
  tiempo límite, sin colgar LOOK).
- Secciones: Panel, Actualizaciones, Seguridad (fase 5), Red y cortafuegos (fase 6), Registros y
  diagnóstico. Búsqueda interna con `/`. Todo funciona con teclado.
- Acciones administrativas (instalar, volver, reglas del cortafuegos): confirmación y `elevar`.
- Apertura medida en la máquina emulada: 28 ms, incluida la carga de `cc.py`. Sin medir en QEMU.
- Pruebas: `tests/test_cc.py` (11, una de ellas en LOOK).
- Traducciones: inglés hecho. Resto de idiomas pendiente para la fase 11 (sin traducir, se ve
  en castellano).

## Fase 5 — PySecurity 4.0

- `net.admin` dividido (hecho en la fase 0: `net.bind`).
- Políticas por aplicación: `/etc/pyos/apps.policy`, con una línea `<programa> max=<caps>|-`
  por programa. Es un techo de capacidades que el kernel aplica al ejecutar, aunque las conceda
  authd. Solo vale si es de root y nadie más puede escribirlo; si no, se ignora y se avisa. No
  se aplica a `/sbin` (no se puede dejar el sistema sin authd). Se relee al cambiar.
- **Defecto corregido en authd**: atendía de uno en uno sin tiempo límite. Un usuario que
  conectaba al canal `auth` y no enviaba nada impedía entrar y elevar a todos. Ahora espera
  2 s.
- Security Center en el CC: estado (pysecurity), sucesos, cuentas y grupos, políticas.
- Pruebas: `tests/test_pysecurity4.py` (4).

## Fase 6 — PyNet

- Cortafuegos en la pila IPv4 (`kernel/net/firewall.py`): entrada y salida; protocolo, puerto,
  uid (solo salida) y red remota. La primera regla que coincide gana. Por defecto se permite
  todo, como en la 3.x. Es con estado: las respuestas a lo abierto desde aquí entran. No filtra
  loopback. Contadores por regla.
- Syscalls 128 `fw_set` (net.admin) y 129 `fw_get`: ABI 4. Las anteriores no cambian. Se han
  ajustado las aserciones de `test_v3_identidad` y `test_kernel_arch` que fijaban la ABI a 3.
- `netd` (`/sbin/netd.py`): canal `net`, ahora reservado (si no, un usuario podía suplantarlo).
  Contrato v1: estado, reglas, aplicar (exige net.admin) y diagnóstico. Servicio obligatorio,
  con latido. Guarda las reglas en `/etc/pyos/firewall.rules` (suyo) y las aplica al arrancar.
  No usa confd, para no necesitar la capacidad `config`.
- Orden `cortafuegos`; sección Red y cortafuegos del CC.
- Pruebas: `tests/test_pynet.py` (7, con fuzzer IPv4 con reglas activas).
- **Aplazado: IPv6** (NDP, SLAAC, ICMPv6, AAAA). Es el trabajo de red más grande y el plan lo
  ponía detrás del cortafuegos. No cabe en esta tanda con pruebas de verdad, y las VMs usan NAT
  IPv4. No hay código a medias.

## Fase 7 — PyStorage

- Cuotas por uid en PyFS **sin cambiar el formato**. El uso se cuenta en memoria: se recorren
  los inodos al activar la primera cuota y después se actualiza en cada asignación,
  liberación, truncado y chown. Sin cuotas, el camino de siempre no cuenta nada. Al pasarse:
  ENOSPC «cuota de disco agotada». Propiedad probada con 300 operaciones al azar: el uso
  mantenido coincide siempre con el recuento.
- `/etc/pyos/quotas` (`<uid> <MiB>`, solo de root) se lee al arrancar. Syscalls 130
  `quota_set` (fs.admin) y 131 `quota_get` (cada uno ve el suyo; con fs.admin o audit, todos).
- Orden `almacenamiento` (volúmenes, inodos, caché sucia, cifrado, diario, cuotas) y sección
  Almacenamiento del CC.
- **Persistencia de KCFS** sin tocar el formato del disco: dos ranuras alternas en la ESP
  (`state/kcfs.0/1`, con secuencia y SHA-256), el mismo patrón que `state/boot.N`, que el
  cargador ya escribe en cada arranque. La escribe el driver FAT del firmware, no el kernel que
  ha fallado. Al arrancar se avisa una vez (`state/kcfs.visto`) y `/proc/kcfs` muestra
  `panico_anterior`. Solo datos no sensibles: la ESP no va cifrada. Probado también con corte
  de luz durante la escritura. Es reversible: se borran los ficheros.
- **No implementado: diario (journal) de PyFS.** Cambia el formato y necesita tu aprobación
  (decisión G2 del plan, sin respuesta). No hay código a medias.
- Pruebas: `tests/test_pystorage.py` (5) y 5 nuevas en `tests/test_kcfs.py`.

## Fase 8 — PyPackage, PyDev y Developer Center

- Anillo de claves de **terceros** en el kernel (`/etc/pyos/pkgkeys`, solo de root). Está
  separado del del sistema: solo lo lee la syscall 132 `pkg_verify3`, y UC sigue con
  `self.keyring.manifest_keys()`. Una prueba estructural lo garantiza. El administrador añade
  y revoca claves con `pkg clave añadir|revocar`; nada se añade solo. Una clave revocada no
  vuelve aunque reaparezca.
- PYOSPKG 3 / manifiesto `UCPKG 2`: emisor, `conflicts`, `caps` declaradas (solo de
  ELEVATABLE: un paquete no puede declarar auth, update.commit ni system.write) y el hash de
  cada fichero.
- Las capacidades declaradas se aplican: `pkg` escribe el techo de cada programa del paquete en
  `/etc/pyos/apps.policy` (líneas `# pkg:<nombre>`, que se quitan al desinstalar). El kernel lo
  aplica aunque el programa se eleve. Probado: con `elevar -c net.admin,net.bind,config`, una
  app que declara `net.bind` solo obtiene `net.bind`.
- Conflictos, dependencias imposibles, historial (`/var/pkg/history`, `pkg historial`).
- Repositorios remotos (`/etc/pyos/repos`, `pkg actualizar`): índice con sha256 por paquete,
  y además la firma. Probado con `file://`; **https:// usa `/lib/https.py` (el de UC) pero no se
  ha probado contra un servidor real** (el entorno no tiene red).
- SDK: `python3 -m pyos.tools.sdk clave <id> <fichero>` y `firmar3 <dir> <clave>` (PYOSPKG 3).
  Las claves de editor son del desarrollador: no tienen relación con las de release del
  proyecto.
- Developer Center en el CC: paquetes, claves, historial, guía del SDK, instalar y añadir clave
  (las dos con elevar).
- **Aplazado: `pkgd`.** Un servicio con privilegios para instalar añadiría superficie de ataque
  sin aportar nada a lo que ya hacen `pkg` y el CC con `elevar`.
- Pruebas: `tests/test_pypackage.py` (3; la de sistema recorre: sin clave, clave añadida, hash
  cambiado, techo de capacidades, conflicto, dependencia imposible, repositorio remoto, sha256
  falso en el índice, revocación e historial) y 1 nueva en `tests/test_cc.py`.

## Fase 9 — LOOK 4.0, accesibilidad y PyMonitor

- Atajos configurables: tabla `SHORTCUTS` y `atajo.<acción>=<tecla>[,<tecla>]` en
  `~/.look.conf`. Por defecto, los de siempre más Alt+C (Control Center). Una tecla repetida se
  queda en la primera acción, y no se pueden asignar letras sueltas (escribirían).
- Buscador global (Alt+L): también encuentra las secciones del Control Center («Control
  Center › Seguridad») y abre el CC en esa sección. La lista `CC_INDEX` se comprueba contra
  `cc.py`, para que no se desincronicen.
- Historial de avisos: ya existía (Alt+N, eventd guarda 200). Escalado por pasos: ya existía
  («Tamaño de todo», los factores que da el kernel). No se ha tocado ninguno de los dos.
- Contraste: prueba WCAG 2.1 de 18 pares texto/fondo en los 5 temas (AA 4,5:1; el tema de
  contraste, AAA 7:1). **Fallaban 15 pares** (texto atenuado, peligro, títulos inactivos y el
  tema calma entero en títulos). Se oscurecieron esos colores, y también los de estado del kit
  del CC (blanco sobre verde y ámbar no llegaba).
- PyMonitor dentro del CC: CPU y memoria de los 2 últimos minutos (1 muestra/s, solo con la
  sección a la vista), procesos ordenados por CPU y terminar con confirmación (kill: el
  kernel decide). Las gráficas llevan texto con el valor, no solo color.
- CC: 8 secciones, todas con teclado. Apertura en LOOK: 36 ms (emulada).
- Pruebas: `tests/test_look4.py` (4) y 1 nueva en `tests/test_cc.py`.

## Fase 10 — Pruebas de concepto

Ver `docs/qa/FASE10_4.0.0.md`: PyJIT medido (ningún par pasa del 4 %; no se integra),
PyLang (no hace falta) y Remote Access (la consola serie ya existe; sin acceso por red).

## Fase 11 — Migración, documentación y validación

- `tests/test_migracion_400.py`: el código publicado de la 3.1.0 (`PYOS_SRC_310`) se actualiza
  por UC a la 4.0: arranque de prueba, datos, netd y confirmación. Y con un servicio esencial
  roto en la 4.0: watchdog, intentos agotados y vuelta sola a la 3.1.0. Pasan las dos.
- Documentación: `docs/KCFS.md` (persistencia), `docs/API_SERVICIOS.md` (netd, latido),
  `docs/SDK.md` (ABI 4, PYOSPKG 3, heartbeat), `CHANGELOG.md` (4.0.0 sin publicar) e
  `docs/INFORME_FINAL_4.0.0.md`.
- Inglés de todos los textos nuevos; los otros siete idiomas quedan pendientes.
- **Primera pasada de la suite completa: 938 pasan, 3 omitidas y 7 fallan.**
  - 5 fallos por un defecto mío de la fase 3: `procinfo.py` usaba `VEC_SYSCALL` y
    `VEC_PAGE_FAULT` sin importarlos. `cat /proc/stat` daba un Oops. La comparación del AST de
    la fase 3 no detecta nombres sin importar.
  - Los otros 2:
    - las syscalls 128–131 no estaban declaradas en libpy;
    - `test_ipc` esperaba la ABI 3.
  - Además, el límite de tamaño de los catálogos (360 KiB) se quedó pequeño con los textos
    nuevos; pasa a 460 KiB, con el motivo anotado en la prueba.
  - Arreglado. pyflakes pasado por todo el código cambiado, kernel y userland: sin nombres sin
    definir.

## Candidata de lanzamiento

- Traducciones de los 186 textos de la 4.0 (pt, ca, eu, gl, de, fr, it y variantes):
  `TRADUCCIONES_4.0.0.md`.
- Versión 4.0.0 y documentación: `../INFORME_FINAL_4.0.0.md` §2b.
- Suite final: 947 pasan, 1 omitida, 0 fallan (`VALIDACION_FINAL_4.0.0.md`).
- QEMU + OVMF (imagen de desarrollo), Control Center y netd: `RESULTADOS_4.0.0.md`.
- Defectos de la candidata (validador de arranque, texto de bienvenida): `../INFORME_FINAL_4.0.0.md` §4b.
- Pendiente: VirtualBox, build firmada, hardware (`../PUBLICAR_4.0.0.md`, `HARDWARE_4.0.0.md`).
