"""PDFs del pago en efectivo: lista de la quincena (RH) y comprobantes por empleado.

El comprobante NO muestra el saldo de la caja de ahorro (eso solo lo ve RH): solo lo que se le
descontó de ahorro, el abono de su préstamo y lo que le queda por pagar del préstamo."""
import io
import os

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import landscape, letter
from reportlab.pdfgen import canvas

TINTA = HexColor("#1b1c20"); GRIS = HexColor("#5b5e66"); LINEA = HexColor("#c9ccd2"); FONDO = HexColor("#eef0f3")
ROJO = HexColor("#D8192F")
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def _f(s):
    s = (s or "")[:10]
    if len(s) != 10:
        return s
    a, m, d = s.split("-")
    return f"{int(d)}/{MESES[int(m) - 1]}/{a}"


def _m(v):
    return f"${v:,.2f}"


def _logo(c, x, y, logo, alto=30):
    if logo and os.path.exists(logo):
        try:
            c.drawImage(logo, x, y - alto, width=alto * 2.2, height=alto, preserveAspectRatio=True, mask="auto")
            return alto * 2.2 + 10
        except Exception:
            pass
    return 0


def lista(datos, empresa="", logo=None):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=landscape(letter))
    W, H = landscape(letter)
    M = 30
    q = datos["quincena"]
    cols = [("No.", 30, "l"), ("Nombre", 150, "l"), ("Puesto", 100, "l"), ("Nómina", 62, "r"), ("Efectivo", 60, "r"),
            ("Ahorro", 52, "r"), ("Préstamo", 56, "r"), ("Efectivo a entregar", 84, "r"), ("Total quincena", 66, "r"), ("Firma", 0, "l")]
    ancho_fijo = sum(w for _, w, _ in cols)
    cols[-1] = ("Firma", W - 2 * M - ancho_fijo, "l")

    def encabezado():
        x = M + _logo(c, M, H - M, logo)
        c.setFillColor(TINTA); c.setFont("Helvetica-Bold", 13)
        c.drawString(x, H - M - 12, "Pago de la quincena — nómina y efectivo")
        c.setFont("Helvetica", 9); c.setFillColor(GRIS)
        c.drawString(x, H - M - 26, f"{empresa}   ·   Del {_f(q['inicio'])} al {_f(q['fin'])}"
                                    + ("   ·   CERRADA" if q.get("cerrada") else "   ·   borrador (sin cerrar)"))
        y = H - M - 50
        c.setFillColor(TINTA); c.rect(M, y - 4, W - 2 * M, 16, fill=1, stroke=0)
        c.setFillColor(white); c.setFont("Helvetica-Bold", 8)
        x = M
        for t, w, al in cols:
            (c.drawRightString(x + w - 4, y + 1, t) if al == "r" else c.drawString(x + 4, y + 1, t)); x += w
        return y - 22

    y = encabezado()
    for i, f in enumerate(datos["filas"]):
        if y < M + 60:
            c.showPage(); y = encabezado()
        if i % 2:
            c.setFillColor(FONDO); c.rect(M, y - 8, W - 2 * M, 22, fill=1, stroke=0)
        nom = f.get("nomina")
        vals = [f["numero"], (f["nombre"] or "")[:30], (f["puesto"] or "")[:20], _m(nom) if nom is not None else ("Sin nómina" if f.get("sin_nomina") else "—"), _m(f["efectivo"]),
                _m(f["ahorro"]) if f["ahorro"] else "—", _m(f["abono"]) if f["abono"] else "—", _m(f["neto"]),
                _m((nom or 0) + f["neto"]), ""]
        x = M
        for (t, w, al), v in zip(cols, vals):
            c.setFillColor(TINTA); c.setFont("Helvetica-Bold" if t in ("Efectivo a entregar", "Total quincena") else "Helvetica", 8.2)
            (c.drawRightString(x + w - 4, y, str(v)) if al == "r" else c.drawString(x + 4, y, str(v))); x += w
        c.setStrokeColor(LINEA); c.line(W - M - cols[-1][1] + 6, y - 3, W - M - 6, y - 3)
        y -= 22
    t = datos["totales"]
    c.setStrokeColor(TINTA); c.line(M, y + 12, W - M, y + 12)
    x = M + sum(w for _, w, _ in cols[:3])
    c.setFont("Helvetica-Bold", 9); c.setFillColor(TINTA)
    c.drawString(M + 4, y, f"Total ({len(datos['filas'])} empleados)")
    tot_nom = round(sum(f.get("nomina") or 0 for f in datos["filas"]), 2)
    for v, (_, w, _) in zip((tot_nom, t["efectivo"], t["ahorro"], t["abono"], t["neto"], round(tot_nom + t["neto"], 2)), cols[3:9]):
        c.drawRightString(x + w - 4, y, _m(v)); x += w
    c.setFont("Helvetica", 7.5); c.setFillColor(GRIS)
    c.drawString(M, M - 8, "Efectivo a entregar = efectivo − ahorro − abono de préstamo.   Total quincena = nómina depositada + efectivo a entregar.")
    c.showPage(); c.save()
    return buf.getvalue()


