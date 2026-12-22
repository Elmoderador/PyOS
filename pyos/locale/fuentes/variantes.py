"""Catálogos de variante: solo lo que cambia respecto a su idioma base.
python3 pyos/locale/fuentes/variantes.py  ->  escribe pyos/locale/<variante>/<dominio>.json
La clave es el texto original en castellano (como en todos los catálogos)."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCALE = HERE.parent

V = {}

# ---------------------------------------------------------------- en-GB (sobre en)
V["en-GB"] = {
    "look": {
        "Ahora manda el tema de Accesibilidad (alto contraste o colores suaves); este se usará cuando lo quites.":
            "The Accessibility theme is in charge now (high contrast or soft colours); this one will be used when you turn it off.",
        "Cambia el rojo y el verde por colores que se distinguen siempre.":
            "Changes red and green into colours that can always be told apart.",
        "Colores": "Colours",
        "Colores para daltonismo": "Colours for colour blindness",
        "Colores suaves": "Soft colours",
        "Maximizar": "Maximise",
        "Minimizar": "Minimise",
        "maximiza / restaura": "maximises / restores",
        "al borde izq./der.: media pantalla; arriba: maximizar": "at the left/right edge: half screen; at the top: maximise",
        "Tonos tranquilos, sin blanco que deslumbre. Para quien se cansa con colores fuertes.":
            "Calm tones, without dazzling white. For people who get tired with strong colours.",
        "formato no reconocido (BMP, PPM o PGM)": "format not recognised (BMP, PPM or PGM)",
        "Pantalla: framebuffer real del adaptador de vídeo,": "Screen: the real framebuffer of the video adaptor,",
        # 3.1.0: fondos de PyOS
        "Escala de grises": "Greyscale",
        "Gris carbón": "Charcoal grey",
    },
    "sistema": {
        "Necesita un adaptador VBE (QEMU std-VGA, VirtualBox VBoxSVGA/VBoxVGA) y ratón PS/2.":
            "It needs a VBE adaptor (QEMU std-VGA, VirtualBox VBoxSVGA/VBoxVGA) and a PS/2 mouse.",
    },
}

# ---------------------------------------------------------------- pt-BR (sobre pt)
_PT_BR = {
    "look": {
        # 3.1.0: fondos de PyOS
        "Fondos de PyOS": "Papéis de parede do PyOS",
        "Fondos de PyOS...": "Papéis de parede do PyOS...",
        "Fondo de escritorio: %d · %s": "Papel de parede: %d · %s",
        "Escala de grises": "Escala de cinza",
        "Gris carbón": "Cinza-carvão",
        "Caramelo": "Bala",
        "Nevada": "Nevasca",
        "Píxeles": "Pixels",
        "Neón": "Neon",
        "Neón rosa": "Neon rosa",
        "Rejilla": "Grade",
        "Arranque": "Inicialização",
        "Consola UEFI": "Console UEFI",
        "Blanco roto": "Branco gelo",
        "\n\nHay cambios sin guardar en:\n": "\n\nHá alterações não salvas em:\n",
        "\n\nLa ventana se ha cerrado. El resto del escritorio sigue funcionando.":
            "\n\nA janela foi fechada. O resto da área de trabalho continua funcionando.",
        "\n(registro: /var/log/look.log)": "\n(registro: /var/log/look.log)",
        "   (%d pestañas)": "   (%d abas)",
        "(archivo binario: %d bytes, no se muestra)": "(arquivo binário: %d bytes, não é exibido)",
        "(fichero binario)": "(arquivo binário)",
        "1-6 herramientas, Ctrl+Z deshace, rueda desplaza": "1-6 ferramentas, Ctrl+Z desfaz, a roda rola",
        "Acerca de": "Sobre",
        "Acerca de PyOS LOOK": "Sobre o PyOS LOOK",
        "Ajustes": "Configurações",
        "Al arrancar": "Ao iniciar",
        "Ahora manda el tema de Accesibilidad (alto contraste o colores suaves); este se usará cuando lo quites.":
            "Agora vale o tema de Acessibilidade (alto contraste ou cores suaves); este será usado quando você o desativar.",
        "Archivo: %s\nTamaño: %s (%d bytes)": "Arquivo: %s\nTamanho: %s (%d bytes)",
        "Archivos": "Arquivos",
        "Archivos - ": "Arquivos - ",
        "Archivos: %s %s\nen %s": "Arquivos: %s %s\nem %s",
        "Arrastrar título": "Arrastar o título",
        "Borrar": "Excluir",
        "Ctrl, Alt y Mayús se quedan pulsadas solas: pulsa una y después la otra tecla.":
            "Ctrl, Alt e Shift ficam pressionadas sozinhas: pressione uma e depois a outra tecla.",
        "Ctrl+S guarda": "Ctrl+S salva",
        "Cronómetro": "Cronômetro",
        "Desinstalar": "Desinstalar",
        "Ctrl+L dirección, Retroceso atrás, Esc cancela, F5 recarga":
            "Ctrl+L endereço, Backspace volta, Esc cancela, F5 recarrega",
        "El dibujo tiene cambios sin guardar. ¿Cerrar igualmente?":
            "O desenho tem alterações não salvas. Fechar mesmo assim?",
        "El teclado se elige aparte, en la pestaña Teclado. En PyOS Term: orden 'idioma'.":
            "O teclado é escolhido à parte, na aba Teclado. No PyOS Term: comando 'idioma'.",
        "Error al guardar: %s": "Erro ao salvar: %s",
        "Es un cambio grande: tú decides cuándo instalarla.": "É uma mudança grande: você decide quando instalar.",
        "Escritorio": "Área de trabalho",
        "Fichero:": "Arquivo:",
        "Fondo de escritorio": "Papel de parede",
        "Fondo de escritorio:": "Papel de parede:",
        "Guarda tu trabajo antes de reiniciar.": "Salve seu trabalho antes de reiniciar.",
        "Guardado %s": "%s salvo",
        "Guardar": "Salvar",
        "Guardar como": "Salvar como",
        "Guardar como (BMP):": "Salvar como (BMP):",
        "Guardar en:": "Salvar em:",
        "Guardar imagen": "Salvar imagem",
        "Guardar informe": "Salvar relatório",
        "Has desinstalado PyOS LOOK.\nSeguirá abierto hasta que salgas;\ndespués el selector arrancará en modo Term.":
            "Você desinstalou o PyOS LOOK.\nEle continuará aberto até você sair;\ndepois o seletor vai iniciar no modo Term.",
        "Informe guardado en ": "Relatório salvo em ",
        "Las ventanas que abras a partir de ahora ya salen en el idioma elegido. Para cambiar también lo que ya está abierto, vuelve a abrir LOOK (las ventanas que lo permiten se recuperan).":
            "As janelas que você abrir a partir de agora já aparecem no idioma escolhido. Para mudar também o que já está aberto, abra o LOOK de novo (as janelas que permitem isso são recuperadas).",
        "Lo hace todo más grande y nítido. El 200 % necesita una pantalla grande.":
            "Deixa tudo maior e mais nítido. Os 200 % precisam de uma tela grande.",
        "Los avisos no salen encima de lo que haces: se guardan y la barra dice cuántos hay.":
            "Os avisos não aparecem por cima do que você está fazendo: ficam guardados e a barra diz quantos há.",
        "Más espacio entre letras y entre líneas al leer textos largos (ayuda con la dislexia).":
            "Mais espaço entre letras e entre linhas ao ler textos longos (ajuda com a dislexia).",
        "Más lento: tienes más tiempo entre los dos clics.": "Mais lento: você tem mais tempo entre os dois cliques.",
        "Mover al escritorio %d": "Mover para a área de trabalho %d",
        "Nada cambia al pasar el ratón y las ventanas se mueven con un contorno.":
            "Nada muda ao passar o mouse e as janelas se movem com um contorno.",
        "No guardar": "Não salvar",
        "No se pudo guardar:\n%s": "Não foi possível salvar:\n%s",
        "No se pudo guardar: %s": "Não foi possível salvar: %s",
        "No se pudo renombrar:\n%s": "Não foi possível renomear:\n%s",
        "Nombre (o parte) a buscar en %s:": "Nome (ou parte) para buscar em %s:",
        "Paint: guardado\n%s": "Paint: salvo\n%s",
        "Pantalla ": "Tela ",
        "Pantalla: framebuffer real del adaptador de vídeo,": "Tela: framebuffer real do adaptador de vídeo,",
        "Pestaña": "Aba",
        "Puedes seguir usando el ordenador mientras tanto.": "Você pode continuar usando o computador enquanto isso.",
        "Puntero del ratón": "Ponteiro do mouse",
        "Recordar las ventanas de cada escritorio al volver:": "Lembrar as janelas de cada área de trabalho ao voltar:",
        "Renombrar": "Renomear",
        "Resalta la línea que estás leyendo en Notas, Ayuda e informes.":
            "Destaca a linha que você está lendo nas Notas, na Ajuda e nos relatórios.",
        "Ruta del archivo:": "Caminho do arquivo:",
        "Se empieza a usar cuando reinicias el ordenador.": "Começa a ser usada quando você reiniciar o computador.",
        "Se quedan hasta que los cierras con un clic: tienes todo el tiempo para leerlos.":
            "Ficam até você fechá-los com um clique: você tem todo o tempo para lê-los.",
        "Solo se ve la ventana que usas; el escritorio queda limpio.":
            "Só aparece a janela que você usa; a área de trabalho fica limpa.",
        "Supr borra, F2 renombra, Ctrl+C/X/V archivos, Ctrl+L ir a":
            "Del exclui, F2 renomeia, Ctrl+C/X/V arquivos, Ctrl+L ir para",
        "Tamaño: %s (%d bytes)": "Tamanho: %s (%d bytes)",
        "Teclas fijas": "Teclas de aderência",
        "Tema (se aplica al pulsarlo):": "Tema (aplica-se ao clicar):",
        "Tu sistema sigue igual que antes: no se ha cambiado nada.": "Seu sistema continua igual: nada foi alterado.",
        "Tu versión de ahora se guarda. Si la nueva no arranca bien, PyOS vuelve sola a la de ahora.":
            "Sua versão atual é guardada. Se a nova não iniciar bem, o PyOS volta sozinho para a atual.",
        "Un marco grueso, amarillo y negro, en el botón que se pulsa con Intro.":
            "Uma moldura grossa, amarela e preta, no botão que é acionado com Enter.",
        "Una tecla mantenida tarda más en repetirse y se ignoran las pulsaciones dobles sin querer.":
            "Uma tecla mantida pressionada demora mais para se repetir e toques duplos sem querer são ignorados.",
        "VirtualBox y QEMU dan la hora local del host al firmware.": "O VirtualBox e o QEMU passam ao firmware a hora local do host.",
        "Ya está descargada.": "Já está baixada.",
        "abre el menú PyOS (luego flechas, una letra salta a esa opción)":
            "abre o menu PyOS (depois setas, uma letra pula para essa opção)",
        "al atender el ratón o el teclado": "ao tratar o mouse ou o teclado",
        "al borde izq./der.: media pantalla; arriba: maximizar": "na borda esq./dir.: meia tela; no alto: maximizar",
        "el portapapeles de archivos está vacío": "a área de transferência de arquivos está vazia",
        "el proceso de descarga terminó sin datos": "o processo de download terminou sem dados",
        "error al guardar: %s": "erro ao salvar: %s",
        "fondo de escritorio: %s": "papel de parede: %s",
        "guardado: %s": "salvo: %s",
        "guardar / abrir (Notas, Paint)": "salvar / abrir (Notas, Paint)",
        "look: no se puede usar la pantalla gráfica: %s": "look: não é possível usar a tela gráfica: %s",
        "menú del escritorio, de la tarea (barra) o de la app": "menu da área de trabalho, da tarefa (barra) ou do app",
        "ratón y teclado PS/2 manejados por el kernel PyOS.": "mouse e teclado PS/2 controlados pelo kernel PyOS.",
        "rueda: desplazar": "roda: rolar",
        "sin guardar": "não salvo",
        "sin ratón: Super/F1 menú, flechas e Intro": "sem mouse: Super/F1 menu, setas e Enter",
        "¿Borrar el archivo \"%s\"?": "Excluir o arquivo \"%s\"?",
        "¿Borrar la carpeta \"%s\"%s?": "Excluir a pasta \"%s\"%s?",
        "¿Guardar los cambios de %s?": "Salvar as alterações de %s?",
        "Cronómetro": "Cronômetro",
        "Abrir con un solo clic": "Abrir com um só clique",
        "Clic derecho": "Clique direito",
        "Clic en el reloj": "Clique no relógio",
        "Doble clic título": "Clique duplo no título",
        "Velocidad del doble clic": "Velocidade do clique duplo",
        "Pantalla ": "Tela ",
        "Contorno en pantallas reales, contenido en la emulada.": "Contorno em telas reais, conteúdo na emulada.",
    },
    "sistema": {
        # 3.1.0: pantalla de inicio de sesión
        "F2 · ENTRAR COMO INVITADO (NO SE GUARDA NADA)": "F2 · ENTRAR COMO CONVIDADO (NADA É SALVO)",
        "Contraseña": "Senha",
        "Usuario": "Usuário",
        "Usuario «%s» sin contraseña: sesión de invitado (se borra al salir).":
            "Usuário «%s» sem senha: sessão de convidado (apagada ao sair).",
        "PyOS · Iniciar sesión": "PyOS · Entrar",
        "\n%d directorios, %d ficheros": "\n%d pastas, %d arquivos",
        "      (prueba también: python)": "      (experimente também: python)",
        "      Arrancando PyOS Term. Instálalo con: pkg install look": "      Iniciando o PyOS Term. Para instalá-lo: pkg install look",
        "    (sin red: descarga el paquete .ucb de la Release e impórtalo con 'uc importar')":
            "    (sem rede: baixe o pacote .ucb da Release e importe-o com 'uc importar')",
        " y descargada: instálala con 'uc instalar'": " e baixada: instale-a com 'uc instalar'",
        "1. Para instalarla escribe:   uc instalar": "1. Para instalá-la, digite:   uc instalar",
        "2. Después reinicia con:      reboot": "2. Depois reinicie com:       reboot",
        ": es una versión mayor, instálala con 'uc instalar'": ": é uma versão principal, instale-a com 'uc instalar'",
        "Escribe código Python. Bloques: termina con una línea vacía. Salir: exit() o Ctrl-D.":
            "Digite código Python. Blocos: termine com uma linha vazia. Sair: exit() ou Ctrl-D.",
        "Los programas que abras a partir de ahora ya usan este idioma. Reinicia para cambiarlo en todo el sistema.":
            "Os programas que você abrir a partir de agora já usam este idioma. Reinicie para mudá-lo em todo lugar.",
        "Necesita un adaptador VBE (QEMU std-VGA, VirtualBox VBoxSVGA/VBoxVGA) y ratón PS/2.":
            "Precisa de um adaptador VBE (QEMU std-VGA, VirtualBox VBoxSVGA/VBoxVGA) e de um mouse PS/2.",
        "PyOS %s preparado: reinicia para usarlo": "PyOS %s pronto: reinicie para usá-lo",
        "PyOS LOOK, entorno gráfico: escritorio, ventanas, terminal, archivos, navegador, Paint, visor de imágenes, calculadora":
            "PyOS LOOK, ambiente gráfico: área de trabalho, janelas, terminal, arquivos, navegador, Paint, visualizador, calculadora",
        "PyOS LOOK instalado: ejecuta 'look' o elige 'PyOS LOOK' en el selector de arranque.":
            "PyOS LOOK instalado: execute 'look' ou escolha 'PyOS LOOK' no seletor de inicialização.",
        "Si la nueva no arranca bien, PyOS vuelve sola a la de ahora.": "Se a nova não iniciar bem, o PyOS volta sozinho para a atual.",
        "Tú eres X. Elige casilla 1-9.": "Você é o X. Escolha uma casa 1-9.",
        "[UC] PyOS %s preparado: reinicia para probarlo (reboot)": "[UC] PyOS %s pronto: reinicie para testá-lo (reboot)",
        "[UC] PyOS %s preparado: reinicia para usarlo (reboot)": "[UC] PyOS %s pronto: reinicie para usá-lo (reboot)",
        "edit: %s (%d líneas). 'h' para ayuda.": "edit: %s (%d linhas). 'h' para ajuda.",
        "guardado: %d líneas": "salvo: %d linhas",
        "hay cambios sin guardar (usa w, o q! para salir igualmente)": "há alterações não salvas (use w, ou q! para sair mesmo assim)",
        "init: has salido de PyOS LOOK; arrancando PyOS Term.": "init: você saiu do PyOS LOOK; iniciando o PyOS Term.",
        "jugos": "jugos",
        "ratón: %s  — mueve el ratón, una tecla sale": "mouse: %s  — mova o mouse, uma tecla sai",
        "sistema de archivos": "sistema de arquivos",
        "sistema de archivos con %d errores": "sistema de arquivos com %d erros",
        "uc: PyOS %s descargada; instálala con: uc instalar": "uc: PyOS %s baixada; instale-a com: uc instalar",
        "uc: descargando %s (%d de %d bytes%s)": "uc: baixando %s (%d de %d bytes%s)",
        "uso: edit FICHERO": "uso: edit ARQUIVO",
        "uso: grep PATRÓN [FICHERO]": "uso: grep PADRÃO [ARQUIVO]",
        "uso: wget http://host[:puerto]/ruta [-O fichero]": "uso: wget http://host[:porta]/caminho [-O arquivo]",
        "¡Has ganado!": "Você ganhou!",
        "¡2048! Sigue si quieres": "2048! Continue se quiser",
        "dev: no hay teclado PS/2 que configurar (consola serie o máquina emulada)":
            "dev: não há teclado PS/2 para configurar (console serial ou máquina emulada)",
        "teclado: teclas fijas %s, teclado lento %s": "teclado: teclas de aderência %s, teclado lento %s",
        "Calentando el intérprete": "Aquecendo o interpretador",
        "Alineando los bits": "Alinhando os bits",
        "Quitando un milisegundo": "Tirando um milissegundo",
        "Puliendo el milisegundo quitado": "Polindo o milissegundo tirado",
        "MODO TURBO ACTIVADO: PyOS ahora arranca 1 ms más rápido.*":
            "MODO TURBO ATIVADO: o PyOS agora inicia 1 ms mais rápido.*",
        "Este comando ha tardado %d ms en ahorrarte 1 ms.": "Este comando levou %d ms para economizar 1 ms pra você.",
        "* De una vez a otra el arranque varía cientos de ms: ese milisegundo no se puede medir, así que no se puede demostrar ni desmentir.":
            "* De uma vez para outra a inicialização varia centenas de ms: esse milissegundo não dá para medir, então não dá para provar nem desmentir.",
        "  (turbo no toca nada del sistema. Pero oye, ¿quién lo va a notar?)":
            "  (o turbo não mexe em nada. Mas, sério, quem vai perceber?)",
    },
}
_PT_BR["sistema"].pop("jugos")
V["pt-BR"] = _PT_BR

# ---------------------------------------------------------------- es-419 (sobre es-ES)
V["es-419"] = {
    "look": {
        "Melocotón": "Durazno",
        "Abrir con un solo clic": "Abrir con un solo clic",
        "Archivo: %s\nTamaño: %s (%d bytes)": "Archivo: %s\nTamaño: %s (%d bytes)",
        "Ctrl, Alt y Mayús se quedan pulsadas solas: pulsa una y después la otra tecla.":
            "Ctrl, Alt y Mayús quedan presionadas solas: presiona una y después la otra tecla.",
        "Escritorio": "Escritorio",
        "Fichero:": "Archivo:",
        "Guarda tu trabajo antes de reiniciar.": "Guarda tu trabajo antes de reiniciar.",
        "Pantalla: framebuffer real del adaptador de vídeo,": "Pantalla: framebuffer real del adaptador de video,",
        "Puedes seguir usando el ordenador mientras tanto.": "Puedes seguir usando la computadora mientras tanto.",
        "Puntero del ratón": "Puntero del mouse",
        "Se empieza a usar cuando reinicias el ordenador.": "Se empieza a usar cuando reinicias la computadora.",
        "Nada cambia al pasar el ratón y las ventanas se mueven con un contorno.":
            "Nada cambia al pasar el mouse y las ventanas se mueven con un contorno.",
        "Un marco grueso, amarillo y negro, en el botón que se pulsa con Intro.":
            "Un marco grueso, amarillo y negro, en el botón que se presiona con Enter.",
        "Tema (se aplica al pulsarlo):": "Tema (se aplica al presionarlo):",
        "Una tecla mantenida tarda más en repetirse y se ignoran las pulsaciones dobles sin querer.":
            "Una tecla mantenida tarda más en repetirse y se ignoran las pulsaciones dobles accidentales.",
        "al atender el ratón o el teclado": "al atender el mouse o el teclado",
        "ratón y teclado PS/2 manejados por el kernel PyOS.": "mouse y teclado PS/2 manejados por el kernel PyOS.",
        "sin ratón: Super/F1 menú, flechas e Intro": "sin mouse: Super/F1 menú, flechas y Enter",
        "\n[proceso terminado: %s] Intro cierra la ventana\n": "\n[proceso terminado: %s] Enter cierra la ventana\n",
        "fin: Intro o clic para otra": "fin: Enter o clic para otra",
        "¿Apagar el equipo?%s": "¿Apagar la computadora?%s",
        "¿Reiniciar el equipo?%s": "¿Reiniciar la computadora?%s",
        "Supr borra, F2 renombra, Ctrl+C/X/V archivos, Ctrl+L ir a":
            "Supr borra, F2 cambia el nombre, Ctrl+C/X/V archivos, Ctrl+L ir a",
        "Renombrar": "Cambiar nombre",
        "No se pudo renombrar:\n%s": "No se pudo cambiar el nombre:\n%s",
        "Pegar": "Pegar",
        "Copiar": "Copiar",
    },
    "sistema": {
        "\n%d directorios, %d ficheros": "\n%d directorios, %d archivos",
        "%d errores en el log del kernel": "%d errores en el registro del kernel",
        "Necesita un adaptador VBE (QEMU std-VGA, VirtualBox VBoxSVGA/VBoxVGA) y ratón PS/2.":
            "Necesita un adaptador VBE (QEMU std-VGA, VirtualBox VBoxSVGA/VBoxVGA) y un mouse PS/2.",
        "Intro: otra   Q: salir": "Enter: otra   Q: salir",
        "Gana el ordenador.": "Gana la computadora.",
        "ratón: %s  — mueve el ratón, una tecla sale": "mouse: %s  — mueve el mouse, una tecla sale",
        "↑/↓ elegir · Intro jugar · número directo · Q salir": "↑/↓ elegir · Enter jugar · número directo · Q salir",
        "uso: edit FICHERO": "uso: edit ARCHIVO",
        "uso: grep PATRÓN [FICHERO]": "uso: grep PATRÓN [ARCHIVO]",
        "uso: wget http://host[:puerto]/ruta [-O fichero]": "uso: wget http://host[:puerto]/ruta [-O archivo]",
        "pkg: %s: %d ficheros, %d con diferencias": "pkg: %s: %d archivos, %d con diferencias",
        "pkg: instalado %s %s (%d ficheros, %s)": "pkg: instalado %s %s (%d archivos, %s)",
        "los ficheros no son los del manifiesto firmado": "los archivos no son los del manifiesto firmado",
        "falta fichero tras ": "falta archivo tras ",
        "entrada de fichero inválida: ": "entrada de archivo inválida: ",
    },
}

# ---------------------------------------------------------------- ca-valencia (sobre ca)
# En "look" las claves son el texto catalán ya traducido (es más fácil revisar así las formas
# valencianas); main() las pasa a la clave castellana con el catálogo ca/look.json.
VAL_LOOK_BY_CA = {
        "Cercar": "Buscar",
        "Cercar  (Alt+L)": "Buscar  (Alt+L)",
        "Cercar i llançar": "Buscar i llançar",
        "Text a cercar (F3 repeteix):": "Text a buscar (F3 repetix):",
        "Nom (o part) a cercar a %s:": "Nom (o part) a buscar en %s:",
        "cercar / següent (Notes)": "buscar / següent (Notes)",
        "Explorador - cerca: ": "Explorador - busca: ",
        " (cerca limitada)": " (busca limitada)",
        "Desa la feina abans de reiniciar.": "Guarda el treball abans de reiniciar.",
        "Desat %s": "Guardat %s",
        "Desar": "Guardar",
        "Desar com": "Guardar com",
        "Desar com (BMP):": "Guardar com (BMP):",
        "Desar a:": "Guardar en:",
        "Desar imatge": "Guardar imatge",
        "Desar informe": "Guardar informe",
        "No desar": "No guardar",
        "Paint: desat\n%s": "Paint: guardat\n%s",
        "desat: %s": "guardat: %s",
        "sense desar": "sense guardar",
        "desar / obrir (Notes, Paint)": "guardar / obrir (Notes, Paint)",
        "Error en desar: %s": "Error en guardar: %s",
        "error en desar: %s": "error en guardar: %s",
        "No s'ha pogut desar:\n%s": "No s'ha pogut guardar:\n%s",
        "No s'ha pogut desar: %s": "No s'ha pogut guardar: %s",
        "Vols desar els canvis de %s?": "Vols guardar els canvis de %s?",
        "Informe desat a ": "Informe guardat en ",
        "\n\nHi ha canvis sense desar a:\n": "\n\nHi ha canvis sense guardar en:\n",
        "El dibuix té canvis sense desar. Vols tancar igualment?": "El dibuix té canvis sense guardar. Vols tancar igualment?",
        "Ctrl+S desa": "Ctrl+S guarda",
        "Sortir": "Eixir",
        "Sortir a PyOS Term": "Eixir a PyOS Term",
        "Sortir de LOOK": "Eixir de LOOK",
        "Vols sortir a PyOS Term?": "Vols eixir a PyOS Term?",
        "LOOK no recordarà les finestres en sortir i entrar.": "LOOK no recordarà les finestres en eixir i entrar.",
        "LOOK recordarà les finestres en sortir i entrar.": "LOOK recordarà les finestres en eixir i entrar.",
        "Has desinstal·lat PyOS LOOK.\nContinuarà obert fins que en surtis;\ndesprés el selector arrencarà en mode Term.":
            "Has desinstal·lat PyOS LOOK.\nContinuarà obert fins que n'isques;\ndesprés el selector arrancarà en mode Term.",
        "Les finestres que obris a partir d'ara ja surten en l'idioma triat. Per canviar també el que ja està obert, torna a obrir LOOK (les finestres que ho permeten es recuperen).":
            "Les finestres que obris a partir d'ara ja ixen en l'idioma triat. Per a canviar també el que ja està obert, torna a obrir LOOK (les finestres que ho permeten es recuperen).",
        "Els avisos no surten damunt del que fas: es guarden i la barra diu quants n'hi ha.":
            "Els avisos no ixen damunt del que fas: es guarden i la barra diu quants n'hi ha.",
        "Avui": "Hui",
        "Avui: %s %d de %s de %d": "Hui: %s %d de %s de %d",
        "Mida de tot (text, botons, icones)": "Grandària de tot (text, botons, icones)",
        "Mida: %s (%d bytes)": "Grandària: %s (%d bytes)",
        "Fitxer: %s\nMida: %s (%d bytes)": "Fitxer: %s\nGrandària: %s (%d bytes)",
        "Restaurar la mida": "Restaurar la grandària",
        "mida de BMP no vàlida": "grandària de BMP no vàlida",
        "En arrencar": "En arrancar",
        "No arrencar": "No arrancar",
        "no disponible (arrencada nativa)": "no disponible (arrancada nativa)",
        "Es comença a fer servir quan reinicies l'ordinador.": "Es comença a utilitzar quan reinicies l'ordinador.",
        "Pots continuar fent servir l'ordinador mentrestant.": "Pots continuar utilitzant l'ordinador mentrestant.",
        "A punt per fer servir": "A punt per a utilitzar",
        "Només es veu la finestra que fas servir; l'escriptori queda net.": "Només es veu la finestra que utilitzes; l'escriptori queda net.",
        "Tons tranquils, sense blanc que enlluerni. Per a qui es cansa amb colors forts.":
            "Tons tranquils, sense blanc que enlluerne. Per a qui es cansa amb colors forts.",
        "Ara mana el tema d'Accessibilitat (alt contrast o colors suaus); aquest es farà servir quan el treguis.":
            "Ara mana el tema d'Accessibilitat (alt contrast o colors suaus); este s'utilitzarà quan el lleves.",
}

V["ca-valencia"] = {"sistema": {
    "         si no arranca bien, el sistema vuelve solo a la versión anterior.":
        "         si no arranca bé, el sistema torna a soles a la versió anterior.",
    "    si no arranca bien, el sistema vuelve solo a la versión anterior.":
        "    si no arranca bé, el sistema torna a soles a la versió anterior.",
    "Escribe código Python. Bloques: termina con una línea vacía. Salir: exit() o Ctrl-D.":
        "Escriu codi Python. Blocs: acaba amb una línia buida. Eixir: exit() o Ctrl-D.",
    "Q   salir": "Q   eixir",
    "Intro: otra   Q: salir": "Retorn: una altra   Q: eixir",
    "Flechas mover · Espacio destapar · F bandera · Q salir": "Fletxes moure · Espai destapar · F bandera · Q eixir",
    "Flechas/WASD mover · P pausa · Q salir": "Fletxes/WASD moure · P pausa · Q eixir",
    "Flechas/WASD · U deshacer · Q salir": "Fletxes/WASD · U desfer · Q eixir",
    "←/→ mover · Espacio disparar · Q salir": "←/→ moure · Espai disparar · Q eixir",
    "←/→ o A/D · Espacio sacar · Q salir": "←/→ o A/D · Espai servir · Q eixir",
    "↑/↓ elegir · Intro jugar · número directo · Q salir": "↑/↓ triar · Retorn jugar · número directe · Q eixir",
    "↑/↓ o W/S · primero a %d · Q salir": "↑/↓ o W/S · primer a %d · Q eixir",
    "   Alt+N nueva · Alt+1..9 cambia · Alt+X cierra · Alt+Q sale": "   Alt+N nova · Alt+1..9 canvia · Alt+X tanca · Alt+Q ix",
    "uso: term     (Alt+N nueva sesión, Alt+1..9 cambia, Alt+X cierra, Alt+Q sale)":
        "ús: term     (Alt+N nova sessió, Alt+1..9 canvia, Alt+X tanca, Alt+Q ix)",
    "sintaxis: cmd args | cmd2 < in > out >> app &      Ctrl-C interrumpe, Ctrl-D sale":
        "sintaxi: cmd args | cmd2 < in > out >> app &      Ctrl-C interromp, Ctrl-D ix",
    "\x1b[1;1H\x1b[7m PyOS Monitor   q sale · flechas eligen · k mata \x1b[K\x1b[0m":
        "\x1b[1;1H\x1b[7m PyOS Monitor   q ix · fletxes trien · k mata \x1b[K\x1b[0m",
    "ratón: %s  — mueve el ratón, una tecla sale": "ratolí: %s  — mou el ratolí, una tecla ix",
    "hay cambios sin guardar (usa w, o q! para salir igualmente)": "hi ha canvis sense guardar (utilitza w, o q! per a eixir igualment)",
    "guardado: %d líneas": "guardat: %d línies",
    "init: has salido de PyOS LOOK; arrancando PyOS Term.": "init: has eixit de PyOS LOOK; s'arranca PyOS Term.",
    "Ctrl+Alt+Supr reinicia": "Ctrl+Alt+Supr reinicia",
    "Los programas que abras a partir de ahora ya usan este idioma. Reinicia para cambiarlo en todo el sistema.":
        "Els programes que obris a partir d'ara ja utilitzen este idioma. Reinicia per a canviar-lo en tot arreu.",
    "Si la nueva no arranca bien, PyOS vuelve sola a la de ahora.": "Si la nova no arranca bé, PyOS torna a soles a l'actual.",
    "órdenes:\n  p            mostrar el fichero con números de línea\n  a            añadir líneas al final (termina con una línea que sea solo '.')\n  i N          insertar antes de la línea N (termina con '.')\n  d N          borrar la línea N\n  r N TEXTO    reemplazar la línea N por TEXTO\n  w            guardar        q  salir        wq  guardar y salir\n  h            esta ayuda":
        "ordres:\n  p            mostrar el fitxer amb números de línia\n  a            afegir línies al final (acaba amb una línia que siga només '.')\n  i N          inserir abans de la línia N (acaba amb '.')\n  d N          esborrar la línia N\n  r N TEXT     substituir la línia N per TEXT\n  w            guardar        q  eixir        wq  guardar i eixir\n  h            esta ajuda",
}}

# ---------------------------------------------------------------- ca-AD (sobre ca)
# El catalán de Andorra es el estándar (IEC); solo cambia lo propio del país.
V["ca-AD"] = {"look": {}, "sistema": {}}



# ---------------------------------------------------------------- 4.0.0: textos nuevos
V["pt-BR"]["look"].update({
    "update center uc buscar descargar instalar volver historial versión": "update center uc procurar baixar instalar reverter histórico versão",
    "security pysecurity cuentas usuarios grupos elevaciones auditoría sucesos políticas capacidades integridad": "security pysecurity contas usuários grupos elevações auditoria eventos políticas capacidades integridade",
    "storage disco volumen espacio cuotas cifrado inodos caché fsck": "storage disco volume espaço cotas criptografia inodes cache fsck",
    "Registros y diagnóstico": "Registros e diagnóstico",
    "Buscando actualizaciones": "Procurando atualizações",
    "Descargando": "Baixando",
    "Se instalará la versión descargada y el próximo arranque será de prueba.\nHace falta la contraseña de un administrador.": "A versão baixada será instalada e a próxima inicialização será de teste.\nÉ preciso a senha de um administrador.",
    "El próximo arranque usará la otra versión instalada.\nHace falta la contraseña de un administrador.": "A próxima inicialização usará a outra versão instalada.\nÉ preciso a senha de um administrador.",
    "el fichero tiene que ser de root y nadie más puede escribirlo; /sbin no se limita)": "o arquivo tem de ser do root e mais ninguém pode escrever nele; /sbin não é limitado)",
    "Poner cuota": "Definir cota",
    "Leyendo el estado del sistema...": "Lendo o estado do sistema...",
    "Descargar": "Baixar",
    "Guardar registro": "Salvar registro",
    "Ejecutando el diagnóstico...": "Executando o diagnóstico...",
    "Comprobando...": "Verificando...",
    "Borrar regla": "Excluir regra",
    "Preguntando a netd...": "Perguntando ao netd...",
    "Aplicando (pantalla de confianza)...": "Aplicando (tela de confiança)...",
    "Midiendo...": "Medindo...",
    "Ninguna sección coincide con la búsqueda.": "Nenhuma seção corresponde à pesquisa.",
    "desde el arranque · ver Registros": "desde a inicialização · ver Registros",
    "Volviendo a la versión anterior": "Voltando à versão anterior",
    "Registro del kernel (klog_read) · %d líneas": "Registro do kernel (klog_read) · %d linhas",
    "¿Quitar la regla %d?": "Excluir a regra %d?",
    "Cuota": "Cota",
    "midiendo (hacen falta dos lecturas)": "medindo (são precisas duas leituras)",
    "arranque de prueba sin confirmar": "inicialização de teste sem confirmar",
    "Conjunto activo: %s · arranque de prueba: %s": "Conjunto ativo: %s · inicialização de teste: %s",
    "Guardado en ": "Salvo em "
})
V["pt-BR"]["sistema"].update({
    "Cuotas: ninguna": "Cotas: nenhuma",
    "Caché de bloques: %s kB pendientes de escribir": "Cache de blocos: %s kB a gravar",
    "Cifrado del volumen de datos: %s": "Criptografia do volume de dados: %s",
    "Cuota uid %-5d %5d MiB de %s": "Cota uid %-5d %5d MiB de %s",
    "almacenamiento: cuota del uid %d: %s": "almacenamiento: cota do uid %d: %s",
    "Por defecto: entrada %s, salida %s": "Padrão: entrada %s, saída %s",
    "pkg: descargando %s %s de %s": "pkg: baixando %s %s de %s",
    "pkg: no se pudo anotar el historial: %s": "pkg: não foi possível registrar o histórico: %s"
})
VAL_LOOK_BY_CA.update({
    "update center uc cercar baixar instal·lar tornar historial versió": "update center uc buscar baixar instal·lar tornar historial versió",
    "logs dmesg kernel errors avisos diagnòstic kcfs oops desar": "logs dmesg kernel errors avisos diagnòstic kcfs oops guardar",
    "Cercant actualitzacions": "Buscant actualitzacions",
    "S'instal·larà la versió baixada i la propera arrencada serà de prova.\nCal la contrasenya d'un administrador.": "S'instal·larà la versió baixada i la pròxima arrancada serà de prova.\nCal la contrasenya d'un administrador.",
    "La propera arrencada farà servir l'altra versió instal·lada.\nCal la contrasenya d'un administrador.": "La pròxima arrancada utilitzarà l'altra versió instal·lada.\nCal la contrasenya d'un administrador.",
    "Desar el registre": "Guardar el registre",
    "No hi ha res a mostrar amb aquest filtre.": "No hi ha res a mostrar amb este filtre.",
    "Cap secció no coincideix amb la cerca.": "Cap secció no coincidix amb la busca.",
    "des de l'arrencada · vegeu Registres": "des de l'arrancada · vegeu Registres",
    "Vols treure la regla %d?": "Vols traure la regla %d?",
    "arrencada de prova sense confirmar": "arrancada de prova sense confirmar",
    "Conjunt actiu: %s · arrencada de prova: %s": "Conjunt actiu: %s · arrancada de prova: %s",
    "Desat a ": "Guardat en ",
    "Cercar ( / )": "Buscar ( / )"
})
V["ca-valencia"]["sistema"].update({
    " (no se pudieron guardar: se pierden al reiniciar)": " (no s'han pogut guardar: es perden en reiniciar)",
    "%s: no coincide con el sha256 del índice de %s": "%s: no coincidix amb el sha256 de l'índex de %s",
    "pkg: %s está revocada; quita antes la línea «revoke %s» de %s si de verdad quieres": "pkg: %s està revocada; si de veres ho vols, trau abans la línia «revoke %s» de %s"
})
V["es-419"]["look"].update({
    "el fichero tiene que ser de root y nadie más puede escribirlo; /sbin no se limita)": "el archivo tiene que ser de root y nadie más puede escribirlo; /sbin no se limita)"
})

# ---------------------------------------------------------------- 5.0.0: juegos y Chess
V["en-GB"]["look"].update({"Favorito": "Favourite"})
V["pt-BR"]["sistema"].update({
    "Has ganado en %d jugadas.": "Você venceu em %d jogadas.",
    "Tú: %s · Nivel: %s": "Você: %s · Nível: %s",
    "Pensando...": "Pensando...",
    "Tres en raya": "Jogo da velha",
    "Intro: otra · M: menú · Q: salir": "Enter: outra · M: menu · Q: sair",
    "«id» no válido o distinto del nombre del fichero": "«id» inválido ou diferente do nome do arquivo",
    "juegos 2D a pantalla completa: snake tetris pong breakout invaders 2048 minas chess":
        "jogos 2D em tela cheia: snake tetris pong breakout invaders 2048 minas chess",
})
V["pt-BR"]["look"].update({
    "%d ficheros .game no válidos (el primero: %s: %s)": "%d arquivos .game inválidos (o primeiro: %s: %s)",
    "Intro o doble clic: jugar · las marcas son de tu cuenta": "Enter ou clique duplo: jogar · as marcas são da sua conta",
})
V["ca-valencia"]["sistema"].update({
    "Flechas + Intro, o escribe e2e4 · U deshacer · V girar · R rendirse":
        "Fletxes + Retorn, o escriu e2e4 · U desfés · V gira · R rendix-te",
    "¿Rendirte? (S/N)": "Et rendixes? (S/N)",
    "Intro: otra · M: menú · Q: salir": "Retorn: una altra · M: menú · Q: ix",
    "N partida nueva · Q salir": "N partida nova · Q ix",
    "↑/↓ modo · ←/→ nivel · Intro jugar · Q salir": "↑/↓ mode · ←/→ nivell · Retorn juga · Q ix",
})
V["es-419"]["sistema"].update({
    "«id» no válido o distinto del nombre del fichero": "«id» no válido o distinto del nombre del archivo",
})
V["es-419"]["look"].update({
    "%d ficheros .game no válidos (el primero: %s: %s)": "%d archivos .game no válidos (el primero: %s: %s)",
})


def valencia_look():
    ca = json.loads((LOCALE / "ca" / "look.json").read_text("utf-8"))
    out = {}
    for es, txt in ca.items():
        if txt in VAL_LOOK_BY_CA:
            out[es] = VAL_LOOK_BY_CA[txt]
    missing = set(VAL_LOOK_BY_CA) - set(ca.values())
    if missing:
        raise SystemExit("ca-valencia: no están en ca/look.json: %r" % sorted(missing))
    return out


def main():
    V["ca-valencia"]["look"] = valencia_look()
    for code, doms in V.items():
        d = LOCALE / code
        d.mkdir(parents=True, exist_ok=True)
        for dom, cat in doms.items():
            (d / (dom + ".json")).write_text(
                json.dumps({k: cat[k] for k in sorted(cat)}, ensure_ascii=False, indent=1) + "\n", "utf-8")
            print("%s/%s: %d textos" % (code, dom, len(cat)))


if __name__ == "__main__":
    main()
