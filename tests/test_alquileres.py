# -*- coding: utf-8 -*-
import os
import unittest

import base
from dominio import alquileres as A
from nucleo import config
from nucleo import db
from dominio import indices
from nucleo.utils import mes_actual, sumar_meses


def nuevo(**kw):
    d = dict(direccion="Calle 1", inquilino="Ana", inicio=sumar_meses(mes_actual(), -3), monto_inicial=100000,
             periodo_meses=4, indice="ICL", duracion_meses=24)
    d.update(kw)
    return A.crear(**d)


class PruebasAlquileres(base.PruebaConDatos):
    def test_proximo_aumento_y_vencimiento(self):
        a = A.obtener(nuevo(inicio="2026-09", periodo_meses=4, duracion_meses=24))
        self.assertEqual(A.proximo_aumento(a), "2027-01")
        self.assertEqual(A.vence_contrato(a), "2028-08")

    def test_validaciones(self):
        with self.assertRaises(ValueError):
            nuevo(direccion="")
        with self.assertRaises(ValueError):
            nuevo(monto_inicial=0)
        with self.assertRaises(ValueError):
            nuevo(indice="XYZ")

    def test_numero_de_alquiler_propio_y_unico(self):
        i = nuevo(codigo="A-15")
        self.assertEqual(A.obtener(i)["codigo"], "A-15")
        self.assertNotEqual(A.obtener(i)["id"], "A-15")
        with self.assertRaises(ValueError):
            nuevo(codigo=" a-15 ")                       # repetido (sin mayúsculas ni espacios)
        sin = A.obtener(nuevo())                          # sin número: se sugiere el que sigue
        self.assertEqual(sin["codigo"], "1")
        self.assertEqual(A.siguiente_codigo(), "2")
        d = {c: A.obtener(i)[c] for c in A._CAMPOS}
        d["codigo"] = ""
        with self.assertRaises(ValueError):
            A.actualizar(i, **d)
        d["codigo"] = "1"
        with self.assertRaises(ValueError):
            A.actualizar(i, **d)
        d["codigo"] = "A-15"
        A.actualizar(i, **d)                              # puede quedarse con el suyo

    def test_aplicar_y_deshacer_aumento(self):
        i = nuevo()
        mes = sumar_meses(mes_actual(), 1)
        A.aplicar_aumento(i, mes, 120000)
        a = A.obtener(i)
        self.assertEqual(A.monto_en(a, mes), 120000)
        self.assertEqual(A.monto_en(a, sumar_meses(mes, -1)), 100000)
        self.assertEqual(A.base_vigente(a), (mes, 120000))
        A.deshacer_ultimo_aumento(i)
        self.assertEqual(A.ajustes(i), [])

    def test_aumentos_del_mes_usa_el_indice(self):
        hoy = mes_actual()
        base_mes = sumar_meses(hoy, -4)
        i = nuevo(inicio=base_mes, periodo_meses=4)
        db.ejecutar_muchos("INSERT INTO indices (indice, mes, valor, origen) VALUES (?,?,?,?)",
                           [("ICL", base_mes, 100.0, "manual"), ("ICL", hoy, 110.0, "manual")])
        filas = [f for f in A.aumentos_del_mes(hoy) if f["alquiler"]["id"] == i]
        self.assertEqual(len(filas), 1)
        self.assertAlmostEqual(filas[0]["factor"], 1.1)
        self.assertAlmostEqual(filas[0]["monto_nuevo"], 110000)
        self.assertFalse(filas[0]["atrasado"])

    def test_sin_dato_del_indice_no_hay_monto(self):
        i = nuevo(inicio=sumar_meses(mes_actual(), -4), periodo_meses=4)
        f = [f for f in A.aumentos_del_mes(mes_actual()) if f["alquiler"]["id"] == i][0]
        self.assertIsNone(f["monto_nuevo"])

    def test_contrato_vencido_no_propone_aumentos(self):
        i = nuevo(inicio=sumar_meses(mes_actual(), -14), periodo_meses=6, duracion_meses=12)
        A.aplicar_aumento(i, sumar_meses(mes_actual(), -8), 110000)
        self.assertFalse([f for f in A.aumentos_del_mes(mes_actual()) if f["alquiler"]["id"] == i])

    def test_cambiar_el_arranque_descarta_aumentos_anteriores(self):
        i = nuevo()
        A.aplicar_aumento(i, sumar_meses(mes_actual(), 1), 120000)
        a = A.obtener(i)
        d = {c: a[c] for c in A._CAMPOS}
        d.update(monto_inicial=90000)
        A.actualizar(i, **d)
        self.assertEqual(len(A.ajustes(i)), 1)                       # solo cambió el valor: se conserva
        d.update(inicio=sumar_meses(mes_actual(), 6))
        A.actualizar(i, **d)
        self.assertEqual(A.ajustes(i), [])

    def test_numero_de_aumento(self):
        a = A.obtener(nuevo(inicio="2026-03", periodo_meses=6))
        self.assertEqual(A.texto_n_aumento(a, "2026-09"), "primer")
        self.assertEqual(A.texto_n_aumento(a, "2027-03"), "segundo")
        self.assertEqual(A.texto_n_aumento(a, "2028-03"), "cuarto")
        self.assertEqual(A.texto_n_aumento(a, "2026-10"), "")
        self.assertEqual(A.texto_n_aumento(a, "2026-03"), "")

    def test_tipo_de_mes(self):
        a = A.obtener(nuevo(inicio="2026-03", periodo_meses=6, duracion_meses=12))
        self.assertEqual(A.tipo_de_mes(a, "2026-09"), "primer_aumento")
        self.assertEqual(A.tipo_de_mes(a, "2027-02"), "ultimo_mes")
        self.assertIsNone(A.tipo_de_mes(a, "2026-05"))

    def test_terminar_inhabilita_y_va_al_final(self):
        a1, a2 = nuevo(direccion="A primero"), nuevo(direccion="B segundo")
        A.terminar(a1)
        self.assertEqual([x["id"] for x in A.listar()], [a2])
        self.assertEqual([x["id"] for x in A.listar(False)], [a2, a1])        # terminados al final
        self.assertFalse([f for f in A.aumentos_del_mes(sumar_meses(mes_actual(), 12)) if f["alquiler"]["id"] == a1])

    def test_renovar_conserva_el_historial(self):
        i = nuevo(inicio="2025-06", periodo_meses=3, duracion_meses=24)
        A.aplicar_aumento(i, "2026-03", 130000)
        A.terminar(i)
        A.renovar(i, "2027-06", 12, monto_inicial=200000)
        a = A.obtener(i)
        self.assertEqual((a["inicio"], a["monto_inicial"], a["activo"]), ("2027-06", 200000, 1))
        self.assertEqual(A.ajustes(i), [])
        self.assertEqual(len(A.contratos_previos(i)), 1)
        tipos = [f["tipo"] for f in A.historial(a)]
        self.assertEqual(tipos.count("inicio"), 2)
        self.assertEqual(tipos.count("fin"), 2)
        self.assertEqual(tipos.count("renovacion"), 1)
        self.assertLess(tipos.index("renovacion"), len(tipos) - 1)
        with self.assertRaises(ValueError):
            A.renovar(i, "2026-01", 12)

    def test_historial_hacia_atras(self):
        i = nuevo(inicio="2025-06", periodo_meses=3, duracion_meses=24)
        A.aplicar_aumento(i, "2026-03", 130000)
        filas = A.historial(A.obtener(i))
        por_mes = {f["mes"]: f["tipo"] for f in filas}
        self.assertEqual(por_mes["2025-09"], "sinregistro")
        self.assertEqual(por_mes["2026-03"], "aplicado")
        self.assertEqual(por_mes["2027-05"], "fin")

    def test_recibos_guardan_ruta_relativa(self):
        i = nuevo()
        ruta = os.path.join(config.RECIBOS_DIR, "2026-01", "Recibo_1.pdf")
        A.registrar_recibo(1, i, "2026-01-05", "2026-01", "Ana", "Calle 1", 100000, ruta)
        guardado = db.consultar("SELECT archivo FROM recibos WHERE numero=1")[0]["archivo"]
        self.assertFalse(os.path.isabs(guardado))
        self.assertEqual(os.path.normpath(A.recibos(i)[0]["archivo"]), os.path.normpath(ruta))
        self.assertEqual(A.siguiente_numero(), 2)

    def test_tildes(self):
        i = nuevo()
        A.set_tilde(i, "2026-02", True)
        self.assertEqual(A.periodos_tildados(i), {"2026-02"})
        A.set_tilde(i, "2026-02", False)
        self.assertEqual(A.periodos_tildados(i), set())

    def test_textos_del_mes(self):
        i = nuevo(inicio="2026-03", periodo_meses=6, texto_recibo="común", texto_aumento="aumento")
        a = A.obtener(i)
        self.assertEqual(A.texto_del_mes(a, "2026-05", {}), "común")
        self.assertEqual(A.texto_del_mes(a, "2027-03", {}), "aumento")
        self.assertEqual(A.texto_del_mes(a, "2026-09", {"texto_primer_aumento": ""}), "común")


