# -*- coding: utf-8 -*-
"""
ui_recibos.py
-------------
Pestaña Recibos (historial y envío por mail) y los diálogos para emitir un recibo.
"""

import os
from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QMenu, QMessageBox, QPushButton, QVBoxLayout, QWidget)

from dominio import alquileres as A
from nucleo import config
from dominio import correo
from ui.comun import ItemOrden, Poblando, aceptar_cancelar, abrir_archivo, botones, buscador, celda, tabla
from ui.maestro import pedir_maestro
from ui.mail import enviar_varios_ui
from nucleo.utils import a_float, fmt_fecha, fmt_pesos, mes_actual, periodo_texto, plural
from ui.base import aviso_sin_internet, qdate_a_periodo, selector_mes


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


class DialogoRecibosDelMes(QDialog):
    """Elegir de qué alquileres hacer el recibo de un mes (y si se mandan por mail al terminar)."""

    def __init__(self, parent, periodo=None):
        super().__init__(parent)
        self.resultado = None
        self.setWindowTitle("Recibos del mes")
        self.resize(780, 560)
        lay = QVBoxLayout(self)
        fila = QHBoxLayout()
        fila.addWidget(QLabel("Mes que se cobra:"))
        self.mes = selector_mes(periodo)
        fila.addWidget(self.mes)
        fila.addStretch(1)
        botones(fila, (("Tildar todos", lambda: self._tildar(True)), ("Destildar todos", lambda: self._tildar(False))))
        lay.addLayout(fila)
        self.t = tabla(["Hacer", "Dirección", "Inquilino", "Importe", "Estado"], estirar=(1, 2),
                       vacio="No hay alquileres con contrato vigente en ese mes.")
        self.t.horizontalHeader().setSortIndicatorShown(False)
        self.t.itemChanged.connect(self._contar)
        lay.addWidget(self.t)
        self.mail = QCheckBox("Mandarlos por mail al terminar (a los que tengan mails cargados)")
        self.mail.setEnabled(correo.existe_smtp())
        if not correo.existe_smtp():
            self.mail.setToolTip("Primero configurá la cuenta de mail (menú Mail → Configuración del mail).")
        lay.addWidget(self.mail)
        self.info = QLabel()
        lay.addWidget(self.info)
        sub = QFormLayout()
        aceptar_cancelar(sub, self._ok, self.reject)
        lay.addLayout(sub)
        self.mes.dateChanged.connect(self._cargar)
        self._cargar()

    def _periodo(self):
        return qdate_a_periodo(self.mes.date())

    def _cargar(self):
        periodo = self._periodo()
        emitidos = A.recibos_del_periodo(periodo)
        self.filas = A.estado_del_mes(periodo)
        self.t.blockSignals(True)
        self.t.setRowCount(len(self.filas))
        for i, e in enumerate(self.filas):
            a = e["alquiler"]
            if a["id"] in emitidos or e["hecho"]:
                estado, color, hacer = "Ya tiene recibo", "#c6efce", False
            elif e["monto"] is None:
                estado, color, hacer = "Falta definir el monto (aplicá el aumento)", "#ffeb9c", None
            else:
                estado, color, hacer = "Falta hacer", None, True
            casilla = ItemOrden()
            casilla.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled if hacer is not None else Qt.NoItemFlags)
            casilla.setCheckState(Qt.Checked if hacer else Qt.Unchecked)
            self.t.setItem(i, 0, casilla)
            self.t.setItem(i, 1, celda(a["direccion"], color=color))
            self.t.setItem(i, 2, celda(a["inquilino"], color=color))
            self.t.setItem(i, 3, celda("$ " + fmt_pesos(e["monto"]) if e["monto"] is not None else "-", True, color))
            self.t.setItem(i, 4, celda(estado, color=color))
        self.t.blockSignals(False)
        self.t._vacio.actualizar()
        self._contar()

    def _tildar(self, marcar):
        self.t.blockSignals(True)
        for i, e in enumerate(self.filas):
            it = self.t.item(i, 0)
            if it.flags() & Qt.ItemIsUserCheckable:
                it.setCheckState(Qt.Checked if marcar else Qt.Unchecked)
        self.t.blockSignals(False)
        self._contar()

    def _elegidos(self):
        return [e for i, e in enumerate(self.filas) if self.t.item(i, 0).checkState() == Qt.Checked]

    def _contar(self, *_):
        n = len(self._elegidos())
        self.info.setText(f"{plural(n, 'recibo')} para hacer.")

    def _ok(self):
        elegidos = self._elegidos()
        if not elegidos:
            return QMessageBox.information(self, config.APP_TITULO, "Tildá al menos un alquiler.")
        self.resultado = dict(periodo=self._periodo(), items=[(e["alquiler"], e["monto"]) for e in elegidos],
                              mandar=self.mail.isChecked())
        self.accept()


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
        botones(barra, (("Anular recibo", self.anular),), peligro=("Anular recibo",))
        lay.addLayout(barra)
        self._cargando = True                       # hasta terminar de armar los filtros
        filtros = QHBoxLayout()
        self.f_mes, self.f_alq, self.f_mail = QComboBox(), QComboBox(), QComboBox()
        for etiqueta, combo in (("Mes:", self.f_mes), ("Alquiler:", self.f_alq), ("Mail:", self.f_mail)):
            filtros.addWidget(QLabel(etiqueta))
            filtros.addWidget(combo)
            combo.setMinimumWidth(150)
            combo.currentIndexChanged.connect(self._filtro_cambio)
        for texto, clave in (("Todos", None), ("Sin enviar", "sin"), ("Enviado completo", "enviado"),
                             ("Enviado a algunos", "parcial"), ("Falló el envío", "fallo"), ("Anulados", "anulado")):
            self.f_mail.addItem(texto, clave)
        filtros.addStretch(1)
        self.info = QLabel()
        filtros.addWidget(self.info)
        lay.addLayout(filtros)
        self._cargando = False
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
        if r and r["alquiler_id"] and not r["anulado"]:
            tildado = r["numero"] in self._tildados
            m.addAction("Destildar" if tildado else "Tildar para enviar",
                        lambda: self.t.item(fila, 0).setCheckState(Qt.Unchecked if tildado else Qt.Checked))
        if r and not r["anulado"]:
            m.addSeparator()
            m.addAction("Anular recibo", self.anular)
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

    def _filtro_cambio(self, *_):
        if not self._cargando:
            self.refrescar()

    def _llenar_filtro(self, combo, opciones):
        """Vuelve a cargar un filtro dejando elegida la opción que estaba (si sigue existiendo)."""
        actual = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("Todos", None)
        for texto, clave in opciones:
            combo.addItem(texto, clave)
        i = combo.findData(actual)
        combo.setCurrentIndex(max(i, 0))
        combo.blockSignals(False)

    @staticmethod
    def _clave_estado(estado):
        return ("anulado" if estado == "ANULADO" else "parcial" if estado.startswith("Enviado a") else
                "enviado" if estado.startswith("Enviado") else "fallo" if estado.startswith("Falló") else
                "sin" if estado.startswith("Sin") else None)

    def refrescar(self):
        todos = A.recibos()
        hoy = date.today().isoformat()
        base = [r for r in todos if r["fecha"] == hoy] if self.b_recientes.isChecked() else todos
        self._cargando = True
        self._llenar_filtro(self.f_mes, [(periodo_texto(m).title(), m) for m in sorted({r["periodo"] for r in base if r["periodo"]}, reverse=True)])
        self._llenar_filtro(self.f_alq, sorted({(r["direccion"], r["direccion"]) for r in base}, key=lambda x: x[0].lower()))
        self._cargando = False
        envios = correo.estado_envios()
        direcciones, estados = {}, {}
        for r in base:
            if r["anulado"]:
                estados[r["numero"]] = "ANULADO"
            elif not r["alquiler_id"]:
                estados[r["numero"]] = "-"
            else:
                if r["alquiler_id"] not in direcciones:
                    direcciones[r["alquiler_id"]] = [d.lower() for d in correo.direcciones_de(r["alquiler_id"])]
                estados[r["numero"]] = _estado_envio(envios.get(str(r["numero"])), direcciones[r["alquiler_id"]])
        mes, alq, mail = self.f_mes.currentData(), self.f_alq.currentData(), self.f_mail.currentData()
        self.datos = [r for r in base if (not mes or r["periodo"] == mes) and (not alq or r["direccion"] == alq)
                      and (not mail or self._clave_estado(estados[r["numero"]]) == mail)]
        self._por_numero = {r["numero"]: r for r in self.datos}
        with Poblando(self.t) as t:
            t.setRowCount(len(self.datos))
            for i, r in enumerate(self.datos):
                estado = estados[r["numero"]]
                anulado = bool(r["anulado"])
                color = ("#d9d9d9" if anulado else "#fff2cc" if estado.startswith("Enviado a") else
                         "#c6efce" if estado.startswith("Enviado") else "#f8cbad" if estado.startswith("Falló") else None)
                tildado = r["numero"] in self._tildados
                casilla = ItemOrden()
                casilla.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable if anulado else
                                 Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                casilla.setCheckState(Qt.Checked if tildado and not anulado else Qt.Unchecked)
                casilla.setData(Qt.UserRole, r["numero"])
                casilla.setData(Qt.UserRole + 1, 0 if tildado else 1)
                t.setItem(i, 0, casilla)
                if r["periodo"]:
                    periodo = periodo_texto(r["periodo"]).title()
                else:
                    periodo = r["periodo_texto"] or "-"
                sin_importe = r["tipo"] == "blanco" or (r["tipo"] == "manual" and not r["importe"])
                vals = [r["numero"], fmt_fecha(r["fecha"]), periodo, r["direccion"], r["inquilino"],
                        "-" if sin_importe else "$ " + fmt_pesos(r["importe"]), estado]
                orden = [r["numero"], r["fecha"], r["periodo"] or periodo, r["direccion"].lower(), r["inquilino"].lower(),
                         0 if sin_importe else r["importe"], estado]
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
            r = self._por_numero[numero]
            if marcar and (not r["alquiler_id"] or r["anulado"]):      # en blanco o anulado: no se manda, no se tilda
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

    def anular(self):
        """Anula el recibo elegido: conserva el número y estampa «ANULADO» en el PDF."""
        r = self._actual()
        if not r:
            return QMessageBox.information(self, config.APP_TITULO, "Elegí un recibo de la lista.")
        if r["anulado"]:
            return QMessageBox.information(self, config.APP_TITULO, "Ese recibo ya está anulado.")
        if not pedir_maestro(self, "anular un recibo"):
            return
        if QMessageBox.question(self, config.APP_TITULO, f"¿Anular el recibo N° {r['numero']} ({r['direccion']})?\n"
                                "El número no se reutiliza y el PDF queda con el sello ANULADO. No se puede deshacer."
                                ) != QMessageBox.Yes:
            return
        A.anular_recibo(r["numero"])
        self._tildados.discard(r["numero"])
        if r["archivo"] and os.path.isfile(r["archivo"]):
            try:
                from dominio import pdf_generator
                pdf_generator.estampar_anulado(r["archivo"])
            except Exception as e:
                QMessageBox.warning(self, config.APP_TITULO, f"El recibo quedó anulado, pero no se pudo poner el "
                                    f"sello en el PDF:\n{e}")
        self.app.refrescar()

    def abrir(self):
        r = self._actual()
        if not r:
            return
        ruta = r["archivo"]
        if ruta and os.path.isfile(ruta):
            abrir_archivo(ruta)
        else:
            QMessageBox.information(self, config.APP_TITULO, "El PDF de este recibo ya no está en la carpeta recibos/.")
