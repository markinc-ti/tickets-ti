"""Calendario de ausencias de RH: junta vacaciones, incidencias y lo que marcó el checador
(faltas, retardos, días sin checada de salida) y arma el Excel por día, periodo o mes.

Cada evento es un dict con:
  categoria: vacaciones | incidencia | falta | retardo | sin_salida
  persona, numero_empleado, sucursal, usuario_id
  tipo, estado, detalle, horas, minutos
  fecha_inicio, fecha_fin (AAAA-MM-DD) y, si se conoce, dias_lista (solo los días que cuentan)
"""
import io
from datetime import date, timedelta

CATEGORIAS = {
    "falta": "Falta",
    "retardo": "Retardo",
    "sin_salida": "Sin checada de salida",
    "vacaciones": "Vacaciones",
    "incidencia": "Incidencia",
}

# Estados que ya no cuentan como ausencia.
ESTADOS_FUERA = {"rechazada", "rechazado", "cancelada", "cancelado"}

NOMBRES_TIPO_INCIDENCIA = {
    "permiso_horas": "Permiso por horas", "dia_libre_sin_goce": "Día libre sin goce de sueldo",
    "enfermedad": "Falta por enfermedad", "lesion": "Lesión", "embarazo": "Embarazo",
    "accidente": "Accidente", "incapacidad": "Incapacidad IMSS", "otro": "Otro",
}

NOMBRES_ESTADO = {
    "propuesta_empleado": "Propuesta del empleado", "pendiente_encargado": "Por aceptar (encargado)",
    "pendiente": "Pendiente", "aprobada": "Aprobada", "rechazada": "Rechazada", "pagada": "Pagada",
    "cancelada": "Cancelada", "sin_justificar": "Sin justificar", "A": "Autorizada (Microsip)",
}

DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]


def _a_fecha(valor):
    try:
        return date.fromisoformat(str(valor)[:10])
    except (TypeError, ValueError):
        return None


def dias_del_evento(e, desde: date, hasta: date):
    """Los días (date) en que el evento cuenta, recortados al rango."""
    if e.get("dias_lista"):
        dias = [_a_fecha(x) for x in e["dias_lista"]]
        return sorted(d for d in dias if d and desde <= d <= hasta)
    a = _a_fecha(e.get("fecha_inicio"))
    if not a:
        return []
    b = _a_fecha(e.get("fecha_fin")) or a
    if b < a:
        b = a
    d, fin, r = max(a, desde), min(b, hasta), []
    while d <= fin:
        r.append(d)
        d += timedelta(days=1)
    return r


def cuenta(e):
    return (e.get("estado") or "") not in ESTADOS_FUERA


def renglones(eventos, desde: date, hasta: date):
    """Un renglón por persona y día."""
    filas = []
    for e in eventos:
        if not cuenta(e):
            continue
        for d in dias_del_evento(e, desde, hasta):
            filas.append({"fecha": d, **e})
    orden = {"falta": 0, "incidencia": 1, "vacaciones": 2, "retardo": 3, "sin_salida": 4}
    filas.sort(key=lambda f: (f["fecha"], orden.get(f["categoria"], 9), (f.get("persona") or "").lower()))
    return filas


