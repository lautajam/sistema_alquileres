# -*- coding: utf-8 -*-
"""
ui_config.py
------------
Diálogos de configuración: datos de la inmobiliaria y textos del recibo.
"""

import logging
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox

import alquileres as A
import config
from ui_comun import aceptar_cancelar, botones, textos_con_selector
from ui_base import aviso_sin_internet


logger = logging.getLogger(__name__)


class DialogoInmobiliaria(QDialog):
    EJEMPLOS = {"nombre": "Ej: Inmobiliaria del Centro", "subtitulo": "Ej: Administración de propiedades",
                "localidad": "Ej: Buenos Aires", "direccion": "Ej: Av. Siempreviva 742",
                "telefono": "Ej: 11 5555-5555", "email": "Ej: contacto@inmobiliaria.com"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Datos de la inmobiliaria")
        self.setMinimumWidth(460)
        self._logo_nuevo = None            # logo elegido (se guarda recién al aceptar)
        self._quitar = False               # logo quitado (se borra recién al aceptar)
        d = A.get_inmobiliaria()
        f = QFormLayout(self)
        aviso_sin_internet(f)
        self.campos = {}
        for clave, etiqueta in (("nombre", "Nombre"), ("subtitulo", "Subtítulo"), ("localidad", "Localidad (para la fecha)"),
                                ("direccion", "Dirección"), ("telefono", "Teléfono"), ("email", "Email")):
            self.campos[clave] = QLineEdit(d.get(clave, ""))
            self.campos[clave].setPlaceholderText(self.EJEMPLOS[clave])
            f.addRow(etiqueta + ":", self.campos[clave])
        fila = QHBoxLayout()
        self.lbl_logo = QLabel()
        self.lbl_logo.setFixedSize(190, 64)
        self.lbl_logo.setAlignment(Qt.AlignCenter)
        self.lbl_logo.setStyleSheet("border: 1px dashed #2b2f3a; border-radius: 6px; color: #8b92a0;")
        fila.addWidget(self.lbl_logo)
        fila.addStretch(1)
        botones(fila, (("Elegir logo...", self._logo), ("Quitar", self._quitar_logo)))
        f.addRow("Logo:", fila)
        self._mostrar_logo()
        aceptar_cancelar(f, self._ok, self.reject)

    def _mostrar_logo(self):
        ruta = None if self._quitar else (self._logo_nuevo or (config.LOGO_PNG if os.path.isfile(config.LOGO_PNG) else None))
        pm = QPixmap(ruta) if ruta else QPixmap()
        if pm.isNull():
            self.lbl_logo.clear()
            self.lbl_logo.setText("Sin logo")
        else:
            self.lbl_logo.setPixmap(pm.scaled(186, 60, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _logo(self):
        ruta, _ = QFileDialog.getOpenFileName(self, "Elegir logo", "", "Imágenes (*.png *.jpg *.jpeg)")
        if not ruta:
            return
        if QPixmap(ruta).isNull():
            return QMessageBox.warning(self, config.APP_TITULO, "No se pudo leer esa imagen.")
        self._logo_nuevo, self._quitar = ruta, False
        self._mostrar_logo()

    def _quitar_logo(self):
        self._logo_nuevo, self._quitar = None, True
        self._mostrar_logo()

    def _ok(self):
        try:
            A.save_inmobiliaria({c: w.text() for c, w in self.campos.items()})
            if self._quitar and os.path.isfile(config.LOGO_PNG):
                os.remove(config.LOGO_PNG)
            elif self._logo_nuevo:
                from PIL import Image
                os.makedirs(config.CONFIG_DIR, exist_ok=True)
                Image.open(self._logo_nuevo).convert("RGBA").save(config.LOGO_PNG)
        except Exception as e:
            logger.exception("No se pudieron guardar los datos de la inmobiliaria")
            return QMessageBox.warning(self, config.APP_TITULO, f"No se pudo guardar:\n{e}")
        self.accept()


class DialogoTextosRecibo(QDialog):
    """Textos que lleva el recibo según el mes. Cada alquiler puede tener los suyos (al editarlo)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Textos del recibo")
        self.setMinimumWidth(560)
        d = A.get_inmobiliaria()
        f = QFormLayout(self)
        f.addRow(QLabel("Se imprimen en el recibo según el mes. En un mes de aumento, primer aumento o último mes\n"
                        "va ese texto; en los demás meses va el texto común. Vacío = no se imprime nada."))
        self.textos = textos_con_selector(f, "Texto de:", [(clave, titulo, d.get(clave, ""))
                                                           for _t, titulo, _col, clave in A.TEXTOS_RECIBO],
                                          variables=("direccion", "inquilino", "propietario", "periodo", "importe", "n_aumento"))
        aceptar_cancelar(f, self._ok, self.reject)

    def _ok(self):
        A.save_inmobiliaria({c: w.toPlainText() for c, w in self.textos.items()})
        self.accept()
