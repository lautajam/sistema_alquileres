# -*- coding: utf-8 -*-
"""
ui.py
-----
Ventana principal (menús, atajos, recibos, backups y sincronización de índices). Cada pestaña vive en su archivo ui_*.py.
"""

import logging
import os
import re
import tempfile
from datetime import date

from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtGui import QAction, QFont, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton,
                               QTabWidget, QVBoxLayout, QWidget)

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
from ui_comun import abrir_archivo
from ui_mail import DialogoPlantillaMail, DialogoSMTP, VentanaRegistroEnvios, enviar_recibo_ui, enviar_varios_ui
from ui_maestro import VentanaControlMaestro, pedir_maestro
from utils import mes_actual, periodo_texto, plural
from ui_alquileres import PestanaAlquileres
from ui_aumentos import DialogoAvisoAumentos, PestanaAumentos
from ui_base import ESTADO, _ESTILO_AVISO, periodo_a_qdate
from ui_config import DialogoInmobiliaria, DialogoTextosRecibo
from ui_indices import DialogoProgreso, HiloIndices, PestanaIndices
from ui_inicio import DialogoAvisoVencimientos, PestanaInicio
from ui_planilla import PestanaPlanilla
from ui_recibos import DialogoRecibo, DialogoRecibosDelMes, DialogoReciboManual, PestanaRecibos


logger = logging.getLogger(__name__)


