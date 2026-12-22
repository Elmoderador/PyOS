# PyOS 5.0.0 — Bloque UX (arranque internacional, login, Term y escritorio): resultado

Pedido por el propietario el 19 dic 2026, antes del Bloque B: «mejorar la UX» y pasar la BIOS
del castellano al inglés para hacerla internacional. Decisiones suyas (19 dic):

- Lo que lee una persona en el arranque (selector, cargador, etapa 1, pantalla de pánico) sale en
  el **idioma del sistema**; en inglés hasta el primer arranque.
- El **registro técnico va siempre en inglés** (cargador, `dmesg`, líneas `svc:`, puerto serie).
- U4: elegir idioma en la primera cuenta, ver contraseña, recordar el último usuario.
- U5: sugerir órdenes, Tab, prompt más claro, bienvenida.
- U6: iconos duplicados, nombres cortados, marca de versión, raya del selector.

**Resultado:** U1–U6 hechos y probados en la máquina emulada y en QEMU + OVMF (dos pruebas de
punta a punta). Sin regresiones en la suite. Dos cosas pedidas no se han hecho tal cual (§4).
Pendiente: VirtualBox y hardware real (los prueba el propietario).

## 1. Qué se ha hecho

| Parte | Qué hay | Dónde |
|---|---|---|
| U1 BIOS | Textos del selector y del cargador por idioma (9 idiomas base + variantes pt-BR y valenciano); el kernel guarda `sys.idioma` en la ESP (`state/lang`) al arrancar y al apagar; la etapa 1 (`start.py`) lo lee. Mensajes técnicos del cargador en inglés | `boot/bootmsg.py` (nuevo), `boot/selector.py`, `boot/firmware.py`, `boot/bootloader.py`, `boot/stage1.py`, `uefi/start.py`, `kernel/main.py` |
| U2 Registro | ~100 mensajes del kernel, las descripciones de dispositivos y de la HAL, init, `svc`/`svcd`, los demonios y LOOK (`look: desktop ready in N ms`) en inglés. 183 claves que sobraban quitadas de los catálogos | kernel, `userland/sbin/*`, `look/lib/look/core.py`, `cc.py`, `pyos/locale/*` |
| U3 Pánico | Texto de KCFS (consola, UART, `dmesg`) en inglés; la pantalla gráfica en el idioma del sistema (lo lee de memoria: en un pánico no se toca el disco) | `kernel/kcfs.py`, `kernel/kcfsmsg.py` (nuevo) |
| U4 Login | Primera cuenta: **F4** elige idioma (lista con flechas o número). **F3** muestra/oculta contraseñas en login, primera cuenta y recuperación. Login propone el último usuario (`/var/lib/login/ultimo`, nunca el invitado). Traducidas a 8 idiomas las pantallas de login y las peticiones de authd (96 textos que desde la 3.0 solo estaban en castellano e inglés) | `sbin/login.py`, `lib/secureui.py` (aditivo) |
| U5 Term | «¿quisiste decir…?» con la orden instalada más parecida; `[código] ` delante del prompt si falló la última orden; Tab: solo carpetas tras `cd`, órdenes tras `elevar`; bienvenida con versión e idioma | `bin/sh.py`, `sbin/login.py` |
| U6 Escritorio | Un icono por cosa (Monitor en el sitio de Procesos; fuera Explorador y Monitor repetidos; los cuatro siguen en el menú); columnas de 96 px: nombres de hasta 11 letras sin partir; lema del selector con «-» | `look/lib/look/apps.py`, `core.py`, `boot/selector.py` |

## 2. Compatibilidad

- **Discos ya instalados:** `start.py` y la etapa 1 son fijos (D13) y Update Center no los
  cambia: en un disco actualizado, esas dos líneas siguen en castellano. Todo lo demás cambia con
  la actualización.
- **Scripts que leen el registro:** los textos han cambiado («init: lanzado» → «init: started»,
  «Sistema detenido» → «System halted.», «escritorio listo» → «look: desktop ready»…). Los
  validadores del repositorio (`validate_boot_qemu.py`, `vbox_validate.ps1`, `tests/uefi_*.py`,
  `bench_sistema.py`) aceptan los dos, porque también arrancan imágenes antiguas.
- **No cambian:** estados del volumen cifrado, nombres de los sucesos de auditoría (`seg:`),
  formato de `/proc/kcfs`, el `# ` final del prompt, `LOOK_API`, syscalls.
- `secureui`: `_keys_text` devuelve ahora `up`/`down` para las flechas (antes las descartaba);
  `ask()` las ignora igual que antes.

## 3. Pruebas

| Prueba | Resultado |
|---|---|
| Nuevas: `test_kcfs_idioma.py` (8), `test_login5.py` (2), `test_term5.py` (1), `test_ux5.py` (3), en `test_selector.py` (2) y `test_secureui_acciones.py` (+4) | Pasan |
| Pruebas cambiadas | Solo textos esperados (castellano → inglés) o aceptan los dos; una de `secureui` ahora espera `up`/`down` |
| Suite completa (`PYOS_SRC_310`, `PY36`) | **1045 pasadas, 0 falladas, 3 omitidas** (55 min). Las 3 omitidas, como en la línea base |
| QEMU + OVMF, validador de 6 criterios | **SUPERADA** (6/6). LOOK listo en 1 649 ms (línea base 2 082) |
| QEMU + OVMF, idioma de punta a punta (`qemu_idioma.py`) | Primera cuenta en LOOK → F4 → Deutsch → pantalla en alemán → F3 enseña la contraseña → escritorio en alemán → al apagar «firmware language set to de» → siguiente arranque: selector en alemán y login de Term con «Eingabe: qa» |
| Máquina emulada (LOOK, 3 arranques) | 69 954 instrucciones hasta el escritorio (main: 70 334; dos iconos menos), memoria igual (LOOK 28 kB, total 340 kB) |

## 4. Lo que no se ha hecho como se pidió

- **Colores en el prompt:** la consola de texto UEFI no tiene colores accesibles desde Python
  (`SetAttribute`) y el Terminal de LOOK no interpreta `ESC[…m`. Se ha hecho la parte sin color
  (código de salida). Para colores en LOOK hay que enseñar colores al Terminal: es trabajo aparte.
- **Tab:** ya existía desde la 2.0 (órdenes, rutas, doble Tab lista). Lo nuevo es lo de `cd` y
  `elevar`.
- **Marca de versión:** ya lee la versión del sistema (`uname`): dirá 5.0.0 cuando suba la versión
  al publicar. No hacía falta cambiarla.

## 5. Observaciones

- El idioma por defecto del sistema sigue siendo `es-ES`: en un disco nuevo, el selector sale en
  inglés en el primer arranque y en castellano después si nadie lo cambia. Cambiar el idioma por
  defecto es una decisión del propietario.
- Siguen sin traducir unos 128 textos de «sistema» en pt/ca/eu/gl/de/fr/it (deuda de la 3.x/4.0,
  fuera del login). Las traducciones nuevas están escritas a mano, sin revisión de hablantes
  nativos (euskera y gallego, sobre todo).
- En alemán, «Einstellungen» (13 letras) se sigue partiendo en el escritorio; cabe hasta 11.
