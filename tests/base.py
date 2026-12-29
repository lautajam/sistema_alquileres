# -*- coding: utf-8 -*-
"""Base de las pruebas: cada prueba trabaja en una carpeta temporal, nunca con los datos reales."""

import os
import shutil
import sys
import tempfile
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from dominio import pdf_generator  # noqa: E402,F401  (xhtml2pdf antes que PySide6, ver main.py)
from nucleo import config  # noqa: E402
from nucleo import db  # noqa: E402

_RUTAS = ("BASE_DIR", "DATOS_DIR", "CONFIG_DIR", "RECIBOS_DIR", "BACKUPS_DIR", "RUTA_DB", "PLANILLA_XLSX", "LOGO_PNG")


class PruebaConDatos(unittest.TestCase):
    """Redirige todas las rutas de config a una carpeta temporal y crea una base vacía."""

    def setUp(self):
        self._originales = {n: getattr(config, n) for n in _RUTAS}
        self.tmp = tempfile.mkdtemp(prefix="prueba_alquileres_")
        config.BASE_DIR = self.tmp
        config.DATOS_DIR = os.path.join(self.tmp, "datos")
        config.CONFIG_DIR = os.path.join(self.tmp, "configuracion")
        config.RECIBOS_DIR = os.path.join(self.tmp, "recibos")
        config.BACKUPS_DIR = os.path.join(self.tmp, "backups")
        config.RUTA_DB = os.path.join(config.DATOS_DIR, "alquileres.db")
        config.PLANILLA_XLSX = os.path.join(config.DATOS_DIR, "planilla.xlsx")
        config.LOGO_PNG = os.path.join(config.CONFIG_DIR, "logo.png")
        for d in (config.DATOS_DIR, config.CONFIG_DIR, config.RECIBOS_DIR, config.BACKUPS_DIR):
            os.makedirs(d, exist_ok=True)
        db.iniciar()

    def tearDown(self):
        for n, v in self._originales.items():
            setattr(config, n, v)
        shutil.rmtree(self.tmp, ignore_errors=True)
