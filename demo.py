# -*- coding: utf-8 -*-
"""
demo.py
-------
Modo demostración: abre el programa con datos de prueba INVENTADOS, en la carpeta demo_datos/ (aparte de los datos
reales, que no se tocan). Sirve para mostrar el programa sin exponer datos de nadie.

    python demo.py                  abre la demo (la primera vez genera los datos)
    python demo.py --regenerar      borra la demo y la genera de nuevo, con las fechas de hoy

Todo es ficticio: personas, direcciones, mails (@example.com), valores de los índices y el logo. La contraseña maestra
de la demo es «demo».
"""

import os
import re
import shutil
import sys
from datetime import date

RAIZ = os.path.dirname(os.path.abspath(__file__))
DEMO_DIR = os.path.join(RAIZ, "demo_datos")
CONTRASENA_DEMO = "demo"

# (dirección, inquilino, propietario, índice, cada, monto inicial, meses desde el arranque hasta hoy, duración)
_CONTRATOS = [
    ("Av. Rivadavia 4520 3°B", "Gómez, María Laura", "Pérez, Juan", "ICL", 6, 650000, 6, 24),
    ("Thames 1120 PB", "López, Carlos", "Fernández, Ana", "IPC", 4, 520000, 8, 36),
    ("Cabildo 2233 7°A", "Rodríguez Hnos SRL", "Martínez, Pedro", "ICL", 12, 1200000, 12, 36),
    ("Gurruchaga 845 2°", "Sosa, Valentina", "Díaz, Roberto", "CER", 3, 540000, 2, 24),
    ("Corrientes 3456 10°C", "Benítez, Lucas", "Romero, Laura", "ICL", 4, 480000, 14, 15),
    ("Scalabrini Ortiz 1500 local 2", "Kiosco El Sol", "Torres, Miguel", "IPC", 3, 900000, 24, 24),
    ("Lavalle 2100 4°D", "Acosta, Julieta", "Ibarra, Néstor", "ICL", 4, 610000, 1, 24),
    ("Honduras 5300 PB", "Vega, Tomás", "Quiroga, Elena", "ICL", 6, 450000, 30, 24),
    ("Santa Fe 3100 8°F", "Molina, Rosa", "Giménez, Hugo", "IPC", 6, 700000, 30, 24),
    ("Juncal 1800 2°A", "Ramos, Federico", "Suárez, Marta", "ICL", 3, 580000, 5, 24),
    ("Billinghurst 900 1°C", "Navarro, Camila", "Castro, Oscar", "CER", 6, 495000, 9, 24),
    ("Av. Libertador 6400 12°A", "Peralta, Sergio", "Herrera, Lidia", "IPC", 12, 1500000, 12, 36),
]


def _logo_falso(destino):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGBA", (620, 200), (24, 40, 110, 255))
    d = ImageDraw.Draw(img)
    d.rectangle((8, 8, 611, 191), outline=(255, 150, 40, 255), width=6)
    try:
        fuente = ImageFont.truetype("arialbd.ttf", 58)
        chica = ImageFont.truetype("arial.ttf", 30)
    except OSError:
        fuente = chica = ImageFont.load_default()
    d.text((310, 85), "INMOBILIARIA DEMO", fill="white", font=fuente, anchor="mm")
    d.text((310, 145), "Administración de propiedades", fill=(255, 190, 120, 255), font=chica, anchor="mm")
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    img.save(destino)


def _indices(hoy):
    """Series inventadas de ICL, CER e IPC (nivel) de los últimos 40 meses. El IPC llega hasta hace 2 meses."""
    from nucleo import db
    from nucleo.utils import sumar_meses
    filas = []
    for indice, crec, hasta in (("ICL", 0.0215, 0), ("CER", 0.0230, 0), ("IPC", 0.0245, -2)):
        nivel = 100.0
        for n in range(-40, hasta + 1):
            nivel *= 1 + crec + 0.004 * (((n * 7) % 5) - 2) / 2          # variación mensual "natural", siempre distinta
            filas.append((indice, sumar_meses(hoy, n), round(nivel, 4), "auto"))
    db.ejecutar_muchos("INSERT OR REPLACE INTO indices (indice, mes, valor, origen) VALUES (?,?,?,?)", filas)


