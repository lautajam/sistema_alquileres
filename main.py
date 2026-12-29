# -*- coding: utf-8 -*-
"""Punto de entrada de Sistema de Alquileres."""

import logging
import os
import sys

# pdf_generator (xhtml2pdf) se importa ANTES que PySide6 a propósito: PySide6 instala un import hook
# que choca con la cadena de imports de xhtml2pdf (se cuelga en certifi). Ver SistemaExpensas/main.py.
import pdf_generator  # noqa: F401

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

import config
import db
from logging_config import configurar_logging
from ui import App

logger = logging.getLogger(__name__)
_ICONO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "recursos_qt", "icono.ico")


def main():
    configurar_logging()
    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(_ICONO))
    sys.excepthook = lambda t, e, tb: logger.error("Error no manejado", exc_info=(t, e, tb))
    try:
        for carpeta in (config.DATOS_DIR, config.CONFIG_DIR, config.RECIBOS_DIR, config.BACKUPS_DIR):
            os.makedirs(carpeta, exist_ok=True)
        db.iniciar()
        ventana = App()
        ventana.show()
    except Exception as e:
        logger.exception("No se pudo iniciar la aplicación")
        QMessageBox.critical(None, config.APP_TITULO, f"La aplicación no pudo iniciar.\n\nDetalle: {e}")
        sys.exit(1)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
