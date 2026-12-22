"""Textos de la pantalla gráfica de pánico (KCFS) en el idioma del sistema (5.0.0, U3).

Va en la imagen del kernel, no en el cargador: en un pánico no se lee nada del disco. El idioma
lo deja el kernel en k.boot_lang al arrancar (el mismo que guarda en la ESP para la BIOS); si el
pánico llega antes, inglés. El texto que sale por la consola, la UART y dmesg sigue siempre en
inglés (registro técnico). Lo que falte en un idioma sale en inglés.

"prev" debe nombrar la entrada del selector tal como la escribe boot/bootmsg.py (prev_title):
lo comprueba tests/test_kcfs_idioma.py."""

BASE = {"es-ES": "es", "es-419": "es", "en-US": "en", "en-GB": "en", "pt-PT": "pt", "pt-BR": "pt",
        "ca": "ca", "ca-AD": "ca", "ca-valencia": "ca", "eu": "eu", "gl": "gl", "de": "de",
        "fr": "fr", "it": "it"}

KEYS = ("title", "intro", "trial", "reboot", "prev", "saved", "unsaved", "details", "kind",
        "error", "stack", "footer",
        "k_hal", "k_memoria", "k_init", "k_almacenamiento", "k_interrupcion", "k_recursos",
        "k_excepcion", "k_kernel")

