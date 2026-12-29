# -*- coding: utf-8 -*-
import os
import unittest
from datetime import date
from unittest import mock

import base
from dominio import alquileres as A
from dominio import backup
from nucleo import config
from dominio import correo
from dominio import recibo


class PruebasRecibo(unittest.TestCase):
    def test_importes(self):
        self.assertEqual(recibo.formato_importe(67000), "67.000")
        self.assertEqual(recibo.formato_importe(67000.5), "67.000,50")
        self.assertEqual(recibo.formato_importe(None), "0")

    def test_importe_en_letras(self):
        self.assertEqual(recibo.importe_en_letras(1234567.5),
                         "UN MILLÓN DOSCIENTOS TREINTA Y CUATRO MIL QUINIENTOS SESENTA Y SIETE CON 50/100")

    def test_recibo_en_blanco_deja_rayas(self):
        d = recibo.armar_datos(numero=7, fecha=None, inmobiliaria={}, con_datos_inmobiliaria=False)
        self.assertEqual(d["NUMERO_RECIBO"], "000007")
        self.assertIn("_", d["INQUILINO"])
        self.assertIn("_", d["IMPORTE"])
        self.assertEqual(d["PIE"], "")
        self.assertFalse(d["CON_LOGO"])

    def test_recibo_con_inmobiliaria_lleva_pie(self):
        inmo = {"nombre": "Inmo", "direccion": "Av. X 1", "telefono": "11 5555", "email": "a@b.com", "localidad": "Bs As"}
        d = recibo.armar_datos(numero=1, fecha=date(2026, 12, 29), inmobiliaria=inmo)
        self.assertIn("Av. X 1", d["PIE"])
        self.assertIn("Tel: 11 5555", d["PIE"])
        self.assertIn("Email: a@b.com", d["PIE"])
        self.assertIn("29/12/2026", d["FECHA_LINEA"])
        self.assertEqual(d["INMOBILIARIA_NOMBRE"], "Inmo")

    def test_variables_del_texto(self):
        a = {"direccion": "Calle 1", "inquilino": "Ana", "propietario": "Juan"}
        d = recibo.armar_datos(numero=1, fecha=date(2026, 1, 1), inmobiliaria={}, alquiler=a, periodo_texto="ENERO 2027",
                               importe=1000, texto="Llegamos a tu {n_aumento} aumento de {direccion}: ${importe} ({periodo})",
                               variables={"n_aumento": "segundo", "direccion": "Calle 1", "importe": "1.000",
                                          "periodo": "Enero 2027"})
        self.assertIn("Llegamos a tu segundo aumento de Calle 1: $1.000 (Enero 2027)", d["TEXTO_RECIBO"])

    def test_texto_con_llaves_desconocidas_queda_igual(self):
        self.assertEqual(recibo.texto_del_recibo("hola {nada}", {"x": 1}), "hola {nada}")

    def test_servicios_por_defecto_son_los_de_config(self):
        d = recibo.armar_datos(numero=1, fecha=None, inmobiliaria={})
        for s in config.SERVICIOS_STANDARD:
            self.assertIn(s, d["SERVICIOS"])


class PruebasCorreo(base.PruebaConDatos):
    def _recibo(self, **kw):
        i = A.crear(direccion="Calle 1", inquilino="Ana", propietario="Juan", inicio="2026-03", monto_inicial=1000,
                    periodo_meses=6, indice="ICL")
        r = {"numero": 5, "periodo": "2026-09", "direccion": "Calle 1", "inquilino": "Ana", "importe": 1500,
             "alquiler_id": i, "archivo": os.path.join(self.tmp, "r.pdf")}
        r.update(kw)
        return A.obtener(i), r

    def test_mensaje_usa_variables(self):
        a, r = self._recibo()
        correo.set_plantilla("Recibo {direccion} {periodo}", "Hola, {inquilino}. N° {numero}. Es tu {n_aumento} aumento.")
        asunto, cuerpo = correo.construir_mensaje(r, a)
        self.assertEqual(asunto, "Recibo Calle 1 Septiembre 2026")
        self.assertIn("N° 5", cuerpo)

    def test_mensaje_sin_periodo(self):
        a, r = self._recibo(periodo="")
        asunto, cuerpo = correo.construir_mensaje(r, a)
        self.assertTrue(asunto)

    def test_variable_desconocida_se_rechaza(self):
        with self.assertRaises(ValueError):
            correo.set_plantilla("{nada}", "x")

    def test_copia_una_sola_vez_por_recibo(self):
        a, r = self._recibo()
        correo.set_emails(a["id"], {"inquilino1": "a@x.com", "inquilino2": "b@x.com", "propietario1": "", "propietario2": ""})
        with open(r["archivo"], "wb") as f:
            f.write(b"%PDF")
        correo.guardar_smtp({"servidor": "s", "puerto": "587", "usuario": "u@x.com", "password": "p", "tls": "1"})
        envios = []
        with mock.patch.object(correo, "enviar_mail", lambda smtp, dest, asu, cue, ruta, cc=None: envios.append((dest, cc)) or (True, "")):
            correo.enviar_recibo(r, cc="yo@x.com", alquiler=a)
        self.assertEqual(envios, [("a@x.com", "yo@x.com"), ("b@x.com", None)])

    def test_estado_de_envios(self):
        _, r = self._recibo()
        correo.registrar_envio(r, "ok@x.com", True)
        correo.registrar_envio(r, "mal@x.com", False, "error")
        correo.registrar_envio(r, "mal@x.com", True)
        e = correo.estado_envios()["5"]
        self.assertEqual(e["ok"], {"ok@x.com", "mal@x.com"})
        self.assertEqual(e["error"], set())

    def test_validar_email(self):
        self.assertTrue(correo.es_email_valido("a@b.com"))
        self.assertFalse(correo.es_email_valido("a@b"))


class PruebasBackup(base.PruebaConDatos):
    def _falso(self, nombre):
        open(os.path.join(config.BACKUPS_DIR, nombre), "wb").close()

    def test_un_backup_por_dia_y_un_fin_de_mes_por_mes(self):
        hoy = date.today()
        for n in range(40):
            d = date.fromordinal(hoy.toordinal() - n)
            self._falso(f"backup_auto_{d:%Y%m%d}_010000.zip")
            self._falso(f"backup_auto_{d:%Y%m%d}_020000.zip")
        self._falso("backup_alquileres_20200101_000000.zip")
        backup._podar_automaticos()
        autos = [f for f in os.listdir(config.BACKUPS_DIR) if f.startswith("backup_auto_")]
        self.assertTrue(all("_020000" in f for f in autos))            # de cada día queda el último
        self.assertLessEqual(len(autos), backup._DIAS_AUTO + backup._MESES_AUTO + 1)
        self.assertIn("backup_alquileres_20200101_000000.zip", os.listdir(config.BACKUPS_DIR))   # el manual no se toca

    def test_crear_y_restaurar_conserva_los_datos(self):
        A.crear(direccion="Calle 1", inquilino="Ana", inicio="2026-01", monto_inicial=1000, periodo_meses=6, indice="ICL")
        ruta = backup.crear()
        self.assertTrue(os.path.isfile(ruta))
        A.crear(direccion="Calle 2", inquilino="Beto", inicio="2026-01", monto_inicial=1000, periodo_meses=6, indice="ICL")
        backup.restaurar(ruta)                                           # extrae en config.BASE_DIR (temporal)
        from nucleo import db
        db.iniciar()
        self.assertEqual([a["direccion"] for a in A.listar()], ["Calle 1"])


if __name__ == "__main__":
    unittest.main()
