"""Análisis mensual de Reparaciones en PDF (dic 2026, pedido de David para Mark Inc).

1. Cuántas reparaciones se recibieron en el mes y cuántas se resolvieron.
2. Por tipo de equipo: recibidas, resueltas y tiempo de solución.
3. Tiempo de solución (recepción → terminada en taller, y recepción → entregada al cliente).
4. Gasto e ingreso.
5. Tipos de equipo GLOBAL (todo el historial) y tendencia por mes.

Reglas (también se escriben en el PDF):
- Del mes = reparaciones con fecha de recepción en ese mes (sin canceladas en los conteos de trabajo).
- Resuelta = terminada en taller o en un paso posterior (calidad, envío, traslado, lista para entrega, entregada).
- Tiempo de solución = días de la recepción a la firma de "terminado en taller" (si no la tiene, a la entrega).
- Ingreso = refacciones y servicio cotizados a reparaciones que NO son garantía (sin las que el cliente no autorizó).
- Gasto = refacciones y servicio de reparaciones en garantía (las absorbe la empresa) + paquetería.
"""
import io
import os
import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime

RESUELTAS = {"terminado_taller", "control_calidad", "envio_sucursal", "en_traslado", "listo_entrega", "entregado"}
NOMBRES_ESTADO = {
    "nueva": "Nueva", "en_diagnostico": "En diagnóstico", "esperando_autorizacion": "Esperando autorización",
    "en_reparacion": "En reparación", "con_proveedor": "Con proveedor", "esperando_refaccion": "Esperando refacción",
    "terminado_taller": "Terminada en taller", "control_calidad": "Control de calidad", "envio_sucursal": "Lista para envío",
    "en_traslado": "En traslado", "listo_entrega": "Lista para entrega", "entregado": "Entregada", "cancelado": "Cancelada",
}
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]

# Tipo de equipo a partir de lo que escriben (equipo + modelo): "PIEZA ALTA", "PZA DE ALTA", "PIEZA DE LATA"… → una sola categoría.
_REGLAS_TIPO = [
    ("Contraángulo", r"CONTRA\s*-?\s*ANGULO|CONTRANGULO|CONTRIANGULO|CONTRAANGULO|CONTRAN\b"),
    ("Endomotor / localizador", r"ENDO|LOCALIZADOR|APICE|DPEX|MINIPEX"),
    ("Micromotor", r"MICRO\s*MOTOR|MICROMOTOR|MANGO.*MOTOR|\bMOTOR\b"),
    ("Pieza de alta velocidad", r"\bALTA\b|ALATA|\bLATA\b|TURBINA|PUSH|BOTA\s*FRESA|PZA\s*ALTA|ALTA\s*VEL"),
    ("Pieza recta / baja velocidad", r"\bBAJA\b|RECTA|TIPO\s*[EU]\b"),
    ("Scaler / ultrasonido", r"SCALER|ESCALER|SCAREADOR|ULTRASON|CAVITRON|PIEZO"),
    ("Sensor digital", r"SENSOR|RVG"),
    ("Monitor / cámara intraoral", r"MONITOR|CAMARA|INTRAORAL|SISTEMA\s*(DE)?\s*24"),
    ("Rayos X", r"RAYOS|\bRX\b|RAY\d"),
    ("Autoclave / esterilizador", r"AUTOCLAVE|ESTERILI|DESTILADOR"),
    ("Lámpara de fotocurado", r"LAMPARA|FOTOCUR|\bVALO\b"),
    ("Compresor / succión", r"COMPRESOR|VACUM|VACUUM|SUCCION"),
    ("Aeropulidor / profilaxis", r"AEROPULIDOR|PROFI|JET"),
    ("Electrobisturí", r"BISTURI"),
    ("Unidad dental", r"UNIDAD|SILLON"),
]


def _sin_acentos(t):
    return unicodedata.normalize("NFD", str(t or "")).encode("ascii", "ignore").decode().upper()


def tipo_equipo(equipo, modelo=None, marca=None):
    # Primero lo que dice "equipo" (MICROMOTOR … modelo "C/CONTRANGULO" es micromotor);
    # solo si no dice nada útil se mira también el modelo.
    for texto in (_sin_acentos(equipo), _sin_acentos(f"{equipo or ''} {modelo or ''}")):
        for nombre, patron in _REGLAS_TIPO:
            if re.search(patron, texto):
                return nombre
        if re.search(r"\bPIEZA\b|PIEZA DE MANO|PIEZA DE MQNO|\bRC-?\d", texto):   # "PIEZA" sola o W&H RC-90
            return "Pieza de alta velocidad"
    return "Otros"