_MESES_LARGO = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE",
                "NOVIEMBRE", "DICIEMBRE"]
AZUL = HexColor("#0B2A55"); AZUL_CLARO = HexColor("#DCE9F5")


def _periodo_txt(q):
    """Q23 DEL 1 AL 15 DE DICIEMBRE 2026 (Q1 = 1–15 de enero … Q24 = 16–fin de diciembre)."""
    a, m, d = (int(x) for x in q["inicio"][:10].split("-"))
    fin = int(q["fin"][8:10])
    num = (m - 1) * 2 + (1 if d <= 15 else 2)
    return f"Q{num} DEL {d} AL {fin} DE {_MESES_LARGO[m - 1]} {a}"


def _num(v):
    v = float(v or 0)
    return f"{v:g}" if v == int(v) else f"{v:.2f}".rstrip("0").rstrip(".")


def detalle_de_fila(f):
    """El comprobante que capturó RH; si no hay, uno armado con lo de la quincena (nómina + efectivo)."""
    d = f.get("detalle")
    if d:
        return d, True
    nomina = f.get("nomina")
    d = {"transferencia": nomina or 0, "ahorro": f["ahorro"], "prestamo": f["abono"], "otros_descuentos": 0,
         "percepciones_simples": []}
    if nomina is not None:
        d["percepciones_simples"].append(("Nómina depositada", "Transferencia", nomina))
    if f.get("sin_nomina") and nomina is None:
        d["percepciones_simples"].append(("Sueldo de la quincena", "Sueldo de alta", f["efectivo"]))
    elif f["efectivo"]:
        d["percepciones_simples"].append(("Pago en efectivo", "", f["efectivo"]))
    d["total_percepciones"] = round(sum(x[2] for x in d["percepciones_simples"]), 2)
    d["total_deducciones"] = round(f["ahorro"] + f["abono"], 2)
    d["neto"] = round(d["total_percepciones"] - d["total_deducciones"], 2)
    d["efectivo"] = f["neto"]
    d["observacion"] = f.get("nota")
    return d, False