MSG = {
    "en": {
        "title": "PyOS has stopped",
        "intro": "A serious error happened in the kernel and PyOS stopped to protect your data.",
        "trial": "This was the trial boot of an update: the computer will restart and go back "
                 "to the previous version by itself.",
        "reboot": "To restart, press a key (or turn the computer off and on).",
        "prev": "If it happens again and the boot menu offers \"%s\", choose it.",
        "saved": "A report was saved: on the next boot you will see a notice, and the details "
                 "with cat /proc/kcfs.",
        "unsaved": "The report could not be saved to the disk.",
        "details": "Technical details (KCFS)",
        "kind": "Class",
        "error": "Error",
        "stack": "Stack (most recent first)",
        "footer": "KCFS \u00b7 PyOS Kernel Crash Failure System",
        "k_hal": "The machine (or the virtual machine) does not behave the way PyOS needs.",
        "k_memoria": "Memory has run out or is in an impossible state.",
        "k_init": "The first process of the system (init) has ended.",
        "k_almacenamiento": "A system or data volume is damaged or unusable, and it is not safe "
                            "to go on.",
        "k_interrupcion": "A hardware interrupt arrived that nothing knows how to handle.",
        "k_recursos": "The kernel ran out of memory or stack.",
        "k_excepcion": "The cause is an unexpected failure in the kernel's own code.",
        "k_kernel": "The kernel cannot keep running.",
    },
    "es": {
        "title": "PyOS se ha detenido",
        "intro": "Ha ocurrido un error grave en el kernel y PyOS se ha parado para proteger tus "
                 "datos.",
        "trial": "Era el arranque de prueba de una actualización: el equipo se reiniciará y "
                 "volverá solo a la versión anterior.",
        "reboot": "Para reiniciar, pulsa una tecla (o apaga y enciende el equipo).",
        "prev": "Si vuelve a pasar y el selector de arranque ofrece \u00ab%s\u00bb, elígela.",
        "saved": "Se ha guardado un informe: al volver a arrancar, verás un aviso y los detalles "
                 "con cat /proc/kcfs.",
        "unsaved": "No se ha podido guardar el informe en el disco.",
        "details": "Detalles técnicos (KCFS)",
        "kind": "Clase",
        "error": "Error",
        "stack": "Pila (la más reciente primero)",
        "footer": "KCFS \u00b7 Kernel Crash Failure System de PyOS",
        "k_hal": "La máquina (o la máquina virtual) no se comporta como PyOS necesita.",
        "k_memoria": "La memoria se ha agotado o está en un estado imposible.",
        "k_init": "El primer proceso del sistema (init) ha terminado.",
        "k_almacenamiento": "Un volumen del sistema o de datos está dañado o no se puede usar, "
                            "y no es seguro seguir.",
        "k_interrupcion": "Ha llegado una interrupción del hardware que nadie sabe atender.",
        "k_recursos": "El kernel se ha quedado sin memoria o sin pila.",
        "k_excepcion": "El motivo es un fallo inesperado en el propio código del kernel.",
        "k_kernel": "El kernel no puede seguir funcionando.",
    },
    "pt": {
        "title": "O PyOS parou",
        "intro": "Ocorreu um erro grave no kernel e o PyOS parou para proteger os teus dados.",
        "trial": "Era o arranque de teste de uma atualização: o computador vai reiniciar e "
                 "voltar sozinho à versão anterior.",
        "reboot": "Para reiniciar, carrega numa tecla (ou desliga e liga o computador).",
        "prev": "Se voltar a acontecer e o menu de arranque oferecer \u00ab%s\u00bb, escolhe-a.",
        "saved": "Foi guardado um relatório: no próximo arranque verás um aviso, e os detalhes "
                 "com cat /proc/kcfs.",
        "unsaved": "Não foi possível guardar o relatório no disco.",
        "details": "Detalhes técnicos (KCFS)",
        "kind": "Classe",
        "error": "Erro",
        "stack": "Pilha (a mais recente primeiro)",
        "footer": "KCFS \u00b7 Kernel Crash Failure System do PyOS",
        "k_hal": "A máquina (ou a máquina virtual) não se comporta como o PyOS precisa.",
        "k_memoria": "A memória esgotou-se ou está num estado impossível.",
        "k_init": "O primeiro processo do sistema (init) terminou.",
        "k_almacenamiento": "Um volume do sistema ou de dados está danificado ou inutilizável, "
                            "e não é seguro continuar.",
        "k_interrupcion": "Chegou uma interrupção de hardware que ninguém sabe tratar.",
        "k_recursos": "O kernel ficou sem memória ou sem pilha.",
        "k_excepcion": "A causa é uma falha inesperada no próprio código do kernel.",
        "k_kernel": "O kernel não pode continuar a funcionar.",
    },
    "ca": {
        "title": "El PyOS s'ha aturat",
        "intro": "Hi ha hagut un error greu al nucli i el PyOS s'ha aturat per protegir les teves "
                 "dades.",
        "trial": "Era l'arrencada de prova d'una actualització: l'ordinador es reiniciarà i "
                 "tornarà sol a la versió anterior.",
        "reboot": "Per reiniciar, prem una tecla (o apaga i encén l'ordinador).",
        "prev": "Si torna a passar i el menú d'arrencada ofereix \u00ab%s\u00bb, tria-la.",
        "saved": "S'ha desat un informe: en tornar a arrencar veuràs un avís, i els detalls amb "
                 "cat /proc/kcfs.",
        "unsaved": "No s'ha pogut desar l'informe al disc.",
        "details": "Detalls tècnics (KCFS)",
        "kind": "Classe",
        "error": "Error",
        "stack": "Pila (la més recent primer)",
        "footer": "KCFS \u00b7 Kernel Crash Failure System del PyOS",
        "k_hal": "La màquina (o la màquina virtual) no es comporta com el PyOS necessita.",
        "k_memoria": "La memòria s'ha esgotat o és en un estat impossible.",
        "k_init": "El primer procés del sistema (init) ha acabat.",
        "k_almacenamiento": "Un volum del sistema o de dades està malmès o no es pot fer servir, "
                            "i no és segur continuar.",
        "k_interrupcion": "Ha arribat una interrupció del maquinari que ningú no sap atendre.",
        "k_recursos": "El nucli s'ha quedat sense memòria o sense pila.",
        "k_excepcion": "El motiu és una fallada inesperada en el codi del mateix nucli.",
        "k_kernel": "El nucli no pot continuar funcionant.",
    },
    "eu": {
        "title": "PyOS gelditu egin da",
        "intro": "Errore larri bat gertatu da kernelean, eta PyOS gelditu egin da zure datuak "
                 "babesteko.",
        "trial": "Eguneratze baten proba-abiaraztea zen: ordenagailua berrabiaraziko da eta "
                 "aurreko bertsiora itzuliko da bere kabuz.",
        "reboot": "Berrabiarazteko, sakatu tekla bat (edo itzali eta piztu ordenagailua).",
        "prev": "Berriro gertatzen bada eta abiarazte-menuak \u00ab%s\u00bb eskaintzen badu, "
                "aukeratu hura.",
        "saved": "Txosten bat gorde da: hurrengo abiaraztean ohar bat ikusiko duzu, eta "
                 "xehetasunak cat /proc/kcfs-rekin.",
        "unsaved": "Ezin izan da txostena diskoan gorde.",
        "details": "Xehetasun teknikoak (KCFS)",
        "kind": "Mota",
        "error": "Errorea",
        "stack": "Pila (berriena lehenengo)",
        "footer": "KCFS \u00b7 PyOSen Kernel Crash Failure System",
        "k_hal": "Makinak (edo makina birtualak) ez du PyOSek behar duen bezala jokatzen.",
        "k_memoria": "Memoria agortu egin da edo egoera ezinezko batean dago.",
        "k_init": "Sistemaren lehen prozesua (init) amaitu egin da.",
        "k_almacenamiento": "Sistemaren edo datuen bolumen bat hondatuta dago edo ezin da "
                            "erabili, eta ez da segurua jarraitzea.",
        "k_interrupcion": "Inork tratatzen ez dakien hardware-eten bat iritsi da.",
        "k_recursos": "Kernela memoriarik edo pilarik gabe geratu da.",
        "k_excepcion": "Arrazoia kernelaren beraren kodeko ustekabeko akats bat da.",
        "k_kernel": "Kernelak ezin du funtzionatzen jarraitu.",
    },
    "gl": {
        "title": "O PyOS detívose",
        "intro": "Produciuse un erro grave no kernel e o PyOS parou para protexer os teus datos.",
        "trial": "Era o arranque de proba dunha actualización: o equipo reiniciarase e volverá "
                 "só á versión anterior.",
        "reboot": "Para reiniciar, preme unha tecla (ou apaga e acende o equipo).",
        "prev": "Se volve pasar e o selector de arranque ofrece \u00ab%s\u00bb, escóllea.",
        "saved": "Gardouse un informe: ao volver arrancar verás un aviso, e os detalles con "
                 "cat /proc/kcfs.",
        "unsaved": "Non se puido gardar o informe no disco.",
        "details": "Detalles técnicos (KCFS)",
        "kind": "Clase",
        "error": "Erro",
        "stack": "Pila (a máis recente primeiro)",
        "footer": "KCFS \u00b7 Kernel Crash Failure System do PyOS",
        "k_hal": "A máquina (ou a máquina virtual) non se comporta como o PyOS necesita.",
        "k_memoria": "A memoria esgotouse ou está nun estado imposible.",
        "k_init": "O primeiro proceso do sistema (init) rematou.",
        "k_almacenamiento": "Un volume do sistema ou de datos está danado ou non se pode usar, "
                            "e non é seguro continuar.",
        "k_interrupcion": "Chegou unha interrupción do hardware que ninguén sabe atender.",
        "k_recursos": "O kernel quedou sen memoria ou sen pila.",
        "k_excepcion": "O motivo é un fallo inesperado no propio código do kernel.",
        "k_kernel": "O kernel non pode seguir funcionando.",
    },
    "de": {
        "title": "PyOS wurde angehalten",
        "intro": "Im Kernel ist ein schwerer Fehler aufgetreten; PyOS hat angehalten, um deine "
                 "Daten zu schützen.",
        "trial": "Das war der Teststart eines Updates: Der Computer startet neu und kehrt von "
                 "selbst zur vorherigen Version zurück.",
        "reboot": "Zum Neustarten eine Taste drücken (oder den Computer aus- und einschalten).",
        "prev": "Wenn es wieder passiert und das Startmenü \u00ab%s\u00bb anbietet, wähle es.",
        "saved": "Ein Bericht wurde gespeichert: Beim nächsten Start erscheint ein Hinweis, die "
                 "Details mit cat /proc/kcfs.",
        "unsaved": "Der Bericht konnte nicht auf der Festplatte gespeichert werden.",
        "details": "Technische Details (KCFS)",
        "kind": "Klasse",
        "error": "Fehler",
        "stack": "Stack (neuester zuerst)",
        "footer": "KCFS \u00b7 Kernel Crash Failure System von PyOS",
        "k_hal": "Die Maschine (oder virtuelle Maschine) verhält sich nicht so, wie PyOS es "
                 "braucht.",
        "k_memoria": "Der Speicher ist erschöpft oder in einem unmöglichen Zustand.",
        "k_init": "Der erste Prozess des Systems (init) wurde beendet.",
        "k_almacenamiento": "Ein System- oder Datenvolume ist beschädigt oder unbrauchbar; "
                            "weiterzumachen ist nicht sicher.",
        "k_interrupcion": "Ein Hardware-Interrupt ist eingetroffen, den niemand behandeln kann.",
        "k_recursos": "Dem Kernel ist der Speicher oder der Stack ausgegangen.",
        "k_excepcion": "Die Ursache ist ein unerwarteter Fehler im Code des Kernels selbst.",
        "k_kernel": "Der Kernel kann nicht weiterlaufen.",
    },
    "fr": {
        "title": "PyOS s'est arrêté",
        "intro": "Une erreur grave s'est produite dans le noyau et PyOS s'est arrêté pour protéger "
                 "tes données.",
        "trial": "C'était le démarrage d'essai d'une mise à jour : l'ordinateur va redémarrer et "
                 "revenir tout seul à la version précédente.",
        "reboot": "Pour redémarrer, appuie sur une touche (ou éteins et rallume l'ordinateur).",
        "prev": "Si cela recommence et que le menu de démarrage propose \u00ab%s\u00bb, "
                "choisis-la.",
        "saved": "Un rapport a été enregistré : au prochain démarrage tu verras un avis, et les "
                 "détails avec cat /proc/kcfs.",
        "unsaved": "Le rapport n'a pas pu être enregistré sur le disque.",
        "details": "Détails techniques (KCFS)",
        "kind": "Classe",
        "error": "Erreur",
        "stack": "Pile (la plus récente d'abord)",
        "footer": "KCFS \u00b7 Kernel Crash Failure System de PyOS",
        "k_hal": "La machine (ou la machine virtuelle) ne se comporte pas comme PyOS en a besoin.",
        "k_memoria": "La mémoire est épuisée ou dans un état impossible.",
        "k_init": "Le premier processus du système (init) s'est terminé.",
        "k_almacenamiento": "Un volume système ou de données est endommagé ou inutilisable, et "
                            "il n'est pas sûr de continuer.",
        "k_interrupcion": "Une interruption matérielle est arrivée que personne ne sait traiter.",
        "k_recursos": "Le noyau n'a plus de mémoire ou de pile.",
        "k_excepcion": "La cause est une défaillance inattendue dans le code même du noyau.",
        "k_kernel": "Le noyau ne peut pas continuer à fonctionner.",
    },
    "it": {
        "title": "PyOS si è fermato",
        "intro": "Si è verificato un errore grave nel kernel e PyOS si è fermato per proteggere i "
                 "tuoi dati.",
        "trial": "Era l'avvio di prova di un aggiornamento: il computer si riavvierà e tornerà da "
                 "solo alla versione precedente.",
        "reboot": "Per riavviare, premi un tasto (o spegni e riaccendi il computer).",
        "prev": "Se succede di nuovo e il menu di avvio offre \u00ab%s\u00bb, sceglila.",
        "saved": "È stato salvato un rapporto: al prossimo avvio vedrai un avviso, e i dettagli "
                 "con cat /proc/kcfs.",
        "unsaved": "Non è stato possibile salvare il rapporto sul disco.",
        "details": "Dettagli tecnici (KCFS)",
        "kind": "Classe",
        "error": "Errore",
        "stack": "Stack (il più recente per primo)",
        "footer": "KCFS \u00b7 Kernel Crash Failure System di PyOS",
        "k_hal": "La macchina (o la macchina virtuale) non si comporta come PyOS ha bisogno.",
        "k_memoria": "La memoria è esaurita o in uno stato impossibile.",
        "k_init": "Il primo processo del sistema (init) è terminato.",
        "k_almacenamiento": "Un volume di sistema o di dati è danneggiato o inutilizzabile, e "
                            "non è sicuro continuare.",
        "k_interrupcion": "È arrivato un interrupt hardware che nessuno sa gestire.",
        "k_recursos": "Il kernel è rimasto senza memoria o senza stack.",
        "k_excepcion": "La causa è un guasto inatteso nel codice stesso del kernel.",
        "k_kernel": "Il kernel non può continuare a funzionare.",
    },
}

