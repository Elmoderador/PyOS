"""5.0.0 (U4): primera cuenta e inicio de sesión.
- La primera cuenta deja elegir el idioma del sistema (F4); el resto de la pantalla ya sale en él
  y la BIOS lo usa desde el siguiente arranque.
- F3 muestra u oculta las contraseñas del formulario mientras se escriben (nunca empiezan
  visibles; vale para todos los campos ocultos del mismo formulario).
- El login propone el último usuario que entró: Intro solo lo acepta; si se escribe otro, manda
  lo escrito. El invitado no se recuerda."""
from pyos.hal.emulated import Expect
from tests.test_v3_sesiones import boot, first_account, image, login

F3, F4 = "\x1bOR", "\x1bOS"


def test_la_primera_cuenta_deja_elegir_el_idioma():
    img = image()
    # F4 en la primera cuenta -> lista de idiomas -> 12 = Deutsch
    # disco nuevo (5.0.0): en inglés hasta que se elija otro idioma
    steps = [Expect("F4 · Language: English (US)", ""),
             Expect("Name (lower", F4), Expect("Enter: 3):", "12\r"),
             Expect("Name (Kleinbuchstaben", "ana\r"), Expect("Passwort (mindestens", "claveuno1234\r"),
             Expect("Passwort wiederholen", "claveuno1234\r"),
             "cat /etc/pyos.conf", "exit"]
    steps += [Expect("Eingabe: ana", ""), Expect("Benutzer: ", "\r"), Expect("Passwort", "claveuno1234\r"),
              "halt"]
    rc, out = boot(img, steps, prompt=b"ana@pyos:/home/ana# ")
    assert "Deutsch" in out and "PyOS · Erstes Konto" in out
    assert "idioma = de" in out
    assert "F4 · Sprache / Language: Deutsch" in out          # la barra ya sale en el idioma nuevo
    assert out.count("ana@pyos:/home/ana# ") >= 2                  # Intro aceptó el último usuario
    from pyos.boot import stage1
    from pyos.tools import mkimage
    assert stage1.EspDir(mkimage.esp_dir(img)).read("state/lang") == b"de\n"   # la BIOS lo sigue


def test_f3_muestra_la_contrasena_y_esc_en_la_lista_no_cambia_nada():
    img = image()
    steps = [Expect("Name (lower", F4), Expect("Enter: 3):", "1\r"),        # 1 = castellano
             Expect("Nombre (min", F4), Expect("Intro: 1):", "\x1b"),       # Esc: no cambia nada
             Expect("Nombre (min", "ana\r"),
             Expect("Contrase", "clave" + F3 + "uno1234\r"),
             Expect("Repite", "claveuno1234\r"), "exit",
             Expect("Usuario: ", "luis\r"), Expect("Contrase", "nada\r"),   # otro nombre: manda lo escrito
             Expect("Usuario: ", "\r"), Expect("Contrase", "claveuno1234\r"), "halt"]
    rc, out = boot(img, steps, prompt=b"ana@pyos:/home/ana# ")
    assert "F3: ver u ocultar la contraseña" in out
    assert "claveuno1234" in out.split("Repite", 1)[0]          # tras F3 se ve lo escrito
    assert "Contraseña (mínimo 12 caracteres): clave" in out     # ...redibujado al pulsarla
    assert "usuario o contraseña incorrectos" in out              # luis no existe
    assert "English (US)" in out and "Español (España)" in out


def test_disco_nuevo_en_ingles_y_actualizado_sigue_en_castellano():
    """Sin sys.idioma: inglés en un disco nuevo; un sistema con cuentas de antes (que salía en
    castellano sin haberlo elegido) se queda en castellano."""
    img = image()
    rc, out = boot(img, [Expect("Name (lower", "ana\r"), Expect("Password (at least", "claveuno1234\r"),
                         Expect("Repeat", "claveuno1234\r"), "cat /etc/pyos.conf", "halt"],
                   prompt=b"ana@pyos:/home/ana# ")
    assert "PyOS · First account" in out
    assert "idioma = en-US" in out.split("cat /etc/pyos.conf", 1)[1]   # queda escrito
    rc, out = boot(img, [Expect("User: ", "ana\r"), Expect("Password", "claveuno1234\r"), "halt"],
                   prompt=b"ana@pyos:/home/ana# ")
    assert "keeping es-ES" not in out                                   # sigue en inglés
    from tests.sysfuzz import add_files
    add_files(img, {"/etc/pyos.conf": b"# sin idioma, como una 4.0.0\n"})
    rc, out = boot(img, [Expect("Usuario: ", "ana\r"), Expect("Contrase", "claveuno1234\r"),
                         "cat /etc/pyos.conf", "halt"], prompt=b"ana@pyos:/home/ana# ")
    assert "keeping es-ES" in out and "idioma = es-ES" in out
