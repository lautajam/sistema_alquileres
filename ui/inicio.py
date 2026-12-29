# -*- coding: utf-8 -*-
"""
ui_inicio.py
------------
Pestaña Inicio (resumen del mes) y el aviso de contratos por vencer.
"""

from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget)

from dominio import alquileres as A
from dominio import indices
from ui.comun import botones, celda, tabla
from nucleo.utils import fmt_decimal, fmt_pesos, mes_actual, periodo_texto, plural

_ESTILO_TARJETA = ("#tarjeta { background-color: #20242d; border: 1px solid #2b2f3a; border-radius: 10px; }"
                   "#tarjeta QLabel { background: transparent; }")


def texto_vencimiento(dias):
    """'vence en 12 días', 'vence este mes', 'venció hace 20 días' según los días que faltan."""
    if dias < 0:
        return f"venció hace {plural(-dias, 'día')}"
    if dias == 0:
        return "vence hoy"
    return f"vence en {plural(dias, 'día')}"


class _Tarjeta(QFrame):
    def __init__(self, titulo):
        super().__init__()
        self.setObjectName("tarjeta")
        self.setStyleSheet(_ESTILO_TARJETA)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        self.titulo = QLabel(titulo)
        self.titulo.setStyleSheet("color: #8b92a0; font-weight: bold;")
        self.valor = QLabel("-")
        self.valor.setStyleSheet("font-size: 24pt; font-weight: bold;")
        self.detalle = QLabel()
        self.detalle.setWordWrap(True)
        self.detalle.setStyleSheet("color: #8b92a0;")
        lay.addWidget(self.titulo)
        lay.addWidget(self.valor)
        lay.addWidget(self.detalle)
        lay.addStretch(1)
        self.pie = QHBoxLayout()
        lay.addLayout(self.pie)

    def boton(self, texto, fn):
        b = QPushButton(texto)
        b.clicked.connect(fn)
        self.pie.addWidget(b)
        self.pie.addStretch(1)


