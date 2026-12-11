"""Recibo de nómina impreso (representación impresa del CFDI de nómina 1.2),
con el mismo contenido que el recibo que imprime Microsip Nómina."""
import io
import os
import re

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import letter
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

GRIS = HexColor("#5b5e66"); LINEA = HexColor("#c9ccd2"); FONDO = HexColor("#eef0f3"); TINTA = HexColor("#1b1c20")
ROJO = HexColor("#D8192F")
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]


def _fecha(s):
    s = (s or "")[:10]
    if len(s) != 10:
        return s
    a, m, d = s.split("-")
    return f"{int(d):02d}/{MESES[int(m) - 1][:3]}/{a}"


def _antig(v):
    """P101W -> 101 semanas; P1Y2M3D -> 1 año 2 meses 3 días (formato del SAT)."""
    m = re.fullmatch(r"P(\d+)W", v or "")
    if m:
        return f"{int(m.group(1))} semanas"
    m = re.fullmatch(r"P(?:(\d+)Y)?(?:(\d+)M)?(?:(\d+)D)?", v or "")
    if not m or not any(m.groups()):
        return v or ""
    nombres = (("año", "años"), ("mes", "meses"), ("día", "días"))
    return " ".join(f"{int(n)} {nombres[i][int(n) != 1]}" for i, n in enumerate(m.groups()) if n and int(n))


def _m(v):
    return f"${v:,.2f}"


_U = ["", "UN", "DOS", "TRES", "CUATRO", "CINCO", "SEIS", "SIETE", "OCHO", "NUEVE", "DIEZ", "ONCE", "DOCE", "TRECE",
      "CATORCE", "QUINCE", "DIECISÉIS", "DIECISIETE", "DIECIOCHO", "DIECINUEVE", "VEINTE", "VEINTIUN", "VEINTIDÓS",
      "VEINTITRÉS", "VEINTICUATRO", "VEINTICINCO", "VEINTISÉIS", "VEINTISIETE", "VEINTIOCHO", "VEINTINUEVE"]
_D = ["", "", "", "TREINTA", "CUARENTA", "CINCUENTA", "SESENTA", "SETENTA", "OCHENTA", "NOVENTA"]
_C = ["", "CIENTO", "DOSCIENTOS", "TRESCIENTOS", "CUATROCIENTOS", "QUINIENTOS", "SEISCIENTOS", "SETECIENTOS",
      "OCHOCIENTOS", "NOVECIENTOS"]


def _cientos(n):
    if n == 100:
        return "CIEN"
    c, r = divmod(n, 100)
    partes = [_C[c]] if c else []
    if r < 30:
        if r:
            partes.append(_U[r])
    else:
        d, u = divmod(r, 10)
        partes.append(_D[d] + (f" Y {_U[u]}" if u else ""))
    return " ".join(partes)


def con_letra(importe):
    entero = int(importe)
    cent = int(round((importe - entero) * 100))
    if cent == 100:
        entero, cent = entero + 1, 0
    if entero == 0:
        txt = "CERO"
    else:
        mill, resto = divmod(entero, 1_000_000)
        miles, uni = divmod(resto, 1000)
        partes = []
        if mill:
            partes.append("UN MILLÓN" if mill == 1 else f"{_cientos(mill)} MILLONES")
        if miles:
            partes.append("MIL" if miles == 1 else f"{_cientos(miles)} MIL")
        if uni:
            partes.append(_cientos(uni))
        txt = " ".join(partes)
    return f"({txt} PESOS {cent:02d}/100 M.N.)"


def _envolver(texto, fuente, tam, ancho):
    lineas, actual = [], ""
    for ch in texto:
        if stringWidth(actual + ch, fuente, tam) > ancho:
            lineas.append(actual); actual = ch
        else:
            actual += ch
    if actual:
        lineas.append(actual)
    return lineas


def _qr(c, url, x, y, lado):
    w = QrCodeWidget(url)
    b = w.getBounds()
    d = Drawing(lado, lado, transform=[lado / (b[2] - b[0]), 0, 0, lado / (b[3] - b[1]), 0, 0])
    d.add(w)
    renderPDF.draw(d, c, x, y)


