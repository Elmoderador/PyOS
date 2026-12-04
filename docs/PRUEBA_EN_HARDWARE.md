# Probar PyOS 3.0 en un PC de verdad

Guía para la primera prueba en hardware real. Todo lo de esta versión se ha probado en la
máquina emulada y en QEMU+OVMF, **nunca en un PC físico**: esta prueba es la que falta.

## Antes de empezar

- **Usa un PC de pruebas, no tu PC de siempre.** PyOS arranca desde el USB y guarda todo dentro
  del propio USB (no escribe en el disco interno), pero para entrar tendrás que cambiar
  opciones de la BIOS, y en un PC de pruebas un error no cuesta nada. Si solo tienes uno,
  desconecta el disco interno o al menos ten una copia de seguridad.
- **Un USB que se pueda borrar**, de 1 GB o más. Se borra entero.
- **Papel y boli**: para apuntar la clave de recuperación.
- La imagen: `pyos-uefi.img` (la construyes tú con `python -m pyos.tools.mkuefi build/uefi`;
  yo no publico nada).

## 1. Grabar el USB (en tu PC de siempre)

1. Abre **Rufus** (o balenaEtcher).
2. Elige el USB y la imagen `pyos-uefi.img`. En Rufus, si pregunta, elige **«modo imagen DD»**.
3. Graba. Comprueba dos veces que el disco elegido es el USB.

## 2. Preparar el PC de pruebas (BIOS/UEFI)

Entra en la BIOS (suele ser `Supr`, `F2` o `F10` al encender) y:

- **Secure Boot: desactivado** (el Shell y Python.efi de PyOS no van firmados por Microsoft).
- **Modo de arranque: UEFI** (no «Legacy/CSM»).
- **«USB Legacy Support» / «Legacy USB»: activado.** PyOS lee el teclado como un teclado PS/2;
  con un teclado USB, esta opción hace que la BIOS lo presente así. Si tu teclado no responde en
  PyOS, es esto (o usa un teclado PS/2 si el PC tiene el conector).

Guarda y apaga.

## 3. La prueba, paso a paso

Arranca desde el USB (menú de arranque: `F12`, `F8`, `F11` o `Esc` según la marca). Ve marcando:

| # | Qué haces | Qué tiene que pasar | ✓ |
|---|---|---|---|
| 1 | Arrancar desde el USB | Sale el menú de PyOS (Term, LOOK, recuperación) | |
| 2 | Elegir **PyOS Term** | Pide crear la primera cuenta | |
| 3 | Crear la cuenta (nombre y contraseña) | Sale **«Clave de recuperación»** con 5 grupos de letras | |
| 4 | **Apuntar la clave en papel** y escribir su primer grupo | Entras en tu sesión | |
| 5 | `usuarios cifrado` (varias veces) | El % sube hasta «Los datos de este equipo están cifrados» | |
| 6 | Escribir `echo hola > nota.txt` y `reboot` | Antes de nada, pide **«Contraseña o clave»** | |
| 7 | Escribir una contraseña **mal** | «No es correcta» y la vuelve a pedir | |
| 8 | Escribir la buena | Arranca, pide la cuenta, `cat nota.txt` dice «hola» | |
| 9 | `reboot` y elegir **PyOS LOOK** | Pide la contraseña de los datos; luego la pantalla de inicio de LOOK | |
| 10 | Apagar con el botón **durante** la petición de contraseña | Se apaga | |
| 11 | Arrancar, elegir **recuperación** y escribir **la clave del papel** | Abre los datos y deja poner una contraseña nueva | |
| 12 | Pulsar **Ctrl+Alt+Supr** dentro de una sesión | Sale la pantalla segura de PyOS (si el PC se reinicia sin más, apúntalo: algunos firmwares con teclado USB lo hacen) | |
| 13 | `elevar svc start httpd` | Pide la contraseña en la pantalla de confianza | |
| 14 | Quitar la corriente de golpe con una sesión abierta y volver a encender | Pide la contraseña y todo sigue ahí (puede pasar un `fsck`) | |

Si algo falla: haz una **foto de la pantalla** (con el texto que se vea) y apunta en qué paso
fue. Con eso lo miramos.

## 4. Lo que sabemos de antemano

- **Velocidad.** En un PC real tiene que ir bastante más rápido que en QEMU sin KVM, donde el
  cifrado inicial de 48 MiB tardó ~15 min. Si en tu PC tarda más de unos minutos, apúntalo.
- **El disco interno** no lo usa PyOS (la unidad de disco ATA que ves en el arranque es de solo
  lectura).
- **Red:** solo tarjetas e1000 (Intel). Si la tuya es otra, «sin tarjeta» es lo esperado.
- **Pantalla:** si LOOK no se ve bien, prueba PyOS Term y dime la resolución de tu monitor.