def _fecha(v):
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v)[:19])
    except ValueError:
        return None


def _dias(a, b):
    if not a or not b or b < a:
        return None
    return round((b - a).total_seconds() / 86400, 1)


def _importes(r):
    items = sum(float(i.get("cantidad") or 1) * float(i.get("costo") or 0) for i in (r.get("items_costo") or []))
    paq = float(r.get("costo_paqueteria") or 0)
    if r.get("estado") == "cancelado":
        return 0.0, 0.0
    if r.get("garantia"):
        return 0.0, items + paq                      # ingreso, gasto
    if r.get("autorizacion_precio") is False:        # el cliente no autorizó: no se cobró
        return 0.0, paq
    return items, paq


def preparar(r):
    rec = _fecha(r.get("fecha_recepcion")) or _fecha(r.get("creado_en"))
    fin_taller = _fecha(r.get("firma_salida_en"))
    entrega = _fecha(r.get("fecha_entrega"))
    ingreso, gasto = _importes(r)
    return {**r, "_rec": rec, "_tipo": tipo_equipo(r.get("equipo"), r.get("modelo"), r.get("marca")),
            "_resuelta": r.get("estado") in RESUELTAS, "_cancelada": r.get("estado") == "cancelado",
            "_dias_taller": _dias(rec, fin_taller or (entrega if r.get("estado") == "entregado" else None)),
            "_dias_cliente": _dias(rec, entrega), "_ingreso": round(ingreso, 2), "_gasto": round(gasto, 2),
            "_fin_taller": fin_taller}


def _prom(v):
    v = [x for x in v if x is not None]
    return round(sum(v) / len(v), 1) if v else None


def _med(v):
    v = [x for x in v if x is not None]
    return round(statistics.median(v), 1) if v else None


