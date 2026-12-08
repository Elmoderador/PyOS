# PyOS 4.0.0 — preparación para la prueba en hardware físico

**PyOS 4.0.0 no se ha arrancado nunca en un PC físico.** Esta guía prepara esa prueba; no
afirma que funcione. Mientras no haya un resultado real anotado en
[`RESULTADOS_4.0.0.md`](RESULTADOS_4.0.0.md), la 4.0.0 declara «solo máquinas virtuales
probadas».

Base: [`docs/PRUEBA_EN_HARDWARE.md`](../PRUEBA_EN_HARDWARE.md) (la de la 3.0, que sigue
valiendo para grabar el USB y preparar la BIOS). Aquí está lo que añade la 4.0.0.

## Reglas de seguridad de la prueba

- **PC de pruebas**, no tu PC de siempre. PyOS arranca del USB y escribe solo en el USB, pero
  hay que tocar la BIOS. Si solo tienes un PC, **desconecta el disco interno**.
- Nada de esta guía escribe en discos internos. La única escritura es grabar la imagen en un
  USB que se borra entero: **comprueba dos veces en Rufus que el destino es el USB**.
- La imagen: la `pyos-v4.0.0.img` de tu build firmada (`docs/PUBLICAR_4.0.0.md`). Una imagen de
  desarrollo vale para ensayar, pero el resultado que cuenta es el de la firmada.
- Secure Boot desactivado, modo UEFI, «USB Legacy Support» activado (ver la guía de la 3.0).

## A. Instalación nueva (USB con la 4.0.0)

| # | Qué haces | Qué tiene que pasar |
|---|---|---|
| A1 | Arrancar desde el USB | El firmware ve el USB y sale el selector de PyOS |
| A2 | Elegir **PyOS LOOK** | Pide crear la primera cuenta |
| A3 | Crear la cuenta y apuntar la clave de recuperación (si cifras) | Entras en LOOK |
| A4 | **Alt+C** | Se abre el Control Center. Apunta el tiempo: en PyOS Term, `dmesg \| grep "Control Center"` |
| A5 | Recorrer el CC solo con teclado (flechas, Intro, Esc) | Todas las secciones se abren |
| A6 | En PyOS Term: `svc status netd`, `cortafuegos`, `cat /proc/kcfs` | netd en marcha; cortafuegos «todo permitido»; KCFS sin pánicos |
| A7 | `almacenamiento` | Muestra el volumen y las cuotas (ninguna) |
| A8 | `uname -a` o *Acerca de* en LOOK | Dice 4.0.0 |
| A9 | Red (solo si la tarjeta es Intel e1000): `ping 1.1.1.1` | Responde; si la tarjeta es otra, «sin tarjeta» es lo esperado |
| A10 | Apagar desde LOOK y volver a encender | Arranca igual, tus ficheros siguen |

## B. Actualizar desde la 3.1.0 (USB con la 3.1.0 publicada)

1. Graba `pyos-v3.1.0.img` en el USB, arranca, crea la cuenta y deja un fichero:
   `echo prueba > /root/nota.txt` (o en tu carpeta).
2. Copia el `.ucb` firmado de la 4.0.0 al USB (desde otro PC, en la partición EFI) o usa la red
   con `uc buscar` si ya está publicada.
3. `elevar uc importar <ruta del .ucb>` y `reboot`.
4. El primer arranque de la 4.0.0 es **de prueba**. Comprueba: `uc estado` (4.0.0), tu fichero,
   `svc status netd`. Si todo va bien, se confirma sola.
5. Vuelta atrás: `elevar uc volver` y `reboot` → 3.1.0 con los datos intactos. Vuelve a la 4.0.0
   con `uc instalar`/`importar`.

## C. Recuperación

| Situación | Qué hacer |
|---|---|
| La 4.0.0 no llega a arrancar después de actualizar | Nada: tras 3 intentos vuelve sola a la 3.1.0; si se cuelga, el watchdog reinicia |
| No llega a la shell | Selector de arranque → **«PyOS (versión anterior)»** |
| Has olvidado la contraseña | Selector → **recuperación** y la clave de recuperación del papel |
| Pantalla de pánico (KCFS) | Foto de la pantalla. Al arrancar otra vez, `cat /proc/kcfs` muestra el informe guardado en la ESP |
| El USB no arranca en absoluto | Revisa Secure Boot (desactivado) y modo UEFI; prueba otro puerto USB |
| El PC no vuelve a arrancar su sistema normal | Quita el USB y elige el disco interno en el menú de arranque del firmware (PyOS no escribe en él) |

## D. Qué anotar (en `RESULTADOS_4.0.0.md`, sección «Hardware físico»)

Marca y modelo del PC; CPU; RAM; firmware (versión de BIOS/UEFI); tarjeta gráfica y
resolución; teclado (USB o PS/2); tarjeta de red; resultado de cada paso (A1–A10, B, C) con
✓/✗; tiempo hasta LOOK y apertura del CC; fotos de cualquier error. Un paso que falla se anota
como fallo, aunque los demás pasen.
