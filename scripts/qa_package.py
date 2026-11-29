"""Paquete local para el QA del propietario de PyOS 2.0.0. No publica nada.

    python3 scripts/qa_package.py build  [build/qa-2.0.0]   construye el paquete (imágenes nuevas)
    python3 scripts/qa_package.py estado [build/qa-2.0.0] [--fuente]
                                  relee las validaciones y reescribe VALIDACION.md, LEEME-QA.md y
                                  SHA256SUMS (--fuente: vuelve a empaquetar el árbol y el informe)

Compuerta (docs/VALIDACION_ARRANQUE.md): el paquete solo dice PREPARADO PARA EL QA FINAL si cada
imagen que incluye tiene, en validacion/<entorno>/registro.json, una validación SUPERADA de esa
misma imagen (mismo SHA-256). Las validaciones se hacen sobre las imágenes ya empaquetadas.

Contenido:
  pyos-2.0.0-src.tar.gz           el árbol de desarrollo (sin build/)
  pyos-uefi.{img,vdi,vhdx,vmdk}   disco UEFI 2.0.0 firmado con CLAVES DE PRUEBA desechables
  pyos-update-v2.0.1-PRUEBA.ucb   actualización 2.0.1 de prueba firmada con esas claves (también
                                  dentro del disco, en /root/up.ucb)
  integracion/                    resultados de scripts/integrate.sh (si existen)
  SHA256SUMS, LEEME-QA.md

Las claves de prueba se generan en memoria y se descartan al terminar (decisión E5): el disco no
sirve para publicar, y ninguna actualización real podrá instalarse en él (no tiene las claves
del propietario). Para una build de publicación: docs/INSTALAR_ACTUALIZAR_RECUPERAR.md §6.
"""
import datetime
import hashlib
import json
import os
import shutil
import sys
import tarfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from pyos.tools import mkimage, mkuefi, release  # noqa: E402

CMD = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in ("build", "estado") else "build"
_args = [x for x in sys.argv[1:] if x not in ("build", "estado", "--fuente")]
OUT = os.path.abspath(_args[0] if _args else os.path.join(ROOT, "build", "qa-2.0.0"))
# imagen del paquete -> entornos que la validan (todos obligatorios)
IMAGES = {"pyos-uefi.img": ["qemu-ovmf"], "pyos-uefi.vdi": ["virtualbox"],
          "pyos-uefi.vhdx": ["hyperv"], "pyos-uefi.vmdk": ["vmware"]}
NAMES = {"qemu-ovmf": "QEMU + OVMF", "virtualbox": "Oracle VirtualBox", "hyperv": "Hyper-V",
         "vmware": "VMware", "qemu-ovmf-estricto": "QEMU + OVMF con la página 0 protegida"}

