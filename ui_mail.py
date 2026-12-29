# -*- coding: utf-8 -*-
"""
ui_mail.py
----------
Pantallas del envío de recibos por mail: configuración de la cuenta (SMTP), texto del mail, copia (CC),
registro de envíos y el envío de un recibo (con confirmación de a quién se manda).
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QProgressDialog, QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout)

import alquileres as A
import config
import correo
from ui_comun import aceptar_cancelar, botones, celda, tabla


class DialogoSMTP(QDialog):
    """Cuenta desde la que salen los mails."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configuración del mail")
        self.setMinimumWidth(480)
        d = correo.get_smtp()
        f = QFormLayout(self)
        self.servidor = QLineEdit(d["servidor"])
        self.servidor.setPlaceholderText("Ej: smtp.gmail.com")
        self.puerto = QLineEdit(d["puerto"] or "587")
        self.usuario = QLineEdit(d["usuario"])
        self.usuario.setPlaceholderText("tu_cuenta@gmail.com")
        self.password = QLineEdit(d["password"])
        self.password.setEchoMode(QLineEdit.Password)
        self.tls = QComboBox()
        self.tls.addItems(correo.SEGURIDADES)
        self.tls.setCurrentText(d["tls"] or "STARTTLS")
        f.addRow("Servidor SMTP:", self.servidor)
        f.addRow("Puerto:", self.puerto)
        f.addRow("Usuario (mail):", self.usuario)
        f.addRow("Contraseña:", self.password)
        f.addRow("Seguridad:", self.tls)
        ayuda = QLabel("Gmail: servidor smtp.gmail.com, puerto 587, seguridad STARTTLS. Con Gmail hay que usar una "
                       "«contraseña de aplicación» (Cuenta de Google → Seguridad), no la contraseña normal.\n"
                       "La contraseña se guarda cifrada y solo se puede leer desde este usuario de Windows.")
        ayuda.setWordWrap(True)
        f.addRow(ayuda)
        probar = QPushButton("Probar conexión")
        probar.clicked.connect(self._probar)
        f.addRow(probar)
        aceptar_cancelar(f, self._ok, self.reject)

    def _datos(self):
        return {"servidor": self.servidor.text(), "puerto": self.puerto.text(), "usuario": self.usuario.text(),
                "password": self.password.text(), "tls": self.tls.currentText()}

    def _probar(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            ok, msg = correo.probar_conexion({**self._datos(), "puerto": self.puerto.text() or "0"})
        finally:
            QApplication.restoreOverrideCursor()
        (QMessageBox.information if ok else QMessageBox.warning)(
            self, config.APP_TITULO, msg if ok else f"No se pudo conectar:\n\n{msg}")

    def _ok(self):
        try:
            correo.guardar_smtp(self._datos())
        except (ValueError, OSError) as e:
            return QMessageBox.warning(self, config.APP_TITULO, str(e))
        self.accept()


class DialogoPlantillaMail(QDialog):
    """Asunto y cuerpo del mail, con variables."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Texto del mail")
        self.setMinimumWidth(560)
        asunto, cuerpo = correo.get_plantilla()
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Variables disponibles (se reemplazan en cada envío): " +
                             ", ".join("{" + v + "}" for v in correo.VARIABLES)))
        f = QFormLayout()
        self.asunto = QLineEdit(asunto)
        self.cuerpo = QPlainTextEdit(cuerpo)
        self.cuerpo.setMinimumHeight(160)
        f.addRow("Asunto:", self.asunto)
        f.addRow("Mensaje:", self.cuerpo)
        lay.addLayout(f)
        fila = QHBoxLayout()
        botones(fila, (("Volver al texto original", self._defecto),))
        fila.addStretch(1)
        lay.addLayout(fila)
        f2 = QFormLayout()
        aceptar_cancelar(f2, self._ok, self.reject)
        lay.addLayout(f2)

    def _defecto(self):
        self.asunto.setText(correo.ASUNTO_DEFECTO)
        self.cuerpo.setPlainText(correo.CUERPO_DEFECTO)

    def _ok(self):
        try:
            correo.set_plantilla(self.asunto.text(), self.cuerpo.toPlainText())
        except ValueError as e:
            return QMessageBox.warning(self, config.APP_TITULO, str(e))
        self.accept()


class DialogoCopiaMail(QDialog):
    """Mail que recibe una copia de cada envío."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Copia de los mails")
        self.setMinimumWidth(420)
        c = correo.get_copia()
        f = QFormLayout(self)
        self.activa = QCheckBox("Mandar una copia (CC) de cada recibo a este mail")
        self.activa.setChecked(c["activa"])
        self.email = QLineEdit(c["email"])
        f.addRow(self.activa)
        f.addRow("Mail de la copia:", self.email)
        aceptar_cancelar(f, self._ok, self.reject)

    def _ok(self):
        try:
            correo.guardar_copia(self.email.text(), self.activa.isChecked())
        except ValueError as e:
            return QMessageBox.warning(self, config.APP_TITULO, str(e))
        self.accept()


