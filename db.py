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

import config

logger = logging.getLogger(__name__)

ESQUEMA = """
CREATE TABLE IF NOT EXISTS alquileres (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    direccion TEXT NOT NULL,
    inquilino TEXT NOT NULL,
    propietario TEXT NOT NULL DEFAULT '',
    inicio TEXT NOT NULL,              -- 'AAAA-MM': mes de arranque del contrato
    monto_inicial REAL NOT NULL,
    periodo_meses INTEGER NOT NULL,    -- cada cuántos meses se actualiza
    indice TEXT NOT NULL,              -- ICL, IPC, CASAPROPIA, CAC, CER, IS, IPIM, UVA
    duracion_meses INTEGER NOT NULL DEFAULT 0,   -- 0 = sin dato
    activo INTEGER NOT NULL DEFAULT 1,
    notas TEXT NOT NULL DEFAULT ''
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
    archivo TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS inmobiliaria (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS maestro (
    sal_password TEXT, hash_password TEXT, pregunta TEXT, sal_respuesta TEXT, hash_respuesta TEXT
);
"""


def abrir():
    os.makedirs(config.DATOS_DIR, exist_ok=True)
    con = sqlite3.connect(config.RUTA_DB)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def iniciar():
    con = abrir()
    try:
        con.executescript(ESQUEMA)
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
