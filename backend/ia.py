"""Integración con la API de Claude (Anthropic) para leer fotos/imágenes
Y AHORA TAMBIÉN documentos (PDF, Word, Excel, CSV) con listas de
artículos, extraer nombre + cantidad de cada uno, para después
buscarlos en Microsip y armar una cotización.

Requiere la variable de entorno ANTHROPIC_API_KEY. Si no está
configurada, las funciones de este módulo lanzan RuntimeError con un
mensaje claro (la app sigue funcionando normal para todo lo demás).
"""
import base64
import io
import json
import os
import re

import requests

import db

ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
# Sonnet da mejor lectura de letra manuscrita/fotos de empaque y de
# documentos largos que un modelo más chico — el costo por archivo
# sigue siendo unos centavos.
MODELO_LECTURA_IMAGEN = "claude-sonnet-5"

PROMPT_LECTURA_LISTA = """Este archivo puede ser: una lista escrita a mano, una lista impresa o \
captura de pantalla, fotos de productos físicos (empaques/etiquetas), o un documento \
(PDF/Word/Excel) con una lista o tabla de artículos/pedido/cotización. \
Identifica cada artículo/producto que aparezca y su cantidad.

Reglas:
- Si no hay cantidad especificada para un artículo, usa 1.
- Si es una foto de un producto físico, usa el nombre/marca/modelo que \
alcances a leer en el empaque o etiqueta como el nombre del artículo.
- Si es una tabla (Excel o tabla dentro de un Word/PDF), identifica cuál columna es \
el nombre/descripción del artículo y cuál es la cantidad — ignora columnas de precio, \
importe, IVA, etc.
- Ignora encabezados, totales, subtotales, precios, fechas, o cualquier texto que no \
sea un artículo en sí.
- Si de verdad no hay ningún artículo identificable, regresa una lista vacía.

Responde ÚNICAMENTE con JSON válido, sin texto antes ni después, con \
esta forma exacta:
{"items": [{"nombre": "texto tal cual lo leíste", "cantidad": 1}]}"""

PROMPT_LECTURA_PROMOCION = """Este archivo es un anuncio o volante de una PROMOCIÓN de productos \
(foto, captura de red social, imagen de diseño, PDF, etc.) — por ejemplo "Promoción de Septiembre", \
un combo, un paquete con descuento, 2x1, etc. Identifica:

1. Un nombre corto y fácil de identificar para esta promoción, basado en lo que dice el anuncio \
(ej. "Promoción Septiembre 2026", "Combo Higiene Dental", "2x1 Cepillos"). Si el anuncio no trae \
un nombre claro, invéntale uno corto y descriptivo basado en los artículos que incluye.
2. Cada artículo/producto incluido en la promoción, con su cantidad, y el PRECIO PROMOCIONAL \
(el precio especial/de oferta que se anuncia — NO el precio normal tachado, si se muestran ambos).

Reglas:
- Si no hay cantidad especificada para un artículo, usa 1.
- Si un artículo no tiene un precio promocional individual visible (ej. es un combo con un solo \
precio total para varios artículos), reparte el precio del combo entre los artículos lo mejor que \
puedas; si de plano no se puede repartir, usa 0 como precio_promocional para que se capture a mano.
- Ignora el precio normal/tachado si también aparece — solo interesa el precio de oferta.
- Si de verdad no hay ningún artículo identificable, regresa una lista vacía.

Responde ÚNICAMENTE con JSON válido, sin texto antes ni después, con esta forma exacta:
{"nombre_promocion": "texto sugerido", "items": [{"nombre": "texto tal cual lo leíste", "cantidad": 1, "precio_promocional": 0}]}"""

# Extensiones que tratamos como "documento de oficina" (se les extrae el
# texto/tabla en Python y se le manda a Claude como texto, no como imagen).
EXTENSIONES_DOCX = (".docx",)
EXTENSIONES_XLSX = (".xlsx", ".xlsm", ".xls")
EXTENSIONES_CSV = (".csv",)


