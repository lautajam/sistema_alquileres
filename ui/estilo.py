# -*- coding: utf-8 -*-
"""
estilo.py
---------
Aspecto visual igual al de SistemaExpensas (misma inmobiliaria): modo oscuro, tarjetas apenas más claras que el
fondo, acentos naranja y azul, barra de título oscura en Windows.
"""

import ctypes
import logging
import os
import sys

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QComboBox, QSpinBox, QWidget

logger = logging.getLogger(__name__)

_DIR_RECURSOS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "recursos_qt").replace("\\", "/")

COLOR_FONDO = "#0f1115"
COLOR_TARJETA = "#1a1d24"
COLOR_TARJETA_ALT = "#20242d"
COLOR_BORDE = "#2b2f3a"
COLOR_TEXTO = "#e6e8eb"
COLOR_TEXTO_SUAVE = "#8b92a0"
COLOR_ACENTO = "#3b82f6"
COLOR_ACENTO_HOVER = "#2563eb"
COLOR_PRIMARIA = "#f97316"
COLOR_PRIMARIA_HOVER = "#ea580c"
COLOR_OK = "#4ade80"
COLOR_ERROR = "#f87171"

ESTILO = f"""
QMainWindow {{ background-color: {COLOR_FONDO}; }}
QWidget {{ background-color: {COLOR_FONDO}; }}

QWidget#franjaColor {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {COLOR_PRIMARIA}, stop:1 {COLOR_ACENTO});
}}

QWidget#barraSuperior {{
    background-color: {COLOR_TARJETA};
    border-bottom: 1px solid {COLOR_BORDE};
}}
QLabel#titulo {{ color: {COLOR_TEXTO}; font-size: 26px; font-weight: 700; background: transparent; }}

QWidget#tarjeta {{
    background-color: {COLOR_TARJETA};
    border: 1px solid {COLOR_BORDE};
    border-radius: 10px;
}}

QLabel {{ color: {COLOR_TEXTO}; font-size: 12px; background: transparent; }}
QLabel#error {{ color: #f87171; font-size: 11px; background: transparent; }}
QLabel#enlace {{ color: {COLOR_ACENTO}; font-size: 11px; text-decoration: underline; background: transparent; }}

QLineEdit {{
    background-color: {COLOR_TARJETA_ALT};
    border: 1px solid {COLOR_BORDE};
    border-radius: 6px;
    padding: 6px 10px;
    color: {COLOR_TEXTO};
    font-size: 12px;
}}
QLineEdit:focus {{ border-color: {COLOR_ACENTO}; }}
QLineEdit:read-only {{ color: {COLOR_TEXTO_SUAVE}; background-color: {COLOR_TARJETA}; }}

QPlainTextEdit {{
    background-color: {COLOR_TARJETA_ALT};
    border: 1px solid {COLOR_BORDE};
    border-radius: 6px;
    padding: 6px 10px;
    color: {COLOR_TEXTO};
    font-size: 12px;
}}
QPlainTextEdit:focus {{ border-color: {COLOR_ACENTO}; }}

QFrame#separador {{ background-color: {COLOR_BORDE}; max-height: 1px; min-height: 1px; border: none; }}

QComboBox {{
    background-color: {COLOR_TARJETA_ALT};
    border: 1px solid {COLOR_BORDE};
    border-radius: 6px;
    padding: 6px 10px;
    min-height: 20px;
    font-size: 12px;
    color: {COLOR_TEXTO};
}}
QComboBox:hover {{ border-color: {COLOR_ACENTO}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url({_DIR_RECURSOS}/flecha_abajo.png); width: 10px; height: 10px; }}
QComboBox:disabled {{ color: {COLOR_TEXTO_SUAVE}; background-color: {COLOR_TARJETA}; }}

QListWidget#listaSimple {{
    background-color: {COLOR_TARJETA_ALT};
    border: 1px solid {COLOR_BORDE};
    border-radius: 6px;
}}

QWidget#sidebar {{
    background-color: {COLOR_TARJETA};
    border-right: 1px solid {COLOR_BORDE};
}}
QLabel#tituloSidebar {{
    color: {COLOR_TEXTO_SUAVE}; font-size: 11px; font-weight: 700; background: transparent;
}}
QListWidget {{
    background-color: transparent;
    border: none;
    font-size: 13px;
    color: {COLOR_TEXTO};
    outline: none;
}}
QListWidget::item {{
    padding: 10px 12px;
    border-radius: 6px;
    margin-bottom: 2px;
}}
QListWidget::item:hover {{ background-color: rgba(59, 130, 246, 0.18); }}
QListWidget::item:selected {{ background-color: {COLOR_ACENTO}; color: white; }}

QMenuBar {{
    background-color: {COLOR_TARJETA};
    border-bottom: 1px solid {COLOR_BORDE};
    padding: 4px 8px;
    color: {COLOR_TEXTO};
}}
QMenuBar::item {{ padding: 6px 10px; border-radius: 6px; color: {COLOR_TEXTO}; background: transparent; }}
QMenuBar::item:selected {{ background-color: rgba(59, 130, 246, 0.18); }}
QMenu {{
    background-color: {COLOR_TARJETA_ALT};
    border: 1px solid {COLOR_BORDE};
    border-radius: 8px;
    padding: 6px;
    color: {COLOR_TEXTO};
}}
QMenu::item {{ padding: 6px 20px; border-radius: 6px; }}
QMenu::item:selected {{ background-color: rgba(59, 130, 246, 0.18); }}

QPushButton {{
    border-radius: 6px;
    padding: 8px 14px;
    font-size: 12px;
    background-color: {COLOR_TARJETA_ALT};
    color: {COLOR_TEXTO};
    border: 1px solid {COLOR_BORDE};
}}
QPushButton:hover {{ background-color: #262b35; border-color: #3a3f4c; }}
QPushButton:pressed {{ background-color: #1c2028; }}

QPushButton#botonAcento {{ background-color: {COLOR_ACENTO}; color: white; border: none; font-weight: 600; }}
QPushButton#botonAcento:hover {{ background-color: {COLOR_ACENTO_HOVER}; }}
QPushButton#botonAcento:pressed {{ background-color: #1d4ed8; }}

QPushButton#botonPrimario {{
    background-color: {COLOR_PRIMARIA}; color: white; border: none;
    font-size: 13px; font-weight: 700; padding: 10px 22px;
}}
QPushButton#botonPrimario:hover {{ background-color: {COLOR_PRIMARIA_HOVER}; }}
QPushButton#botonPrimario:pressed {{ background-color: #c2410c; }}

QCheckBox {{ background: transparent; color: {COLOR_TEXTO}; font-size: 12px; spacing: 8px; }}
QCheckBox::indicator {{
    width: 16px; height: 16px;
    border: 1px solid {COLOR_BORDE};
    border-radius: 4px;
    background-color: {COLOR_TARJETA_ALT};
}}
QCheckBox::indicator:hover {{ border-color: {COLOR_ACENTO}; }}
QCheckBox::indicator:checked {{
    background-color: {COLOR_ACENTO};
    border-color: {COLOR_ACENTO};
    image: url({_DIR_RECURSOS}/check.png);
}}

QRadioButton {{ background: transparent; color: {COLOR_TEXTO}; font-size: 12px; spacing: 8px; }}
QRadioButton::indicator {{
    width: 16px; height: 16px;
    border: 1px solid {COLOR_BORDE};
    border-radius: 8px;
    background-color: {COLOR_TARJETA_ALT};
}}
QRadioButton::indicator:hover {{ border-color: {COLOR_ACENTO}; }}
QRadioButton::indicator:checked {{
    background-color: {COLOR_ACENTO};
    border-color: {COLOR_ACENTO};
}}

QTableWidget {{
    background-color: {COLOR_TARJETA};
    border: 1px solid {COLOR_BORDE};
    gridline-color: transparent;
    font-size: 13px;
    color: {COLOR_TEXTO};
    alternate-background-color: {COLOR_TARJETA_ALT};
}}
QTableWidget::item {{ padding: 4px 8px; border-bottom: 1px solid #23262e; }}
QTableWidget::item:selected {{ background-color: {COLOR_ACENTO}; color: white; }}
QHeaderView::section {{
    background-color: {COLOR_TARJETA};
    color: {COLOR_TEXTO_SUAVE};
    font-size: 12px;
    font-weight: 700;
    padding: 10px 8px;
    text-align: left;
    border: none;
    border-bottom: 1px solid {COLOR_BORDE};
}}

QMessageBox, QDialog {{ background-color: {COLOR_TARJETA}; }}

QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #3a3f4c; border-radius: 4px; min-height: 24px; }}
QScrollBar::handle:vertical:hover {{ background: #4a505f; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #3a3f4c; border-radius: 4px; min-width: 24px; }}
QScrollBar::handle:horizontal:hover {{ background: #4a505f; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

QTabWidget::pane {{ border: 1px solid {COLOR_BORDE}; border-radius: 8px; background-color: {COLOR_FONDO}; top: -1px; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{
    background-color: transparent; color: {COLOR_TEXTO_SUAVE}; font-size: 13px; font-weight: 600;
    padding: 10px 20px; margin-right: 4px; border: none; border-bottom: 3px solid transparent;
}}
QTabBar::tab:hover {{ color: {COLOR_TEXTO}; }}
QTabBar::tab:selected {{ color: {COLOR_TEXTO}; border-bottom: 3px solid {COLOR_PRIMARIA}; }}

QDateEdit, QSpinBox {{
    background-color: {COLOR_TARJETA_ALT}; border: 1px solid {COLOR_BORDE}; border-radius: 6px;
    padding: 6px 10px; color: {COLOR_TEXTO}; font-size: 12px;
}}
QDateEdit:focus, QSpinBox:focus {{ border-color: {COLOR_ACENTO}; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QDateEdit::drop-down {{ border: none; width: 24px; }}
QDateEdit::down-arrow {{ image: url({_DIR_RECURSOS}/flecha_abajo.png); width: 10px; height: 10px; }}
QProgressBar {{
    background-color: {COLOR_TARJETA_ALT}; border: 1px solid {COLOR_BORDE}; border-radius: 6px;
    text-align: center; color: {COLOR_TEXTO};
}}
QProgressBar::chunk {{ background-color: {COLOR_ACENTO}; border-radius: 5px; }}
QStatusBar {{ background-color: {COLOR_TARJETA}; border-top: 1px solid {COLOR_BORDE}; color: {COLOR_TEXTO}; }}
QToolTip {{ background-color: {COLOR_TARJETA_ALT}; color: {COLOR_TEXTO}; border: 1px solid {COLOR_BORDE}; padding: 4px; }}
QPushButton:disabled {{ color: {COLOR_TEXTO_SUAVE}; }}
QPushButton:checked {{ background-color: {COLOR_ACENTO}; color: white; border: none; }}

QPushButton#botonPeligro {{ background-color: #7f1d1d; color: #fecaca; border: 1px solid #991b1b; }}
QPushButton#botonPeligro:hover {{ background-color: #991b1b; color: white; }}
QPushButton#botonPeligro:pressed {{ background-color: #6b1717; }}

QTableWidget::indicator {{
    width: 16px; height: 16px; border: 1px solid #6b7280; border-radius: 4px; background-color: {COLOR_TARJETA_ALT};
}}
QTableWidget::indicator:checked {{
    background-color: {COLOR_ACENTO}; border-color: {COLOR_ACENTO}; image: url({_DIR_RECURSOS}/check.png);
}}
QHeaderView::down-arrow {{ image: url({_DIR_RECURSOS}/flecha_abajo.png); width: 10px; height: 10px; }}
QHeaderView::up-arrow {{ image: url({_DIR_RECURSOS}/flecha_arriba.png); width: 10px; height: 10px; }}
"""


