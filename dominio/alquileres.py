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

import calendar
import json
from datetime import date

from nucleo import config
from nucleo import db
from dominio import indices
from nucleo.utils import fmt_decimal, fmt_pesos, mes_actual, periodo_texto, diferencia_meses, ruta_absoluta_recibo, ruta_relativa_recibo, sumar_meses


def listar(solo_activos=True):
    """Alquileres habilitados (los terminados solo con solo_activos=False)."""
    sql = "SELECT * FROM alquileres" + (" WHERE activo=1" if solo_activos else "") + " ORDER BY activo DESC, direccion"
    return db.consultar(sql)


def _clave_codigo(c):
    return " ".join((c or "").lower().split())


def codigo_repetido(codigo, excluir_id=None):
    """El alquiler (terminado o no) que ya usa ese número de la inmobiliaria, o None."""
    clave = _clave_codigo(codigo)
    if not clave:
        return None
    for a in listar(False):
        if a["id"] != excluir_id and _clave_codigo(a["codigo"]) == clave:
            return a
    return None


def siguiente_codigo():
    """El número que sigue al más alto cargado (para sugerirlo al dar de alta)."""
    nums = [int(a["codigo"]) for a in listar(False) if a["codigo"].strip().isdigit()]
    return str(max(nums) + 1) if nums else "1"


def obtener(alquiler_id):
    f = db.consultar("SELECT * FROM alquileres WHERE id=?", (alquiler_id,))
    return f[0] if f else None


def _validar(d, excluir_id=None):
    d["codigo"] = (d.get("codigo") or "").strip()
    if not d["codigo"]:
        raise ValueError("Completá el número de cliente (el de la inmobiliaria).")
    otro = codigo_repetido(d["codigo"], excluir_id)
    if otro:
        raise ValueError(f"El número {d['codigo']} ya lo tiene el cliente del alquiler de {otro['direccion']}"
                         f" ({otro['inquilino']}). Cada cliente lleva un número distinto.")
    if not d["direccion"].strip() or not d["inquilino"].strip():
        raise ValueError("Completá la dirección y el inquilino.")
    if d["monto_inicial"] <= 0:
        raise ValueError("El valor inicial tiene que ser mayor a cero.")
    if d["periodo_meses"] < 1:
        raise ValueError("El período de actualización tiene que ser de 1 mes o más.")
    if d["indice"] not in indices.INDICES:
        raise ValueError("Elegí un índice de actualización.")


SERVICIOS_STANDARD = config.SERVICIOS_STANDARD

_CAMPOS = ("codigo", "direccion", "inquilino", "propietario", "inicio", "monto_inicial", "periodo_meses", "indice",
           "duracion_meses", "notas", "servicios", "servicios_extra", "texto_servicios", "texto_recibo", "texto_aumento",
           "texto_primer_aumento", "texto_ultimo_mes")


def crear(**d):
    if not (d.get("codigo") or "").strip():
        d["codigo"] = siguiente_codigo()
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
    _validar(d, alquiler_id)
    previo = obtener(alquiler_id)
    sets = ", ".join(f"{c}=?" for c in _CAMPOS)
    db.ejecutar(f"UPDATE alquileres SET {sets} WHERE id=?", [d[c] for c in _CAMPOS] + [alquiler_id])
    if previo and previo["inicio"] != d["inicio"]:
        # contrato renovado (o arranque corregido): los aumentos de antes del nuevo arranque ya no valen
        db.ejecutar("DELETE FROM ajustes WHERE alquiler_id=? AND mes<=?", (alquiler_id, d["inicio"]))


def terminar(alquiler_id):
    """Da el alquiler por terminado: queda inhabilitado (sin aumentos ni recibos) hasta que se renueve."""
    db.ejecutar("UPDATE alquileres SET activo=0, terminado_en=? WHERE id=?", (mes_actual(), alquiler_id))


