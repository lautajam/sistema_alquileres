# -*- coding: utf-8 -*-
"""Pruebas de: variables de los textos, anular recibos, vencimientos, errores de mail, copia de backups, logo y pantallas nuevas."""
import os
import smtplib
import socket
import ssl
import unittest
from datetime import date
from unittest import mock

import base
from dominio import alquileres as A
from dominio import backup
from nucleo import config
from dominio import correo
from dominio import pdf_generator
from nucleo import utils
from nucleo.utils import mes_actual, sumar_meses

try:
    from PySide6.QtWidgets import QApplication
    HAY_QT = True
except ImportError:           # pragma: no cover
    HAY_QT = False


def nuevo(**kw):
    d = dict(direccion="Calle 1", inquilino="Ana", propietario="Juan", inicio="2026-03", monto_inicial=100000,
             periodo_meses=6, indice="ICL", duracion_meses=24)
    d.update(kw)
    return A.crear(**d)


class PruebasVariables(base.PruebaConDatos):
    def test_variables_de_un_mes_de_aumento(self):
        i = nuevo()
        A.aplicar_aumento(i, "2026-09", 115000)
        A.save_inmobiliaria({"nombre": "Inmo Sur", "telefono": "11 5555"})
        v = A.variables_texto(A.obtener(i), "2026-09", A.get_inmobiliaria(), 115000)
        self.assertEqual(v["n_aumento"], "primer")
        self.assertEqual(v["monto_anterior"], "100.000")
        self.assertEqual(v["porcentaje"], "15,00 %")
        self.assertEqual(v["proximo_aumento"], "Marzo 2027")
        self.assertEqual(v["vence"], "Febrero 2028")
        self.assertEqual((v["indice"], v["inmobiliaria"], v["telefono"], v["importe"]), ("ICL", "Inmo Sur", "11 5555", "115.000"))

    def test_mes_sin_aumento_deja_vacio(self):
        i = nuevo()
        v = A.variables_texto(A.obtener(i), "2026-05", {}, 100000)
        self.assertEqual((v["n_aumento"], v["monto_anterior"], v["porcentaje"]), ("", "", ""))
        self.assertEqual(v["proximo_aumento"], "Septiembre 2026")

    def test_proximo_aumento_vacio_si_el_contrato_ya_termina(self):
        i = nuevo(inicio="2026-03", duracion_meses=12, periodo_meses=6)
        v = A.variables_texto(A.obtener(i), "2027-02", {}, 1)
        self.assertEqual(v["proximo_aumento"], "")

    def test_el_mail_acepta_todas_las_variables(self):
        i = nuevo()
        a = A.obtener(i)
        todas = " ".join("{" + n + "}" for n in correo.VARIABLES)
        correo.set_plantilla(todas, todas)                      # no debe rechazar ninguna
        asunto, _ = correo.construir_mensaje({"numero": 3, "periodo": "2026-09", "direccion": "Calle 1", "inquilino": "Ana",
                                              "importe": 5}, a)
        self.assertIn("Calle 1", asunto)
        self.assertNotIn("{", asunto)


class PruebasRecibosNuevos(base.PruebaConDatos):
    def _recibo(self, numero=1, periodo="2026-04"):
        i = nuevo()
        ruta = os.path.join(config.RECIBOS_DIR, periodo, f"Recibo_{numero}.pdf")
        pdf_generator.generar_pdf_recibo({"NUMERO_RECIBO": numero, "CON_LOGO": False}, ruta)
        A.registrar_recibo(numero, i, "2026-04-01", periodo, "Ana", "Calle 1", 100000, ruta)
        return i, ruta

    def test_anular_conserva_el_numero_y_destilda(self):
        i, _ = self._recibo()
        self.assertEqual(A.periodos_tildados(i), {"2026-04"})
        A.anular_recibo(1)
        self.assertEqual(A.periodos_tildados(i), set())
        self.assertEqual(A.recibos_del_periodo("2026-04"), {})
        self.assertEqual(A.siguiente_numero(), 2)                # la numeración no se rompe
        self.assertEqual(A.obtener_recibo(1)["anulado"], 1)

    def test_anular_con_otro_recibo_valido_no_destilda(self):
        i, _ = self._recibo()
        self._recibo_extra = A.registrar_recibo(2, i, "2026-04-02", "2026-04", "Ana", "Calle 1", 1, "")
        A.anular_recibo(1)
        self.assertEqual(A.periodos_tildados(i), {"2026-04"})

    def test_sello_anulado_en_el_pdf(self):
        from pypdf import PdfReader
        _, ruta = self._recibo()
        antes = os.path.getsize(ruta)
        paginas = len(PdfReader(ruta).pages)
        pdf_generator.estampar_anulado(ruta)
        self.assertEqual(len(PdfReader(ruta).pages), paginas)
        self.assertNotEqual(os.path.getsize(ruta), antes)
        self.assertFalse(os.path.exists(ruta + ".tmp"))

    def test_reenviar_un_recibo_anulado_se_rechaza(self):
        ok, detalle = correo.reenviar({"numero": 1, "anulado": 1, "archivo": ""}, "a@b.com")
        self.assertFalse(ok)
        self.assertIn("anulado", detalle)

    def test_recibos_manuales_guardan_periodo_e_importe(self):
        A.registrar_recibo(5, None, "2026-04-01", "", "Beto", "Calle 9", 1500, "", periodo_texto="Abril 2026", tipo="manual")
        A.registrar_recibo(6, None, "2026-04-01", "", "", "(recibo en blanco)", 0, "", tipo="blanco")
        r = {x["numero"]: x for x in A.recibos()}
        self.assertEqual((r[5]["tipo"], r[5]["periodo_texto"], r[5]["importe"]), ("manual", "Abril 2026", 1500))
        self.assertEqual(r[6]["tipo"], "blanco")


