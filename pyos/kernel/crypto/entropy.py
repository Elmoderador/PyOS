"""Depósito de entropía del kernel (2.0).

Antes, toda la aleatoriedad salía de `Machine.random_bytes` de la HAL, que en UEFI es un
SHA-256 de un contador y del temporizador ACPI: predecible (auditoría, riesgo de entropía).
Ahora el kernel mezcla varias fuentes y da la salida con un generador basado en SHA-512.

Fuentes:
- la de la HAL, al arrancar (64 bytes);
- el instante exacto (reloj de alta resolución) de las interrupciones del temporizador, del
  teclado y de la red: se acumulan en un búfer barato y se mezclan cada `EVENTS_PER_MIX`;
- una semilla persistente (`SEED_FILE`): se mezcla al arrancar y se reescribe en ese momento
  (nunca se usa dos veces la misma) y otra vez al apagar.

Salida: bloques SHA-512(clave || contador); tras cada petición la clave se renueva con un
hash de sí misma, así que quien obtenga el estado no puede reconstruir salidas anteriores.

Límites (honestos): sin permisos de ficheros (decisión D2) cualquier proceso puede leer la
semilla del disco; recién instalado y sin semilla, al arrancar solo hay la fuente de la HAL y
el ruido de temporización de las primeras interrupciones. No es un generador certificado.
"""
import hashlib
import struct

SEED_FILE = "/var/lib/random-seed"
SEED_BYTES = 64
EVENTS_PER_MIX = 64


class EntropyPool(object):
    def __init__(self, clock):
        self.clock = clock
        self.key = hashlib.sha512(b"pyos-entropy-v1").digest()
        self.counter = 0
        self.pending = bytearray()
        self.events = 0
        self.mixes = 0
        self.sources = set()

    def add(self, data, source="otra"):
        """Mezcla datos con entropía (o sin ella: mezclar nunca la reduce)."""
        self.key = hashlib.sha512(self.key + b"add" + bytes(data)).digest()
        self.mixes += 1
        self.sources.add(source)

    def event(self, tag):
        """Instante de un suceso (IRQ...). Barato: solo acumula; mezcla cada EVENTS_PER_MIX."""
        self.pending += struct.pack("<dB", self.clock(), tag & 0xFF)
        self.events += 1
        if self.events % EVENTS_PER_MIX == 0:
            self.add(self.pending, "interrupciones")
            self.pending = bytearray()

    def random_bytes(self, n):
        if n < 0:
            raise ValueError("n negativo")
        if self.pending:
            self.add(self.pending, "interrupciones")
            self.pending = bytearray()
        out = []
        got = 0
        while got < n:
            self.counter += 1
            block = hashlib.sha512(self.key + struct.pack("<Q", self.counter)).digest()
            out.append(block)
            got += len(block)
        self.counter += 1
        self.key = hashlib.sha512(b"rekey" + self.key + struct.pack("<Q", self.counter)).digest()
        return b"".join(out)[:n]

    def info(self):
        return {"mixes": self.mixes, "events": self.events, "sources": sorted(self.sources)}
