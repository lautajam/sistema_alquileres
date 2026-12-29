# -*- coding: utf-8 -*-
"""
ui_planilla.py
--------------
Pestaña Planilla: los pagos del año, mes por mes.
"""

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QHBoxLayout, QHeaderView, QLabel, QMessageBox, QVBoxLayout, QWidget

from dominio import alquileres as A
from nucleo import config
from dominio import planilla
from ui.comun import abrir_archivo, botones, celda, tabla
from nucleo.utils import fmt_pesos, periodo_texto
from ui.base import SelectorAnio


class PestanaPlanilla(QWidget):
    def __init__(self, app):
        super().__init__()
        lay = QVBoxLayout(self)
        barra = QHBoxLayout()
        barra.addWidget(QLabel("Año:"))
        hoy = date.today().year
        self.anio = SelectorAnio(hoy, hoy - 10, hoy + 1)
        self.anio.cambio.connect(lambda *_: self.refrescar())
        barra.addWidget(self.anio)


        botones(barra, (("Generar y abrir Excel", self.excel),), primario=("Generar y abrir Excel",))
        barra.addStretch(1)
        lay.addLayout(barra)



        self.t = tabla(["Dirección", "Inquilino"] + [m[:3].title() for m in config.MESES_ES],
                       vacio="Todavía no hay alquileres cargados.")
        cab = self.t.horizontalHeader()
        cab.setStretchLastSection(False)
        cab.setSortIndicatorShown(False)
        cab.setSectionResizeMode(0, QHeaderView.Interactive)
        cab.setSectionResizeMode(1, QHeaderView.Interactive)
        cab.resizeSection(0, 230)
        cab.resizeSection(1, 150)
        for n in range(2, 14):                       # los 12 meses se reparten el ancho por igual
            cab.setSectionResizeMode(n, QHeaderView.Stretch)
            self.t.horizontalHeaderItem(n).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.t.setStyleSheet("QTableWidget::item { padding: 2px 3px; }")       # más lugar para los montos
        self.t.verticalHeader().setDefaultSectionSize(36)
        self.t.setFocusPolicy(Qt.NoFocus)
        self._ids = []                               # id de alquiler de cada fila
        self.t.cellDoubleClicked.connect(self._tildar_mes)
        lay.addWidget(self.t)

    def refrescar(self):
        anio = self.anio.currentData()
        datos = A.listar(False)
        self._ids = [a["id"] for a in datos]
        self.t.setRowCount(len(datos) + 2)             # + las dos filas de totales
        totales, cobrados = [0.0] * 13, [0.0] * 13
        for i, a in enumerate(datos):
            terminado = not a["activo"]
            gris = "#d9d9d9" if terminado else None
            self.t.setItem(i, 0, celda(a["direccion"] + (" (rescindido)" if terminado else ""), color=gris))
            self.t.setItem(i, 1, celda(a["inquilino"], color=gris))
            if terminado:
                self.t.item(i, 0).setToolTip("Alquiler terminado" + (f" en {periodo_texto(a['terminado_en']).title()}"
                                                                      if a.get("terminado_en") else ""))
            pagados = A.periodos_tildados(a["id"])
            vence = A.vence_contrato(a)
            corte = a.get("terminado_en") if terminado else ""
            for n in range(1, 13):
                mes = f"{anio}-{n:02d}"
                if mes < a["inicio"] or (vence and mes > vence) or (corte and mes > corte):
                    vacio = celda("–", True)
                    vacio.setForeground(QColor("#4b5160"))
                    self.t.setItem(i, 1 + n, vacio)
                else:
                    m = A.monto_conocido(a, mes)
                    color = "#c6efce" if mes in pagados else None
                    if mes == vence:
                        color = "#ff7070"
                    # en pantalla, en pesos enteros para que entre en la columna (el valor exacto está en el globito)
                    it = celda(fmt_pesos(round(m)) if m is not None else "__", True, color or gris)
                    if m is not None:
                        totales[n] += m
                        if mes in pagados:
                            cobrados[n] += m
                        it.setToolTip("$ " + fmt_pesos(m))
                    if mes == vence:
                        it.setToolTip("Último mes del contrato" + (f" · $ {fmt_pesos(m)}" if m is not None else ""))
                    self.t.setItem(i, 1 + n, it)
        if datos:
            for k, (nombre, valores) in enumerate((("TOTAL DEL MES", totales), ("Recibos hechos", cobrados))):
                fila = len(datos) + k
                self.t.setItem(fila, 0, celda(nombre, color="#c6efce" if k else None))
                self.t.setItem(fila, 1, celda("", color="#c6efce" if k else None))
                self.t.item(fila, 0).setFont(self._negrita())
                for n in range(1, 13):
                    it = celda(fmt_pesos(round(valores[n])) if valores[n] else "-", True, "#c6efce" if k else None)
                    it.setFont(self._negrita())
                    if valores[n]:
                        it.setToolTip("$ " + fmt_pesos(valores[n]))
                    self.t.setItem(fila, 1 + n, it)
        else:
            self.t.setRowCount(0)
        self.t._vacio.actualizar()

    @staticmethod
    def _negrita():
        f = QFont()
        f.setBold(True)
        return f

    def _tildar_mes(self, fila, columna):
        """Doble clic en un mes: marca o desmarca «recibo hecho» (el verde de la planilla)."""
        if columna < 2 or fila >= len(self._ids):
            return
        a = A.obtener(self._ids[fila])
        mes = f"{self.anio.currentData()}-{columna - 1:02d}"
        vence = A.vence_contrato(a)
        if not a or mes < a["inicio"] or (vence and mes > vence):
            return
        A.set_tilde(a["id"], mes, mes not in A.periodos_tildados(a["id"]))
        self.refrescar()

    def excel(self):
        try:
            abrir_archivo(planilla.generar(self.anio.currentData()))
        except PermissionError:
            QMessageBox.warning(self, config.APP_TITULO, "No se pudo escribir la planilla: ¿está abierta en Excel? "
                                "Cerrala e intentá de nuevo.")
