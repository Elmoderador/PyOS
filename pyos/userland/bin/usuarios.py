# usuarios — cuentas de PyOS 3.0.
#   usuarios                         lista las cuentas
#   usuarios yo                      tu usuario, tu sesión y tus capacidades
#   usuarios crear NOMBRE [admin]    crea una cuenta (pide la contraseña de un administrador)
#   usuarios quitar NOMBRE           quita una cuenta (su carpeta se conserva)
#   usuarios clave                   cambia tu contraseña
#   usuarios grupos                  lista los grupos y sus miembros
#   usuarios grupo crear|quitar G    crea o quita un grupo (pide administrador)
#   usuarios grupo añadir|sacar G U  mete o saca a la cuenta U del grupo G (pide administrador)
#   Los grupos cuentan desde la siguiente sesión. chgrp G FICHERO pasa un fichero tuyo a G.
#   usuarios cifrado                 estado del cifrado de los datos
#   usuarios cifrar                  cifra los datos ahora (si no lo están; pide administrador)
#   usuarios clave-recuperacion      crea una clave de recuperación nueva (pide administrador)
include("/lib/auth.py")


def ask_hidden(label):
    """Lee una línea sin mostrarla (la consola en modo crudo mientras tanto). 3.0: primero el
    modo crudo y DESPUÉS la petición: al revés, lo que se tecleaba nada más verla llegaba aún
    en modo normal, se veía en pantalla (la contraseña en claro) y no lo leía nadie."""
    ttyctl("raw", "nosig")
    write(1, label)
    got = ""
    try:
        while True:
            data = read(0, 16)
            if not data:
                return None
            for ch in data.decode("utf-8", "replace"):
                if ch in "\r\n":
                    write(1, "\r\n")
                    return got
                if ch == "\x1b" or ch == "\x03":
                    write(1, "\r\n")
                    return None
                if ch in "\x08\x7f":
                    got = got[:-1]
                elif ch >= " " and len(got) < 64:
                    got += ch
    finally:
        ttyctl("raw", False)


def new_password():
    a = ask_hidden(tr("Contraseña nueva: "))
    if a is None:
        return None
    b = ask_hidden(tr("Repítela: "))
    if a != b:
        print(tr("usuarios: las contraseñas no coinciden"))
        return None
    return a


def main(argv):
    args = argv[1:]
    if not args:
        r = auth_ask({"op": "users"})
        if "error" in r:
            print(tr("usuarios: %s") % r["error"])
            return 1
        print("%-24s %6s  %-8s %s" % (tr("NOMBRE"), "UID", tr("ROL"), tr("CARPETA")))
        for u in r["users"]:
            print("%-24s %6d  %-8s %s" % (u["nombre"], u["uid"], u["rol"], u["casa"]))
        return 0
    cmd = args[0]
    if cmd == "yo":
        c = cred_info(0)
        print(tr("uid %d · sesión %d · proceso %d") % (c["uid"], c["sid"], c["pid"]))
        print(tr("grupo propio %d · grupos: %s") % (c.get("gid", c["uid"]),
                                                    ", ".join(str(g) for g in c.get("groups") or []) or "-"))
        print(tr("capacidades: %s") % (", ".join(c["caps"]) or "-"))
        return 0
    if cmd == "crear" and len(args) in (2, 3):
        role = args[2] if len(args) == 3 else "usuario"
        pw = new_password()
        if pw is None:
            return 1
        r = auth_ask({"op": "user_add", "user": args[1], "role": role, "password": pw})
        if "error" in r:
            print(tr("usuarios: %s") % r["error"])
            return 1
        print(tr("cuenta %s creada (uid %d, carpeta %s)") % (args[1], r["uid"], r["casa"]))
        return 0
    if cmd == "quitar" and len(args) == 2:
        r = auth_ask({"op": "user_del", "user": args[1]})
        if "error" in r:
            print(tr("usuarios: %s") % r["error"])
            return 1
        print(tr("cuenta %s quitada") % args[1])
        return 0
    if cmd == "clave" and len(args) == 1:
        old = ask_hidden(tr("Contraseña actual: "))
        if old is None:
            return 1
        new = new_password()
        if new is None:
            return 1
        r = auth_ask({"op": "passwd", "old": old, "new": new})
        if "error" in r:
            print(tr("usuarios: %s") % r["error"])
            return 1
        print(tr("contraseña cambiada"))
        return 0
    if cmd == "grupos" and len(args) == 1:
        r = auth_ask({"op": "groups"})
        if "error" in r:
            print(tr("usuarios: %s") % r["error"])
            return 1
        print("%-24s %6s  %s" % (tr("GRUPO"), "GID", tr("MIEMBROS")))
        for g in r["groups"]:
            print("%-24s %6d  %s" % (g["nombre"], g["gid"], ", ".join(g["miembros"]) or "-"))
        return 0
    if cmd == "grupo" and len(args) >= 3:
        sub, gname = args[1], args[2]
        if sub == "crear" and len(args) == 3:
            r = auth_ask({"op": "group_add", "group": gname})
            ok = tr("grupo %s creado (gid %s)") % (gname, r.get("gid"))
        elif sub == "quitar" and len(args) == 3:
            r = auth_ask({"op": "group_del", "group": gname})
            ok = tr("grupo %s quitado") % gname
        elif sub in ("añadir", "sacar") and len(args) == 4:
            r = auth_ask({"op": "group_member", "group": gname, "user": args[3], "add": sub == "añadir"})
            ok = (tr("%s está en el grupo %s (desde su siguiente sesión)") if sub == "añadir"
                  else tr("%s ya no está en el grupo %s (desde su siguiente sesión)")) % (args[3], gname)
        else:
            r = {"error": tr("orden de grupo desconocida")}
        if "error" in r:
            print(tr("usuarios: %s") % r["error"])
            return 1
        print(ok)
        return 0
    if cmd == "cifrado" and len(args) == 1:
        r = auth_ask({"op": "crypt"})
        st = r.get("state")
        if st == "cifrado":
            print(tr("Los datos de este equipo están cifrados (%d cuentas pueden abrirlos, y la "
                     "clave de recuperación).") % r.get("cuentas", 0))
        elif st == "convirtiendo":
            print(tr("Cifrando los datos: %d%% hecho (sigue solo; se puede apagar).")
                  % (100 * r.get("mark", 0) // max(1, r.get("nblocks", 1))))
        elif r.get("available") and r.get("hw_entropy"):
            print(tr("Los datos de este equipo NO están cifrados. El cifrado es opcional y "
                     "EXPERIMENTAL (no validado); para activarlo: usuarios cifrar"))
        elif r.get("available"):
            print(tr("Los datos de este equipo NO están cifrados, y no se pueden cifrar: no hay una "
                     "fuente de entropía de hardware (RDRAND o EFI_RNG)."))
        else:
            print(tr("Esta máquina no puede cifrar los datos."))
        return 0
    if cmd in ("cifrar", "clave-recuperacion") and len(args) == 1:
        r = auth_ask({"op": "crypt_on" if cmd == "cifrar" else "crypt_key"})
        if "error" in r:
            print(tr("usuarios: %s") % r["error"])
            return 1
        print(tr("hecho: guarda la clave de recuperación que se ha mostrado"))
        return 0
    print(tr("uso: usuarios [yo | crear NOMBRE [admin] | quitar NOMBRE | clave | grupos | "
             "grupo crear|quitar G | grupo añadir|sacar G U | cifrado | cifrar | "
             "clave-recuperacion]"))
    return 2