def _api_key():
    key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise RuntimeError(
            "Falta la variable de entorno ANTHROPIC_API_KEY. Configúrala en Render "
            "(Environment) con tu API key de console.anthropic.com para poder usar "
            "la lectura de imágenes/documentos."
        )
    return key


def _extraer_json(texto: str):
    """Claude normalmente responde solo el JSON, pero por si acaso viene
    con ```json ... ``` alrededor o algo de texto extra, lo limpiamos
    antes de parsear."""
    texto = texto.strip()
    texto = re.sub(r"^```json\s*|^```\s*|\s*```$", "", texto.strip(), flags=re.MULTILINE).strip()
    match = re.search(r"\{.*\}", texto, re.DOTALL)
    if match:
        texto = match.group(0)
    return json.loads(texto)


def _decodificar_base64(datos_base64: str, media_type_por_defecto: str):
    """Acepta tanto un data URL completo (data:...;base64,....) como puro
    base64. Regresa (bytes_crudos, media_type)."""
    media_type = media_type_por_defecto
    if datos_base64.startswith("data:"):
        try:
            media_type = datos_base64.split(";")[0].split(":")[1]
            datos_base64 = datos_base64.split(",", 1)[1]
        except (IndexError, ValueError):
            pass
    return base64.b64decode(datos_base64), media_type


def _texto_desde_docx(datos_bytes: bytes) -> str:
    from docx import Document
    doc = Document(io.BytesIO(datos_bytes))
    partes = [p.text for p in doc.paragraphs if p.text.strip()]
    for tabla in doc.tables:
        for fila in tabla.rows:
            celdas = [c.text.strip() for c in fila.cells]
            if any(celdas):
                partes.append(" | ".join(celdas))
    return "\n".join(partes)


def _texto_desde_xlsx(datos_bytes: bytes) -> str:
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(datos_bytes), data_only=True)
    partes = []
    for hoja in wb.worksheets:
        for fila in hoja.iter_rows(values_only=True):
            valores = [str(v) for v in fila if v is not None and str(v).strip()]
            if valores:
                partes.append(" | ".join(valores))
    return "\n".join(partes)


def _texto_desde_csv(datos_bytes: bytes) -> str:
    for codificacion in ("utf-8", "latin-1"):
        try:
            return datos_bytes.decode(codificacion)
        except UnicodeDecodeError:
            continue
    return datos_bytes.decode("utf-8", errors="ignore")


