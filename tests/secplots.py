"""Gráficas del informe de seguridad a partir de los JSON de secbench.py.

    python tests/secplots.py <dir_datos> <dir_imagenes>

Cada gráfica sale en versión clara y oscura (-light.png / -dark.png) para el <picture> de
GitHub. Colores: 1.0.0 naranja, 1.0.1 azul (validados para daltonismo en ambos modos).
"""
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402

THEMES = {
    "light": dict(bg="#fcfcfb", ink="#0b0b0b", ink2="#52514e", grid="#e4e3df",
                  old="#eb6834", new="#2a78d6"),
    "dark": dict(bg="#1a1a19", ink="#f0efec", ink2="#c3c2b7", grid="#383835",
                 old="#d95926", new="#3987e5"),
}


def _style(ax, t):
    ax.set_facecolor(t["bg"])
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(t["grid"])
    ax.tick_params(colors=t["ink2"], labelsize=10, length=0, pad=6)
    ax.grid(True, color=t["grid"], linewidth=0.8)
    ax.set_axisbelow(True)


def _fig(t, w=8, h=4.2):
    fig, ax = plt.subplots(figsize=(w, h), dpi=150)
    fig.patch.set_facecolor(t["bg"])
    _style(ax, t)
    return fig, ax


def _title(fig, t, title, sub):
    fig.text(0.02, 0.965, title, color=t["ink"], fontsize=13, fontweight="bold", va="top")
    fig.text(0.02, 0.905, sub, color=t["ink2"], fontsize=9.5, va="top")


def slowloris(data, t, out):
    fig, ax = _fig(t)
    for key, color, name in (("100", t["old"], "1.0.0"), ("dev", t["new"], "1.0.1")):
        pts = sorted((d["atacante_s"], d["espera_s"]) for d in data[key])
        xs, ys = zip(*pts)
        ax.plot(xs, ys, color=color, linewidth=2, marker="o", markersize=8,
                markeredgecolor=t["bg"], markeredgewidth=2, zorder=3)
        ax.annotate(name, (xs[-1], ys[-1]), xytext=(8, 0), textcoords="offset points",
                    color=t["ink"], fontsize=10, fontweight="bold", va="center")
        below = key == "dev"
        for x, y in pts:
            ax.annotate("%.1f s" % y, (x, y), xytext=(0, -16 if below else 10), textcoords="offset points",
                        color=t["ink2"], fontsize=8.5, ha="center")
    ax.set_xlim(10, 70)
    ax.set_ylim(0, 70)
    ax.set_xticks([15, 30, 60])
    ax.set_xlabel("Tiempo que el atacante mantiene la conexión abierta sin enviar nada (s)",
                  color=t["ink2"], fontsize=9.5)
    ax.set_ylabel("Espera de una petición legítima (s)", color=t["ink2"], fontsize=9.5)
    _title(fig, t, "httpd frente a slowloris",
           "En la 1.0.0 la espera la decide el atacante; en la 1.0.1 la corta el plazo de lectura (10 s)")
    fig.subplots_adjust(left=0.09, right=0.9, top=0.84, bottom=0.14)
    fig.savefig(out, facecolor=t["bg"])
    plt.close(fig)


def tiempos(v100, v101, t, out):
    rows = [
        ("TCP con MSS 0\n(enviar 5 KB)", v100["mss_cero"]["ms"] / 1000.0, v101["mss_cero"]["ms"] / 1000.0, True),
        ("pkg con tamaño\nnegativo (sesión)", v100["pkg_tamano_negativo"]["s"], v101["pkg_tamano_negativo"]["s"], True),
    ]
    fig, ax = _fig(t, h=3.2)
    for i, (label, a, b, cut) in enumerate(rows):
        y = len(rows) - 1 - i
        ax.plot([b, a], [y, y], color=t["grid"], linewidth=2, zorder=1)
        ax.scatter([a], [y], s=90, color=t["old"], edgecolor=t["bg"], linewidth=2, zorder=3)
        ax.scatter([b], [y], s=90, color=t["new"], edgecolor=t["bg"], linewidth=2, zorder=3)
        ax.annotate("1.0.0: ≥ %.0f s (cortado)" % a if cut else "%.1f s" % a, (a, y),
                    xytext=(0, 11), textcoords="offset points", ha="center", color=t["ink"], fontsize=9)
        lab = "%.2f ms" % (b * 1000) if b < 0.05 else "%.1f s" % b
        ax.annotate("1.0.1: " + lab, (b, y), xytext=(0, 11), textcoords="offset points",
                    ha="center", color=t["ink"], fontsize=9)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([r[0] for r in reversed(rows)], color=t["ink"])
    ax.set_xscale("log")
    ax.set_xlim(1e-4, 300)
    ax.set_ylim(-0.6, len(rows) - 0.3)
    ax.grid(False, axis="y")
    ax.set_xlabel("Segundos (escala logarítmica)", color=t["ink2"], fontsize=9.5)
    _title(fig, t, "Tiempo hasta que el sistema vuelve a responder",
           "En la 1.0.0 no vuelve: la prueba se corta a los 10 s (MSS 0) o la apaga el ACPI (pkg)")
    fig.subplots_adjust(left=0.2, right=0.97, top=0.78, bottom=0.18)
    fig.savefig(out, facecolor=t["bg"])
    plt.close(fig)


