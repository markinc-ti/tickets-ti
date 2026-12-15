"""PDF del reporte de checadas de UN empleado (RH → Asistencia → Por empleado).

Resumen arriba y la tabla día por día con todas sus checadas (hora, qué fue y en qué
checador), horario del día, comida, horas, estatus y justificación.
"""
import io
import os

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROJO = HexColor("#D8192F")
TINTA = HexColor("#1D1F21")
GRIS = HexColor("#6B6F76")
LINEA = HexColor("#D9DBDF")
COLORES = {"retardo": "#FFF2CC", "falta": "#F8CBAD", "justificada": "#DDEBF7", "sin_salida": "#FCE4D6",
           "sin_conexion": "#E2E2E2", "descanso": "#F4F4F5", "dia_no_laboral": "#F4F4F5"}


def _fecha(f):
    meses = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
    a, m, d = f[:10].split("-")
    return f"{int(d)}/{meses[int(m) - 1]}/{a}"


def generar(emp: dict, desde, hasta, empresa: str = "", logo: str = None, texto_horario=None) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(letter), leftMargin=24, rightMargin=24, topMargin=22, bottomMargin=22,
                            title=f"Checadas {emp.get('nombre') or ''}")
    p = ParagraphStyle("p", fontName="Helvetica", fontSize=7.5, leading=9, textColor=TINTA)
    pb = ParagraphStyle("pb", parent=p, fontName="Helvetica-Bold")
    tit = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=14, leading=17, textColor=TINTA)
    sub = ParagraphStyle("s", fontName="Helvetica", fontSize=8.5, leading=11, textColor=GRIS)
    r, h = emp["resumen"], emp["horario"]
    hist = []

    cab = [[Image(logo, width=78, height=26) if logo and os.path.exists(logo) else "",
            [Paragraph("Reporte de checadas", tit),
             Paragraph(f"{empresa} · Del {_fecha(desde.isoformat())} al {_fecha(hasta.isoformat())}", sub)]]]
    t = Table(cab, colWidths=[90, None])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    hist += [t, Spacer(1, 6)]

    horario = texto_horario(h) if texto_horario else ""
    datos = [[Paragraph(f"<b>{emp.get('nombre') or ''}</b>", ParagraphStyle("n", parent=p, fontSize=10, leading=12)),
              Paragraph(f"No. {emp.get('numero_empleado') or '—'} · {emp.get('sucursal') or 'Sin sucursal'}"
                        f"{' · Practicante' if emp.get('practicante') else ''}", p),
              Paragraph(f"Horario: {horario} · tolerancia {h.get('tolerancia_min', 0)} min · comida {h.get('comida_min', 0)} min", p)]]
    t = Table(datos, colWidths=[200, 190, None])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), HexColor("#F2F3F5")), ("BOX", (0, 0), (-1, -1), 0.5, LINEA),
                           ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    hist += [t, Spacer(1, 6)]

    puntual = sum(1 for d in emp["dias"] if d.get("estatus") == "puntual")
    cifras = [("Laborables", r.get("dias_laborables", 0)), ("Checó", r.get("dias_trabajados", 0)), ("Puntual", puntual),
              ("Retardos", f"{r.get('retardos', 0)} ({r.get('minutos_retardo', 0)} min)"), ("Faltas", r.get("faltas", 0)),
              ("Justificadas", r.get("justificadas", 0)), ("Sin salida", r.get("sin_salida", 0)),
              ("Comida excedida", f"{r.get('comidas_excedidas', 0)} ({r.get('minutos_comida_excedida', 0)} min)"),
              ("Horas trabajadas", r.get("horas_trabajadas", "0:00")), ("Promedio/día", r.get("promedio_diario", "0:00"))]
    t = Table([[Paragraph(k, ParagraphStyle("k", parent=p, fontSize=6.5, textColor=GRIS)) for k, _ in cifras],
               [Paragraph(f"<b>{v}</b>", ParagraphStyle("v", parent=p, fontSize=9.5, leading=11)) for _, v in cifras]])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, LINEA), ("INNERGRID", (0, 0), (-1, -1), 0.3, LINEA),
                           ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    hist += [t, Spacer(1, 8)]

    enc = ["Fecha", "Día", "Horario", "Checadas (hora · qué · checador)", "Comida", "Horas", "Estatus", "Retardo", "Motivo / notas"]
    filas = [[Paragraph(f"<font color='white'><b>{x}</b></font>", p) for x in enc]]
    estilos = [("BACKGROUND", (0, 0), (-1, 0), ROJO), ("GRID", (0, 0), (-1, -1), 0.3, LINEA),
               ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]
    for i, d in enumerate(emp["dias"], start=1):
        chk = "<br/>".join(f"<b>{x['hora'][:5]}</b> {x['que']}{' · ' + x['checador'] if x['checador'] else ''}"
                           for x in d.get("checadas_det") or []) or "—"
        com = ""
        if d.get("comida"):
            com = f"{d['comida']} min" + (f" (+{d['comida_excedida']})" if d.get("comida_excedida") else "")
        notas = [d.get("motivo") or ""]
        if d.get("rotacion"):
            notas.append(f"Checó en {d['rotacion']}")
        if d.get("turno"):
            notas.append(f"Turno {d['turno']}")
        filas.append([Paragraph(_fecha(d["fecha"]), p), Paragraph(d["dia"], p),
                      Paragraph(d.get("horario_dia") or ("Descanso" if not d.get("laborable") else ""), p),
                      Paragraph(chk, p), Paragraph(com, p),
                      Paragraph(f"{d['minutos'] // 60}:{d['minutos'] % 60:02d}" if d.get("minutos") else "", p),
                      Paragraph(d.get("estatus_txt") or "", pb),
                      Paragraph(f"{d['minutos_retardo']} min" if d.get("minutos_retardo") else "", p),
                      Paragraph(" · ".join(x for x in notas if x), p)])
        color = COLORES.get(d.get("estatus"))
        if color:
            estilos.append(("BACKGROUND", (0, i), (-1, i), HexColor(color)))
    t = Table(filas, colWidths=[52, 30, 62, 206, 48, 36, 70, 42, None], repeatRows=1)
    t.setStyle(TableStyle(estilos))
    hist.append(t)

    def pie(c, d):
        c.setFont("Helvetica", 7)
        c.setFillColor(GRIS)
        c.drawRightString(d.pagesize[0] - 24, 12, f"Página {d.page}")
        c.drawString(24, 12, f"{emp.get('nombre') or ''} · Reporte de checadas")
    doc.build(hist, onFirstPage=pie, onLaterPages=pie)
    return buf.getvalue()
