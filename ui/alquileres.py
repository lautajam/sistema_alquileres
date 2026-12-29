# -*- coding: utf-8 -*-
"""
ui_alquileres.py
----------------
Pestaña Alquileres y sus diálogos: alta/edición, renovación e historial de aumentos.
"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMenu, QMessageBox, QPushButton, QSpinBox, QTabWidget, QVBoxLayout,
                               QWidget)

from dominio import alquileres as A
from nucleo import config
from dominio import indices
from dominio import correo
from ui.comun import Poblando, aceptar_cancelar, botones, buscador, celda, tabla, textos_con_selector
from ui.maestro import pedir_maestro
from nucleo.utils import a_float, fmt_decimal, fmt_pesos, mes_actual, periodo_texto, sumar_meses
from ui.base import aviso_sin_internet, qdate_a_periodo, selector_mes


class DialogoAlquiler(QDialog):
    """Alta y edición de un alquiler: contrato, mails y lo que lleva su recibo."""

    def __init__(self, parent=None, alquiler=None):
        super().__init__(parent)
        self.setWindowTitle("Editar alquiler" if alquiler else "Nuevo alquiler")
        self.setMinimumWidth(520)
        a = alquiler or {}
        self._id = a.get("id")
        raiz = QVBoxLayout(self)
        aviso = QFormLayout()
        aviso_sin_internet(aviso)
        raiz.addLayout(aviso)
        pestanas = QTabWidget()
        raiz.addWidget(pestanas)

        # --- Contrato ---
        c = QWidget(); f = QFormLayout(c)
        self.codigo = QLineEdit(a.get("codigo") or ("" if a else A.siguiente_codigo()))
        self.codigo.setMaximumWidth(120)
        self.codigo.setToolTip("El número de cliente con el que la inmobiliaria identifica este alquiler. Tiene que ser único.")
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
        f.addRow("N° de cliente:", self.codigo)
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
                                          variables=A.VARIABLES_TEXTO)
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
        d = dict(codigo=self.codigo.text().strip(), direccion=self.direccion.text().strip(), inquilino=self.inquilino.text().strip(),
                 propietario=self.propietario.text().strip(), inicio=qdate_a_periodo(self.inicio.date()),
                 monto_inicial=monto, periodo_meses=self.periodo.value(), indice=self.indice.currentText(),
                 duracion_meses=self.duracion.value(), notas=self.notas.text().strip(),
                 servicios=";".join(n for n, w in self.serv.items() if w.isChecked()),
                 servicios_extra=self.serv_extra.text().strip(), texto_servicios=self.texto_serv.text().strip(),
                 **{col: w.toPlainText().strip() for col, w in self.textos.items()})
        try:
            A._validar(d, self._id)
        except ValueError as e:
            return QMessageBox.warning(self, config.APP_TITULO, str(e))
        otro = A.direccion_repetida(d["direccion"], self._id)
        if otro and QMessageBox.question(
                self, config.APP_TITULO, f"Ya hay un alquiler cargado en «{otro['direccion']}» (inquilino: "
                f"{otro['inquilino']}{', terminado' if not otro['activo'] else ''}).\n\n"
                "Si es una renovación, usá «Renovar contrato» en lugar de cargarlo de nuevo.\n\n¿Cargarlo igual?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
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
        self.t = tabla(["N° cliente", "Dirección", "Inquilino", "Propietario", "Arranque", "Valor inicial", "Cada", "Índice",
                        "Monto actual", "Próx. aumento", "Vence contrato", "Estado"], estirar=(1, 2, 3),
                       vacio="Todavía no hay alquileres: tocá «Nuevo» para cargar el primero.")
        b = botones(barra, (("Nuevo", self.nuevo), ("Editar", self.editar), ("Generar recibo", self.generar_recibo),
                            ("Recibos del mes...", app.recibos_del_mes),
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
                vals = [a["codigo"] or "-", a["direccion"], a["inquilino"], a["propietario"], periodo_texto(a["inicio"]).title(),
                        "$ " + fmt_pesos(a["monto_inicial"]), f"{a['periodo_meses']} m.", a["indice"],
                        "$ " + fmt_pesos(monto), "-" if fin else periodo_texto(prox).title(),
                        periodo_texto(vence).title() if vence else "-",
                        "Terminado" if not a["activo"] else "Activo"]
                orden = [int(a["codigo"]) if a["codigo"].isdigit() else 10**9, a["direccion"].lower(), a["inquilino"].lower(), a["propietario"].lower(), a["inicio"],
                         a["monto_inicial"], a["periodo_meses"], a["indice"], monto, "9999-99" if fin else prox,
                         vence or "9999-99", a["activo"]]
                color = "#d9d9d9" if not a["activo"] else "#fff2cc" if prox <= hoy and not fin else None
                for j, v in enumerate(vals):
                    t.setItem(i, j, celda(v, derecha=j in (0, 5, 8), color=color, orden=orden[j]))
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
