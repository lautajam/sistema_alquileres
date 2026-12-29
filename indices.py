# -*- coding: utf-8 -*-
"""
indices.py
----------
Series de los índices de actualización (ICL, IPC, UVA, CER, IPIM, IS, CAC, Casa Propia) y el
cálculo del factor de aumento entre dos meses.

Fuentes automáticas (gratis, sin clave):
    ICL, UVA, CER   API de estadísticas del BCRA (v4.0), serie diaria: se toma el valor del primer día de cada mes.
    IPC, IPIM, IS   API de series de tiempo de datos.gob.ar (INDEC), nivel mensual.
Sin fuente automática (se cargan a mano en la pestaña Índices): CAC y Casa Propia.

Factor de aumento de un contrato que se actualiza en el mes M con base en el mes B:
    factor = valor(M - desfase) / valor(B - desfase)
El desfase es 0 para los índices diarios (ICL, UVA, CER: valor del día 1) y 1 para los mensuales
publicados con demora (IPC, IPIM, IS, CAC): así, un contrato de septiembre que aumenta en enero usa
la inflación de septiembre a diciembre. Es una convención: conviene contrastarla con el contrato.
"""

import json
import logging
import urllib.parse
import urllib.request

import db
from utils import sumar_meses

logger = logging.getLogger(__name__)

# nombre -> dict(fuente, id, desfase, descripcion)
INDICES = {
    "ICL": {"fuente": "bcra", "id": 40, "desfase": 0, "desc": "Índice de Contratos de Locación (BCRA)"},
    "IPC": {"fuente": "datos", "id": "148.3_INIVELNAL_DICI_M_26", "desfase": 1, "desc": "IPC nacional, nivel general (INDEC)"},
    "CASAPROPIA": {"fuente": "manual", "id": None, "desfase": 0, "desc": "Casa Propia (carga manual)"},
    "CAC": {"fuente": "manual", "id": None, "desfase": 1, "desc": "Cámara Argentina de la Construcción (carga manual)"},
    "CER": {"fuente": "bcra", "id": 30, "desfase": 0, "desc": "Coeficiente de Estabilización de Referencia (BCRA)"},
    "IS": {"fuente": "datos", "id": "149.1_TL_INDIIOS_OCTU_0_21", "desfase": 1, "desc": "Índice de Salarios (INDEC)"},
    "IPIM": {"fuente": "datos", "id": "450.1_NIVEL_GENERAL_0_0_13_92", "desfase": 1, "desc": "IPIM nivel general, serie vigente (INDEC)"},
    "UVA": {"fuente": "bcra", "id": 31, "desfase": 0, "desc": "Unidad de Valor Adquisitivo (BCRA)"},
}
NOMBRES = list(INDICES)


def _get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "sistema-alquileres"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def _bajar_bcra(id_variable, desde="2018-01-01"):
    """{ 'AAAA-MM': valor del primer día disponible del mes }."""
    por_mes = {}
    offset = 0
    while True:
        url = (f"https://api.bcra.gob.ar/estadisticas/v4.0/Monetarias/{id_variable}?"
               + urllib.parse.urlencode({"desde": desde, "limit": 1000, "offset": offset}))
        datos = _get_json(url)
        detalle = datos["results"][0]["detalle"] if datos.get("results") else []
        for d in detalle:
            mes, dia = d["fecha"][:7], d["fecha"][8:10]
            previo = por_mes.get(mes)
            if previo is None or dia < previo[0]:
                por_mes[mes] = (dia, float(d["valor"]))
        total = datos["metadata"]["resultset"]["count"]
        offset += 1000
        if offset >= total or not detalle:
            break
    return {m: v for m, (_, v) in por_mes.items()}


def _bajar_datos_gob(id_serie):
    url = ("https://apis.datos.gob.ar/series/api/series/?"
           + urllib.parse.urlencode({"ids": id_serie, "limit": 1000, "format": "json", "sort": "asc"}))
    datos = _get_json(url)
    return {fila[0][:7]: float(fila[1]) for fila in datos["data"] if fila[1] is not None}


def actualizar(indice):
    """Descarga la serie de un índice automático y la guarda (no pisa los valores cargados a mano).
    Devuelve la cantidad de meses guardados. Lanza excepción si no hay conexión o falla la fuente."""
    cfg = INDICES[indice]
    if cfg["fuente"] == "manual":
        raise ValueError(f"{indice} no tiene fuente automática: se carga a mano.")
    serie = _bajar_bcra(cfg["id"]) if cfg["fuente"] == "bcra" else _bajar_datos_gob(cfg["id"])
    manuales = {f["mes"] for f in db.consultar("SELECT mes FROM indices WHERE indice=? AND origen='manual'", (indice,))}
    filas = [(indice, m, v, "auto") for m, v in serie.items() if m not in manuales]
    db.ejecutar_muchos("INSERT OR REPLACE INTO indices (indice, mes, valor, origen) VALUES (?,?,?,?)", filas)
    logger.info("Índice %s actualizado: %d meses", indice, len(filas))
    return len(filas)


def actualizar_todos():
    """Devuelve {indice: cantidad | 'mensaje de error'} para los índices automáticos."""
    resultado = {}
    for nombre, cfg in INDICES.items():
        if cfg["fuente"] == "manual":
            continue
        try:
            resultado[nombre] = actualizar(nombre)
        except Exception as e:
            logger.warning("No se pudo actualizar %s: %s", nombre, e)
            resultado[nombre] = f"error: {e}"
    return resultado


def guardar_manual(indice, mes, valor):
    db.ejecutar("INSERT OR REPLACE INTO indices (indice, mes, valor, origen) VALUES (?,?,?, 'manual')",
                (indice, mes, float(valor)))


def borrar_valor(indice, mes):
    db.ejecutar("DELETE FROM indices WHERE indice=? AND mes=?", (indice, mes))


def valores(indice):
    """[(mes, valor, origen)] ordenado por mes."""
    return [(f["mes"], f["valor"], f["origen"]) for f in
            db.consultar("SELECT mes, valor, origen FROM indices WHERE indice=? ORDER BY mes", (indice,))]


def ultimo_mes(indice):
    f = db.consultar("SELECT MAX(mes) AS m FROM indices WHERE indice=?", (indice,))
    return f[0]["m"] if f else None


def _valor(indice, mes):
    f = db.consultar("SELECT valor FROM indices WHERE indice=? AND mes=?", (indice, mes))
    return f[0]["valor"] if f else None


def factor(indice, mes_base, mes_aumento):
    """
    Factor por el que se multiplica el monto del mes base para el mes de aumento.
    Devuelve (factor, detalle). Si falta algún dato del índice, factor es None y el detalle
    dice cuál.
    """
    desfase = INDICES[indice]["desfase"]
    m_nuevo, m_base = sumar_meses(mes_aumento, -desfase), sumar_meses(mes_base, -desfase)
    v_nuevo, v_base = _valor(indice, m_nuevo), _valor(indice, m_base)
    faltan = [f"{indice} {m}" for m, v in ((m_base, v_base), (m_nuevo, v_nuevo)) if v is None]
    if faltan:
        return None, "falta: " + ", ".join(faltan)
    return v_nuevo / v_base, f"{indice} {m_nuevo} / {indice} {m_base}"
