# Sistema de Alquileres

Programa de escritorio (Windows) para administrar alquileres: contratos, aumentos por índice (ICL, IPC y CER),
recibos en PDF numerados, planilla de pagos en Excel y envío de recibos por mail.

## Instalación

Hace falta Python 3.14 (o similar) y las librerías de `requirements.txt`:

```
pip install -r requirements.txt
python main.py
```

Todo se guarda al lado del programa; no usa servidores ni cuentas.

## Pantallas

| Pestaña | Para qué sirve |
|---|---|
| **Inicio** | Resumen del mes: aumentos pendientes, recibos hechos (X de Y), contratos por vencer (aviso a 60/90 días) e índices del mes (cuáles ya salieron y cuál es un supuesto). |
| **Alquileres** | Alta, edición, historial de aumentos, rescindir y renovar contratos, generar recibos (del mes de todos los alquileres de una vez, común, manual o en blanco). |
| **Aumentos** | Aumentos del mes (y atrasados) con el monto calculado según el índice; se aplican con redondeo a elección. |
| **Planilla** | Pagos del año mes por mes; doble clic en un mes para tildar/destildar el recibo. Se exporta a Excel. |
| **Índices** | Valores de ICL, IPC y CER (se bajan solos de internet una vez por mes; se pueden cargar a mano). |
| **Recibos** | Historial de recibos con filtros (mes, alquiler, estado del mail), anulación («ANULADO» en el PDF, el número no se reutiliza) y envío por mail de los tildados. |

El menú **Ayuda** explica los colores de cada pantalla. En **Archivo** están los datos de la inmobiliaria, los
textos del recibo, el control maestro (contraseña), los backups y la carpeta de recibos. El menú **Mail**
configura el envío y el texto de los mails.

Atajos: `Ctrl+N` alquiler nuevo · `Ctrl+F` buscar · `F5` actualizar · `Supr` eliminar el alquiler elegido.

## Carpetas

| Carpeta | Contenido |
|---|---|
| `datos/` | Base de datos (`alquileres.db`), planilla de Excel y `ventana.ini`. |
| `recibos/` | PDF de los recibos emitidos, por mes. |
| `configuracion/` | Logo de la inmobiliaria. |
| `backups/` | Copias de seguridad (zip). Se hace una al cerrar; se conserva una por día de los últimos 14 días y una por mes del último año. «Crear backup ahora» siempre lo guarda acá y después ofrece guardar otra copia en otro lugar (pendrive, nube); «Cargar desde backup» lista los de esta carpeta y permite elegir otro archivo. |
| `plantilla/` | Plantilla HTML/CSS del recibo. |

Estas carpetas tienen datos personales y **no se suben a git** (ver `.gitignore`).

## Cómo está armado

El código está en tres paquetes; en la raíz quedan solo los dos programas que se ejecutan.

| Ubicación | Rol |
|---|---|
| `main.py` | Arranque de la app: instancia única, errores no manejados, traducciones de Qt. |
| `demo.py` | Abre la app con datos inventados (ver más abajo). |
| `nucleo/` | Lo básico que usa todo lo demás: `config` (rutas), `db` (SQLite con migraciones), `utils`, `logging_config` y `secreto` (cifrado de la clave con DPAPI). |
| `dominio/` | La lógica, sin pantallas: `alquileres` (contratos, aumentos, historial, renovaciones y recibos), `indices` (BCRA e INDEC), `recibo`, `pdf_generator`, `planilla` (Excel), `correo`, `maestro` (contraseña maestra) y `backup`. |
| `ui/` | Las pantallas (PySide6). `app` es la ventana principal; cada pestaña está en su archivo (`alquileres`, `aumentos`, `planilla`, `indices`, `recibos`, `inicio`); `config`, `mail`, `maestro` y `backup` son diálogos; `base` y `comun` son piezas compartidas y `estilo` es el tema oscuro. |
| `tests/` | Pruebas (`python -m unittest discover -s tests`). |

## Datos de prueba

`python demo.py` abre la app con datos inventados (12 alquileres, recibos, índices) en la carpeta `demo_datos/`, sin tocar tus datos reales. La contraseña maestra de la demo es `demo`. Con `python demo.py --regenerar` se rearma con las fechas de hoy.

## Pruebas

```
python -m unittest discover -s tests
```

Las pruebas trabajan siempre en una carpeta temporal: nunca tocan la base ni los recibos reales.
