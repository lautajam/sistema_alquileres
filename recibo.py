# -*- coding: utf-8 -*-
"""
recibo.py
---------
Arma los datos de cada recibo de alquiler: los valores de los marcadores {{CLAVE}} de
plantilla/recibo.html. Son funciones puras (no leen ni escriben archivos).

Marcadores de la plantilla:
    {{LOGO}} {{INMOBILIARIA_NOMBRE}} {{INMOBILIARIA_SUBTITULO}}   (vacíos en el recibo sin datos de la inmobiliaria)
    {{DIRECCION}}  propiedad alquilada
    {{PERIODO}}    mes que se cobra            {{NUMERO_RECIBO}}   {{FECHA_LINEA}}
    {{INQUILINO}}  {{PROPIETARIO}}
    {{RECIBI_DE}}  {{IMPORTE}}  {{IMPORTE_LETRAS}}
    {{INMOBILIARIA_TELEFONO}} {{INMOBILIARIA_EMAIL}}
La firma y las casillas de servicios (AYSA, Edesur, etc.) se completan a mano: no llevan marcadores.
"""

import html
from datetime import date

import re


def _centavos(valor):
    try:
        return int(round(abs(float(valor)) * 100))
    except (TypeError, ValueError):
        return 0


def formato_importe(valor):
    """67000 -> '67.000'; 67000.5 -> '67.000,50' (sin el signo $: la plantilla lo agrega)."""
    total = _centavos(valor)
    entero, cent = divmod(total, 100)
    texto = f"{entero:,}".replace(",", ".")
    return f"{texto},{cent:02d}" if cent else texto


_UNIDADES = ["", "UN", "DOS", "TRES", "CUATRO", "CINCO", "SEIS", "SIETE", "OCHO", "NUEVE", "DIEZ", "ONCE", "DOCE",
             "TRECE", "CATORCE", "QUINCE", "DIECISÉIS", "DIECISIETE", "DIECIOCHO", "DIECINUEVE", "VEINTE",
             "VEINTIÚN", "VEINTIDÓS", "VEINTITRÉS", "VEINTICUATRO", "VEINTICINCO", "VEINTISÉIS", "VEINTISIETE",
             "VEINTIOCHO", "VEINTINUEVE"]
_DECENAS = ["", "", "", "TREINTA", "CUARENTA", "CINCUENTA", "SESENTA", "SETENTA", "OCHENTA", "NOVENTA"]
_CENTENAS = ["", "CIENTO", "DOSCIENTOS", "TRESCIENTOS", "CUATROCIENTOS", "QUINIENTOS", "SEISCIENTOS",
             "SETECIENTOS", "OCHOCIENTOS", "NOVECIENTOS"]


