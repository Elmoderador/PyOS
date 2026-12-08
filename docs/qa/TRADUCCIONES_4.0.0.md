# PyOS 4.0.0 — traducciones

## Qué se ha hecho

Los **186 textos nuevos de la 4.0** (119 de LOOK y del Control Center, 67 del sistema) están
traducidos a pt, ca, eu, gl, de, fr e it. El inglés ya estaba completo. Variantes:

| Variante | Textos 4.0 propios | Qué cambia |
|---|---|---|
| pt-BR | 37 | arquivo, tela, senha, usuário, registro, baixar, cota, gerúndio («Baixando»), inicialização |
| ca-valencia | 17 | este/esta, buscar, guardar, arrancada, coincidix, seua/teua, traure, per a + infinitiu |
| es-419 | 1 | archivo |
| en-GB | 0 | ningún texto nuevo lleva grafía estadounidense («Control Center» es un nombre propio) |

Las traducciones las he escrito y revisado a mano, texto a texto; no salen de un traductor
automático. **No las ha revisado ningún hablante nativo** (como las anteriores).

## Reglas que se han respetado (y cómo se comprueban)

Un validador propio, aplicado a cada idioma antes de escribir los catálogos, comprueba:

- los mismos marcadores de formato (`%s`, `%d`, `%-5d`, `%%`...) y en el mismo orden;
- los mismos saltos de línea y los mismos espacios al principio y al final (sangrías y columnas);
- sin traducir: nombres de órdenes, subórdenes, servicios, rutas, capacidades y APIs
  (`cortafuegos`, `almacenamiento`, `pkg`, `netd`, `/etc/pyos/apps.policy`, `net.admin`,
  `klog_read`, `PYOSPKG`, `entrada bloquear tcp puerto=22`, `revoke`...). En las líneas de uso se
  traducen los nombres de los argumentos (`ORIGEN` → `QUELLE`) pero no las subórdenes;
- los prefijos de orden de los mensajes se conservan (`pkg: `, `cortafuegos: `); en francés con
  el espacio antes de los dos puntos, como el resto del catálogo francés (`pkg : `).

Después: `python -m pyos.tools.i18n comprobar` → **0 problemas** (claves que sobran, formato,
glifos de la fuente); `tests/test_a11y_i18n.py` → 34 pasan (catálogos cargan, formato 2 de las
imágenes, tamaño); claves duplicadas: ninguna en los 39 catálogos (comprobado leyendo cada JSON con detección de duplicados).

Corrección hecha de paso: 15 mensajes franceses de la 4.0 llevaban el prefijo sin el espacio
francés (`pkg:`); ahora `pkg :`, como los otros 95 del catálogo.

## Estado (`python -m pyos.tools.i18n estado`)

| Idioma | sistema | look |
|---|---|---|
| en | 886 / 921 | 680 / 699 |
| pt, ca, eu, gl, de, fr, it | 700 / 921 | 688 / 699 |

Lo que falta en el inglés (35 + 19) son textos que no se traducen: nombres propios y fórmulas
(`Tetris`, `%s: HTTP %d`, `PyOS LOOK`, `Ctrl+S / Ctrl+O`...).

## Lo que NO se ha hecho y por qué: 198 textos heredados de la 3.x

En pt, ca, eu, gl, de, fr e it faltan además **198 textos que ya faltaban en la 3.1.0
publicada** (cuentas, contraseñas, cifrado, pantalla segura, PySecurity, grupos): 9 de LOOK y
189 del sistema. No son de la 4.0 y no estaban en el encargo («~190 textos de la 4.0»).

Los he traducido igualmente (mismo validador, mismas reglas; pt-BR 74, ca-valencia 48 y es-419
8 variantes) y **no los he aplicado** porque superan el límite de tamaño documentado de los
catálogos en la imagen, que pediste mantener:

| Catálogos | Tamaño en la imagen | Límite (`test_las_imagenes_llevan_formato_2_y_ocupan_menos`) |
|---|---|---|
| 4.0 aplicada (lo entregado) | 409 KiB | < 460 KiB ✓ |
| 4.0 + los 198 heredados | 476 KiB | < 460 KiB ✗ |

No he subido el límite ni he cambiado el formato de los catálogos de las variantes (la prueba
fija que sean de formato 1). Están en la entrega, aparte del código, en
`propuesta-traducciones-3x/` (un JSON por idioma, con la clave castellana y la traducción).
Decisión tuya: aplicarlos subiendo el límite a ~480 KiB (con su justificación en la prueba), o
dejarlos para una versión S.
