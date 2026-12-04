"""Contrato HAL v1: lo que el kernel necesita de una máquina (hal.emulated, hal.uefi...).

El kernel no importa la HAL (viene de otra parte del disco); este módulo describe la interfaz
como datos y la comprueba al arrancar. Las capacidades opcionales se detectan y se anuncian.
"""
HAL_CONTRACT_VERSION = 1

# atributo -> métodos/atributos que debe tener ese objeto ("" = el propio atributo es invocable)
REQUIRED = {
    "ram": ("size", "read", "write", "fill", "read_u32", "write_u32", "find_byte"),
    "disk": ("sectors", "read", "write", "flush"),
    "console": ("write",),
    "clock": "",
    "wall": "",
    "power_button_pressed": "",
    "idle": "",
    "power_off": "",
    "reset": "",
    "random_bytes": "",
    "info": "",
    "kind": None,                      # dato (str)
}

OPTIONAL = {
    "uart": ("present", "has_data", "read_byte", "write"),
    "kbd": ("present", "read_scancode"),
    "mouse": ("mouse_enable", "mouse_disable", "mouse_bytes"),
    "framebuffer": "",
    "text_console_restore": "",
    "nic": None,
    "linux": None,
    "boot_entries": "",
    "chainload": "",
    "hw_random": "",                   # 3.0: entropía de hardware (RDRAND, EFI_RNG_PROTOCOL...)
}


def _missing(obj, name, spec):
    if not hasattr(obj, name):
        return [name]
    val = getattr(obj, name)
    if spec == "":
        return [] if callable(val) else [name + " (no invocable)"]
    if spec is None:
        return []
    return [name + "." + m for m in spec if val is not None and not hasattr(val, m)]


def check(machine):
    """Lista de incumplimientos del contrato (vacía si la máquina lo cumple)."""
    out = []
    for name, spec in REQUIRED.items():
        out += _missing(machine, name, spec)
    if not out:
        if type(machine.kind) is not str:
            out.append("kind (debe ser str)")
        info = machine.info()
        if not isinstance(info, dict):
            out.append("info() (debe devolver un dict)")
        rb = machine.random_bytes(8)
        if type(rb) is not bytes or len(rb) != 8:
            out.append("random_bytes(n) (debe devolver n bytes)")
    for name, spec in OPTIONAL.items():
        if getattr(machine, name, None) is not None and spec not in ("", None):
            out += _missing(machine, name, spec)
    return out


def capabilities(machine):
    """Capacidades opcionales presentes (para el log y /proc)."""
    caps = []
    for name in OPTIONAL:
        v = getattr(machine, name, None)
        if v is None:
            continue
        if hasattr(v, "present") and not v.present:
            continue
        caps.append(name)
    return caps