class App(QMainWindow):
    def __init__(self):
        super().__init__()
        estilo.aplicar()
        self.setWindowTitle(config.APP_TITULO)
        self.resize(1280, 740)
        self.setFont(QFont("Segoe UI", 10))
        self.tabs = QTabWidget()
        self.t_ini = PestanaInicio(self)
        self.t_alq = PestanaAlquileres(self)
        self.t_aum = PestanaAumentos(self)
        self.t_pla = PestanaPlanilla(self)
        self.t_ind = PestanaIndices(self)
        self.t_rec = PestanaRecibos(self)
        for w, nombre in ((self.t_ini, "Inicio"), (self.t_alq, "Alquileres"), (self.t_aum, "Aumentos"),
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
        self._mes_visto = mes_actual()
        self._reloj = QTimer(self)            # si la app queda abierta de un mes a otro, se actualiza sola
        self._reloj.timeout.connect(self._control_cambio_de_mes)
        self._reloj.start(10 * 60 * 1000)
        if not self._sincronizacion_al_abrir():
            QTimer.singleShot(300, self._aviso_aumentos)
        QTimer.singleShot(500, self._aviso_copia_backup)

    def _control_cambio_de_mes(self):
        """Cada tanto mira si cambió el mes: si pasó, baja los índices y vuelve a avisar de los aumentos."""
        if mes_actual() == self._mes_visto:
            return
        self._mes_visto = mes_actual()
        logger.info("Cambió el mes con la app abierta: %s", self._mes_visto)
        self.t_aum.mes.setDate(periodo_a_qdate(self._mes_visto))
        self._aviso_pendiente = True
        self.refrescar()
        self.statusBar().showMessage(f"Empezó {periodo_texto(self._mes_visto).title()}: se actualizaron los datos.", 10000)
        if not self._sincronizacion_al_abrir():
            QTimer.singleShot(300, self._aviso_aumentos)

    def _aviso_copia_backup(self):
        """Si la última copia del backup a la otra carpeta falló, lo dice (no corta nada, pero hay que enterarse)."""
        error = backup.error_copia()
        if error:
            self.statusBar().showMessage("No se pudo copiar el backup a la otra carpeta: " + error, 20000)

    def ir_a(self, pestana):
        self.tabs.setCurrentWidget(pestana)

    # --- ventana: tamaño, posición y última pestaña se recuerdan ---

    def _ajustes(self):
        return QSettings(os.path.join(config.DATOS_DIR, "ventana.ini"), QSettings.IniFormat)

    def _restaurar_ventana(self):
        try:
            s = self._ajustes()
            geometria = s.value("geometria")
            if geometria is not None:
                self.restoreGeometry(geometria)
            pestana = int(s.value("pestana_v2", 0))
            if 0 <= pestana < self.tabs.count():
                self.tabs.setCurrentIndex(pestana)
        except Exception:
            logger.exception("No se pudo restaurar el tamaño de la ventana")

    def _guardar_ventana(self):
        try:
            s = self._ajustes()
            s.setValue("geometria", self.saveGeometry())
            s.setValue("pestana_v2", self.tabs.currentIndex())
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
        if filas:
            d = DialogoAvisoAumentos(self, filas)
            d.exec()
            if d.ir_a_aumentos:
                self.t_aum.mes.setDate(periodo_a_qdate(mes_actual()))
                self.tabs.setCurrentWidget(self.t_aum)
        self._aviso_vencimientos()

    def _aviso_vencimientos(self):
        """Popup al abrir: contratos que vencen en los próximos 90 días (o ya vencieron). Sin ninguno, no sale."""
        filas = A.contratos_por_vencer(90)
        if not filas:
            return
        d = DialogoAvisoVencimientos(self, filas)
        d.exec()
        if d.ir_a_alquileres:
            self.tabs.setCurrentWidget(self.t_alq)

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
                     ("Crear backup ahora", self.hacer_backup), ("Restaurar backup...", self.restaurar_backup),
                     ("Carpeta extra para copiar los backups...", self.carpeta_backups), None,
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
        QMessageBox.information(self, "Ayuda", f"""<h3>Inicio</h3>
<p>Resumen del mes: aumentos pendientes, recibos hechos (X de Y), contratos que vencen en los próximos 90 días
({naranja} los de los próximos 60, {rojo} los que ya vencieron) y el total a cobrar. Desde acá se hacen de una vez
los recibos del mes.</p>
<h3>Alquileres</h3>
<p>{naranja} el alquiler ya tiene un aumento para hacer (se ve en la pestaña Aumentos).<br>
{gris} alquiler terminado: no tiene aumentos ni recibos hasta que se renueve; queda siempre al final de la lista.</p>
<h3>Aumentos</h3>
<p>{rojo} atrasado · {naranja} falta el dato del índice o es estimado · {verde} ya aplicado. Doble clic para aplicar.</p>
<h3>Planilla</h3>
<p>{verde} recibo hecho (doble clic en un mes para tildarlo o destildarlo) · {rojo} último mes del contrato ·
<b>__</b> monto todavía sin definir · – fuera del contrato · {gris} alquiler terminado.</p>
<h3>Recibos</h3>
<p>{verde} enviado por mail · {naranja} enviado solo a algunas direcciones · {rojo} falló el envío ·
{gris} recibo ANULADO (conserva su número y el PDF lleva el sello).</p>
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
        self.tabs.setTabText(self.tabs.indexOf(self.t_aum), f"Aumentos ({n})" if n else "Aumentos")
        if n:
            self.statusBar().showMessage(f"Hay {plural(n, 'aumento')} este mes o {'atrasado' if n == 1 else 'atrasados'}: "
                                         "mirá la pestaña Aumentos.")
        else:
            self.statusBar().clearMessage()

    def refrescar(self):
        for w in (self.t_ini, self.t_alq, self.t_aum, self.t_pla, self.t_ind, self.t_rec):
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
                                  variables=A.variables_texto(alquiler, r["periodo"], inmo, r["importe"]))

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
        try:
            numero, ruta = self._emitir(alquiler, r)
        except Exception as e:
            logger.exception("Error generando el recibo")
            return QMessageBox.critical(self, config.APP_TITULO, f"No se pudo generar el recibo:\n{e}")
        self.refrescar()
        abrir_archivo(ruta)
        if correo.existe_smtp() and correo.direcciones_de(alquiler["id"]):
            nuevo = A.obtener_recibo(numero)
            if QMessageBox.question(self, config.APP_TITULO, "¿Enviar este recibo por mail ahora?") == QMessageBox.Yes:
                enviar_recibo_ui(self, nuevo)

    def _emitir(self, alquiler, r):
        """Genera el PDF del recibo de un alquiler, lo registra y devuelve (número, ruta). Lanza excepción si falla."""
        numero = A.siguiente_numero()
        ruta = self._ruta_pdf(numero, r["periodo"], alquiler["direccion"])
        pdf_generator.generar_pdf_recibo(self._datos_recibo(alquiler, r, numero), ruta)
        A.registrar_recibo(numero, alquiler["id"], date.today().isoformat(), r["periodo"], alquiler["inquilino"],
                           alquiler["direccion"], r["importe"], ruta)
        return numero, ruta

    def recibos_del_mes(self):
        """Hace de una vez los recibos de un mes (de todos los alquileres o de los elegidos) y, si se quiere, los manda."""
        d = DialogoRecibosDelMes(self)
        if d.exec() != QDialog.Accepted:
            return
        r = d.resultado
        if not self._confirmar_sin_datos_inmo(True):
            return
        hechos, fallos = [], []
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for alquiler, importe in r["items"]:
                try:
                    numero, _ruta = self._emitir(alquiler, dict(periodo=r["periodo"], importe=importe,
                                                                recibi_de=alquiler["inquilino"], con_inmo=True))
                    hechos.append(A.obtener_recibo(numero))
                except Exception as e:
                    logger.exception("Error generando el recibo de %s", alquiler["direccion"])
                    fallos.append(f"{alquiler['direccion']}: {e}")
        finally:
            QApplication.restoreOverrideCursor()
        self.refrescar()
        texto = f"Se hicieron {plural(len(hechos), 'recibo')} de {periodo_texto(r['periodo']).title()}."
        if fallos:
            texto += "\n\nNo se pudieron hacer:\n" + "\n".join(fallos)
        QMessageBox.information(self, config.APP_TITULO, texto)
        if hechos and r["mandar"]:
            enviar_varios_ui(self, hechos)
            self.refrescar()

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
                           r["direccion"] or "(recibo manual)", r["importe"] or 0, ruta,
                           periodo_texto=r["periodo"], tipo="manual")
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
        A.registrar_recibo(numero, None, date.today().isoformat(), "", "", "(recibo en blanco)", 0, ruta, tipo="blanco")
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
            ruta = backup.crear()
        except Exception as e:
            return QMessageBox.critical(self, config.APP_TITULO, f"No se pudo crear el backup:\n{e}")
        extra = ""
        if backup.carpeta_copia():
            extra = (f"\n\nNo se pudo copiar a {backup.error_copia()}" if backup.error_copia()
                     else f"\n\nTambién se copió a:\n{backup.carpeta_copia()}")
        QMessageBox.information(self, config.APP_TITULO, f"Backup creado:\n{ruta}{extra}")

    def carpeta_backups(self):
        """Carpeta extra (pendrive, Drive, OneDrive...) donde se copia cada backup además de la carpeta backups/."""
        if not pedir_maestro(self, "cambiar la carpeta extra de los backups"):
            return
        actual = backup.carpeta_copia()
        caja = QMessageBox(QMessageBox.Question, config.APP_TITULO,
                           "Cada backup se copia además a otra carpeta (un pendrive, Drive, OneDrive...).\n\n"
                           f"Carpeta actual: {actual or 'ninguna'}", parent=self)
        elegir = caja.addButton("Elegir carpeta...", QMessageBox.AcceptRole)
        sacar = caja.addButton("No copiar más", QMessageBox.DestructiveRole) if actual else None
        caja.addButton("Cancelar", QMessageBox.RejectRole)
        caja.exec()
        if caja.clickedButton() is elegir:
            ruta = QFileDialog.getExistingDirectory(self, "Carpeta donde copiar los backups", actual or "")
            if ruta:
                A.set_preferencia("backup_copia", ruta)
                A.set_preferencia("backup_copia_error", "")
                QMessageBox.information(self, config.APP_TITULO, f"Desde ahora cada backup también se copia a:\n{ruta}")
        elif sacar is not None and caja.clickedButton() is sacar:
            A.set_preferencia("backup_copia", "")
            A.set_preferencia("backup_copia_error", "")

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