def excel(eventos, desde: date, hasta: date, empresa: str, por: str = "periodo", avisos=None) -> bytes:
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    filas = renglones(eventos, desde, hasta)
    libro = openpyxl.Workbook()
    arial = Font(name="Arial", size=10)
    negrita = Font(name="Arial", size=10, bold=True)
    titulo_f = Font(name="Arial", size=14, bold=True)
    enc_f = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    enc_fill = PatternFill("solid", fgColor="3A3A3A")
    borde = Border(*(Side(style="thin", color="D9D9D9"),) * 4)
    colores = {"falta": "F8CBAD", "retardo": "FFF2CC", "sin_salida": "FCE4D6", "vacaciones": "E2F0D9", "incidencia": "DDEBF7"}
    rango_txt = desde.isoformat() if desde == hasta else f"{desde.isoformat()} al {hasta.isoformat()}"
    titulo_por = {"dia": "del día", "mes": "del mes", "periodo": "del periodo"}.get(por, "del periodo")

    def encabezado(ws, fila, columnas, anchos):
        for i, (c, w) in enumerate(zip(columnas, anchos), 1):
            x = ws.cell(row=fila, column=i, value=c)
            x.font, x.fill, x.border = enc_f, enc_fill, borde
            x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.row_dimensions[fila].height = 30

    def cabecera(ws, texto):
        ws["A1"] = f"{empresa} — {texto} {titulo_por}: {rango_txt}".strip(" —")
        ws["A1"].font = titulo_f
        ws["A2"] = "Faltas y retardos salen del checador; vacaciones de Microsip y de la app; incidencias de RH (sin rechazadas ni canceladas)."
        ws["A2"].font = Font(name="Arial", size=9, italic=True, color="666666")

    # ---------- Detalle ----------
    ws = libro.active
    ws.title = "Detalle"
    cabecera(ws, "Faltas e incidencias")
    cols = ["Fecha", "Día", "Persona", "No. empleado", "Sucursal", "Categoría", "Tipo", "Estado",
            "Min. retardo", "Horas", "Detalle"]
    encabezado(ws, 4, cols, [12, 11, 32, 12, 18, 20, 30, 20, 11, 8, 50])
    r = 5
    for f in filas:
        valores = [f["fecha"], DIAS_SEMANA[f["fecha"].weekday()], f.get("persona") or "—", f.get("numero_empleado") or "",
                   f.get("sucursal") or "", CATEGORIAS.get(f["categoria"], f["categoria"]), f.get("tipo") or "",
                   NOMBRES_ESTADO.get(f.get("estado") or "", f.get("estado") or ""),
                   f.get("minutos") or None, f.get("horas") or None, f.get("detalle") or ""]
        relleno = PatternFill("solid", fgColor=colores.get(f["categoria"], "FFFFFF"))
        for i, v in enumerate(valores, 1):
            c = ws.cell(row=r, column=i, value=v)
            c.font, c.border = arial, borde
            if i == 6:
                c.fill = relleno
        ws.cell(row=r, column=1).number_format = "dd/mm/yyyy"
        r += 1
    ultima = max(r - 1, 5)
    if not filas:
        ws.cell(row=5, column=1, value="Sin faltas, retardos, vacaciones ni incidencias en este rango.").font = arial
    ws.freeze_panes = "A5"
    ws.auto_filter.ref = f"A4:K{ultima}"
    rng = lambda col: f"Detalle!${col}$5:${col}${ultima}"

    # ---------- Resumen por persona ----------
    wr = libro.create_sheet("Resumen por persona")
    cabecera(wr, "Resumen por persona")
    cols_r = ["Persona", "No. empleado", "Sucursal", "Faltas", "Retardos", "Min. de retardo", "Sin checada de salida",
              "Días de vacaciones", "Días con incidencia", "Horas de permiso"]
    encabezado(wr, 4, cols_r, [32, 12, 18, 9, 10, 12, 12, 12, 12, 11])
    personas = {}
    for f in filas:
        clave = f.get("persona") or "—"
        personas.setdefault(clave, (f.get("numero_empleado") or "", f.get("sucursal") or ""))
    r = 5
    for nombre in sorted(personas, key=lambda x: x.lower()):
        num, suc = personas[nombre]
        a = f"$A{r}"
        formulas = [
            nombre, num, suc,
            f'=COUNTIFS({rng("C")},{a},{rng("F")},"Falta")',
            f'=COUNTIFS({rng("C")},{a},{rng("F")},"Retardo")',
            f'=SUMIFS({rng("I")},{rng("C")},{a},{rng("F")},"Retardo")',
            f'=COUNTIFS({rng("C")},{a},{rng("F")},"Sin checada de salida")',
            f'=COUNTIFS({rng("C")},{a},{rng("F")},"Vacaciones")',
            f'=COUNTIFS({rng("C")},{a},{rng("F")},"Incidencia")',
            f'=SUMIFS({rng("J")},{rng("C")},{a},{rng("F")},"Incidencia")',
        ]
        for i, v in enumerate(formulas, 1):
            c = wr.cell(row=r, column=i, value=v)
            c.font, c.border = arial, borde
        r += 1
    if personas:
        wr.cell(row=r, column=1, value="Total").font = negrita
        for i in range(4, 11):
            col = get_column_letter(i)
            c = wr.cell(row=r, column=i, value=f"=SUM({col}5:{col}{r - 1})")
            c.font, c.border = negrita, borde
    else:
        wr.cell(row=5, column=1, value="Sin registros en este rango.").font = arial
    wr.freeze_panes = "B5"

    # ---------- Por día ----------
    if desde != hasta:
        wd = libro.create_sheet("Por día")
        cabecera(wd, "Totales por día")
        cols_d = ["Fecha", "Día", "Faltas", "Retardos", "Sin checada de salida", "Vacaciones", "Incidencias"]
        encabezado(wd, 4, cols_d, [12, 11, 9, 10, 12, 11, 11])
        cats = ["Falta", "Retardo", "Sin checada de salida", "Vacaciones", "Incidencia"]
        d, r = desde, 5
        while d <= hasta:
            wd.cell(row=r, column=1, value=d).number_format = "dd/mm/yyyy"
            wd.cell(row=r, column=2, value=DIAS_SEMANA[d.weekday()])
            for i, cat in enumerate(cats, 3):
                wd.cell(row=r, column=i, value=f'=COUNTIFS({rng("A")},$A{r},{rng("F")},"{cat}")')
            for i in range(1, 8):
                wd.cell(row=r, column=i).font = arial
                wd.cell(row=r, column=i).border = borde
            if d.weekday() == 6:
                for i in range(1, 8):
                    wd.cell(row=r, column=i).fill = PatternFill("solid", fgColor="F2F2F2")
            d += timedelta(days=1)
            r += 1
        wd.cell(row=r, column=1, value="Total").font = negrita
        for i in range(3, 8):
            col = get_column_letter(i)
            c = wd.cell(row=r, column=i, value=f"=SUM({col}5:{col}{r - 1})")
            c.font, c.border = negrita, borde
        wd.freeze_panes = "C5"

    if avisos:
        wa = libro.create_sheet("Avisos")
        wa["A1"] = "Avisos al generar este Excel"
        wa["A1"].font = negrita
        for i, t in enumerate(avisos, 3):
            wa.cell(row=i, column=1, value=t).font = arial
        wa.column_dimensions["A"].width = 110

    try:
        libro.calculation.fullCalcOnLoad = True  # Excel calcula los totales al abrirlo
    except Exception:
        pass
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def _resumen_por_persona(filas):
    r = {}
    for f in filas:
        p = r.setdefault(f.get("persona") or "—", {"numero": f.get("numero_empleado") or "", "sucursal": f.get("sucursal") or "",
                                                   "falta": 0, "retardo": 0, "min": 0, "sin_salida": 0, "vacaciones": 0,
                                                   "incidencia": 0, "horas": 0.0})
        cat = f["categoria"]
        if cat in p:
            p[cat] += 1
        if cat == "retardo":
            p["min"] += int(f.get("minutos") or 0)
        if cat == "incidencia" and f.get("horas"):
            p["horas"] += float(f.get("horas") or 0)
    return r


