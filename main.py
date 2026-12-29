# -*- coding: utf-8 -*-
"""Punto de entrada de Sistema de Alquileres."""

import logging
import os
import sys

# pdf_generator (xhtml2pdf) se importa ANTES que PySide6 a propósito: PySide6 instala un import hook
# que choca con la cadena de imports de xhtml2pdf (se cuelga en certifi). Ver SistemaExpensas/main.py.
from dominio import pdf_generator  # noqa: F401

from PySide6.QtCore import QLibraryInfo, QLockFile, QTranslator
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from nucleo import config
from nucleo import db
from nucleo.logging_config import configurar_logging
from ui.app import App

logger = logging.getLogger(__name__)
_ICONO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "recursos_qt", "icono.ico")


_mostrando_error = False


def _error_no_manejado(tipo, error, tb):
    """Cualquier error inesperado queda en el log y se le avisa al usuario (antes la acción fallaba en silencio)."""
    global _mostrando_error
    logger.error("Error no manejado", exc_info=(tipo, error, tb))
    if _mostrando_error:
        return
    _mostrando_error = True
    try:
        QMessageBox.critical(None, config.APP_TITULO, "Ocurrió un error inesperado y la acción no se completó.\n\n"
                             f"Detalle: {error}\n\nQuedó registrado en datos/logs/app.log.")
    finally:
        _mostrando_error = False


def main():
    configurar_logging()
    app = QApplication(sys.argv)
    traductor = QTranslator()                     # botones y diálogos de Qt en español
    if traductor.load("qtbase_es", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(traductor)
    app.setWindowIcon(QIcon(_ICONO))
    sys.excepthook = _error_no_manejado
    os.makedirs(config.DATOS_DIR, exist_ok=True)
    candado = QLockFile(os.path.join(config.DATOS_DIR, "app.lock"))        # una sola ventana a la vez
    if not candado.tryLock(300):
        QMessageBox.information(None, config.APP_TITULO,
                                "El programa ya está abierto: buscá su ventana en la barra de tareas.")
        sys.exit(0)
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
