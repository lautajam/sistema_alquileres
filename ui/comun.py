# -*- coding: utf-8 -*-
"""ui.comun.py: piezas de interfaz compartidas por ui.py, ui_maestro.py y ui_mail.py."""

import os
import unicodedata

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QPlainTextEdit, QPushButton, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QTabWidget, QTableWidget,
                               QTableWidgetItem, QWidget)

from nucleo import config


# ---------------------------------------------------------------------------
# Tablas
# ---------------------------------------------------------------------------

class DelegadoFondo(QStyledItemDelegate):
    """Pinta el color de fondo de cada celda (con la hoja de estilos puesta, Qt lo ignora)."""

    def paint(self, painter, option, index):
        fondo = index.data(Qt.BackgroundRole)
        if fondo is not None and not (option.state & QStyle.State_Selected):
            painter.fillRect(option.rect, QBrush(fondo))
        opcion = QStyleOptionViewItem(option)
        opcion.state &= ~QStyle.State_HasFocus          # sin el recuadro de foco de la celda actual (se veía como un parche)
        super().paint(painter, opcion, index)


class ItemOrden(QTableWidgetItem):
    """Celda que se ordena por su valor (número, fecha) y no por el texto que muestra."""

    def __lt__(self, otro):
        fa, fb = self.data(Qt.UserRole + 2) or 0, otro.data(Qt.UserRole + 2) or 0
        if fa != fb:                    # los marcados (alquileres terminados) quedan al final, se ordene como se ordene
            tabla = self.tableWidget()
            asc = tabla is None or tabla.horizontalHeader().sortIndicatorOrder() == Qt.AscendingOrder
            return fa < fb if asc else fa > fb
        a, b = self.data(Qt.UserRole + 1), otro.data(Qt.UserRole + 1)
        if a is not None and b is not None:
            try:
                return a < b
            except TypeError:
                pass
        return self.text().lower() < otro.text().lower()


class _Vacio(QObject):
    """Mensaje centrado que se ve cuando la tabla no tiene filas (o ninguna coincide con la búsqueda)."""

    def __init__(self, t, texto):
        super().__init__(t)
        self.t, self.texto = t, texto
        self.lbl = QLabel(texto, t.viewport())
        self.lbl.setAlignment(Qt.AlignCenter)
        self.lbl.setWordWrap(True)
        self.lbl.setStyleSheet("color: #8b92a0; font-size: 14px; background: transparent;")
        t.viewport().installEventFilter(self)
        self.actualizar()

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Resize:
            self.lbl.setGeometry(obj.rect())
        return False

    def actualizar(self):
        n = self.t.rowCount()
        visibles = sum(1 for i in range(n) if not self.t.isRowHidden(i))
        self.lbl.setText(self.texto if n == 0 else "Ningún resultado para lo que buscaste.")
        self.lbl.setGeometry(self.t.viewport().rect())
        self.lbl.setVisible(visibles == 0)
        self.lbl.raise_()


def tabla(columnas, estirar=(), vacio=None):
    """
    Tabla de solo lectura. 'estirar': columnas que se reparten el ancho que sobra (las demás se ajustan a su
    contenido). 'vacio': texto que se muestra mientras no hay filas.
    """
    t = QTableWidget(0, len(columnas))
    t.setHorizontalHeaderLabels(columnas)
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectRows)
    t.setSelectionMode(QTableWidget.SingleSelection)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(32)
    t.setShowGrid(False)
    t.setAlternatingRowColors(True)
    t.setTextElideMode(Qt.ElideRight)
    t.setItemDelegate(DelegadoFondo(t))
    cab = t.horizontalHeader()
    cab.setSectionResizeMode(QHeaderView.ResizeToContents)
    for c in estirar:
        cab.setSectionResizeMode(c, QHeaderView.Stretch)
    cab.setStretchLastSection(not estirar)
    cab.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    cab.setSortIndicatorShown(True)
    t._filtro = ""
    t._vacio = _Vacio(t, vacio) if vacio else None
    return t


class Poblando:
    """
    'with Poblando(t) as t:' para cargar filas: apaga el orden mientras se llena (si no, las filas se reacomodan
    a mitad de camino), después lo vuelve a aplicar con la columna que eligió el usuario y reaplica la búsqueda.
    """

    def __init__(self, t):
        self.t = t

    def __enter__(self):
        h = self.t.horizontalHeader()
        self._orden = (h.sortIndicatorSection(), h.sortIndicatorOrder())
        self.t.setSortingEnabled(False)
        self.t.blockSignals(True)
        return self.t

    def __exit__(self, *_):
        self.t.blockSignals(False)
        self.t.setSortingEnabled(True)
        self.t.sortByColumn(*self._orden)
        filtrar_tabla(self.t)