def _oscurecer_barra_titulo(widget):
    """Barra de título nativa oscura (Windows); si falla no pasa nada."""
    if sys.platform != "win32":
        return
    try:
        hwnd = int(widget.winId())
        valor = ctypes.c_int(1)
        for atributo in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, atributo, ctypes.byref(valor), ctypes.sizeof(valor)) == 0:
                break
    except Exception:
        logger.debug("No se pudo oscurecer la barra de título", exc_info=True)


class _OscurecedorBarraTitulo(QObject):
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Show and isinstance(obj, QWidget):
            if obj.isWindow():
                _oscurecer_barra_titulo(obj)
            elif isinstance(obj, QComboBox):
                estilizar_combo(obj)
            elif isinstance(obj, QSpinBox):
                obj.lineEdit().setTextMargins(8, 0, 0, 0)       # el QSS no le da aire al texto sin flechitas
        return False


_filtro = None


def aplicar(app=None):
    """Aplica el tema a toda la aplicación (ventana principal y diálogos)."""
    global _filtro
    app = app or QApplication.instance()
    app.setStyle("Fusion")
    paleta = app.palette()
    paleta.setColor(QPalette.Highlight, QColor(COLOR_ACENTO))
    paleta.setColor(QPalette.HighlightedText, QColor("white"))
    app.setPalette(paleta)
    app.setStyleSheet(ESTILO)
    if _filtro is None:
        _filtro = _OscurecedorBarraTitulo(app)
        app.installEventFilter(_filtro)


def estilizar_combo(combo):
    """Desplegable oscuro con hover azul (Fusion ignora el QSS global en el popup)."""
    vista = combo.view()
    vista.setMouseTracking(True)
    vista.setStyleSheet(f"""
        QListView {{ background-color: {COLOR_TARJETA_ALT}; color: {COLOR_TEXTO}; border: 1px solid {COLOR_BORDE};
                    outline: none; padding: 4px; }}
        QListView::item {{ background-color: {COLOR_TARJETA_ALT}; color: {COLOR_TEXTO}; padding: 8px 10px;
                          border-radius: 4px; min-height: 20px; }}
        QListView::item:hover {{ background-color: {COLOR_ACENTO}; color: white; }}
        QListView::item:selected {{ background-color: {COLOR_ACENTO_HOVER}; color: white; }}
    """)