def renovar(alquiler_id, inicio, duracion_meses, monto_inicial=None, periodo_meses=None, indice=None):
    """
    Renueva el contrato desde el mes 'inicio': el contrato anterior queda guardado en el historial y el alquiler
    vuelve a estar habilitado, con sus aumentos contados de nuevo desde la renovación.
    """
    a = obtener(alquiler_id)
    if inicio <= a["inicio"]:
        raise ValueError("La renovación tiene que arrancar después del arranque del contrato actual.")
    monto = monto_inicial if monto_inicial else monto_en(a, inicio)
    db.ejecutar(
        "INSERT INTO contratos_previos (alquiler_id, inicio, monto_inicial, periodo_meses, indice, duracion_meses, ajustes,"
        " renovado) VALUES (?,?,?,?,?,?,?,?)",
        (alquiler_id, a["inicio"], a["monto_inicial"], a["periodo_meses"], a["indice"], a["duracion_meses"],
         json.dumps([[x["mes"], x["monto"]] for x in ajustes(alquiler_id)]), inicio))
    db.ejecutar("UPDATE alquileres SET inicio=?, monto_inicial=?, duracion_meses=?, periodo_meses=?, indice=?, activo=1,"
                " terminado_en='' WHERE id=?",
                (inicio, round(float(monto), 2), duracion_meses, periodo_meses or a["periodo_meses"],
                 indice or a["indice"], alquiler_id))
    db.ejecutar("DELETE FROM ajustes WHERE alquiler_id=?", (alquiler_id,))


def contratos_previos(alquiler_id):
    return db.consultar("SELECT * FROM contratos_previos WHERE alquiler_id=? ORDER BY id", (alquiler_id,))


def _tramo(inicio, monto_inicial, periodo_meses, duracion, aplicados, hoy, terminado=False, terminado_en="", cierre=None):
    """
    Filas del historial de un contrato: inicio, cada aumento que corresponde (aplicado, sin registrar, atrasado,
    de este mes o futuro) y el fin. 'cierre' es el mes en que se renovó, si este contrato ya fue reemplazado.
    """
    vence = sumar_meses(inicio, duracion - 1) if duracion else None
    aj = dict(aplicados)
    filas = [{"tipo": "inicio", "mes": inicio, "anterior": None, "nuevo": monto_inicial}]
    meses, m = set(aj), sumar_meses(inicio, periodo_meses)
    while len(meses) < 600:
        if (vence and m > vence) or (cierre and m >= cierre):
            break
        meses.add(m)
        if not vence and not cierre and m > hoy:           # sin fecha de fin: hasta el próximo aumento
            break
        m = sumar_meses(m, periodo_meses)
    ultimo, ultimo_aplicado, primero, n = monto_inicial, max(aj) if aj else "", True, 0
    for m in sorted(meses):
        if m in aj:
            n += 1
            filas.append({"tipo": "aplicado", "n": n, "mes": m, "anterior": ultimo, "nuevo": aj[m]})
            ultimo = aj[m]
            continue
        if m < ultimo_aplicado or cierre:
            tipo = "sinregistro"
        elif terminado:
            continue
        else:
            tipo = "atrasado" if m < hoy else "este_mes" if m == hoy else "futuro"
        n += 1
        filas.append({"tipo": tipo, "n": n, "mes": m, "anterior": ultimo if primero and tipo != "sinregistro" else None,
                      "nuevo": None})
        primero = primero and tipo == "sinregistro"
    cortado = terminado and terminado_en and terminado_en != vence
    if cortado and (not vence or terminado_en < vence):         # se terminó antes de la fecha de fin
        filas.append({"tipo": "terminado", "mes": terminado_en})
    if vence:
        filas.append({"tipo": "fin", "mes": vence})
    if cortado and vence and terminado_en > vence:
        filas.append({"tipo": "terminado", "mes": terminado_en})
    if cierre:
        filas.append({"tipo": "renovacion", "mes": cierre})
    return filas


def historial(a):
    """Todo lo que pasó (y va a pasar) con el alquiler, contrato por contrato, para la ventana de historial."""
    hoy = mes_actual()
    filas = []
    for p in contratos_previos(a["id"]):
        filas += _tramo(p["inicio"], p["monto_inicial"], p["periodo_meses"], p["duracion_meses"],
                        [tuple(x) for x in json.loads(p["ajustes"])], hoy, cierre=p["renovado"])
    return filas + _tramo(a["inicio"], a["monto_inicial"], a["periodo_meses"], a["duracion_meses"],
                          [(x["mes"], x["monto"]) for x in ajustes(a["id"])], hoy, terminado=not a["activo"],
                          terminado_en=a.get("terminado_en", ""))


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
        vence = vence_contrato(a)
        if mes_aumento > mes or (vence and mes_aumento > vence):      # no hay aumento después del fin del contrato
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


