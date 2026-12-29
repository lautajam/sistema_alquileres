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

from PySide6.QtCore import QDate, QSettings, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QColor, QFont, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
                               QProgressBar, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget,
                               QVBoxLayout, QWidget)

import alquileres as A
import backup
import config
import db
import indices
import maestro
import pdf_generator
import planilla
import recibo
import correo
import estilo
import tempfile
from ui_comun import (ItemOrden, Poblando, aceptar_cancelar, abrir_archivo, botones, buscador, celda, filtrar_tabla,
                      tabla, textos_con_selector)
from ui_mail import (DialogoPlantillaMail, DialogoSMTP, VentanaRegistroEnvios,
                     enviar_recibo_ui, enviar_varios_ui)
from ui_maestro import VentanaControlMaestro, pedir_maestro
from utils import (PASOS_REDONDEO, a_float, fmt_decimal, fmt_fecha, fmt_pesos, mes_actual, periodo_texto, plural,
                   redondear, sumar_meses)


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
        self.ya_aumento = None
        if alquiler:
            f.addRow(QLabel("Si cambiás el mes de arranque (por ejemplo al renovar el contrato), se descartan los\n"
                            "aumentos aplicados hasta ese mes. Cambiar solo el valor inicial no toca los aumentos."))
        else:
            self.ya_aumento = QCheckBox("El contrato ya viene corriendo: ya tuvo aumentos")
            self.ult_mes, self.ult_monto = selector_mes(), QLineEdit()
            self.ult_monto.setPlaceholderText("Monto que rige hoy, ej: 1.250.000")
            f.addRow(self.ya_aumento)
            f.addRow("Último aumento en:", self.ult_mes)
            f.addRow("Monto desde entonces ($):", self.ult_monto)
            for w in (self.ult_mes, self.ult_monto):
                w.setEnabled(False)
            self.ya_aumento.toggled.connect(lambda on: [w.setEnabled(on) for w in (self.ult_mes, self.ult_monto)])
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
                                                            for _t, titulo, col, _c in A.TEXTOS_RECIBO], 70,
                                          variables=("direccion", "inquilino", "propietario", "periodo", "importe", "n_aumento"))
        pestanas.addTab(r, "Recibo")

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        raiz.addWidget(bb)
        self.datos = None
        self.emails = {}
        self.ultimo_aumento = None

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
        self.ultimo_aumento = None
        if self.ya_aumento is not None and self.ya_aumento.isChecked():
            try:
                monto_ult = a_float(self.ult_monto.text())
                if monto_ult <= 0:
                    raise ValueError
            except ValueError:
                return QMessageBox.warning(self, config.APP_TITULO, "El monto del último aumento no es un número válido.")
            mes_ult = qdate_a_periodo(self.ult_mes.date())
            if mes_ult <= d["inicio"]:
                return QMessageBox.warning(self, config.APP_TITULO,
                                           "El último aumento tiene que ser posterior al mes de arranque.")
            self.ultimo_aumento = (mes_ult, monto_ult)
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
        vista = QPushButton("Vista previa")
        vista.setToolTip("Abre cómo quedaría el recibo, sin gastar número ni registrarlo.")
        vista.clicked.connect(self._vista)
        f.addRow("", vista)
        aceptar_cancelar(f, self._ok, self.reject)
        self.mes.dateChanged.connect(self._mes_cambio)
        self._mes_cambio()

    def _mes_cambio(self):
        self.importe.setText(fmt_pesos(A.monto_en(self.alquiler, qdate_a_periodo(self.mes.date()))))

    def _leer(self):
        try:
            imp = a_float(self.importe.text())
            if imp <= 0:
                raise ValueError
        except ValueError:
            QMessageBox.warning(self, config.APP_TITULO, "El importe no es válido.")
            return None
        return dict(periodo=qdate_a_periodo(self.mes.date()), importe=imp,
                    recibi_de=self.recibi.text().strip(), con_inmo=not self.sin_inmo.isChecked())

    def _ok(self):
        r = self._leer()
        if r:
            self.resultado = r
            self.accept()

    def _vista(self):
        r = self._leer()
        if r and self.parent():
            self.parent().vista_previa_recibo(self.alquiler, r)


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
        vista = QPushButton("Vista previa")
        vista.setToolTip("Abre cómo quedaría el recibo, sin gastar número ni registrarlo.")
        vista.clicked.connect(self._vista)
        f.addRow("", vista)
        aceptar_cancelar(f, self._ok, self.reject)
        self.origen.currentIndexChanged.connect(self._cargar)

    def _cargar(self):
        id_ = self.origen.currentData()
        a = next((x for x in self._alquileres if x["id"] == id_), None)
        if not a:
            return
        mes = mes_actual()
        self.direccion.setText(a["direccion"])
        self.inquilino.setText(a["inquilino"])
        self.propietario.setText(a["propietario"])
        self.recibi.setText(a["inquilino"])
        self.periodo.setText(periodo_texto(mes).title())
        self.importe.setText(fmt_pesos(A.monto_en(a, mes)))
        activos = set((a.get("servicios") or "").split(";"))
        for n, c in self.servicios.items():
            c.setChecked(n in activos)

    def _leer(self):
        importe = None
        if self.importe.text().strip():
            try:
                importe = a_float(self.importe.text())
            except ValueError:
                QMessageBox.warning(self, config.APP_TITULO, "El importe no es válido.")
                return None
        return dict(
            direccion=self.direccion.text().strip(), inquilino=self.inquilino.text().strip(),
            propietario=self.propietario.text().strip(), periodo=self.periodo.text().strip(), importe=importe,
            recibi_de=self.recibi.text().strip(),
            servicios=[n for n, c in self.servicios.items() if c.isChecked()],
            con_fecha=self.con_fecha.isChecked(), con_inmo=not self.sin_inmo.isChecked())

    def _ok(self):
        r = self._leer()
        if r:
            self.resultado = r
            self.accept()

    def _vista(self):
        r = self._leer()
        if r and self.parent():
            self.parent().vista_previa_manual(r)


