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

from nucleo import db
from nucleo.utils import diferencia_meses, fmt_decimal, mes_actual, periodo_texto, sumar_meses

logger = logging.getLogger(__name__)

# nombre -> dict(fuente ('bcra' o 'datos'), id, desfase, desc)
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
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            if n == intentos - 1:
                raise


def _desde(indice=None):
    """
    Primer mes que se conserva: año móvil de 12 meses. En cada mes se borra el de ese mismo mes del año anterior
    (en diciembre 2026 queda de enero a diciembre 2026; en enero 2027 se borra enero 2026).
    Única excepción: si a un contrato de ese índice todavía le falta aplicar un aumento cuyo mes base es anterior
    al año móvil (ej. un contrato anual), se conserva desde ese mes base hasta que el aumento se aplique.
    """
    ventana = sumar_meses(mes_actual(), -11)
    if indice is None or indice not in INDICES:
        return ventana
    from dominio import alquileres                      # acá y no arriba: alquileres importa este módulo
    desfase = INDICES[indice]["desfase"]
    try:
        bases = []
        for a in alquileres.listar():
            if a["indice"] != indice:
                continue
            base = alquileres.base_vigente(a)[0]
            vence = alquileres.vence_contrato(a)
            if vence and sumar_meses(base, a["periodo_meses"]) > vence:
                continue                   # contrato que ya no va a tener más aumentos
            bases.append(sumar_meses(base, -desfase))
    except Exception:
        logger.exception("No se pudo calcular desde qué mes conservar el índice %s", indice)
        bases = []
    return min([ventana] + bases)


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
    """Descarga la serie de un índice y la guarda (no pisa los valores cargados a mano).
    Devuelve la cantidad de meses guardados. Lanza excepción si no hay conexión o falla la fuente."""
    cfg = INDICES[indice]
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
    faltan = [f"{indice} {periodo_texto(m).title()}" for m, v in ((m_base, v_base), (m_nuevo, v_nuevo)) if v is None]
    if faltan:
        return None, "falta: " + ", ".join(faltan)
    return v_nuevo / v_base, f"{indice} {periodo_texto(m_nuevo).title()} / {indice} {periodo_texto(m_base).title()}"


# Meses hacia adelante que se estiman como máximo (el IPC se publica con 1-2 meses de demora).
MAX_MESES_ESTIMADOS = 3


def _ultima_variacion_ipc():
    """(último mes publicado, su variación mensual en %) o (None, None) si no hay dos meses seguidos."""
    v = valores("IPC")
    if len(v) < 2:
        return None, None
    (m0, v0, _), (m1, v1, _) = v[-2], v[-1]
    if sumar_meses(m0, 1) != m1:
        return None, None
    return m1, (v1 / v0 - 1) * 100


def estimados_ipc():
    """
    [(mes, valor estimado, % mensual supuesto)] del IPC de los meses que ya corrieron y todavía no se publicaron
    (hasta el mes actual), con el mismo método que factor_con_estimacion. No se guardan en la base.
    """
    ultimo, variacion = _ultima_variacion_ipc()
    if ultimo is None:
        return []
    nivel, mes, salida = _valor("IPC", ultimo), ultimo, []
    while sumar_meses(mes, 1) <= mes_actual() and len(salida) < MAX_MESES_ESTIMADOS:
        mes = sumar_meses(mes, 1)
        nivel *= 1 + variacion / 100
        salida.append((mes, nivel, variacion))
    return salida


def estado_del_mes(mes=None):
    """
    Para cada índice, el dato que hace falta para los aumentos de este mes (el del mes, o el anterior en el IPC):
    [{indice, mes (el dato que corresponde), estado ('publicado' | 'estimado' | 'falta'), valor, variacion}].
    'estimado' es solo el IPC que todavía no salió y se calcula con la inflación del último mes publicado.
    """
    mes = mes or mes_actual()
    estimados = {m: (v, var) for m, v, var in estimados_ipc()}
    salida = []
    for n, cfg in INDICES.items():
        m = sumar_meses(mes, -cfg["desfase"])
        valor = _valor(n, m)
        variacion = None
        if valor is not None:
            previo = _valor(n, sumar_meses(m, -1))
            variacion = (valor / previo - 1) * 100 if previo else None
            estado = "publicado"
        elif n == "IPC" and m in estimados:
            (valor, variacion), estado = estimados[m], "estimado"
        else:
            estado = "falta"
        salida.append({"indice": n, "mes": m, "estado": estado, "valor": valor, "variacion": variacion})
    return salida


def factor_con_estimacion(indice, mes_base, mes_aumento):
    """
    Igual que factor(), pero si es el IPC y todavía no se publicó algún mes necesario, lo estima.
    Devuelve (factor, detalle, estimado). Método (elegido probando 8 alternativas contra los datos reales del INDEC de los últimos 12/24/36 meses):
    cada mes sin publicar se supone con la misma inflación mensual que el último mes publicado. En los últimos
    12 meses ese método se equivocó 0,31 puntos por mes en promedio y sin sesgo; el promedio del año, 0,47; la
    expectativa REM del BCRA, 0,75 y siempre por debajo. No se guarda en la base: solo se calcula al mostrar.
    """
    f, detalle = factor(indice, mes_base, mes_aumento)
    if f is not None or indice != "IPC":
        return f, detalle, False
    ultimo, variacion = _ultima_variacion_ipc()
    if ultimo is None:
        return None, detalle, False
    desfase = INDICES[indice]["desfase"]
    m_nuevo, m_base = sumar_meses(mes_aumento, -desfase), sumar_meses(mes_base, -desfase)
    v_base = _valor(indice, m_base)
    if v_base is None or m_nuevo <= ultimo or diferencia_meses(ultimo, m_nuevo) > MAX_MESES_ESTIMADOS:
        return None, detalle, False
    nivel = _valor(indice, ultimo) * (1 + variacion / 100) ** diferencia_meses(ultimo, m_nuevo)
    return (nivel / v_base,
            f"ESTIMADO: IPC {periodo_texto(m_nuevo).title()} sin publicar; se supone {fmt_decimal(variacion, 2)} % por mes "
            f"(el del último mes publicado, {periodo_texto(ultimo).title()})",
            True)
