# -*- coding: utf-8 -*-
import unittest

import base  # noqa: F401
from nucleo import utils


class PruebasUtils(unittest.TestCase):
    def test_meses(self):
        self.assertEqual(utils.sumar_meses("2026-09", 4), "2027-01")
        self.assertEqual(utils.sumar_meses("2026-01", -1), "2025-12")
        self.assertEqual(utils.diferencia_meses("2026-09", "2027-01"), 4)
        self.assertEqual(utils.periodo_texto("2026-09"), "SEPTIEMBRE 2026")

    def test_formatos(self):
        self.assertEqual(utils.fmt_pesos(1250000), "1.250.000")
        self.assertEqual(utils.fmt_pesos(1250000.5), "1.250.000,50")
        self.assertEqual(utils.fmt_decimal(38.74), "38,7400")
        self.assertEqual(utils.fmt_decimal(13172.3869), "13.172,3869")
        self.assertEqual(utils.plural(1, "aumento"), "1 aumento")
        self.assertEqual(utils.plural(3, "aumento"), "3 aumentos")

    def test_a_float(self):
        self.assertEqual(utils.a_float("1.250.000,50"), 1250000.5)
        self.assertEqual(utils.a_float("$ 1250000"), 1250000)
        with self.assertRaises(ValueError):
            utils.a_float("abc")

    def test_redondear(self):
        self.assertEqual(utils.redondear(1234.5, 1000, "arriba"), 2000)
        self.assertEqual(utils.redondear(1234.5, 1000, "abajo"), 1000)
        self.assertEqual(utils.redondear(1500, 1000, "cercano"), 2000)
        self.assertEqual(utils.redondear(1234, 100, "cercano"), 1200)


if __name__ == "__main__":
    unittest.main()
