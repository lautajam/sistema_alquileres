# -*- coding: utf-8 -*-
"""
ui_backup.py
------------
Ventana para cargar un backup: lista los de la carpeta backups/ y permite elegir otro archivo (un pendrive, la nube...).
"""

import os
from datetime import datetime

from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QVBoxLayout

from dominio import backup
from ui.comun import botones, celda, tabla


class VentanaCargarBackup(QDialog):
    """Elegir un backup (de backups/ o cualquier .zip) y cargarlo, reemplazando los datos actuales."""

    def __init__(self, parent):
        super().__init__(parent)
        self.cargado = False
        self.setWindowTitle("Cargar desde backup")
        self.setModal(True)
        self.resize(720, 420)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Backups guardados:"))
        self.t = tabla(["Archivo", "Tipo", "Fecha", "Tamaño"], estirar=(0,),
                       vacio="Todavía no hay backups en la carpeta backups/.")
        self.t.setSortingEnabled(False)
        self.t.horizontalHeader().setSortIndicatorShown(False)
        self._rutas = []
        for ruta in backup.listar():
            info = os.stat(ruta)
            self._rutas.append(ruta)
            fila = self.t.rowCount()
            self.t.insertRow(fila)
            tipo = "Automático (al cerrar)" if os.path.basename(ruta).startswith("backup_auto_") else "Manual"
            for j, v in enumerate((os.path.basename(ruta), tipo,
                                   datetime.fromtimestamp(info.st_mtime).strftime("%d/%m/%Y %H:%M"),
                                   f"{max(info.st_size // 1024, 1):,} KB".replace(",", "."))):
                self.t.setItem(fila, j, celda(v, derecha=j == 3))
        self.t._vacio.actualizar()
        self.t.doubleClicked.connect(lambda *_: self._cargar_seleccionado())
        lay.addWidget(self.t, 1)
        pie = QHBoxLayout()
        botones(pie, (("Cargar seleccionado", self._cargar_seleccionado), ("Elegir otro archivo...", self._elegir_archivo)),
                primario=("Cargar seleccionado",))
        pie.addStretch(1)
        botones(pie, (("Cerrar", self.reject),))
        lay.addLayout(pie)

    def _cargar_seleccionado(self):
        filas = self.t.selectionModel().selectedRows()
        if not filas:
            return QMessageBox.warning(self, "Cargar backup", "Elegí un backup de la lista.")
        self._confirmar_y_cargar(self._rutas[filas[0].row()])

    def _elegir_archivo(self):
        ruta, _ = QFileDialog.getOpenFileName(self, "Elegir backup", "", "Backup de alquileres (*.zip);;Todos los archivos (*.*)")
        if ruta:
            self._confirmar_y_cargar(ruta)

    def _confirmar_y_cargar(self, ruta):
        if QMessageBox.question(
                self, "Cargar backup",
                "Esto reemplaza los alquileres, aumentos, recibos y demás datos actuales por los del backup.\n\n"
                "Antes se guarda una copia de los datos actuales, por si hace falta volver atrás.\n\n"
                "¿Cargar este backup?") != QMessageBox.Yes:
            return
        try:
            cantidad, copia_previa = backup.restaurar(ruta)
        except ValueError as e:
            return QMessageBox.critical(self, "Cargar backup", str(e))
        except Exception as e:
            return QMessageBox.critical(self, "Cargar backup", f"No se pudo cargar el backup:\n{e}")
        self.cargado = True
        QMessageBox.information(self, "Cargar backup", f"Se cargaron {cantidad} archivos del backup.\n\n"
                                f"La copia de los datos anteriores quedó en:\n{copia_previa}")
        if self.parent() is not None:
            self.parent().despues_de_restaurar()
        self.accept()
