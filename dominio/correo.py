# -*- coding: utf-8 -*-
"""
correo.py
---------
Envío de recibos por mail: direcciones de cada alquiler (inquilino y propietario, hasta 2 cada uno),
configuración SMTP, texto del mail, copia (CC) y registro de los envíos.

Tablas (ver db.py):
    emails_alquiler   una fila por alquiler con sus 4 direcciones
    smtp              un único registro: servidor, puerto, usuario, contraseña (cifrada, ver secreto.py), seguridad
    mail_plantilla    asunto y cuerpo del mail, con variables entre llaves
    mail_copia        mail de copia (CC) en cada envío, activable
    mails_enviados    un renglón por cada envío (destinatario, fecha, resultado)

El mail sale "de" la propia cuenta SMTP configurada (la mayoría de los servidores, Gmail incluido, exige que el
remitente sea esa cuenta), con el nombre de la inmobiliaria como remitente, y las respuestas van al mail de la
inmobiliaria si lo tiene cargado.
"""

import logging
import os
import re
import smtplib
import socket
import ssl
import string
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr

from dominio import alquileres
from nucleo import db
from nucleo import secreto

logger = logging.getLogger(__name__)

CAMPOS_EMAIL = ("inquilino1", "inquilino2", "propietario1", "propietario2")
SMTP_CAMPOS = ("servidor", "puerto", "usuario", "password", "tls")
SEGURIDADES = ("STARTTLS", "SSL", "Ninguna")
# proveedor -> (servidor, puerto, seguridad)
PROVEEDORES = {"Gmail": ("smtp.gmail.com", "587", "STARTTLS"),
               "Outlook / Hotmail": ("smtp-mail.outlook.com", "587", "STARTTLS"),
               "Yahoo": ("smtp.mail.yahoo.com", "587", "STARTTLS")}

# Variables que se pueden usar en el asunto y el cuerpo del mail.
VARIABLES = alquileres.VARIABLES_TEXTO + ("numero",)
ASUNTO_DEFECTO = "Recibo de alquiler {direccion} - {periodo}"
CUERPO_DEFECTO = (
    "Enviamos el recibo del alquiler de {direccion} correspondiente a {periodo}, por un importe de ${importe}.\n\n"
    "Ante cualquier consulta, quedamos a disposición."
)

_RE_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def es_email_valido(texto):
    return bool(_RE_EMAIL.match((texto or "").strip()))


# ---------------------------------------------------------------------------
# Direcciones de cada alquiler
# ---------------------------------------------------------------------------

def get_emails(alquiler_id):
    f = db.consultar("SELECT * FROM emails_alquiler WHERE alquiler_id=?", (alquiler_id,))
    fila = f[0] if f else {}
    return {c: (fila.get(c) or "").strip() for c in CAMPOS_EMAIL}


def set_emails(alquiler_id, emails):
    """Guarda las direcciones de un alquiler. Lanza ValueError si alguna no es un mail válido."""
    limpios = {c: (emails.get(c) or "").strip() for c in CAMPOS_EMAIL}
    for c, v in limpios.items():
        if v and not es_email_valido(v):
            raise ValueError(f"'{v}' no es una dirección de mail válida.")
    db.ejecutar(
        "INSERT OR REPLACE INTO emails_alquiler (alquiler_id, inquilino1, inquilino2, propietario1, propietario2)"
        " VALUES (?,?,?,?,?)", (alquiler_id, *(limpios[c] for c in CAMPOS_EMAIL)))


def direcciones_de(alquiler_id):
    """Direcciones cargadas (sin vacías ni repetidas), en el orden inquilino y después propietario."""
    vistas, resultado = set(), []
    for c in CAMPOS_EMAIL:
        v = get_emails(alquiler_id)[c]
        if v and v.lower() not in vistas:
            vistas.add(v.lower())
            resultado.append(v)
    return resultado


# ---------------------------------------------------------------------------
# Configuración SMTP
# ---------------------------------------------------------------------------

def existe_smtp():
    return bool(db.consultar("SELECT 1 FROM smtp"))


def get_smtp():
    """Configuración con la contraseña ya descifrada (vacía si no se puede descifrar)."""
    f = db.consultar("SELECT * FROM smtp")
    fila = f[0] if f else {}
    datos = {c: fila.get(c) or "" for c in SMTP_CAMPOS}
    try:
        datos["password"] = secreto.desproteger(datos["password"])
    except ValueError as e:
        logger.warning("%s", e)
        datos["password"] = ""
    return datos