def _pedir_json_a_claude(bloques_contenido, empresa_id=None, system_extra="", tipo_consumo="leer_imagen_documento"):
    """Bajo nivel, compartido: arma la petición, la manda, maneja los
    errores comunes (401/429/etc.), registra el consumo, y regresa el
    dict ya parseado de JSON — sin saber ni validar la forma esperada,
    eso lo hace cada función de más alto nivel."""
    api_key = _api_key()
    body = {
        "model": MODELO_LECTURA_IMAGEN,
        "max_tokens": 8192,
        "system": (
            "Respondes ÚNICAMENTE con JSON válido — nada de texto antes, nada de texto después, "
            "nada de explicaciones, nada de marcado de código (```). Tu respuesta completa debe "
            "poder pasarse directo a json.loads() de Python sin ningún procesamiento previo."
            + system_extra
        ),
        "messages": [
            {"role": "user", "content": bloques_contenido},
        ],
    }
    try:
        r = requests.post(
            ANTHROPIC_API_URL,
            headers={
                "x-api-key": api_key,
                "anthropic-version": ANTHROPIC_VERSION,
                "content-type": "application/json",
            },
            json=body,
            timeout=90,
        )
    except requests.RequestException as e:
        raise RuntimeError(f"No se pudo conectar con la API de Claude: {e}")

    if r.status_code == 401:
        raise RuntimeError("La API key de Anthropic no es válida (revisa ANTHROPIC_API_KEY en Render).")
    if r.status_code == 429:
        raise RuntimeError("Se alcanzó el límite de uso de la API de Claude por ahora — intenta en un momento.")
    if not r.ok:
        detalle = r.text[:300]
        raise RuntimeError(f"La API de Claude respondió con error ({r.status_code}): {detalle}")

    data = r.json()
    try:
        uso = data.get("usage", {})
        tokens_in = uso.get("input_tokens", 0) or 0
        tokens_out = uso.get("output_tokens", 0) or 0
        costo = (tokens_in / 1_000_000 * 3.0) + (tokens_out / 1_000_000 * 15.0)  # precio aproximado, Sonnet
        db.registrar_consumo(empresa_id, tipo_consumo, tokens_in + tokens_out, "tokens", round(costo, 6))
    except Exception:
        pass
    if data.get("stop_reason") == "max_tokens":
        raise RuntimeError(
            "La lista de artículos es demasiado larga y la respuesta se cortó a medias. "
            "Intenta dividir el documento en partes más chicas."
        )
    bloques_texto = [b["text"] for b in data.get("content", []) if b.get("type") == "text"]
    texto_completo = "\n".join(bloques_texto)
    if not texto_completo.strip():
        raise RuntimeError("Claude no regresó contenido en la respuesta.")

    try:
        return _extraer_json(texto_completo)
    except (json.JSONDecodeError, ValueError):
        fragmento = texto_completo.strip().replace("\n", " ")[:200]
        raise RuntimeError(
            "No se pudo leer la respuesta de Claude como lista de artículos. "
            f"Esto fue lo que respondió: \"{fragmento}\""
        )


def _llamar_claude(bloques_contenido, empresa_id=None):
    parseado = _pedir_json_a_claude(
        bloques_contenido, empresa_id,
        system_extra=' Si no hay nada que reportar, responde exactamente: {"items": []}',
        tipo_consumo="leer_imagen_documento",
    )
    items = parseado.get("items", []) if isinstance(parseado, dict) else []
    if not isinstance(items, list):
        items = []
    resultado = []
    for it in items:
        if not isinstance(it, dict):
            continue
        nombre = (it.get("nombre") or "").strip()
        if not nombre:
            continue
        try:
            cantidad = float(it.get("cantidad") or 1)
        except (TypeError, ValueError):
            cantidad = 1
        resultado.append({"nombre": nombre, "cantidad": cantidad})
    return resultado


def _llamar_claude_promocion(bloques_contenido, empresa_id=None):
    parseado = _pedir_json_a_claude(
        bloques_contenido, empresa_id,
        system_extra=' Si no hay nada que reportar, responde exactamente: {"nombre_promocion": "", "items": []}',
        tipo_consumo="leer_promocion_imagen",
    )
    nombre_promocion = ""
    items_raw = []
    if isinstance(parseado, dict):
        nombre_promocion = (parseado.get("nombre_promocion") or "").strip()
        items_raw = parseado.get("items", [])
    if not isinstance(items_raw, list):
        items_raw = []
    resultado = []
    for it in items_raw:
        if not isinstance(it, dict):
            continue
        nombre = (it.get("nombre") or "").strip()
        if not nombre:
            continue
        try:
            cantidad = float(it.get("cantidad") or 1)
        except (TypeError, ValueError):
            cantidad = 1
        try:
            precio_promocional = float(it.get("precio_promocional") or 0)
        except (TypeError, ValueError):
            precio_promocional = 0
        resultado.append({"nombre": nombre, "cantidad": cantidad, "precio_promocional": precio_promocional})
    return {"nombre_promocion": nombre_promocion, "items": resultado}


def leer_lista_de_imagen(imagen_base64: str, media_type: str = "image/jpeg", empresa_id=None):
    """Compatibilidad con el nombre anterior — sigue funcionando igual
    que antes para imágenes."""
    return leer_lista_de_archivo(imagen_base64, nombre_archivo="imagen.jpg", media_type=media_type, empresa_id=empresa_id)


