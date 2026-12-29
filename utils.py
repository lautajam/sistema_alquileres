# -*- coding: utf-8 -*-
"""Períodos 'AAAA-MM', importes y fechas."""

import re
from datetime import date

import config


def mes_actual():
    h = date.today()
    return f"{h.year:04d}-{h.month:02d}"


def sumar_meses(periodo, n):
    """'2026-09' + 4 -> '2027-01'."""
    a, m = int(periodo[:4]), int(periodo[5:7])
    total = a * 12 + (m - 1) + n
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def diferencia_meses(desde, hasta):
    return (int(hasta[:4]) - int(desde[:4])) * 12 + int(hasta[5:7]) - int(desde[5:7])


def periodo_texto(periodo):
    """'2026-09' -> 'SEPTIEMBRE 2026'."""
    return f"{config.MESES_ES[int(periodo[5:7]) - 1]} {periodo[:4]}"


def periodo_valido(texto):
    return bool(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", str(texto or "").strip()))


def a_float(texto):
    """'1.250.000,50' o '1250000.5' -> float. Lanza ValueError si no es un número."""
    t = str(texto).strip().replace("$", "").replace(" ", "")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif t.count(".") > 1 or re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    return float(t)


def fmt_pesos(valor):
    """1250000 -> '1.250.000'; con centavos, '1.250.000,50'."""
    c = int(round(abs(float(valor)) * 100))
    entero, cent = divmod(c, 100)
    txt = f"{entero:,}".replace(",", ".")
    txt = f"{txt},{cent:02d}" if cent else txt
    return ("-" if float(valor) < 0 else "") + txt


PASOS_REDONDEO = {"Unidad": 1, "Decena": 10, "Centena": 100, "Mil": 1000}


def redondear(valor, paso, modo):
    """Redondea 'valor' a múltiplos de 'paso' (1, 10, 100, 1000). modo: 'arriba', 'abajo' o 'cercano'."""
    import math
    cociente = valor / paso
    if modo == "arriba":
        n = math.ceil(round(cociente, 9))
    elif modo == "abajo":
        n = math.floor(round(cociente, 9))
    else:
        n = math.floor(cociente + 0.5)
    return float(n * paso)
