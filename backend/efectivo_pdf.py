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
    cols = [("No.", 36, "l"), ("Nombre", 178, "l"), ("Puesto", 128, "l"), ("Efectivo", 66, "r"), ("Ahorro", 60, "r"),
            ("Abono préstamo", 72, "r"), ("Neto a entregar", 78, "r"), ("Firma", 0, "l")]
    ancho_fijo = sum(w for _, w, _ in cols)
    cols[-1] = ("Firma", W - 2 * M - ancho_fijo, "l")

    def encabezado():
        x = M + _logo(c, M, H - M, logo)
        c.setFillColor(TINTA); c.setFont("Helvetica-Bold", 13)
        c.drawString(x, H - M - 12, "Pago en efectivo — quincena")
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
        vals = [f["numero"], (f["nombre"] or "")[:36], (f["puesto"] or "")[:26], _m(f["efectivo"]),
                _m(f["ahorro"]) if f["ahorro"] else "—", _m(f["abono"]) if f["abono"] else "—", _m(f["neto"]), ""]
        x = M
        for (t, w, al), v in zip(cols, vals):
            c.setFillColor(TINTA); c.setFont("Helvetica-Bold" if t == "Neto a entregar" else "Helvetica", 8.5)
            (c.drawRightString(x + w - 4, y, str(v)) if al == "r" else c.drawString(x + 4, y, str(v))); x += w
        c.setStrokeColor(LINEA); c.line(W - M - cols[-1][1] + 6, y - 3, W - M - 6, y - 3)
        y -= 22
    t = datos["totales"]
    c.setStrokeColor(TINTA); c.line(M, y + 12, W - M, y + 12)
    x = M + sum(w for _, w, _ in cols[:3])
    c.setFont("Helvetica-Bold", 9); c.setFillColor(TINTA)
    c.drawString(M + 4, y, f"Total ({len(datos['filas'])} empleados)")
    for v, (_, w, _) in zip((t["efectivo"], t["ahorro"], t["abono"], t["neto"]), cols[3:7]):
        c.drawRightString(x + w - 4, y, _m(v)); x += w
    c.setFont("Helvetica", 7.5); c.setFillColor(GRIS)
    c.drawString(M, M - 8, "Neto a entregar = efectivo − ahorro (caja de ahorro) − abono de préstamo.")
    c.showPage(); c.save()
    return buf.getvalue()


def comprobantes(datos, empresa="", logo=None):
    """Dos comprobantes por hoja carta (media carta cada uno)."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    W, H = letter
    q = datos["quincena"]
    for i, f in enumerate(datos["filas"]):
        if i and i % 2 == 0:
            c.showPage()
        top = H - 30 if i % 2 == 0 else H / 2 - 18
        M = 40
        x = M + _logo(c, M, top, logo, 28)
        c.setFillColor(TINTA); c.setFont("Helvetica-Bold", 12); c.drawString(x, top - 11, "Comprobante de pago en efectivo")
        c.setFont("Helvetica", 8.5); c.setFillColor(GRIS)
        c.drawString(x, top - 24, f"{empresa}   ·   Quincena del {_f(q['inicio'])} al {_f(q['fin'])}")
        y = top - 50
        c.setFillColor(FONDO); c.setStrokeColor(LINEA); c.roundRect(M, y - 26, W - 2 * M, 30, 5, fill=1, stroke=1)
        c.setFillColor(GRIS); c.setFont("Helvetica", 7); c.drawString(M + 10, y - 6, "EMPLEADO"); c.drawString(M + 330, y - 6, "PUESTO")
        c.setFillColor(TINTA); c.setFont("Helvetica-Bold", 10)
        c.drawString(M + 10, y - 18, f"{f['numero']} · {f['nombre']}"[:58]); c.drawString(M + 330, y - 18, (f["puesto"] or "—")[:34])
        y -= 50
        renglones = [("Pago en efectivo de la quincena", f["efectivo"], False)]
        if f["ahorro"]:
            renglones.append(("Descuento: caja de ahorro", -f["ahorro"], False))
        if f["abono"]:
            renglones.append(("Descuento: abono a préstamo (acordado con RH)", -f["abono"], False))
        renglones.append(("NETO RECIBIDO EN EFECTIVO", f["neto"], True))
        ancho = 330
        for t, v, fuerte in renglones:
            if fuerte:
                c.setFillColor(ROJO); c.roundRect(M, y - 7, ancho, 20, 4, fill=1, stroke=0); c.setFillColor(white)
                c.setFont("Helvetica-Bold", 10)
            else:
                c.setFillColor(TINTA); c.setFont("Helvetica", 9.5)
                c.setStrokeColor(LINEA); c.line(M, y - 7, M + ancho, y - 7)
            c.drawString(M + 8, y, t); c.drawRightString(M + ancho - 8, y, _m(v) if v >= 0 else f"−{_m(-v)}")
            y -= 24
        if f.get("prestamo_restante") is not None:
            c.setFillColor(GRIS); c.setFont("Helvetica", 8)
            c.drawString(M, y, f"Préstamo: después de este abono te quedan {_m(f['prestamo_restante'])} por pagar.")
            y -= 12
        if f.get("nota"):
            c.setFillColor(GRIS); c.setFont("Helvetica-Oblique", 8); c.drawString(M, y, f"Nota: {f['nota']}"[:110])
        fx = W - M - 170
        c.setStrokeColor(TINTA); c.line(fx, top - 160, W - M, top - 160)
        c.setFillColor(GRIS); c.setFont("Helvetica", 7.5)
        c.drawCentredString(fx + 85, top - 170, "Recibí de conformidad")
        c.drawCentredString(fx + 85, top - 180, f["nombre"][:40])
        if i % 2 == 0:
            c.setStrokeColor(LINEA); c.setDash(3, 3); c.line(20, H / 2, W - 20, H / 2); c.setDash()
    if not datos["filas"]:
        c.setFont("Helvetica", 11); c.drawString(40, H - 60, "No hay pagos en efectivo en esta quincena.")
    c.showPage(); c.save()
    return buf.getvalue()
