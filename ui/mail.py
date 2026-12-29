# -*- coding: utf-8 -*-
"""
ui_mail.py
----------
Pantallas del envío de recibos por mail: configuración de la cuenta (SMTP), texto del mail, copia (CC),
registro de envíos y el envío de un recibo (con confirmación de a quién se manda).
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QProgressDialog, QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QTabWidget, QVBoxLayout, QWidget)

from dominio import alquileres as A
from nucleo import config
from dominio import correo
from ui.comun import (BotonesVariables, aceptar_cancelar, botones, celda, cuadro_vista_previa, tabla,
                      vista_previa)
from nucleo.utils import plural


class DialogoSMTP(QDialog):
    """Cuenta desde la que salen los mails."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configuración del mail")
        self.setMinimumWidth(500)
        d = correo.get_smtp()
        f = QFormLayout(self)
        self.proveedor = QComboBox()
        self.proveedor.addItem("Otro (escribir a mano)")
        self.proveedor.addItems(list(correo.PROVEEDORES))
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
        for i, (_nombre, (servidor, _p, _t)) in enumerate(correo.PROVEEDORES.items(), start=1):
            if d["servidor"].strip().lower() == servidor:         # reconoce el proveedor ya guardado
                self.proveedor.setCurrentIndex(i)
        self.proveedor.currentIndexChanged.connect(self._proveedor)
        f.addRow("Proveedor:", self.proveedor)
        f.addRow("Servidor SMTP:", self.servidor)
        f.addRow("Puerto:", self.puerto)
        f.addRow("Usuario (mail):", self.usuario)
        f.addRow("Contraseña:", self.password)
        f.addRow("Seguridad:", self.tls)
        ayuda = QLabel("Con Gmail, Outlook y Yahoo hay que usar una «contraseña de aplicación» (se crea en la "
                       "configuración de seguridad de la cuenta), no la contraseña normal.\n"
                       "La contraseña se guarda cifrada y solo se puede leer desde este usuario de Windows.")
        ayuda.setWordWrap(True)
        f.addRow(ayuda)
        fila = QHBoxLayout()
        botones(fila, (("Probar conexión", self._probar), ("Mandarme un mail de prueba", self._prueba)))
        f.addRow(fila)
        c = correo.get_copia()
        self.yo_activa = QCheckBox("Mandarme una copia oculta de cada recibo que se envíe (para chequear que salga bien)")
        self.yo_activa.setChecked(c["activa"])
        self.yo_email = QLineEdit(c["email"])
        self.yo_email.setPlaceholderText("tu_mail@ejemplo.com")
        f.addRow(self.yo_activa)
        f.addRow("Mi mail:", self.yo_email)
        aceptar_cancelar(f, self._ok, self.reject)

    def _proveedor(self, i):
        """Elegir un proveedor completa solo el servidor, el puerto y la seguridad."""
        if i <= 0:
            return
        servidor, puerto, seguridad = correo.PROVEEDORES[self.proveedor.currentText()]
        self.servidor.setText(servidor)
        self.puerto.setText(puerto)
        self.tls.setCurrentText(seguridad)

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

    def _prueba(self):
        datos = {**self._datos(), "puerto": self.puerto.text() or "0"}
        usuario = datos["usuario"].strip()
        if not correo.es_email_valido(usuario):
            return QMessageBox.warning(self, config.APP_TITULO,
                                       "Primero escribí tu mail en «Usuario (mail)»: ahí te llega la prueba.")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            ok, error = correo.enviar_prueba(datos, usuario)
        finally:
            QApplication.restoreOverrideCursor()
        if ok:
            QMessageBox.information(self, config.APP_TITULO, f"Listo: te mandé un mail de prueba a {usuario}.\n"
                                    "Revisá tu bandeja de entrada (y el correo no deseado).")
        else:
            QMessageBox.warning(self, config.APP_TITULO, f"No se pudo mandar el mail de prueba:\n\n{error}")

    def _ok(self):
        try:
            correo.guardar_smtp(self._datos())
            correo.guardar_copia(self.yo_email.text(), self.yo_activa.isChecked())
        except (ValueError, OSError) as e:
            return QMessageBox.warning(self, config.APP_TITULO, str(e))
        self.accept()