def cobertura(cov, t, out):
    names = {"_ip_in": "IP", "_tcp_in": "TCP", "_udp_in": "UDP", "_dhcp_in": "DHCP",
             "_arp_in": "ARP", "_icmp_in": "ICMP", "_dns_in": "DNS"}
    keys = list(cov)
    fig, ax = _fig(t, h=3.6)
    xs = range(len(keys))
    vals = [cov[k] for k in keys]
    ax.bar(xs, vals, width=0.62, color=t["new"], zorder=3)
    for x, v in zip(xs, vals):
        ax.annotate("{:,}".format(v).replace(",", " ") if v else "0\nnunca llega", (x, v),
                    xytext=(0, 4), textcoords="offset points", ha="center", va="bottom",
                    color=t["ink"], fontsize=9, fontweight="normal" if v else "bold")
    ax.set_xticks(list(xs))
    ax.set_xticklabels([names[k] for k in keys], color=t["ink"])
    ax.grid(False, axis="x")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, p: "{:,.0f}".format(v).replace(",", " ")))
    ax.set_ylabel("Tramas mutadas que llegan", color=t["ink2"], fontsize=9.5)
    _title(fig, t, "Cobertura del fuzzer de red (20 000 tramas, semilla 1)",
           "Ninguna mutación llega al analizador DNS: no hay consultas pendientes cuando se fuzzea")
    fig.subplots_adjust(left=0.11, right=0.97, top=0.8, bottom=0.1)
    fig.savefig(out, facecolor=t["bg"])
    plt.close(fig)


# ------------------------------------------------------------------ informe 1.0.2
LABELS_CPU = {"pow": "10 ** 10 ** 8", "round": "round(5, -10 ** 8)", "powmod": "pow() con módulo enorme",
              "str_int": "str(7 ** 400000)", "sum_range": "sum(range(10 ** 12))",
              "max_range": "max(range(10 ** 12))", "iter_sum": "sum(iter(int, 1))",
              "gen_sum": "sum() de un generador infinito", "hash": "__hash__ que no termina",
              "sort_key": "sorted(key=...) que no termina"}


def cpu102(old, new, t, out):
    names = list(LABELS_CPU)
    fig, ax = _fig(t, w=8.4, h=5.2)
    for i, n in enumerate(names):
        y = len(names) - 1 - i
        a = old[n].get("peor_rodaja_s", 0) or 1e-4
        b = max(new[n].get("peor_rodaja_s", 0), 1e-4)
        cut = old[n].get("cortado")
        ax.plot([b, a], [y, y], color=t["grid"], linewidth=2, zorder=1)
        ax.scatter([a], [y], s=80, color=t["old"], edgecolor=t["bg"], linewidth=2, zorder=3)
        ax.scatter([b], [y], s=80, color=t["new"], edgecolor=t["bg"], linewidth=2, zorder=3)
        ax.annotate(("≥ %.0f s" % a) if cut else ("%.1f s" % a), (a, y), xytext=(8, 0),
                    textcoords="offset points", va="center", color=t["ink"], fontsize=8.5)
        ax.annotate(("%.0f ms" % (b * 1000)) if b >= 1e-3 else "< 1 ms", (b, y), xytext=(-8, 0),
                    textcoords="offset points", va="center", ha="right", color=t["ink2"], fontsize=8.5)
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels([LABELS_CPU[n] for n in reversed(names)], color=t["ink"], fontsize=9)
    ax.set_xscale("log")
    ax.set_xlim(2e-5, 300)
    ax.grid(False, axis="y")
    ax.set_xlabel("Tiempo máximo sin que el planificador recupere el control (s, escala logarítmica)",
                  color=t["ink2"], fontsize=9.5)
    ax.scatter([], [], s=60, color=t["old"], label="1.0.1")
    ax.scatter([], [], s=60, color=t["new"], label="1.0.2")
    leg = ax.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=2, frameon=False, fontsize=9)
    for txt in leg.get_texts():
        txt.set_color(t["ink"])
    _title(fig, t, "Una sola instrucción contra el planificador",
           "CPython 3.6. En la 1.0.1, 9 de 10 no devolvían el control: la prueba se cortó a los 20 s")
    fig.subplots_adjust(left=0.29, right=0.97, top=0.86, bottom=0.11)
    fig.savefig(out, facecolor=t["bg"])
    plt.close(fig)