# La entrada del selector, igual que boot/bootmsg.py (prev_title)
PREV_TITLE = {"en": "PyOS (previous version)", "es": "PyOS (versión anterior)",
              "pt": "PyOS (versão anterior)", "ca": "PyOS (versió anterior)",
              "eu": "PyOS (aurreko bertsioa)", "gl": "PyOS (versión anterior)",
              "de": "PyOS (vorherige Version)", "fr": "PyOS (version précédente)",
              "it": "PyOS (versione precedente)"}

VARIANT = {
    "pt-BR": {
        "intro": "Ocorreu um erro grave no kernel e o PyOS parou para proteger seus dados.",
        "trial": "Era a inicialização de teste de uma atualização: o computador vai reiniciar e "
                 "voltar sozinho à versão anterior.",
        "reboot": "Para reiniciar, pressione uma tecla (ou desligue e ligue o computador).",
        "prev": "Se acontecer de novo e o menu de inicialização oferecer \u00ab%s\u00bb, "
                "escolha-a.",
        "saved": "Um relatório foi salvo: na próxima inicialização você verá um aviso, e os "
                 "detalhes com cat /proc/kcfs.",
        "unsaved": "Não foi possível salvar o relatório no disco.",
        "k_memoria": "A memória se esgotou ou está em um estado impossível.",
    },
    "ca-valencia": {
        "intro": "Hi ha hagut un error greu al nucli i el PyOS s'ha aturat per a protegir les "
                 "teues dades.",
        "reboot": "Per a reiniciar, prem una tecla (o apaga i encén l'ordinador).",
        "saved": "S'ha guardat un informe: en tornar a arrancar voràs un avís, i els detalls amb "
                 "cat /proc/kcfs.",
        "unsaved": "No s'ha pogut guardar l'informe al disc.",
    },
}


def texts(code):
    """Textos de la pantalla para `code` (lo que falte, en inglés). Nunca lanza."""
    base = BASE.get(code, "en")
    out = dict(MSG["en"])
    out.update(MSG.get(base, {}))
    out.update(VARIANT.get(code, {}))
    out["prev"] = out["prev"] % PREV_TITLE.get(base, PREV_TITLE["en"])
    return out
