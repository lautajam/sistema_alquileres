# -*- coding: utf-8 -*-
"""
ui_base.py
----------
Piezas comunes de la interfaz: selectores de mes y de año, conversión de períodos y aviso de «sin internet».
"""

from datetime import date

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QWidget

from nucleo import config
from nucleo.utils import mes_actual


def qdate_a_periodo(qd):
    return f"{qd.year():04d}-{qd.month():02d}"


def periodo_a_qdate(periodo):
    return QDate(int(periodo[:4]), int(periodo[5:7]), 1)


class SelectorMes(QWidget):
    """Mes y año en dos listas desplegables (sin calendario de días ni flechitas). Misma interfaz que un QDateEdit."""
    dateChanged = Signal(QDate)

    def __init__(self, periodo, maximo=None):
        super().__init__()
        self.maximo = maximo                       # último mes ("AAAA-MM") que se puede elegir
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.mes = QComboBox()
        for n, nombre in enumerate(config.MESES_ES, start=1):
            self.mes.addItem(nombre.title(), n)
        self.anio = QComboBox()
        q = periodo_a_qdate(periodo)
        hoy = date.today().year
        tope = int(maximo[:4]) if maximo else max(hoy + 3, q.year())
        for y in range(tope, min(hoy - 15, q.year()) - 1, -1):
            self.anio.addItem(str(y), y)
        lay.addWidget(self.mes, 3)
        lay.addWidget(self.anio, 2)
        self.setDate(q)
        self.mes.currentIndexChanged.connect(self._cambio)
        self.anio.currentIndexChanged.connect(self._cambio)
        self.anio.currentIndexChanged.connect(self._habilitar_meses)
        self._habilitar_meses()

    def _habilitar_meses(self, *_):
        """En el último año posible, los meses posteriores al tope no se pueden elegir (aparecen apagados)."""
        if not self.maximo:
            return
        for n in range(12):
            ok = not (self.anio.currentData() == int(self.maximo[:4]) and n + 1 > int(self.maximo[5:7]))
            item = self.mes.model().item(n)
            item.setEnabled(ok)

    def _cambio(self, *_):
        if self.maximo and qdate_a_periodo(self.date()) > self.maximo:       # no se puede pasar del tope
            self.setDate(periodo_a_qdate(self.maximo))
            return
        self.dateChanged.emit(self.date())

    def date(self):
        return QDate(self.anio.currentData(), self.mes.currentData(), 1)

    def setDate(self, q):
        self.mes.blockSignals(True); self.anio.blockSignals(True)
        self.mes.setCurrentIndex(q.month() - 1)
        i = self.anio.findData(q.year())
        if i < 0:
            self.anio.addItem(str(q.year()), q.year()); i = self.anio.count() - 1
        self.anio.setCurrentIndex(i)
        self.mes.blockSignals(False); self.anio.blockSignals(False)
        self._habilitar_meses()
        self.dateChanged.emit(self.date())


class SelectorAnio(QWidget):
    """Año con una flecha para atrás y otra para adelante."""
    cambio = Signal(int)

    def __init__(self, anio, minimo, maximo):
        super().__init__()
        self._anio, self.minimo, self.maximo = anio, minimo, maximo
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.atras, self.adelante = QPushButton("◀"), QPushButton("▶")
        for b, tip in ((self.atras, "Año anterior"), (self.adelante, "Año siguiente")):
            b.setFixedWidth(44)
            b.setToolTip(tip)
            b.setStyleSheet("font-size: 12pt;")
        self.lbl = QLabel()
        self.lbl.setAlignment(Qt.AlignCenter)
        self.lbl.setMinimumWidth(60)
        self.lbl.setStyleSheet("font-weight: bold; font-size: 12pt;")
        lay.addWidget(self.atras)
        lay.addWidget(self.lbl)
        lay.addWidget(self.adelante)
        self.atras.clicked.connect(lambda: self.setAnio(self._anio - 1))
        self.adelante.clicked.connect(lambda: self.setAnio(self._anio + 1))
        self._mostrar()

    def _mostrar(self):
        self.lbl.setText(str(self._anio))
        self.atras.setEnabled(self._anio > self.minimo)
        self.adelante.setEnabled(self._anio < self.maximo)

    def currentData(self):
        return self._anio

    def setAnio(self, anio):
        anio = max(self.minimo, min(self.maximo, anio))
        if anio != self._anio:
            self._anio = anio
            self._mostrar()
            self.cambio.emit(anio)


def selector_mes(periodo=None, maximo=None):
    return SelectorMes(periodo or mes_actual(), maximo)


# Estado de la última actualización de índices: si falló (sin internet), todas las ventanas muestran un aviso rojo.
ESTADO = {"error": ""}


_ESTILO_AVISO = "background-color: #c00000; color: white; font-weight: bold; padding: 6px; border-radius: 3px;"


def aviso_sin_internet(form):
    """Agrega el aviso rojo arriba de un diálogo (QFormLayout) si la última actualización de índices falló."""
    if ESTADO["error"]:
        lbl = QLabel(ESTADO["error"])
        lbl.setWordWrap(True)
        lbl.setStyleSheet(_ESTILO_AVISO)
        form.addRow(lbl)