def mem102(mem, t, out):
    rows = [("Objetos pequeños\n(3 M listas)", "pequeños"), ("Bloques de 1 MB\n(512)", "grandes")]
    fig, ax = _fig(t, w=8, h=3.4)
    h = 0.34
    for i, (label, k) in enumerate(rows):
        y = len(rows) - 1 - i
        for dy, ver, color in ((h / 2 + 0.02, "101", t["old"]), (-h / 2 - 0.02, "dev", t["new"])):
            d = mem[ver][k]
            v = max(d["crecimiento_mb"] - mem[ver]["base"], 0)
            ax.barh(y + dy, v, height=h, color=color, zorder=3)
            txt = "%d MB — %s" % (v, d["corta"])
            ax.annotate(txt, (v, y + dy), xytext=(6, 0), textcoords="offset points", va="center",
                        color=t["ink"], fontsize=8.5)
    ax.axvline(64, color=t["ink2"], linewidth=1, linestyle=(0, (3, 3)), zorder=2)
    ax.annotate("cuota: 64 MB", (64, len(rows) - 0.45), xytext=(4, 0), textcoords="offset points",
                color=t["ink2"], fontsize=8.5)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([r[0] for r in reversed(rows)], color=t["ink"])
    ax.set_xlim(0, 760)
    ax.grid(False, axis="y")
    ax.set_xlabel("Memoria del anfitrión que consiguió el proceso (MB, sin contar el arranque)",
                  color=t["ink2"], fontsize=9.5)
    from matplotlib.patches import Patch
    leg = ax.legend(handles=[Patch(color=t["old"], label="1.0.1"), Patch(color=t["new"], label="1.0.2")],
                    loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=2, frameon=False, fontsize=9)
    for txt in leg.get_texts():
        txt.set_color(t["ink"])
    _title(fig, t, "Un proceso intenta quedarse con la memoria",
           "En la 1.0.1 solo lo paró su propio tope; en la 1.0.2, la cuota")
    fig.subplots_adjust(left=0.2, right=0.97, top=0.78, bottom=0.17)
    fig.savefig(out, facecolor=t["bg"])
    plt.close(fig)


def lat102(lat, t, out):
    ks = [0, 1, 8, 31, 40]
    pos = dict((k, i) for i, k in enumerate(ks))
    fig, ax = _fig(t, w=8, h=4.4)
    for ver, color, name in (("101", t["old"], "1.0.1"), ("dev", t["new"], "1.0.2")):
        pts = sorted(lat[ver].items())
        xs = [pos[k] for k, _ in pts]
        ys = [v["max_ms"] for _, v in pts]
        ax.plot(xs, ys, color=color, linewidth=2, marker="o", markersize=8, markeredgecolor=t["bg"],
                markeredgewidth=2, zorder=3)
        ax.annotate(name, (xs[-1], ys[-1]), xytext=(10, 0), textcoords="offset points",
                    color=t["ink"], fontsize=10, fontweight="bold", va="center")
        for (k, v), x, y in zip(pts, xs, ys):
            if ver == "101" and k == 0:
                lab = "≤ 10 ms"                       # resolución del reloj de la 1.0.1 (tick)
            else:
                lab = ("%.1f s" % (y / 1000.0)) if y >= 1000 else ("%.1f ms" % y)
            ax.annotate(lab, (x, y), xytext=(0, 9 if ver == "101" else -16), textcoords="offset points",
                        ha="center", color=t["ink2"], fontsize=8.5)
    ax.set_yscale("log")
    ax.set_ylim(0.5, 3e5)
    ax.set_xlim(-0.4, len(ks) - 0.4)
    ax.set_xticks(range(len(ks)))
    ax.set_xticklabels([str(k) for k in ks], color=t["ink"])
    ax.set_xlabel("Conexiones Slowloris abiertas y calladas", color=t["ink2"], fontsize=9.5)
    ax.set_ylabel("Peor petición legítima (ms, escala log.)", color=t["ink2"], fontsize=9.5)
    _title(fig, t, "httpd: la peor espera de una petición legítima",
           "1.0.1: cada atacante añade 10 s (31 y 40 no se midieron: >5 min). 1.0.2: igual que sin ataque")
    fig.subplots_adjust(left=0.1, right=0.92, top=0.84, bottom=0.13)
    fig.savefig(out, facecolor=t["bg"])
    plt.close(fig)