class PruebasIndices(base.PruebaConDatos):
    def _cargar(self, indice, **valores):
        for mes, v in valores.items():
            indices.guardar_manual(indice, mes.replace("_", "-"), v)

    def test_factor(self):
        self._cargar("ICL", **{"2026_01": 100, "2026_05": 112})
        f, _ = indices.factor("ICL", "2026-01", "2026-05")
        self.assertAlmostEqual(f, 1.12)

    def test_factor_falta_dato(self):
        f, detalle = indices.factor("ICL", "2026-01", "2026-05")
        self.assertIsNone(f)
        self.assertIn("falta", detalle)

    def test_ipc_tiene_desfase_de_un_mes(self):
        self._cargar("IPC", **{"2025_12": 100, "2026_04": 110})
        f, _ = indices.factor("IPC", "2026-01", "2026-05")
        self.assertAlmostEqual(f, 1.10)

    def test_ipc_estimado_repite_la_ultima_variacion(self):
        hoy = mes_actual()
        m1, m0 = sumar_meses(hoy, -2), sumar_meses(hoy, -3)
        self._cargar("IPC", **{m0.replace("-", "_"): 100, m1.replace("-", "_"): 102})
        est = indices.estimados_ipc()
        self.assertTrue(est)
        self.assertAlmostEqual(est[0][2], 2.0)
        base_mes = sumar_meses(m0, 1)
        f, detalle, estimado = indices.factor_con_estimacion("IPC", base_mes, sumar_meses(hoy, 0))
        self.assertTrue(estimado or f is None)

    def test_estado_de_los_indices_del_mes(self):
        hoy = mes_actual()
        m1, m0 = sumar_meses(hoy, -2), sumar_meses(hoy, -3)
        self._cargar("IPC", **{m0.replace("-", "_"): 100, m1.replace("-", "_"): 102})   # falta el IPC del mes pasado
        self._cargar("ICL", **{hoy.replace("-", "_"): 5})
        est = {e["indice"]: e for e in indices.estado_del_mes()}
        self.assertEqual(est["ICL"]["estado"], "publicado")
        self.assertEqual(est["IPC"]["estado"], "estimado")
        self.assertEqual(est["IPC"]["mes"], hoy)                               # el del mes en curso, sin desfase
        self.assertAlmostEqual(est["IPC"]["variacion"], 2.0)
        self.assertEqual(est["CER"]["estado"], "falta")

    def test_ventana_de_12_meses(self):
        self.assertEqual(indices._desde(), sumar_meses(mes_actual(), -11))
        self.assertEqual(indices._desde("ICL"), sumar_meses(mes_actual(), -11))

    def test_ventana_se_extiende_para_un_aumento_pendiente(self):
        base_mes = sumar_meses(mes_actual(), -12)
        nuevo(inicio=base_mes, periodo_meses=12, indice="ICL")
        self.assertEqual(indices._desde("ICL"), base_mes)
        self.assertEqual(indices._desde("CER"), sumar_meses(mes_actual(), -11))

    def test_borrar_valor_y_ultimo_mes(self):
        self._cargar("CER", **{"2026_01": 1, "2026_02": 2})
        self.assertEqual(indices.ultimo_mes("CER"), "2026-02")
        indices.borrar_valor("CER", "2026-02")
        self.assertEqual(indices.ultimo_mes("CER"), "2026-01")


if __name__ == "__main__":
    unittest.main()
