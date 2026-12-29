# -*- coding: utf-8 -*-
"""
pdf_generator.py
----------------
Genera los PDF de los recibos a partir de la plantilla editable ubicada en:

    plantilla/recibo.html   (plantilla única del recibo de alquiler)
    plantilla/estilo.css
    plantilla/fonts/        (tipografía Open Sans)

El motor de renderizado es xhtml2pdf (paquete "xhtml2pdf", módulo "pisa"),
elegido por ser 100% Python puro: no requiere instalar wkhtmltopdf ni
librerías del sistema operativo, y se empaqueta sin inconvenientes con
PyInstaller.

El diseño del recibo puede modificarse editando esos archivos directamente,
sin necesidad de tocar este módulo ni recompilar el ejecutable. Cada
"{{CLAVE}}" del HTML se reemplaza por el valor correspondiente del
diccionario "datos" (ver recibo.py, que lo genera).
"""

import html as html_lib
import logging
import os

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from xhtml2pdf import default, pisa

from nucleo import config

logger = logging.getLogger(__name__)


def _link_callback(uri, rel):
    """
    Resuelve rutas relativas (como href="estilo.css") a rutas absolutas
    en disco, para que xhtml2pdf pueda encontrar el archivo sin importar
    desde qué carpeta se ejecute el programa.
    """
    if uri.startswith("file://"):
        candidato = uri[len("file://"):]
        if len(candidato) > 2 and candidato[0] == "/" and candidato[2] == ":":   # file:///C:/...
            candidato = candidato[1:]
    elif os.path.isabs(uri):
        candidato = uri
    else:
        candidato = os.path.join(config.PLANTILLA_DIR, uri)

    if os.path.isfile(candidato):
        return candidato
    return uri


# Marcadores que ya traen HTML (el resto de los datos se escapa antes de insertarse)
CLAVES_HTML = {"LOGO", "SERVICIOS", "TEXTO_RECIBO", "PIE"}

_FUENTES_REGISTRADAS = False


def _registrar_fuentes():
    """
    Registra la tipografía Open Sans (plantilla/fonts) en ReportLab, que es quien dibuja
    el PDF. Se realiza de esta forma, en lugar de mediante @font-face, porque xhtml2pdf no
    carga correctamente fuentes definidas por CSS en Windows. Si los archivos de fuente no
    están presentes, el recibo se genera igual con la tipografía predeterminada.
    """
    global _FUENTES_REGISTRADAS
    if _FUENTES_REGISTRADAS:
        return
    carpeta = os.path.join(config.PLANTILLA_DIR, "fonts")
    normal, negrita = (os.path.join(carpeta, f) for f in ("OpenSans-Regular.ttf", "OpenSans-Bold.ttf"))
    if os.path.isfile(normal) and os.path.isfile(negrita):
        # xhtml2pdf busca las fuentes por su nombre en minúsculas
        pdfmetrics.registerFont(TTFont("opensans", normal))
        pdfmetrics.registerFont(TTFont("opensansbold", negrita))
        pdfmetrics.registerFontFamily("opensans", normal="opensans", bold="opensansbold",
                                      italic="opensans", boldItalic="opensansbold")
        # ...y solo reconoce las que figuran en su tabla de fuentes por defecto
        default.DEFAULT_FONT.update({"opensans": "opensans", "opensansbold": "opensansbold"})
    _FUENTES_REGISTRADAS = True


def _cargar_plantilla_html():
    ruta = config.RECIBO_HTML
    if not os.path.exists(ruta):
        raise FileNotFoundError(
            f"No se encontró la plantilla del recibo en:\n{ruta}\n\n"
            "Verificá que la carpeta 'plantilla' esté al lado del ejecutable."
        )
    with open(ruta, "r", encoding="utf-8") as f:
        return f.read()


def imagen_html(ruta, ancho_max_pt, alto_max_pt):
    """
    Etiqueta <img> con la imagen ajustada (sin deformarla) a la caja indicada, en puntos.
    Devuelve "" si la imagen no existe o no se puede leer: el lugar queda en blanco.
    """
    if not ruta or not os.path.isfile(ruta):
        return ""
    try:
        from PIL import Image
        with Image.open(ruta) as img:
            ancho, alto = img.size
    except Exception:
        return ""
    escala = min(ancho_max_pt / ancho, alto_max_pt / alto)
    return f'<img src="{ruta.replace(chr(92), "/")}" width="{ancho * escala:.0f}pt" height="{alto * escala:.0f}pt" />'


def estampar_anulado(ruta):
    """Pone el sello «ANULADO» (en diagonal, en rojo) sobre todas las páginas del PDF, en el mismo archivo."""
    import io
    from pypdf import PdfReader, PdfWriter
    from reportlab.pdfgen import canvas
    lector, escritor = PdfReader(ruta), PdfWriter()
    for pagina in lector.pages:
        ancho, alto = float(pagina.mediabox.width), float(pagina.mediabox.height)
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=(ancho, alto))
        c.saveState()
        c.translate(ancho / 2, alto / 2)
        c.rotate(35)
        c.setFillColorRGB(0.8, 0.05, 0.05)
        c.setFillAlpha(0.35)
        c.setFont("Helvetica-Bold", 130)
        c.drawCentredString(0, -40, "ANULADO")
        c.restoreState()
        c.save()
        buf.seek(0)
        pagina.merge_page(PdfReader(buf).pages[0])
        escritor.add_page(pagina)
    tmp = ruta + ".tmp"
    with open(tmp, "wb") as f:
        escritor.write(f)
    os.replace(tmp, ruta)


def generar_pdf_recibo(datos, ruta_salida):
    """
    Genera un PDF a partir de plantilla/recibo.html, reemplazando cada "{{CLAVE}}" por el
    valor correspondiente en el diccionario "datos" (ver recibo.armar_datos). Además de esos
    datos, la plantilla dispone de {{LOGO}}: la imagen cargada en
    Configuración de la inmobiliaria (vacías si no hay imagen).

    ruta_salida: ruta completa (incluyendo nombre de archivo .pdf) donde
    se va a guardar el PDF generado.
    """
    _registrar_fuentes()
    html = _cargar_plantilla_html()

    datos = dict(datos)
    # El logo solo va si el recibo lleva los datos de la inmobiliaria. La firma es siempre a mano.
    con_logo = datos.pop("CON_LOGO", True)
    datos["LOGO"] = imagen_html(config.LOGO_PNG, 185, 60) if con_logo else ""

    for clave, valor in datos.items():
        texto = "" if valor is None else str(valor)
        if clave not in CLAVES_HTML:          # los datos de texto se escapan (ej. "Pérez & Hijos")
            texto = html_lib.escape(texto, quote=False)
        html = html.replace("{{" + clave + "}}", texto)

    os.makedirs(os.path.dirname(ruta_salida), exist_ok=True)

    with open(ruta_salida, "wb") as archivo_pdf:
        resultado = pisa.CreatePDF(
            src=html,
            dest=archivo_pdf,
            link_callback=_link_callback,
            encoding="utf-8",
        )

    if resultado.err:
        logger.error("xhtml2pdf reportó errores generando %s", ruta_salida)
        raise RuntimeError(f"xhtml2pdf reportó errores generando: {ruta_salida}")

    logger.info("PDF de recibo generado: %s", ruta_salida)
    return ruta_salida