def leer_lista_de_archivo(datos_base64: str, nombre_archivo: str = "", media_type: str = "application/octet-stream", empresa_id=None):
    """Punto de entrada único: detecta si es imagen, PDF, Word, Excel o
    CSV, y arma el mensaje correcto para Claude en cada caso. Regresa
    una lista de dicts {"nombre": str, "cantidad": float}."""
    datos_bytes, media_type = _decodificar_base64(datos_base64, media_type)
    nombre_lower = (nombre_archivo or "").lower()

    if media_type.startswith("image/"):
        bloques = [
            {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": base64.b64encode(datos_bytes).decode()}},
            {"type": "text", "text": PROMPT_LECTURA_LISTA},
        ]
        return _llamar_claude(bloques, empresa_id)

    if media_type == "application/pdf" or nombre_lower.endswith(".pdf"):
        bloques = [
            {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": base64.b64encode(datos_bytes).decode()}},
            {"type": "text", "text": PROMPT_LECTURA_LISTA},
        ]
        return _llamar_claude(bloques, empresa_id)

    if nombre_lower.endswith(EXTENSIONES_DOCX) or "wordprocessingml" in media_type:
        try:
            texto = _texto_desde_docx(datos_bytes)
        except Exception as e:
            raise RuntimeError(f"No se pudo leer el archivo Word: {e}")
        return _llamar_claude_con_texto(texto, empresa_id)

    if nombre_lower.endswith(EXTENSIONES_XLSX) or "spreadsheetml" in media_type or media_type == "application/vnd.ms-excel":
        try:
            texto = _texto_desde_xlsx(datos_bytes)
        except Exception as e:
            raise RuntimeError(f"No se pudo leer el archivo Excel: {e}")
        return _llamar_claude_con_texto(texto, empresa_id)

    if nombre_lower.endswith(EXTENSIONES_CSV) or media_type == "text/csv":
        texto = _texto_desde_csv(datos_bytes)
        return _llamar_claude_con_texto(texto, empresa_id)

    raise RuntimeError(
        "Ese tipo de archivo no lo puedo leer todavía. Sube una imagen (foto), PDF, Word (.docx) o Excel (.xlsx/.csv)."
    )


def _llamar_claude_con_texto(texto_extraido: str, empresa_id=None):
    if not texto_extraido.strip():
        return []
    # Si el documento es enorme, lo recortamos para no disparar el costo/tiempo
    # de una sola llamada — para listas de artículos esto es más que suficiente.
    texto_extraido = texto_extraido[:40000]
    bloques = [
        {"type": "text", "text": f"Contenido del documento:\n\n{texto_extraido}\n\n{PROMPT_LECTURA_LISTA}"},
    ]
    return _llamar_claude(bloques, empresa_id)


PROMPT_LECTURA_COMPROBANTE_TRANSFERENCIA = """Esta imagen es un comprobante de una TRANSFERENCIA \
bancaria o pago (captura de pantalla de una app de banco, o foto de un ticket/comprobante \
impreso) -- por ejemplo SPEI, transferencia entre cuentas, o depósito. Identifica:

1. El monto total transferido/pagado (solo el número, sin símbolo de moneda).
2. La fecha del movimiento (si aparece), en formato YYYY-MM-DD si puedes deducirlo, si no como \
texto tal cual aparece.
3. La clave de rastreo, referencia, folio o número de autorización (lo que identifica esa \
transferencia).
4. El banco o institución (si aparece).

Reglas:
- Si algún dato no aparece o no se alcanza a leer con confianza, regresa null para ese campo -- \
NUNCA inventes un valor.
- No confundas el monto con el "saldo disponible" ni con comisiones -- es el monto del \
movimiento en sí.

Responde ÚNICAMENTE con JSON válido, sin texto antes ni después, con esta forma exacta:
{"monto": 000.00, "fecha": "texto o null", "referencia": "texto o null", "banco": "texto o null"}"""


def leer_comprobante_transferencia_laboratorio(comprobante_base64: str, media_type: str = "image/jpeg", empresa_id=None):
    """Lee la foto/captura de un comprobante de transferencia (Laboratorio,
    portal de estudiantes) y regresa lo que Claude alcanzó a leer -- SOLO
    como sugerencia para prellenar, NUNCA se usa para dar el pago por bueno
    automáticamente: el laboratorio siempre lo confirma a mano contra el
    banco antes de que cuente como pagado de verdad."""
    vacio = {"monto": None, "fecha": None, "referencia": None, "banco": None}
    try:
        datos_bytes, media_type_real = _decodificar_base64(comprobante_base64, media_type)
    except Exception:
        return vacio
    if not media_type_real.startswith("image/"):
        return vacio
    bloques = [
        {"type": "image", "source": {"type": "base64", "media_type": media_type_real, "data": base64.b64encode(datos_bytes).decode()}},
        {"type": "text", "text": PROMPT_LECTURA_COMPROBANTE_TRANSFERENCIA},
    ]
    try:
        parseado = _pedir_json_a_claude(
            bloques, empresa_id,
            system_extra=' Si no puedes leer nada, responde exactamente: {"monto": null, "fecha": null, "referencia": null, "banco": null}',
            tipo_consumo="leer_comprobante_laboratorio",
        )
    except RuntimeError:
        # Si la IA falla (sin API key, error de red, límite alcanzado, etc.)
        # el estudiante igual puede reportar el pago -- el laboratorio lo
        # revisa a mano contra el banco de todas formas, la IA es solo una
        # ayuda para prellenar, nunca un requisito.
        return vacio
    if not isinstance(parseado, dict):
        return vacio
    monto = parseado.get("monto")
    try:
        monto = float(monto) if monto is not None else None
    except (TypeError, ValueError):
        monto = None
    return {
        "monto": monto,
        "fecha": (parseado.get("fecha") or None),
        "referencia": (parseado.get("referencia") or None),
        "banco": (parseado.get("banco") or None),
    }


PROMPT_LECTURA_SERIE = """Esta es la foto de la etiqueta o placa de una unidad dental (o de un equipo dental). \
Lee el NÚMERO DE SERIE tal cual aparece (suele venir junto a "S/N", "SN", "No. de serie", "Número de serie", "Serial", \
"Serie" o en un código de barras con su texto). Si se ve, lee también el MODELO y la MARCA.

Etiqueta de PEYMAR (la más común): tabla con las casillas EQUIPAMIENTO, MODELO y NÚMERO DE SERIE. En la casilla \
NÚMERO DE SERIE la serie viene en DOS partes: un prefijo impreso "PEY<año>-<letras del modelo>" (ej. "PEY2024-CF") y, \
pegado a la derecha, el CONSECUTIVO en un recuadro negro con letras blancas (ej. "2748"). La serie completa es el prefijo \
y el consecutivo juntos, sin espacio: "PEY2024-CF2748". Nunca regreses solo el prefijo: si el consecutivo no se lee, \
regresa el prefijo y pon confianza "baja". Ahí mismo: MODELO = lo de la casilla MODELO (ej. "LUXOR CF") y MARCA = "PEYMAR".

Reglas:
- Copia la serie exactamente: letras, números y guiones, sin espacios. No inventes caracteres que no se lean.
- Si hay varios números, la serie es la que está junto a S/N o Número de serie; no confundas con el modelo, el voltaje, \
la presión, el consumo, el código postal, el teléfono, la fecha, el lote ni el registro de certificación (ej. "Cert-11034").
- Si de plano no se lee la serie, regresa null.

Responde ÚNICAMENTE con JSON válido, con esta forma exacta:
{"numero_serie": "texto o null", "modelo": "texto o null", "marca": "texto o null", "confianza": "alta|media|baja"}"""


def leer_serie_de_imagen(imagen_base64: str, media_type: str = "image/jpeg", empresa_id=None):
    """Soporte: lee el número de serie de la foto de la etiqueta de la unidad. Es una ayuda para no teclearla:
    la persona la ve en pantalla y la corrige antes de crear el reporte."""
    datos_bytes, media_type_real = _decodificar_base64(imagen_base64, media_type)
    if not media_type_real.startswith("image/"):
        raise RuntimeError("Sube una foto (imagen) de la etiqueta con el número de serie.")
    if media_type_real not in ("image/jpeg", "image/png", "image/gif", "image/webp"):
        media_type_real = "image/jpeg"
    bloques = [
        {"type": "image", "source": {"type": "base64", "media_type": media_type_real, "data": base64.b64encode(datos_bytes).decode()}},
        {"type": "text", "text": PROMPT_LECTURA_SERIE},
    ]
    r = _pedir_json_a_claude(bloques, empresa_id, system_extra=' Si no puedes leer nada, responde exactamente: {"numero_serie": null, "modelo": null, "marca": null, "confianza": "baja"}',
                             tipo_consumo="leer_serie_soporte")
    if not isinstance(r, dict):
        r = {}
    limpio = lambda v: (" ".join(str(v).split())[:120] or None) if v not in (None, "", "null") else None
    serie = limpio(r.get("numero_serie"))
    if serie:
        serie = re.sub(r"\s+", "", serie).upper()   # "PEY2024-CF 2748" → "PEY2024-CF2748"
    return {"numero_serie": serie, "modelo": limpio(r.get("modelo")), "marca": limpio(r.get("marca")),
            "confianza": r.get("confianza") if r.get("confianza") in ("alta", "media", "baja") else "media"}


def leer_promocion_de_archivo(datos_base64: str, nombre_archivo: str = "", media_type: str = "application/octet-stream", empresa_id=None):
    """Lee un anuncio/volante de una promoción (imagen o PDF) y regresa
    {"nombre_promocion": str, "items": [{"nombre", "cantidad", "precio_promocional"}]}.
    A diferencia de leer_lista_de_archivo (para cotizaciones), aquí también
    se extrae un nombre sugerido para la promoción y el precio de OFERTA de
    cada artículo — no el de Microsip. Solo imagen/PDF: un anuncio de
    promoción es por naturaleza visual (no tiene sentido para Excel/CSV)."""
    datos_bytes, media_type = _decodificar_base64(datos_base64, media_type)
    nombre_lower = (nombre_archivo or "").lower()

    if media_type.startswith("image/"):
        bloques = [
            {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": base64.b64encode(datos_bytes).decode()}},
            {"type": "text", "text": PROMPT_LECTURA_PROMOCION},
        ]
        return _llamar_claude_promocion(bloques, empresa_id)

    if media_type == "application/pdf" or nombre_lower.endswith(".pdf"):
        bloques = [
            {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": base64.b64encode(datos_bytes).decode()}},
            {"type": "text", "text": PROMPT_LECTURA_PROMOCION},
        ]
        return _llamar_claude_promocion(bloques, empresa_id)

    raise RuntimeError(
        "Para leer una promoción sube una imagen (foto o captura) o un PDF del anuncio."
    )


PROMPT_INCAPACIDAD_IMSS = """Este documento debería ser un certificado de incapacidad temporal para el trabajo del IMSS \
(México), en papel, foto, captura de la app o PDF (eIncapacidad). Lee los datos tal como aparecen.

Qué buscar:
- folio: "Serie y folio" o "Folio" del certificado (letras y números, ej. "YWT4457" o "AB123456"). Cópialo sin espacios.
- fecha_inicio: "A partir de" / "Inicio" / "Fecha de inicio" de la incapacidad, en formato AAAA-MM-DD. No uses la fecha de expedición.
- dias: "Días autorizados" / "Días de incapacidad" (número entero).
- ramo: "Ramo de seguro": "enfermedad_general", "riesgo_trabajo" o "maternidad".
- tipo_riesgo (solo si el ramo es riesgo de trabajo): "accidente_trabajo", "accidente_trayecto" o "enfermedad_trabajo"; si no se indica, null.
- control ("Tipo de incapacidad"): "unica" si dice Única; "inicial" si dice Inicial; "subsecuente" si dice Subsecuente o Recaída; \
"alta_medica" si es alta médica o ST-2. Si no se indica, null.
- nombre del trabajador y nss (número de seguridad social), si se leen.
- es_incapacidad_imss: true si el documento sí es una incapacidad del IMSS; false si es otra cosa (receta, constancia, etc.).

Reglas: no inventes datos; lo que no se lea va en null. No incluyas el diagnóstico.

Responde ÚNICAMENTE con JSON válido, con esta forma exacta:
{"es_incapacidad_imss": true, "folio": null, "fecha_inicio": null, "dias": null, "ramo": null, "tipo_riesgo": null, \
"control": null, "nombre": null, "nss": null, "confianza": "alta|media|baja"}"""


def leer_incapacidad_imss(archivo_base64: str, media_type: str = "image/jpeg", empresa_id=None):
    """Lee la incapacidad del IMSS (foto o PDF) para PRELLENAR el formulario.
    La persona siempre puede corregir o escribir los datos a mano.
    Lanza RuntimeError con un mensaje claro si no se pudo leer."""
    try:
        datos_bytes, mt = _decodificar_base64(archivo_base64, media_type)
    except Exception:
        raise RuntimeError("El archivo no es válido.")
    if len(datos_bytes) > 8 * 1024 * 1024:
        raise RuntimeError("El archivo pesa más de 8 MB.")
    if mt == "application/pdf" or datos_bytes[:4] == b"%PDF":
        bloque = {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                 "data": base64.b64encode(datos_bytes).decode()}}
    elif mt.startswith("image/"):
        if mt == "image/heic" or mt == "image/heif":
            raise RuntimeError("Las fotos HEIC no se pueden leer; toma una captura o cámbiala a JPG.")
        bloque = {"type": "image", "source": {"type": "base64", "media_type": mt, "data": base64.b64encode(datos_bytes).decode()}}
    else:
        raise RuntimeError("Sube una foto (JPG o PNG) o el PDF de la incapacidad.")
    r = _pedir_json_a_claude([bloque, {"type": "text", "text": PROMPT_INCAPACIDAD_IMSS}], empresa_id,
                             tipo_consumo="leer_incapacidad_imss")
    if not isinstance(r, dict):
        raise RuntimeError("No se pudo leer el documento.")

    def opcion(v, validas):
        v = (str(v).strip().lower() if v else "")
        return v if v in validas else None

    folio = re.sub(r"[^A-Z0-9-]", "", str(r.get("folio") or "").upper()) or None
    fecha = str(r.get("fecha_inicio") or "").strip()
    fecha = fecha if re.match(r"^\d{4}-\d{2}-\d{2}$", fecha) else None
    try:
        dias = int(r.get("dias")) if r.get("dias") not in (None, "") else None
        dias = dias if dias and 1 <= dias <= 365 else None
    except (TypeError, ValueError):
        dias = None
    ramo = opcion(r.get("ramo"), ("enfermedad_general", "riesgo_trabajo", "maternidad"))
    return {
        "es_incapacidad_imss": r.get("es_incapacidad_imss") is not False,
        "folio": folio, "fecha_inicio": fecha, "dias": dias, "ramo": ramo,
        "tipo_riesgo": opcion(r.get("tipo_riesgo"), ("accidente_trabajo", "accidente_trayecto", "enfermedad_trabajo")) if ramo == "riesgo_trabajo" else None,
        "control": opcion(r.get("control"), ("unica", "inicial", "subsecuente", "alta_medica")),
        "nombre": (str(r.get("nombre")).strip() or None) if r.get("nombre") else None,
        "nss": (re.sub(r"\D", "", str(r.get("nss"))) or None) if r.get("nss") else None,
        "confianza": r.get("confianza") if r.get("confianza") in ("alta", "media", "baja") else "media",
    }
