# Seguridad

*English: [SECURITY.md](SECURITY.md).*

## Versiones con soporte

Solo la última versión U.P recibe arreglos de seguridad (el número S de U.P.S, ver
[CHANGELOG.md](CHANGELOG.md)). Hoy es la **4.0.x**; la 3.x, la 2.0.x y la 1.x no reciben arreglos.

## Informar de una vulnerabilidad

No abras un issue público. Usa **"Report a vulnerability"** en la pestaña *Security* del
repositorio ([enlace directo](https://github.com/Elmoderador/PyOS/security/advisories/new), GitHub
Private Vulnerability Reporting). Incluye:

- versión de PyOS (`pyos` en PyOS Term o la ventana *Acerca de* de LOOK),
- qué permite hacer el fallo y cómo reproducirlo,
- si lo has probado en QEMU, VirtualBox, VMware o en la máquina emulada de los tests.

## Alcance

PyOS es un proyecto experimental y educativo. Hay límites conocidos que **no** son
vulnerabilidades nuevas porque están documentados en [docs/LIMITATIONS.md](docs/LIMITATIONS.md):
TLS solo existe en el cliente de actualizaciones (`/lib/tls.py`), con los límites de
[docs/security/v2.0.0](docs/security/v2.0.0/README.md) §6 y
[docs/security/v2.0.1](docs/security/v2.0.1/README.md).

El modelo de cuentas, permisos y elevación de la 3.0 está en
[docs/SEGURIDAD_3.0.md](docs/SEGURIDAD_3.0.md). Tampoco son vulnerabilidades, de momento, estos
límites conocidos:

- **Los servicios del sistema siguen con uid 0.** authd, init, svcd, login y la pantalla segura
  van con uid 0 (los demás servicios tienen el suyo); durante el arranque de prueba que viene de
  una 2.x, ucd también.
- **El aislamiento de LOOK es por sesión, no por ventana**: las aplicaciones de LOOK
  (`/usr/share/look/apps`) se ejecutan dentro del proceso de LOOK, con sus mismos permisos:
  instala solo las que conozcas.
- **El idioma y la accesibilidad son del sistema**: cualquier cuenta puede cambiarlos.
- **La tecla de atención segura** (Ctrl+Alt+Supr) solo funciona desde el teclado PS/2 físico, no
  por la línea serie. Lo que se ejecuta elevado no es interactivo (entrada `/dev/null`, la
  salida llega al terminar).
- **El cifrado de los datos es experimental, opcional y no está validado**: construcción propia
  de PyOS, sin revisión externa y sin autenticación por bloque (no detecta que alguien devuelva
  un bloque a un contenido anterior). No se puede activar en una máquina actualizada desde la
  2.0.1. Detalle y riesgos medidos: [docs/CIFRADO_VOLUMEN.md](docs/CIFRADO_VOLUMEN.md).

- **Las cuotas de memoria se comprueban, no se garantizan al byte.** Las reservas grandes se
  rechazan antes de hacerse, pero lo que un proceso acumula poco a poco se mide entre rodajas:
  puede pasarse de su cuota durante un momento (lo que cree hasta la siguiente medida) antes de
  recibir SIGKILL. Los búferes del kernel (sockets, tuberías, pantalla) no cuentan en la cuota
  del proceso; tienen sus propios topes.
- **Coste por instrucción acotado, no nulo.** Ninguna instrucción de la PVM deja al planificador
  sin control más de ~0,2 s en CPython 3.6 nativo (más en máquinas lentas o emuladas): un
  proceso puede seguir causando pausas cortas repetidas. Sin `ulimit -t`, un proceso puede usar
  toda su parte de CPU indefinidamente (el planificador reparte por turnos).
- **`httpd` atiende 32 conexiones a la vez.** Con más, expulsa a la más antigua que no ha
  terminado su petición: un atacante con muchas conexiones puede expulsar a un cliente legítimo
  que sea lento, aunque ya no puede retrasar a los que envían su petición a tiempo.

- **Update Center (2.0):** lo que decide si algo se instala es la firma del manifiesto. Desde la
  2.0.1, un sello de tiempo firmado (tipo TUF) detecta que un servidor esconda una versión nueva
  si sirve el sello. Sigue siendo un límite conocido que un servidor (o `uc.api` cambiado, o una
  raíz añadida en `/etc/pyos/roots`) pueda negar las actualizaciones del todo, esconder también
  el sello (solo hay un aviso, «sin confirmar») o servir un sello viejo sin caducar (35 días como
  mucho). La criptografía es Python puro y no es de tiempo constante.

Sí son vulnerabilidades, por ejemplo: que un programa de usuario escape del aislamiento de la
PVM y ejecute Python del anfitrión, que lea o escriba memoria del kernel, que un paquete de
red malformado haga caer el kernel, o que una sola instrucción de la PVM deje al planificador
sin control durante segundos o que un proceso agote la memoria de todo el sistema. En la 3.0,
además: que un proceso consiga capacidades que no se le dieron sin que un administrador apruebe
una elevación, que lea o cambie ficheros de otra cuenta saltándose sus permisos, que un inicio de
sesión o una elevación acepte una contraseña incorrecta, o que un programa imite la pantalla
segura de PyOS de forma que resista Ctrl+Alt+Supr. Desde la 2.0, además: que se instale o arranque algo no firmado por una clave del almacén, que un programa
sin `update.stage` pueda cambiar los conjuntos A/B, que se pueda escribir en el volumen de
sistema, o que una actualización interrumpida deje la máquina sin un conjunto arrancable.