def analizar(reparaciones, mes: str, hoy: date = None):
    """mes = 'AAAA-MM' (análisis del mes + desglose del año) o 'AAAA' (solo el año completo, mes por mes)."""
    hoy = hoy or date.today()
    anual = len(mes) == 4
    if anual:
        a = int(mes)
        m = 12 if a < hoy.year else hoy.month
    else:
        a, m = (int(x) for x in mes.split("-"))
    todas = [preparar(r) for r in reparaciones]
    del_mes = [r for r in todas if r["_rec"] and r["_rec"].year == a and r["_rec"].month == m]
    trabajo = [r for r in del_mes if not r["_cancelada"]]
    terminadas_en_mes = [r for r in todas if r["_fin_taller"] and r["_fin_taller"].year == a and r["_fin_taller"].month == m]

    def grupo(lista, clave):
        g = defaultdict(list)
        for r in lista:
            g[clave(r)].append(r)
        filas = []
        for k, rs in g.items():
            filas.append({"nombre": k or "Sin dato", "recibidas": len(rs), "resueltas": sum(r["_resuelta"] for r in rs),
                          "garantia": sum(bool(r.get("garantia")) for r in rs),
                          "dias_prom": _prom([r["_dias_taller"] for r in rs]),
                          "ingreso": round(sum(r["_ingreso"] for r in rs), 2), "gasto": round(sum(r["_gasto"] for r in rs), 2)})
        return sorted(filas, key=lambda x: (-x["recibidas"], x["nombre"]))

    dias = [r["_dias_taller"] for r in trabajo if r["_dias_taller"] is not None]
    rangos = [("0–2 días", 0, 2.99), ("3–7 días", 3, 7.99), ("8–15 días", 8, 15.99), ("16–30 días", 16, 30.99), ("Más de 30", 31, 10 ** 6)]
    distribucion = [(n, sum(1 for d in dias if lo <= d <= hi)) for n, lo, hi in rangos]
    pendientes = sorted([r for r in trabajo if not r["_resuelta"]], key=lambda r: r["_rec"])
    for r in pendientes:
        r["_dias_abierta"] = (hoy - r["_rec"].date()).days
    por_mes = Counter(r["_rec"].strftime("%Y-%m") for r in todas if r["_rec"] and not r["_cancelada"])
    globales = [r for r in todas if not r["_cancelada"]]
    marcas = Counter(_sin_acentos(r.get("marca")).strip() or "SIN MARCA" for r in globales)

    # Desglose del año, mes por mes (de enero al mes elegido; año completo si ya pasó)
    del_anio = [r for r in todas if r["_rec"] and r["_rec"].year == a and not r["_cancelada"]]
    meses_anio = []
    for k in range(1, m + 1):
        rs = [r for r in del_anio if r["_rec"].month == k]
        dk = [r["_dias_taller"] for r in rs]
        meses_anio.append({"mes": k, "nombre": MESES[k - 1].capitalize(), "recibidas": len(rs),
                           "resueltas": sum(r["_resuelta"] for r in rs), "pendientes": sum(not r["_resuelta"] for r in rs),
                           "entregadas": sum(r.get("estado") == "entregado" for r in rs),
                           "garantia": sum(bool(r.get("garantia")) for r in rs),
                           "terminadas": sum(1 for r in todas if r["_fin_taller"] and r["_fin_taller"].year == a and r["_fin_taller"].month == k),
                           "dias_prom": _prom(dk), "dias_mediana": _med(dk),
                           "ingreso": round(sum(r["_ingreso"] for r in rs), 2), "gasto": round(sum(r["_gasto"] for r in rs), 2)})
    while meses_anio and not meses_anio[0]["recibidas"] and not meses_anio[0]["terminadas"]:
        meses_anio.pop(0)          # no mostrar meses de antes de que se empezara a usar la app
    tipos_anio = defaultdict(Counter)
    for r in del_anio:
        tipos_anio[r["_tipo"]][r["_rec"].month] += 1
    sucursales_anio = defaultdict(Counter)
    for r in del_anio:
        sucursales_anio[r.get("sucursal_nombre") or "Sin sucursal"][r["_rec"].month] += 1
    dias_anio = [r["_dias_taller"] for r in del_anio]

    return {
        "anual": anual, "anio": a,
        "anio_meses": meses_anio,
        "anio_tipos": sorted(((t, dict(c)) for t, c in tipos_anio.items()), key=lambda x: -sum(x[1].values())),
        "anio_sucursales": sorted(((t, dict(c)) for t, c in sucursales_anio.items()), key=lambda x: -sum(x[1].values())),
        "anio_total": len(del_anio), "anio_resueltas": sum(r["_resuelta"] for r in del_anio),
        "anio_pendientes": sum(not r["_resuelta"] for r in del_anio),
        "anio_garantia": sum(bool(r.get("garantia")) for r in del_anio),
        "anio_dias_prom": _prom(dias_anio), "anio_dias_mediana": _med(dias_anio),
        "anio_ingreso": round(sum(r["_ingreso"] for r in del_anio), 2), "anio_gasto": round(sum(r["_gasto"] for r in del_anio), 2),
        "anio_por_tipo": grupo(del_anio, lambda r: r["_tipo"]),
        "mes": mes, "mes_txt": f"Año {a}" if anual else f"{MESES[m - 1].capitalize()} {a}",
        "recibidas": len(trabajo), "canceladas": sum(r["_cancelada"] for r in del_mes),
        "resueltas": sum(r["_resuelta"] for r in trabajo), "entregadas": sum(r.get("estado") == "entregado" for r in trabajo),
        "pendientes": len(pendientes), "garantia": sum(bool(r.get("garantia")) for r in trabajo),
        "con_proveedor": sum(1 for r in trabajo if r.get("fecha_envio_proveedor")),
        "terminadas_en_mes": len(terminadas_en_mes),
        "dias_prom": _prom(dias), "dias_mediana": _med(dias), "dias_max": max(dias) if dias else None,
        "dias_cliente_prom": _prom([r["_dias_cliente"] for r in trabajo]),
        "distribucion": distribucion,
        "ingreso": round(sum(r["_ingreso"] for r in trabajo), 2), "gasto": round(sum(r["_gasto"] for r in trabajo), 2),
        "gasto_paqueteria": round(sum(float(r.get("costo_paqueteria") or 0) for r in trabajo), 2),
        "por_tipo": grupo(trabajo, lambda r: r["_tipo"]),
        "por_sucursal": grupo(trabajo, lambda r: r.get("sucursal_nombre") or "Sin sucursal"),
        "por_estado": Counter(NOMBRES_ESTADO.get(r.get("estado"), r.get("estado")) for r in trabajo).most_common(),
        "pendientes_lista": [{"folio": r.get("folio"), "equipo": r.get("equipo"), "tipo": r["_tipo"],
                              "sucursal": r.get("sucursal_nombre"), "estado": NOMBRES_ESTADO.get(r.get("estado"), r.get("estado")),
                              "dias": r["_dias_abierta"]} for r in pendientes],
        "global_tipos": grupo(globales, lambda r: r["_tipo"]), "global_total": len(globales),
        "global_desde": min((r["_rec"] for r in globales if r["_rec"]), default=None),
        "global_meses": sorted(por_mes.items())[-12:], "global_marcas": marcas.most_common(10),
        "global_ingreso": round(sum(r["_ingreso"] for r in globales), 2),
        "global_gasto": round(sum(r["_gasto"] for r in globales), 2),
    }


