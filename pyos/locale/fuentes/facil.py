"""Lectura fácil (acc.lectura_facil = si): textos más cortos y sencillos para los mensajes que
más importan (aviso de actualización, errores y preguntas). Una frase, una idea; sin
tecnicismos; lo importante primero. Lo que no está aquí sale con la traducción normal.

python3 pyos/locale/fuentes/facil.py  ->  pyos/locale/<idioma>/facil.json
Las variantes (en-GB, pt-BR, es-419, ca-*) heredan el de su idioma base."""
import json
from pathlib import Path

LOCALE = Path(__file__).resolve().parent.parent
LANGS = ("es-ES", "en", "de", "fr", "it", "pt", "ca", "eu", "gl")

F = {
    # ---------------------------------------------------------------- actualización
    "Hay una versión nueva de PyOS": (
        "Hay un PyOS nuevo",
        "There is a new PyOS",
        "Es gibt ein neues PyOS",
        "Il y a un nouveau PyOS",
        "C'è un nuovo PyOS",
        "Há um PyOS novo",
        "Hi ha un PyOS nou",
        "PyOS berri bat dago",
        "Hai un PyOS novo"),
    "Hay una versión nueva de PyOS: %s": (
        "Hay un PyOS nuevo: %s",
        "There is a new PyOS: %s",
        "Es gibt ein neues PyOS: %s",
        "Il y a un nouveau PyOS : %s",
        "C'è un nuovo PyOS: %s",
        "Há um PyOS novo: %s",
        "Hi ha un PyOS nou: %s",
        "PyOS berri bat dago: %s",
        "Hai un PyOS novo: %s"),
    "Trae arreglos de fallos.": (
        "Arregla fallos.",
        "It fixes problems.",
        "Es behebt Fehler.",
        "Il corrige des problèmes.",
        "Corregge dei problemi.",
        "Corrige problemas.",
        "Arregla errors.",
        "Akatsak konpontzen ditu.",
        "Arranxa fallos."),
    "Trae arreglos de seguridad: conviene instalarla pronto.": (
        "Hace tu ordenador más seguro. Instálalo pronto.",
        "It makes your computer safer. Install it soon.",
        "Es macht deinen Computer sicherer. Installiere es bald.",
        "Il rend ton ordinateur plus sûr. Installe-le bientôt.",
        "Rende il computer più sicuro. Installalo presto.",
        "Torna o teu computador mais seguro. Instala-o em breve.",
        "Fa més segur l'ordinador. Instal·la'l aviat.",
        "Ordenagailua seguruago egiten du. Instalatu laster.",
        "Fai o ordenador máis seguro. Instálao pronto."),
    "Trae funciones nuevas o cambios en cómo funciona.": (
        "Trae cosas nuevas.",
        "It has new things.",
        "Es bringt neue Dinge.",
        "Il apporte des nouveautés.",
        "Porta cose nuove.",
        "Traz coisas novas.",
        "Porta coses noves.",
        "Gauza berriak dakartza.",
        "Trae cousas novas."),
    "Es un cambio grande: tú decides cuándo instalarla.": (
        "Es un cambio grande. Tú eliges cuándo.",
        "It is a big change. You choose when.",
        "Es ist eine große Änderung. Du entscheidest, wann.",
        "C'est un grand changement. Tu choisis quand.",
        "È un cambiamento grande. Scegli tu quando.",
        "É uma mudança grande. Tu escolhes quando.",
        "És un canvi gran. Tu tries quan.",
        "Aldaketa handia da. Zuk aukeratzen duzu noiz.",
        "É un cambio grande. Ti escolles cando."),
    "Tu versión de ahora se guarda. Si la nueva no arranca bien, PyOS vuelve sola a la de ahora.": (
        "No pierdes nada. Si algo va mal, PyOS vuelve solo a como estaba.",
        "You lose nothing. If something goes wrong, PyOS goes back on its own.",
        "Du verlierst nichts. Wenn etwas schiefgeht, geht PyOS von selbst zurück.",
        "Tu ne perds rien. Si quelque chose ne va pas, PyOS revient tout seul en arrière.",
        "Non perdi niente. Se qualcosa va male, PyOS torna indietro da solo.",
        "Não perdes nada. Se algo correr mal, o PyOS volta atrás sozinho.",
        "No perds res. Si alguna cosa va malament, PyOS torna sol enrere.",
        "Ez duzu ezer galtzen. Zerbait gaizki badoa, PyOS bera itzuliko da atzera.",
        "Non perdes nada. Se algo vai mal, PyOS volve só atrás."),
    "Puedes seguir usando el ordenador mientras tanto.": (
        "Mientras, puedes seguir usando el ordenador.",
        "You can keep using the computer.",
        "Du kannst den Computer weiter benutzen.",
        "Tu peux continuer à utiliser l'ordinateur.",
        "Puoi continuare a usare il computer.",
        "Podes continuar a usar o computador.",
        "Pots continuar fent servir l'ordinador.",
        "Ordenagailua erabiltzen jarraitu dezakezu.",
        "Podes seguir usando o ordenador."),
    "Se empieza a usar cuando reinicias el ordenador.": (
        "Funciona cuando reinicias el ordenador.",
        "It works after you restart the computer.",
        "Es funktioniert nach einem Neustart.",
        "Il marche quand tu redémarres l'ordinateur.",
        "Funziona quando riavvii il computer.",
        "Funciona quando reinicias o computador.",
        "Funciona quan reinicies l'ordinador.",
        "Ordenagailua berrabiaraztean dabil.",
        "Funciona cando reinicias o ordenador."),
    "Guarda tu trabajo antes de reiniciar.": (
        "Antes, guarda lo que estás haciendo.",
        "First, save your work.",
        "Speichere vorher deine Arbeit.",
        "Avant, enregistre ton travail.",
        "Prima, salva il tuo lavoro.",
        "Antes, guarda o teu trabalho.",
        "Abans, desa la feina.",
        "Lehenik, gorde zure lana.",
        "Antes, garda o teu traballo."),
    "La versión %s está lista.": (
        "PyOS %s está listo.",
        "PyOS %s is ready.",
        "PyOS %s ist bereit.",
        "PyOS %s est prêt.",
        "PyOS %s è pronto.",
        "O PyOS %s está pronto.",
        "PyOS %s és a punt.",
        "PyOS %s prest dago.",
        "PyOS %s está listo."),
    "No se ha podido instalar la versión %s.": (
        "PyOS %s no se ha instalado.",
        "PyOS %s was not installed.",
        "PyOS %s wurde nicht installiert.",
        "PyOS %s n'a pas été installé.",
        "PyOS %s non è stato installato.",
        "O PyOS %s não foi instalado.",
        "PyOS %s no s'ha instal·lat.",
        "PyOS %s ez da instalatu.",
        "PyOS %s non se instalou."),
    "Tu sistema sigue igual que antes: no se ha cambiado nada.": (
        "Tranquilo: todo sigue igual que antes.",
        "Don't worry: everything is the same as before.",
        "Keine Sorge: alles ist wie vorher.",
        "Pas d'inquiétude : tout est comme avant.",
        "Tranquillo: è tutto come prima.",
        "Fica tranquilo: está tudo como antes.",
        "Tranquil: tot és igual que abans.",
        "Lasai: dena lehen bezala dago.",
        "Tranquilo: todo segue igual ca antes."),
    "La actualización no se confirmó: se volvió a la versión anterior": (
        "El PyOS nuevo no iba bien. Has vuelto al de antes.",
        "The new PyOS did not work well. You are back to the old one.",
        "Das neue PyOS lief nicht gut. Du hast wieder das alte.",
        "Le nouveau PyOS ne marchait pas bien. Tu as retrouvé l'ancien.",
        "Il nuovo PyOS non andava bene. Sei tornato a quello di prima.",
        "O PyOS novo não funcionava bem. Voltaste ao anterior.",
        "El PyOS nou no anava bé. Has tornat a l'anterior.",
        "PyOS berria ez zebilen ondo. Aurrekora itzuli zara.",
        "O PyOS novo non ía ben. Volviches ao de antes."),
    # ---------------------------------------------------------------- errores y preguntas
    "\n\nLa ventana se ha cerrado. El resto del escritorio sigue funcionando.": (
        "\n\nEsta ventana se ha cerrado. Lo demás sigue bien.",
        "\n\nThis window has closed. Everything else is fine.",
        "\n\nDieses Fenster wurde geschlossen. Alles andere ist in Ordnung.",
        "\n\nCette fenêtre s'est fermée. Le reste va bien.",
        "\n\nQuesta finestra si è chiusa. Il resto va bene.",
        "\n\nEsta janela fechou-se. O resto está bem.",
        "\n\nAquesta finestra s'ha tancat. La resta va bé.",
        "\n\nLeiho hau itxi egin da. Gainerakoa ondo dago.",
        "\n\nEsta xanela pechouse. O resto vai ben."),
    "Error en una aplicación": (
        "Un programa ha fallado",
        "A program failed",
        "Ein Programm ist abgestürzt",
        "Un programme a planté",
        "Un programma si è bloccato",
        "Um programa falhou",
        "Un programa ha fallat",
        "Programa batek huts egin du",
        "Un programa fallou"),
    "El servicio %s ha fallado": (
        "%s no funciona",
        "%s is not working",
        "%s funktioniert nicht",
        "%s ne marche pas",
        "%s non funziona",
        "%s não funciona",
        "%s no funciona",
        "%s ez dabil",
        "%s non funciona"),
    "El dibujo tiene cambios sin guardar. ¿Cerrar igualmente?": (
        "No has guardado el dibujo. ¿Cerrar y perderlo?",
        "You have not saved the drawing. Close and lose it?",
        "Die Zeichnung ist nicht gespeichert. Schließen und verlieren?",
        "Le dessin n'est pas enregistré. Fermer et le perdre ?",
        "Il disegno non è salvato. Chiudere e perderlo?",
        "Não guardaste o desenho. Fechar e perdê-lo?",
        "No has desat el dibuix. Vols tancar i perdre'l?",
        "Ez duzu marrazkia gorde. Itxi eta galdu?",
        "Non gardaches o debuxo. Pechar e perdelo?"),
    "¿Guardar los cambios de %s?": (
        "¿Guardar %s?",
        "Save %s?",
        "%s speichern?",
        "Enregistrer %s ?",
        "Salvare %s?",
        "Guardar %s?",
        "Vols desar %s?",
        "%s gorde?",
        "Gardar %s?"),
    "No se puede pegar una carpeta dentro de sí misma.": (
        "Una carpeta no puede ir dentro de ella misma.",
        "A folder cannot go inside itself.",
        "Ein Ordner kann nicht in sich selbst.",
        "Un dossier ne peut pas aller dans lui-même.",
        "Una cartella non può stare dentro se stessa.",
        "Uma pasta não pode ir para dentro dela própria.",
        "Una carpeta no pot anar dins d'ella mateixa.",
        "Karpeta bat ezin da bere barruan egon.",
        "Un cartafol non pode ir dentro de si mesmo."),
    "Las ventanas que abras a partir de ahora ya salen en el idioma elegido. Para cambiar también lo que ya está abierto, vuelve a abrir LOOK (las ventanas que lo permiten se recuperan).": (
        "Las ventanas nuevas ya salen en este idioma. Para cambiar las que ya están abiertas, pulsa «Volver a abrir LOOK».",
        "New windows already use this language. To change the open ones too, press \"Volver a abrir LOOK\".",
        None, None, None, None, None, None, None),
    "LOOK se cierra y se vuelve a abrir en unos segundos.": (
        "LOOK se cierra y se abre otra vez. Espera un poco.",
        "LOOK closes and opens again. Wait a moment.",
        "LOOK schließt sich und öffnet sich wieder. Warte kurz.",
        "LOOK se ferme et se rouvre. Attends un peu.",
        "LOOK si chiude e si riapre. Aspetta un po'.",
        "O LOOK fecha e volta a abrir. Espera um pouco.",
        "LOOK es tanca i es torna a obrir. Espera una mica.",
        "LOOK itxi eta berriro irekitzen da. Itxaron pixka bat.",
        "LOOK péchase e ábrese outra vez. Agarda un pouco."),
    "pantalla demasiado pequeña: %dx%d (hace falta %dx%d)": (
        "La pantalla es pequeña: %dx%d. Hace falta %dx%d.",
        "The screen is too small: %dx%d. It needs %dx%d.",
        "Der Bildschirm ist zu klein: %dx%d. Nötig ist %dx%d.",
        "L'écran est trop petit : %dx%d. Il faut %dx%d.",
        "Lo schermo è piccolo: %dx%d. Serve %dx%d.",
        "O ecrã é pequeno: %dx%d. É preciso %dx%d.",
        "La pantalla és petita: %dx%d. Cal %dx%d.",
        "Pantaila txikia da: %dx%d. %dx%d behar da.",
        "A pantalla é pequena: %dx%d. Fai falta %dx%d."),
}
# El botón «Volver a abrir LOOK» se nombra con su texto en cada idioma.
_REOPEN = "Las ventanas que abras a partir de ahora ya salen en el idioma elegido. Para cambiar también lo que ya está abierto, vuelve a abrir LOOK (las ventanas que lo permiten se recuperan)."
_REOPEN_TXT = {
    "en": "New windows already use this language. To change the open ones too, press \"%s\".",
    "de": "Neue Fenster sind schon in dieser Sprache. Für die offenen drücke \"%s\".",
    "fr": "Les nouvelles fenêtres sont déjà dans cette langue. Pour les autres, appuie sur « %s ».",
    "it": "Le finestre nuove sono già in questa lingua. Per le altre premi «%s».",
    "pt": "As janelas novas já estão neste idioma. Para as outras, carrega em «%s».",
    "ca": "Les finestres noves ja surten en aquest idioma. Per a les altres, prem «%s».",
    "eu": "Leiho berriak hizkuntza honetan daude jada. Besteentzat, sakatu «%s».",
    "gl": "As xanelas novas xa saen neste idioma. Para as outras, preme «%s».",
}


def main():
    for i, code in enumerate(LANGS):
        out = {}
        look = {}
        if code != "es-ES":
            look = json.loads((LOCALE / code / "look.json").read_text("utf-8"))
        for k, vals in F.items():
            v = vals[i]
            if k == _REOPEN and code in _REOPEN_TXT:
                v = _REOPEN_TXT[code] % look.get("Volver a abrir LOOK", "Volver a abrir LOOK")
            if v is not None:
                out[k] = v
        d = LOCALE / code
        d.mkdir(parents=True, exist_ok=True)
        (d / "facil.json").write_text(json.dumps({k: out[k] for k in sorted(out)}, ensure_ascii=False,
                                                 indent=1) + "\n", "utf-8")
        print("%s/facil: %d textos" % (code, len(out)))


if __name__ == "__main__":
    main()
