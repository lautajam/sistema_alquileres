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

from PySide6.QtCore import QDate, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QColor, QFont, QPixmap
from PySide6.QtWidgets import (QApplication, QPlainTextEdit, QProgressBar, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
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
import correo
import estilo
from ui_comun import aceptar_cancelar, abrir_archivo, botones, celda, tabla, textos_con_selector
from ui_mail import (DialogoPlantillaMail, DialogoSMTP, VentanaRegistroEnvios,
                     enviar_recibo_ui, enviar_varios_ui)
from ui_maestro import VentanaControlMaestro, pedir_maestro
from utils import PASOS_REDONDEO, a_float, fmt_pesos, mes_actual, periodo_texto, redondear, sumar_meses

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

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
        self.dateChanged.emit(self.date())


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


# ---------------------------------------------------------------------------
# Diálogos
# ---------------------------------------------------------------------------

class DialogoAlquiler(QDialog):
    """Alta y edición de un alquiler: contrato, mails y lo que lleva su recibo."""

    def __init__(self, parent=None, alquiler=None):
        super().__init__(parent)
        self.setWindowTitle("Editar alquiler" if alquiler else "Nuevo alquiler")
        self.setMinimumWidth(520)
        a = alquiler or {}
        raiz = QVBoxLayout(self)
        aviso = QFormLayout()
        aviso_sin_internet(aviso)
        raiz.addLayout(aviso)
        pestanas = QTabWidget()
        raiz.addWidget(pestanas)

        # --- Contrato ---
        c = QWidget(); f = QFormLayout(c)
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
        f.addRow("Notas (internas):", self.notas)
        if alquiler:
            f.addRow(QLabel("Cambiar el valor inicial o el arranque no modifica los aumentos ya aplicados."))
        pestanas.addTab(c, "Contrato")

        # --- Mails ---
        m = QWidget(); fm = QFormLayout(m)
        mails = correo.get_emails(a["id"]) if a else {x: "" for x in correo.CAMPOS_EMAIL}
        self.mail = {x: QLineEdit(mails[x]) for x in correo.CAMPOS_EMAIL}
        fm.addRow(QLabel("El recibo se manda a todos los mails que cargues:"))
        for x, etiqueta in (("inquilino1", "Mail del inquilino:"), ("inquilino2", "Otro mail del inquilino:"),
                            ("propietario1", "Mail del propietario:"), ("propietario2", "Otro mail del propietario:")):
            fm.addRow(etiqueta, self.mail[x])
        pestanas.addTab(m, "Mails")

        # --- Recibo: servicios y texto ---
        r = QWidget(); fr = QFormLayout(r)
        elegidos = set((a.get("servicios") if a else ";".join(A.SERVICIOS_STANDARD)).split(";"))
        fr.addRow(QLabel("Servicios que lleva el recibo de este alquiler (se completan a mano):"))
        self.serv = {}
        fila = QHBoxLayout()
        for n in A.SERVICIOS_STANDARD:
            self.serv[n] = QCheckBox(n)
            self.serv[n].setChecked(n in elegidos)
            fila.addWidget(self.serv[n])
        fr.addRow(fila)
        self.serv_extra = QLineEdit(a.get("servicios_extra", ""))
        self.serv_extra.setPlaceholderText("Ej: Expensas, Cochera (separados por coma)")
        fr.addRow("Otros servicios:", self.serv_extra)
        self.texto_serv = QLineEdit(a.get("texto_servicios", ""))
        self.texto_serv.setPlaceholderText("Ej: Los servicios están a nombre del propietario")
        fr.addRow("Texto si no tiene servicios:", self.texto_serv)
        fr.addRow(QLabel("Textos del recibo de este alquiler (vacío = se usa el de la inmobiliaria, Archivo → Textos del recibo):"))
        self.textos = textos_con_selector(fr, "Texto de:", [(col, titulo, a.get(col, ""))
                                                            for _t, titulo, col, _c in A.TEXTOS_RECIBO], 80)
        fr.addRow(QLabel("Podés usar: {direccion} {inquilino} {propietario} {periodo} {importe}"))
        pestanas.addTab(r, "Recibo")

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        raiz.addWidget(bb)
        self.datos = None
        self.emails = {}

    def _ok(self):
        try:
            monto = a_float(self.monto.text())
        except ValueError:
            return QMessageBox.warning(self, config.APP_TITULO, "El valor inicial no es un número válido.")
        d = dict(direccion=self.direccion.text().strip(), inquilino=self.inquilino.text().strip(),
                 propietario=self.propietario.text().strip(), inicio=qdate_a_periodo(self.inicio.date()),
                 monto_inicial=monto, periodo_meses=self.periodo.value(), indice=self.indice.currentText(),
                 duracion_meses=self.duracion.value(), notas=self.notas.text().strip(),
                 servicios=";".join(n for n, w in self.serv.items() if w.isChecked()),
                 servicios_extra=self.serv_extra.text().strip(), texto_servicios=self.texto_serv.text().strip(),
                 **{col: w.toPlainText().strip() for col, w in self.textos.items()})
        try:
            A._validar(d)
        except ValueError as e:
            return QMessageBox.warning(self, config.APP_TITULO, str(e))
        emails = {c: w.text().strip() for c, w in self.mail.items()}
        malos = [v for v in emails.values() if v and not correo.es_email_valido(v)]
        if malos:
            return QMessageBox.warning(self, config.APP_TITULO, f"'{malos[0]}' no es una dirección de mail válida.")
        self.datos = d
        self.emails = emails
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


class DialogoReciboManual(QDialog):
    """
    Recibo parcialmente en blanco: se carga solo lo que se quiere y lo que queda vacío sale como una línea para
    completar a mano. Opcionalmente arranca con los datos de un alquiler (que después se pueden cambiar o borrar).
    """

    def __init__(self, parent):
        super().__init__(parent)
        self.resultado = None
        self._alquileres = A.listar()
        self.setWindowTitle("Recibo manual")
        self.setMinimumWidth(480)
        f = QFormLayout(self)
        aviso_sin_internet(f)
        f.addRow(QLabel("Lo que dejes vacío sale en el recibo como una línea en blanco para completar a mano."))
        self.origen = QComboBox()
        self.origen.addItem("(ninguno: todo a mano)", None)
        for a in self._alquileres:
            self.origen.addItem(f"{a['direccion']} — {a['inquilino']}", a["id"])
        f.addRow("Cargar datos de:", self.origen)
        self.direccion, self.inquilino, self.propietario = QLineEdit(), QLineEdit(), QLineEdit()
        self.periodo, self.importe, self.recibi = QLineEdit(), QLineEdit(), QLineEdit()
        self.periodo.setPlaceholderText("Ej.: Enero 2027")
        for etiqueta, w in (("Dirección:", self.direccion), ("Inquilino:", self.inquilino),
                            ("Propietario:", self.propietario), ("Período (alquiler de):", self.periodo),
                            ("Importe ($):", self.importe), ("Recibí de:", self.recibi)):
            f.addRow(etiqueta, w)
        fila = QHBoxLayout()
        self.servicios = {}
        for n in A.SERVICIOS_STANDARD:
            self.servicios[n] = QCheckBox(n)
            self.servicios[n].setChecked(True)
            fila.addWidget(self.servicios[n])
        f.addRow("Servicios:", fila)
        self.con_fecha = QCheckBox("Poner la fecha de hoy")
        self.con_fecha.setChecked(True)
        self.sin_inmo = QCheckBox("Sin datos de la inmobiliaria (recibo común)")
        f.addRow("", self.con_fecha)
        f.addRow("", self.sin_inmo)
        aceptar_cancelar(f, self._ok, self.reject)
        self.origen.currentIndexChanged.connect(self._cargar)

    def _cargar(self):
        id_ = self.origen.currentData()
        a = next((x for x in self._alquileres if x["id"] == id_), None)
        if not a:
            return
        mes = mes_actual()
        self.direccion.setText(a["direccion"]); self.inquilino.setText(a["inquilino"])
        self.propietario.setText(a["propietario"]); self.recibi.setText(a["inquilino"])
        self.periodo.setText(periodo_texto(mes).title())
        self.importe.setText(fmt_pesos(A.monto_en(a, mes)))
        activos = set((a.get("servicios") or "").split(";"))
        for n, c in self.servicios.items():
            c.setChecked(n in activos)
    def _ok(self):
        importe = None
        if self.importe.text().strip():
            try:
                importe = a_float(self.importe.text())
            except ValueError:
                return QMessageBox.warning(self, config.APP_TITULO, "El importe no es válido.")
        self.resultado = dict(
            direccion=self.direccion.text().strip(), inquilino=self.inquilino.text().strip(),
            propietario=self.propietario.text().strip(), periodo=self.periodo.text().strip(), importe=importe,
            recibi_de=self.recibi.text().strip(),
            servicios=[n for n, c in self.servicios.items() if c.isChecked()],
            con_fecha=self.con_fecha.isChecked(), con_inmo=not self.sin_inmo.isChecked())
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


class DialogoTextosRecibo(QDialog):
    """Textos que lleva el recibo según el mes. Cada alquiler puede tener los suyos (al editarlo)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Textos del recibo")
        self.setMinimumWidth(520)
        d = A.get_inmobiliaria()
        f = QFormLayout(self)
        f.addRow(QLabel("Se imprimen en el recibo según el mes. En un mes de aumento, primer aumento o último mes\n"
                        "va ese texto; en los demás meses va el texto común. Vacío = no se imprime nada.\n"
                        "Variables: {direccion} {inquilino} {propietario} {periodo} {importe}"))
        self.textos = textos_con_selector(f, "Texto de:", [(clave, titulo, d.get(clave, ""))
                                                           for _t, titulo, _col, clave in A.TEXTOS_RECIBO])
        aceptar_cancelar(f, self._ok, self.reject)

    def _ok(self):
        A.save_inmobiliaria({c: w.toPlainText() for c, w in self.textos.items()})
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
                        ("Generar recibo", self.generar_recibo), ("Recibo manual...", app.recibo_manual),
                        ("Recibo en blanco", app.recibo_en_blanco)))
        barra.itemAt(barra.count() - 1).widget().setToolTip(
            "Recibo común: sin datos de la inmobiliaria ni del alquiler, para completar a mano. Lleva número.")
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
            nuevo_id = A.crear(**d.datos)
            correo.set_emails(nuevo_id, d.emails)
            self.app.refrescar()

    def editar(self):
        a = self.seleccionado()
        if not a or not pedir_maestro(self, "editar un alquiler"):
            return
        d = DialogoAlquiler(self, a)
        if d.exec() == QDialog.Accepted:
            A.actualizar(a["id"], **d.datos)
            correo.set_emails(a["id"], d.emails)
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
        # lo más lejos que se puede mirar es el mes que viene
        self.mes = selector_mes(maximo=sumar_meses(mes_actual(), 1))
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
            elif f["estimado"]:
                estado, color = "ESTIMADO (IPC sin publicar)", "#ffe0b3"
            elif f["atrasado"]:
                estado, color = "Atrasado", "#f8cbad"
            else:
                estado, color = "Pendiente", None
            vals = [a["direccion"], a["inquilino"], a["indice"], periodo_texto(f["mes_aumento"]).title(),
                    periodo_texto(f["base_mes"]).title(), "$ " + fmt_pesos(f["monto_actual"]),
                    ("≈ " if f["estimado"] else "") + f"{(f['factor'] - 1) * 100:.2f} %".replace(".", ",") if f["factor"] else "-",
                    ("≈ " if f["estimado"] else "") + "$ " + fmt_pesos(f["monto_nuevo"]) if f["monto_nuevo"] else "-", estado]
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
        self.anio = QComboBox()
        hoy = date.today().year
        for y in range(hoy + 1, hoy - 6, -1):          # el año que viene y 5 para atrás
            self.anio.addItem(str(y), y)
        self.anio.setCurrentIndex(1)
        self.anio.currentIndexChanged.connect(self.refrescar)
        barra.addWidget(self.anio)
        botones(barra, (("Generar y abrir Excel", self.excel),))
        barra.addWidget(QLabel("Verde: recibo hecho.  __: monto aún sin definir.  Rojo: último mes del contrato."))
        barra.addStretch(1)
        lay.addLayout(barra)
        self.t = tabla(["Dirección", "Inquilino"] + [m[:3].title() for m in config.MESES_ES])
        cab = self.t.horizontalHeader()
        cab.setStretchLastSection(False)
        cab.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        cab.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        for n in range(2, 14):                       # los 12 meses se reparten el ancho por igual
            cab.setSectionResizeMode(n, QHeaderView.Stretch)
            self.t.horizontalHeaderItem(n).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.t.verticalHeader().setDefaultSectionSize(36)
        self.t.setFocusPolicy(Qt.NoFocus)
        lay.addWidget(self.t)

    def refrescar(self):
        anio = self.anio.currentData()
        datos = A.listar()
        self.t.setRowCount(len(datos))
        for i, a in enumerate(datos):
            self.t.setItem(i, 0, celda(a["direccion"]))
            self.t.setItem(i, 1, celda(a["inquilino"]))
            pagados = A.periodos_tildados(a["id"])
            vence = A.vence_contrato(a)
            for n in range(1, 13):
                mes = f"{anio}-{n:02d}"
                if mes < a["inicio"] or (vence and mes > vence):
                    vacio = celda("–", True)
                    vacio.setForeground(QColor("#4b5160"))
                    self.t.setItem(i, 1 + n, vacio)
                else:
                    m = A.monto_conocido(a, mes)
                    color = "#c6efce" if mes in pagados else None
                    if mes == vence:
                        color = "#ff7070"
                    it = celda(fmt_pesos(m) if m is not None else "__", True, color)
                    if mes == vence:
                        it.setToolTip("Último mes del contrato")
                    self.t.setItem(i, 1 + n, it)

    def excel(self):
        try:
            abrir_archivo(planilla.generar(self.anio.currentData()))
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
        est = indices.estimados_ipc()[::-1] if n == "IPC" else []
        self.t.setRowCount(len(est) + len(datos))
        for i, (mes, valor, var) in enumerate(est):          # IPC sin publicar: estimado, en naranja
            for j, txt in enumerate((periodo_texto(mes).title(), f"{valor:,.4f}",
                                     f"ESTIMADO (se supone {var:.1f} % mensual)")):
                self.t.setItem(i, j, celda(txt, j == 1, "#ffd8a8"))
            self.t.item(i, 0).setData(Qt.UserRole, None)
        for i, (mes, valor, origen) in enumerate(datos, start=len(est)):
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
        if self.t.item(r, 0).data(Qt.UserRole) is None:
            return QMessageBox.information(self, config.APP_TITULO, "Ese valor es solo una estimación, no hay nada para borrar.")
        indices.borrar_valor(self.combo.currentText(), self.t.item(r, 0).data(Qt.UserRole))
        self.app.refrescar()


class PestanaRecibos(QWidget):
    """
    Historial de recibos. "Recién hechos" muestra solo los de hoy; las casillas eligen cuáles mandar y
    "Enviar tildados por mail" los manda todos juntos desde acá.
    """

    def __init__(self, app):
        super().__init__()
        self.datos = []
        self._tildados = set()          # números de recibo tildados (se conservan al refrescar)
        lay = QVBoxLayout(self)
        barra = QHBoxLayout()
        self.b_recientes = QPushButton("Recién hechos")
        self.b_recientes.setCheckable(True)
        self.b_recientes.setToolTip("Muestra solo los recibos que hiciste hoy.")
        self.b_recientes.toggled.connect(self._cambio_vista)
        barra.addWidget(self.b_recientes)
        botones(barra, (("Tildar todos", lambda: self._tildar(True)), ("Destildar todos", lambda: self._tildar(False)),
                        ("Enviar tildados por mail", self.enviar_tildados)))
        barra.addStretch(1)
        botones(barra, (("Abrir PDF", self.abrir), ("Reenviar tildados a otra dirección...", self.reenviar)))
        lay.addLayout(barra)
        self.info = QLabel()
        lay.addWidget(self.info)
        self.t = tabla(["Enviar", "N°", "Fecha", "Período", "Dirección", "Inquilino", "Importe", "Mail"])
        self.t.doubleClicked.connect(lambda *_: self.abrir())
        self.t.itemChanged.connect(self._cambio_tilde)
        lay.addWidget(self.t)

    def _cambio_vista(self, activo):
        self.b_recientes.setText("Ver todos" if activo else "Recién hechos")
        self.refrescar()

    def refrescar(self):
        todos = A.recibos()
        hoy = date.today().isoformat()
        self.datos = [r for r in todos if r["fecha"] == hoy] if self.b_recientes.isChecked() else todos
        enviados = correo.recibos_enviados()
        con_mails = {}
        self.t.blockSignals(True)
        self.t.setRowCount(len(self.datos))
        for i, r in enumerate(self.datos):
            en_blanco = not r["periodo"]
            if en_blanco or not r["alquiler_id"]:
                estado = "-"
            elif str(r["numero"]) in enviados:
                estado = "Enviado ✔"
            else:
                if r["alquiler_id"] not in con_mails:
                    con_mails[r["alquiler_id"]] = bool(correo.direcciones_de(r["alquiler_id"]))
                estado = "Sin enviar" if con_mails[r["alquiler_id"]] else "Sin mails cargados"
            casilla = QTableWidgetItem()
            casilla.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            casilla.setCheckState(Qt.Checked if r["numero"] in self._tildados else Qt.Unchecked)
            casilla.setData(Qt.UserRole, r["numero"])
            self.t.setItem(i, 0, casilla)
            vals = [r["numero"], r["fecha"], "-" if en_blanco else periodo_texto(r["periodo"]).title(), r["direccion"],
                    r["inquilino"], "-" if en_blanco else "$ " + fmt_pesos(r["importe"]), estado]
            color = "#c6efce" if estado.startswith("Enviado") else None
            for j, v in enumerate(vals, start=1):
                self.t.setItem(i, j, celda(v, derecha=j == 6, color=color))
        self.t.blockSignals(False)
        self._contar()

    def _contar(self):
        visibles = {r["numero"] for r in self.datos}
        n = len(self._tildados & visibles)
        self.info.setText(f"{len(self.datos)} recibo(s)" + (" hechos hoy" if self.b_recientes.isChecked() else "") +
                          f" — {n} tildado(s) para enviar.")

    def _cambio_tilde(self, item):
        if item.column() != 0:
            return
        numero = item.data(Qt.UserRole)
        (self._tildados.add if item.checkState() == Qt.Checked else self._tildados.discard)(numero)
        self._contar()

    def _tildar(self, marcar):
        self.t.blockSignals(True)
        for i, r in enumerate(self.datos):
            if marcar and not r["periodo"]:          # el recibo en blanco no se manda: no se tilda
                continue
            self.t.item(i, 0).setCheckState(Qt.Checked if marcar else Qt.Unchecked)
            (self._tildados.add if marcar else self._tildados.discard)(r["numero"])
        self.t.blockSignals(False)
        self._contar()

    def enviar_tildados(self):
        elegidos = [r for r in self.datos if r["numero"] in self._tildados]
        if not elegidos:
            return QMessageBox.information(self, config.APP_TITULO, "Tildá los recibos que querés mandar "
                                           "(o usá «Tildar todos»).")
        if enviar_varios_ui(self, elegidos):
            for r in elegidos:
                self._tildados.discard(r["numero"])
        self.refrescar()

    def reenviar(self):
        """Manda a otra dirección los recibos tildados (o, si no hay tildados, el que está marcado en la lista)."""
        elegidos = [r for r in self.datos if r["numero"] in self._tildados]
        if not elegidos and self.t.currentRow() >= 0:
            elegidos = [self.datos[self.t.currentRow()]]
        if not elegidos:
            return QMessageBox.information(self, config.APP_TITULO, "Tildá los recibos que querés mandar.")
        texto, ok = QInputDialog.getText(self, "Reenviar", f"Mail al que mandar {len(elegidos)} recibo(s):")
        texto = texto.strip()
        if not ok or not texto:
            return
        if not correo.es_email_valido(texto):
            return QMessageBox.warning(self, config.APP_TITULO, "Esa dirección de mail no es válida.")
        mal = []
        for rec in elegidos:
            exito, detalle = correo.reenviar(rec, texto, cc=correo.obtener_cc(),
                                             alquiler=A.obtener(rec["alquiler_id"]) if rec["alquiler_id"] else None)
            if not exito:
                mal.append(f"N° {rec['numero']}: {detalle}")
        if mal:
            QMessageBox.warning(self, config.APP_TITULO, "No se pudieron mandar:\n\n" + "\n".join(mal))
        else:
            QMessageBox.information(self, config.APP_TITULO, f"Enviado a {texto}: {len(elegidos)} recibo(s).")
        self.refrescar()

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


class DialogoAvisoAumentos(QDialog):
    """Aviso al abrir la app: alquileres que todavía no se atendieron y aumentan este mes (o están atrasados)."""

    def __init__(self, parent, filas):
        super().__init__(parent)
        self.ir_a_aumentos = False
        n = len(filas)
        self.setWindowTitle("Aumentos del mes")
        self.setMinimumWidth(640)
        lay = QVBoxLayout(self)
        titulo = QLabel(f"HAY {n} ALQUILER{'ES' if n != 1 else ''} POR AUMENTAR ESTE MES")
        titulo.setStyleSheet("font-size: 16pt; font-weight: bold;")
        lay.addWidget(titulo)
        t = tabla(["Dirección", "Monto actual → con aumento (sin redondear)"])
        t.setRowCount(n)
        for i, f in enumerate(filas):
            a = f["alquiler"]
            if f["monto_nuevo"] is None:
                texto, color = f"$ {fmt_pesos(f['monto_actual'])}  →  falta el dato del índice", "#ffeb9c"
            else:
                pct = f"{(f['factor'] - 1) * 100:.2f} %".replace(".", ",")
                ap = "≈ " if f["estimado"] else ""
                texto = (f"$ {fmt_pesos(f['monto_actual'])}  →  {ap}$ {fmt_pesos(f['monto_nuevo'])}  ({ap}+{pct})"
                         + ("  [estimado]" if f["estimado"] else ""))
                color = "#ffe0b3" if f["estimado"] else None
            if f["atrasado"]:
                texto += f"   · atrasado desde {periodo_texto(f['mes_aumento']).title()}"
            t.setItem(i, 0, celda(a["direccion"], color=color))
            t.setItem(i, 1, celda(texto, color=color))
        t.setSelectionMode(QTableWidget.NoSelection)
        t.setMinimumHeight(min(400, 60 + 32 * n))
        lay.addWidget(t)
        fila = QHBoxLayout()
        fila.addStretch(1)
        ir = QPushButton("Ir a Aumentos")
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


class App(QMainWindow):
    def __init__(self):
        super().__init__()
        estilo.aplicar()
        self.setWindowTitle(f"{config.APP_TITULO} {config.APP_VERSION}")
        self.resize(1200, 700)
        self.setFont(QFont("Segoe UI", 10))
        self.tabs = QTabWidget()
        self.t_alq = PestanaAlquileres(self)
        self.t_aum = PestanaAumentos(self)
        self.t_pla = PestanaPlanilla(self)
        self.t_ind = PestanaIndices(self)
        self.t_rec = PestanaRecibos(self)
        for w, nombre in ((self.t_alq, "Alquileres"), (self.t_aum, "Aumentos"),
                          (self.t_pla, "Planilla"),
                          (self.t_ind, "Índices"), (self.t_rec, "Recibos")):
            self.tabs.addTab(w, nombre)
        centro = QWidget()
        cl = QVBoxLayout(centro)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        franja = QWidget()
        franja.setObjectName("franjaColor")
        franja.setFixedHeight(3)
        cl.addWidget(franja)
        barra = QWidget()
        barra.setObjectName("barraSuperior")
        bl = QHBoxLayout(barra)
        bl.setContentsMargins(24, 14, 24, 14)
        titulo = QLabel("Recibo de Alquileres")
        titulo.setObjectName("titulo")
        bl.addWidget(titulo)
        bl.addStretch()
        self.logo = QLabel()
        self.logo.setFixedHeight(48)
        bl.addWidget(self.logo)
        cl.addWidget(barra)
        self._cargar_logo()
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
        self._aviso_pendiente = True          # el aviso de aumentos sale una vez, al abrir
        if not self._sincronizacion_al_abrir():
            QTimer.singleShot(300, self._aviso_aumentos)

    def _cargar_logo(self):
        """Logo de la inmobiliaria arriba a la derecha, si hay uno cargado."""
        pm = QPixmap(config.LOGO_PNG) if os.path.isfile(config.LOGO_PNG) else QPixmap()
        if pm.isNull():
            self.logo.clear()
        else:
            self.logo.setPixmap(pm.scaledToHeight(48, Qt.SmoothTransformation))

    def _sincronizacion_al_abrir(self):
        """
        La primera vez que se abre el programa en el mes baja los índices y borra el mes que ya no va. Si esa
        descarga falló (sin internet) se reintenta en la próxima apertura; también se reintenta si a algún
        aumento le falta el dato del índice (ej. el IPC del mes todavía no estaba publicado).
        """
        del_mes = A.get_preferencia("indices_mes") == mes_actual()
        faltan_datos = any(f["monto_nuevo"] is None or f["estimado"] for f in A.aumentos_del_mes(mes_actual()))
        if not del_mes or faltan_datos:
            self.sincronizar_indices()
            return True
        return False

    def _aviso_aumentos(self):
        """Popup al abrir: alquileres por aumentar que todavía no se atendieron. Sin pendientes, no sale."""
        if not getattr(self, "_aviso_pendiente", False):
            return
        self._aviso_pendiente = False
        filas = A.aumentos_del_mes(mes_actual())          # los ya aplicados (con OK) dejan de figurar
        if not filas:
            return
        d = DialogoAvisoAumentos(self, filas)
        d.exec()
        if d.ir_a_aumentos:
            self.t_aum.mes.setDate(periodo_a_qdate(mes_actual()))
            self.tabs.setCurrentWidget(self.t_aum)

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
        QTimer.singleShot(200, self._aviso_aumentos)      # recién ahora los montos son los definitivos

    def _menu(self):
        m = self.menuBar().addMenu("Archivo")
        for texto, fn in (("Control maestro...", self.control_maestro), ("Datos de la inmobiliaria...", self.config_inmo),
                          ("Textos del recibo...", self.config_textos),
                          ("Crear backup ahora", self.hacer_backup), ("Restaurar backup...", self.restaurar_backup),
                          ("Abrir carpeta de recibos", self.abrir_recibos)):
            a = QAction(texto, self)
            a.triggered.connect(fn)
            m.addAction(a)
        mm = self.menuBar().addMenu("Mail")
        for texto, fn in (("Configuración del mail...", self.mail_smtp), ("Texto del mail...", self.mail_plantilla),
                          ("Registro de envíos...", self.mail_registro)):
            a = QAction(texto, self)
            a.triggered.connect(fn)
            mm.addAction(a)
        self.lbl_maestro = QLabel()
        self.statusBar().addPermanentWidget(self.lbl_maestro)
        self.estado_maestro()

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

    def emitir_recibo(self, alquiler, periodo=None):
        d = DialogoRecibo(self, alquiler, periodo)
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
                                   recibi_de=r["recibi_de"], con_datos_inmobiliaria=r["con_inmo"],
                                   texto=A.texto_del_mes(alquiler, r["periodo"], A.get_inmobiliaria()))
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
        if correo.existe_smtp() and correo.direcciones_de(alquiler["id"]):
            nuevo = next(x for x in A.recibos(alquiler["id"]) if x["numero"] == numero)
            if QMessageBox.question(self, config.APP_TITULO, "¿Enviar este recibo por mail ahora?") == QMessageBox.Yes:
                enviar_recibo_ui(self, nuevo)

    def recibo_manual(self):
        """Recibo con algunos datos cargados y el resto en blanco. Toma el número que sigue en la numeración."""
        d = DialogoReciboManual(self)
        if d.exec() != QDialog.Accepted:
            return
        r = d.resultado
        numero = A.siguiente_numero()
        hoy = date.today()
        a = {"direccion": r["direccion"], "inquilino": r["inquilino"], "propietario": r["propietario"],
             "servicios": ";".join(r["servicios"])}
        inmo = A.get_inmobiliaria()
        datos = recibo.armar_datos(numero=numero, fecha=hoy if r["con_fecha"] else None, inmobiliaria=inmo, alquiler=a,
                                   periodo_texto=r["periodo"], importe=r["importe"], recibi_de=r["recibi_de"],
                                   con_datos_inmobiliaria=r["con_inmo"])
        ruta = os.path.join(config.RECIBOS_DIR, "manual", f"Recibo_{numero:06d}_manual.pdf")
        try:
            pdf_generator.generar_pdf_recibo(datos, ruta)
        except Exception as e:
            logger.exception("Error generando el recibo manual")
            return QMessageBox.critical(self, config.APP_TITULO, f"No se pudo generar el recibo:\n{e}")
        A.registrar_recibo(numero, None, hoy.isoformat(), "", r["inquilino"], r["direccion"] or "(recibo manual)",
                           r["importe"] or 0, ruta)
        self.refrescar()
        abrir_archivo(ruta)

    def recibo_en_blanco(self):
        """
        Recibo sin datos (ni de la inmobiliaria ni del alquiler), para completar a mano. Lleva el número que
        sigue en la numeración, igual que los demás, y queda en el historial de recibos.
        """
        numero = A.siguiente_numero()
        datos = recibo.armar_datos(numero=numero, fecha=None, inmobiliaria={}, con_datos_inmobiliaria=False)
        ruta = os.path.join(config.RECIBOS_DIR, "en_blanco", f"Recibo_{numero:06d}_en_blanco.pdf")
        try:
            pdf_generator.generar_pdf_recibo(datos, ruta)
        except Exception as e:
            logger.exception("Error generando el recibo en blanco")
            return QMessageBox.critical(self, config.APP_TITULO, f"No se pudo generar el recibo:\n{e}")
        A.registrar_recibo(numero, None, date.today().isoformat(), "", "", "(recibo en blanco)", 0, ruta)
        self.refrescar()
        abrir_archivo(ruta)

    # --- menú ---

    def config_inmo(self):
        if pedir_maestro(self, "cambiar los datos de la inmobiliaria"):
            DialogoInmobiliaria(self).exec()
            self._cargar_logo()

    def config_textos(self):
        if pedir_maestro(self, "cambiar los textos del recibo"):
            DialogoTextosRecibo(self).exec()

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

    def estado_maestro(self):
        """Indicador permanente en la barra de estado: se ve siempre si el control maestro está activo o bloqueado."""
        if maestro.esta_activo():
            self.lbl_maestro.setText("🔓 Control maestro ACTIVO")
            self.lbl_maestro.setStyleSheet("color: #4ade80; font-weight: bold; padding: 0 8px; background: transparent;")
        else:
            self.lbl_maestro.setText("🔒 Control maestro bloqueado")
            self.lbl_maestro.setStyleSheet("color: #f87171; font-weight: bold; padding: 0 8px; background: transparent;")

    def control_maestro(self):
        VentanaControlMaestro(self, al_cambiar=self.estado_maestro).exec()
        self.estado_maestro()

    def mail_smtp(self):
        if pedir_maestro(self, "cambiar la configuración del mail"):
            DialogoSMTP(self).exec()

    def mail_plantilla(self):
        if pedir_maestro(self, "cambiar el texto del mail"):
            DialogoPlantillaMail(self).exec()

    def mail_registro(self):
        VentanaRegistroEnvios(self).exec()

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