class PruebasContratos(base.PruebaConDatos):
    def test_contratos_por_vencer(self):
        hoy = date(2026, 12, 29)
        nuevo(direccion="En 60", inicio="2025-03", duracion_meses=24)       # vence 2027-02 (~63 días)
        nuevo(direccion="En 30", inicio="2025-01", duracion_meses=24)       # vence 2026-12 (2 días)
        nuevo(direccion="Vencido", inicio="2024-01", duracion_meses=24)  # venció 2025-12
        nuevo(direccion="Lejos", inicio="2026-01", duracion_meses=36)
        nuevo(direccion="Sin fecha", duracion_meses=0)
        terminado = nuevo(direccion="Terminado", inicio="2024-01", duracion_meses=24)
        A.terminar(terminado)
        r = A.contratos_por_vencer(90, hoy)
        self.assertEqual([x["alquiler"]["direccion"] for x in r], ["Vencido", "En 30", "En 60"])
        self.assertLess(r[0]["dias"], 0)
        self.assertEqual([x["alquiler"]["direccion"] for x in A.contratos_por_vencer(30, hoy)], ["Vencido", "En 30"])

    def test_direccion_repetida(self):
        i = nuevo(direccion="Av. Siempreviva 742")
        self.assertEqual(A.direccion_repetida("  av.   SIEMPREVIVA 742")["id"], i)
        self.assertIsNone(A.direccion_repetida("av. siempreviva 742", excluir_id=i))
        self.assertIsNone(A.direccion_repetida("Otra 1"))

    def test_estado_del_mes(self):
        hoy = mes_actual()
        a = nuevo(inicio=sumar_meses(hoy, -2), periodo_meses=12)
        b = nuevo(direccion="B", inicio=sumar_meses(hoy, -2), periodo_meses=12)
        nuevo(direccion="Futuro", inicio=sumar_meses(hoy, 3))
        A.set_tilde(a, hoy, True)
        e = {x["alquiler"]["id"]: x for x in A.estado_del_mes(hoy)}
        self.assertEqual(set(e), {a, b})
        self.assertTrue(e[a]["hecho"])
        self.assertFalse(e[b]["hecho"])
        self.assertEqual(e[a]["monto"], 100000)


