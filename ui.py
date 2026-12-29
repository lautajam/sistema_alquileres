# -*- coding: utf-8 -*-
"""
ui.py
-----
Interfaz gráfica (PySide6). Ventana principal con las pestañas Alquileres, Aumentos, Planilla,
Índices y Recibos, y los diálogos de alta/edición, recibo, aumento y datos de la inmobiliaria.
"""

import logging
import os
import re
from datetime import date

from PySide6.QtCore import QDate, QThread, Qt, Signal
from PySide6.QtGui import QAction, QColor
from PySide6.QtWidgets import (QApplication, QProgressBar, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
                               QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
                               QLineEdit, QMainWindow, QMessageBox, QPushButton, QSpinBox, QTableWidget,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

import alquileres as A
import backup
import config
import indices
import maestro
import pdf_generator
import planilla
import recibo
from utils import PASOS_REDONDEO, a_float, fmt_pesos, mes_actual, periodo_texto, redondear

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def qdate_a_periodo(qd):
    return f"{qd.year():04d}-{qd.month():02d}"


def periodo_a_qdate(periodo):
    return QDate(int(periodo[:4]), int(periodo[5:7]), 1)


def selector_mes(periodo=None):
    w = QDateEdit(periodo_a_qdate(periodo or mes_actual()))
    w.setDisplayFormat("MM/yyyy")
    w.setCalendarPopup(True)
    return w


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


# ---------------------------------------------------------------------------
# Contraseña maestra
# ---------------------------------------------------------------------------

class DialogoCrearMaestro(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Crear contraseña maestra")
        f = QFormLayout(self)
        aviso_sin_internet(f)
        f.addRow(QLabel("Protege las altas, ediciones y borrados. Se pide una vez por sesión."))
        self.pw = QLineEdit(); self.pw.setEchoMode(QLineEdit.Password)
        self.pw2 = QLineEdit(); self.pw2.setEchoMode(QLineEdit.Password)
        self.pregunta = QLineEdit(); self.respuesta = QLineEdit()
        f.addRow("Contraseña:", self.pw)
        f.addRow("Repetir:", self.pw2)
        f.addRow("Pregunta de seguridad:", self.pregunta)
        f.addRow("Respuesta:", self.respuesta)
        aceptar_cancelar(f, self._ok, self.reject)

    def _ok(self):
        if self.pw.text() != self.pw2.text():
            return QMessageBox.warning(self, config.APP_TITULO, "Las contraseñas no coinciden.")
        try:
            maestro.crear(self.pw.text(), self.pregunta.text(), self.respuesta.text())
        except ValueError as e:
            return QMessageBox.warning(self, config.APP_TITULO, str(e))
        self.accept()


def pedir_maestro(parent, motivo):
    """True si se puede seguir: la sesión ya está desbloqueada, o se ingresó bien la contraseña maestra."""
    if maestro.esta_activo():
        return True
    if not maestro.existe():
        if DialogoCrearMaestro(parent).exec() != QDialog.Accepted:
            return False
        maestro.activar()
        return True
    for _ in range(3):
        texto, ok = QInputDialog.getText(parent, "Contraseña maestra", f"Ingresá la contraseña maestra\n({motivo}):",
                                         QLineEdit.Password)
        if not ok:
            return False
        if maestro.verificar_password(texto, motivo):
            maestro.activar()
            return True
        QMessageBox.warning(parent, config.APP_TITULO, "Contraseña incorrecta.")
    return False


# ---------------------------------------------------------------------------
# Diálogos
# ---------------------------------------------------------------------------

class DialogoAlquiler(QDialog):
    """Alta y edición de un alquiler."""

    def __init__(self, parent=None, alquiler=None):
        super().__init__(parent)
        self.setWindowTitle("Editar alquiler" if alquiler else "Nuevo alquiler")
        self.setMinimumWidth(460)
        a = alquiler or {}
        f = QFormLayout(self)
        aviso_sin_internet(f)
        self.direccion = QLineEdit(a.get("direccion", ""))
        self.inquilino = QLineEdit(a.get("inquilino", ""))
        self.propietario = QLineEdit(a.get("propietario", ""))
        self.inicio = selector_mes(a.get("inicio"))
        self.monto = QLineEdit(fmt_pesos(a["monto_inicial"]) if a else "")
        self.monto.setPlaceholderText("Ej: 1.000.000")
        self.periodo = QSpinBox()
        self.periodo.setRange(1, 60)
        self.periodo.setValue(a.get("periodo_meses", 12))
        self.periodo.setSuffix(" meses")
        self.indice = QComboBox()
        self.indice.addItems(indices.NOMBRES)
        self.indice.setCurrentText(a.get("indice", "ICL"))
        self.indice.setToolTip(indices.INDICES[self.indice.currentText()]["desc"])
        self.indice.currentTextChanged.connect(lambda n: self.indice.setToolTip(indices.INDICES[n]["desc"]))
        self.duracion = QSpinBox()
        self.duracion.setRange(0, 240)
        self.duracion.setValue(a.get("duracion_meses", 0))
        self.duracion.setSpecialValueText("Sin dato")
        self.duracion.setSuffix(" meses")
        self.notas = QLineEdit(a.get("notas", ""))
        f.addRow("Dirección de la propiedad:", self.direccion)
        f.addRow("Inquilino:", self.inquilino)
        f.addRow("Propietario:", self.propietario)
        f.addRow("Mes de arranque:", self.inicio)
        f.addRow("Valor inicial ($):", self.monto)
        f.addRow("Se actualiza cada:", self.periodo)
        f.addRow("Índice de actualización:", self.indice)
        f.addRow("Duración del contrato:", self.duracion)
        f.addRow("Notas:", self.notas)
        if alquiler:
            f.addRow(QLabel("Cambiar el valor inicial o el arranque no modifica los aumentos ya aplicados."))
        aceptar_cancelar(f, self._ok, self.reject)
        self.datos = None

    def _ok(self):
        try:
            monto = a_float(self.monto.text())
        except ValueError:
            return QMessageBox.warning(self, config.APP_TITULO, "El valor inicial no es un número válido.")
        d = dict(direccion=self.direccion.text().strip(), inquilino=self.inquilino.text().strip(),
                 propietario=self.propietario.text().strip(), inicio=qdate_a_periodo(self.inicio.date()),
                 monto_inicial=monto, periodo_meses=self.periodo.value(), indice=self.indice.currentText(),
                 duracion_meses=self.duracion.value(), notas=self.notas.text().strip())
        try:
            A._validar(d)
        except ValueError as e:
            return QMessageBox.warning(self, config.APP_TITULO, str(e))
        self.datos = d
        self.accept()


class DialogoRecibo(QDialog):
    """Datos para emitir el recibo de un alquiler."""

    def __init__(self, parent, alquiler, periodo=None):
        super().__init__(parent)
        self.alquiler = alquiler
        self.resultado = None
        self.setWindowTitle("Generar recibo")
        self.setMinimumWidth(440)
        f = QFormLayout(self)
        aviso_sin_internet(f)
        f.addRow("Alquiler:", QLabel(f"{alquiler['direccion']} — {alquiler['inquilino']}"))
        self.mes = selector_mes(periodo)
        self.importe = QLineEdit()
        self.recibi = QLineEdit(alquiler["inquilino"])
        self.sin_inmo = QCheckBox("Sin datos de la inmobiliaria (recibo común)")
        f.addRow("Mes que se cobra:", self.mes)
        f.addRow("Importe ($):", self.importe)
        f.addRow("Recibí de:", self.recibi)
        f.addRow("", self.sin_inmo)
        aceptar_cancelar(f, self._ok, self.reject)
        self.mes.dateChanged.connect(self._mes_cambio)
        self._mes_cambio()

    def _mes_cambio(self):
        self.importe.setText(fmt_pesos(A.monto_en(self.alquiler, qdate_a_periodo(self.mes.date()))))

    def _ok(self):
        try:
            imp = a_float(self.importe.text())
            if imp <= 0:
                raise ValueError
        except ValueError:
            return QMessageBox.warning(self, config.APP_TITULO, "El importe no es válido.")
        self.resultado = dict(periodo=qdate_a_periodo(self.mes.date()), importe=imp,
                              recibi_de=self.recibi.text().strip(), con_inmo=not self.sin_inmo.isChecked())
        self.accept()


class DialogoInmobiliaria(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Datos de la inmobiliaria")
        self.setMinimumWidth(440)
        d = A.get_inmobiliaria()
        f = QFormLayout(self)
        aviso_sin_internet(f)
        self.campos = {}
        for clave, etiqueta in (("nombre", "Nombre"), ("subtitulo", "Subtítulo"), ("localidad", "Localidad (para la fecha)"),
                                ("direccion", "Dirección"), ("telefono", "Teléfono"), ("email", "Email")):
            self.campos[clave] = QLineEdit(d.get(clave, ""))
            f.addRow(etiqueta + ":", self.campos[clave])
        fila = QHBoxLayout()
        self.lbl_logo = QLabel()
        fila.addWidget(self.lbl_logo, 1)
        botones(fila, (("Elegir logo...", self._logo), ("Quitar", self._quitar_logo)))
        f.addRow("Logo:", fila)
        self._estado_logo()
        aceptar_cancelar(f, self._ok, self.reject)

    def _estado_logo(self):
        self.lbl_logo.setText("Cargado" if os.path.isfile(config.LOGO_PNG) else "Sin logo")

    def _logo(self):
        ruta, _ = QFileDialog.getOpenFileName(self, "Elegir logo", "", "Imágenes (*.png *.jpg *.jpeg)")
        if ruta:
            from PIL import Image
            os.makedirs(config.CONFIG_DIR, exist_ok=True)
            Image.open(ruta).convert("RGBA").save(config.LOGO_PNG)
            self._estado_logo()

    def _quitar_logo(self):
        if os.path.isfile(config.LOGO_PNG):
            os.remove(config.LOGO_PNG)
        self._estado_logo()

    def _ok(self):
        A.save_inmobiliaria({c: w.text() for c, w in self.campos.items()})
        self.accept()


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
        f.addRow("Cálculo del índice:", QLabel(fila["detalle"]))

        self.pct = QLineEdit()
        self.monto = QLineEdit()
        f.addRow("Aumento (%):", self.pct)
        f.addRow("Monto nuevo ($):", self.monto)
        if self.sugerido:
            self._poner_monto(self.sugerido)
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


# ---------------------------------------------------------------------------
# Pestañas
# ---------------------------------------------------------------------------

class PestanaAlquileres(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        barra = QHBoxLayout()
        botones(barra, (("Nuevo", self.nuevo), ("Editar", self.editar), ("Eliminar", self.eliminar),
                        ("Generar recibo", self.generar_recibo)))
        barra.addStretch(1)
        lay.addLayout(barra)
        self.t = tabla(["Dirección", "Inquilino", "Propietario", "Arranque", "Valor inicial", "Cada", "Índice",
                        "Monto actual", "Próx. aumento", "Vence contrato"])
        self.t.doubleClicked.connect(lambda *_: self.editar())
        lay.addWidget(self.t)

    def refrescar(self):
        hoy = mes_actual()
        datos = A.listar()
        self.t.setRowCount(len(datos))
        for i, a in enumerate(datos):
            prox = A.proximo_aumento(a)
            vence = A.vence_contrato(a)
            vals = [a["direccion"], a["inquilino"], a["propietario"], periodo_texto(a["inicio"]).title(),
                    "$ " + fmt_pesos(a["monto_inicial"]), f"{a['periodo_meses']} m.", a["indice"],
                    "$ " + fmt_pesos(A.monto_en(a, hoy)), periodo_texto(prox).title(),
                    periodo_texto(vence).title() if vence else "-"]
            color = "#fff2cc" if prox <= hoy else None
            for j, v in enumerate(vals):
                self.t.setItem(i, j, celda(v, derecha=j in (4, 7), color=color))
            self.t.item(i, 0).setData(Qt.UserRole, a["id"])

    def seleccionado(self):
        r = self.t.currentRow()
        if r < 0:
            QMessageBox.information(self, config.APP_TITULO, "Elegí un alquiler de la lista.")
            return None
        return A.obtener(self.t.item(r, 0).data(Qt.UserRole))

    def nuevo(self):
        if not pedir_maestro(self, "cargar un alquiler"):
            return
        d = DialogoAlquiler(self)
        if d.exec() == QDialog.Accepted:
            A.crear(**d.datos)
            self.app.refrescar()

    def editar(self):
        a = self.seleccionado()
        if not a or not pedir_maestro(self, "editar un alquiler"):
            return
        d = DialogoAlquiler(self, a)
        if d.exec() == QDialog.Accepted:
            A.actualizar(a["id"], **d.datos)
            self.app.refrescar()

    def eliminar(self):
        a = self.seleccionado()
        if not a or not pedir_maestro(self, "eliminar un alquiler"):
            return
        if QMessageBox.question(self, config.APP_TITULO, f"¿Eliminar el alquiler de {a['direccion']}?\n"
                                "Se borran también sus aumentos. Los recibos ya emitidos se conservan.") == QMessageBox.Yes:
            A.eliminar(a["id"])
            self.app.refrescar()

    def generar_recibo(self):
        a = self.seleccionado()
        if a:
            self.app.emitir_recibo(a)


class PestanaAumentos(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.filas = []
        lay = QVBoxLayout(self)
        barra = QHBoxLayout()
        barra.addWidget(QLabel("Mes:"))
        self.mes = selector_mes()
        self.mes.dateChanged.connect(self.refrescar)
        barra.addWidget(self.mes)
        botones(barra, (("Aplicar aumento", self.aplicar), ("Deshacer último aumento", self.deshacer),
                        ("Actualizar índices", app.actualizar_indices)))
        barra.addStretch(1)
        lay.addLayout(barra)
        self.info = QLabel()
        lay.addWidget(self.info)
        self.t = tabla(["Dirección", "Inquilino", "Índice", "Aumenta desde", "Base", "Monto actual", "Aumento %",
                        "Monto nuevo", "Estado"])
        lay.addWidget(self.t)

    def refrescar(self):
        mes = qdate_a_periodo(self.mes.date())
        self.filas = A.aumentos_del_mes(mes)
        self.t.setRowCount(len(self.filas))
        for i, f in enumerate(self.filas):
            a = f["alquiler"]
            if f["monto_nuevo"] is None:
                estado, color = "Falta dato del índice", "#ffeb9c"
            elif f["atrasado"]:
                estado, color = "Atrasado", "#f8cbad"
            else:
                estado, color = "Pendiente", None
            vals = [a["direccion"], a["inquilino"], a["indice"], periodo_texto(f["mes_aumento"]).title(),
                    periodo_texto(f["base_mes"]).title(), "$ " + fmt_pesos(f["monto_actual"]),
                    f"{(f['factor'] - 1) * 100:.2f} %".replace(".", ",") if f["factor"] else "-",
                    "$ " + fmt_pesos(f["monto_nuevo"]) if f["monto_nuevo"] else "-", estado]
            for j, v in enumerate(vals):
                self.t.setItem(i, j, celda(v, derecha=j in (5, 6, 7), color=color))
        del_mes = sum(1 for f in self.filas if f["mes_aumento"] == mes)
        extra = f" y {len(self.filas) - del_mes} atrasado(s)." if len(self.filas) > del_mes else "."
        self.info.setText(f"{del_mes} aumento(s) corresponden a {periodo_texto(mes).title()}{extra}")

    def aplicar(self):
        r = self.t.currentRow()
        if r < 0:
            return QMessageBox.information(self, config.APP_TITULO, "Elegí un aumento de la lista.")
        if not pedir_maestro(self, "aplicar un aumento"):
            return
        f = self.filas[r]
        d = DialogoAumento(self, f)
        if d.exec() == QDialog.Accepted:
            A.aplicar_aumento(f["alquiler"]["id"], f["mes_aumento"], d.valor)
            self.app.refrescar()

    def deshacer(self):
        r = self.t.currentRow()
        if r < 0:
            return QMessageBox.information(self, config.APP_TITULO, "Elegí un alquiler de la lista.")
        a = self.filas[r]["alquiler"]
        aj = A.ajustes(a["id"])
        if not aj:
            return QMessageBox.information(self, config.APP_TITULO, "Ese alquiler no tiene aumentos aplicados.")
        if not pedir_maestro(self, "deshacer un aumento"):
            return
        if QMessageBox.question(self, config.APP_TITULO, f"¿Deshacer el aumento de {periodo_texto(aj[-1]['mes']).title()} "
                                f"($ {fmt_pesos(aj[-1]['monto'])}) de {a['direccion']}?") == QMessageBox.Yes:
            A.deshacer_ultimo_aumento(a["id"])
            self.app.refrescar()


class PestanaPlanilla(QWidget):
    def __init__(self, app):
        super().__init__()
        lay = QVBoxLayout(self)
        barra = QHBoxLayout()
        barra.addWidget(QLabel("Año:"))
        self.anio = QSpinBox()
        self.anio.setRange(2000, 2100)
        self.anio.setValue(date.today().year)
        self.anio.valueChanged.connect(self.refrescar)
        barra.addWidget(self.anio)
        botones(barra, (("Generar y abrir Excel", self.excel),))
        barra.addWidget(QLabel("Verde: recibo emitido."))
        barra.addStretch(1)
        lay.addLayout(barra)
        self.t = tabla(["Dirección", "Inquilino"] + [m[:3].title() for m in config.MESES_ES])
        lay.addWidget(self.t)

    def refrescar(self):
        anio = self.anio.value()
        datos = A.listar()
        self.t.setRowCount(len(datos))
        for i, a in enumerate(datos):
            self.t.setItem(i, 0, celda(a["direccion"]))
            self.t.setItem(i, 1, celda(a["inquilino"]))
            pagados = {r["periodo"] for r in A.recibos(a["id"])}
            vence = A.vence_contrato(a)
            for n in range(1, 13):
                mes = f"{anio}-{n:02d}"
                if mes < a["inicio"] or (vence and mes > vence):
                    self.t.setItem(i, 1 + n, celda(""))
                else:
                    self.t.setItem(i, 1 + n, celda(fmt_pesos(A.monto_en(a, mes)), True,
                                                   "#c6efce" if mes in pagados else None))

    def excel(self):
        try:
            abrir_archivo(planilla.generar(self.anio.value()))
        except PermissionError:
            QMessageBox.warning(self, config.APP_TITULO, "No se pudo escribir la planilla: ¿está abierta en Excel? "
                                "Cerrala e intentá de nuevo.")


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
                        ("Borrar valor", self.borrar)))
        barra.addStretch(1)
        lay.addLayout(barra)
        self.info = QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        self.t = tabla(["Mes", "Valor", "Origen"])
        lay.addWidget(self.t)

    def refrescar(self):
        n = self.combo.currentText()
        cfg = indices.INDICES[n]
        manual = " Se carga a mano: no hay fuente automática." if cfg["fuente"] == "manual" else ""
        self.info.setText(f"{cfg['desc']}. Último mes cargado: {indices.ultimo_mes(n) or 'ninguno'}.{manual}")
        datos = indices.valores(n)[::-1]
        self.t.setRowCount(len(datos))
        for i, (mes, valor, origen) in enumerate(datos):
            self.t.setItem(i, 0, celda(periodo_texto(mes).title()))
            self.t.setItem(i, 1, celda(f"{valor:,.4f}", True))
            self.t.setItem(i, 2, celda("Manual" if origen == "manual" else "Descargado"))
            self.t.item(i, 0).setData(Qt.UserRole, mes)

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
        if r < 0 or not pedir_maestro(self, "borrar un valor de índice"):
            return
        indices.borrar_valor(self.combo.currentText(), self.t.item(r, 0).data(Qt.UserRole))
        self.app.refrescar()


class PestanaRecibos(QWidget):
    def __init__(self, app):
        super().__init__()
        self.datos = []
        lay = QVBoxLayout(self)
        barra = QHBoxLayout()
        botones(barra, (("Abrir PDF", self.abrir), ("Recibo en blanco", app.recibo_en_blanco)))
        barra.itemAt(1).widget().setToolTip("Recibo común: sin datos de la inmobiliaria ni del alquiler, para completar a mano.")
        barra.addStretch(1)
        lay.addLayout(barra)
        self.t = tabla(["N°", "Fecha", "Período", "Dirección", "Inquilino", "Importe"])
        self.t.doubleClicked.connect(lambda *_: self.abrir())
        lay.addWidget(self.t)

    def refrescar(self):
        self.datos = A.recibos()
        self.t.setRowCount(len(self.datos))
        for i, r in enumerate(self.datos):
            vals = [r["numero"], r["fecha"], periodo_texto(r["periodo"]).title(), r["direccion"], r["inquilino"],
                    "$ " + fmt_pesos(r["importe"])]
            for j, v in enumerate(vals):
                self.t.setItem(i, j, celda(v, derecha=j == 5))

    def abrir(self):
        r = self.t.currentRow()
        if r < 0:
            return
        ruta = self.datos[r]["archivo"]
        if ruta and os.path.isfile(ruta):
            abrir_archivo(ruta)
        else:
            QMessageBox.information(self, config.APP_TITULO, "El PDF de este recibo ya no está en la carpeta recibos/.")


# ---------------------------------------------------------------------------
# Ventana principal
# ---------------------------------------------------------------------------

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

    def avanzar(self, hecho, nombre):
        self.barra.setValue(hecho)
        self.texto.setText(f"Descargando {nombre}..." if nombre else "Terminando...")

    def reject(self):          # no se cierra con Esc: dura unos segundos
        pass


class App(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{config.APP_TITULO} {config.APP_VERSION}")
        self.resize(1200, 700)
        self.tabs = QTabWidget()
        self.t_alq = PestanaAlquileres(self)
        self.t_aum = PestanaAumentos(self)
        self.t_pla = PestanaPlanilla(self)
        self.t_ind = PestanaIndices(self)
        self.t_rec = PestanaRecibos(self)
        for w, nombre in ((self.t_alq, "Alquileres"), (self.t_aum, "Aumentos"), (self.t_pla, "Planilla"),
                          (self.t_ind, "Índices"), (self.t_rec, "Recibos")):
            self.tabs.addTab(w, nombre)
        centro = QWidget()
        cl = QVBoxLayout(centro)
        cl.setContentsMargins(0, 0, 0, 0)
        self.aviso = QWidget()
        self.aviso.setStyleSheet(_ESTILO_AVISO)
        al = QHBoxLayout(self.aviso)
        self.aviso_texto = QLabel()
        self.aviso_texto.setWordWrap(True)
        self.aviso_texto.setStyleSheet("background: transparent;")
        al.addWidget(self.aviso_texto, 1)
        reint = QPushButton("Reintentar")
        reint.clicked.connect(lambda: self.sincronizar_indices(manual=True))
        al.addWidget(reint)
        self.aviso.hide()
        cl.addWidget(self.aviso)
        cl.addWidget(self.tabs)
        self.setCentralWidget(centro)
        self._menu()
        self.refrescar()
        self._sincronizacion_al_abrir()

    def _sincronizacion_al_abrir(self):
        """
        La primera vez que se abre el programa en el mes baja los índices y borra el mes que ya no va. Si esa
        descarga falló (sin internet) se reintenta en la próxima apertura; también se reintenta si a algún
        aumento le falta el dato del índice (ej. el IPC del mes todavía no estaba publicado).
        """
        del_mes = A.get_preferencia("indices_mes") == mes_actual()
        faltan_datos = any(f["monto_nuevo"] is None for f in A.aumentos_del_mes(mes_actual()))
        if not del_mes or faltan_datos:
            self.sincronizar_indices()

    def sincronizar_indices(self, manual=False):
        if getattr(self, "_hilo", None) and self._hilo.isRunning():
            return
        self._prog = DialogoProgreso(self, len(indices.INDICES))
        self._prog.show()
        self._hilo = HiloIndices(self)
        self._hilo.progreso.connect(self._prog.avanzar)
        self._hilo.terminado.connect(lambda res: self._sync_lista(res, manual))
        self._hilo.start()

    def _sync_lista(self, res, manual):
        self._prog.done(QDialog.Accepted)
        errores = [n for n, r in res.items() if not isinstance(r, int)]
        if errores:
            ESTADO["error"] = ("SIN CONEXIÓN A INTERNET: no se pudo actualizar " + ", ".join(errores) +
                               ". Los aumentos pueden estar desactualizados o incompletos.")
        else:
            ESTADO["error"] = ""
            A.set_preferencia("indices_mes", mes_actual())
        self.aviso_texto.setText(ESTADO["error"])
        self.aviso.setVisible(bool(ESTADO["error"]))
        self.refrescar()
        if not errores:
            self.statusBar().showMessage("Índices actualizados.", 6000)

    def _menu(self):
        m = self.menuBar().addMenu("Archivo")
        for texto, fn in (("Datos de la inmobiliaria...", self.config_inmo), ("Crear backup ahora", self.hacer_backup),
                          ("Restaurar backup...", self.restaurar_backup),
                          ("Abrir carpeta de recibos", self.abrir_recibos), ("Bloquear control maestro", self.bloquear)):
            a = QAction(texto, self)
            a.triggered.connect(fn)
            m.addAction(a)

    def refrescar(self):
        for w in (self.t_alq, self.t_aum, self.t_pla, self.t_ind, self.t_rec):
            w.refrescar()
        n = len(A.aumentos_del_mes(mes_actual()))
        self.tabs.setTabText(1, f"Aumentos ({n})" if n else "Aumentos")
        if n:
            self.statusBar().showMessage(f"Hay {n} aumento(s) este mes o atrasados: mirá la pestaña Aumentos.")

    def actualizar_indices(self):
        self.sincronizar_indices(manual=True)

    # --- recibos ---

    @staticmethod
    def _ruta_pdf(numero, periodo, nombre):
        seguro = re.sub(r"[^A-Za-z0-9]+", "_", nombre).strip("_")[:40] or "recibo"
        return os.path.join(config.RECIBOS_DIR, periodo, f"Recibo_{numero:06d}_{seguro}.pdf")

    def emitir_recibo(self, alquiler):
        d = DialogoRecibo(self, alquiler)
        if d.exec() != QDialog.Accepted:
            return
        r = d.resultado
        previo = A.recibos_del_periodo(r["periodo"]).get(alquiler["id"])
        if previo and QMessageBox.question(
                self, config.APP_TITULO, f"Ya hay un recibo (N° {previo['numero']}) de {periodo_texto(r['periodo']).title()} "
                "para este alquiler. ¿Emitir otro?") != QMessageBox.Yes:
            return
        numero = A.siguiente_numero()
        hoy = date.today()
        datos = recibo.armar_datos(numero=numero, fecha=hoy, inmobiliaria=A.get_inmobiliaria(), alquiler=alquiler,
                                   periodo_texto=periodo_texto(r["periodo"]), importe=r["importe"],
                                   recibi_de=r["recibi_de"], con_datos_inmobiliaria=r["con_inmo"])
        ruta = self._ruta_pdf(numero, r["periodo"], alquiler["direccion"])
        try:
            pdf_generator.generar_pdf_recibo(datos, ruta)
        except Exception as e:
            logger.exception("Error generando el recibo")
            return QMessageBox.critical(self, config.APP_TITULO, f"No se pudo generar el recibo:\n{e}")
        A.registrar_recibo(numero, alquiler["id"], hoy.isoformat(), r["periodo"], alquiler["inquilino"],
                           alquiler["direccion"], r["importe"], ruta)
        self.refrescar()
        abrir_archivo(ruta)

    def recibo_en_blanco(self):
        """Recibo sin ningún dato (ni de la inmobiliaria ni del alquiler), para completar a mano."""
        datos = recibo.armar_datos(numero=None, fecha=None, inmobiliaria={}, con_datos_inmobiliaria=False)
        ruta = os.path.join(config.RECIBOS_DIR, "en_blanco", f"Recibo_en_blanco_{date.today():%Y%m%d}.pdf")
        try:
            pdf_generator.generar_pdf_recibo(datos, ruta)
        except Exception as e:
            return QMessageBox.critical(self, config.APP_TITULO, f"No se pudo generar el recibo:\n{e}")
        abrir_archivo(ruta)

    # --- menú ---

    def config_inmo(self):
        if pedir_maestro(self, "cambiar los datos de la inmobiliaria"):
            DialogoInmobiliaria(self).exec()

    def hacer_backup(self):
        try:
            QMessageBox.information(self, config.APP_TITULO, f"Backup creado:\n{backup.crear()}")
        except Exception as e:
            QMessageBox.critical(self, config.APP_TITULO, f"No se pudo crear el backup:\n{e}")

    def restaurar_backup(self):
        if not pedir_maestro(self, "restaurar un backup"):
            return
        ruta, _ = QFileDialog.getOpenFileName(self, "Elegir backup", config.BACKUPS_DIR, "Backups (*.zip)")
        if not ruta:
            return
        if QMessageBox.question(self, config.APP_TITULO, "Se reemplazan los datos actuales por los del backup "
                                "(antes se guarda una copia de lo actual). ¿Continuar?") != QMessageBox.Yes:
            return
        try:
            backup.restaurar(ruta)
        except Exception as e:
            return QMessageBox.critical(self, config.APP_TITULO, f"No se pudo restaurar:\n{e}")
        self.refrescar()

    def abrir_recibos(self):
        os.makedirs(config.RECIBOS_DIR, exist_ok=True)
        abrir_archivo(config.RECIBOS_DIR)

    def bloquear(self):
        maestro.desactivar()
        self.statusBar().showMessage("Control maestro bloqueado.", 5000)

    def closeEvent(self, ev):
        if getattr(self, "_hilo", None) and self._hilo.isRunning():
            self._hilo.wait(15000)
        try:
            backup.crear(automatico=True)
        except Exception:
            logger.exception("No se pudo crear el backup automático")
        try:
            planilla.generar(date.today().year)
        except Exception:
            logger.warning("No se pudo actualizar la planilla al cerrar (¿abierta en Excel?)")
        super().closeEvent(ev)