LEEME = """# PyOS 2.0.0 — paquete local para el QA

{estado}

Generado el {fecha}. **No es una publicación**: nada de esto se ha subido a ningún sitio.

## Qué es cada cosa

| Fichero | Qué es |
|---|---|
| `pyos-2.0.0-src.tar.gz` | Árbol de desarrollo completo (código, pruebas, documentación) |
| `pyos-uefi.img / .vdi / .vhdx / .vmdk` | Disco UEFI de PyOS 2.0.0 para QEMU / VirtualBox / Hyper-V / VMware |
| `pyos-update-v2.0.1-PRUEBA.ucb` | Actualización 2.0.1 **de prueba** (añade la orden `novedad`); ya está en el disco como `/root/up.ucb` |
| `VALIDACION.md` | Estado de la validación de arranque de cada imagen, con sus evidencias |
| `validacion/` | Evidencias: `registro.json`, capturas y registro del puerto serie de cada validación |
| `vbox_validate.ps1` | Kit para validar `pyos-uefi.vdi` en VirtualBox en tu PC (genera un .zip con las evidencias) |
| `integracion/` | Resultados de la integración local (`scripts/integrate.sh`) |
| `SHA256SUMS` | Sumas de todo lo anterior |

## VirtualBox: configuración

Máquina nueva, tipo **Other / Other/Unknown (64-bit)**, **Enable EFI** marcado, 2 CPU, 4096 MB,
controlador gráfico **VBoxSVGA** (32 MB), ratón y teclado **PS/2**, disco en **SATA (AHCI)**,
red **NAT** con **Intel PRO/1000 MT Desktop (82540EM)**. El kit `vbox_validate.ps1` crea
exactamente esa máquina (y además conecta COM1 a un fichero: es el registro de arranque de PyOS,
imprescindible para saber dónde se para si algo falla):

    powershell -ExecutionPolicy Bypass -File vbox_validate.ps1 -Vdi pyos-uefi.vdi

## Claves

El disco y la actualización están firmados con **claves de prueba desechables** generadas en
memoria y destruidas al acabar (E5). Sirven para probar; no para publicar.

## Qué probar después de la validación

`docs/INSTALAR_ACTUALIZAR_RECUPERAR.md` §7. Lo esencial: `uc estado`, `uc importar /root/up.ucb`,
`reboot` (se confirma solo), `novedad`, `uc volver`, `reboot`.
"""


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    src = os.path.join(OUT, "pyos-2.0.0-src.tar.gz")
    skip = {"build", ".git", "__pycache__", ".pytest_cache"}
    with tarfile.open(src, "w:gz") as t:
        t.add(ROOT, arcname="pyos-2.0.0",
              filter=lambda ti: None if set(ti.name.split("/")) & skip else ti)
    keys = mkimage.BuildKeys.ephemeral(build="pruebas")
    files = mkimage.system_files()
    files["/bin/novedad.py"] = b"def main(a):\n    print('PyOS 2.0.1 de prueba: la actualizacion funciona')\n"
    sysimg, _ = mkimage.build_system_volume(files)
    later = datetime.datetime.utcnow() + datetime.timedelta(days=1)       # posterior a la base
    rel = mkimage.Release(keys, version="2.0.1", system=sysimg, change="P", min_from="2.0.0",
                          released=later.strftime("%Y-%m-%dT%H:%M:%SZ"))
    ucb = release.make_ucb(rel, keys.chain)
    with open(os.path.join(OUT, "pyos-update-v2.0.1-PRUEBA.ucb"), "wb") as f:
        f.write(ucb)
    work = os.path.join(ROOT, "build", "uefi", "work")
    outs = mkuefi.build_disk(os.path.join(OUT, "disco"), work=work, keys=keys,
                             data_files={"/root/up.ucb": ucb})
    for k, p in outs.items():
        shutil.move(str(p), os.path.join(OUT, os.path.basename(str(p))))
    shutil.rmtree(os.path.join(OUT, "disco"))
    del keys, rel                                           # E5: nada de las claves a disco
    # PYOS_INTEGRATE: carpeta de scripts/integrate.sh que corresponde a este árbol (OUT=...)
    integ = os.environ.get("PYOS_INTEGRATE", os.path.join(ROOT, "build", "integrate"))
    if os.path.isdir(integ):                                # solo resultados, no discos
        dst = os.path.join(OUT, "integracion")
        for dirpath, _, names in os.walk(integ):
            for n in names:
                if n.endswith((".txt", ".json", ".log", ".ppm")):
                    rel_p = os.path.relpath(os.path.join(dirpath, n), integ)
                    os.makedirs(os.path.dirname(os.path.join(dst, rel_p)), exist_ok=True)
                    shutil.copy(os.path.join(dirpath, n), os.path.join(dst, rel_p))
    shutil.copy(os.path.join(ROOT, "tests", "qa", "vbox_validate.ps1"), OUT)
    shutil.copy(os.path.join(ROOT, "docs", "INFORME_FINAL_2.0.0.md"), OUT)
    return estado()


def _records():
    out = {}
    base = os.path.join(OUT, "validacion")
    if os.path.isdir(base):
        for env in sorted(os.listdir(base)):
            p = os.path.join(base, env, "registro.json")
            if os.path.exists(p):
                with open(p, encoding="utf-8-sig") as f:
                    out[env] = json.load(f)
    return out


