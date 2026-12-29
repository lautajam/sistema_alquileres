# -*- coding: utf-8 -*-
"""
ui_aumentos.py
--------------
Pestaña Aumentos, el diálogo para aplicar un aumento y el aviso de aumentos al abrir.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu,
                               QMessageBox, QPushButton, QTableWidget, QVBoxLayout, QWidget)

from dominio import alquileres as A
from nucleo import config
from ui.comun import Poblando, aceptar_cancelar, botones, celda, tabla
from ui.maestro import pedir_maestro
from nucleo.utils import (PASOS_REDONDEO, a_float, fmt_decimal, fmt_pesos, mes_actual, periodo_texto, plural, redondear,
                   sumar_meses)
from ui.base import aviso_sin_internet, qdate_a_periodo, selector_mes


class DialogoAumento(QDialog):
    """
    Aumento de un alquiler: muestra el porcentaje del índice y el monto calculado, y deja decidir:
    redondear (unidad, decena, centena o mil; para arriba, abajo o al más cercano) o escribir a mano
    el monto o el porcentaje.
    """

    def __init__(self, parent, fila):
        super().__init__(parent)
        a = fila["alquiler"]
        self.valor = None
        self.base = fila["monto_actual"]
        self.sugerido = fila["monto_nuevo"]
        self._origen = self.sugerido          # monto sin redondear, del que parte cada redondeo
        self.setWindowTitle("Aplicar aumento")
        self.setMinimumWidth(460)
        f = QFormLayout(self)
        aviso_sin_internet(f)
        f.addRow("Alquiler:", QLabel(f"{a['direccion']} — {a['inquilino']}"))
        f.addRow("Aumenta desde:", QLabel(periodo_texto(fila["mes_aumento"]).title()))
        f.addRow("Monto actual:", QLabel("$ " + fmt_pesos(self.base)))
        calc = QLabel(fila["detalle"])
        calc.setWordWrap(True)
        if fila.get("estimado"):
            calc.setStyleSheet("background-color: #78350f; color: #fde68a; padding: 4px; font-weight: bold;")
        f.addRow("Cálculo del índice:", calc)

        self.pct = QLineEdit()
        self.monto = QLineEdit()
        f.addRow("Aumento (%):", self.pct)
        f.addRow("Monto nuevo ($):", self.monto)
        if self.sugerido:
            self._poner_monto(self.sugerido)
            if fila.get("estimado"):
                f.addRow(QLabel("Es un monto estimado: cuando se publique el IPC puede cambiar unos pesos. "
                                "Podés ajustarlo a mano o esperar el dato oficial."))
        else:
            f.addRow(QLabel("Todavía no está publicado el dato del índice. Escribí el % o el monto a mano."))

        fila_red = QHBoxLayout()
        self.paso = QComboBox()
        self.paso.addItems(list(PASOS_REDONDEO))
        self.paso.setCurrentText("Mil")
        fila_red.addWidget(self.paso)
        botones(fila_red, (("▲ Para arriba", lambda: self._redondear("arriba")),
                           ("▼ Para abajo", lambda: self._redondear("abajo")),
                           ("Más cercano", lambda: self._redondear("cercano"))))
        f.addRow("Redondear a:", fila_red)
        if self.sugerido:
            b = QPushButton("Volver al monto calculado")
            b.clicked.connect(lambda: self._poner_monto(self.sugerido))
            f.addRow("", b)

        self.pct.textEdited.connect(self._pct_editado)
        self.monto.textEdited.connect(self._monto_editado)
        aceptar_cancelar(f, self._ok, self.reject)

    def _poner_monto(self, monto, es_origen=True):
        if es_origen:
            self._origen = monto
        self.monto.setText(fmt_pesos(monto))
        self.pct.setText(f"{(monto / self.base - 1) * 100:.2f}".replace(".", ","))

    def _pct_editado(self, texto):
        try:
            self._origen = round(self.base * (1 + a_float(texto) / 100), 2)
            self.monto.setText(fmt_pesos(self._origen))
        except ValueError:
            pass

    def _monto_editado(self, texto):
        try:
            self._origen = a_float(texto)
            self.pct.setText(f"{(self._origen / self.base - 1) * 100:.2f}".replace(".", ","))
        except ValueError:
            pass

    def _redondear(self, modo):
        if not self._origen:
            return QMessageBox.information(self, config.APP_TITULO, "Primero hace falta un monto para redondear.")
        self._poner_monto(redondear(self._origen, PASOS_REDONDEO[self.paso.currentText()], modo), es_origen=False)

    def _ok(self):
        try:
            v = a_float(self.monto.text())
            if v <= 0:
                raise ValueError
        except ValueError:
            return QMessageBox.warning(self, config.APP_TITULO, "El monto no es válido.")
        self.valor = v
        self.accept()


class PestanaAumentos(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.filas = []
        lay = QVBoxLayout(self)
        barra = QHBoxLayout()
        barra.addWidget(QLabel("Mes:"))
        # lo más lejos que se puede mirar es el mes que viene
        self.mes = selector_mes(maximo=sumar_meses(mes_actual(), 1))
        self.mes.dateChanged.connect(self.refrescar)
        barra.addWidget(self.mes)
        botones(barra, (("Aplicar aumento", self.aplicar), ("Deshacer último aumento", self.deshacer),
                        ("Actualizar índices", app.actualizar_indices)), primario=("Aplicar aumento",))
        barra.addStretch(1)
        lay.addLayout(barra)
        self.info = QLabel()
        lay.addWidget(self.info)
        self.t = tabla(["Dirección", "Inquilino", "Índice", "Aumenta desde", "Base", "Monto actual", "Aumento %",
                        "Monto nuevo", "Estado"], estirar=(0, 1), vacio="No hay aumentos para este mes.")
        self.t.horizontalHeader().setSortIndicator(3, Qt.AscendingOrder)
        self.t.doubleClicked.connect(lambda *_: self.aplicar())
        self.t.setContextMenuPolicy(Qt.CustomContextMenu)
        self.t.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.t)

    def _menu(self, pos):
        fila = self.t.rowAt(pos.y())
        if fila < 0:
            return
        self.t.selectRow(fila)
        m = QMenu(self)
        m.addAction("Aplicar aumento", self.aplicar)
        m.addAction("Deshacer último aumento", self.deshacer)
        m.exec(self.t.viewport().mapToGlobal(pos))

    def _fila(self):
        """La fila de datos del renglón elegido (o None)."""
        r = self.t.currentRow()
        it = self.t.item(r, 0) if r >= 0 else None
        return self.filas[it.data(Qt.UserRole)] if it is not None else None

    def refrescar(self):
        mes = qdate_a_periodo(self.mes.date())
        pendientes = A.aumentos_del_mes(mes)
        aplicados = [dict(f, aplicado=True) for f in A.aumentos_aplicados(mes)]
        self.filas = pendientes + aplicados
        with Poblando(self.t) as t:
            t.setRowCount(len(self.filas))
            for i, f in enumerate(self.filas):
                a = f["alquiler"]
                if f.get("aplicado"):
                    pct = (f["monto_nuevo"] / f["monto_anterior"] - 1) * 100
                    estado, color = "Aplicado ✔", "#c6efce"
                    vals = [a["direccion"], a["inquilino"], a["indice"], periodo_texto(mes).title(), "-",
                            "$ " + fmt_pesos(f["monto_anterior"]), fmt_decimal(pct, 2) + " %",
                            "$ " + fmt_pesos(f["monto_nuevo"]), estado]
                    orden = [a["direccion"].lower(), a["inquilino"].lower(), a["indice"], mes, "", f["monto_anterior"],
                             pct, f["monto_nuevo"], estado]
                else:
                    if f["monto_nuevo"] is None:
                        estado, color = "Falta dato del índice", "#ffeb9c"
                    elif f["estimado"]:
                        estado, color = "ESTIMADO (IPC sin publicar)", "#ffe0b3"
                    elif f["atrasado"]:
                        estado, color = "Atrasado", "#f8cbad"
                    else:
                        estado, color = "Pendiente", None
                    ap = "≈ " if f["estimado"] else ""
                    pct = (f["factor"] - 1) * 100 if f["factor"] else None
                    vals = [a["direccion"], a["inquilino"], a["indice"], periodo_texto(f["mes_aumento"]).title(),
                            periodo_texto(f["base_mes"]).title(), "$ " + fmt_pesos(f["monto_actual"]),
                            ap + fmt_decimal(pct, 2) + " %" if pct is not None else "-",
                            ap + "$ " + fmt_pesos(f["monto_nuevo"]) if f["monto_nuevo"] else "-", estado]
                    orden = [a["direccion"].lower(), a["inquilino"].lower(), a["indice"], f["mes_aumento"], f["base_mes"],
                             f["monto_actual"], pct if pct is not None else -999, f["monto_nuevo"] or 0, estado]
                for j, v in enumerate(vals):
                    t.setItem(i, j, celda(v, derecha=j in (5, 6, 7), color=color, orden=orden[j]))
                t.item(i, 0).setData(Qt.UserRole, i)
        del_mes = sum(1 for f in pendientes if f["mes_aumento"] == mes)
        atrasados = len(pendientes) - del_mes
        texto = f"{plural(del_mes, 'aumento')} por aplicar en {periodo_texto(mes).title()}"
        if atrasados:
            texto += f" · {plural(atrasados, 'atrasado')}"
        if aplicados:
            texto += f" · {plural(len(aplicados), 'aplicado')} en este mes"
        self.info.setText(texto + ".")

    def aplicar(self):
        f = self._fila()
        if f is None:
            return QMessageBox.information(self, config.APP_TITULO, "Elegí un aumento de la lista.")
        if f.get("aplicado"):
            return QMessageBox.information(self, config.APP_TITULO, "Ese aumento ya está aplicado. Si te equivocaste, "
                                           "usá «Deshacer último aumento».")
        if not pedir_maestro(self, "aplicar un aumento"):
            return
        d = DialogoAumento(self, f)
        if d.exec() == QDialog.Accepted:
            A.aplicar_aumento(f["alquiler"]["id"], f["mes_aumento"], d.valor)
            self.app.refrescar()

    def deshacer(self):
        """Si hay un aumento ya aplicado elegido, se deshace ese; si no, se elige entre los aplicados."""
        f = self._fila()
        if f is not None and f.get("aplicado"):
            a, aj = f["alquiler"], A.ajustes(f["alquiler"]["id"])
            if not aj or aj[-1]["mes"] != f["mes_aumento"]:
                return QMessageBox.information(self, config.APP_TITULO, "Ese no es el último aumento de este alquiler: "
                                               "primero hay que deshacer los posteriores (los ves en «Historial de "
                                               "aumentos», pestaña Alquileres).")
            return self._deshacer_de(a, aj[-1])
        candidatos = A.alquileres_con_aumentos()
        if not candidatos:
            return QMessageBox.information(self, config.APP_TITULO, "Todavía no aplicaste ningún aumento.")
        etiquetas = [f"{a['direccion']} — {a['inquilino']}: aumento de {periodo_texto(aj['mes']).title()} "
                     f"($ {fmt_pesos(aj['monto'])})" for a, aj in candidatos]
        ids = [a["id"] for a, _ in candidatos]
        inicial = ids.index(f["alquiler"]["id"]) if f is not None and f["alquiler"]["id"] in ids else 0
        elegido, ok = QInputDialog.getItem(self, "Deshacer aumento", "¿Qué aumento querés deshacer?",
                                           etiquetas, inicial, False)
        if ok:
            a, aj = candidatos[etiquetas.index(elegido)]
            self._deshacer_de(a, aj)

    def _deshacer_de(self, a, aj):
        if not pedir_maestro(self, "deshacer un aumento"):
            return
        if QMessageBox.question(self, config.APP_TITULO, f"¿Deshacer el aumento de {periodo_texto(aj['mes']).title()} "
                                f"($ {fmt_pesos(aj['monto'])}) de {a['direccion']}?") == QMessageBox.Yes:
            A.deshacer_ultimo_aumento(a["id"])
            self.app.refrescar()


class DialogoAvisoAumentos(QDialog):
    """Aviso al abrir la app: alquileres que todavía no se atendieron y aumentan este mes (o están atrasados)."""

    def __init__(self, parent, filas):
        super().__init__(parent)
        self.ir_a_aumentos = False
        n = len(filas)
        self.setWindowTitle("Aumentos del mes")
        self.setMinimumWidth(1050)
        lay = QVBoxLayout(self)
        titulo = QLabel(f"HAY {n} ALQUILER{'ES' if n != 1 else ''} POR AUMENTAR ESTE MES")
        titulo.setStyleSheet("font-size: 16pt; font-weight: bold;")
        lay.addWidget(titulo)
        t = tabla(["Dirección", "Inquilino", "Índice", "Monto actual", "Con aumento (sin redondear)", "Aumento", "Estado"],
                  estirar=(0, 1))
        t.setSortingEnabled(False)
        t.horizontalHeader().setSortIndicatorShown(False)
        t.setFocusPolicy(Qt.NoFocus)
        t.setRowCount(n)
        for i, f in enumerate(filas):
            a = f["alquiler"]
            actual = "$ " + fmt_pesos(f["monto_actual"])
            if f["monto_nuevo"] is None:
                nuevo, pct, color = "falta el dato del índice", "-", "#ffeb9c"
            else:
                ap = "≈ " if f["estimado"] else ""
                nuevo = f"{ap}$ {fmt_pesos(f['monto_nuevo'])}"
                pct = f"{ap}+{fmt_decimal((f['factor'] - 1) * 100, 2)} %"
                color = "#ffe0b3" if f["estimado"] else None
            estado = []
            if f["monto_nuevo"] is None:
                estado.append("sin dato")
            if f["estimado"]:
                estado.append("estimado")
            if f["atrasado"]:
                estado.append(f"atrasado desde {periodo_texto(f['mes_aumento']).title()}")
            vals = (a["direccion"], a["inquilino"], a["indice"], actual, nuevo, pct, " · ".join(estado) or "Este mes")
            for j, v in enumerate(vals):
                t.setItem(i, j, celda(v, derecha=j in (3, 4, 5), color=color))
        t.setSelectionMode(QTableWidget.NoSelection)
        t.setMinimumHeight(min(400, 60 + 32 * n))
        lay.addWidget(t)
        fila = QHBoxLayout()
        fila.addStretch(1)
        ir = QPushButton("Ir a Aumentos")
        ir.setObjectName("botonPrimario")
        ir.setDefault(True)
        ir.clicked.connect(self._ir)
        cerrar = QPushButton("Cerrar")
        cerrar.clicked.connect(self.reject)
        fila.addWidget(ir)
        fila.addWidget(cerrar)
        lay.addLayout(fila)

    def _ir(self):
        self.ir_a_aumentos = True
        self.accept()