def aumentos_aplicados(mes):
    """Aumentos que ya se aplicaron en 'mes': [{'alquiler', 'mes_aumento', 'monto_anterior', 'monto_nuevo'}]."""
    filas = []
    for a in listar():
        anterior = a["monto_inicial"]
        for aj in ajustes(a["id"]):
            if aj["mes"] == mes:
                filas.append({"alquiler": a, "mes_aumento": mes, "monto_anterior": anterior, "monto_nuevo": aj["monto"]})
            anterior = aj["monto"]
    return sorted(filas, key=lambda x: x["alquiler"]["direccion"])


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


def alquileres_con_aumentos():
    """[(alquiler, último aumento aplicado)] de los alquileres que tienen alguno, el más reciente primero."""
    filas = []
    for a in listar():
        aj = ajustes(a["id"])
        if aj:
            filas.append((a, aj[-1]))
    return sorted(filas, key=lambda x: x[1]["mes"], reverse=True)


def vence_contrato(a):
    """Mes en que termina el contrato, o None si no se cargó la duración."""
    return sumar_meses(a["inicio"], a["duracion_meses"] - 1) if a["duracion_meses"] else None


# --- recibos ---

def siguiente_numero():
    f = db.consultar("SELECT MAX(numero) AS n FROM recibos")
    return (f[0]["n"] or 0) + 1


def periodos_tildados(alquiler_id):
    return {f["periodo"] for f in db.consultar(
        "SELECT periodo FROM recibo_tildes WHERE alquiler_id=? AND tildado=1", (alquiler_id,))}


def set_tilde(alquiler_id, periodo, tildado):
    db.ejecutar("INSERT OR REPLACE INTO recibo_tildes (alquiler_id, periodo, tildado) VALUES (?,?,?)",
                (alquiler_id, periodo, 1 if tildado else 0))


def registrar_recibo(numero, alquiler_id, fecha, periodo, inquilino, direccion, importe, archivo,
                     periodo_texto="", tipo="normal"):
    """'periodo_texto' y 'tipo' ('normal', 'manual', 'blanco') sirven para los recibos que no son de un mes de un alquiler."""
    if alquiler_id and periodo:
        set_tilde(alquiler_id, periodo, True)            # al generar el recibo, el mes queda tildado
    db.ejecutar("INSERT INTO recibos (numero, alquiler_id, fecha, periodo, inquilino, direccion, importe, archivo,"
                " periodo_texto, tipo) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (numero, alquiler_id, fecha, periodo, inquilino, direccion, importe,
                 ruta_relativa_recibo(archivo, config.RECIBOS_DIR), periodo_texto, tipo))


def obtener_recibo(numero):
    f = _con_ruta(db.consultar("SELECT * FROM recibos WHERE numero=?", (numero,)))
    return f[0] if f else None


def anular_recibo(numero):
    """
    Marca el recibo como anulado. Conserva el número (la numeración sigue sin saltos) y destilda el mes si no
    quedó otro recibo válido de ese alquiler. El sello «ANULADO» en el PDF lo pone pdf_generator.estampar_anulado.
    """
    r = obtener_recibo(numero)
    if not r:
        raise ValueError("No existe ese recibo.")
    db.ejecutar("UPDATE recibos SET anulado=1 WHERE numero=?", (numero,))
    if r["alquiler_id"] and r["periodo"] and not db.consultar(
            "SELECT 1 FROM recibos WHERE alquiler_id=? AND periodo=? AND anulado=0", (r["alquiler_id"], r["periodo"])):
        set_tilde(r["alquiler_id"], r["periodo"], False)
    return r


def _con_ruta(filas):
    """La base guarda la ruta del PDF relativa a recibos/; acá se devuelve la ruta completa."""
    for f in filas:
        f["archivo"] = ruta_absoluta_recibo(f["archivo"])
    return filas


def recibos(alquiler_id=None):
    if alquiler_id:
        return _con_ruta(db.consultar("SELECT * FROM recibos WHERE alquiler_id=? ORDER BY numero DESC", (alquiler_id,)))
    return _con_ruta(db.consultar("SELECT * FROM recibos ORDER BY numero DESC"))


def recibos_del_periodo(periodo):
    return {r["alquiler_id"]: r for r in _con_ruta(
        db.consultar("SELECT * FROM recibos WHERE periodo=? AND anulado=0", (periodo,)))}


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


_ORDINALES = ["", "primer", "segundo", "tercer", "cuarto", "quinto", "sexto", "séptimo", "octavo", "noveno", "décimo"]