def fuzz102(fz, t, out):
    names = {"_ip_in": "IP", "_tcp_in": "TCP", "_udp_in": "UDP", "_dhcp_in": "DHCP",
             "_arp_in": "ARP", "_icmp_in": "ICMP", "_dns_in": "DNS"}
    keys = list(names)
    fig, ax = _fig(t, w=8, h=3.8)
    w = 0.38
    for off, kind, color, name in ((-w / 2 - 0.02, "sin_estado", t["old"], "1.0.1 (sin estado)"),
                                   (w / 2 + 0.02, "con_estado", t["new"], "1.0.2 (con estado)")):
        vals = [fz[kind]["cobertura"].get(k, 0) for k in keys]
        xs = [i + off for i in range(len(keys))]
        ax.bar(xs, vals, width=w, color=color, zorder=3, label=name)
        for x, v in zip(xs, vals):
            if v == 0:
                ax.annotate("0", (x, 0), xytext=(0, 3), textcoords="offset points", ha="center",
                            color=t["ink"], fontsize=9, fontweight="bold")
    ax.set_xticks(range(len(keys)))
    ax.set_xticklabels([names[k] for k in keys], color=t["ink"])
    ax.grid(False, axis="x")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, p: "{:,.0f}".format(v).replace(",", " ")))
    ax.set_ylabel("Tramas mutadas que llegan", color=t["ink2"], fontsize=9.5)
    leg = ax.legend(loc="upper right", frameon=False, fontsize=9)
    for txt in leg.get_texts():
        txt.set_color(t["ink"])
    _title(fig, t, "Cobertura de los fuzzers de red (20 000 tramas, semilla 1)",
           "Contra el código de la 1.0.0: el de la 1.0.1 encuentra 0 fallos; el de la 1.0.2, 10")
    fig.subplots_adjust(left=0.11, right=0.97, top=0.8, bottom=0.1)
    fig.savefig(out, facecolor=t["bg"])
    plt.close(fig)


def main102(data_dir, img_dir):
    os.makedirs(img_dir, exist_ok=True)
    load = lambda n: json.load(open(os.path.join(data_dir, n)))  # noqa: E731
    cold, cnew = load("cpu-1.0.1.json"), load("cpu-1.0.2.json")
    mem = load("memoria.json")
    lat = load("latencia.json")
    lat = {v: {int(k): d for k, d in lat[v].items()} for v in lat}
    fz = load("fuzz-sobre-1.0.0.json")
    plt.rcParams["font.family"] = "DejaVu Sans"
    for mode, t in THEMES.items():
        cpu102(cold, cnew, t, os.path.join(img_dir, "cpu-%s.png" % mode))
        mem102(mem, t, os.path.join(img_dir, "memoria-%s.png" % mode))
        lat102(lat, t, os.path.join(img_dir, "httpd-%s.png" % mode))
        fuzz102(fz, t, os.path.join(img_dir, "fuzz-%s.png" % mode))


def main(data_dir, img_dir):
    os.makedirs(img_dir, exist_ok=True)
    load = lambda n: json.load(open(os.path.join(data_dir, n)))  # noqa: E731
    v100, v101 = load("v1.0.0.json"), load("v1.0.1.json")
    slow = {k: [load("httpd-%s-%d.json" % (k, ms)) for ms in (15000, 30000, 60000)] for k in ("100", "dev")}
    cov = load("fuzz-cobertura.json")
    plt.rcParams["font.family"] = "DejaVu Sans"
    for mode, t in THEMES.items():
        slowloris(slow, t, os.path.join(img_dir, "slowloris-%s.png" % mode))
        tiempos(v100, v101, t, os.path.join(img_dir, "tiempos-%s.png" % mode))
        cobertura(cov, t, os.path.join(img_dir, "fuzz-cobertura-%s.png" % mode))


if __name__ == "__main__":
    if len(sys.argv) > 3 and sys.argv[3] == "1.0.2":
        main102(sys.argv[1], sys.argv[2])
    else:
        main(sys.argv[1], sys.argv[2])