def generar(d, logo=None):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    W, H = letter
    M = 32
    c.setTitle(f"Recibo de nómina {d.get('periodo_inicio', '')} a {d.get('periodo_fin', '')}")
    y = H - M

    # Encabezado: empresa (izquierda) y datos del comprobante (derecha)
    x_txt = M
    if logo and os.path.exists(logo):
        try:
            c.drawImage(logo, M, y - 44, width=96, height=44, preserveAspectRatio=True, mask="auto")
            x_txt = M + 108
        except Exception:
            pass
    c.setFillColor(TINTA); c.setFont("Helvetica-Bold", 11.5)
    c.drawString(x_txt, y - 12, d.get("emisor_nombre") or "")
    c.setFont("Helvetica", 8); c.setFillColor(GRIS)
    lineas = [f"RFC: {d.get('emisor_rfc', '')}"]
    if d.get("registro_patronal"):
        lineas.append(f"Registro patronal: {d['registro_patronal']}")
    if d.get("regimen_emisor"):
        lineas.append(f"Régimen fiscal: {d['regimen_emisor']}   Lugar de expedición: {d.get('lugar_expedicion', '')}")
    for i, l in enumerate(lineas):
        c.drawString(x_txt, y - 24 - i * 10, l)

    c.setFillColor(ROJO); c.setFont("Helvetica-Bold", 14)
    c.drawRightString(W - M, y - 12, "RECIBO DE NÓMINA")
    c.setFillColor(GRIS); c.setFont("Helvetica", 8)
    der = []
    if d.get("serie") or d.get("folio"):
        der.append(f"Serie-Folio: {d.get('serie', '')}-{d.get('folio', '')}")
    if d.get("fecha_emision"):
        der.append(f"Fecha de emisión: {d['fecha_emision'].replace('T', ' ')}")
    der.append(f"Nómina {d.get('tipo', '')}" + (f" · {d['periodicidad']}" if d.get("periodicidad") else ""))
    for i, l in enumerate(der):
        c.drawRightString(W - M, y - 24 - i * 10, l)
    y -= 62

    # Datos del empleado
    filas = [
        [("No. empleado", d.get("numero_empleado")), ("Nombre", d.get("receptor_nombre")), ("Fecha de pago", _fecha(d.get("fecha_pago")))],
        [("RFC", d.get("rfc")), ("CURP", d.get("curp")), ("Periodo", f"{_fecha(d.get('periodo_inicio'))} al {_fecha(d.get('periodo_fin'))}")],
        [("No. seguridad social", d.get("nss")), ("Puesto", d.get("puesto")), ("Días pagados", f"{d.get('dias_pagados') or 0:g}")],
        [("Fecha de ingreso", _fecha(d.get("fecha_ingreso"))), ("Departamento", d.get("departamento")),
         ("S.D.I.", _m(d["sdi"]) if d.get("sdi") else "")],
    ]
    if d.get("sbc") or d.get("antiguedad"):
        filas.append([("Antigüedad", _antig(d.get("antiguedad"))), ("Salario base cotización", _m(d["sbc"]) if d.get("sbc") else ""),
                      ("Entidad", d.get("entidad"))])
    alto = 14 + len(filas) * 20
    c.setFillColor(FONDO); c.setStrokeColor(LINEA)
    c.roundRect(M, y - alto, W - 2 * M, alto, 6, fill=1, stroke=1)
    cols = [M + 10, M + 150, M + 400]
    for i, fila in enumerate(filas):
        fy = y - 16 - i * 20
        for (et, val), cx in zip(fila, cols):
            c.setFillColor(GRIS); c.setFont("Helvetica", 6.8); c.drawString(cx, fy + 2, et.upper())
            c.setFillColor(TINTA); c.setFont("Helvetica-Bold", 8.6); c.drawString(cx, fy - 7.5, str(val or "—"))
    y -= alto + 14

    # Percepciones | Deducciones
    mitad = (W - 2 * M - 12) / 2
    xp, xd = M, M + mitad + 12
    for x, titulo in ((xp, "PERCEPCIONES"), (xd, "DEDUCCIONES")):
        c.setFillColor(TINTA); c.rect(x, y - 16, mitad, 16, fill=1, stroke=0)
        c.setFillColor(white); c.setFont("Helvetica-Bold", 8.5); c.drawString(x + 6, y - 11.5, titulo)
        c.setFont("Helvetica", 7); c.drawRightString(x + mitad - 6, y - 11.5, "IMPORTE")
    y -= 16
    izq = [(p["clave"], p["concepto"], p["importe"]) for p in d.get("percepciones", [])]
    for o in d.get("otros_pagos", []):
        izq.append((o["clave"], o["concepto"], o["importe"]))
        if o.get("subsidio_causado") is not None:
            izq.append(("", "   Subsidio causado (informativo)", None, o["subsidio_causado"]))
    der = [(x["clave"], x["concepto"], x["importe"]) for x in d.get("deducciones", [])]
    n = max(len(izq), len(der), 1)
    for i in range(n):
        fy = y - 13 - i * 13
        if i % 2:
            c.setFillColor(FONDO); c.rect(xp, fy - 4, mitad, 13, fill=1, stroke=0); c.rect(xd, fy - 4, mitad, 13, fill=1, stroke=0)
        for lista, x in ((izq, xp), (der, xd)):
            if i < len(lista):
                fila = lista[i]
                c.setFillColor(GRIS); c.setFont("Helvetica", 7.5); c.drawString(x + 6, fy, fila[0])
                c.setFillColor(TINTA); c.setFont("Helvetica", 8.2); c.drawString(x + 34, fy, fila[1][:48])
                if fila[2] is not None:
                    c.drawRightString(x + mitad - 6, fy, _m(fila[2]))
                else:
                    c.setFillColor(GRIS); c.drawRightString(x + mitad - 6, fy, f"({_m(fila[3])})")
    y -= n * 13 + 10
    c.setStrokeColor(LINEA); c.line(M, y + 4, W - M, y + 4)

    tot_p = d.get("total_percepciones", 0) + d.get("total_otros", 0)
    c.setFont("Helvetica-Bold", 8.6); c.setFillColor(TINTA)
    c.drawString(xp + 6, y - 8, "Total percepciones"); c.drawRightString(xp + mitad - 6, y - 8, _m(tot_p))
    c.drawString(xd + 6, y - 8, "Total deducciones"); c.drawRightString(xd + mitad - 6, y - 8, _m(d.get("total_deducciones", 0)))
    y -= 22
    c.setFillColor(ROJO); c.roundRect(xd, y - 26, mitad, 26, 5, fill=1, stroke=0)
    c.setFillColor(white); c.setFont("Helvetica-Bold", 10)
    c.drawString(xd + 8, y - 17, "NETO A PAGAR"); c.drawRightString(xd + mitad - 8, y - 17, _m(d.get("neto", 0)))
    c.setFillColor(GRIS); c.setFont("Helvetica", 7.3)
    for i, l in enumerate(_envolver(con_letra(d.get("neto", 0)), "Helvetica", 7.3, mitad - 8)):
        c.drawString(xp + 6, y - 10 - i * 9, l)
    y -= 44

    # Firma
    c.setStrokeColor(TINTA); c.line(W / 2 - 120, y - 22, W / 2 + 120, y - 22)
    c.setFillColor(GRIS); c.setFont("Helvetica", 7.2)
    c.drawCentredString(W / 2, y - 31, f"Recibí de conformidad — {d.get('receptor_nombre', '')}")
    c.drawCentredString(W / 2, y - 40, "Recibí la cantidad neta indicada en este recibo, sin que se me adeude cantidad alguna por ningún concepto.")
    y -= 56

    # Datos fiscales del timbre
    if d.get("timbrado") and d.get("uuid"):
        lado = 92
        url = ("https://verificacfdi.facturaelectronica.sat.gob.mx/default.aspx"
               f"?id={d['uuid']}&re={d.get('emisor_rfc', '')}&rr={d.get('rfc', '')}"
               f"&tt={d.get('total', 0):.6f}&fe={(d.get('sello_cfd') or d.get('sello') or '')[-8:]}")
        _qr(c, url, M, y - lado, lado)
        x0, ancho = M + lado + 10, W - 2 * M - lado - 10
        c.setFillColor(TINTA); c.setFont("Helvetica-Bold", 7.5)
        c.drawString(x0, y - 8, f"Folio fiscal (UUID): {d['uuid']}")
        c.setFont("Helvetica", 6.8); c.setFillColor(GRIS)
        c.drawString(x0, y - 18, f"No. certificado emisor: {d.get('no_certificado', '')}    No. certificado SAT: {d.get('no_certificado_sat', '')}")
        c.drawString(x0, y - 27, f"Fecha de timbrado: {d.get('fecha_timbrado', '').replace('T', ' ')}    RFC del PAC: {d.get('rfc_prov_certif', '')}"
                                  f"    Uso CFDI: {d.get('uso_cfdi', '')}    Método de pago: {d.get('metodo_pago', '')}")
        cadena = (f"||{d.get('version_tfd') or '1.1'}|{d['uuid']}|{d.get('fecha_timbrado', '')}|{d.get('rfc_prov_certif', '')}|"
                  f"{d.get('sello_cfd', '')}|{d.get('no_certificado_sat', '')}||")
        fy = y - 38
        for titulo, texto in (("Sello digital del CFDI", d.get("sello") or d.get("sello_cfd") or ""),
                              ("Sello digital del SAT", d.get("sello_sat") or ""),
                              ("Cadena original del complemento de certificación digital del SAT", cadena)):
            c.setFillColor(TINTA); c.setFont("Helvetica-Bold", 6.5); c.drawString(x0, fy, titulo)
            c.setFillColor(GRIS); c.setFont("Courier", 5.2)
            for l in _envolver(texto, "Courier", 5.2, ancho)[:6]:
                fy -= 6.6; c.drawString(x0, fy, l)
            fy -= 9
        c.setFillColor(GRIS); c.setFont("Helvetica-Oblique", 6.8)
        c.drawString(M, min(fy, y - lado) - 8, "Este documento es una representación impresa de un CFDI de nómina (complemento 1.2).")
    else:
        c.setFillColor(GRIS); c.setFont("Helvetica-Oblique", 7.5)
        c.drawString(M, y - 8, "Recibo sin timbrar: no tiene CFDI en Microsip, se muestra con el detalle de conceptos del pago.")

    if d.get("cancelado"):
        c.saveState(); c.setFillColor(ROJO); c.setFillAlpha(0.18); c.setFont("Helvetica-Bold", 96)
        c.translate(W / 2, H / 2); c.rotate(35); c.drawCentredString(0, 0, "CANCELADO"); c.restoreState()
    c.showPage(); c.save()
    return buf.getvalue()