class PruebasMail(base.PruebaConDatos):
    def test_errores_en_castellano(self):
        casos = [(smtplib.SMTPAuthenticationError(535, b"bad"), "contraseña"),
                 (smtplib.SMTPRecipientsRefused({}), "dirección"),
                 (socket.gaierror(11001, "x"), "servidor"),
                 (TimeoutError(), "tardó"),
                 (ConnectionRefusedError(), "rechazó"),
                 (ssl.SSLError(), "segura"),
                 (smtplib.SMTPServerDisconnected(), "cortó"),
                 (RuntimeError("raro"), "raro")]
        for e, palabra in casos:
            texto = correo.explicar_error(e)
            self.assertIn(palabra, texto, repr(e))
            self.assertNotIn("Traceback", texto)

    def test_remitente_con_nombre_y_respuestas_a_la_inmobiliaria(self):
        A.save_inmobiliaria({"nombre": "Inmo Sur", "email": "contacto@inmo.com"})
        enviados = []

        class Falso:
            def send_message(self, msg):
                enviados.append(msg)

            def quit(self):
                pass
        pdf = os.path.join(self.tmp, "r.pdf")
        with open(pdf, "wb") as f:
            f.write(b"%PDF")
        with mock.patch.object(correo, "_conectar", lambda smtp: Falso()):
            ok, _ = correo.enviar_mail({"usuario": "cuenta@gmail.com"}, "x@y.com", "Asunto", "Cuerpo", pdf)
        self.assertTrue(ok)
        self.assertEqual(enviados[0]["From"], "Inmo Sur <cuenta@gmail.com>")
        self.assertEqual(enviados[0]["Reply-To"], "contacto@inmo.com")

    def test_sin_datos_de_inmobiliaria_el_remitente_es_la_cuenta(self):
        enviados = []

        class Falso:
            def send_message(self, msg):
                enviados.append(msg)

            def quit(self):
                pass
        with mock.patch.object(correo, "_conectar", lambda smtp: Falso()):
            correo.enviar_prueba({"usuario": "cuenta@gmail.com"}, "x@y.com")
        self.assertEqual(enviados[0]["From"], "cuenta@gmail.com")
        self.assertIsNone(enviados[0]["Reply-To"])

    def test_error_de_envio_se_traduce(self):
        pdf = os.path.join(self.tmp, "r.pdf")
        with open(pdf, "wb") as f:
            f.write(b"%PDF")
        with mock.patch.object(correo, "_conectar", mock.Mock(side_effect=smtplib.SMTPAuthenticationError(535, b"x"))):
            ok, detalle = correo.enviar_mail({"usuario": "a@b.com"}, "x@y.com", "A", "C", pdf)
        self.assertFalse(ok)
        self.assertIn("contraseña", detalle)


class PruebasRestaurar(base.PruebaConDatos):
    def test_restaurar_devuelve_cantidad_y_copia_previa(self):
        nuevo(direccion="Original")
        ruta = backup.crear()
        cantidad, previa = backup.restaurar(ruta)
        self.assertGreaterEqual(cantidad, 1)
        self.assertTrue(os.path.isfile(previa))
        self.assertNotIn("backup_auto_", os.path.basename(previa))      # la copia previa es manual: no se poda sola

    def test_rechaza_archivos_que_no_son_backup(self):
        import zipfile
        falso = os.path.join(self.tmp, "falso.zip")
        with open(falso, "w") as f:
            f.write("no soy un zip")
        with self.assertRaises(ValueError):
            backup.restaurar(falso)
        otro = os.path.join(self.tmp, "otro.zip")
        with zipfile.ZipFile(otro, "w") as z:
            z.writestr("cualquier.txt", "x")
        with self.assertRaises(ValueError):
            backup.restaurar(otro)

    def test_rechaza_rutas_peligrosas(self):
        import zipfile
        malo = os.path.join(self.tmp, "malo.zip")
        with zipfile.ZipFile(malo, "w") as z:
            z.writestr("datos/alquileres.db", "x")
            z.writestr("../afuera.txt", "x")
        with self.assertRaises(ValueError):
            backup.restaurar(malo)
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.tmp), "afuera.txt")))

    def test_dos_backups_en_el_mismo_segundo_no_se_pisan(self):
        with mock.patch.object(backup, "datetime") as fecha:
            fecha.now.return_value = __import__("datetime").datetime(2026, 12, 29, 10, 0, 0)
            a, b = backup.crear(), backup.crear()
        self.assertNotEqual(a, b)
        self.assertTrue(os.path.isfile(a) and os.path.isfile(b))

    def test_restaurar_el_backup_recien_hecho_funciona(self):
        nuevo(direccion="Conservada")
        ruta = backup.crear()
        backup.restaurar(ruta)                 # la copia previa se hace en el mismo segundo: no debe pisar a 'ruta'
        self.assertEqual([a["direccion"] for a in A.listar()], ["Conservada"])

    def test_listar_del_mas_nuevo_al_mas_viejo(self):
        import time
        a = backup.crear()
        time.sleep(1.1)
        b = backup.crear()
        self.assertEqual(backup.listar()[:2], [b, a])


class PruebasLogo(base.PruebaConDatos):
    def test_achica_y_no_agranda(self):
        from PIL import Image
        grande, chico = os.path.join(self.tmp, "g.png"), os.path.join(self.tmp, "c.png")
        Image.new("RGB", (3000, 1500), "red").save(grande)
        Image.new("RGB", (100, 50), "blue").save(chico)
        self.assertEqual(utils.guardar_logo(grande, config.LOGO_PNG), (480, 240))
        with Image.open(config.LOGO_PNG) as img:
            self.assertEqual(img.size, (480, 240))
        self.assertEqual(utils.guardar_logo(chico, config.LOGO_PNG), (100, 50))