def _m(v):
    return f"${float(v or 0):,.2f}"


def pdf(d, empresa="", logo=None) -> bytes:
    from reportlab.graphics.charts.barcharts import HorizontalBarChart, VerticalBarChart
    from reportlab.graphics.shapes import Drawing, String
    from reportlab.lib.colors import HexColor, white
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    ROJO, TINTA, GRIS, LINEA, SUAVE = HexColor("#D8192F"), HexColor("#1D1F21"), HexColor("#6B6F76"), HexColor("#D9DBDF"), HexColor("#F4F5F7")
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=36, rightMargin=36, topMargin=30, bottomMargin=30,
                            title=f"Análisis de reparaciones {d['mes_txt']}")
    W = letter[0] - 72
    p = ParagraphStyle("p", fontName="Helvetica", fontSize=8.5, leading=11, textColor=TINTA)
    pb = ParagraphStyle("pb", parent=p, fontName="Helvetica-Bold")
    pg = ParagraphStyle("pg", parent=p, textColor=GRIS, fontSize=7.5, leading=9.5)
    h1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=17, leading=21, textColor=TINTA)
    h2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=11.5, leading=15, textColor=ROJO, spaceBefore=10, spaceAfter=5)
    hist = []

    img = ""
    if logo:
        try:
            from reportlab.lib.utils import ImageReader
            fuente = io.BytesIO(logo) if isinstance(logo, (bytes, bytearray)) else logo
            iw, ih = ImageReader(fuente).getSize()
            fuente = io.BytesIO(logo) if isinstance(logo, (bytes, bytearray)) else logo
            img = Image(fuente, width=28 * iw / ih if ih else 78, height=28)
            if img.drawWidth > 88:
                img = Image(io.BytesIO(logo) if isinstance(logo, (bytes, bytearray)) else logo, width=88, height=88 * ih / iw)
        except Exception:
            img = ""
    cab = [[img,
            [Paragraph(f"Análisis de reparaciones · {d['mes_txt']}", h1),
             Paragraph(f"{empresa} · generado el {datetime.now().strftime('%d/%m/%Y %H:%M')}", pg)]]]
    t = Table(cab, colWidths=[92, None]); t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    hist += [t, Spacer(1, 8)]

    def tarjetas(lista):
        et = ParagraphStyle("et", parent=p, fontSize=7, leading=9, textColor=GRIS)
        num = ParagraphStyle("num", parent=p, fontName="Helvetica-Bold", fontSize=15, leading=19)
        celdas = [[[Paragraph(k.upper(), et), Paragraph(str(v), num)] + ([Paragraph(s, et)] if s else []) for k, v, s in lista]]
        t = Table(celdas, colWidths=[W / len(lista)] * len(lista))
        t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, LINEA), ("INNERGRID", (0, 0), (-1, -1), 0.5, LINEA),
                               ("BACKGROUND", (0, 0), (-1, -1), SUAVE), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        return t

    def tabla(enc, filas, anchos, total=None, alinear_der=(), letra=None):
        base = ParagraphStyle("b", parent=p, fontSize=letra, leading=letra + 2.5) if letra else p
        datos = [[Paragraph(f"<font color='white'><b>{x}</b></font>", base) for x in enc]]
        for f in filas + ([total] if total else []):
            datos.append([Paragraph(str(x), ParagraphStyle("c", parent=base, alignment=2 if i in alinear_der else 0)) for i, x in enumerate(f)])
        t = Table(datos, colWidths=anchos, repeatRows=1)
        est = [("BACKGROUND", (0, 0), (-1, 0), ROJO), ("GRID", (0, 0), (-1, -1), 0.3, LINEA), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
               ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        for i in range(1, len(datos)):
            if i % 2 == 0:
                est.append(("BACKGROUND", (0, i), (-1, i), SUAVE))
        if total:
            est += [("BACKGROUND", (0, -1), (-1, -1), HexColor("#FDE8EA")), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold")]
        t.setStyle(TableStyle(est))
        return t

    def barras_h(pares, ancho, alto_barra=14, color=ROJO, etiqueta=lambda v: str(v), con_ceros=False):
        pares = (list(pares) if con_ceros and any(x[1] for x in pares) else [x for x in pares if x[1]]) or [("Sin datos", 0)]
        alto = alto_barra * len(pares) + 20
        dr = Drawing(ancho, alto)
        ch = HorizontalBarChart()
        ch.x, ch.y, ch.width, ch.height = 150, 8, ancho - 200, alto - 16
        ch.data = [[v for _, v in reversed(pares)]]
        ch.categoryAxis.categoryNames = [n[:28] for n, _ in reversed(pares)]
        ch.categoryAxis.labels.fontSize = 7; ch.categoryAxis.labels.fontName = "Helvetica"
        ch.valueAxis.valueMin = 0; ch.valueAxis.visible = False
        ch.bars[0].fillColor = color; ch.bars[0].strokeColor = None; ch.barSpacing = 2
        ch.barLabelFormat = etiqueta; ch.barLabels.fontSize = 7; ch.barLabels.dx = 3; ch.barLabels.boxAnchor = "w"
        dr.add(ch)
        return dr

    def seccion_anio(n):
        """Desglose mes por mes del año."""
        nonlocal hist
        ms = d["anio_meses"]
        v = lambda x: f"{x} d" if x is not None else "—"
        hist.append(Paragraph(f"{n}. Desglose por mes — {d['anio']}", h2))
        hist.append(tarjetas([("Recibidas en el año", d["anio_total"], "sin canceladas"),
                              ("Resueltas", d["anio_resueltas"], f"{round(100 * d['anio_resueltas'] / d['anio_total'])}%" if d["anio_total"] else ""),
                              ("Pendientes", d["anio_pendientes"], ""), ("Tiempo prom.", v(d["anio_dias_prom"]), f"mediana {v(d['anio_dias_mediana'])}"),
                              ("Ingreso del año", _m(d["anio_ingreso"]), "")]))
        hist.append(Spacer(1, 6))
        filas = [[x["nombre"], x["recibidas"], x["resueltas"], (f"{round(100 * x['resueltas'] / x['recibidas'])}%" if x["recibidas"] else "—"),
                  x["pendientes"], x["entregadas"], x["garantia"], x["terminadas"], v(x["dias_prom"]), v(x["dias_mediana"]),
                  _m(x["ingreso"]), _m(x["gasto"])] for x in ms]
        tot = ["Total", d["anio_total"], d["anio_resueltas"], (f"{round(100 * d['anio_resueltas'] / d['anio_total'])}%" if d["anio_total"] else "—"),
               d["anio_pendientes"], sum(x["entregadas"] for x in ms), d["anio_garantia"], sum(x["terminadas"] for x in ms),
               v(d["anio_dias_prom"]), v(d["anio_dias_mediana"]), _m(d["anio_ingreso"]), _m(d["anio_gasto"])]
        anchos = [W * 0.105, W * 0.075, W * 0.075, W * 0.06, W * 0.08, W * 0.08, W * 0.07, W * 0.085, W * 0.08, W * 0.08, W * 0.11, W * 0.1]
        hist.append(tabla(["Mes", "Recib.", "Resuel.", "%", "Pend.", "Entreg.", "Garant.", "Termin. en el mes", "Tiempo prom.", "Mediana", "Ingreso", "Gasto"],
                          filas, anchos, tot, alinear_der=tuple(range(1, 12)), letra=7.3))
        hist.append(Paragraph("d = días.", pg))
        hist.append(Paragraph("Recib. = recibidas en ese mes · Resuel./Pend. = cómo están hoy las que llegaron ese mes · "
                              "Termin. en el mes = las que el taller terminó ese mes, sin importar cuándo llegaron.", pg))
        if ms:
            dr = Drawing(W, 170)
            ch = VerticalBarChart()
            ch.x, ch.y, ch.width, ch.height = 30, 34, W - 40, 120
            ch.data = [[x["recibidas"] for x in ms], [x["resueltas"] for x in ms]]
            ch.categoryAxis.categoryNames = [x["nombre"][:3] for x in ms]
            ch.categoryAxis.labels.fontSize = 7; ch.valueAxis.labels.fontSize = 7; ch.valueAxis.valueMin = 0
            ch.bars[0].fillColor = ROJO; ch.bars[1].fillColor = TINTA
            ch.bars[0].strokeColor = None; ch.bars[1].strokeColor = None
            ch.barLabelFormat = "%d"; ch.barLabels.fontSize = 6.5; ch.barLabels.nudge = 6
            ch.groupSpacing = 8; ch.barSpacing = 1
            dr.add(ch)
            from reportlab.graphics.shapes import Rect
            for i, (txt, col) in enumerate([("Recibidas", ROJO), ("Resueltas", TINTA)]):
                dr.add(Rect(30 + i * 90, 6, 9, 9, fillColor=col, strokeColor=None))
                dr.add(String(43 + i * 90, 7.5, txt, fontName="Helvetica", fontSize=7.5, fillColor=TINTA))
            hist += [Spacer(1, 6), KeepTogether([Paragraph("Recibidas y resueltas por mes:", pb), dr])]
            if any(x["ingreso"] for x in ms):
                hist += [Spacer(1, 4), KeepTogether([Paragraph("Ingreso por mes:", pb),
                         barras_h([(x["nombre"], x["ingreso"]) for x in ms], W, etiqueta=lambda v: f"${v:,.0f}", con_ceros=True)])]

        def matriz(titulo, filas_dict):
            if not filas_dict or not ms:
                return
            cols = [x["mes"] for x in ms]
            enc = [titulo] + [MESES[k - 1][:3].capitalize() for k in cols] + ["Total"]
            filas = [[nombre] + [c.get(k, 0) or "" for k in cols] + [sum(c.values())] for nombre, c in filas_dict]
            tot = ["Total"] + [sum(c.get(k, 0) for _, c in filas_dict) for k in cols] + [sum(sum(c.values()) for _, c in filas_dict)]
            ancho_n = W * 0.24
            resto = (W - ancho_n) / (len(cols) + 1)
            hist.append(Spacer(1, 8))
            hist.append(tabla(enc, filas, [ancho_n] + [resto] * (len(cols) + 1), tot, alinear_der=tuple(range(1, len(cols) + 2))))

        hist.append(PageBreak())
        hist.append(Paragraph(f"{n + 1}. Tipos de equipo por mes — {d['anio']}", h2))
        matriz("Tipo de equipo", d["anio_tipos"])
        hist.append(Paragraph(f"{n + 2}. Sucursales por mes — {d['anio']}", h2))
        matriz("Sucursal", d["anio_sucursales"])
        if d["anio_por_tipo"]:
            hist.append(Spacer(1, 8))
            filas = [[x["nombre"], x["recibidas"], x["resueltas"], x["garantia"], v(x["dias_prom"]), _m(x["ingreso"]), _m(x["gasto"])]
                     for x in d["anio_por_tipo"]]
            hist.append(KeepTogether([Paragraph(f"Resumen del año por tipo de equipo:", pb),
                                      tabla(["Tipo de equipo", "Recibidos", "Resueltos", "Garantía", "Tiempo prom.", "Ingreso", "Gasto"], filas,
                                            [W * 0.27, W * 0.1, W * 0.1, W * 0.1, W * 0.13, W * 0.15, W * 0.15], alinear_der=(1, 2, 3, 4, 5, 6))]))

    if d["anual"]:
        seccion_anio(1)
        n_global = 4
    else:
        n_global = 5
    # 1. Resumen
    if not d["anual"]:
        hist.append(Paragraph("1. Reparaciones del mes", h2))
        pct = f"{round(100 * d['resueltas'] / d['recibidas'])}% de las recibidas" if d["recibidas"] else ""
        hist.append(tarjetas([("Recibidas", d["recibidas"], f"{d['canceladas']} cancelada(s) aparte" if d["canceladas"] else ""),
                              ("Resueltas", d["resueltas"], pct), ("Entregadas al cliente", d["entregadas"], ""),
                              ("Pendientes", d["pendientes"], "de las recibidas en el mes"),
                              ("En garantía", d["garantia"], f"{d['con_proveedor']} se mandaron a proveedor")]))
        hist += [Spacer(1, 4), Paragraph(f"Además, en {d['mes_txt'].lower()} el taller terminó <b>{d['terminadas_en_mes']}</b> reparación(es) "
                                         "(contando las que se recibieron en meses anteriores).", pg)]
        if d["por_estado"]:
            hist += [Spacer(1, 6), KeepTogether([Paragraph("Dónde están hoy las recibidas en el mes:", pb), barras_h(d["por_estado"], W)])]

        # 2. Equipos del mes
        hist.append(Paragraph("2. Equipos del mes: recibidos, resueltos y tiempo de solución", h2))
        filas = [[x["nombre"], x["recibidas"], x["resueltas"], x["garantia"], (f"{x['dias_prom']} días" if x["dias_prom"] is not None else "—"),
                  _m(x["ingreso"]), _m(x["gasto"])] for x in d["por_tipo"]]
        tot = ["Total", d["recibidas"], d["resueltas"], d["garantia"], (f"{d['dias_prom']} días" if d["dias_prom"] is not None else "—"),
               _m(d["ingreso"]), _m(d["gasto"])]
        hist.append(tabla(["Tipo de equipo", "Recibidos", "Resueltos", "Garantía", "Tiempo prom.", "Ingreso", "Gasto"], filas,
                          [W * 0.27, W * 0.1, W * 0.1, W * 0.1, W * 0.13, W * 0.15, W * 0.15], tot, alinear_der=(1, 2, 3, 4, 5, 6)))
        hist += [Spacer(1, 6), Paragraph("Por sucursal:", pb)]
        filas = [[x["nombre"], x["recibidas"], x["resueltas"], (f"{x['dias_prom']} días" if x["dias_prom"] is not None else "—"),
                  _m(x["ingreso"]), _m(x["gasto"])] for x in d["por_sucursal"]]
        hist.append(tabla(["Sucursal", "Recibidas", "Resueltas", "Tiempo prom.", "Ingreso", "Gasto"], filas,
                          [W * 0.3, W * 0.12, W * 0.12, W * 0.14, W * 0.16, W * 0.16], alinear_der=(1, 2, 3, 4, 5)))

        # 3. Tiempo de solución
        hist.append(Paragraph("3. Tiempo de solución", h2))
        v = lambda x: f"{x} días" if x is not None else "—"
        hist.append(tarjetas([("Promedio en taller", v(d["dias_prom"]), "recepción → terminada"), ("Mediana", v(d["dias_mediana"]), "la mitad tarda menos"),
                              ("La más tardada", v(d["dias_max"]), ""), ("Promedio al cliente", v(d["dias_cliente_prom"]), "recepción → entrega")]))
        hist += [Spacer(1, 6), KeepTogether([Paragraph("Cuántas se resolvieron en cada rango de días:", pb),
                                              barras_h(d["distribucion"], W, color=HexColor("#1D1F21"), con_ceros=True)])]
        if d["pendientes_lista"]:
            filas = [[x["folio"] or "", x["equipo"] or "", x["sucursal"] or "", x["estado"], f"{x['dias']} días"] for x in d["pendientes_lista"][:20]]
            hist += [Spacer(1, 6), KeepTogether([
                Paragraph(f"Pendientes del mes ({len(d['pendientes_lista'])}), de la más antigua a la más nueva:", pb),
                tabla(["Folio", "Equipo", "Sucursal", "Estado", "Abierta"], filas, [W * 0.12, W * 0.32, W * 0.2, W * 0.22, W * 0.14], alinear_der=(4,))])]

        # 4. Gasto e ingreso
        hist.append(Paragraph("4. Gasto e ingreso del mes", h2))
        hist.append(tarjetas([("Ingreso", _m(d["ingreso"]), "cotizado a clientes (sin garantía)"),
                              ("Gasto", _m(d["gasto"]), f"garantías + paquetería ({_m(d['gasto_paqueteria'])})"),
                              ("Diferencia", _m(d["ingreso"] - d["gasto"]), "ingreso − gasto")]))
        if not d["gasto"] or d["gasto"] == d["gasto_paqueteria"]:
            hist += [Spacer(1, 4), Paragraph("Nota: las reparaciones en garantía se registran con costo $0 en la app, por eso el gasto "
                                             "solo refleja la paquetería. Si se captura el costo real de las refacciones de garantía, "
                                             "este análisis lo sumará solo.", pg)]
        top = sorted(d["por_tipo"], key=lambda x: -x["ingreso"])[:8]
        if any(x["ingreso"] for x in top):
            hist += [Spacer(1, 6), Paragraph("Ingreso por tipo de equipo:", pb), barras_h([(x["nombre"], x["ingreso"]) for x in top], W, etiqueta=lambda v: f"${v:,.0f}")]

        # desglose del año, mes por mes
        hist.append(PageBreak())
        seccion_anio(5)
        n_global = 8

    # Global
    hist.append(PageBreak())
    desde = d["global_desde"].strftime("%d/%m/%Y") if d["global_desde"] else "—"
    hist.append(Paragraph(f"{n_global}. Tipos de equipo — global (todo el historial desde {desde})", h2))
    hist.append(tarjetas([("Reparaciones", d["global_total"], "sin canceladas"), ("Ingreso total", _m(d["global_ingreso"]), ""),
                          ("Gasto total", _m(d["global_gasto"]), ""), ("Tipos de equipo", len(d["global_tipos"]), "")]))
    hist += [Spacer(1, 6), barras_h([(x["nombre"], x["recibidas"]) for x in d["global_tipos"]], W, color=ROJO)]
    filas = [[x["nombre"], x["recibidas"], f"{round(100 * x['recibidas'] / d['global_total'])}%" if d["global_total"] else "",
              x["garantia"], (f"{x['dias_prom']} días" if x["dias_prom"] is not None else "—"), _m(x["ingreso"]), _m(x["gasto"])]
             for x in d["global_tipos"]]
    hist.append(tabla(["Tipo de equipo", "Cantidad", "% del total", "Garantía", "Tiempo prom.", "Ingreso", "Gasto"], filas,
                      [W * 0.26, W * 0.12, W * 0.1, W * 0.1, W * 0.12, W * 0.15, W * 0.15], alinear_der=(1, 2, 3, 4, 5, 6)))
    if d["global_meses"]:
        dr = Drawing(W, 150)
        ch = VerticalBarChart()
        ch.x, ch.y, ch.width, ch.height = 30, 20, W - 40, 115
        ch.data = [[n for _, n in d["global_meses"]]]
        ch.categoryAxis.categoryNames = [f"{MESES[int(k[5:]) - 1][:3]} {k[2:4]}" for k, _ in d["global_meses"]]
        ch.categoryAxis.labels.fontSize = 7; ch.valueAxis.labels.fontSize = 7; ch.valueAxis.valueMin = 0
        ch.bars[0].fillColor = ROJO; ch.bars[0].strokeColor = None
        ch.barLabelFormat = "%d"; ch.barLabels.fontSize = 7; ch.barLabels.nudge = 6
        dr.add(ch)
        hist += [Spacer(1, 8), KeepTogether([Paragraph("Reparaciones recibidas por mes:", pb), dr])]
    if d["global_marcas"]:
        hist += [Spacer(1, 6), KeepTogether([Paragraph("Marcas más reparadas:", pb), barras_h(d["global_marcas"], W, color=HexColor("#1D1F21"))])]

    hist += [Spacer(1, 10), Paragraph(
        "<b>Cómo se calcula:</b> del mes (o del año) = fecha de recepción en el mes (las canceladas no cuentan). Resuelta = terminada en taller o "
        "en un paso posterior (calidad, envío, traslado, lista para entrega o entregada). Tiempo de solución = días de la recepción a la "
        "firma de «terminado en taller» (o a la entrega si no tiene esa firma). Ingreso = refacciones y servicio cotizados en reparaciones "
        "que no son garantía (sin las que el cliente no autorizó); es lo registrado en la app, no lo cobrado en caja. Gasto = refacciones y "
        "servicio de reparaciones en garantía más la paquetería. El tipo de equipo se agrupa por lo que se escribió en «equipo» y «modelo» "
        "(p. ej. «PIEZA ALTA», «PZA DE ALTA» y «TURBINA» cuentan como pieza de alta velocidad).", pg)]

    def pie(c, dd):
        c.setFont("Helvetica", 7); c.setFillColor(GRIS)
        c.drawString(36, 16, f"Análisis de reparaciones · {d['mes_txt']}")
        c.drawRightString(letter[0] - 36, 16, f"Página {dd.page}")
    doc.build(hist, onFirstPage=pie, onLaterPages=pie)
    return buf.getvalue()
