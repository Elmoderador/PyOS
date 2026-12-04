"""Dentro de Python.efi: ¿deja el driver FAT del firmware el contenido viejo en clústeres
liberados al reescribir un fichero truncándolo ("wb"), y al reescribirlo en su sitio ("r+b")?
Escribe dos ficheros de 16 KiB con marcas, los reescribe de las dos formas y termina; el
anfitrión busca las marcas viejas en la imagen FAT (research/cifrado/run_fat.py)."""
import hashlib

SIZE = 16384


def mark(label):
    """Marca calculada (no aparece literal en este fichero, que también está en la FAT)."""
    return hashlib.sha256(label.encode()).hexdigest()[:32].encode()


def fill(label):
    tag = mark(label)
    return (tag * (SIZE // len(tag) + 1))[:SIZE]


with open("trunc.bin", "wb") as f:
    f.write(fill("viejo-truncado"))
with open("sitio.bin", "wb") as f:
    f.write(fill("viejo-en-su-sitio"))
with open("trunc.bin", "wb") as f:                # como EspDir.write (antes)
    f.write(fill("nuevo-truncado"))
with open("sitio.bin", "r+b") as f:               # como _esp_put (ahora)
    f.write(fill("nuevo-en-su-sitio"))
print("FIN")