def _aplicar_calculado(alquiler_id, mes):
    """Registra el aumento con el monto que da el índice (como lo haría la persona desde la pestaña Aumentos)."""
    from dominio import alquileres as A
    from dominio import indices
    a = A.obtener(alquiler_id)
    base_mes, base_monto = A.base_vigente(a)
    f, _detalle, _est = indices.factor_con_estimacion(a["indice"], base_mes, mes)
    A.aplicar_aumento(alquiler_id, mes, round(base_monto * f, -3))


def _emitir(a, periodo, fecha_iso, anular=False):
    """Genera y registra el recibo (PDF) de un alquiler en un mes, igual que la pantalla de recibos."""
    from dominio import alquileres as A
    from nucleo import config
    from dominio import pdf_generator
    from dominio import recibo
    from nucleo.utils import periodo_texto
    inmo = A.get_inmobiliaria()
    importe = A.monto_en(a, periodo)
    numero = A.siguiente_numero()
    seguro = re.sub(r"[^A-Za-z0-9]+", "_", a["direccion"]).strip("_")[:40]
    ruta = os.path.join(config.RECIBOS_DIR, periodo, f"Recibo_{numero:06d}_{seguro}.pdf")
    datos = recibo.armar_datos(numero=numero, fecha=date.fromisoformat(fecha_iso), inmobiliaria=inmo, alquiler=a,
                               periodo_texto=periodo_texto(periodo), importe=importe, recibi_de=a["inquilino"],
                               texto=A.texto_del_mes(a, periodo, inmo),
                               variables=A.variables_texto(a, periodo, inmo, importe))
    pdf_generator.generar_pdf_recibo(datos, ruta)
    A.registrar_recibo(numero, a["id"], fecha_iso, periodo, a["inquilino"], a["direccion"], importe, ruta)
    if anular:
        A.anular_recibo(numero)
        pdf_generator.estampar_anulado(ruta)
    return numero


