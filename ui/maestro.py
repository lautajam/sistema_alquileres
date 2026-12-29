# -*- coding: utf-8 -*-
"""
ui_maestro.py
-------------
Pantallas del control maestro.

Regla: cada alta, edición o borrado (y aplicar un aumento, cargar un índice, tocar la configuración) pide la
contraseña maestra, SALVO que el "control maestro" esté activo. Se activa a propósito desde Archivo → Control
maestro, y queda activo hasta que se bloquee o se cierre el programa. Ingresar la contraseña para una acción
NO deja el control activo.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QVBoxLayout)

from nucleo import config
from dominio import maestro
from ui.comun import aceptar_cancelar


def _campo_password():
    w = QLineEdit()
    w.setEchoMode(QLineEdit.Password)
    return w


class DialogoCrearMaestro(QDialog):
    """Crea la contraseña maestra, o la cambia si ya existe (pide la actual)."""

    def __init__(self, parent=None, cambiar=False):
        super().__init__(parent)
        self.setWindowTitle("Cambiar contraseña maestra" if cambiar else "Crear contraseña maestra")
        self.setMinimumWidth(420)
        self.cambiar = cambiar
        f = QFormLayout(self)
        f.addRow(QLabel("Protege las altas, ediciones y borrados." if not cambiar else
                        "Podés cambiar la contraseña y la pregunta de seguridad."))
        self.actual = _campo_password()
        if cambiar:
            f.addRow("Contraseña actual:", self.actual)
        self.pw = _campo_password()
        self.pw2 = _campo_password()
        self.pregunta = QLineEdit(maestro.obtener_pregunta() or "" if cambiar else "")
        self.respuesta = QLineEdit()
        f.addRow("Contraseña nueva:" if cambiar else "Contraseña:", self.pw)
        f.addRow("Repetir:", self.pw2)
        f.addRow("Pregunta de seguridad:", self.pregunta)
        f.addRow("Respuesta:", self.respuesta)
        f.addRow(QLabel("La pregunta sirve para recuperar la contraseña si te la olvidás."))
        aceptar_cancelar(f, self._ok, self.reject)

    def _ok(self):
        if self.cambiar and not maestro.verificar_password(self.actual.text(), "cambiar la contraseña maestra"):
            return QMessageBox.warning(self, config.APP_TITULO, "La contraseña actual no es correcta.")
        if self.pw.text() != self.pw2.text():
            return QMessageBox.warning(self, config.APP_TITULO, "Las contraseñas no coinciden.")
        try:
            maestro.crear(self.pw.text(), self.pregunta.text(), self.respuesta.text())
        except ValueError as e:
            return QMessageBox.warning(self, config.APP_TITULO, str(e))
        self.accept()


class DialogoRecuperarMaestro(QDialog):
    """Olvidé la contraseña: se responde la pregunta de seguridad y se elige una nueva."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Recuperar contraseña maestra")
        self.setMinimumWidth(420)
        f = QFormLayout(self)
        f.addRow("Pregunta de seguridad:", QLabel(maestro.obtener_pregunta() or ""))
        self.respuesta = QLineEdit()
        self.pw = _campo_password()
        self.pw2 = _campo_password()
        f.addRow("Tu respuesta:", self.respuesta)
        f.addRow("Contraseña nueva:", self.pw)
        f.addRow("Repetir:", self.pw2)
        aceptar_cancelar(f, self._ok, self.reject)

    def _ok(self):
        if not maestro.verificar_respuesta(self.respuesta.text()):
            return QMessageBox.warning(self, config.APP_TITULO, "La respuesta no es correcta.")
        if self.pw.text() != self.pw2.text():
            return QMessageBox.warning(self, config.APP_TITULO, "Las contraseñas no coinciden.")
        try:
            maestro.crear(self.pw.text(), maestro.obtener_pregunta(), self.respuesta.text())
        except ValueError as e:
            return QMessageBox.warning(self, config.APP_TITULO, str(e))
        QMessageBox.information(self, config.APP_TITULO, "Listo: ya podés usar la contraseña nueva.")
        self.accept()


