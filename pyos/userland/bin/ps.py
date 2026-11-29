# /bin/ps        ps [-l]     (-l: además grupo de procesos, sesión y prioridad nice)
def field(text, key):
    for line in text.splitlines():
        if line.startswith(key + ":"):
            return line.split(":", 1)[1].strip()
    return "?"


def main(argv):
    long = len(argv) > 1 and argv[1] == "-l"
    if len(argv) > 1 and not long:
        print(tr("uso: ps [-l]"))
        return 2
    head = "{:>4} {:>4} {:<8} {:>6} {:>8} {:<6} ".format("PID", "PPID", "STATE", "TICKS", "RSS", "WCHAN")
    if long:
        head += "{:>4} {:>4} {:>2} ".format("PGID", "SID", "NI")
    print(head + "CMD")
    for name, typ in listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            st = read_file("/proc/" + name + "/status").decode()
            cmd = read_file("/proc/" + name + "/cmdline").decode().strip()
        except OSError:
            continue
        row = "{:>4} {:>4} {:<8} {:>6} {:>8} {:<6} ".format(
            name, field(st, "PPid"), field(st, "State"), field(st, "CpuTicks"),
            field(st, "VmRSS"), field(st, "WChan"))
        if long:
            row += "{:>4} {:>4} {:>2} ".format(field(st, "Pgid"), field(st, "Sid"), field(st, "Nice"))
        print(row + cmd)
