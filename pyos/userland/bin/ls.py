# /bin/ls
def mode_text(perm, typ):
    out = "d" if typ == "dir" else "-"
    for shift in (6, 3, 0):
        bits = (perm >> shift) & 7
        out += ("r" if bits & 4 else "-") + ("w" if bits & 2 else "-") + ("x" if bits & 1 else "-")
    if perm & 0o1000:
        out = out[:-1] + ("t" if perm & 1 else "T")
    return out


def owner_text(s):
    """3.0: permisos y dueño al final de la línea (los guiones de la 2.x leen las tres primeras
    columnas)."""
    if s.get("perm") is None:
        return ""
    return "   {} uid {} gid {}{}".format(mode_text(s["perm"], s["type"]), s.get("uid", 0),
                                       s.get("gid", s.get("uid", 0)),
                                       " (heredado)" if s.get("legacy") else "")


def main(argv):
    longfmt = "-l" in argv
    paths = [a for a in argv[1:] if not a.startswith("-")] or ["."]
    rc = 0
    for path in paths:
        try:
            st = stat(path)
            entries = listdir(path) if st["type"] == "dir" else [(path, st["type"])]
        except OSError as e:
            eprint("ls: " + path + ": " + e.args[1])
            rc = 1
            continue
        if len(paths) > 1:
            print(path + ":")
        for name, typ in entries:
            shown = name + ("/" if typ == "dir" else "")
            if longfmt:
                full = name if st["type"] != "dir" else (path.rstrip("/") + "/" + name)
                try:
                    s = stat(full)
                    print("{:<4} {:>8} {}{}".format(typ, s["size"], shown, owner_text(s)))
                except OSError:
                    print("{:<4} {:>8} {}".format(typ, "?", shown))
            else:
                print(shown)
    return rc