def comprobantes(datos, empresa="", logo=None, uno=False):
    """Comprobante detallado de pago de nómina (formato de RH, dic 2026), uno por hoja:
    1. datos, 2. incidencias y días, 3. percepciones, 4. deducciones y forma de pago, total neto.
    Informativo: NO es comprobante fiscal. No muestra el saldo de la caja de ahorro."""
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=42, rightMargin=42, topMargin=34, bottomMargin=30,
                            title="Comprobante de pago")
    p = ParagraphStyle("p", fontName="Helvetica", fontSize=8.5, leading=10.5, textColor=TINTA)
    pb = ParagraphStyle("pb", parent=p, fontName="Helvetica-Bold")
    pw = ParagraphStyle("pw", parent=pb, textColor=white, alignment=1)
    tit = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=AZUL, alignment=1)
    cen = ParagraphStyle("c", parent=p, alignment=1, fontSize=8.5)
    sec = ParagraphStyle("s", fontName="Helvetica-Bold", fontSize=9.5, textColor=AZUL)
    q = datos["quincena"]
    W = letter[0] - 84
    hist = []

    def seccion(txt):
        t = Table([[Paragraph(txt, sec)]], colWidths=[W], rowHeights=[20])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), AZUL_CLARO), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                               ("LEFTPADDING", (0, 0), (-1, -1), 6)]))
        return [Spacer(1, 8), t, Spacer(1, 6)]

    def dos_col(filas, ancho=0.5):
        t = Table([[Paragraph(a, pb), Paragraph(b, p)] for a, b in filas], colWidths=[W * ancho, W * (1 - ancho)])
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.6, TINTA), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                               ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        return t

    for i, f in enumerate(datos["filas"]):
        if i:
            hist.append(PageBreak())
        d, capturado = detalle_de_fila(f)
        if logo and os.path.exists(logo):
            from reportlab.platypus import Image
            img = Image(logo, width=70, height=26); img.hAlign = "LEFT"
            hist.append(img)
        hist += [Paragraph("COMPROBANTE DETALLADO DE PAGO DE NÓMINA", tit), Spacer(1, 4),
                 Paragraph(f"<i>{(empresa or '').upper()}  Periodo de pago: quincenal</i>", cen), Spacer(1, 3),
                 Paragraph(f"Periodo de pago {_periodo_txt(q)}", cen)]

        hist += seccion("1. DATOS DEL COLABORADOR(A)")
        filas = [("Nombre", f["nombre"]), ("No. de empleado", str(f["numero"])),
                 ("Sucursal / área", d.get("sucursal") or f.get("sucursal") or ""), ("Puesto", f.get("puesto") or "")]
        if d.get("sueldo_diario"):
            filas.append(("Sueldo diario", _m(d["sueldo_diario"])))
        hist.append(dos_col(filas))

        if capturado:
            hist += seccion("2. INCIDENCIAS Y DÍAS")
            filas = [("Días de nómina", _num(d.get("dias_nomina"))),
                     ("Ausentismos", d.get("ausentismos") or "No reportados"),
                     ("Días reales trabajados", _num(d.get("dias_trabajados"))),
                     ("Días de vacaciones", f"{float(d.get('dias_vacaciones') or 0):.2f}")]
            if d.get("observacion"):
                filas.append(("Observaciones", d["observacion"]))
            hist.append(dos_col(filas))

        n = 3 if capturado else 2
        hist += seccion(f"{n}. PERCEPCIONES")
        enc = [Paragraph("Concepto", pw), Paragraph("Base / detalle", pw), Paragraph("Importe", pw)]
        renglones = []
        if capturado:
            sd = d.get("sueldo_diario") or 0
            renglones = [("Sueldo por días reales trabajados", f"{_num(d.get('dias_trabajados'))} días × {_m(sd)}", d.get("sueldo")),
                         ("Pago de vacaciones", f"{_num(d.get('dias_vacaciones'))} días × {_m(sd)}", d.get("vacaciones")),
                         ("Prima vacacional", f"{_m(sd)} × 25% × {_num(d.get('dias_vacaciones'))} días", d.get("prima_vacacional")),
                         ("Compensación extraordinaria", d.get("compensacion_detalle") or "Importe informado", d.get("compensacion")),
                         ("Comisiones", d.get("comisiones_detalle") or "", d.get("comisiones"))]
            if d.get("otra_percepcion"):
                renglones.append((d.get("otra_percepcion_concepto") or "Otra percepción", "", d.get("otra_percepcion")))
        else:
            renglones = d["percepciones_simples"]
        filas = [enc] + [[Paragraph(a, p), Paragraph(b or "", p), Paragraph(_m(v) if v else "", ParagraphStyle("r", parent=p, alignment=2))]
                         for a, b, v in renglones]
        filas.append([Paragraph("TOTAL PERCEPCIONES", pb), "", Paragraph(_m(d["total_percepciones"]), ParagraphStyle("rb", parent=pb, alignment=2))])
        t = Table(filas, colWidths=[W * 0.34, W * 0.33, W * 0.33])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), AZUL), ("GRID", (0, 0), (-1, -1), 0.6, TINTA),
                               ("BACKGROUND", (0, -1), (-1, -1), AZUL_CLARO), ("TOPPADDING", (0, 0), (-1, -1), 2),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        hist.append(t)

        hist += seccion(f"{n + 1}. DEDUCCIONES Y FORMA DE PAGO")
        der = ParagraphStyle("d", parent=p, alignment=2)
        filas = [("Aportación a caja de ahorro", d.get("ahorro")), ("Descuento de préstamos", d.get("prestamo")),
                 (("Otros descuentos" + (f" ({d['otros_descuentos_concepto']})" if d.get("otros_descuentos_concepto") else "")),
                  d.get("otros_descuentos"))]
        cuerpo = [[Paragraph(a, p), Paragraph(_m(v or 0), der)] for a, v in filas]
        cuerpo.append([Paragraph("TOTAL DEDUCCIONES", pb), Paragraph(_m(d["total_deducciones"]), ParagraphStyle("db", parent=pb, alignment=2))])
        cuerpo.append([Paragraph("Transferencia", p), Paragraph(_m(d.get("transferencia") or 0), der)])
        cuerpo.append([Paragraph("Efectivo", p), Paragraph(_m(d.get("efectivo") or 0), der)])
        t = Table(cuerpo, colWidths=[W * 0.5, W * 0.5])
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.6, TINTA), ("BACKGROUND", (0, 3), (-1, 3), AZUL_CLARO),
                               ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        hist.append(t)
        tot = ParagraphStyle("tot", fontName="Helvetica-Bold", fontSize=13, textColor=white, alignment=1)
        t = Table([[Paragraph("TOTAL NETO A PAGAR", tot), Paragraph(_m(d["neto"]), ParagraphStyle("tot2", parent=tot, fontSize=16))]],
                  colWidths=[W * 0.5, W * 0.5], rowHeights=[30])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), AZUL), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                               ("LINEAFTER", (0, 0), (0, 0), 1, white)]))
        hist.append(t)
        notas = []
        if f.get("prestamo_restante") is not None and (d.get("prestamo") or f.get("abono")):
            notas.append(f"Préstamo: después de este abono quedan {_m(f['prestamo_restante'])} por pagar.")
        if not capturado and d.get("observacion"):
            notas.append(f"Nota: {d['observacion']}")
        for x in notas:
            hist += [Spacer(1, 4), Paragraph(x, p)]
        hist += [Spacer(1, 6), Paragraph("• Este documento es un desglose informativo elaborado con los datos proporcionados; "
                                         "<font color='#D8192F'><b>NO ES UN COMPROBANTE FISCAL.</b></font>", p)]
        firma = Table([["", ""], ["", Paragraph("Recibí de conformidad<br/>" + (f["nombre"] or "")[:50], cen)]],
                      colWidths=[W * 0.5, W * 0.5], rowHeights=[38, 24])
        firma.setStyle(TableStyle([("LINEBELOW", (1, 0), (1, 0), 0.8, TINTA)]))
        hist.append(firma)
    if not datos["filas"]:
        hist.append(Paragraph("No hay pagos en esta quincena.", p))
    doc.build(hist)
    return buf.getvalue()
