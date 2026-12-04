# /lib/sysmon.py — datos del Monitor (G2): todo sale de /proc, statfs y svcd.
# include("/lib/sysmon.py")
SYS_STATFS = 26


def _fields(text):
    out = {}
    for l in text.splitlines():
        k, sep, v = l.partition(":")
        if sep:
            out[k.strip()] = v.strip()
    return out


def _kb(v):
    try:
        return int(v.split()[0])
    except (ValueError, IndexError, AttributeError):
        return 0


def processes():
    out = []
    for name, t in listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            st = _fields(read_file("/proc/" + name + "/status").decode())
        except OSError:
            continue
        out.append({"pid": int(name), "ppid": int(st.get("PPid", "0") or 0), "name": st.get("Name", "?"),
                    "state": st.get("State", "?"), "ticks": int(st.get("CpuTicks", "0") or 0),
                    "heap_kb": _kb(st.get("VmHeap")), "rss_kb": _kb(st.get("VmRSS")),
                    "nice": int(st.get("Nice", "0") or 0)})
    out.sort(key=lambda p: p["pid"])
    return out


def meminfo():
    return dict((k, _kb(v)) for k, v in _fields(read_file("/proc/meminfo").decode()).items())


def volumes():
    out = []
    for path in ("/", "/bin"):
        try:
            st = _check(syscall(SYS_STATFS, path))
        except OSError:
            continue
        out.append({"path": path, "volume": st.get("volume", "?"), "blocks": st["blocks"],
                    "free": st["free_blocks"], "bsize": st["block_size"],
                    "readonly": st.get("readonly", False)})
    return out


def services():
    try:
        fd = chan_connect("svc")
    except OSError:
        return None
    try:
        chan_send(fd, {"op": "status"})
        rep = chan_recv(fd)
    except (OSError, EOFError):
        return None
    finally:
        close(fd)
    return rep.get("services", [])


def snapshot(prev=None):
    """Instantánea; con `prev` (la anterior) calcula el % de CPU de cada proceso."""
    snap = {"t": uptime_ms(), "procs": processes(), "mem": meminfo(), "vols": volumes(),
            "svcs": services()}
    if prev is not None:
        dt = max(1, snap["t"] - prev["t"])
        old = dict((p["pid"], p["ticks"]) for p in prev["procs"])
        hz_ms = 10.0                     # 100 Hz
        for p in snap["procs"]:
            d = p["ticks"] - old.get(p["pid"], p["ticks"])
            p["cpu"] = min(100, int(d * hz_ms * 100 / dt))
    return snap


def render(snap, width=78):
    """Texto del monitor (lo usa `monitor` y la prueba de coherencia con /proc)."""
    m = snap["mem"]
    lines = [tr("Memoria: total %d kB, libre %d kB, en uso %d kB, caché %d kB") % (
        m.get("MemTotal", 0), m.get("MemFree", 0), m.get("MemUsed", 0), m.get("BufferCache", 0))]
    for v in snap["vols"]:
        used = v["blocks"] - v["free"]
        lines.append(tr("Volumen %-6s %-4s %d/%d bloques usados (%d libres)%s") % (
            v["volume"], v["path"], used, v["blocks"], v["free"], tr(" solo lectura") if v["readonly"] else ""))
    if snap["svcs"] is not None:
        lines.append(tr("Servicios: ") + ", ".join("%s=%s" % (s["name"], s["state"].split(":")[0])
                                              for s in snap["svcs"]))
    lines.append("%5s %5s %-8s %6s %4s %8s %8s  %s" % ("PID", "PPID", "ESTADO", "TICKS", "CPU",
                                                     tr("HEAP kB"), tr("RSS kB"), "ORDEN"))
    for p in snap["procs"]:
        lines.append("%5d %5d %-8s %6d %3s%% %8d %8d  %s" % (
            p["pid"], p["ppid"], proc_state(p["state"])[:8], p["ticks"], p.get("cpu", "-"), p["heap_kb"],
            p["rss_kb"], p["name"]))
    return [l[:width] for l in lines]
