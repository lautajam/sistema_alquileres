# -*- coding: utf-8 -*-
"""
ui_indices.py
-------------
Pestaña Índices, descarga de índices en segundo plano y la ventana de progreso.
"""

import logging
from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QProgressBar, QPushButton, QVBoxLayout, QWidget)

from nucleo import config
from dominio import indices
from ui.comun import aceptar_cancelar, botones, celda, tabla
from ui.maestro import pedir_maestro
from nucleo.utils import a_float, fmt_decimal, periodo_texto, sumar_meses
from ui.base import aviso_sin_internet, qdate_a_periodo, selector_mes


logger = logging.getLogger(__name__)


class PestanaIndices(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        barra = QHBoxLayout()
        self.combo = QComboBox()
        self.combo.addItems(indices.NOMBRES)
        self.combo.currentTextChanged.connect(self.refrescar)
        barra.addWidget(QLabel("Índice:"))
        barra.addWidget(self.combo)
        botones(barra, (("Actualizar desde internet", app.actualizar_indices), ("Cargar valor a mano", self.cargar),
                        ("Borrar valor", self.borrar)), primario=("Actualizar desde internet",))
        barra.addStretch(1)
        self.ultimo = QLabel()
        self.ultimo.setStyleSheet("background-color: #20242d; border: 1px solid #2b2f3a; border-radius: 6px; "
                                  "padding: 7px 12px; font-weight: bold;")
        barra.addWidget(self.ultimo)
        lay.addLayout(barra)
        self.t = tabla(["Mes", "Valor", "Variación del mes", "Origen"],
                       vacio="No hay valores de este índice: tocá «Actualizar desde internet».")
        self.t.horizontalHeader().setSortIndicatorShown(False)
        lay.addWidget(self.t)

    def refrescar(self):
        n = self.combo.currentText()
        cfg = indices.INDICES[n]
        ultimo = indices.ultimo_mes(n)
        self.combo.setToolTip(cfg["desc"])
        self.ultimo.setText(f"Último cargado: {periodo_texto(ultimo).title() if ultimo else 'ninguno'}")
        datos = indices.valores(n)
        variaciones = {}
        for (m0, v0, _), (m1, v1, _) in zip(datos, datos[1:]):
            if sumar_meses(m0, 1) == m1:
                variaciones[m1] = (v1 / v0 - 1) * 100
        datos = datos[::-1]
        est = indices.estimados_ipc()[::-1] if n == "IPC" else []
        self.t.setRowCount(len(est) + len(datos))
        for i, (mes, valor, var) in enumerate(est):          # IPC sin publicar: estimado, en naranja
            for j, txt in enumerate((periodo_texto(mes).title(), fmt_decimal(valor, 4), fmt_decimal(var, 2) + " %",
                                     "ESTIMADO (se supone la misma inflación del último mes)")):
                self.t.setItem(i, j, celda(txt, j in (1, 2), "#ffd8a8"))
            self.t.item(i, 0).setData(Qt.UserRole, None)
        for i, (mes, valor, origen) in enumerate(datos, start=len(est)):
            var = variaciones.get(mes)
            self.t.setItem(i, 0, celda(periodo_texto(mes).title()))
            self.t.setItem(i, 1, celda(fmt_decimal(valor, 4), True))
            self.t.setItem(i, 2, celda(fmt_decimal(var, 2) + " %" if var is not None else "-", True))
            self.t.setItem(i, 3, celda("Manual" if origen == "manual" else "Descargado"))
            self.t.item(i, 0).setData(Qt.UserRole, mes)
        self.t._vacio.actualizar()

    def cargar(self):
        if not pedir_maestro(self, "cargar un valor de índice"):
            return
        n = self.combo.currentText()
        d = QDialog(self)
        d.setWindowTitle(f"Valor de {n}")
        f = QFormLayout(d)
        aviso_sin_internet(f)
        mes, valor = selector_mes(), QLineEdit()
        f.addRow("Mes:", mes)
        f.addRow("Valor del índice:", valor)
        aceptar_cancelar(f, d.accept, d.reject)
        if d.exec() != QDialog.Accepted:
            return
        try:
            indices.guardar_manual(n, qdate_a_periodo(mes.date()), a_float(valor.text()))
        except ValueError:
            return QMessageBox.warning(self, config.APP_TITULO, "El valor no es un número válido.")
        self.app.refrescar()

    def borrar(self):
        r = self.t.currentRow()
        if r < 0:
            return QMessageBox.information(self, config.APP_TITULO, "Elegí un valor de la lista.")
        mes = self.t.item(r, 0).data(Qt.UserRole)
        if mes is None:
            return QMessageBox.information(self, config.APP_TITULO, "Ese valor es solo una estimación, no hay nada para borrar.")
        n = self.combo.currentText()
        if not pedir_maestro(self, "borrar un valor de índice"):
            return
        if QMessageBox.question(self, config.APP_TITULO, f"¿Borrar el valor de {n} de {periodo_texto(mes).title()}?\n"
                                "Si hace falta para un aumento, vas a tener que volver a descargarlo.") != QMessageBox.Yes:
            return
        indices.borrar_valor(n, mes)
        self.app.refrescar()


class HiloIndices(QThread):
    """Limpia lo que ya no va y descarga ICL, IPC y CER en segundo plano, avisando el avance."""
    progreso = Signal(int, str)
    terminado = Signal(dict)

    def run(self):
        try:
            indices.limpiar()          # borra el mes que ya no va, haya o no internet
        except Exception:
            logger.exception("No se pudo limpiar los índices viejos")
        res = {}
        nombres = list(indices.INDICES)
        for i, n in enumerate(nombres):
            self.progreso.emit(i, n)
            try:
                res[n] = indices.actualizar(n)
            except Exception as e:
                logger.warning("No se pudo actualizar %s: %s", n, e)
                res[n] = f"error: {e}"
        self.progreso.emit(len(nombres), "")
        self.terminado.emit(res)


class DialogoProgreso(QDialog):
    """Aviso con barra de carga mientras se actualizan los índices."""

    def __init__(self, parent, pasos):
        super().__init__(parent)
        self.setWindowTitle("Actualizando índices")
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowCloseButtonHint)
        self.setModal(True)
        self.setMinimumWidth(380)
        lay = QVBoxLayout(self)
        self.texto = QLabel("Conectando...")
        self.barra = QProgressBar()
        self.barra.setRange(0, pasos)
        lay.addWidget(self.texto)
        lay.addWidget(self.barra)
        seguir = QPushButton("Seguir sin esperar")
        seguir.setToolTip("Cierra esta ventana: la descarga sigue sola y avisa al terminar.")
        seguir.clicked.connect(self.hide)
        lay.addWidget(seguir)

    def avanzar(self, hecho, nombre):
        self.barra.setValue(hecho)
        self.texto.setText(f"Descargando {nombre}..." if nombre else "Terminando...")

    def reject(self):          # no se cierra con Esc: dura unos segundos
        pass
