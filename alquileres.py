# -*- coding: utf-8 -*-
"""
alquileres.py
-------------
Lógica de los contratos de alquiler: alta/edición, monto vigente, aumentos del mes y recibos.

Regla de los aumentos (encadenada): el primer aumento se calcula desde el mes de arranque y el monto
inicial; cada aumento siguiente, desde el mes y el monto del aumento anterior. Ej.: arranca en
septiembre y se actualiza cada 4 meses -> aumenta en enero (base: septiembre); el siguiente aumenta
en mayo (base: enero, con el monto ya aumentado).
"""

import db
import indices
from utils import diferencia_meses, sumar_meses


def listar(solo_activos=True):
    sql = "SELECT * FROM alquileres" + (" WHERE activo=1" if solo_activos else "") + " ORDER BY direccion"
    return db.consultar(sql)


def obtener(alquiler_id):
    f = db.consultar("SELECT * FROM alquileres WHERE id=?", (alquiler_id,))
    return f[0] if f else None


def _validar(d):
    if not d["direccion"].strip() or not d["inquilino"].strip():
        raise ValueError("Completá la dirección y el inquilino.")
    if d["monto_inicial"] <= 0:
        raise ValueError("El valor inicial tiene que ser mayor a cero.")
    if d["periodo_meses"] < 1:
        raise ValueError("El período de actualización tiene que ser de 1 mes o más.")
    if d["indice"] not in indices.INDICES:
        raise ValueError("Elegí un índice de actualización.")


SERVICIOS_STANDARD = ("AYSA", "EDESUR", "METROGAS", "MUNICIPAL", "ABL")

_CAMPOS = ("direccion", "inquilino", "propietario", "inicio", "monto_inicial", "periodo_meses", "indice",
           "duracion_meses", "notas", "servicios", "servicios_extra", "texto_servicios", "texto_recibo", "texto_aumento",
           "texto_primer_aumento", "texto_ultimo_mes")


def crear(**d):
    d.setdefault("propietario", ""); d.setdefault("duracion_meses", 0); d.setdefault("notas", "")
    d.setdefault("servicios", ";".join(SERVICIOS_STANDARD)); d.setdefault("servicios_extra", "")
    d.setdefault("texto_servicios", "")
    for c in ("texto_recibo", "texto_aumento", "texto_primer_aumento", "texto_ultimo_mes"):
        d.setdefault(c, "")
    _validar(d)
    return db.ejecutar(
        f"INSERT INTO alquileres ({', '.join(_CAMPOS)}) VALUES ({', '.join('?' * len(_CAMPOS))})",
        [d[c] for c in _CAMPOS])


def actualizar(alquiler_id, **d):
    _validar(d)
    sets = ", ".join(f"{c}=?" for c in _CAMPOS)
    db.ejecutar(f"UPDATE alquileres SET {sets} WHERE id=?", [d[c] for c in _CAMPOS] + [alquiler_id])


def eliminar(alquiler_id):
    db.ejecutar("DELETE FROM alquileres WHERE id=?", (alquiler_id,))


def ajustes(alquiler_id):
    return db.consultar("SELECT mes, monto FROM ajustes WHERE alquiler_id=? ORDER BY mes", (alquiler_id,))


def base_vigente(a):
    """(mes, monto) del último aumento aplicado, o del inicio del contrato."""
    aj = ajustes(a["id"])
    return (aj[-1]["mes"], aj[-1]["monto"]) if aj else (a["inicio"], a["monto_inicial"])


def monto_en(a, mes):
    """Monto que rige en 'mes' ('AAAA-MM'), según el contrato y los aumentos aplicados hasta ese mes."""
    monto = a["monto_inicial"]
    for aj in ajustes(a["id"]):
        if aj["mes"] <= mes:
            monto = aj["monto"]
    return monto


def monto_conocido(a, mes):
    """Monto que rige en 'mes' o None si todavía no se sabe (desde el próximo aumento sin aplicar en adelante)."""
    if mes >= proximo_aumento(a):
        return None
    return monto_en(a, mes)


def proximo_aumento(a):
    """Mes ('AAAA-MM') del próximo aumento de este contrato."""
    base_mes, _ = base_vigente(a)
    return sumar_meses(base_mes, a["periodo_meses"])


def aumentos_del_mes(mes):
    """
    Contratos que aumentan en 'mes' (o que ya debían haber aumentado y no se aplicó). Cada fila trae el
    monto actual, el factor del índice y el monto nuevo sugerido (None si falta el dato del índice).
    """
    filas = []
    for a in listar():
        base_mes, base_monto = base_vigente(a)
        mes_aumento = sumar_meses(base_mes, a["periodo_meses"])
        if mes_aumento > mes:
            continue
        # Se calcula al mes en que corresponde el aumento, no al mes consultado: si hay atraso, el
        # monto sugerido sigue siendo el del mes de aumento.
        f, detalle, estimado = indices.factor_con_estimacion(a["indice"], base_mes, mes_aumento)
        filas.append({
            "alquiler": a, "mes_aumento": mes_aumento, "atrasado": mes_aumento < mes,
            "base_mes": base_mes, "monto_actual": base_monto, "factor": f, "detalle": detalle, "estimado": estimado,
            "monto_nuevo": round(base_monto * f, 2) if f else None,
        })
    return sorted(filas, key=lambda x: (x["mes_aumento"], x["alquiler"]["direccion"]))


def aplicar_aumento(alquiler_id, mes, monto):
    """Registra el aumento (el siguiente se calculará desde acá)."""
    if monto <= 0:
        raise ValueError("El monto tiene que ser mayor a cero.")
    db.ejecutar("INSERT OR REPLACE INTO ajustes (alquiler_id, mes, monto) VALUES (?,?,?)",
                (alquiler_id, mes, round(float(monto), 2)))