class DialogoPedirPassword(QDialog):
    """Pide la contraseña maestra para una acción. Tiene el acceso a 'Olvidé mi contraseña'."""

    def __init__(self, parent, motivo):
        super().__init__(parent)
        self.setWindowTitle("Contraseña maestra")
        self.setMinimumWidth(380)
        f = QFormLayout(self)
        f.addRow(QLabel(f"Ingresá la contraseña maestra para {motivo}."))
        self.pw = _campo_password()
        f.addRow("Contraseña:", self.pw)
        olvide = QPushButton("Olvidé mi contraseña")
        olvide.setFlat(True)
        olvide.setCursor(Qt.PointingHandCursor)
        olvide.setStyleSheet("QPushButton { color: #3b82f6; text-decoration: underline; border: none; "
                             "background: transparent; padding: 0; font-size: 11px; }"
                             "QPushButton:hover { color: #60a5fa; }")
        olvide.clicked.connect(lambda: DialogoRecuperarMaestro(self).exec())
        fila_olvide = QHBoxLayout()
        fila_olvide.addStretch(1)
        fila_olvide.addWidget(olvide)
        f.addRow(fila_olvide)
        aceptar_cancelar(f, self._ok, self.reject)
        self.motivo = motivo

    def _ok(self):
        if maestro.verificar_password(self.pw.text(), self.motivo):
            return self.accept()
        QMessageBox.warning(self, config.APP_TITULO, "Contraseña incorrecta.")
        self.pw.clear()
        self.pw.setFocus()


def pedir_maestro(parent, motivo):
    """
    True si se puede seguir con la acción: el control maestro está activo, o se ingresó bien la contraseña.
    (Ingresarla acá vale solo para esta acción: no activa el control maestro.)
    """
    if maestro.esta_activo():
        return True
    if not maestro.existe():
        # primera vez: se crea la contraseña y se sigue con la acción
        return DialogoCrearMaestro(parent).exec() == QDialog.Accepted
    return DialogoPedirPassword(parent, motivo).exec() == QDialog.Accepted


class VentanaControlMaestro(QDialog):
    """Estado del control maestro y sus acciones: activar, bloquear, cambiar la contraseña."""

    def __init__(self, parent, al_cambiar=None):
        super().__init__(parent)
        self.al_cambiar = al_cambiar
        self.setWindowTitle("Control maestro")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        self.estado = QLabel()
        self.estado.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.estado)
        self.explica = QLabel()
        self.explica.setWordWrap(True)
        lay.addWidget(self.explica)
        fila = QHBoxLayout()
        self.b_activar = QPushButton("Activar")
        self.b_activar.clicked.connect(self._activar)
        self.b_bloquear = QPushButton("Bloquear")
        self.b_bloquear.clicked.connect(self._bloquear)
        self.b_cambiar = QPushButton("Cambiar contraseña")
        self.b_cambiar.clicked.connect(self._cambiar)
        for b in (self.b_activar, self.b_bloquear, self.b_cambiar):
            fila.addWidget(b)
        lay.addLayout(fila)
        cerrar = QPushButton("Cerrar")
        cerrar.clicked.connect(self.accept)
        lay.addWidget(cerrar)
        self._refrescar()

    def _refrescar(self):
        if not maestro.existe():
            self.estado.setText("SIN CONTRASEÑA MAESTRA")
            self.estado.setStyleSheet("font-size: 14pt; font-weight: bold; color: #fbbf24;")
            self.explica.setText("Todavía no creaste una contraseña maestra. Creala para proteger las altas, "
                                 "ediciones y borrados.")
            self.b_activar.setText("Crear contraseña")
            self.b_bloquear.setEnabled(False)
            self.b_cambiar.setEnabled(False)
        elif maestro.esta_activo():
            self.estado.setText("ACTIVO: no se pide la contraseña")
            self.estado.setStyleSheet("font-size: 14pt; font-weight: bold; color: #4ade80;")
            self.explica.setText("Mientras esté activo no se pide la contraseña en cada acción. Se bloquea solo al "
                                 "cerrar el programa.")
            self.b_activar.setText("Activar")
            self.b_activar.setEnabled(False)
            self.b_bloquear.setEnabled(True)
            self.b_cambiar.setEnabled(True)
        else:
            self.estado.setText("BLOQUEADO: se pide la contraseña en cada acción")
            self.estado.setStyleSheet("font-size: 14pt; font-weight: bold; color: #f87171;")
            self.explica.setText("Activalo si vas a hacer varios cambios seguidos y no querés escribir la "
                                 "contraseña cada vez.")
            self.b_activar.setText("Activar")
            self.b_activar.setEnabled(True)
            self.b_bloquear.setEnabled(False)
            self.b_cambiar.setEnabled(True)
        if self.al_cambiar:
            self.al_cambiar()

    def _activar(self):
        if not maestro.existe():
            if DialogoCrearMaestro(self).exec() == QDialog.Accepted:
                maestro.activar()
        elif DialogoPedirPassword(self, "activar el control maestro").exec() == QDialog.Accepted:
            maestro.activar()
        self._refrescar()

    def _bloquear(self):
        maestro.desactivar()
        self._refrescar()

    def _cambiar(self):
        if DialogoCrearMaestro(self, cambiar=True).exec() == QDialog.Accepted:
            QMessageBox.information(self, config.APP_TITULO, "Contraseña cambiada.")
        self._refrescar()
