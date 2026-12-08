# PyOS 4.0.0 «Chaos Update» — informe final (candidata de lanzamiento)

Estado: **candidata preparada, NO publicada y NO completa como Release Candidate**: faltan
VirtualBox, la build firmada con tus claves y su validación (sección 9). Versión del código:
**4.0.0**.

| Ámbito | Estado |
|---|---|
| Implementado | Fases 0–11 (sección 1) y traducciones de la 4.0 (sección 2b) |
| Probado en emulación | Suite completa (sección 5) |
| Probado en QEMU + OVMF | **Sí**, con una imagen de **desarrollo**: seis criterios superados en OVMF normal y en OVMF con la página 0 protegida; CC en ≤ 1,2 s (`docs/qa/RESULTADOS_4.0.0.md`) |
| Probado en VirtualBox | **Pendiente** (este entorno no puede ejecutarlo) |
| Build firmada | **Pendiente**: necesita tus claves (`docs/PUBLICAR_4.0.0.md`) |
| Probado en hardware físico | **Pendiente** (`docs/qa/HARDWARE_4.0.0.md`) |

Registros por fase: `docs/qa/FASE0_4.0.0.md`, `FASE1_4.0.0.md`, `FASE2_4.0.0.md`,
`REGISTRO_4.0.0.md` (fases 3–9), `FASE10_4.0.0.md`.

## 1. Fases implementadas

| Fase | Qué quedó | Pruebas nuevas |
|---|---|---|
| 0. Base | Contador de la PVM corregido (DoS de un usuario), `net.bind` para httpd, bancos | `test_pvm_contador` (10) y 1 en `test_v3_sesiones` |
| 1. Contratos | `svcapi` v1 en confd, ucd, authd y eventd; 3.x intacta | `test_svcapi` (6) |
| 2. KCFS | Clasificación, informe acotado, protección contra la reentrada, LOOK, UART, oops | `test_kcfs` (18 + 5 de la fase 7) |
| 3. PyCore | Latido de servicios en svcd; `/proc` fuera de `main.py` | `test_pycore` (3) |
| 4. Control Center | Kit de componentes y CC con 8 secciones, todo con teclado y elevar | `test_cc` (14) |
| 5. PySecurity 4.0 | Techo de capacidades por aplicación; arreglo de authd; Security Center | `test_pysecurity4` (4) |
| 6. PyNet | Cortafuegos con estado, `netd` (canal reservado), `cortafuegos`, sección Red | `test_pynet` (7) |
| 7. PyStorage | Cuotas por uid sin cambiar el formato; persistencia de KCFS en la ESP | `test_pystorage` (5) |
| 8. PyPackage/PyDev | Anillo de claves de terceros, PYOSPKG 3, techo de capacidades declaradas, repos, historial, SDK, Developer Center | `test_pypackage` (3) |
| 9. LOOK 4.0 | Atajos configurables, buscador global con el CC, WCAG en todos los temas, PyMonitor en el CC | `test_look4` (4) |
| 10. Pruebas de concepto | PyJIT medido, PyLang evaluado, Remote Access evaluado: ninguno integrado | `research/pyjit_pares.py` |
| 11. Migración | 3.1.0 publicada → 4.0 por UC: bien y con fallo forzado | `test_migracion_400` (2) |

## 2. Aplazado y por qué

| Qué | Por qué | Qué hace falta |
|---|---|---|
| IPv6 (NDP, SLAAC, ICMPv6, AAAA) | Es el trabajo de red más grande. El plan lo ponía detrás del cortafuegos y las VMs usan NAT IPv4 | Una tanda propia con fuzzing IPv6 y prueba en QEMU |
| Diario (journal) de PyFS | Cambia el formato del disco. La decisión G2 del plan sigue sin respuesta | Tu aprobación |
| `pkgd` | Un servicio con privilegios para instalar añade superficie de ataque sin aportar nada a lo que ya hacen `pkg` y el CC con elevar | Nada, salvo que aparezca un caso que lo necesite |
| PyJIT | Ningún par de instrucciones pasa del 4 %; la ganancia no está medida en tiempo y toca el aislamiento | Tu decisión (`FASE10_4.0.0.md`) |
| PyLang | Las políticas son listas de datos; un lenguaje añadiría riesgo sin necesidad | Tu decisión |
| Acceso remoto por red | No hay servidor TLS ni revisión criptográfica independiente (tu norma). La consola serie ya existe y pasa por authd | Revisión criptográfica |

