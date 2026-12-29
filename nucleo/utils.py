# -*- coding: utf-8 -*-
"""Períodos 'AAAA-MM', importes y fechas."""

import os
import re
from datetime import date

from nucleo import config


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


def fmt_decimal(valor, decimales=4):
    """38.74 -> '38,7400'; 13172.3869 -> '13.172,3869' (formato argentino)."""
    txt = f"{abs(float(valor)):,.{decimales}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("-" if float(valor) < 0 else "") + txt


def fmt_fecha(iso):
    """'2026-12-29' -> '29/12/2026'."""
    try:
        return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"
    except Exception:
        return str(iso)


def plural(n, singular, plural_=None):
    """plural(1, 'aumento') -> '1 aumento'; plural(3, 'aumento') -> '3 aumentos'."""
    return f"{n} {singular if n == 1 else (plural_ or singular + 's')}"


def ruta_relativa_recibo(ruta, carpeta_recibos=None):
    """
    Ruta de un PDF de recibo tal como se guarda en la base: relativa a la carpeta de recibos
    ('2026-12/Recibo_000001_X.pdf'), para que siga sirviendo si se mueve la carpeta del programa o se restaura un
    backup en otra PC. Si la ruta no está dentro de una carpeta de recibos, queda tal cual.
    """
    if not ruta or not os.path.isabs(ruta):
        return ruta or ""
    if carpeta_recibos:
        try:
            rel = os.path.relpath(ruta, carpeta_recibos)
            if not rel.startswith(".."):
                return rel.replace("\\", "/")
        except ValueError:                      # está en otra unidad de disco
            pass
    partes = re.split(r"[\\/]+", ruta)
    for i in range(len(partes) - 2, -1, -1):    # la última carpeta "recibos" de la ruta
        if partes[i].lower() == "recibos":
            return "/".join(partes[i + 1:])
    return ruta


def ruta_absoluta_recibo(ruta):
    """Inversa de ruta_relativa_recibo: ruta completa del PDF (también para rutas viejas de otra carpeta o PC)."""
    if not ruta:
        return ""
    if os.path.isabs(ruta):
        if os.path.isfile(ruta):
            return ruta
        ruta = ruta_relativa_recibo(ruta)
        if os.path.isabs(ruta):
            return ruta
    return os.path.normpath(os.path.join(config.RECIBOS_DIR, ruta))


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


def guardar_logo(origen, destino, ancho_max=740, alto_max=240):
    """
    Guarda el logo como PNG achicado (nunca agranda): con ese tamaño se ve nítido en el recibo y los PDF no pesan.
    Devuelve (ancho, alto) final.
    """
    from PIL import Image
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    with Image.open(origen) as img:
        img = img.convert("RGBA")
        img.thumbnail((ancho_max, alto_max), Image.LANCZOS)
        img.save(destino, optimize=True)
        return img.size
