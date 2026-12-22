"""Textos de la BIOS de PyOS (selector de arranque) en el idioma del sistema (5.0.0).

Antes del kernel no hay catálogos de idioma: esta tabla pequeña va dentro del bootloader (la
actualiza UC). El kernel guarda en la ESP el idioma del sistema (`state/lang`) en cada arranque;
sin ese fichero (primer arranque, o una máquina sin ESP) la BIOS sale en inglés.

Solo lo que lee la persona. Los mensajes técnicos (POST, bootloader, registro del kernel) van
siempre en inglés y no están aquí (decisión del propietario del 19 dic 2026).
"""

DEFAULT = "en-US"
# idioma del sistema -> tabla (las variantes usan la de su idioma base)
BASE = {"es-ES": "es", "es-419": "es", "en-US": "en", "en-GB": "en", "pt-PT": "pt", "pt-BR": "pt",
        "ca": "ca", "ca-AD": "ca", "ca-valencia": "ca", "eu": "eu", "gl": "gl", "de": "de",
        "fr": "fr", "it": "it"}
NAMES = {"es-ES": "Español (España)", "es-419": "Español (Latinoamérica)", "en-US": "English (US)",
         "en-GB": "English (UK)", "pt-PT": "Português (Portugal)", "pt-BR": "Português (Brasil)",
         "ca": "Català", "ca-AD": "Català (Andorra)", "ca-valencia": "Valencià", "eu": "Euskara",
         "gl": "Galego", "de": "Deutsch", "fr": "Français", "it": "Italiano"}