No hay código a medias de nada de esto.

## 2b. Candidata: traducciones y versión

- **Traducciones**: los 186 textos nuevos de la 4.0, a pt, ca, eu, gl, de, fr e it, con
  variantes pt-BR (37), ca-valencia (17) y es-419 (1). `i18n comprobar`: 0 problemas. Detalle,
  reglas y lo que queda (198 textos heredados de la 3.x, traducidos pero sin aplicar por el
  límite de tamaño): `docs/qa/TRADUCCIONES_4.0.0.md`.
- **Versión 4.0.0** en `pyos/kernel/version.py` (de ahí `pyproject.toml`, `uname`, UC y
  `mkimage`), LOOK (`core.py` y su `PKGINFO`), `CITATION.cff`, `SECURITY.md`/`.es.md` (versión
  con soporte: 4.0.x, según su propia regla) y `CHANGELOG.md` («candidata: sin publicar»).
  Se conservan las referencias a la 3.1.0 que son historia, compatibilidad o migración, y los
  `README` (dicen, con razón, que la publicada es la 3.1.0: se cambian al publicar).
- Notas de la versión (borrador): `docs/release-notes/v4.0.0.md`. Procedimiento de
  publicación: `docs/PUBLICAR_4.0.0.md`.

## 3. Cambios de arquitectura

- **ABI 4**: syscalls 128 `fw_set`, 129 `fw_get`, 130 `quota_set`, 131 `quota_get`, 132
  `pkg_verify3`. Las 0–127 no cambian. Se ajustaron dos aserciones de pruebas que fijaban la
  ABI a 3 (`test_v3_identidad`, `test_kernel_arch`), sin quitar nada de lo que comprobaban.
- **Capacidad nueva**: `net.bind` (fase 0). No hay ninguna más: cuotas y claves de terceros
  usan `fs.admin`, y el cortafuegos `net.admin`.
- **Canal reservado nuevo**: `net` (netd). Sin reservarlo, cualquier usuario podía
  suplantarlo.
- **Servicio obligatorio nuevo**: `netd` (uid 8). Al ser obligatorio arranca sin tocar `/etc`:
  la migración no necesita cambiar ficheros de datos.
- **Ficheros de administración nuevos**, todos solo de root (si no, el kernel los ignora y
  avisa): `/etc/pyos/apps.policy`, `/etc/pyos/quotas`, `/etc/pyos/pkgkeys`, `/etc/pyos/repos`;
  más `/etc/pyos/firewall.rules`, que es de netd.
- **ESP**: `state/kcfs.0`, `state/kcfs.1` y `state/kcfs.visto` (informes de pánico).
- **Kernel**: `kcfs.py`, `procinfo.py`, `net/firewall.py`; cuotas en `fs/pyfs.py` (en memoria).
- **Userland**: `svcapi.py`, `fwrules.py`, `netd.py`, `cortafuegos.py`, `almacenamiento.py`, el
  latido de svcd y PYOSPKG 3 en `pkg`.
- **LOOK**: `kit.py`, `cc.py` (se carga la primera vez que se abre), atajos, colores de los
  temas.
- **Sin cambios**: el formato de arranque, el de PyFS y el de los paquetes 1 y 2. Los
  mensajes 3.x de los servicios responden igual.

## 4. Defectos encontrados y reparados

| Defecto | Gravedad | Dónde |
|---|---|---|
| La PVM no contaba las instrucciones antes de una syscall, de una excepción o del final. Un bucle `try/raise/except` de cualquier usuario congelaba el sistema entero | Alta (DoS sin privilegios) | Fase 0 |
| `httpd` tenía `net.admin` (podía reconfigurar la red) | Media | Fase 0 |
| authd atendía de uno en uno sin tiempo límite: un cliente que conectaba y no enviaba nada bloqueaba el login y las elevaciones de todos | Alta (DoS sin privilegios) | Fase 5 |
| Un pánico con LOOK en pantalla no se veía en UEFI (consola suspendida): escritorio congelado sin mensaje | Media | Fase 2 |
| Un volumen de sistema dañado salía como `KERNEL PANIC: (5, '...')` con una traza de Python entera | Baja | Fase 2 |
| 15 pares texto/fondo de los temas por debajo de WCAG AA (incluido todo el tema calma en los títulos) | Media (accesibilidad) | Fase 9 |
| Sin canal `net` reservado, un usuario podía registrar el canal de un servicio del sistema nuevo | Media (habría nacido con netd) | Fase 6 |