def guardar_smtp(datos):
    """Guarda la configuración SMTP (la contraseña, cifrada). Lanza ValueError si falta algo imprescindible."""
    fila = {c: str(datos.get(c, "")).strip() for c in SMTP_CAMPOS}
    fila["password"] = str(datos.get("password", ""))          # sin strip: puede tener espacios
    if not fila["servidor"]:
        raise ValueError("Falta el servidor SMTP.")
    if not fila["puerto"].isdigit():
        raise ValueError("El puerto tiene que ser un número.")
    if not es_email_valido(fila["usuario"]):
        raise ValueError("El usuario tiene que ser un mail válido: es también la dirección que figura como remitente.")
    if fila["tls"] not in SEGURIDADES:
        fila["tls"] = "STARTTLS"
    fila["password"] = secreto.proteger(fila["password"])
    db.ejecutar("DELETE FROM smtp")
    db.ejecutar("INSERT INTO smtp (servidor, puerto, usuario, password, tls) VALUES (?,?,?,?,?)",
                tuple(fila[c] for c in SMTP_CAMPOS))
    logger.info("Configuración SMTP guardada (servidor=%s, usuario=%s)", fila["servidor"], fila["usuario"])


def _conectar(smtp):
    puerto = int(smtp["puerto"])
    if smtp.get("tls") == "SSL":
        con = smtplib.SMTP_SSL(smtp["servidor"], puerto, timeout=20)
    else:
        con = smtplib.SMTP(smtp["servidor"], puerto, timeout=20)
        if smtp.get("tls") == "STARTTLS":
            con.starttls()
    if smtp.get("usuario"):
        con.login(smtp["usuario"], smtp.get("password", ""))
    return con


def probar_conexion(smtp):
    """Conecta y autentica sin mandar nada. Devuelve (ok, mensaje)."""
    try:
        con = _conectar(smtp)
        con.quit()
        return True, "Conexión correcta."
    except Exception as e:
        logger.warning("Fallo al probar la conexión SMTP (servidor=%s): %r", smtp.get("servidor"), e)
        return False, explicar_error(e)


# ---------------------------------------------------------------------------
# Copia (CC)
# ---------------------------------------------------------------------------

def get_copia():
    f = db.consultar("SELECT email, activa FROM mail_copia")
    fila = f[0] if f else {}
    return {"email": fila.get("email") or "", "activa": bool(fila.get("activa"))}


def guardar_copia(email, activa):
    email = (email or "").strip()
    if activa and not es_email_valido(email):
        raise ValueError("Para activar la copia hace falta un mail válido.")
    db.ejecutar("DELETE FROM mail_copia")
    db.ejecutar("INSERT INTO mail_copia (email, activa) VALUES (?,?)", (email, 1 if activa else 0))


def obtener_cc():
    c = get_copia()
    return c["email"] if c["activa"] and c["email"] else None


# ---------------------------------------------------------------------------
# Texto del mail
# ---------------------------------------------------------------------------

def _validar_texto(texto):
    if not texto:
        return
    try:
        nombres = [campo for _l, campo, _s, _c in string.Formatter().parse(texto) if campo]
    except ValueError as e:
        raise ValueError(f"El texto no es válido: {e}") from None
    desconocidas = sorted(set(nombres) - set(VARIABLES))
    if desconocidas:
        raise ValueError("No se reconoce: {" + "}, {".join(desconocidas) + "}.\n"
                         "Las variables disponibles son: {" + "}, {".join(VARIABLES) + "}.")


def get_plantilla():
    """(asunto, cuerpo): lo guardado, o el texto predeterminado si no se cargó nada."""
    f = db.consultar("SELECT asunto, cuerpo FROM mail_plantilla")
    fila = f[0] if f else {}
    return (fila.get("asunto") or ASUNTO_DEFECTO), (fila.get("cuerpo") or CUERPO_DEFECTO)


def set_plantilla(asunto, cuerpo):
    asunto, cuerpo = (asunto or "").strip(), (cuerpo or "").strip()
    _validar_texto(asunto)
    _validar_texto(cuerpo)
    db.ejecutar("DELETE FROM mail_plantilla")
    if asunto or cuerpo:
        db.ejecutar("INSERT INTO mail_plantilla (asunto, cuerpo) VALUES (?,?)", (asunto, cuerpo))


# Mensajes especiales: se usan en lugar del mensaje común en esos meses del contrato (vacío = el común).
MENSAJES_ESPECIALES = (("aumento", "Aumento"), ("primer_aumento", "Primer aumento"), ("ultimo_mes", "Último mes"))


def get_mensajes_especiales():
    """{tipo: (asunto, cuerpo)}; '' en lo que no se cargó (se usa el común)."""
    return {t: (alquileres.get_preferencia("mail_asunto_" + t), alquileres.get_preferencia("mail_" + t))
            for t, _ in MENSAJES_ESPECIALES}


