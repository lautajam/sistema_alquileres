# -*- coding: utf-8 -*-
import os
import unittest

import base
from dominio import alquileres as A
from nucleo import config
from nucleo import db
import demo
from dominio import maestro
from nucleo.utils import mes_actual


class PruebasDemo(base.PruebaConDatos):
    def test_genera_datos_de_demostracion_completos(self):
        demo.generar()
        hoy = mes_actual()
        todos = A.listar(False)
        self.assertGreaterEqual(len(todos), 12)
        self.assertEqual(len([a for a in todos if not a["activo"]]), 1)               # uno terminado
        self.assertEqual(len(A.contratos_previos([a for a in todos if a["direccion"].startswith("Santa Fe")][0]["id"])), 1)   # uno renovado
        self.assertTrue(A.aumentos_del_mes(hoy))                                        # aumentos pendientes con monto calculado
        self.assertTrue(any(f["monto_nuevo"] for f in A.aumentos_del_mes(hoy)))
        self.assertTrue(any(f["atrasado"] for f in A.aumentos_del_mes(hoy)))
        self.assertTrue(A.contratos_por_vencer(90))
        self.assertTrue(A.estado_del_mes(hoy))
        recibos = A.recibos()
        self.assertGreater(len(recibos), 10)
        self.assertTrue(any(r["anulado"] for r in recibos))
        self.assertEqual({"normal", "manual", "blanco"}, {r["tipo"] for r in recibos})
        self.assertTrue(all(os.path.isfile(r["archivo"]) for r in recibos if r["tipo"] == "normal"))
        self.assertTrue(os.path.isfile(config.LOGO_PNG))
        self.assertTrue(maestro.verificar_password(demo.CONTRASENA_DEMO))
        self.assertEqual(A.get_preferencia("indices_mes"), hoy)                        # no baja índices reales al abrir

    def test_los_mails_son_ficticios(self):
        from dominio import correo
        demo.generar()
        direcciones = [d for a in A.listar(False) for d in correo.direcciones_de(a["id"])]
        self.assertTrue(direcciones)
        self.assertTrue(all(d.endswith("@example.com") for d in direcciones))


if __name__ == "__main__":
    unittest.main()
