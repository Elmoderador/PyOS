"""Anclas de confianza de UC: claves PÚBLICAS raíz (D1a) y de recuperación (D1c).

Este fichero del árbol de fuentes NO lleva claves: lo sustituye la herramienta que construye la
imagen (pyos/tools/mkimage.py) por uno generado con las públicas que le den. Una build de
publicación exige las claves públicas del propietario (decisión E6); las de desarrollo y las de
las pruebas usan claves desechables que no se guardan.

Formato: (key_id, clave pública de 32 bytes en hexadecimal).
"""
ROOT = None
RECOVERY = None
BUILD = "fuentes"          # "fuentes" | "desarrollo" | "pruebas" | "publicación"