def refresh_src():
    """Vuelve a empaquetar el árbol fuente (la documentación cambia tras validar)."""
    skip = {"build", ".git", "__pycache__", ".pytest_cache"}
    with tarfile.open(os.path.join(OUT, "pyos-2.0.0-src.tar.gz"), "w:gz") as t:
        t.add(ROOT, arcname="pyos-2.0.0",
              filter=lambda ti: None if set(ti.name.split("/")) & skip else ti)
    shutil.copy(os.path.join(ROOT, "docs", "INFORME_FINAL_2.0.0.md"), OUT)


def estado():
    """Compuerta: estado de validación de cada imagen; reescribe VALIDACION.md, LEEME-QA.md y
    SHA256SUMS. Devuelve 0 si está PREPARADO para el QA final."""
    recs = _records()
    rows, missing = [], []
    for img, envs in IMAGES.items():
        path = os.path.join(OUT, img)
        if not os.path.exists(path):
            continue
        h = sha256(path)
        for env in envs:
            r = recs.get(env)
            if r is None:
                st, why = "SIN VALIDAR", "no hay validación de este entorno"
            elif str(r.get("imagen_sha256", "")).lower() != h:
                st, why = "SIN VALIDAR", "la validación es de otra imagen (SHA-256 distinto)"
            elif r.get("resultado") != "SUPERADA":
                st, why = "NO SUPERADA", "; ".join(r.get("errores", [])[:2]) or "criterios no cumplidos"
            else:
                st, why = "SUPERADA", "%s · LOOK en %s s · %s" % (
                    r.get("hipervisor", "?"), r.get("tiempo_hasta_look_s"), r.get("fecha", ""))
            rows.append((NAMES.get(env, env), img, h, st, why))
            if st != "SUPERADA":
                missing.append("%s (%s): %s" % (NAMES.get(env, env), img, st.lower()))
    extra = [(NAMES.get(e, e), r) for e, r in recs.items() if e not in sum(IMAGES.values(), [])]
    ready = not missing and bool(rows)
    if ready:
        head = "## ✅ PREPARADO PARA EL QA FINAL\n\nCada imagen del paquete ha superado la validación de arranque en su hipervisor."
    else:
        head = ("## ⛔ NO PREPARADO PARA EL QA FINAL\n\nFaltan validaciones de arranque "
                "(docs/VALIDACION_ARRANQUE.md):\n\n" + "\n".join("- " + m for m in missing))
    md = ["# Validación de arranque del paquete", "", head, "",
          "| Entorno | Imagen | SHA-256 | Estado | Detalle |", "|---|---|---|---|---|"]
    for env, img, h, st, why in rows:
        md.append("| %s | `%s` | `%s…` | **%s** | %s |" % (env, img, h[:16], st, why))
    if extra:
        md += ["", "Validaciones adicionales (no sustituyen a ningún hipervisor):", ""]
        for env, r in extra:
            md.append("- %s: **%s** (`%s`, %s)" % (env, r.get("resultado"), r.get("imagen_sha256", "")[:16],
                                                  r.get("hipervisor", "")))
    md += ["", "Evidencias de cada una en `validacion/<entorno>/` (registro.json, capturas, puerto serie)."]
    with open(os.path.join(OUT, "VALIDACION.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    with open(os.path.join(OUT, "LEEME-QA.md"), "w", encoding="utf-8") as f:
        f.write(LEEME.format(fecha=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), estado=head))
    sums = []
    for dirpath, _, names in os.walk(OUT):
        for n in sorted(names):
            if n == "SHA256SUMS":
                continue
            p = os.path.join(dirpath, n)
            sums.append("%s  %s" % (sha256(p), os.path.relpath(p, OUT)))
    sums.sort(key=lambda l: l[66:])
    with open(os.path.join(OUT, "SHA256SUMS"), "w") as f:
        f.write("\n".join(sums) + "\n")
    out = getattr(sys.stdout, "buffer", None)           # UTF-8 aunque la consola no lo sea
    if out is not None:
        out.write(("\n".join(md) + "\n").encode("utf-8"))
        out.flush()
    else:
        print("\n".join(md))
    return 0 if ready else 2


if __name__ == "__main__":
    if CMD == "estado" and "--fuente" in sys.argv:
        refresh_src()
    sys.exit(main() if CMD == "build" else estado())
