# -*- coding: utf-8 -*-
"""
secreto.py
----------
Guarda secretos (la contraseña del mail) cifrados con la API de protección de datos de Windows (DPAPI): solo
puede descifrarlos el mismo usuario de Windows en esta PC. Así la contraseña no queda en texto plano dentro de
alquileres.db ni en los backups, y una copia de la base en otra computadora no la revela.

Los valores cifrados se guardan como "dpapi:<base64>". Un valor sin ese prefijo (ej. de una versión anterior) se
devuelve tal cual. Fuera de Windows no hay DPAPI: se guarda como "plano:<texto>".
"""

import base64
import ctypes
import logging
import sys
from ctypes import wintypes

logger = logging.getLogger(__name__)


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _a_blob(datos):
    buf = ctypes.create_string_buffer(datos, len(datos))
    return _Blob(len(datos), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _de_blob(blob):
    datos = ctypes.string_at(blob.pbData, blob.cbData)
    ctypes.windll.kernel32.LocalFree(blob.pbData)
    return datos


def proteger(texto):
    """Texto -> 'dpapi:<base64>' (cifrado para este usuario de Windows)."""
    texto = texto or ""
    if not texto:
        return ""
    if sys.platform != "win32":
        return "plano:" + texto
    entrada, _buf = _a_blob(texto.encode("utf-8"))
    salida = _Blob()
    if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(entrada), "alquileres", None, None, None, 0,
                                                  ctypes.byref(salida)):
        raise OSError("Windows no pudo cifrar la contraseña (CryptProtectData).")
    return "dpapi:" + base64.b64encode(_de_blob(salida)).decode("ascii")


def desproteger(valor):
    """'dpapi:...' -> texto original. Lanza ValueError si no se puede descifrar (otro usuario o PC)."""
    valor = valor or ""
    if valor.startswith("plano:"):
        return valor[len("plano:"):]
    if not valor.startswith("dpapi:"):
        return valor
    entrada, _buf = _a_blob(base64.b64decode(valor[len("dpapi:"):]))
    salida = _Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(entrada), None, None, None, None, 0,
                                                    ctypes.byref(salida)):
        raise ValueError("No se pudo descifrar la contraseña del mail: se guardó con otro usuario o en otra PC. "
                         "Volvé a escribirla en la configuración del mail.")
    return _de_blob(salida).decode("utf-8")