MSG = {
    "en": {
        "choose": "Choose how to start PyOS (arrow keys and Enter, or the number):",
        "look_note": "graphical desktop",
        "term_note": "administration terminal",
        "prev_title": "PyOS (previous version)",
        "prev_note": "goes back to the other boot set",
        "rec_title": "PyOS (recovery)",
        "rec_note": "reset an administrator's password",
        "linux_note": "%s on %s",
        "no_linux": "(no installed Linux distribution was found)",
        "failed": "Could not start %s (status %s).",
        "waiting": "Waiting for your choice: nothing starts on its own.",
        "lang": "Language: %s (change it in PyOS Settings)",
    },
    "es": {
        "choose": "Elige cómo arrancar PyOS (flechas e Intro, o el número):",
        "look_note": "escritorio gráfico",
        "term_note": "terminal de administración",
        "prev_title": "PyOS (versión anterior)",
        "prev_note": "vuelve al otro conjunto de arranque",
        "rec_title": "PyOS (recuperación)",
        "rec_note": "restablecer la contraseña de un administrador",
        "linux_note": "%s en %s",
        "no_linux": "(no se ha encontrado ninguna distribución Linux instalada)",
        "failed": "No se pudo arrancar %s (estado %s).",
        "waiting": "Esperando tu elección: no se arrancará nada automáticamente.",
        "lang": "Idioma: %s (se cambia en Ajustes de PyOS)",
    },
    "pt": {
        "choose": "Escolhe como arrancar o PyOS (setas e Enter, ou o número):",
        "look_note": "ambiente gráfico",
        "term_note": "terminal de administração",
        "prev_title": "PyOS (versão anterior)",
        "prev_note": "volta ao outro conjunto de arranque",
        "rec_title": "PyOS (recuperação)",
        "rec_note": "repor a palavra-passe de um administrador",
        "linux_note": "%s em %s",
        "no_linux": "(não foi encontrada nenhuma distribuição Linux instalada)",
        "failed": "Não foi possível arrancar %s (estado %s).",
        "waiting": "À espera da tua escolha: nada arranca sozinho.",
        "lang": "Idioma: %s (muda-se nas Definições do PyOS)",
    },
    "ca": {
        "choose": "Tria com engegar PyOS (fletxes i Retorn, o el número):",
        "look_note": "escriptori gràfic",
        "term_note": "terminal d'administració",
        "prev_title": "PyOS (versió anterior)",
        "prev_note": "torna a l'altre conjunt d'arrencada",
        "rec_title": "PyOS (recuperació)",
        "rec_note": "restableix la contrasenya d'un administrador",
        "linux_note": "%s a %s",
        "no_linux": "(no s'ha trobat cap distribució Linux instal·lada)",
        "failed": "No s'ha pogut engegar %s (estat %s).",
        "waiting": "Esperant la teva tria: no s'engegarà res automàticament.",
        "lang": "Idioma: %s (es canvia a la Configuració de PyOS)",
    },
    "eu": {
        "choose": "Aukeratu nola abiarazi PyOS (geziak eta Sartu, edo zenbakia):",
        "look_note": "mahaigain grafikoa",
        "term_note": "administrazio-terminala",
        "prev_title": "PyOS (aurreko bertsioa)",
        "prev_note": "beste abio-multzora itzultzen da",
        "rec_title": "PyOS (berreskuratzea)",
        "rec_note": "administratzaile baten pasahitza berrezarri",
        "linux_note": "%s, %s-n",
        "no_linux": "(ez da instalatutako Linux banaketarik aurkitu)",
        "failed": "Ezin izan da %s abiarazi (egoera %s).",
        "waiting": "Zure aukeraren zain: ez da ezer berez abiaraziko.",
        "lang": "Hizkuntza: %s (PyOSen Ezarpenetan aldatzen da)",
    },
    "gl": {
        "choose": "Escolle como arrincar PyOS (frechas e Intro, ou o número):",
        "look_note": "escritorio gráfico",
        "term_note": "terminal de administración",
        "prev_title": "PyOS (versión anterior)",
        "prev_note": "volve ao outro conxunto de arranque",
        "rec_title": "PyOS (recuperación)",
        "rec_note": "restablecer o contrasinal dun administrador",
        "linux_note": "%s en %s",
        "no_linux": "(non se atopou ningunha distribución Linux instalada)",
        "failed": "Non se puido arrincar %s (estado %s).",
        "waiting": "Agardando a túa escolla: non se arrincará nada automaticamente.",
        "lang": "Idioma: %s (cámbiase nos Axustes de PyOS)",
    },
    "de": {
        "choose": "Wähle, wie PyOS startet (Pfeiltasten und Enter, oder die Nummer):",
        "look_note": "grafischer Desktop",
        "term_note": "Verwaltungsterminal",
        "prev_title": "PyOS (vorherige Version)",
        "prev_note": "kehrt zum anderen Startsatz zurück",
        "rec_title": "PyOS (Wiederherstellung)",
        "rec_note": "Passwort eines Administrators zurücksetzen",
        "linux_note": "%s auf %s",
        "no_linux": "(keine installierte Linux-Distribution gefunden)",
        "failed": "%s konnte nicht gestartet werden (Status %s).",
        "waiting": "Warte auf deine Wahl: Nichts startet von selbst.",
        "lang": "Sprache: %s (änderbar in den PyOS-Einstellungen)",
    },
    "fr": {
        "choose": "Choisis comment démarrer PyOS (flèches et Entrée, ou le numéro) :",
        "look_note": "bureau graphique",
        "term_note": "terminal d'administration",
        "prev_title": "PyOS (version précédente)",
        "prev_note": "revient à l'autre jeu de démarrage",
        "rec_title": "PyOS (récupération)",
        "rec_note": "nouveau mot de passe d'un administrateur",
        "linux_note": "%s sur %s",
        "no_linux": "(aucune distribution Linux installée n'a été trouvée)",
        "failed": "Impossible de démarrer %s (état %s).",
        "waiting": "En attente de ton choix : rien ne démarre tout seul.",
        "lang": "Langue : %s (se change dans les Réglages de PyOS)",
    },
    "it": {
        "choose": "Scegli come avviare PyOS (frecce e Invio, o il numero):",
        "look_note": "desktop grafico",
        "term_note": "terminale di amministrazione",
        "prev_title": "PyOS (versione precedente)",
        "prev_note": "torna all'altro set di avvio",
        "rec_title": "PyOS (ripristino)",
        "rec_note": "reimposta la password di un amministratore",
        "linux_note": "%s su %s",
        "no_linux": "(non è stata trovata nessuna distribuzione Linux installata)",
        "failed": "Impossibile avviare %s (stato %s).",
        "waiting": "In attesa della tua scelta: non si avvia niente da solo.",
        "lang": "Lingua: %s (si cambia nelle Impostazioni di PyOS)",
    },
}

# variantes con palabras propias (sobre la tabla de su idioma base)
VARIANT = {
    "pt-BR": {
        "choose": "Escolha como iniciar o PyOS (setas e Enter, ou o número):",
        "prev_note": "volta ao outro conjunto de inicialização",
        "rec_note": "redefinir a senha de um administrador",
        "failed": "Não foi possível iniciar %s (estado %s).",
        "waiting": "Aguardando sua escolha: nada inicia sozinho.",
        "lang": "Idioma: %s (mude nas Configurações do PyOS)",
    },
    "ca-valencia": {
        "waiting": "Esperant la teua tria: no s'engegarà res automàticament.",
    },
}


def lang_of(esp):
    """Idioma guardado en la ESP por el kernel (state/lang); si no hay o no vale, inglés."""
    data = None
    if esp is not None:
        try:
            data = esp.read("state/lang")
        except Exception:
            data = None
    try:
        code = data.decode("ascii").strip() if data else ""
    except UnicodeDecodeError:
        code = ""
    return code if code in BASE else DEFAULT


def texts(code):
    """Los textos de `code`; lo que falte, en inglés."""
    out = dict(MSG["en"])
    out.update(MSG.get(BASE.get(code, "en"), {}))
    out.update(VARIANT.get(code, {}))
    return out
