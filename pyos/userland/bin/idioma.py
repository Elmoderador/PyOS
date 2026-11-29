# idioma — idioma de PyOS.   idioma | idioma <código> | idioma lista
# Guarda sys.idioma en la configuración (confd). Los programas lo leen al arrancar: los que
# abras a partir de ahora ya salen en el idioma nuevo; los servicios, al reiniciar.
include("/lib/conf.py")


def show_list():
    cur = i18n_lang()
    for code in I18N_ORDER:
        mark = "*" if code == cur else " "
        print("%s %-12s %s" % (mark, code, I18N_LANGS[code][0]))


def main(argv):
    if len(argv) == 1:
        cur = i18n_lang()
        print(tr("Idioma: %s (%s)") % (I18N_LANGS[cur][0], cur))
        print(tr("Para cambiarlo: idioma <código>. Lista: idioma lista"))
        return 0
    if len(argv) == 2 and argv[1] in ("lista", "list"):
        show_list()
        return 0
    if len(argv) == 2:
        code = argv[1]
        found = None
        for c in I18N_ORDER:                    # sin distinguir mayúsculas: en-gb, EN-GB
            if c.lower() == code.lower():
                found = c
        if found is None:
            print(tr("idioma: no conozco '%s'. Estos son los disponibles:") % code)
            show_list()
            return 1
        try:
            conf_set("sys.idioma", found)
        except (ValueError, OSError) as e:
            print(tr("idioma: no se pudo guardar: %s") % e)
            return 1
        i18n_init(lang=found)                   # el aviso ya sale en el idioma nuevo
        print(tr("Idioma: %s (%s)") % (I18N_LANGS[found][0], found))
        print(tr("Los programas que abras a partir de ahora ya usan este idioma. "
                 "Reinicia para cambiarlo en todo el sistema."))
        return 0
    print(tr("uso: idioma | idioma <código> | idioma lista"))
    return 2
