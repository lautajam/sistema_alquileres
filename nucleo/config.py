# -*- coding: utf-8 -*-
"""Rutas de la aplicación, relativas al ejecutable (o al script en desarrollo)."""

import os
import sys


def get_base_path():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    # este archivo está en nucleo/: la carpeta del programa es la de arriba
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


CODIGO_DIR = get_base_path()
# Carpeta de los datos (base, recibos, backups...). Normalmente es la del programa; la variable de entorno
# SISTEMA_ALQUILERES_DIR permite usar otra (así funciona el modo demostración, sin tocar los datos reales).
BASE_DIR = os.environ.get("SISTEMA_ALQUILERES_DIR") or CODIGO_DIR
DATOS_DIR = os.path.join(BASE_DIR, "datos")
CONFIG_DIR = os.path.join(BASE_DIR, "configuracion")
PLANTILLA_DIR = os.path.join(CODIGO_DIR, "plantilla")
RECIBOS_DIR = os.path.join(BASE_DIR, "recibos")
BACKUPS_DIR = os.path.join(BASE_DIR, "backups")

RUTA_DB = os.path.join(DATOS_DIR, "alquileres.db")
PLANILLA_XLSX = os.path.join(DATOS_DIR, "planilla_alquileres.xlsx")
LOGO_PNG = os.path.join(CONFIG_DIR, "logo.png")

RECIBO_HTML = os.path.join(PLANTILLA_DIR, "recibo.html")
RECIBO_CSS = os.path.join(PLANTILLA_DIR, "estilo.css")

MESES_ES = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
            "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"]

# servicios que lleva el recibo por defecto (casillas para completar a mano)
SERVICIOS_STANDARD = ("AYSA", "EDESUR", "METROGAS", "MUNICIPAL", "ABL")

APP_TITULO = "Sistema de Alquileres"
APP_VERSION = "0.1"