def set_mensajes_especiales(textos):
    """textos: {tipo: (asunto, cuerpo)}"""
    for t, _ in MENSAJES_ESPECIALES:
        asunto, cuerpo = ((x or "").strip() for x in textos.get(t, ("", "")))
        _validar_texto(asunto)
        _validar_texto(cuerpo)
        alquileres.set_preferencia("mail_asunto_" + t, asunto)
        alquileres.set_preferencia("mail_" + t, cuerpo)


def construir_mensaje(recibo, alquiler=None):
    """(asunto, cuerpo) para un renglón de la tabla recibos, con el texto configurado."""
    alquiler = alquiler or {}
    variables = alquileres.variables_texto(dict(alquiler, direccion=recibo.get("direccion", ""),
                                                inquilino=recibo.get("inquilino", "")),
                                           recibo.get("periodo"), alquileres.get_inmobiliaria(),
                                           recibo.get("importe") or 0)
    variables["numero"] = recibo["numero"]
    asunto, cuerpo = get_plantilla()
    if alquiler.get("inicio") and recibo.get("periodo"):
        tipo = alquileres.tipo_de_mes(alquiler, recibo["periodo"])
        esp_asunto, esp_cuerpo = get_mensajes_especiales().get(tipo, ("", ""))
        asunto, cuerpo = esp_asunto or asunto, esp_cuerpo or cuerpo
    return asunto.format(**variables), cuerpo.format(**variables)


# ---------------------------------------------------------------------------
# Envío
# ---------------------------------------------------------------------------

def explicar_error(e):
    """Traduce el error técnico de un envío a una frase en castellano que diga qué revisar."""
    if isinstance(e, smtplib.SMTPAuthenticationError):
        return ("El servidor no aceptó el usuario o la contraseña. Revisá la configuración del mail "
                "(Gmail y Outlook piden una «contraseña de aplicación», no la contraseña común).")
    if isinstance(e, smtplib.SMTPRecipientsRefused):
        return "El servidor rechazó la dirección de destino: revisá que el mail esté bien escrito."
    if isinstance(e, smtplib.SMTPSenderRefused):
        return "El servidor no permite mandar desde esa cuenta. Revisá el usuario de la configuración del mail."
    if isinstance(e, smtplib.SMTPDataError):
        return "El servidor no aceptó el mensaje (puede ser por el tamaño del PDF o porque lo tomó como spam)."
    if isinstance(e, smtplib.SMTPServerDisconnected):
        return "El servidor cortó la conexión. Probá de nuevo; si sigue pasando, revisá el puerto y la seguridad."
    if isinstance(e, (socket.timeout, TimeoutError)):
        return "El servidor tardó demasiado en responder. Revisá la conexión a internet y el puerto."
    if isinstance(e, socket.gaierror):
        return "No se encontró el servidor de mail. Revisá el nombre del servidor y la conexión a internet."
    if isinstance(e, ConnectionRefusedError):
        return "El servidor rechazó la conexión. Revisá el puerto y la seguridad (SSL o STARTTLS)."
    if isinstance(e, ssl.SSLError):
        return "Falló la conexión segura con el servidor. Probá cambiar la seguridad (SSL o STARTTLS) o el puerto."
    if isinstance(e, ValueError) and "puerto" in str(e).lower() or "invalid literal" in str(e):
        return "El puerto de la configuración del mail no es un número válido."
    if isinstance(e, smtplib.SMTPException):
        return f"El servidor de mail respondió con un error: {e}"
    if isinstance(e, OSError):
        return "No se pudo conectar con el servidor de mail. Revisá la conexión a internet."
    return f"No se pudo mandar el mail ({e})"


def _encabezados(msg, smtp, destinatario):
    """Remitente con el nombre de la inmobiliaria; las respuestas van al mail de la inmobiliaria (si tiene)."""
    inmo = alquileres.get_inmobiliaria()
    msg["From"] = formataddr((inmo.get("nombre", "").strip(), smtp["usuario"]))
    if es_email_valido(inmo.get("email")):
        msg["Reply-To"] = inmo["email"].strip()
    msg["To"] = destinatario


def enviar_mail(smtp, destinatario, asunto, cuerpo, ruta_adjunto, cc=None):
    """Manda un mail con el PDF adjunto. Devuelve (ok, mensaje_de_error_o_None)."""
    msg = EmailMessage()
    _encabezados(msg, smtp, destinatario)
    if cc and es_email_valido(cc) and cc.strip().lower() != destinatario.strip().lower():
        msg["Bcc"] = cc.strip()          # copia oculta: el inquilino y el propietario no la ven
    msg["Subject"] = asunto
    msg.set_content(cuerpo)
    try:
        with open(ruta_adjunto, "rb") as f:
            msg.add_attachment(f.read(), maintype="application", subtype="pdf", filename=os.path.basename(ruta_adjunto))
    except OSError as e:
        return False, f"No se pudo adjuntar el PDF: {e}"
    try:
        con = _conectar(smtp)
        try:
            con.send_message(msg)
        finally:
            con.quit()
        return True, None
    except Exception as e:
        logger.warning("Fallo al enviar a %s: %r", destinatario, e)
        return False, explicar_error(e)


