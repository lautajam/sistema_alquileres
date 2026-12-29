# -*- coding: utf-8 -*-
"""Copias de seguridad (zip) de la base, la planilla y la configuración. Se guardan en backups/."""

import logging
import os
import re
import sqlite3
import zipfile
from datetime import datetime

from nucleo import config

logger = logging.getLogger(__name__)
_DIAS_AUTO = 14        # se conservan los backups automáticos de los últimos 14 días...
_MESES_AUTO = 12       # ...y el último de cada uno de los 12 meses anteriores


def _podar_automaticos(carpeta=None):
    """Deja un solo backup automático por día (el último) y borra los que ya no hacen falta."""
    carpeta = carpeta or config.BACKUPS_DIR
    por_dia = {}
    for f in sorted(os.listdir(carpeta)):
        m = re.fullmatch(r"backup_auto_(\d{8})(?:_\d{6})?(?:_\d+)?\.zip", f)
        if m:
            por_dia.setdefault(m.group(1), []).append(f)
    ultimo = {d: fs[-1] for d, fs in por_dia.items()}
    dias = sorted(ultimo)
    conservar = {ultimo[d] for d in dias[-_DIAS_AUTO:]}
    por_mes = {d[:6]: ultimo[d] for d in dias}                  # el último de cada mes
    conservar |= {por_mes[m] for m in sorted(por_mes)[-(_MESES_AUTO + 1):]}
    for fs in por_dia.values():
        for f in fs:
            if f not in conservar:
                os.remove(os.path.join(carpeta, f))


def crear(automatico=False):
    """Crea el zip y devuelve su ruta. La base se copia con la API de backup de SQLite (copia consistente)."""
    os.makedirs(config.BACKUPS_DIR, exist_ok=True)
    nombre = f"backup_{'auto' if automatico else 'alquileres'}_{datetime.now():%Y%m%d_%H%M%S}"
    ruta, n = os.path.join(config.BACKUPS_DIR, nombre + ".zip"), 1
    while os.path.exists(ruta):                    # dos backups en el mismo segundo: nunca se pisa uno que ya existe
        n += 1
        ruta = os.path.join(config.BACKUPS_DIR, f"{nombre}_{n}.zip")
    tmp_db = ruta + ".db.tmp"
    try:
        origen = sqlite3.connect(config.RUTA_DB)
        copia = sqlite3.connect(tmp_db)
        origen.backup(copia)
        copia.close(); origen.close()
        with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(tmp_db, "datos/alquileres.db")
            for carpeta, destino in ((config.CONFIG_DIR, "configuracion"), (config.RECIBOS_DIR, "recibos")):
                for raiz, _, archivos in os.walk(carpeta):
                    for f in archivos:
                        p = os.path.join(raiz, f)
                        z.write(p, os.path.join(destino, os.path.relpath(p, carpeta)))
            if os.path.isfile(config.PLANILLA_XLSX):
                z.write(config.PLANILLA_XLSX, "datos/planilla_alquileres.xlsx")
    finally:
        if os.path.exists(tmp_db):
            os.remove(tmp_db)
    if automatico:
        _podar_automaticos()
    logger.info("Backup creado: %s", ruta)
    return ruta


def listar():
    """Rutas de los .zip de backups/, del más nuevo al más viejo."""
    if not os.path.isdir(config.BACKUPS_DIR):
        return []
    rutas = (os.path.join(config.BACKUPS_DIR, f) for f in os.listdir(config.BACKUPS_DIR) if f.endswith(".zip"))
    return sorted(rutas, key=os.path.getmtime, reverse=True)


def restaurar(ruta_zip):
    """
    Restaura la base, la configuración y los recibos desde un backup. Antes guarda un backup (manual, que nunca se
    borra solo) de lo actual. Devuelve (cantidad de archivos restaurados, ruta del backup previo).
    Lanza ValueError si el archivo no es un backup de este programa o tiene rutas no válidas.
    """
    try:
        z = zipfile.ZipFile(ruta_zip)
    except (zipfile.BadZipFile, OSError):
        raise ValueError("El archivo no es un backup válido: no se pudo abrir como .zip.")
    with z:
        nombres = z.namelist()
        if "datos/alquileres.db" not in nombres:
            raise ValueError("El archivo no es un backup de este programa.")
        for n in nombres:
            if os.path.isabs(n) or ".." in n.replace("\\", "/").split("/"):
                raise ValueError(f"Ruta no válida dentro del backup: {n}")
        previa = crear()
        z.extractall(config.BASE_DIR)
        cantidad = len([n for n in nombres if not n.endswith("/")])
    logger.info("Backup restaurado: %s (%d archivos)", ruta_zip, cantidad)
    return cantidad, previa