def pdf(eventos, desde: date, hasta: date, empresa: dict, por: str = "periodo", avisos=None) -> bytes:
    """PDF para mandar por WhatsApp: totales, resumen por persona y el detalle día por día."""
    import base64
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import landscape, letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    empresa = empresa or {}
    acento = colors.HexColor("#D8192F")
    try:
        if (empresa.get("color_acento") or "").startswith("#") and len(empresa["color_acento"]) == 7:
            acento = colors.HexColor(empresa["color_acento"])
    except Exception:
        pass
    gris = colors.HexColor("#5A5C61")
    fondo = {"falta": "#F8CBAD", "retardo": "#FFF2CC", "sin_salida": "#FCE4D6", "vacaciones": "#E2F0D9", "incidencia": "#DDEBF7"}
    meses = ["", "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
    dias_c = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]

    def fecha_larga(d):
        return f"{DIAS_SEMANA[d.weekday()].lower()} {d.day} de {meses[d.month]} de {d.year}"

    if desde == hasta:
        rango = fecha_larga(desde)
    elif por == "mes":
        rango = f"{meses[desde.month]} {desde.year}"
    else:
        rango = f"del {desde.day} de {meses[desde.month]} {desde.year} al {hasta.day} de {meses[hasta.month]} {hasta.year}"

    st = lambda tam=8, negrita=False, color=colors.black, al=0: ParagraphStyle(
        "x", fontName="Helvetica-Bold" if negrita else "Helvetica", fontSize=tam, leading=tam + 2, textColor=color, alignment=al)
    P = lambda t, **k: Paragraph(str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"), st(**k))

    filas = renglones(eventos, desde, hasta)
    tot = {k: 0 for k in CATEGORIAS}
    for f in filas:
        tot[f["categoria"]] = tot.get(f["categoria"], 0) + 1

    salida = io.BytesIO()
    doc = SimpleDocTemplate(salida, pagesize=landscape(letter), leftMargin=1.2 * cm, rightMargin=1.2 * cm,
                            topMargin=1.0 * cm, bottomMargin=1.0 * cm,
                            title=f"Faltas e incidencias {rango}", author=empresa.get("nombre") or "")
    h = []
    logo = None
    if empresa.get("logo_base64"):
        try:
            datos = empresa["logo_base64"].split(",", 1)[-1]
            logo = Image(io.BytesIO(base64.b64decode(datos)))
            esc = min(3.2 * cm / logo.imageWidth, 1.3 * cm / logo.imageHeight)
            logo.drawWidth, logo.drawHeight = logo.imageWidth * esc, logo.imageHeight * esc
        except Exception:
            logo = None
    titulo = [P("Faltas e incidencias", tam=16, negrita=True), P(rango.capitalize(), tam=11, color=gris),
              P(empresa.get("nombre") or "", tam=8, color=gris)]
    cab = Table([[logo or "", titulo]], colWidths=[3.6 * cm, None])
    cab.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, 0), 2, acento),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    h += [cab, Spacer(1, 8)]

    # Totales
    caja = [[P(f"{tot['falta']}", tam=16, negrita=True, al=1), P(f"{tot['retardo']}", tam=16, negrita=True, al=1),
             P(f"{tot['sin_salida']}", tam=16, negrita=True, al=1), P(f"{tot['vacaciones']}", tam=16, negrita=True, al=1),
             P(f"{tot['incidencia']}", tam=16, negrita=True, al=1)],
            [P("Faltas", al=1), P("Retardos", al=1), P("Sin checada de salida", al=1), P("Días de vacaciones", al=1),
             P("Días con incidencia", al=1)]]
    t = Table(caja, colWidths=[5 * cm] * 5)
    estilo = [("BOX", (i, 0), (i, 1), 0.5, colors.HexColor("#D0D0D0")) for i in range(5)]
    for i, cat in enumerate(["falta", "retardo", "sin_salida", "vacaciones", "incidencia"]):
        estilo.append(("BACKGROUND", (i, 0), (i, 1), colors.HexColor(fondo[cat])))
    t.setStyle(TableStyle(estilo + [("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    h += [t, Spacer(1, 10)]

    enc = lambda cols: [P(c, negrita=True, color=colors.white) for c in cols]
    base_estilo = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#3A3A3A")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                   ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#D9D9D9")),
                   ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]

    if not filas:
        h.append(P("Sin faltas, retardos, vacaciones ni incidencias en este rango.", tam=11))
    else:
        # Resumen por persona
        res = _resumen_por_persona(filas)
        h.append(P("Resumen por persona", tam=11, negrita=True))
        h.append(Spacer(1, 4))
        datos = [enc(["Persona", "No.", "Sucursal", "Faltas", "Retardos", "Min. retardo", "Sin salida", "Vacaciones", "Incidencias", "Horas permiso"])]
        for nombre in sorted(res, key=lambda x: (-res[x]["falta"], -res[x]["retardo"], x.lower())):
            p = res[nombre]
            datos.append([P(nombre, negrita=True), P(p["numero"]), P(p["sucursal"])] +
                         [P(v if v else "–", al=1) for v in (p["falta"], p["retardo"], p["min"], p["sin_salida"], p["vacaciones"],
                                                              p["incidencia"], round(p["horas"], 2))])
        t = Table(datos, colWidths=[5.4 * cm, 1.3 * cm, 3.6 * cm] + [2.17 * cm] * 7, repeatRows=1)
        est = list(base_estilo)
        for i, nombre in enumerate(sorted(res, key=lambda x: (-res[x]["falta"], -res[x]["retardo"], x.lower())), 1):
            if res[nombre]["falta"]:
                est.append(("BACKGROUND", (3, i), (3, i), colors.HexColor(fondo["falta"])))
        t.setStyle(TableStyle(est))
        h += [t, Spacer(1, 12)]

        # Detalle
        h.append(P("Detalle día por día", tam=11, negrita=True))
        h.append(Spacer(1, 4))
        datos = [enc(["Fecha", "Persona", "Sucursal", "Qué", "Estado", "Detalle"])]
        est = list(base_estilo)
        for i, f in enumerate(filas, 1):
            datos.append([P(f"{dias_c[f['fecha'].weekday()]} {f['fecha'].strftime('%d/%m/%Y')}"), P(f.get("persona") or "—", negrita=True),
                          P(f.get("sucursal") or ""), P(f.get("tipo") or CATEGORIAS.get(f["categoria"], "")),
                          P(NOMBRES_ESTADO.get(f.get("estado") or "", f.get("estado") or "")),
                          # Va por WhatsApp: el motivo de una incidencia no se manda (lo conocen su jefe y RH).
                          P(((f"{f['horas']} h" if f.get("horas") else "") if f["categoria"] == "incidencia"
                             else (f.get("detalle") or ""))[:220])])
            est.append(("BACKGROUND", (3, i), (3, i), colors.HexColor(fondo.get(f["categoria"], "#FFFFFF"))))
        t = Table(datos, colWidths=[2.6 * cm, 5.4 * cm, 3.6 * cm, 4.2 * cm, 3 * cm, None], repeatRows=1)
        t.setStyle(TableStyle(est))
        h.append(t)

    h.append(Spacer(1, 8))
    nota = ("Faltas y retardos salen del checador (una falta cubierta por vacaciones o una incidencia aprobada no cuenta). "
            "Sin incidencias rechazadas ni canceladas. El motivo de las incidencias no se incluye: lo conocen su jefe directo y RH.")
    h.append(P(nota, tam=7, color=gris))
    for a in avisos or []:
        h.append(P(f"Aviso: {a}", tam=7, color=acento))

    def pie(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(gris)
        canvas.drawRightString(landscape(letter)[0] - 1.2 * cm, 0.6 * cm, f"Página {d.page}")
        canvas.restoreState()

    doc.build(h, onFirstPage=pie, onLaterPages=pie)
    return salida.getvalue()