class DialogoInmobiliaria(QDialog):
    EJEMPLOS = {"nombre": "Ej: Inmobiliaria del Centro", "subtitulo": "Ej: Administración de propiedades",
                "localidad": "Ej: Buenos Aires", "direccion": "Ej: Av. Siempreviva 742",
                "telefono": "Ej: 11 5555-5555", "email": "Ej: contacto@inmobiliaria.com"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Datos de la inmobiliaria")
        self.setMinimumWidth(460)
        self._logo_nuevo = None            # logo elegido (se guarda recién al aceptar)
        self._quitar = False               # logo quitado (se borra recién al aceptar)
        d = A.get_inmobiliaria()
        f = QFormLayout(self)
        aviso_sin_internet(f)
        self.campos = {}
        for clave, etiqueta in (("nombre", "Nombre"), ("subtitulo", "Subtítulo"), ("localidad", "Localidad (para la fecha)"),
                                ("direccion", "Dirección"), ("telefono", "Teléfono"), ("email", "Email")):
            self.campos[clave] = QLineEdit(d.get(clave, ""))
            self.campos[clave].setPlaceholderText(self.EJEMPLOS[clave])
            f.addRow(etiqueta + ":", self.campos[clave])
        fila = QHBoxLayout()
        self.lbl_logo = QLabel()
        self.lbl_logo.setFixedSize(190, 64)
        self.lbl_logo.setAlignment(Qt.AlignCenter)
        self.lbl_logo.setStyleSheet("border: 1px dashed #2b2f3a; border-radius: 6px; color: #8b92a0;")
        fila.addWidget(self.lbl_logo)
        fila.addStretch(1)
        botones(fila, (("Elegir logo...", self._logo), ("Quitar", self._quitar_logo)))
        f.addRow("Logo:", fila)
        self._mostrar_logo()
        aceptar_cancelar(f, self._ok, self.reject)

    def _mostrar_logo(self):
        ruta = None if self._quitar else (self._logo_nuevo or (config.LOGO_PNG if os.path.isfile(config.LOGO_PNG) else None))
        pm = QPixmap(ruta) if ruta else QPixmap()
        if pm.isNull():
            self.lbl_logo.clear()
            self.lbl_logo.setText("Sin logo")
        else:
            self.lbl_logo.setPixmap(pm.scaled(186, 60, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _logo(self):
        ruta, _ = QFileDialog.getOpenFileName(self, "Elegir logo", "", "Imágenes (*.png *.jpg *.jpeg)")
        if not ruta:
            return
        if QPixmap(ruta).isNull():
            return QMessageBox.warning(self, config.APP_TITULO, "No se pudo leer esa imagen.")
        self._logo_nuevo, self._quitar = ruta, False
        self._mostrar_logo()

    def _quitar_logo(self):
        self._logo_nuevo, self._quitar = None, True
        self._mostrar_logo()

    def _ok(self):
        try:
            A.save_inmobiliaria({c: w.text() for c, w in self.campos.items()})
            if self._quitar and os.path.isfile(config.LOGO_PNG):
                os.remove(config.LOGO_PNG)
            elif self._logo_nuevo:
                from PIL import Image
                os.makedirs(config.CONFIG_DIR, exist_ok=True)
                Image.open(self._logo_nuevo).convert("RGBA").save(config.LOGO_PNG)
        except Exception as e:
            logger.exception("No se pudieron guardar los datos de la inmobiliaria")
            return QMessageBox.warning(self, config.APP_TITULO, f"No se pudo guardar:\n{e}")
        self.accept()


class DialogoTextosRecibo(QDialog):
    """Textos que lleva el recibo según el mes. Cada alquiler puede tener los suyos (al editarlo)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Textos del recibo")
        self.setMinimumWidth(560)
        d = A.get_inmobiliaria()
        f = QFormLayout(self)
        f.addRow(QLabel("Se imprimen en el recibo según el mes. En un mes de aumento, primer aumento o último mes\n"
                        "va ese texto; en los demás meses va el texto común. Vacío = no se imprime nada."))
        self.textos = textos_con_selector(f, "Texto de:", [(clave, titulo, d.get(clave, ""))
                                                           for _t, titulo, _col, clave in A.TEXTOS_RECIBO],
                                          variables=("direccion", "inquilino", "propietario", "periodo", "importe", "n_aumento"))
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

class DialogoRenovar(QDialog):
    """Renovación de un contrato: el anterior queda en el historial y el alquiler se vuelve a habilitar."""

    def __init__(self, parent, a):
        super().__init__(parent)
        self.setWindowTitle("Renovar contrato")
        self.setMinimumWidth(440)
        vence = A.vence_contrato(a)
        sugerido = sumar_meses(vence, 1) if vence else mes_actual()
        f = QFormLayout(self)
        f.addRow(QLabel(f"{a['direccion']} — {a['inquilino']}\nEl contrato actual queda guardado en el historial."))
        self.inicio = selector_mes(max(sugerido, sumar_meses(a["inicio"], 1)))
        self.monto = QLineEdit(fmt_pesos(A.monto_en(a, sugerido)))
        self.duracion = QSpinBox()
        self.duracion.setRange(0, 240)
        self.duracion.setSpecialValueText("Sin dato")
        self.duracion.setSuffix(" meses")
        self.duracion.setValue(a["duracion_meses"])
        self.periodo = QSpinBox()
        self.periodo.setRange(1, 60)
        self.periodo.setSuffix(" meses")
        self.periodo.setValue(a["periodo_meses"])
        self.indice = QComboBox()
        self.indice.addItems(indices.NOMBRES)
        self.indice.setCurrentText(a["indice"])
        f.addRow("Mes en que arranca la renovación:", self.inicio)
        f.addRow("Valor inicial ($):", self.monto)
        f.addRow("Duración:", self.duracion)
        f.addRow("Se actualiza cada:", self.periodo)
        f.addRow("Índice:", self.indice)
        aceptar_cancelar(f, self._ok, self.reject)

    def _ok(self):
        try:
            monto = a_float(self.monto.text())
        except ValueError:
            return QMessageBox.warning(self, config.APP_TITULO, "El valor inicial no es un número.")
        if monto <= 0:
            return QMessageBox.warning(self, config.APP_TITULO, "El valor inicial tiene que ser mayor a cero.")
        self.datos = dict(inicio=qdate_a_periodo(self.inicio.date()), duracion_meses=self.duracion.value(),
                          monto_inicial=monto, periodo_meses=self.periodo.value(), indice=self.indice.currentText())
        self.accept()


class DialogoHistorial(QDialog):
    """Cada aumento de un alquiler: desde cuándo, de cuánto a cuánto y qué porcentaje fue."""

    def __init__(self, parent, a):
        super().__init__(parent)
        self.setWindowTitle("Historial de aumentos")
        self.resize(840, 600)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"{a['direccion']} — {a['inquilino']}   ·   {a['indice']}, cada {a['periodo_meses']} meses"))
        t = tabla(["N°", "Desde", "Monto anterior", "Monto nuevo", "Aumento", "Qué es"], estirar=(5,))
        t.setSortingEnabled(False)                    # va en orden cronológico
        t.horizontalHeader().setSortIndicatorShown(False)
        textos = {"inicio": ("Inicio del contrato", None), "aplicado": ("Aumento aplicado", None),
                  "sinregistro": ("Aumento sin registrar", None),
                  "atrasado": ("Debería haber aumentado (sin aplicar)", "#f8cbad"),
                  "este_mes": ("Aumenta este mes (sin aplicar)", "#fff2cc"),
                  "futuro": ("Aumento futuro (según el contrato)", None),
                  "fin": ("FIN DEL CONTRATO", "#ff7070"), "terminado": ("Alquiler dado por terminado", "#ff7070"),
                  "renovacion": ("RENOVACIÓN DEL CONTRATO", "#ffd8a8")}
        filas = []
        for f in A.historial(a):
            que, color = textos[f["tipo"]]
            ant, nue = f.get("anterior"), f.get("nuevo")
            pct = fmt_decimal((nue / ant - 1) * 100, 2) + " %" if ant and nue else "—" if f["tipo"] in textos and "n" in f else "-"
            filas.append((str(f.get("n", "-")), periodo_texto(f["mes"]).title(), "$ " + fmt_pesos(ant) if ant else "-",
                          "$ " + fmt_pesos(nue) if nue else "-", pct, que, color))


        t.setRowCount(len(filas))
        for i, fila in enumerate(filas):
            for j, v in enumerate(fila[:6]):
                t.setItem(i, j, celda(v, derecha=j in (2, 3, 4), color=fila[6]))
        lay.addWidget(t)
        cerrar = QPushButton("Cerrar")
        cerrar.clicked.connect(self.accept)
        lay.addWidget(cerrar)


class PestanaAlquileres(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        barra = QHBoxLayout()
        self.t = tabla(["Dirección", "Inquilino", "Propietario", "Arranque", "Valor inicial", "Cada", "Índice",
                        "Monto actual", "Próx. aumento", "Vence contrato", "Estado"], estirar=(0, 1, 2),
                       vacio="Todavía no hay alquileres: tocá «Nuevo» para cargar el primero.")
        b = botones(barra, (("Nuevo", self.nuevo), ("Editar", self.editar), ("Generar recibo", self.generar_recibo),
                            ("Recibo manual...", app.recibo_manual), ("Recibo en blanco", app.recibo_en_blanco),
                            ("Historial de aumentos", self.historial), ("Terminar contrato", self.terminar),
                            ("Renovar contrato...", self.renovar)), primario=("Generar recibo",))
        b["Nuevo"].setToolTip("Ctrl+N")
        b["Recibo en blanco"].setToolTip(
            "Recibo con los datos de la inmobiliaria y el resto en blanco, para completar a mano. Lleva número.")
        barra.addStretch(1)
        self.buscar = buscador(self.t, "Buscar alquiler...")
        barra.addWidget(self.buscar)
        botones(barra, (("Eliminar", self.eliminar),), peligro=("Eliminar",))
        lay.addLayout(barra)



        self.t.horizontalHeader().setSortIndicator(0, Qt.AscendingOrder)
        self.t.doubleClicked.connect(lambda *_: self.editar())
        self.t.setContextMenuPolicy(Qt.CustomContextMenu)
        self.t.customContextMenuRequested.connect(self._menu)
        suprimir = QShortcut(QKeySequence(Qt.Key_Delete), self.t)
        suprimir.setContext(Qt.WidgetShortcut)
        suprimir.activated.connect(self.eliminar)
        lay.addWidget(self.t)

    def _menu(self, pos):
        fila = self.t.rowAt(pos.y())
        if fila < 0:
            return
        self.t.selectRow(fila)
        m = QMenu(self)
        m.addAction("Generar recibo", self.generar_recibo)
        m.addAction("Editar", self.editar)
        m.addAction("Historial de aumentos", self.historial)
        m.addAction("Terminar contrato", self.terminar)
        m.addAction("Renovar contrato...", self.renovar)
        m.addSeparator()
        m.addAction("Eliminar", self.eliminar)
        m.exec(self.t.viewport().mapToGlobal(pos))

    def refrescar(self):
        hoy = mes_actual()
        datos = A.listar(False)
        with Poblando(self.t) as t:
            t.setRowCount(len(datos))
            for i, a in enumerate(datos):
                prox = A.proximo_aumento(a)
                vence = A.vence_contrato(a)
                fin = bool(vence and prox > vence) or not a["activo"]   # termina antes del próximo aumento, o ya terminó
                monto = A.monto_en(a, hoy)
                vals = [a["direccion"], a["inquilino"], a["propietario"], periodo_texto(a["inicio"]).title(),
                        "$ " + fmt_pesos(a["monto_inicial"]), f"{a['periodo_meses']} m.", a["indice"],
                        "$ " + fmt_pesos(monto), "-" if fin else periodo_texto(prox).title(),
                        periodo_texto(vence).title() if vence else "-",
                        "Terminado" if not a["activo"] else "Activo"]
                orden = [a["direccion"].lower(), a["inquilino"].lower(), a["propietario"].lower(), a["inicio"],
                         a["monto_inicial"], a["periodo_meses"], a["indice"], monto, "9999-99" if fin else prox,
                         vence or "9999-99", a["activo"]]
                color = "#d9d9d9" if not a["activo"] else "#fff2cc" if prox <= hoy and not fin else None
                for j, v in enumerate(vals):
                    t.setItem(i, j, celda(v, derecha=j in (4, 7), color=color, orden=orden[j]))
                t.item(i, 0).setData(Qt.UserRole, a["id"])
                if not a["activo"]:
                    for j in range(len(vals)):
                        t.item(i, j).setData(Qt.UserRole + 2, 1)          # al final aunque se ordene de otra forma
                    t.item(i, 0).setToolTip("Alquiler terminado: no tiene aumentos ni recibos hasta que se renueve.")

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
            if d.ultimo_aumento:                       # contrato que ya venía corriendo
                A.aplicar_aumento(nuevo_id, *d.ultimo_aumento)
            correo.set_emails(nuevo_id, d.emails)
            self.app.refrescar()
            self.app.completar_indices()

    def editar(self):
        a = self.seleccionado()
        if not a or not pedir_maestro(self, "editar un alquiler"):
            return
        d = DialogoAlquiler(self, a)
        if d.exec() == QDialog.Accepted:
            A.actualizar(a["id"], **d.datos)
            correo.set_emails(a["id"], d.emails)
            self.app.refrescar()
            self.app.completar_indices()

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
        if not a:
            return
        if not a["activo"]:
            return QMessageBox.information(self, config.APP_TITULO, "Este alquiler está terminado. Para volver a "
                                           "emitir recibos hay que renovar el contrato («Renovar contrato...»).")
        self.app.emitir_recibo(a)

    def terminar(self):
        a = self.seleccionado()
        if not a:
            return
        if not a["activo"]:
            return QMessageBox.information(self, config.APP_TITULO, "Este alquiler ya está terminado.")
        if not pedir_maestro(self, "dar por terminado un alquiler"):
            return
        if QMessageBox.question(self, config.APP_TITULO, f"¿Dar por terminado el alquiler de {a['direccion']}?\n"
                                "Deja de tener aumentos y no se pueden emitir recibos, pero queda todo el historial. "
                                "Si se renueva, se vuelve a habilitar.") == QMessageBox.Yes:
            A.terminar(a["id"])
            self.app.refrescar()

    def renovar(self):
        a = self.seleccionado()
        if not a or not pedir_maestro(self, "renovar un contrato"):
            return
        d = DialogoRenovar(self, a)
        if d.exec() == QDialog.Accepted:
            try:
                A.renovar(a["id"], **d.datos)
            except ValueError as e:
                return QMessageBox.warning(self, config.APP_TITULO, str(e))
            self.app.refrescar()
            self.app.completar_indices()

    def historial(self):
        a = self.seleccionado()
        if a:
            DialogoHistorial(self, a).exec()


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
        self.t.setRowCount(len(datos))
        for i, a in enumerate(datos):
            terminado = not a["activo"]
            gris = "#d9d9d9" if terminado else None
            self.t.setItem(i, 0, celda(a["direccion"] + (" (terminado)" if terminado else ""), color=gris))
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
                        it.setToolTip("$ " + fmt_pesos(m))
                    if mes == vence:
                        it.setToolTip("Último mes del contrato" + (f" · $ {fmt_pesos(m)}" if m is not None else ""))
                    self.t.setItem(i, 1 + n, it)
        self.t._vacio.actualizar()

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


def _estado_envio(info, direcciones):
    """Texto de la columna Mail según lo que se mandó (info de correo.estado_envios) y las direcciones de hoy."""
    ok = info["ok"] if info else set()
    pendientes = [d for d in direcciones if d not in ok]
    if ok and not pendientes:
        return "Enviado ✔"
    if ok:
        return f"Enviado a {len(direcciones) - len(pendientes)} de {len(direcciones)}"
    if info and info["error"]:
        return "Falló el envío"
    return "Sin enviar" if direcciones else "Sin mails cargados"


class PestanaRecibos(QWidget):
    """
    Historial de recibos. "Recién hechos" muestra solo los de hoy; las casillas eligen cuáles mandar y
    "Enviar tildados por mail" los manda todos juntos desde acá.
    """

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.datos = []
        self._por_numero = {}
        self._tildados = set()          # números de recibo tildados (se conservan al refrescar)
        lay = QVBoxLayout(self)
        barra = QHBoxLayout()
        self.t = tabla(["Enviar", "N°", "Fecha", "Período", "Dirección", "Inquilino", "Importe", "Mail"],
                       estirar=(4, 5), vacio="Todavía no hay recibos: generá uno desde la pestaña Alquileres.")
        self.b_recientes = QPushButton("Recién hechos")
        self.b_recientes.setCheckable(True)
        self.b_recientes.setToolTip("Muestra solo los recibos que hiciste hoy.")
        self.b_recientes.toggled.connect(self._cambio_vista)
        barra.addWidget(self.b_recientes)
        botones(barra, (("Tildar todos", lambda: self._tildar(True)), ("Destildar todos", lambda: self._tildar(False)),
                        ("Enviar tildados por mail", self.enviar_tildados)), primario=("Enviar tildados por mail",))
        barra.addStretch(1)
        self.buscar = buscador(self.t, "Buscar recibo...")
        barra.addWidget(self.buscar)
        botones(barra, (("Abrir PDF", self.abrir), ("Reenviar tildados a otra dirección...", self.reenviar)))
        lay.addLayout(barra)
        self.info = QLabel()
        lay.addWidget(self.info)
        self.t.horizontalHeader().setSortIndicator(1, Qt.DescendingOrder)
        self.t.doubleClicked.connect(lambda *_: self.abrir())
        self.t.itemChanged.connect(self._cambio_tilde)
        self.t.setContextMenuPolicy(Qt.CustomContextMenu)
        self.t.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.t)

    def _menu(self, pos):
        fila = self.t.rowAt(pos.y())
        if fila < 0:
            return
        self.t.selectRow(fila)
        r = self._actual()
        m = QMenu(self)
        m.addAction("Abrir PDF", self.abrir)
        m.addAction("Reenviar a otra dirección...", self.reenviar)
        if r and r["periodo"]:
            tildado = r["numero"] in self._tildados
            m.addAction("Destildar" if tildado else "Tildar para enviar",
                        lambda: self.t.item(fila, 0).setCheckState(Qt.Unchecked if tildado else Qt.Checked))
        m.exec(self.t.viewport().mapToGlobal(pos))

    def _actual(self):
        """El recibo de la fila elegida (o None)."""
        r = self.t.currentRow()
        it = self.t.item(r, 0) if r >= 0 else None
        return self._por_numero.get(it.data(Qt.UserRole)) if it is not None else None

    def _visibles(self):
        """Números de los recibos que se ven en la tabla (los que no filtró la búsqueda)."""
        return [self.t.item(i, 0).data(Qt.UserRole) for i in range(self.t.rowCount()) if not self.t.isRowHidden(i)]

    def _cambio_vista(self, activo):
        self.b_recientes.setText("Ver todos" if activo else "Recién hechos")
        self.refrescar()

    def refrescar(self):
        todos = A.recibos()
        hoy = date.today().isoformat()
        self.datos = [r for r in todos if r["fecha"] == hoy] if self.b_recientes.isChecked() else todos
        self._por_numero = {r["numero"]: r for r in self.datos}
        envios = correo.estado_envios()
        direcciones = {}
        with Poblando(self.t) as t:
            t.setRowCount(len(self.datos))
            for i, r in enumerate(self.datos):
                en_blanco = not r["periodo"]
                if en_blanco or not r["alquiler_id"]:
                    estado = "-"
                else:
                    if r["alquiler_id"] not in direcciones:
                        direcciones[r["alquiler_id"]] = [d.lower() for d in correo.direcciones_de(r["alquiler_id"])]
                    estado = _estado_envio(envios.get(str(r["numero"])), direcciones[r["alquiler_id"]])
                color = ("#fff2cc" if estado.startswith("Enviado a") else "#c6efce" if estado.startswith("Enviado")
                         else "#f8cbad" if estado.startswith("Falló") else None)
                tildado = r["numero"] in self._tildados
                casilla = ItemOrden()
                casilla.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                casilla.setCheckState(Qt.Checked if tildado else Qt.Unchecked)
                casilla.setData(Qt.UserRole, r["numero"])
                casilla.setData(Qt.UserRole + 1, 0 if tildado else 1)
                t.setItem(i, 0, casilla)
                vals = [r["numero"], fmt_fecha(r["fecha"]), "-" if en_blanco else periodo_texto(r["periodo"]).title(),
                        r["direccion"], r["inquilino"], "-" if en_blanco else "$ " + fmt_pesos(r["importe"]), estado]
                orden = [r["numero"], r["fecha"], r["periodo"], r["direccion"].lower(), r["inquilino"].lower(),
                         0 if en_blanco else r["importe"], estado]
                for j, v in enumerate(vals, start=1):
                    t.setItem(i, j, celda(v, derecha=j == 6, color=color, orden=orden[j - 1]))
        self._contar()

    def _contar(self):
        visibles = self._visibles()
        n = len(self._tildados & set(visibles))
        self.info.setText(plural(len(visibles), "recibo") + (" hechos hoy" if self.b_recientes.isChecked() else "") +
                          f" — {plural(n, 'tildado')} para enviar.")

    def _cambio_tilde(self, item):
        if item.column() != 0:
            return
        numero = item.data(Qt.UserRole)
        (self._tildados.add if item.checkState() == Qt.Checked else self._tildados.discard)(numero)
        self._contar()

    def _tildar(self, marcar):
        self.t.blockSignals(True)
        for i in range(self.t.rowCount()):
            if self.t.isRowHidden(i):                 # solo los que se ven (la búsqueda puede ocultar algunos)
                continue
            numero = self.t.item(i, 0).data(Qt.UserRole)
            if marcar and not self._por_numero[numero]["periodo"]:     # el recibo en blanco no se manda: no se tilda
                continue
            self.t.item(i, 0).setCheckState(Qt.Checked if marcar else Qt.Unchecked)
            (self._tildados.add if marcar else self._tildados.discard)(numero)
        self.t.blockSignals(False)
        self._contar()

    def enviar_tildados(self):
        visibles = set(self._visibles())
        elegidos = [r for r in self.datos if r["numero"] in self._tildados and r["numero"] in visibles]
        if not elegidos:
            return QMessageBox.information(self, config.APP_TITULO, "Tildá los recibos que querés mandar "
                                           "(o usá «Tildar todos»).")
        for numero in enviar_varios_ui(self, elegidos):          # solo se destildan los que salieron completos
            self._tildados.discard(numero)
        self.refrescar()

    def reenviar(self):
        """Manda a otra dirección los recibos tildados (o, si no hay tildados, el que está marcado en la lista)."""
        visibles = set(self._visibles())
        elegidos = [r for r in self.datos if r["numero"] in self._tildados and r["numero"] in visibles]
        if not elegidos and self._actual():
            elegidos = [self._actual()]
        if not elegidos:
            return QMessageBox.information(self, config.APP_TITULO, "Tildá los recibos que querés mandar.")
        texto, ok = QInputDialog.getText(self, "Reenviar", f"Mail al que mandar {plural(len(elegidos), 'recibo')}:")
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
            QMessageBox.information(self, config.APP_TITULO, f"Enviado a {texto}: {plural(len(elegidos), 'recibo')}.")
        self.refrescar()

    def abrir(self):
        r = self._actual()
        if not r:
            return
        ruta = r["archivo"]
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
        seguir = QPushButton("Seguir sin esperar")
        seguir.setToolTip("Cierra esta ventana: la descarga sigue sola y avisa al terminar.")
        seguir.clicked.connect(self.hide)
        lay.addWidget(seguir)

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
        self.setMinimumWidth(900)
        lay = QVBoxLayout(self)
        titulo = QLabel(f"HAY {n} ALQUILER{'ES' if n != 1 else ''} POR AUMENTAR ESTE MES")
        titulo.setStyleSheet("font-size: 16pt; font-weight: bold;")
        lay.addWidget(titulo)
        t = tabla(["Dirección", "Monto actual → con aumento (sin redondear)", "Estado"], estirar=(0,))
        t.setRowCount(n)
        for i, f in enumerate(filas):
            a = f["alquiler"]
            if f["monto_nuevo"] is None:
                texto, color = f"$ {fmt_pesos(f['monto_actual'])}  →  falta el dato del índice", "#ffeb9c"
            else:
                pct = fmt_decimal((f["factor"] - 1) * 100, 2) + " %"
                ap = "≈ " if f["estimado"] else ""
                texto = f"$ {fmt_pesos(f['monto_actual'])}  →  {ap}$ {fmt_pesos(f['monto_nuevo'])}  ({ap}+{pct})"
                color = "#ffe0b3" if f["estimado"] else None
            estado = []
            if f["estimado"]:
                estado.append("estimado")
            if f["atrasado"]:
                estado.append(f"atrasado desde {periodo_texto(f['mes_aumento']).title()}")
            t.setItem(i, 0, celda(a["direccion"], color=color))
            t.setItem(i, 1, celda(texto, color=color))
            t.setItem(i, 2, celda(" · ".join(estado) or "Este mes", color=color))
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


class App(QMainWindow):
    def __init__(self):
        super().__init__()
        estilo.aplicar()
        self.setWindowTitle(config.APP_TITULO)
        self.resize(1280, 740)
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
        titulo = QLabel(config.APP_TITULO)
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
        self._atajos()
        self._restaurar_ventana()
        self.refrescar()
        self._aviso_pendiente = True          # el aviso de aumentos sale una vez, al abrir
        if not self._sincronizacion_al_abrir():
            QTimer.singleShot(300, self._aviso_aumentos)

    # --- ventana: tamaño, posición y última pestaña se recuerdan ---

    def _ajustes(self):
        return QSettings(os.path.join(config.DATOS_DIR, "ventana.ini"), QSettings.IniFormat)

    def _restaurar_ventana(self):
        try:
            s = self._ajustes()
            geometria = s.value("geometria")
            if geometria is not None:
                self.restoreGeometry(geometria)
            pestana = int(s.value("pestana", 0))
            if 0 <= pestana < self.tabs.count():
                self.tabs.setCurrentIndex(pestana)
        except Exception:
            logger.exception("No se pudo restaurar el tamaño de la ventana")

    def _guardar_ventana(self):
        try:
            s = self._ajustes()
            s.setValue("geometria", self.saveGeometry())
            s.setValue("pestana", self.tabs.currentIndex())
            s.sync()
        except Exception:
            logger.exception("No se pudo guardar el tamaño de la ventana")

    # --- atajos de teclado ---

    def _atajos(self):
        for secuencia, fn in (("Ctrl+N", self._atajo_nuevo), ("F5", self._atajo_actualizar), ("Ctrl+F", self._atajo_buscar)):
            s = QShortcut(QKeySequence(secuencia), self)
            s.activated.connect(fn)

    def _atajo_nuevo(self):
        self.tabs.setCurrentWidget(self.t_alq)
        self.t_alq.nuevo()

    def _atajo_actualizar(self):
        self.refrescar()
        self.statusBar().showMessage("Pantalla actualizada.", 3000)
        QTimer.singleShot(3100, self._mensaje_aumentos)

    def _atajo_buscar(self):
        buscar = getattr(self.tabs.currentWidget(), "buscar", None)
        if buscar is not None:
            buscar.setFocus()
            buscar.selectAll()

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
        # si solo faltan datos (el IPC todavía no salió), se reintenta una vez por día, no en cada apertura
        reintentar = faltan_datos and A.get_preferencia("indices_intento") != date.today().isoformat()
        if not del_mes or reintentar:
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
        A.set_preferencia("indices_intento", date.today().isoformat())
        errores = [n for n, r in res.items() if not isinstance(r, int)]
        if not errores:
            ESTADO["error"] = ""
            A.set_preferencia("indices_mes", mes_actual())
        elif len(errores) == len(res):
            ESTADO["error"] = ("SIN CONEXIÓN A INTERNET: no se pudo actualizar " + ", ".join(errores) +
                               ". Los aumentos pueden estar desactualizados o incompletos.")
        else:
            ESTADO["error"] = ("No se pudo actualizar " + ", ".join(errores) + " (los demás índices sí). "
                               "Probá de nuevo más tarde con «Reintentar»: los aumentos de ese índice pueden estar "
                               "desactualizados.")
        self.aviso_texto.setText(ESTADO["error"])
        self.aviso.setVisible(bool(ESTADO["error"]))
        self.refrescar()
        if not errores:
            self.statusBar().showMessage("Índices actualizados.", 6000)
            QTimer.singleShot(6100, self._mensaje_aumentos)       # después vuelve el aviso de aumentos
        QTimer.singleShot(200, self._aviso_aumentos)      # recién ahora los montos son los definitivos

    def _menu(self):
        m = self.menuBar().addMenu("Archivo")
        for item in (("Control maestro...", self.control_maestro), ("Datos de la inmobiliaria...", self.config_inmo),
                     ("Textos del recibo...", self.config_textos), None,
                     ("Crear backup ahora", self.hacer_backup), ("Restaurar backup...", self.restaurar_backup), None,
                     ("Abrir carpeta de recibos", self.abrir_recibos), None, ("Salir", self.close)):
            if item is None:
                m.addSeparator()
                continue
            a = QAction(item[0], self)
            a.triggered.connect(item[1])
            m.addAction(a)
        mm = self.menuBar().addMenu("Mail")
        for texto, fn in (("Configuración del mail...", self.mail_smtp), ("Texto del mail...", self.mail_plantilla),
                          ("Registro de envíos...", self.mail_registro)):
            a = QAction(texto, self)
            a.triggered.connect(fn)
            mm.addAction(a)
        ma = self.menuBar().addMenu("Ayuda")
        a = QAction("Qué significa cada color y cada pantalla...", self)
        a.triggered.connect(self.ayuda)
        ma.addAction(a)
        a = QAction("Acerca de...", self)
        a.triggered.connect(self.acerca_de)
        ma.addAction(a)
        self.lbl_maestro = QLabel()
        self.statusBar().addPermanentWidget(self.lbl_maestro)
        self.estado_maestro()

    def ayuda(self):
        verde = '<span style="background-color:#14532d;color:#bbf7d0;">&nbsp;Verde&nbsp;</span>'
        rojo = '<span style="background-color:#991b1b;color:#ffffff;">&nbsp;Rojo&nbsp;</span>'
        naranja = '<span style="background-color:#78350f;color:#fde68a;">&nbsp;Naranja&nbsp;</span>'
        gris = '<span style="background-color:#20242d;color:#7b8190;">&nbsp;Gris&nbsp;</span>'
        indices_txt = "".join(f"<li><b>{n}</b>: {c['desc']}</li>" for n, c in indices.INDICES.items())
        QMessageBox.information(self, "Ayuda", f"""<h3>Alquileres</h3>
<p>{naranja} el alquiler ya tiene un aumento para hacer (se ve en la pestaña Aumentos).<br>
{gris} alquiler terminado: no tiene aumentos ni recibos hasta que se renueve; queda siempre al final de la lista.</p>
<h3>Aumentos</h3>
<p>{rojo} atrasado · {naranja} falta el dato del índice o es estimado · {verde} ya aplicado. Doble clic para aplicar.</p>
<h3>Planilla</h3>
<p>{verde} recibo hecho (doble clic en un mes para tildarlo o destildarlo) · {rojo} último mes del contrato ·
<b>__</b> monto todavía sin definir · – fuera del contrato · {gris} alquiler terminado.</p>
<h3>Índices</h3><ul>{indices_txt}</ul>""")

    def acerca_de(self):
        QMessageBox.about(self, f"Acerca de {config.APP_TITULO}",
                          f"<b>{config.APP_TITULO}</b> — versión {config.APP_VERSION}<br><br>"
                          "Recibos de alquiler, aumentos por índice (ICL, IPC y CER) y envío por mail.<br><br>"
                          "<b>Atajos:</b> Ctrl+N alquiler nuevo · Ctrl+F buscar · F5 actualizar · "
                          "Supr eliminar el alquiler elegido.")

    def _mensaje_aumentos(self):
        """Pestaña Aumentos con la cantidad pendiente y aviso en la barra de abajo (se borra si no queda ninguno)."""
        n = len(A.aumentos_del_mes(mes_actual()))
        self.tabs.setTabText(1, f"Aumentos ({n})" if n else "Aumentos")
        if n:
            self.statusBar().showMessage(f"Hay {plural(n, 'aumento')} este mes o {'atrasado' if n == 1 else 'atrasados'}: "
                                         "mirá la pestaña Aumentos.")
        else:
            self.statusBar().clearMessage()

    def refrescar(self):
        for w in (self.t_alq, self.t_aum, self.t_pla, self.t_ind, self.t_rec):
            w.refrescar()
        self._mensaje_aumentos()

    def actualizar_indices(self):
        self.sincronizar_indices(manual=True)

    def completar_indices(self):
        """Si a algún aumento le falta el dato del índice (ej. un contrato recién cargado), baja los índices."""
        if any(f["monto_nuevo"] is None for f in A.aumentos_del_mes(mes_actual())):
            self.sincronizar_indices()

    # --- recibos ---

    @staticmethod
    def _ruta_pdf(numero, periodo, nombre):
        seguro = re.sub(r"[^A-Za-z0-9]+", "_", nombre).strip("_")[:40] or "recibo"
        return os.path.join(config.RECIBOS_DIR, periodo, f"Recibo_{numero:06d}_{seguro}.pdf")

    def _datos_recibo(self, alquiler, r, numero):
        inmo = A.get_inmobiliaria()
        return recibo.armar_datos(numero=numero, fecha=date.today(), inmobiliaria=inmo, alquiler=alquiler,
                                  periodo_texto=periodo_texto(r["periodo"]), importe=r["importe"],
                                  recibi_de=r["recibi_de"], con_datos_inmobiliaria=r["con_inmo"],
                                  texto=A.texto_del_mes(alquiler, r["periodo"], inmo),
                                  n_aumento=A.texto_n_aumento(alquiler, r["periodo"]))

    def _datos_manual(self, r, numero):
        a = {"direccion": r["direccion"], "inquilino": r["inquilino"], "propietario": r["propietario"],
             "servicios": ";".join(r["servicios"])}
        return recibo.armar_datos(numero=numero, fecha=date.today() if r["con_fecha"] else None,
                                  inmobiliaria=A.get_inmobiliaria(), alquiler=a, periodo_texto=r["periodo"],
                                  importe=r["importe"], recibi_de=r["recibi_de"], con_datos_inmobiliaria=r["con_inmo"])

    def _confirmar_sin_datos_inmo(self, con_inmo):
        """Avisa si el recibo va a salir sin nombre ni teléfono porque todavía no se cargaron los datos."""
        if not con_inmo:
            return True
        i = A.get_inmobiliaria()
        if i.get("nombre") or i.get("telefono") or i.get("email"):
            return True
        return QMessageBox.question(
            self, config.APP_TITULO, "Todavía no cargaste los datos de la inmobiliaria (Archivo → Datos de la "
            "inmobiliaria), así que el recibo saldría sin nombre ni teléfono.\n\n¿Generarlo igual?") == QMessageBox.Yes

    def _abrir_vista_previa(self, datos):
        """Genera el PDF en una carpeta temporal (sin gastar número ni registrarlo) y lo abre."""
        fd, ruta = tempfile.mkstemp(prefix="vista_previa_recibo_", suffix=".pdf")
        os.close(fd)
        try:
            pdf_generator.generar_pdf_recibo(datos, ruta)
        except Exception as e:
            logger.exception("Error generando la vista previa")
            return QMessageBox.critical(self, config.APP_TITULO, f"No se pudo generar la vista previa:\n{e}")
        abrir_archivo(ruta)

    def vista_previa_recibo(self, alquiler, r):
        self._abrir_vista_previa(self._datos_recibo(alquiler, r, "(vista previa)"))

    def vista_previa_manual(self, r):
        self._abrir_vista_previa(self._datos_manual(r, "(vista previa)"))

    def emitir_recibo(self, alquiler, periodo=None):
        d = DialogoRecibo(self, alquiler, periodo)
        if d.exec() != QDialog.Accepted:
            return
        r = d.resultado
        if not self._confirmar_sin_datos_inmo(r["con_inmo"]):
            return
        previo = A.recibos_del_periodo(r["periodo"]).get(alquiler["id"])
        if previo and QMessageBox.question(
                self, config.APP_TITULO, f"Ya hay un recibo (N° {previo['numero']}) de {periodo_texto(r['periodo']).title()} "
                "para este alquiler. ¿Emitir otro?") != QMessageBox.Yes:
            return
        numero = A.siguiente_numero()
        datos = self._datos_recibo(alquiler, r, numero)
        ruta = self._ruta_pdf(numero, r["periodo"], alquiler["direccion"])
        try:
            pdf_generator.generar_pdf_recibo(datos, ruta)
        except Exception as e:
            logger.exception("Error generando el recibo")
            return QMessageBox.critical(self, config.APP_TITULO, f"No se pudo generar el recibo:\n{e}")
        A.registrar_recibo(numero, alquiler["id"], date.today().isoformat(), r["periodo"], alquiler["inquilino"],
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
        if not self._confirmar_sin_datos_inmo(r["con_inmo"]):
            return
        numero = A.siguiente_numero()
        datos = self._datos_manual(r, numero)
        ruta = os.path.join(config.RECIBOS_DIR, "manual", f"Recibo_{numero:06d}_manual.pdf")
        try:
            pdf_generator.generar_pdf_recibo(datos, ruta)
        except Exception as e:
            logger.exception("Error generando el recibo manual")
            return QMessageBox.critical(self, config.APP_TITULO, f"No se pudo generar el recibo:\n{e}")
        A.registrar_recibo(numero, None, date.today().isoformat(), "", r["inquilino"],
                           r["direccion"] or "(recibo manual)", r["importe"] or 0, ruta)
        self.refrescar()
        abrir_archivo(ruta)

    def recibo_en_blanco(self):
        """
        Recibo con los datos de la inmobiliaria y sin datos del alquiler, para completar a mano. Lleva el número
        que sigue en la numeración, igual que los demás, y queda en el historial de recibos.
        """
        if not self._confirmar_sin_datos_inmo(True):
            return
        numero = A.siguiente_numero()
        datos = recibo.armar_datos(numero=numero, fecha=None, inmobiliaria=A.get_inmobiliaria(),
                                   con_datos_inmobiliaria=True)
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
        db.iniciar()                      # la base restaurada puede ser de una versión anterior
        self._cargar_logo()
        self.estado_maestro()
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
        self._guardar_ventana()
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