@unittest.skipUnless(HAY_QT, "PySide6 no está instalado")
class PruebasPantallas(base.PruebaConDatos):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        from ui import app as ui
        self.ui = ui
        ui.App._sincronizacion_al_abrir = lambda self: False
        ui.App.closeEvent = lambda self, ev: ev.accept()
        hoy = mes_actual()
        self.a = nuevo(direccion="Alfa 1", inicio=sumar_meses(hoy, -2), periodo_meses=12)
        self.b = nuevo(direccion="Beta 2", inicio=sumar_meses(hoy, -2), periodo_meses=12)
        correo.set_emails(self.a, {"inquilino1": "a@x.com", "inquilino2": "", "propietario1": "", "propietario2": ""})
        self.w = ui.App()
        self.w._aviso_pendiente = False

    def tearDown(self):
        self.w.close()
        super().tearDown()

    def test_inicio_resume_el_mes(self):
        self.w.refrescar()
        ini = self.w.t_ini
        self.assertEqual(ini.c_rec.valor.text(), "0 de 2")
        self.assertFalse(hasattr(ini, "c_tot"))                      # ya no hay total a cobrar
        self.assertFalse(hasattr(ini, "c_tot"))
        self.assertIn("Índices de este mes", ini.c_ind.titulo.text())
        self.assertEqual(ini.c_ind.valor.text(), "0 de 3")                # base vacía: ninguno publicado
        self.assertIn("falta", ini.c_ind.detalle.text())
        self.assertEqual(ini.t_pend.rowCount(), 2)
        A.set_tilde(self.a, mes_actual(), True)
        self.w.refrescar()
        self.assertEqual(ini.c_rec.valor.text(), "1 de 2")
        self.assertEqual(ini.t_pend.rowCount(), 1)

    def test_recibos_del_mes_hace_varios_y_los_registra(self):
        mes = mes_actual()
        with mock.patch.object(self.ui, "abrir_archivo"):
            hechos = [self.w._emitir(A.obtener(i), dict(periodo=mes, importe=100000, recibi_de="x", con_inmo=True))
                      for i in (self.a, self.b)]
        self.assertEqual([h[0] for h in hechos], [1, 2])
        self.assertTrue(all(os.path.isfile(h[1]) for h in hechos))
        self.assertEqual(len(A.recibos_del_periodo(mes)), 2)
        from ui.recibos import DialogoRecibosDelMes
        d = DialogoRecibosDelMes(self.w)
        self.assertEqual(d._elegidos(), [])                       # los dos ya tienen recibo
        self.assertEqual(d.t.item(0, 4).text(), "Ya tiene recibo")

    def test_dialogo_recibos_del_mes_tilda_los_pendientes(self):
        from ui.recibos import DialogoRecibosDelMes
        d = DialogoRecibosDelMes(self.w)
        self.assertEqual(len(d._elegidos()), 2)
        d._ok()
        self.assertEqual(len(d.resultado["items"]), 2)
        self.assertFalse(d.resultado["mandar"])

    def test_filtros_de_recibos(self):
        mes = mes_actual()
        with mock.patch.object(self.ui, "abrir_archivo"):
            n1, _ = self.w._emitir(A.obtener(self.a), dict(periodo=mes, importe=1, recibi_de="x", con_inmo=True))
            self.w._emitir(A.obtener(self.b), dict(periodo=mes, importe=1, recibi_de="x", con_inmo=True))
        correo.registrar_envio(A.obtener_recibo(n1), "a@x.com", True)
        t = self.w.t_rec
        t.refrescar()
        self.assertEqual(t.t.rowCount(), 2)
        t.f_mail.setCurrentIndex(t.f_mail.findData("enviado"))
        self.assertEqual([t.t.item(r, 4).text() for r in range(t.t.rowCount())], ["Alfa 1"])
        t.f_mail.setCurrentIndex(t.f_mail.findData("sin"))
        self.assertEqual(t.t.rowCount(), 1)
        t.f_mail.setCurrentIndex(0)
        t.f_alq.setCurrentIndex(t.f_alq.findData("Beta 2"))
        self.assertEqual(t.t.rowCount(), 1)
        t.f_alq.setCurrentIndex(0)
        t.f_mes.setCurrentIndex(t.f_mes.findData(mes))
        self.assertEqual(t.t.rowCount(), 2)

    def test_recibo_anulado_en_la_lista(self):
        mes = mes_actual()
        with mock.patch.object(self.ui, "abrir_archivo"):
            n, _ = self.w._emitir(A.obtener(self.a), dict(periodo=mes, importe=1, recibi_de="x", con_inmo=True))
        A.anular_recibo(n)
        t = self.w.t_rec
        t.refrescar()
        self.assertEqual(t.t.item(0, 7).text(), "ANULADO")
        t.f_mail.setCurrentIndex(t.f_mail.findData("anulado"))
        self.assertEqual(t.t.rowCount(), 1)

    def test_planilla_tiene_filas_de_totales(self):
        pla = self.w.t_pla
        pla.anio.setAnio(int(mes_actual()[:4]))
        hoy = int(mes_actual()[5:7])
        fila = pla.t.rowCount() - 2
        self.assertEqual(pla.t.item(fila, 0).text(), "TOTAL DEL MES")
        self.assertEqual(pla.t.item(fila, 1 + hoy).text(), "200.000")
        self.assertEqual(pla.t.item(fila + 1, 1 + hoy).text(), "-")

    def test_planilla_excel_con_totales(self):
        from dominio import planilla
        from openpyxl import load_workbook
        ruta = planilla.generar(int(mes_actual()[:4]), os.path.join(self.tmp, "p.xlsx"))
        ws = load_workbook(ruta)["Alquileres"]
        etiquetas = [ws.cell(row=r, column=1).value for r in range(1, ws.max_row + 1)]
        fila = etiquetas.index("TOTAL DEL MES") + 1
        self.assertEqual(ws.cell(row=fila, column=5 + int(mes_actual()[5:7])).value, 200000)

    def test_cambio_de_mes_con_la_app_abierta(self):
        self.w._mes_visto = "2000-01"
        self.w._aviso_pendiente = False
        llamadas = []
        self.ui.App._sincronizacion_al_abrir = lambda s: llamadas.append(1) or True
        self.w._control_cambio_de_mes()
        self.assertEqual(self.w._mes_visto, mes_actual())
        self.assertTrue(self.w._aviso_pendiente)
        self.assertEqual(llamadas, [1])
        self.w._control_cambio_de_mes()                          # mismo mes: no hace nada de nuevo
        self.assertEqual(llamadas, [1])

    def test_ventana_cargar_backup_lista_y_restaura(self):
        from unittest import mock as m
        from ui.backup import VentanaCargarBackup
        ruta = backup.crear()
        nuevo(direccion="Se pierde al restaurar")
        d = VentanaCargarBackup(self.w)
        self.assertEqual(d.t.rowCount(), 1)
        self.assertEqual(d.t.item(0, 1).text(), "Manual")
        d.t.selectRow(0)
        with m.patch("ui.backup.QMessageBox.question", return_value=self.ui.QMessageBox.Yes), \
                m.patch("ui.backup.QMessageBox.information"):
            d._cargar_seleccionado()
        self.assertTrue(d.cargado)
        self.assertNotIn("Se pierde al restaurar", [a["direccion"] for a in A.listar()])
        self.assertTrue(os.path.isfile(ruta))

    def test_hacer_backup_ofrece_copia_en_otro_lugar(self):
        from unittest import mock as m
        destino = os.path.join(self.tmp, "pendrive", "copia.zip")
        os.makedirs(os.path.dirname(destino))
        with m.patch.object(self.ui.QMessageBox, "information"), \
                m.patch.object(self.ui.QMessageBox, "question", return_value=self.ui.QMessageBox.Yes), \
                m.patch.object(self.ui.QFileDialog, "getSaveFileName", return_value=(destino, "")):
            self.w.hacer_backup()
        self.assertTrue(os.path.isfile(destino))
        self.assertEqual(len(backup.listar()), 1)                       # el backup local se hizo siempre

    def test_hacer_backup_sin_copia_extra(self):
        from unittest import mock as m
        with m.patch.object(self.ui.QMessageBox, "information"), \
                m.patch.object(self.ui.QMessageBox, "question", return_value=self.ui.QMessageBox.No), \
                m.patch.object(self.ui.QFileDialog, "getSaveFileName") as pedir:
            self.w.hacer_backup()
        pedir.assert_not_called()
        self.assertEqual(len(backup.listar()), 1)

    def test_aviso_de_vencimientos_arma(self):
        from ui.inicio import DialogoAvisoVencimientos
        nuevo(direccion="Por vencer", inicio=sumar_meses(mes_actual(), -23), duracion_meses=24)
        filas = A.contratos_por_vencer(90)
        self.assertTrue(filas)
        self.assertIsNotNone(DialogoAvisoVencimientos(self.w, filas))


if __name__ == "__main__":
    unittest.main()
