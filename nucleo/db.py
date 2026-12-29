# -*- coding: utf-8 -*-
"""
db.py
-----
Base SQLite de la aplicación (datos/alquileres.db). Todas las columnas de dinero
se guardan como REAL y los períodos como texto 'AAAA-MM'.
"""

import logging
import os
import sqlite3

from nucleo import config
from nucleo import utils

logger = logging.getLogger(__name__)

ESQUEMA = """
CREATE TABLE IF NOT EXISTS alquileres (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo TEXT NOT NULL DEFAULT '',   -- número propio de la inmobiliaria (nada que ver con el id interno)
    direccion TEXT NOT NULL,
    inquilino TEXT NOT NULL,
    propietario TEXT NOT NULL DEFAULT '',
    inicio TEXT NOT NULL,              -- 'AAAA-MM': mes de arranque del contrato
    monto_inicial REAL NOT NULL,
    periodo_meses INTEGER NOT NULL,    -- cada cuántos meses se actualiza
    indice TEXT NOT NULL,              -- ICL, IPC, CASAPROPIA, CAC, CER, IS, IPIM, UVA
    duracion_meses INTEGER NOT NULL DEFAULT 0,   -- 0 = sin dato
    activo INTEGER NOT NULL DEFAULT 1,
    notas TEXT NOT NULL DEFAULT '',
    servicios TEXT NOT NULL DEFAULT '',          -- servicios que lleva el recibo, separados por ';'
    servicios_extra TEXT NOT NULL DEFAULT '',    -- otros servicios (texto libre, separados por coma)
    texto_servicios TEXT NOT NULL DEFAULT '',    -- texto particular que reemplaza a los servicios si no tiene ninguno
    texto_recibo TEXT NOT NULL DEFAULT '',       -- texto común del recibo de este alquiler (si está vacío, el de la inmobiliaria)
    texto_aumento TEXT NOT NULL DEFAULT '',      -- texto del recibo en los meses de aumento
    texto_primer_aumento TEXT NOT NULL DEFAULT '',  -- texto del recibo en el mes del primer aumento
    texto_ultimo_mes TEXT NOT NULL DEFAULT ''    -- texto del recibo en el último mes del contrato
);
-- Recibo hecho de un alquiler en un mes (tilde). Se marca solo al generar el recibo y se puede cambiar a mano.
-- Contratos anteriores de un alquiler que se renovó (el vigente está en 'alquileres'). 'ajustes' va en JSON.
CREATE TABLE IF NOT EXISTS contratos_previos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alquiler_id INTEGER NOT NULL REFERENCES alquileres(id) ON DELETE CASCADE,
    inicio TEXT NOT NULL,
    monto_inicial REAL NOT NULL,
    periodo_meses INTEGER NOT NULL,
    indice TEXT NOT NULL,
    duracion_meses INTEGER NOT NULL DEFAULT 0,
    ajustes TEXT NOT NULL DEFAULT '[]',
    renovado TEXT NOT NULL                 -- 'AAAA-MM' en que empieza la renovación
);
CREATE TABLE IF NOT EXISTS recibo_tildes (
    alquiler_id INTEGER NOT NULL REFERENCES alquileres(id) ON DELETE CASCADE,
    periodo TEXT NOT NULL,
    tildado INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (alquiler_id, periodo)
);
-- Cada aumento aplicado: el monto que rige desde 'mes'. El siguiente aumento se calcula
-- siempre desde el último de esta tabla (o desde el inicio si no hay ninguno).
CREATE TABLE IF NOT EXISTS ajustes (
    alquiler_id INTEGER NOT NULL REFERENCES alquileres(id) ON DELETE CASCADE,
    mes TEXT NOT NULL,
    monto REAL NOT NULL,
    PRIMARY KEY (alquiler_id, mes)
);
CREATE TABLE IF NOT EXISTS indices (
    indice TEXT NOT NULL,
    mes TEXT NOT NULL,
    valor REAL NOT NULL,
    origen TEXT NOT NULL DEFAULT 'auto',   -- 'auto' (descargado) o 'manual'
    PRIMARY KEY (indice, mes)
);
CREATE TABLE IF NOT EXISTS recibos (
    numero INTEGER PRIMARY KEY,
    alquiler_id INTEGER,
    fecha TEXT NOT NULL,
    periodo TEXT NOT NULL,             -- 'AAAA-MM' del alquiler que se cobra
    inquilino TEXT NOT NULL DEFAULT '',
    direccion TEXT NOT NULL DEFAULT '',
    importe REAL NOT NULL,
    archivo TEXT NOT NULL DEFAULT '',
    anulado INTEGER NOT NULL DEFAULT 0,       -- 1 = recibo anulado (conserva su número)
    periodo_texto TEXT NOT NULL DEFAULT '',   -- período escrito a mano (recibos manuales)
    tipo TEXT NOT NULL DEFAULT 'normal'       -- 'normal', 'manual' o 'blanco'
);
CREATE TABLE IF NOT EXISTS inmobiliaria (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS maestro (
    sal_password TEXT, hash_password TEXT, pregunta TEXT, sal_respuesta TEXT, hash_respuesta TEXT
);

CREATE TABLE IF NOT EXISTS emails_alquiler (
    alquiler_id INTEGER PRIMARY KEY REFERENCES alquileres(id) ON DELETE CASCADE,
    inquilino1 TEXT NOT NULL DEFAULT '', inquilino2 TEXT NOT NULL DEFAULT '',
    propietario1 TEXT NOT NULL DEFAULT '', propietario2 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS smtp (
    servidor TEXT, puerto TEXT, usuario TEXT, password TEXT, tls TEXT      -- password cifrada (secreto.py)
);
CREATE TABLE IF NOT EXISTS mail_plantilla (asunto TEXT NOT NULL DEFAULT '', cuerpo TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS mail_copia (email TEXT NOT NULL DEFAULT '', activa INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS mails_enviados (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT, numero_recibo TEXT, alquiler TEXT, destinatario TEXT, resultado TEXT, detalle TEXT
);

"""