Errores míos durante el trabajo, corregidos antes de cerrar cada fase: la tabla de syscalls del
SDK editada a mano (fase 0); el fichero de políticas no se releía tras un `chmod` (fase 5);
un script mío que vació `pkg.py` (restaurado desde la fase 1 y vuelto a parchear, fase 8); y
`procinfo.py` sin importar `VEC_SYSCALL` (la refactorización de la fase 3 rompía
`cat /proc/stat`; la detectó la suite completa y está corregida).

## 4b. Defectos encontrados y reparados en la candidata

| Defecto | Gravedad | Arreglo |
|---|---|---|
| `scripts/validate_boot_qemu.py` (la compuerta de arranque) no contemplaba la primera cuenta que piden las imágenes desde la 3.0: con una imagen nueva no llegaba nunca a «escritorio listo» y daba NO SUPERADA aunque el sistema estuviera bien (comprobado con una captura: el formulario «Primera cuenta» esperando) | Alta para la QA (la compuerta no podía superarse) | El validador crea la cuenta con el teclado PS/2 cuando aparece el formulario y lo anota en `avisos`; el prompt ya no se supone de root. Los seis criterios y sus plazos no cambian |
| La primera pantalla de una instalación nueva decía «Bienvenido a PyOS 3.0» | Baja | «Bienvenido a PyOS.» (sin versión fija); inglés y pruebas actualizados (`test_v3_sesiones` comprueba además que no sale «PyOS 3.0») |
| `CHANGELOG` decía que la 4.0 se instala desde la 3.0.0, que no está probado | Media (documentación) | Dice «desde la 3.1.0 (probado)»; desde la 3.0.0, primero a la 3.1.0 |
| 15 mensajes franceses nuevos sin el espacio francés antes de los dos puntos (`pkg:`) | Baja | `pkg :`, como los otros 95 |

Sin defectos críticos ni altos conocidos en el sistema.

## 5. Validación

Suite completa en la candidata (con la migración desde la 3.1.0 publicada): **947 pasan, 1
omitida, 0 fallan** (referencia del desarrollo: 945/3/0; las dos de más son pruebas que antes
se omitían por el entorno). Detalle: `docs/qa/VALIDACION_FINAL_4.0.0.md`. QEMU + OVMF:
`docs/qa/RESULTADOS_4.0.0.md`.

Medidas (máquina emulada, CPython 3.13 del anfitrión; no son cifras de UEFI):

| Medida | 3.1.0 | 4.0 |
|---|---|---|
| Arranque hasta el escritorio de LOOK, tiempo real, mediana (3 rep.) | 0,92 s (0,87–0,93) | 0,92 s (0,92–0,92) |
| Ídem, reloj de la máquina | 39 ms (34–52) | 51 ms (45–61) |
| Sondeos de interrupciones | 743 (730–749) | 755 (727–765) |
| Instrucciones PVM hasta el escritorio | 25 897 (cuenta de menos) | 67 626 (exacta, determinista) |
| Banco de la PVM, total | 0,899 s | 0,859 s |
| Apertura del Control Center | — | 28–36 ms |
| Detección de un servicio colgado | — | 9,37 s (cota 9,4 s) |
| Pánico: capturar y mostrar | — | 125 µs típico, 0,8 ms en el peor caso |

En el reloj de la máquina, el arranque de LOOK sube 12 ms de mediana y los rangos se solapan.
Con 3 repeticiones no se puede afirmar que sea una regresión real. Lo único que se añade a ese
camino es netd (un servicio obligatorio más). El tiempo real es idéntico. Habría que repetirlo
con más repeticiones en QEMU (sección 8).

## 6. Limitaciones que siguen