class VentanaRegistroEnvios(QDialog):
    """Qué se mandó, a quién y cómo salió."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Registro de envíos")
        self.resize(900, 450)
        lay = QVBoxLayout(self)
        t = tabla(["Fecha", "Recibo", "Alquiler", "Destinatario", "Resultado", "Detalle"])
        filas = correo.get_mails_enviados()
        t.setRowCount(len(filas))
        for i, r in enumerate(filas):
            color = None if r["resultado"] == "OK" else "#f8cbad"
            for j, v in enumerate((r["fecha"], r["numero_recibo"], r["alquiler"], r["destinatario"], r["resultado"],
                                   r["detalle"])):
                t.setItem(i, j, celda(v, color=color))
        lay.addWidget(t)
        if not filas:
            lay.addWidget(QLabel("Todavía no se mandó ningún mail."))
        cerrar = QPushButton("Cerrar")
        cerrar.clicked.connect(self.accept)
        lay.addWidget(cerrar)


def enviar_recibo_ui(parent, recibo):
    """
    Manda un recibo (renglón de la tabla recibos) por mail: confirma a quién se manda, envía y muestra el
    resultado de cada dirección. Devuelve True si se mandó al menos un mail.
    """
    if not correo.existe_smtp():
        QMessageBox.warning(parent, config.APP_TITULO, "Primero configurá la cuenta de mail (menú Mail → "
                                                       "Configuración del mail).")
        return False
    if not recibo.get("alquiler_id"):
        QMessageBox.information(parent, config.APP_TITULO, "Este es un recibo en blanco: no está vinculado a un "
                                                           "alquiler, así que no tiene a quién enviarse.")
        return False
    destinos = correo.direcciones_de(recibo["alquiler_id"])
    if not destinos:
        QMessageBox.warning(parent, config.APP_TITULO, "Este alquiler no tiene mails cargados. Cargalos en la ficha "
                                                       "del alquiler (Alquileres → Editar).")
        return False
    cc = correo.obtener_cc()
    texto = (f"Se manda el recibo N° {recibo['numero']} ({recibo['direccion']}) a:\n\n  " + "\n  ".join(destinos) +
             (f"\n\nCon copia a: {cc}" if cc else "") + "\n\n¿Enviar?")
    if QMessageBox.question(parent, "Enviar por mail", texto) != QMessageBox.Yes:
        return False
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        resultados = correo.enviar_recibo(recibo, cc=cc, alquiler=A.obtener(recibo["alquiler_id"]))
    finally:
        QApplication.restoreOverrideCursor()
    lineas = [f"{'✔' if ok else '✘'} {dest}" + ("" if ok else f"  → {detalle}") for dest, ok, detalle in resultados]
    hubo_ok = any(ok for _, ok, _ in resultados)
    (QMessageBox.information if all(ok for _, ok, _ in resultados) else QMessageBox.warning)(
        parent, config.APP_TITULO, "Resultado del envío:\n\n" + "\n".join(lineas))
    return hubo_ok


def enviar_varios_ui(parent, recibos):
    """
    Manda por mail todos los recibos de la lista (cada uno a las direcciones de su alquiler): confirma qué se
    manda y a quién, avisa cuáles no se pueden mandar (en blanco o sin mails), muestra una barra de avance y
    termina con un resumen. Devuelve la cantidad de recibos enviados con éxito.
    """
    if not correo.existe_smtp():
        QMessageBox.warning(parent, config.APP_TITULO, "Primero configurá la cuenta de mail (menú Mail → "
                                                       "Configuración del mail).")
        return 0
    plan, omitidos = [], []
    for r in recibos:
        if not r.get("alquiler_id"):
            omitidos.append(f"N° {r['numero']}: es un recibo en blanco")
            continue
        destinos = correo.direcciones_de(r["alquiler_id"])
        if destinos:
            plan.append((r, destinos))
        else:
            omitidos.append(f"N° {r['numero']} ({r['direccion']}): no tiene mails cargados")
    if not plan:
        QMessageBox.warning(parent, config.APP_TITULO, "Ninguno de los recibos tildados se puede mandar:\n\n" +
                            "\n".join(omitidos))
        return 0
    cc = correo.obtener_cc()
    lineas = [f"N° {r['numero']}  {r['direccion']}  →  {', '.join(d)}" for r, d in plan]
    texto = (f"Se mandan {len(plan)} recibo(s) ({sum(len(d) for _, d in plan)} mails):\n\n" +
             "\n".join(lineas[:15]) + (f"\n... y {len(lineas) - 15} más" if len(lineas) > 15 else "") +
             (f"\n\nCon copia a: {cc}" if cc else "") +
             ("\n\nNo se mandan:\n" + "\n".join(omitidos) if omitidos else "") + "\n\n¿Enviar?")
    if QMessageBox.question(parent, "Enviar por mail", texto) != QMessageBox.Yes:
        return 0

    progreso = QProgressDialog("Enviando...", "Cancelar", 0, len(plan), parent)
    progreso.setWindowTitle("Enviando recibos")
    progreso.setWindowModality(Qt.WindowModal)
    progreso.setMinimumDuration(0)
    bien, mal, cancelado = 0, [], False
    for i, (r, _destinos) in enumerate(plan):
        progreso.setValue(i)
        progreso.setLabelText(f"Enviando recibo N° {r['numero']} ({r['direccion']})...  {i + 1} de {len(plan)}")
        QApplication.processEvents()
        if progreso.wasCanceled():
            cancelado = True
            break
        resultados = correo.enviar_recibo(r, cc=cc, alquiler=A.obtener(r["alquiler_id"]))
        if all(ok for _, ok, _ in resultados):
            bien += 1
        else:
            mal.extend(f"N° {r['numero']} → {dest}: {detalle}" for dest, ok, detalle in resultados if not ok)
    progreso.setValue(len(plan))
    resumen = f"Enviados correctamente: {bien} de {len(plan)} recibo(s)."
    if cancelado:
        resumen += "\nSe canceló: los que faltaban no se mandaron."
    if mal:
        resumen += "\n\nNo se pudieron mandar:\n" + "\n".join(mal)
    (QMessageBox.information if not mal and not cancelado else QMessageBox.warning)(parent, config.APP_TITULO, resumen)
    return bien