def numero_aumento(a, periodo):
    """Cuántos aumentos lleva el contrato en 'periodo' (1 = el primero); 0 si ese mes no es de aumento."""
    meses = [x["mes"] for x in ajustes(a["id"])]
    if periodo in meses:
        return meses.index(periodo) + 1
    if periodo > a["inicio"] and diferencia_meses(a["inicio"], periodo) % a["periodo_meses"] == 0:
        return diferencia_meses(a["inicio"], periodo) // a["periodo_meses"]
    return 0


def texto_n_aumento(a, periodo):
    """'segundo', 'tercero'... para {n_aumento}; '' si ese mes no es de aumento."""
    n = numero_aumento(a, periodo) if periodo else 0
    return "" if n == 0 else (_ORDINALES[n] if n < len(_ORDINALES) else f"{n}°")


VARIABLES_TEXTO = ("direccion", "inquilino", "propietario", "periodo", "importe", "n_aumento", "monto_anterior",
                   "porcentaje", "indice", "proximo_aumento", "vence", "inmobiliaria", "telefono")


def variables_texto(a, periodo, inmo, importe=None):
    """Valores de las {variables} que se pueden usar en los textos del recibo y del mail (vacío si no corresponde)."""
    inmo = inmo or {}
    v = {"direccion": a.get("direccion", ""), "inquilino": a.get("inquilino", ""),
         "propietario": a.get("propietario", ""), "periodo": periodo_texto(periodo).title() if periodo else "",
         "importe": fmt_pesos(importe) if importe not in (None, "") else "", "n_aumento": "",
         "monto_anterior": "", "porcentaje": "", "indice": a.get("indice", ""), "proximo_aumento": "", "vence": "",
         "inmobiliaria": inmo.get("nombre", ""), "telefono": inmo.get("telefono", "")}
    if not a.get("inicio"):
        return v
    vence = vence_contrato(a)
    v["vence"] = periodo_texto(vence).title() if vence else ""
    if periodo:
        v["n_aumento"] = texto_n_aumento(a, periodo)
        aplicados = {x["mes"]: x["monto"] for x in ajustes(a["id"])} if a.get("id") else {}
        if periodo in aplicados:
            anterior = a["monto_inicial"]
            for mes, monto in sorted(aplicados.items()):
                if mes >= periodo:
                    break
                anterior = monto
            v["monto_anterior"] = fmt_pesos(anterior)
            v["porcentaje"] = fmt_decimal((aplicados[periodo] / anterior - 1) * 100, 2) + " %"
        if periodo >= a["inicio"]:
            prox = sumar_meses(a["inicio"], (diferencia_meses(a["inicio"], periodo) // a["periodo_meses"] + 1) * a["periodo_meses"])
            if not (vence and prox > vence):
                v["proximo_aumento"] = periodo_texto(prox).title()
    return v


def contratos_del_mes(mes):
    """Alquileres habilitados cuyo contrato está vigente en 'mes'."""
    return [a for a in listar() if a["inicio"] <= mes and (not vence_contrato(a) or mes <= vence_contrato(a))]


def estado_del_mes(mes):
    """[{alquiler, monto (None si falta definir), hecho}] de los contratos vigentes en 'mes'."""
    return [{"alquiler": a, "monto": monto_conocido(a, mes), "hecho": mes in periodos_tildados(a["id"])}
            for a in contratos_del_mes(mes)]


def contratos_por_vencer(dias=90, hoy=None):
    """
    Contratos habilitados que vencen en los próximos 'dias' (o que ya vencieron y siguen sin terminarse ni renovarse),
    del que vence antes al que vence después: [{alquiler, vence, dias}]. 'dias' negativo = ya venció.
    """
    hoy = hoy or date.today()
    salida = []
    for a in listar():
        vence = vence_contrato(a)
        if not vence:
            continue
        fin = date(int(vence[:4]), int(vence[5:7]), calendar.monthrange(int(vence[:4]), int(vence[5:7]))[1])
        restan = (fin - hoy).days
        if restan <= dias:
            salida.append({"alquiler": a, "vence": vence, "dias": restan})
    return sorted(salida, key=lambda x: x["dias"])


def direccion_repetida(direccion, excluir_id=None):
    """El alquiler que ya tiene esa dirección (sin distinguir mayúsculas ni espacios de más), o None."""
    clave = " ".join((direccion or "").lower().split())
    for a in listar(False):
        if a["id"] != excluir_id and " ".join(a["direccion"].lower().split()) == clave:
            return a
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