def _plano(texto):
    t = unicodedata.normalize("NFKD", str(texto or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def filtrar_tabla(t):
    """Oculta las filas que no contienen el texto buscado (sin importar mayúsculas ni tildes)."""
    buscado = _plano(getattr(t, "_filtro", "")).strip()
    for i in range(t.rowCount()):
        coincide = not buscado or any(
            buscado in _plano(t.item(i, j).text()) for j in range(t.columnCount()) if t.item(i, j))
        t.setRowHidden(i, not coincide)
    if getattr(t, "_vacio", None):
        t._vacio.actualizar()


def buscador(t, placeholder="Buscar..."):
    """Cuadro de búsqueda que filtra las filas de la tabla mientras se escribe."""
    e = QLineEdit()
    e.setPlaceholderText(placeholder)
    e.setClearButtonEnabled(True)
    e.setMinimumWidth(240)
    e.setToolTip("Ctrl+F para buscar")

    def cambio(texto):
        t._filtro = texto
        filtrar_tabla(t)
    e.textChanged.connect(cambio)
    return e


# colores pastel de las celdas -> (fondo, texto) para el tema oscuro
_COLORES_OSCUROS = {
    "#c6efce": ("#14532d", "#bbf7d0"),                                  # verde: hecho / enviado
    "#fff2cc": ("#78350f", "#fde68a"), "#ffeb9c": ("#78350f", "#fde68a"), "#ffd8a8": ("#78350f", "#fde68a"), "#ffe0b3": ("#78350f", "#fde68a"),
    "#d9d9d9": ("#1a1d24", "#7b8190"),                                  # gris: alquiler terminado
    "#f8cbad": ("#7f1d1d", "#fecaca"), "#ff7070": ("#991b1b", "#ffffff"),  # rojo: falla / fin de contrato
}


def celda(texto, derecha=False, color=None, orden=None):
    it = ItemOrden(str(texto))
    if orden is not None:
        it.setData(Qt.UserRole + 1, orden)
    if derecha:
        it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
    if color:
        fondo, texto = _COLORES_OSCUROS.get(color.lower(), (color, "#000000"))
        it.setBackground(QColor(fondo))
        it.setForeground(QColor(texto))
    return it


# ---------------------------------------------------------------------------
# Botones y diálogos
# ---------------------------------------------------------------------------

def botones(layout, pares, primario=(), peligro=()):
    """Agrega botones al layout. 'primario': los destacados en naranja; 'peligro': los rojos (borrar). Devuelve {texto: botón}."""
    creados = {}
    for texto, fn in pares:
        b = QPushButton(texto)
        if texto in primario:
            b.setObjectName("botonPrimario")
        elif texto in peligro:
            b.setObjectName("botonPeligro")
        b.clicked.connect(fn)
        layout.addWidget(b)
        creados[texto] = b
    return creados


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


# ---------------------------------------------------------------------------
# Textos con variables {así}
# ---------------------------------------------------------------------------

EJEMPLO = {"direccion": "Av. Rivadavia 4520 3°B", "inquilino": "Gómez, María Laura", "propietario": "Pérez, Juan",
           "periodo": "Enero 2027", "importe": "1.234.567", "numero": 123, "n_aumento": "segundo",
           "monto_anterior": "1.150.000", "porcentaje": "7,48 %", "indice": "ICL", "proximo_aumento": "Mayo 2027",
           "vence": "Diciembre 2028", "inmobiliaria": "Inmobiliaria Ejemplo", "telefono": "11 5555-5555"}


def vista_previa(texto, variables):
    """El texto con las variables reemplazadas por datos de ejemplo."""
    ejemplo = {k: v for k, v in EJEMPLO.items() if k in variables}
    try:
        return (texto or "").format(**ejemplo)
    except (KeyError, IndexError, ValueError):
        return "(hay llaves { } que no corresponden a ninguna variable)"


def cuadro_vista_previa():
    lbl = QLabel()
    lbl.setWordWrap(True)
    lbl.setMinimumHeight(48)
    lbl.setAlignment(Qt.AlignTop | Qt.AlignLeft)
    lbl.setStyleSheet("background-color: #20242d; border: 1px solid #2b2f3a; border-radius: 6px; padding: 8px; "
                      "color: #e6e8eb;")
    return lbl


class BotonesVariables(QWidget):
    """Botones con las variables disponibles: insertan {variable} donde está el cursor del último cuadro usado."""

    def __init__(self, variables, editores):
        super().__init__()
        self._ultimo = None
        self.editores = []
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lay.addWidget(QLabel("Insertar:"))
        for v in variables:
            b = QPushButton("{" + v + "}")
            b.setStyleSheet("padding: 3px 8px; font-size: 11px;")
            b.setFocusPolicy(Qt.NoFocus)             # así el cuadro de texto conserva el cursor
            b.clicked.connect(lambda _=False, v=v: self._insertar(v))
            lay.addWidget(b)
        lay.addStretch(1)
        for e in editores:
            self.agregar(e)

    def agregar(self, e):
        self.editores.append(e)
        e.installEventFilter(self)
        if self._ultimo is None:
            self._ultimo = e

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.FocusIn:
            self._ultimo = obj
        return False

    def _insertar(self, variable):
        e = next((x for x in [self._ultimo] + self.editores if x is not None and x.isVisible()), None)
        if e is None:
            return
        (e.insert if isinstance(e, QLineEdit) else e.insertPlainText)("{" + variable + "}")
        e.setFocus()


def textos_con_selector(form, titulo, opciones, altura=110, variables=None):
    """
    Agrega a un QFormLayout pestañas (Común, Aumento, Primer aumento, Último mes) con el cuadro de cada texto.
    opciones: [(clave, nombre, texto)]. Con 'variables', agrega los botones para insertarlas y una vista previa
    con datos de ejemplo. Devuelve {clave: QPlainTextEdit}.
    """
    pestanas, edits = QTabWidget(), {}
    for clave, nombre, texto in opciones:
        e = QPlainTextEdit(texto)
        e.setMinimumHeight(altura)
        edits[clave] = e
        pestanas.addTab(e, nombre)
    form.addRow(pestanas)
    if variables:
        form.addRow(BotonesVariables(variables, list(edits.values())))
        prev = cuadro_vista_previa()
        form.addRow(QLabel("Vista previa (con datos de ejemplo):"))
        form.addRow(prev)

        def actualizar(*_):
            e = pestanas.currentWidget()
            prev.setText(vista_previa(e.toPlainText(), variables) or "(vacío: no se imprime nada)")
        for e in edits.values():
            e.textChanged.connect(actualizar)
        pestanas.currentChanged.connect(actualizar)
        actualizar()
    return edits
