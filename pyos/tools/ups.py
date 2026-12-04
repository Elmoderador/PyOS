"""Versionado U.P.S. de PyOS (Update.Patch.Security): cálculo y comprobación de versiones.

Reglas (las del propietario, 28 nov 2026):
- U (Update): actualización funcional o evolutiva. Sube U; P y S vuelven a 0.
- P (Patch): correcciones generales de errores y mantenimiento que NO son de seguridad. Sube P;
  **S no cambia** (P nunca reinicia S). Un Patch no incorpora correcciones de seguridad por
  definición: si las lleva, también sube S.
- S (Security): correcciones destinadas a resolver problemas de seguridad. Sube S; P no cambia.
  Una corrección de seguridad cuenta en S aunque el código cambiado parezca un arreglo general.
- Una versión con correcciones generales y de seguridad sube P y S a la vez (cada componente
  del manifiesto declara la suya, o las dos: kernel=S, system=P o kernel=P+S; el manifiesto
  dice `type: P+S`).
- Una versión con cambios funcionales sube U, lleve lo que lleve además.
- Contenido opcional (4 dic 2026, para la 3.1.0): lo que no cambia nada existente y solo se usa
  si alguien lo elige (fondos, temas, imágenes de ejemplo) cuenta como P. Si cambia algo por
  defecto, una API o el comportamiento de algo existente, es U. Ver CHANGELOG.md.

Los componentes conservan su continuidad: 2.0.1 + P -> 2.1.1, + S -> 2.1.2, + P y S -> 2.2.3,
+ U -> 3.0.0. Solo versiones de tres números (las de sandbox, vU.P.S.B, no pasan por aquí).
"""
import re

KINDS = ("U", "P", "S")
_VERSION = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")


class UPSError(ValueError):
    pass


def parse(version):
    m = _VERSION.match(version or "")
    if not m:
        raise UPSError("versión no válida: %r (se espera U.P.S, sin ceros a la izquierda)" % version)
    return tuple(int(x) for x in m.groups())


def text(v):
    return "%d.%d.%d" % tuple(v)


def kinds_of(changes):
    """Tipos de cambio de una versión. Acepta una letra ("P"), varias ("P+S", "P,S"), un
    iterable de letras o el dict de componentes del manifiesto ({"kernel": "S", ...}; "none" no
    cuenta)."""
    if isinstance(changes, dict):           # {"kernel": "P+S", ...}: cada valor puede ser varios
        items = [x for v in changes.values() for x in re.split(r"[+,\s]+", (v or "").strip())]
    elif isinstance(changes, str):
        items = re.split(r"[+,\s]+", changes.strip())
    else:
        items = list(changes)
    out = set()
    for k in items:
        k = (k or "").strip().upper()
        if k in ("", "NONE"):
            continue
        if k not in KINDS:
            raise UPSError("tipo de cambio desconocido: %r (U, P o S)" % k)
        out.add(k)
    if not out:
        raise UPSError("una versión nueva tiene que llevar al menos un cambio (U, P o S)")
    return out


def next_version(prev, changes):
    u, p, s = parse(prev)
    kinds = kinds_of(changes)
    if "U" in kinds:
        return text((u + 1, 0, 0))
    return text((u, p + (1 if "P" in kinds else 0), s + (1 if "S" in kinds else 0)))


def check(prev, new, changes):
    """Comprueba que `new` es la versión que toca después de `prev` con esos cambios. Lanza
    UPSError explicando qué componente está mal (en particular, un P que reinicia S)."""
    want = next_version(prev, changes)
    if parse(new) == parse(want):
        return want
    kinds = kinds_of(changes)
    (pu, pp, ps), (nu, np_, ns) = parse(prev), parse(new)
    why = []
    if "U" not in kinds and nu == pu and np_ == pp + 1 and ns == 0 and ps != 0:
        why.append("P nunca reinicia S: tras %s un Patch da %s, no %s" % (prev, want, new))
    if "S" not in kinds and ns != ps and "U" not in kinds:
        why.append("S cambia pero ningún componente declara una corrección de seguridad (S)")
    if "P" not in kinds and np_ != pp and "U" not in kinds:
        why.append("P cambia pero ningún componente declara un Patch (P)")
    if "U" not in kinds and nu != pu:
        why.append("U cambia pero ningún componente declara un Update (U)")
    raise UPSError("%s -> %s no sigue U.P.S. con cambios %s: tocaría %s%s" % (
        prev, new, "+".join(k for k in KINDS if k in kinds), want,
        (" (" + "; ".join(why) + ")") if why else ""))
