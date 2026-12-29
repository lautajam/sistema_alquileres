# -*- coding: utf-8 -*-
"""
indices.py
----------
Series de los índices de actualización (ICL, IPC y CER) y el cálculo del factor de aumento entre dos meses.
Solo se guarda un año móvil: cada mes se borra el mismo mes del año anterior.

Fuentes automáticas (gratis, sin clave):
    ICL, CER   API de estadísticas del BCRA (v4.0), serie diaria: se toma el valor del primer día de cada mes.
    IPC        API de series de tiempo de datos.gob.ar (INDEC), nivel mensual; los últimos meses que
               todavía no cargó datos.gob.ar se completan con la inflación mensual que publica el BCRA.

Factor de aumento de un contrato que se actualiza en el mes M con base en el mes B:
    factor = valor(M - desfase) / valor(B - desfase)
El desfase es 0 para ICL y CER (valor del día 1) y 1 para el IPC, que se publica con demora: así, un contrato
de septiembre que aumenta en enero usa la inflación de septiembre a diciembre. Es una convención: conviene
contrastarla con el contrato.
"""

import json
import logging
import urllib.parse
import urllib.request

import db
from utils import mes_actual, sumar_meses

logger = logging.getLogger(__name__)

# nombre -> dict(fuente, id, desfase, descripcion)
INDICES = {
    "ICL": {"fuente": "bcra", "id": 40, "desfase": 0, "desc": "Índice de Contratos de Locación (BCRA)"},
    "IPC": {"fuente": "datos", "id": "148.3_INIVELNAL_DICI_M_26", "desfase": 1, "desc": "IPC nacional, nivel general (INDEC)"},
    "CER": {"fuente": "bcra", "id": 30, "desfase": 0, "desc": "Coeficiente de Estabilización de Referencia (BCRA)"},
}
NOMBRES = list(INDICES)


def _get_json(url, intentos=2):
    """GET con timeout corto y un reintento: si la fuente se cuelga, no se queda esperando minutos."""
    req = urllib.request.Request(url, headers={"User-Agent": "sistema-alquileres"})
    for n in range(intentos):
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            if n == intentos - 1:
                raise


def _desde(indice=None):
    """
    Primer mes que se conserva: año móvil de 12 meses, igual para todos los índices. En cada mes se borra el
    de ese mismo mes del año anterior (en diciembre 2026 queda de enero a diciembre 2026; en enero 2027 se
    borra enero 2026).
    """
    return sumar_meses(mes_actual(), -11)


def _bajar_bcra(id_variable, desde):
    """{ 'AAAA-MM': valor del primer día disponible del mes }."""
    desde = desde + "-01"
    por_mes = {}
    offset = 0
    while True:
        url = (f"https://api.bcra.gob.ar/estadisticas/v4.0/Monetarias/{id_variable}?"
               + urllib.parse.urlencode({"desde": desde, "limit": 1000, "offset": offset}))
        datos = _get_json(url)
        detalle = datos["results"][0]["detalle"] if datos.get("results") else []
        for d in detalle:
            # solo cuenta el valor del día 1: un mes del que el BCRA todavía no publicó su primer día no se toma
            if d["fecha"][8:10] == "01":
                por_mes[d["fecha"][:7]] = ("01", float(d["valor"]))
        total = datos["metadata"]["resultset"]["count"]
        offset += 1000
        if offset >= total or not detalle:
            break
    return {m: v for m, (_, v) in por_mes.items()}


def _bajar_datos_gob(id_serie, desde):
    url = ("https://apis.datos.gob.ar/series/api/series/?"
           + urllib.parse.urlencode({"ids": id_serie, "limit": 1000, "format": "json", "sort": "asc"}))
    datos = _get_json(url)
    return {fila[0][:7]: float(fila[1]) for fila in datos["data"] if fila[1] is not None and fila[0][:7] >= desde}


def limpiar():
    """Borra los índices que ya no se usan y, de los demás, los meses anteriores al año móvil."""
    marcas = ",".join("?" for _ in INDICES)
    db.ejecutar(f"DELETE FROM indices WHERE indice NOT IN ({marcas})", tuple(INDICES))
    for nombre in INDICES:
        db.ejecutar("DELETE FROM indices WHERE indice=? AND mes < ?", (nombre, _desde(nombre)))


def _completar_ipc_con_bcra(serie, desde):
    """
    datos.gob.ar (INDEC) tarda en cargar los últimos meses. El BCRA publica la inflación mensual (variable 27,
    con 1 decimal, igual a la del INDEC) apenas sale: con ella se continúan los niveles del IPC hasta el último
    mes publicado. Cuando datos.gob.ar carga ese mes, el valor exacto lo reemplaza.
    """
    if not serie:
        return serie
    url = ("https://api.bcra.gob.ar/estadisticas/v4.0/Monetarias/27?"
           + urllib.parse.urlencode({"desde": desde + "-01", "limit": 1000}))
    variaciones = {d["fecha"][:7]: float(d["valor"]) for d in _get_json(url)["results"][0]["detalle"]}
    ultimo = max(serie)
    nivel = serie[ultimo]
    for mes in sorted(m for m in variaciones if m > ultimo):
        nivel *= 1 + variaciones[mes] / 100
        serie[mes] = nivel
    return serie


def actualizar(indice):
    """Descarga la serie de un índice automático y la guarda (no pisa los valores cargados a mano).
    Devuelve la cantidad de meses guardados. Lanza excepción si no hay conexión o falla la fuente."""
    cfg = INDICES[indice]
    if cfg["fuente"] == "manual":
        raise ValueError(f"{indice} no tiene fuente automática: se carga a mano.")
    desde = _desde(indice)
    serie = _bajar_bcra(cfg["id"], desde) if cfg["fuente"] == "bcra" else _bajar_datos_gob(cfg["id"], desde)
    if indice == "IPC":
        try:
            serie = _completar_ipc_con_bcra(serie, desde)
        except Exception as e:                       # si el BCRA falla, queda lo que haya bajado el INDEC
            logger.warning("No se pudo completar el IPC con el BCRA: %s", e)
    limpiar()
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