def deshacer_ultimo_aumento(alquiler_id):
    aj = ajustes(alquiler_id)
    if aj:
        db.ejecutar("DELETE FROM ajustes WHERE alquiler_id=? AND mes=?", (alquiler_id, aj[-1]["mes"]))


def vence_contrato(a):
    """Mes en que termina el contrato, o None si no se cargó la duración."""
    return sumar_meses(a["inicio"], a["duracion_meses"] - 1) if a["duracion_meses"] else None


# --- recibos ---

def siguiente_numero():
    f = db.consultar("SELECT MAX(numero) AS n FROM recibos")
    return (f[0]["n"] or 0) + 1


def servicios_de(a):
    """Lista de servicios del alquiler: los tildados de la lista estándar más los extra."""
    marcados = [x for x in (a.get("servicios") or "").split(";") if x.strip()]
    extra = [x.strip().upper() for x in (a.get("servicios_extra") or "").split(",") if x.strip()]
    return marcados + extra


# --- recibos hechos (tildes) ---

def tildes_del_periodo(periodo):
    """{alquiler_id: True/False} de los alquileres con un tilde registrado en ese mes."""
    return {f["alquiler_id"]: bool(f["tildado"]) for f in
            db.consultar("SELECT alquiler_id, tildado FROM recibo_tildes WHERE periodo=?", (periodo,))}


def periodos_tildados(alquiler_id):
    return {f["periodo"] for f in db.consultar(
        "SELECT periodo FROM recibo_tildes WHERE alquiler_id=? AND tildado=1", (alquiler_id,))}


def set_tilde(alquiler_id, periodo, tildado):
    db.ejecutar("INSERT OR REPLACE INTO recibo_tildes (alquiler_id, periodo, tildado) VALUES (?,?,?)",
                (alquiler_id, periodo, 1 if tildado else 0))


def registrar_recibo(numero, alquiler_id, fecha, periodo, inquilino, direccion, importe, archivo):
    if alquiler_id and periodo:
        set_tilde(alquiler_id, periodo, True)            # al generar el recibo, el mes queda tildado
    db.ejecutar("INSERT INTO recibos (numero, alquiler_id, fecha, periodo, inquilino, direccion, importe, archivo)"
                " VALUES (?,?,?,?,?,?,?,?)", (numero, alquiler_id, fecha, periodo, inquilino, direccion, importe, archivo))


def recibos(alquiler_id=None):
    if alquiler_id:
        return db.consultar("SELECT * FROM recibos WHERE alquiler_id=? ORDER BY numero DESC", (alquiler_id,))
    return db.consultar("SELECT * FROM recibos ORDER BY numero DESC")


def recibos_del_periodo(periodo):
    return {r["alquiler_id"]: r for r in db.consultar("SELECT * FROM recibos WHERE periodo=?", (periodo,))}


# --- datos de la inmobiliaria ---

CAMPOS_INMOBILIARIA = ("nombre", "subtitulo", "localidad", "direccion", "telefono", "email", "texto_generico",
                       "texto_aumento", "texto_primer_aumento", "texto_ultimo_mes")

# Textos del recibo: (tipo, título, columna del alquiler, clave de la inmobiliaria)
TEXTOS_RECIBO = (("generico", "Común", "texto_recibo", "texto_generico"),
                 ("aumento", "Aumento", "texto_aumento", "texto_aumento"),
                 ("primer_aumento", "Primer aumento", "texto_primer_aumento", "texto_primer_aumento"),
                 ("ultimo_mes", "Último mes", "texto_ultimo_mes", "texto_ultimo_mes"))


def tipo_de_mes(a, periodo):
    """'ultimo_mes', 'primer_aumento', 'aumento' o None según lo que pasa en ese mes del contrato."""
    if periodo == vence_contrato(a):
        return "ultimo_mes"
    if periodo == sumar_meses(a["inicio"], a["periodo_meses"]):
        return "primer_aumento"
    if periodo > a["inicio"] and (diferencia_meses(a["inicio"], periodo) % a["periodo_meses"] == 0
                                  or periodo in {x["mes"] for x in ajustes(a["id"])}):
        return "aumento"
    return None


def texto_del_mes(a, periodo, inmo):
    """
    Texto que lleva el recibo de ese mes: el del tipo de mes (el del alquiler y, si no tiene, el de la
    inmobiliaria); si no hay, el texto común (también primero el del alquiler). '' si no hay ninguno.
    """
    for tipo in [t for t in (tipo_de_mes(a, periodo), "generico") if t]:
        _t, _titulo, col, clave = next(x for x in TEXTOS_RECIBO if x[0] == tipo)
        for texto in (a.get(col), inmo.get(clave)):
            if (texto or "").strip():
                return texto
    return ""


def get_inmobiliaria():
    d = {c: "" for c in CAMPOS_INMOBILIARIA}
    d.update({f["clave"]: f["valor"] for f in db.consultar("SELECT clave, valor FROM inmobiliaria")})
    return d


def save_inmobiliaria(datos):
    db.ejecutar_muchos("INSERT OR REPLACE INTO inmobiliaria (clave, valor) VALUES (?,?)",
                       [(c, str(datos[c]).strip()) for c in CAMPOS_INMOBILIARIA if c in datos])


def get_preferencia(clave, por_defecto=""):
    f = db.consultar("SELECT valor FROM inmobiliaria WHERE clave=?", ("pref_" + clave,))
    return f[0]["valor"] if f else por_defecto


def set_preferencia(clave, valor):
    db.ejecutar("INSERT OR REPLACE INTO inmobiliaria (clave, valor) VALUES (?,?)", ("pref_" + clave, str(valor)))
