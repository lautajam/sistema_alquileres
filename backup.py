# -*- coding: utf-8 -*-
"""Copias de seguridad (zip) de la base, la planilla y la configuración. Se guardan en backups/."""

import logging
import os
import re
import shutil
import sqlite3
import zipfile
from datetime import datetime

import alquileres
import config

logger = logging.getLogger(__name__)
_DIAS_AUTO = 14        # se conservan los backups automáticos de los últimos 14 días...
_MESES_AUTO = 12       # ...y el último de cada uno de los 12 meses anteriores


def carpeta_copia():
    """Carpeta extra (pendrive, Drive, OneDrive...) donde se copia cada backup; '' si no hay."""
    return alquileres.get_preferencia("backup_copia", "")


def error_copia():
    return alquileres.get_preferencia("backup_copia_error", "")


def _copiar_a_otra_carpeta(ruta):
    """Copia el backup a la carpeta extra. Si falla no corta nada: queda anotado para avisar."""
    destino = carpeta_copia()
    if not destino:
        return
    try:
        os.makedirs(destino, exist_ok=True)
        shutil.copy2(ruta, destino)
        _podar_automaticos(destino)
        alquileres.set_preferencia("backup_copia_error", "")
    except Exception as e:
        logger.warning("No se pudo copiar el backup a %s: %s", destino, e)
        alquileres.set_preferencia("backup_copia_error", f"{destino}: {e}")


def _podar_automaticos(carpeta=None):
    """Deja un solo backup automático por día (el último) y borra los que ya no hacen falta."""
    carpeta = carpeta or config.BACKUPS_DIR
    por_dia = {}
    for f in sorted(os.listdir(carpeta)):
        m = re.fullmatch(r"backup_auto_(\d{8})(?:_\d{6})?\.zip", f)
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
    nombre = f"backup_{'auto' if automatico else 'alquileres'}_{datetime.now():%Y%m%d_%H%M%S}.zip"
    ruta = os.path.join(config.BACKUPS_DIR, nombre)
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
    _copiar_a_otra_carpeta(ruta)
    logger.info("Backup creado: %s", ruta)
    return ruta


def listar():
    if not os.path.isdir(config.BACKUPS_DIR):
        return []
    return sorted((os.path.join(config.BACKUPS_DIR, f) for f in os.listdir(config.BACKUPS_DIR) if f.endswith(".zip")), reverse=True)


def restaurar(ruta_zip):
    """Restaura la base, la configuración y los recibos desde un backup. Antes hace un backup de lo actual."""
    with zipfile.ZipFile(ruta_zip) as z:
        if "datos/alquileres.db" not in z.namelist():
            raise ValueError("El archivo no es un backup de este programa.")
        crear(automatico=True)
        z.extractall(config.BASE_DIR)
    logger.info("Backup restaurado: %s", ruta_zip)
