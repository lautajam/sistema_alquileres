# -*- coding: utf-8 -*-
"""ui_comun.py: piezas de interfaz compartidas por ui.py, ui_maestro.py y ui_mail.py."""

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDialogButtonBox, QHeaderView, QMessageBox, QPushButton, QTableWidget,
                               QTableWidgetItem)

import config


def tabla(columnas):
    t = QTableWidget(0, len(columnas))
    t.setHorizontalHeaderLabels(columnas)
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectRows)
    t.setSelectionMode(QTableWidget.SingleSelection)
    t.verticalHeader().setVisible(False)
    t.setAlternatingRowColors(True)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    t.horizontalHeader().setStretchLastSection(True)
    return t


def celda(texto, derecha=False, color=None):
    it = QTableWidgetItem(str(texto))
    if derecha:
        it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
    if color:
        it.setBackground(QColor(color))
        it.setForeground(QColor("#000000"))
    return it


def botones(layout, pares):
    for texto, fn in pares:
        b = QPushButton(texto)
        b.clicked.connect(fn)
        layout.addWidget(b)


def abrir_archivo(ruta):
    try:
        os.startfile(ruta)
    except Exception as e:
        QMessageBox.warning(None, config.APP_TITULO, f"No se pudo abrir:\n{ruta}\n\n{e}")


def aceptar_cancelar(form, aceptar, rechazar):
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.accepted.connect(aceptar)
    bb.rejected.connect(rechazar)
    form.addRow(bb)