def generar():
    """Crea los datos de demostración en config.BASE_DIR (que tiene que ser demo_datos/)."""
    from dominio import alquileres as A
    from nucleo import config
    from dominio import correo
    from nucleo import db
    from dominio import maestro
    from nucleo.utils import mes_actual, sumar_meses
    for carpeta in (config.DATOS_DIR, config.CONFIG_DIR, config.RECIBOS_DIR, config.BACKUPS_DIR):
        os.makedirs(carpeta, exist_ok=True)
    db.iniciar()
    hoy = mes_actual()

    A.save_inmobiliaria({
        "nombre": "Inmobiliaria Demo", "subtitulo": "Administración de propiedades", "localidad": "Buenos Aires",
        "direccion": "Av. Corrientes 1234 P.5", "telefono": "11 4000-0000", "email": "contacto@inmobiliariademo.example",
        "texto_generico": "Este recibo debe ser acompañado del comprobante de pago o transferencia.",
        "texto_aumento": "A partir de este mes el alquiler de {direccion} se actualiza por {indice}: pasa de "
                         "${monto_anterior} a ${importe} ({porcentaje}). Próximo aumento: {proximo_aumento}.",
        "texto_primer_aumento": "Llegamos al {n_aumento} aumento del contrato. Importe: ${importe}.",
        "texto_ultimo_mes": "Este es el último mes del contrato (vence en {vence}). Consultá por la renovación a "
                            "{inmobiliaria}, {telefono}."})
    _logo_falso(config.LOGO_PNG)
    maestro.crear(CONTRASENA_DEMO, "¿Cómo se llama esta versión del programa?", "demo")
    _indices(hoy)
    A.set_preferencia("indices_mes", hoy)                            # no baja los índices reales al abrir la demo
    A.set_preferencia("indices_intento", date.today().isoformat())

    ids = {}
    for direccion, inquilino, propietario, indice, cada, monto, atras, duracion in _CONTRATOS:
        ids[direccion] = A.crear(direccion=direccion, inquilino=inquilino, propietario=propietario,
                                 inicio=sumar_meses(hoy, -atras), monto_inicial=monto, periodo_meses=cada, indice=indice,
                                 duracion_meses=duracion)
        nombre = re.sub(r"[^a-z]+", "", inquilino.split(",")[0].lower())
        if not inquilino.startswith("Kiosco"):
            correo.set_emails(ids[direccion], {"inquilino1": f"{nombre}@example.com", "inquilino2": "",
                                               "propietario1": f"propietario.{nombre}@example.com", "propietario2": ""})
    # aumentos que ya se aplicaron
    _aplicar_calculado(ids["Thames 1120 PB"], sumar_meses(hoy, -4))
    for atras in (-10, -6, -2):
        _aplicar_calculado(ids["Corrientes 3456 10°C"], sumar_meses(hoy, atras))
    for atras in (-21, -18, -15, -12, -9, -6, -3):
        _aplicar_calculado(ids["Scalabrini Ortiz 1500 local 2"], sumar_meses(hoy, atras))
    _aplicar_calculado(ids["Juncal 1800 2°A"], sumar_meses(hoy, -2))
    for mes in (sumar_meses(hoy, -24), sumar_meses(hoy, -18), sumar_meses(hoy, -12)):
        _aplicar_calculado(ids["Honduras 5300 PB"], mes)
    for mes in (sumar_meses(hoy, -24), sumar_meses(hoy, -18), sumar_meses(hoy, -12)):
        _aplicar_calculado(ids["Santa Fe 3100 8°F"], mes)
    # un alquiler terminado y otro renovado (queda el contrato anterior en su historial)
    db.ejecutar("UPDATE alquileres SET activo=0, terminado_en=? WHERE id=?", (sumar_meses(hoy, -6), ids["Honduras 5300 PB"]))
    A.renovar(ids["Santa Fe 3100 8°F"], sumar_meses(hoy, -6), 24, monto_inicial=950000, periodo_meses=12)

    # recibos: los últimos meses de casi todos y algunos de este mes (el resto, para mostrar «faltan hacer»)
    vigentes = [A.obtener(i) for d, i in ids.items() if d != "Honduras 5300 PB"]
    emitidos = []
    for atras in (-2, -1):
        periodo = sumar_meses(hoy, atras)
        for a in vigentes:
            if a["inicio"] <= periodo and (not A.vence_contrato(a) or periodo <= A.vence_contrato(a)) \
                    and A.monto_conocido(a, periodo) is not None:
                emitidos.append((a, periodo, _emitir(a, periodo, f"{periodo}-{3 + len(emitidos) % 5:02d}")))
    this_month = [a for a in vigentes if a["inicio"] <= hoy and A.monto_conocido(a, hoy) is not None
                  and (not A.vence_contrato(a) or hoy <= A.vence_contrato(a))]
    for a in this_month[:4]:
        emitidos.append((a, hoy, _emitir(a, hoy, date.today().isoformat())))
    # estado de los mails: casi todos enviados, uno con falla, uno a medias
    for n, (a, periodo, numero) in enumerate(emitidos):
        r = A.obtener_recibo(numero)
        destinos = correo.direcciones_de(a["id"])
        if n % 7 == 3 and destinos:
            correo.registrar_envio(r, destinos[0], False, "No se pudo conectar con el servidor de mail.")
        elif n % 5 == 4 and len(destinos) > 1:
            correo.registrar_envio(r, destinos[0], True)
        elif periodo != hoy:
            for d in destinos:
                correo.registrar_envio(r, d, True)
    # un recibo anulado, uno manual y uno en blanco
    primero = next(a for a in vigentes if a["inicio"] <= sumar_meses(hoy, -1))
    _emitir(primero, sumar_meses(hoy, -1), f"{sumar_meses(hoy, -1)}-20", anular=True)
    A.registrar_recibo(A.siguiente_numero(), None, date.today().isoformat(), "", "Díaz, Mariano", "Mitre 450 (local)",
                       85000, "", periodo_texto=f"Señas de {sumar_meses(hoy, 1)}", tipo="manual")
    A.registrar_recibo(A.siguiente_numero(), None, date.today().isoformat(), "", "", "(recibo en blanco)", 0, "", tipo="blanco")


def main():
    regenerar = "--regenerar" in sys.argv
    if regenerar and os.path.isdir(DEMO_DIR):
        shutil.rmtree(DEMO_DIR)
    os.environ["SISTEMA_ALQUILERES_DIR"] = DEMO_DIR        # antes de importar config: así no toca los datos reales
    sys.path.insert(0, RAIZ)
    from dominio import pdf_generator  # noqa: F401  (antes que PySide6)
    from nucleo import config
    config.APP_TITULO += " — DEMO (datos inventados)"
    if not os.path.isfile(config.RUTA_DB):
        print("Generando los datos de demostración (unos segundos)...")
        generar()
    import main as principal
    principal.main()


if __name__ == "__main__":
    main()
