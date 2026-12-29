# -*- coding: utf-8 -*-
"""Pruebas de interfaz (sin mostrar ventanas): que arme todas las pantallas y que ordenar/filtrar funcione."""
import unittest

import base
from dominio import alquileres as A
from nucleo.utils import mes_actual, sumar_meses

try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    HAY_QT = True
except ImportError:           # pragma: no cover
    HAY_QT = False


@unittest.skipUnless(HAY_QT, "PySide6 no está instalado")
class PruebasUI(base.PruebaConDatos):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        from ui import app as ui
        self.ui = ui
        ui.App._sincronizacion_al_abrir = lambda self: False        # sin internet
        ui.App.closeEvent = lambda self, ev: ev.accept()            # al cerrar no hace backup ni planilla
        for d, i in (("Zeta 1", "Ana"), ("Alfa 2", "Beto"), ("Mitad 3", "Carla")):
            A.crear(direccion=d, inquilino=i, inicio=sumar_meses(mes_actual(), -2), monto_inicial=1000,
                    periodo_meses=6, indice="ICL", duracion_meses=24)
        self.w = ui.App()
        self.w._aviso_pendiente = False

    def tearDown(self):
        self.w.close()
        super().tearDown()

    def _col(self, tabla, col=0):
        return [tabla.item(r, col).text() for r in range(tabla.rowCount())]

    def test_todas_las_pestanas_se_arman(self):
        for n in range(self.w.tabs.count()):
            self.w.tabs.setCurrentIndex(n)
            self.w.refrescar()
        self.assertEqual(self.w.tabs.count(), 6)

    def test_buscar_filtra_las_filas(self):
        t = self.w.t_alq
        t.buscar.setText("alfa")
        visibles = [r for r in range(t.t.rowCount()) if not t.t.isRowHidden(r)]
        self.assertEqual(len(visibles), 1)
        t.buscar.setText("")

    def test_ordenar_y_terminados_al_final(self):
        t = self.w.t_alq.t
        t.sortByColumn(1, Qt.AscendingOrder)
        self.assertEqual(self._col(t, 1), ["Alfa 2", "Mitad 3", "Zeta 1"])
        t.sortByColumn(0, Qt.AscendingOrder)                          # por N° de cliente
        self.assertEqual(self._col(t, 0), ["1", "2", "3"])
        A.terminar(A.listar()[0]["id"])                               # Alfa 2
        self.w.refrescar()
        for orden in (Qt.AscendingOrder, Qt.DescendingOrder):
            t.sortByColumn(1, orden)
            self.assertEqual(self._col(t, 1)[-1], "Alfa 2")
            self.assertEqual(self.w.t_alq.t.item(t.rowCount() - 1, 11).text(), "Rescindido")

    def test_selector_de_mes_apaga_lo_que_no_se_puede_elegir(self):
        sel = self.w.t_aum.mes
        tope = sumar_meses(mes_actual(), 1)
        sel.anio.setCurrentIndex(sel.anio.findData(int(tope[:4])))
        habilitados = [sel.mes.model().item(n).isEnabled() for n in range(12)]
        self.assertTrue(habilitados[int(tope[5:7]) - 1])
        if int(tope[5:7]) < 12:
            self.assertFalse(habilitados[int(tope[5:7])])

    def test_selector_de_anio(self):
        s = self.w.t_pla.anio
        actual = s.currentData()
        s.adelante.click()
        self.assertEqual(s.currentData(), min(actual + 1, s.maximo))
        for _ in range(30):
            s.atras.click()
        self.assertEqual(s.currentData(), s.minimo)
        self.assertFalse(s.atras.isEnabled())

    def test_planilla_marca_terminados(self):
        i = A.listar()[0]["id"]
        A.terminar(i)
        self.w.refrescar()
        textos = self._col(self.w.t_pla.t)
        self.assertTrue(textos[-3].endswith("(rescindido)"))          # las dos últimas filas son los totales
        self.assertEqual(textos[-2:], ["TOTAL DEL MES", "Recibos hechos"])

    def test_historial_y_renovar_dialogos(self):
        a = A.obtener(A.listar()[0]["id"])
        from PySide6.QtWidgets import QTableWidget
        from ui.alquileres import DialogoHistorial, DialogoRenovar
        d = DialogoHistorial(self.w, a)
        self.assertGreater(d.findChild(QTableWidget).rowCount(), 0)
        self.assertIsNotNone(DialogoRenovar(self.w, a))

    def test_vista_previa_no_gasta_numero(self):
        a = A.obtener(A.listar()[0]["id"])
        abiertos = []
        original = self.ui.abrir_archivo
        self.ui.abrir_archivo = lambda ruta: abiertos.append(ruta)
        r = {"periodo": mes_actual(), "importe": 1000, "recibi_de": "Ana", "con_inmo": False}
        try:
            self.w.vista_previa_recibo(a, r)
        finally:
            self.ui.abrir_archivo = original
        self.assertEqual(len(abiertos), 1)
        self.assertEqual(A.siguiente_numero(), 1)
        import os
        os.remove(abiertos[0])


if __name__ == "__main__":
    unittest.main()