def abrir():
    os.makedirs(config.DATOS_DIR, exist_ok=True)
    con = sqlite3.connect(config.RUTA_DB)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


_SERVICIOS_ORIGINALES = ";".join(config.SERVICIOS_STANDARD)


def _migrar(con):
    """Agrega a una base vieja las columnas nuevas, sin perder datos."""
    cols = {r[1] for r in con.execute("PRAGMA table_info(alquileres)")}
    cols_rec = {r[1] for r in con.execute("PRAGMA table_info(recibos)")}
    if "anulado" not in cols_rec:
        con.execute("ALTER TABLE recibos ADD COLUMN anulado INTEGER NOT NULL DEFAULT 0")
    if "periodo_texto" not in cols_rec:
        con.execute("ALTER TABLE recibos ADD COLUMN periodo_texto TEXT NOT NULL DEFAULT ''")
    if "tipo" not in cols_rec:
        con.execute("ALTER TABLE recibos ADD COLUMN tipo TEXT NOT NULL DEFAULT 'normal'")
        con.execute("UPDATE recibos SET tipo='blanco' WHERE alquiler_id IS NULL AND direccion='(recibo en blanco)'")
        con.execute("UPDATE recibos SET tipo='manual' WHERE alquiler_id IS NULL AND tipo='normal'")
    if "codigo" not in cols:               # número de alquiler de la inmobiliaria (los viejos quedan sin número)
        con.execute("ALTER TABLE alquileres ADD COLUMN codigo TEXT NOT NULL DEFAULT ''")
    if "terminado_en" not in cols:         # mes en que se dio por terminado (vacío = no terminado)
        con.execute("ALTER TABLE alquileres ADD COLUMN terminado_en TEXT NOT NULL DEFAULT ''")
    for nombre in ("servicios", "servicios_extra", "texto_servicios", "texto_recibo", "texto_aumento",
                   "texto_primer_aumento", "texto_ultimo_mes"):
        if nombre not in cols:
            con.execute(f"ALTER TABLE alquileres ADD COLUMN {nombre} TEXT NOT NULL DEFAULT ''")
            if nombre == "servicios":      # los alquileres que ya existían llevaban todos los servicios en el recibo
                con.execute("UPDATE alquileres SET servicios=?", (_SERVICIOS_ORIGINALES,))
    # el TC ya no es un servicio del recibo
    con.execute("UPDATE alquileres SET servicios=REPLACE(REPLACE(servicios, ';TC', ''), 'TC;', '') WHERE servicios LIKE '%TC%'")
    # los PDF de los recibos se guardan con ruta relativa a la carpeta recibos/ (sirve si se mueve el programa)
    for f in con.execute("SELECT numero, archivo FROM recibos").fetchall():
        rel = utils.ruta_relativa_recibo(f["archivo"], config.RECIBOS_DIR)
        if rel != f["archivo"]:
            con.execute("UPDATE recibos SET archivo=? WHERE numero=?", (rel, f["numero"]))
    # los recibos ya emitidos figuran como hechos
    con.execute("INSERT OR IGNORE INTO recibo_tildes (alquiler_id, periodo, tildado) "
                "SELECT alquiler_id, periodo, 1 FROM recibos WHERE alquiler_id IN (SELECT id FROM alquileres) "
                "AND periodo != ''")


def iniciar():
    con = abrir()
    try:
        con.executescript(ESQUEMA)
        _migrar(con)
        con.commit()
    finally:
        con.close()


def consultar(sql, params=()):
    """SELECT: devuelve una lista de dict."""
    con = abrir()
    try:
        return [dict(f) for f in con.execute(sql, params).fetchall()]
    finally:
        con.close()


def ejecutar(sql, params=()):
    """INSERT/UPDATE/DELETE: devuelve el id de la última fila insertada."""
    con = abrir()
    try:
        cur = con.execute(sql, params)
        con.commit()
        return cur.lastrowid
    finally:
        con.close()


def ejecutar_muchos(sql, filas):
    con = abrir()
    try:
        con.executemany(sql, filas)
        con.commit()
    finally:
        con.close()


# --- compatibilidad con maestro.py (tabla de una sola fila) ---

def leer(tabla):
    return consultar(f'SELECT * FROM "{tabla}"')


def reemplazar(tabla, filas):
    con = abrir()
    try:
        con.execute(f'DELETE FROM "{tabla}"')
        for fila in filas:
            cols = ", ".join(f'"{c}"' for c in fila)
            marcas = ", ".join("?" for _ in fila)
            con.execute(f'INSERT INTO "{tabla}" ({cols}) VALUES ({marcas})', list(fila.values()))
        con.commit()
    finally:
        con.close()