class PestanaInicio(QWidget):
    """Resumen: aumentos pendientes, recibos del mes, contratos por vencer."""

    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        self.mes = QLabel()
        self.mes.setStyleSheet("font-size: 14pt; font-weight: bold;")
        lay.addWidget(self.mes)
        fila = QHBoxLayout()
        self.c_aum, self.c_rec, self.c_ven, self.c_ind = (_Tarjeta("Aumentos pendientes"), _Tarjeta("Recibos del mes"),
                                                          _Tarjeta("Contratos por vencer (90 días)"),
                                                          _Tarjeta("Índices de este mes"))
        self.c_aum.boton("Ver aumentos", lambda: app.ir_a(app.t_aum))
        self.c_rec.boton("Generar recibos del mes...", app.recibos_del_mes)
        self.c_ven.boton("Ver alquileres", lambda: app.ir_a(app.t_alq))
        self.c_ind.boton("Ver índices", lambda: app.ir_a(app.t_ind))
        self.barra = QProgressBar()
        self.barra.setTextVisible(False)
        self.barra.setFixedHeight(8)
        self.c_rec.layout().insertWidget(3, self.barra)
        for c in (self.c_aum, self.c_rec, self.c_ven, self.c_ind):
            fila.addWidget(c, 1)
        lay.addLayout(fila)
        listas = QHBoxLayout()
        izq, der = QVBoxLayout(), QVBoxLayout()
        self.l_pend = QLabel()
        self.l_pend.setStyleSheet("font-weight: bold;")
        self.t_pend = tabla(["Dirección", "Inquilino", "Importe"], estirar=(0, 1),
                            vacio="No quedan recibos por hacer este mes.")
        izq.addWidget(self.l_pend)
        izq.addWidget(self.t_pend)
        self.l_ven = QLabel("Contratos por vencer")
        self.l_ven.setStyleSheet("font-weight: bold;")
        self.t_ven = tabla(["Dirección", "Inquilino", "Vence", "Cuándo"], estirar=(0, 1),
                           vacio="Ningún contrato vence en los próximos 90 días.")
        der.addWidget(self.l_ven)
        der.addWidget(self.t_ven)
        listas.addLayout(izq, 1)
        listas.addLayout(der, 1)
        lay.addLayout(listas, 1)

    def refrescar(self):
        mes = mes_actual()
        self.mes.setText(periodo_texto(mes).title())
        aum = A.aumentos_del_mes(mes)
        self.c_aum.valor.setText(str(len(aum)))
        self.c_aum.detalle.setText(f"{plural(len(aum), 'alquiler')} para aumentar este mes o atrasado." if aum
                                   else "No hay aumentos pendientes.")
        estado = A.estado_del_mes(mes)
        hechos = [e for e in estado if e["hecho"]]
        self.c_rec.titulo.setText(f"Recibos de {periodo_texto(mes).title()}")
        self.c_rec.valor.setText(f"{len(hechos)} de {len(estado)}")
        self.c_rec.detalle.setText("hechos" if estado else "No hay contratos vigentes este mes.")
        self.barra.setMaximum(max(len(estado), 1))
        self.barra.setValue(len(hechos))
        venc = A.contratos_por_vencer(90)
        en_60 = [v for v in venc if v["dias"] <= 60]
        self.c_ven.valor.setText(str(len(venc)))
        self.c_ven.detalle.setText(f"{len(en_60)} en los próximos 60 días (incluye los ya vencidos)." if venc
                                   else "Ninguno vence pronto.")
        ind = indices.estado_del_mes(mes)
        listos = [i for i in ind if i["estado"] == "publicado"]
        self.c_ind.valor.setText(f"{len(listos)} de {len(ind)}")
        lineas = []
        for i in ind:
            mes_txt = f"{i['indice']} {periodo_texto(i['mes']).title()}"
            var = f"{fmt_decimal(i['variacion'], 2)} %" if i["variacion"] is not None else ""
            if i["estado"] == "publicado":
                lineas.append(f"{mes_txt}: <span style='color:#7bd88f'>ya está</span>{f' ({var})' if var else ''}")
            elif i["estado"] == "estimado":
                lineas.append(f"<b style='color:#ffb454'>{mes_txt}: ES UN SUPUESTO</b><br>"
                              f"&nbsp;&nbsp;no se publicó: se supone {var} (como el último mes)")
            else:
                lineas.append(f"<b style='color:#ff7b72'>{mes_txt}: falta</b>")
        for m, _valor, var in indices.estimados_ipc():       # el IPC del mes en curso todavía no puede estar publicado
            if m == mes and not any(i["indice"] == "IPC" and i["mes"] == m for i in ind):
                lineas.append(f"<b style='color:#ffb454'>IPC {periodo_texto(m).title()} (este mes): ES UN SUPUESTO</b><br>"
                              f"&nbsp;&nbsp;no se publicó: se supone {fmt_decimal(var, 2)} % (como el último mes)")
        self.c_ind.detalle.setText("publicados<br>" + "<br>".join(lineas))
        pendientes = [e for e in estado if not e["hecho"]]
        self.l_pend.setText(f"Recibos que faltan hacer ({len(pendientes)})")
        self.t_pend.setRowCount(len(pendientes))
        for i, e in enumerate(pendientes):
            a = e["alquiler"]
            self.t_pend.setItem(i, 0, celda(a["direccion"]))
            self.t_pend.setItem(i, 1, celda(a["inquilino"]))
            self.t_pend.setItem(i, 2, celda("$ " + fmt_pesos(e["monto"]) if e["monto"] is not None else "falta definir",
                                            True, None if e["monto"] is not None else "#ffeb9c"))
        self.t_pend._vacio.actualizar()
        self.t_ven.setRowCount(len(venc))
        for i, v in enumerate(venc):
            a = v["alquiler"]
            color = "#f8cbad" if v["dias"] < 0 else "#ffe0b3" if v["dias"] <= 60 else None
            for j, txt in enumerate((a["direccion"], a["inquilino"], periodo_texto(v["vence"]).title(),
                                     texto_vencimiento(v["dias"]))):
                self.t_ven.setItem(i, j, celda(txt, color=color))
        self.t_ven._vacio.actualizar()


class DialogoAvisoVencimientos(QDialog):
    """Aviso al abrir: contratos que vencen en los próximos 90 días o ya vencieron y siguen habilitados."""

    def __init__(self, parent, filas):
        super().__init__(parent)
        self.ir_a_alquileres = False
        self.setWindowTitle("Contratos por vencer")
        self.setMinimumWidth(760)
        lay = QVBoxLayout(self)
        n = len(filas)
        titulo = QLabel(f"{n} CONTRATO{'S' if n != 1 else ''} POR VENCER")
        titulo.setStyleSheet("font-size: 16pt; font-weight: bold;")
        lay.addWidget(titulo)
        lay.addWidget(QLabel("Vencen en los próximos 90 días (en naranja, los de los próximos 60) o ya vencieron "
                             "(en rojo): renovalos o terminalos."))
        t = tabla(["Dirección", "Inquilino", "Vence", "Cuándo"], estirar=(0, 1))
        t.setRowCount(n)
        for i, v in enumerate(filas):
            a = v["alquiler"]
            color = "#f8cbad" if v["dias"] < 0 else "#ffe0b3" if v["dias"] <= 60 else None
            for j, txt in enumerate((a["direccion"], a["inquilino"], periodo_texto(v["vence"]).title(),
                                     texto_vencimiento(v["dias"]))):
                t.setItem(i, j, celda(txt, color=color))
        t.setSelectionMode(t.SelectionMode.NoSelection)
        t.setMinimumHeight(min(360, 60 + 32 * n))
        lay.addWidget(t)
        fila = QHBoxLayout()
        fila.addStretch(1)
        botones(fila, (("Ir a Alquileres", self._ir), ("Cerrar", self.reject)), primario=("Ir a Alquileres",))
        lay.addLayout(fila)

    def _ir(self):
        self.ir_a_alquileres = True
        self.accept()