class DialogoPlantillaMail(QDialog):
    """Título (asunto) y cuerpo del mail: uno común y uno para cada mes especial del contrato, en pestañas."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Texto del mail")
        self.setMinimumWidth(580)
        asunto, cuerpo = correo.get_plantilla()
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Lo que va entre llaves se reemplaza en cada envío por los datos del recibo."))
        self.pestanas = QTabWidget()
        lay.addWidget(self.pestanas)
        self.campos = {}                       # tipo -> (asunto, cuerpo)
        self._pestana("comun", "Común", asunto, cuerpo, "Se manda en todos los meses.")
        guardados = correo.get_mensajes_especiales()
        for tipo, titulo in correo.MENSAJES_ESPECIALES:
            self._pestana(tipo, titulo, *guardados[tipo],
                          "Se manda en ese mes en lugar del común. Lo que dejes vacío se completa con el común.")
        fila = QHBoxLayout()
        botones(fila, (("Volver al texto original", self._defecto),))
        fila.addStretch(1)
        lay.addLayout(fila)
        f2 = QFormLayout()
        aceptar_cancelar(f2, self._ok, self.reject)
        lay.addLayout(f2)

    def _pestana(self, tipo, titulo, asunto, cuerpo, ayuda):
        w = QWidget()
        f = QFormLayout(w)
        f.addRow(QLabel(ayuda))
        a, c = QLineEdit(asunto), QPlainTextEdit(cuerpo)
        c.setMinimumHeight(120)
        f.addRow("Título:", a)
        f.addRow("Cuerpo:", c)
        f.addRow(BotonesVariables(correo.VARIABLES, [a, c]))
        prev = cuadro_vista_previa()
        f.addRow("Vista previa:", prev)

        def actualizar(*_):
            if not a.text().strip() and not c.toPlainText().strip():
                prev.setText("(vacío: se manda el texto Común)" if tipo != "comun" else "(vacío: se usa el texto original)")
            else:
                prev.setText(vista_previa(a.text(), correo.VARIABLES) + "\n\n" + vista_previa(c.toPlainText(), correo.VARIABLES))
        a.textChanged.connect(actualizar)
        c.textChanged.connect(actualizar)
        actualizar()
        self.campos[tipo] = (a, c)
        self.pestanas.addTab(w, titulo)

    def _defecto(self):
        a, c = self.campos["comun"]
        a.setText(correo.ASUNTO_DEFECTO)
        c.setPlainText(correo.CUERPO_DEFECTO)
        for tipo, _t in correo.MENSAJES_ESPECIALES:
            self.campos[tipo][0].clear()
            self.campos[tipo][1].clear()

    def _ok(self):
        try:
            a, c = self.campos["comun"]
            correo.set_plantilla(a.text(), c.toPlainText())
            correo.set_mensajes_especiales({t: (x.text(), y.toPlainText()) for t, (x, y) in self.campos.items()
                                            if t != "comun"})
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
    if recibo.get("anulado"):
        QMessageBox.information(parent, config.APP_TITULO, "Este recibo está anulado: no se puede mandar.")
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
             (f"\n\nCon copia oculta a: {cc}" if cc else "") + "\n\n¿Enviar?")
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
    termina con un resumen. Devuelve el conjunto de números de recibo que salieron completos (a todas sus direcciones).
    """
    if not correo.existe_smtp():
        QMessageBox.warning(parent, config.APP_TITULO, "Primero configurá la cuenta de mail (menú Mail → "
                                                       "Configuración del mail).")
        return set()
    plan, omitidos = [], []
    for r in recibos:
        if r.get("anulado"):
            omitidos.append(f"N° {r['numero']}: está anulado")
            continue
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
        return set()
    cc = correo.obtener_cc()
    lineas = [f"N° {r['numero']}  {r['direccion']}  →  {', '.join(d)}" for r, d in plan]
    texto = (f"Se mandan {plural(len(plan), 'recibo')} ({plural(sum(len(d) for _, d in plan), 'mail')}):\n\n" +
             "\n".join(lineas[:15]) + (f"\n... y {len(lineas) - 15} más" if len(lineas) > 15 else "") +
             (f"\n\nCon copia oculta a: {cc} (una por recibo)" if cc else "") +
             ("\n\nNo se mandan:\n" + "\n".join(omitidos) if omitidos else "") + "\n\n¿Enviar?")
    if QMessageBox.question(parent, "Enviar por mail", texto) != QMessageBox.Yes:
        return set()

    progreso = QProgressDialog("Enviando...", "Cancelar", 0, len(plan), parent)
    progreso.setWindowTitle("Enviando recibos")
    progreso.setWindowModality(Qt.WindowModal)
    progreso.setMinimumDuration(0)
    bien, mal, cancelado, completos = 0, [], False, set()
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
            completos.add(r["numero"])
        else:
            mal.extend(f"N° {r['numero']} → {dest}: {detalle}" for dest, ok, detalle in resultados if not ok)
    progreso.setValue(len(plan))
    resumen = f"Enviados correctamente: {bien} de {plural(len(plan), 'recibo')}."
    if cancelado:
        resumen += "\nSe canceló: los que faltaban no se mandaron."
    if mal:
        resumen += "\n\nNo se pudieron mandar:\n" + "\n".join(mal)
    (QMessageBox.information if not mal and not cancelado else QMessageBox.warning)(parent, config.APP_TITULO, resumen)
    return completos