def _menor_de_mil(n):
    """1..999 en letras (con 'UN' delante de mil/millón, que es como se apocopa)."""
    if n == 100:
        return "CIEN"
    partes = [_CENTENAS[n // 100]]
    resto = n % 100
    if resto < 30:
        partes.append(_UNIDADES[resto])
    else:
        d, u = divmod(resto, 10)
        partes.append(_DECENAS[d] + (f" Y {_UNIDADES[u]}" if u else ""))
    return " ".join(p for p in partes if p)


def numero_a_letras(n, _apocopar=False):
    """
    Entero (0 a 999.999.999.999) en letras mayúsculas: 67000 -> 'SESENTA Y SIETE MIL',
    21 -> 'VEINTIUNO', 21000 -> 'VEINTIÚN MIL'.
    """
    n = int(n)
    if n == 0:
        return "CERO"
    if n < 0 or n >= 10 ** 12:
        raise ValueError("Importe fuera de rango")
    millones, resto = divmod(n, 10 ** 6)
    miles, unidades = divmod(resto, 1000)
    partes = []
    if millones:
        partes.append("UN MILLÓN" if millones == 1 else numero_a_letras(millones, True) + " MILLONES")
    if miles:
        partes.append("MIL" if miles == 1 else _menor_de_mil(miles) + " MIL")
    if unidades:
        partes.append(_menor_de_mil(unidades))
    texto = " ".join(partes)
    if unidades and not _apocopar:      # al final va 'UNO' / 'VEINTIUNO', no 'UN' / 'VEINTIÚN'
        texto = re.sub(r"VEINTIÚN$", "VEINTIUNO", re.sub(r"\bUN$", "UNO", texto))
    return texto


def importe_en_letras(valor):
    """67000 -> 'SESENTA Y SIETE MIL'; 67000.5 -> 'SESENTA Y SIETE MIL CON 50/100'."""
    entero, cent = divmod(_centavos(valor), 100)
    texto = numero_a_letras(entero)
    return f"{texto} CON {cent:02d}/100" if cent else texto


def fecha_linea(localidad, fecha):
    """'Buenos Aires, 24/09/26' (sin localidad, solo la fecha)."""
    f = fecha.strftime("%d/%m/%Y")
    return f"{localidad}, {f}" if localidad else f


SERVICIOS_STANDARD = ("AYSA", "EDESUR", "METROGAS", "MUNICIPAL", "ABL")


def bloque_servicios(servicios, texto_particular=""):
    """
    HTML del recuadro de servicios del recibo: una fila por servicio (con la raya del día y el casillero, para
    completar a mano). Sin servicios, lo reemplaza el texto particular del alquiler (si tiene); sin ninguno de
    los dos, no se imprime nada.
    """
    if servicios:
        filas = "".join(
            f'<tr><td class="s-nombre">{html.escape(n)}</td><td class="s-dia">&nbsp;</td><td class="s-check">&nbsp;</td></tr>'
            for n in servicios)
        return ('<p class="serv-titulo">Servicios (completar a mano)</p>'
                '<table class="servicios" cellpadding="0" cellspacing="0">'
                '<tr><th class="s-nombre">Servicio</th><th class="s-dia">Vence el d&iacute;a</th>'
                '<th class="s-check">Pagado</th></tr>' + filas + '</table>')
    if (texto_particular or "").strip():
        return '<p class="serv-titulo">Servicios</p><p class="texto-serv">' + _texto_html(texto_particular) + '</p>'
    return ""


def _texto_html(texto):
    return html.escape(texto.strip(), quote=False).replace("\r", "").replace("\n", "<br/>")


def texto_del_recibo(texto, variables):
    """Reemplaza las {variables} del texto; si el texto tiene llaves que no son variables, queda tal cual."""
    try:
        return (texto or "").format(**variables)
    except (KeyError, IndexError, ValueError):
        return texto or ""


def _raya(n):
    """Línea para completar a mano cuando un dato queda vacío."""
    return "_" * n


def _numero(n):
    if n in (None, ""):
        return ""
    try:
        return f"{int(n):06d}"
    except (TypeError, ValueError):
        return str(n)


def armar_datos(*, numero, fecha, inmobiliaria, alquiler=None, periodo_texto="", importe=None,
                recibi_de="", con_datos_inmobiliaria=True, texto="", n_aumento=""):
    """
    Datos del recibo. Sin 'alquiler' ni 'importe' se arma un recibo en blanco (con los servicios estándar para
    completar a mano). Con con_datos_inmobiliaria=False se quitan el logo, el nombre, el teléfono y el email de la
    inmobiliaria: queda un recibo común.

    Por alquiler: los servicios que tiene (o su texto particular si no tiene ninguno). 'texto' es el texto del mes
    (ver alquileres.texto_del_mes); admite {direccion} {inquilino} {propietario} {periodo} {importe} {n_aumento}.
    """
    a = alquiler or {}
    inmo = inmobiliaria if con_datos_inmobiliaria else {}
    hay_importe = importe not in (None, "")
    if alquiler is None:
        servicios, particular, texto = list(SERVICIOS_STANDARD), "", ""        # en blanco: sin texto
    else:
        servicios = [x for x in (a.get("servicios") or "").split(";") if x.strip()] + \
                    [x.strip().upper() for x in (a.get("servicios_extra") or "").split(",") if x.strip()]
        particular = a.get("texto_servicios", "")
        variables = {"direccion": a.get("direccion", ""), "inquilino": a.get("inquilino", ""),
                     "propietario": a.get("propietario", ""), "periodo": periodo_texto.title(),
                     "importe": formato_importe(importe) if hay_importe else "", "n_aumento": n_aumento}
        texto = texto_del_recibo(texto, variables)
    pie = " | ".join(x for x in (inmo.get("direccion", ""),
                                 ("Tel: " + inmo["telefono"]) if inmo.get("telefono") else "",
                                 ("Email: " + inmo["email"]) if inmo.get("email") else "") if x)
    return {
        "INMOBILIARIA_NOMBRE": inmo.get("nombre", ""),
        "INMOBILIARIA_SUBTITULO": inmo.get("subtitulo", ""),
        "DIRECCION": a.get("direccion") or _raya(26),
        "PERIODO": periodo_texto or _raya(14),
        "NUMERO_RECIBO": _numero(numero),
        "FECHA_LINEA": fecha_linea(inmo.get("localidad", ""), fecha) if fecha else "____/____/______",
        "INQUILINO": a.get("inquilino") or _raya(24),
        "PROPIETARIO": a.get("propietario") or _raya(24),
        "RECIBI_DE": recibi_de or a.get("inquilino", ""),
        "IMPORTE": formato_importe(importe) if hay_importe else _raya(9),
        "IMPORTE_LETRAS": importe_en_letras(importe) if hay_importe else _raya(38),
        "SERVICIOS": bloque_servicios(servicios, particular),
        "TEXTO_RECIBO": ('<p class="texto-recibo">' + _texto_html(texto) + '</p>') if texto.strip() else "",
        "PIE": ('<p class="pie">' + html.escape(pie, quote=False) + '</p>') if pie else "",
        "CON_LOGO": con_datos_inmobiliaria,
    }
