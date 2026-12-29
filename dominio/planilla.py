# -*- coding: utf-8 -*-
"""
planilla.py
-----------
Planilla de pagos en un solo Excel (datos/planilla_alquileres.xlsx), generada desde la base:
    Hoja "Alquileres"  una fila por contrato, una columna por mes del año con el monto que rige.
                       Las celdas con el recibo hecho (tildado) van en verde.
    Hoja "Aumentos"    los aumentos ya aplicados en el año y los que corresponden (con el monto sugerido).
"""

import logging
import os

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from dominio import alquileres
from nucleo import config
from nucleo.utils import periodo_texto

logger = logging.getLogger(__name__)

_AZUL = PatternFill("solid", fgColor="1800AD")
_VERDE = PatternFill("solid", fgColor="C6EFCE")
_ROJO = PatternFill("solid", fgColor="C00000")
_AMARILLO = PatternFill("solid", fgColor="FFEB9C")
_MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]


def _encabezado(ws, titulos):
    ws.append(titulos)
    for c in ws[ws.max_row]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = _AZUL
        c.alignment = Alignment(horizontal="center", vertical="center")


def generar(anio, ruta=None):
    """Genera la planilla del año y devuelve la ruta del archivo."""
    ruta = ruta or config.PLANILLA_XLSX
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    wb = Workbook()

    ws = wb.active
    ws.title = "Alquileres"
    _encabezado(ws, ["Dirección", "Inquilino", "Propietario", "Índice", "Cada (meses)"] + [f"{m} {anio}" for m in _MESES])
    totales, cobrados = [0.0] * 13, [0.0] * 13
    for a in alquileres.listar(False):
        terminado = not a["activo"]
        fila = [a["direccion"] + (" (RESCINDIDO)" if terminado else ""), a["inquilino"], a["propietario"], a["indice"],
                a["periodo_meses"]]
        corte = a.get("terminado_en") if terminado else ""
        celdas = []
        for n in range(1, 13):
            mes = f"{anio}-{n:02d}"
            vence = alquileres.vence_contrato(a)
            if mes < a["inicio"] or (vence and mes > vence) or (corte and mes > corte):
                celdas.append(None)
            else:
                celdas.append(alquileres.monto_conocido(a, mes) or "__")
        ws.append(fila + celdas)
        if terminado:
            for col in range(1, 6):
                ws.cell(row=ws.max_row, column=col).font = Font(color="808080", italic=True)
        recibos = alquileres.periodos_tildados(a["id"])
        for n, valor in enumerate(celdas, start=1):
            c = ws.cell(row=ws.max_row, column=5 + n)
            mes = f"{anio}-{n:02d}"
            if valor is not None:
                if isinstance(valor, (int, float)):
                    totales[n] += valor
                    if mes in recibos:
                        cobrados[n] += valor
                c.number_format = '"$" #,##0.00'
                c.alignment = Alignment(horizontal="right")
                if mes in recibos:
                    c.fill = _VERDE
                if mes == alquileres.vence_contrato(a):
                    c.fill = _ROJO
                    c.font = Font(bold=True, color="FFFFFF")
    for etiqueta, valores, solo_hechos in (("TOTAL DEL MES", totales, False), ("Recibos hechos", cobrados, True)):
        ws.append([etiqueta, "", "", "", ""])
        fila = ws.max_row
        for n in range(1, 13):
            cel = ws.cell(row=fila, column=5 + n, value=valores[n] or None)
            cel.number_format = '"$" #,##0.00'
            cel.alignment = Alignment(horizontal="right")
        for c in ws[fila]:
            c.font = Font(bold=True)
            c.fill = _VERDE if solo_hechos else PatternFill("solid", fgColor="D9D9D9")
    for i, ancho in enumerate([34, 26, 26, 12, 12] + [14] * 12, start=1):
        ws.column_dimensions[get_column_letter(i)].width = ancho
    ws.freeze_panes = "C2"

    ws.cell(row=ws.max_row + 2, column=1, value="__ = monto todavía no definido (depende del próximo aumento). "
            "Rojo = último mes del contrato. Verde = recibo hecho. Gris = contrato rescindido.")

    wa = wb.create_sheet("Aumentos")
    _encabezado(wa, ["Mes del aumento", "Dirección", "Inquilino", "Índice", "Monto anterior", "Monto nuevo", "Estado"])
    for a in alquileres.listar(False):
        aplicados = {x["mes"]: x["monto"] for x in alquileres.ajustes(a["id"])}
        anterior = a["monto_inicial"]
        for mes, monto in sorted(aplicados.items()):
            if mes[:4] == str(anio):
                wa.append([periodo_texto(mes), a["direccion"], a["inquilino"], a["indice"], anterior, monto, "Aplicado"])
            anterior = monto
    for mes in (f"{anio}-{n:02d}" for n in range(1, 13)):
        for f in alquileres.aumentos_del_mes(mes):
            if f["mes_aumento"] == mes:
                a = f["alquiler"]
                wa.append([periodo_texto(mes), a["direccion"], a["inquilino"], a["indice"], f["monto_actual"],
                           f["monto_nuevo"], ("Estimado" if f.get("estimado") else "Pendiente") if f["monto_nuevo"] else "Falta dato del índice"])
                if not f["monto_nuevo"] or f.get("estimado"):
                    wa.cell(row=wa.max_row, column=7).fill = _AMARILLO
    for fila in wa.iter_rows(min_row=2, min_col=5, max_col=6):
        for c in fila:
            c.number_format = '"$" #,##0.00'
    for i, ancho in enumerate([20, 34, 26, 12, 16, 16, 24], start=1):
        wa.column_dimensions[get_column_letter(i)].width = ancho

    wb.save(ruta)
    logger.info("Planilla generada: %s", ruta)
    return ruta