def enviar_prueba(smtp, destinatario):
    """Manda un mail de prueba (sin adjunto) para comprobar la configuración. Devuelve (ok, mensaje_de_error_o_None)."""
    msg = EmailMessage()
    _encabezados(msg, smtp, destinatario)
    msg["Subject"] = "Prueba de envío - Sistema de Alquileres"
    msg.set_content("Este es un mail de prueba: la configuración del mail funciona correctamente.")
    try:
        con = _conectar(smtp)
        try:
            con.send_message(msg)
        finally:
            con.quit()
        return True, None
    except Exception as e:
        logger.warning("Fallo al mandar el mail de prueba: %r", e)
        return False, explicar_error(e)


def registrar_envio(recibo, destinatario, ok, detalle=""):
    db.ejecutar(
        "INSERT INTO mails_enviados (fecha, numero_recibo, alquiler, destinatario, resultado, detalle) VALUES (?,?,?,?,?,?)",
        (datetime.now().strftime("%d/%m/%Y %H:%M"), recibo.get("numero", ""), recibo.get("direccion", ""),
         destinatario, "OK" if ok else "ERROR", "" if ok else detalle))


def reenviar(recibo, destinatario, cc=None, alquiler=None):
    """Manda (o vuelve a mandar) el recibo a una dirección. Queda registrado. Devuelve (ok, detalle)."""
    if recibo.get("anulado"):
        return False, "El recibo está anulado: no se puede mandar."
    if not existe_smtp():
        return False, "No hay una configuración de mail cargada (Mail → Configuración del mail)."
    ruta = recibo.get("archivo") or ""
    if not os.path.isfile(ruta):
        detalle = f"No se encontró el PDF: {ruta}"
        registrar_envio(recibo, destinatario, False, detalle)
        return False, detalle
    asunto, cuerpo = construir_mensaje(recibo, alquiler)
    ok, detalle = enviar_mail(get_smtp(), destinatario, asunto, cuerpo, ruta, cc=cc)
    registrar_envio(recibo, destinatario, ok, detalle or "")
    if ok:
        logger.info("Mail enviado: recibo=%s destinatario=%s", recibo.get("numero"), destinatario)
    else:
        logger.warning("Fallo al enviar mail: recibo=%s destinatario=%s detalle=%s", recibo.get("numero"), destinatario, detalle)
    return ok, detalle


def enviar_recibo(recibo, cc=None, alquiler=None):
    """
    Manda el recibo a todas las direcciones del alquiler. Devuelve una lista de (destinatario, ok, detalle),
    o una única entrada ("(motivo)", False, texto) si no se pudo intentar ningún envío.
    """
    if not existe_smtp():
        return [("(mail)", False, "No hay una configuración de mail cargada (Mail → Configuración del mail).")]
    if not recibo.get("alquiler_id"):
        return [("(alquiler)", False, "Este recibo no está vinculado a un alquiler.")]
    destinos = direcciones_de(recibo["alquiler_id"])
    if not destinos:
        return [("(sin mails)", False, "Este alquiler no tiene ninguna dirección de mail cargada.")]
    if cc and cc.strip().lower() in {d.lower() for d in destinos}:
        cc = None                                  # ya le llega como destinatario
    # la copia para uno mismo va una sola vez por recibo (en el primer mail), no una por cada destinatario
    return [(d, *reenviar(recibo, d, cc=cc if i == 0 else None, alquiler=alquiler)) for i, d in enumerate(destinos)]


def get_mails_enviados():
    return db.consultar("SELECT * FROM mails_enviados ORDER BY id DESC")


def estado_envios():
    """{número de recibo (texto): {'ok': direcciones con envío exitoso, 'error': direcciones con envío fallido}}"""
    est = {}
    for f in db.consultar("SELECT numero_recibo, destinatario, resultado FROM mails_enviados"):
        e = est.setdefault(str(f["numero_recibo"]), {"ok": set(), "error": set()})
        (e["ok"] if f["resultado"] == "OK" else e["error"]).add((f["destinatario"] or "").strip().lower())
    for e in est.values():
        e["error"] -= e["ok"]                      # un fallo que después se reintentó bien ya no cuenta
    return est