- Validado en QEMU + OVMF solo con una imagen de desarrollo; nada en VirtualBox ni hardware.
- La suite completa no se ha ejecutado aquí bajo CPython 3.6 (la CI lo hace). Sí
  `test_pvmcache` (con un 3.6.15) y el kernel en el CPython 3.6.8 real (Python.efi) en QEMU
  hasta LOOK.
- La actualización 3.1.0 → 4.0 está probada en la máquina emulada, no en UEFI.
- En QEMU sin aceleración, netd añade ~1 s (mediana) entre init y la pantalla de inicio de
  sesión, porque svcd espera a cada servicio obligatorio en serie (`RESULTADOS_4.0.0.md`).
- 198 textos heredados de la 3.x siguen en castellano en 7 idiomas (`TRADUCCIONES_4.0.0.md`).
- `tests/uefi_smoke.py` (fuera de pytest) espera el prompt de root (`root@pyos:/root# `) y no
  crea la primera cuenta que piden las imágenes desde la 3.0. No se ha actualizado ni ejecutado
  en la candidata. `tests/uefi_update.py` (2.0.0 → 2.0.1 en UEFI) tampoco se ha ejecutado.
- Repositorios remotos por https: el código usa el cliente TLS de UC, pero no se ha probado
  contra un servidor real.
- Un programa de terceros lanzado como `python /ruta/app.py` corre dentro de `python.py`: su
  techo de capacidades es el de `python.py`, no el de la app. Las apps se lanzan directamente
  (y así las lanza elevar).
- Un oops de IRQ que se repite no escala a pánico.
- Las cuotas se cuentan en memoria. Activar la primera cuota recorre todos los inodos (en un
  volumen grande tardará).
- Sin persistencia del informe de pánico en máquinas sin ESP (solo pruebas antiguas).

## 7. Compatibilidad con la 3.x

- Las pruebas de 3.x siguen pasando.
- La migración por UC desde el código publicado de la 3.1.0 está probada: arranque de prueba,
  datos conservados, netd en marcha y confirmación.
- El fallo forzado de la 4.0 vuelve solo a la 3.1.0 con los datos intactos.
- Si se vuelve a la 3.x, los ficheros nuevos de `/etc/pyos` y de la ESP se ignoran.

## 8. Condiciones de la Release Candidate

| Condición | Estado |
|---|---|
| Traducciones completas | ✓ las de la 4.0 (186). Los 198 heredados de la 3.x: decisión tuya |
| Versión coherente | ✓ 4.0.0 |
| Suite completa | ✓ 947 pasan, 1 omitida, 0 fallan |
| Sin defectos críticos o altos conocidos | ✓ |
| QEMU documentado | ✓ con imagen de desarrollo; **falta con la firmada** |
| VirtualBox documentado | ✗ pendiente |
| Build firmada verificada con tus claves | ✗ pendiente |
| Documentación actualizada | ✓ |
| Hardware físico (aparte) | ✗ pendiente, preparado |

Por tanto **no se declara Release Candidate** hasta que hagas los pasos 2–4 de la sección 9.

## 9. Instrucciones para ti (en tu PC)

1. Revisa los cambios (lista en la entrega) y haz tú el commit.
2. **Build firmada** con tus claves: `docs/PUBLICAR_4.0.0.md`, pasos 0–2 (`--cambios U
   --anterior 3.1.0 --desde 3.1.0 --imagen-anterior pyos-v3.1.0.img.gz`). No generes claves
   nuevas; las privadas no salen de tu carpeta.
3. **QEMU** con la imagen firmada: `python3 scripts/validate_boot_qemu.py <img> build/validacion/qemu`
   (crea sola la cuenta de validación). **VirtualBox**: `tests/qa/vbox_validate.ps1` con el
   `.vdi` firmado; crea la primera cuenta a mano si el script no lo hace.
4. **Actualización 3.1.0 → 4.0.0** con el `.ucb` firmado, ida y vuelta (`PUBLICAR_4.0.0.md`,
   paso 3).
5. Anota todo en `docs/qa/RESULTADOS_4.0.0.md`. Con 2–4 superados, es Release Candidate.
6. **Hardware físico** (aparte): `docs/qa/HARDWARE_4.0.0.md`.
7. Publicar: solo cuando tú lo decidas (`PUBLICAR_4.0.0.md`, paso 4).
