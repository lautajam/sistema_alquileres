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
    t.verticalHeader().setDefaultSectionSize(32)
    t.setShowGrid(False)
    t.setAlternatingRowColors(True)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    t.horizontalHeader().setStretchLastSection(True)
    t.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    return t


# colores pastel de las celdas -> (fondo, texto) para el tema oscuro
_COLORES_OSCUROS = {
    "#c6efce": ("#14532d", "#bbf7d0"),                                  # verde: hecho / enviado
    "#fff2cc": ("#78350f", "#fde68a"), "#ffeb9c": ("#78350f", "#fde68a"), "#ffd8a8": ("#78350f", "#fde68a"), "#ffe0b3": ("#78350f", "#fde68a"),
    "#f8cbad": ("#7f1d1d", "#fecaca"), "#ff7070": ("#991b1b", "#ffffff"),  # rojo: falla / fin de contrato
}


def celda(texto, derecha=False, color=None):
    it = QTableWidgetItem(str(texto))
    if derecha:
        it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
    if color:
        fondo, texto = _COLORES_OSCUROS.get(color.lower(), (color, "#000000"))
        it.setBackground(QColor(fondo))
        it.setForeground(QColor(texto))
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


def textos_con_selector(form, titulo, opciones, altura=110):
    """
    Agrega a un QFormLayout pestañas (Común, Aumento, Primer aumento, Último mes) con el cuadro de cada texto.
    opciones: [(clave, nombre, texto)]. Devuelve {clave: QPlainTextEdit}.
    """
    from PySide6.QtWidgets import QPlainTextEdit, QTabWidget
    pestanas, edits = QTabWidget(), {}
    for clave, nombre, texto in opciones:
        e = QPlainTextEdit(texto)
        e.setFixedHeight(altura)
        edits[clave] = e
        pestanas.addTab(e, nombre)
    form.addRow(pestanas)
    return edits
