# -*- coding: utf-8 -*-
"""PDF de la cotización de un pedido de distribuidor (Peymar), con la firma del cliente si ya la firmó."""
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import cm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from soporte_pdf import ANCHO, CLARO, LINEA, _acento, _e, _estilos, _imagen
from minuta_ia import _fecha_larga


def folio_txt(p):
    return f"PED-{int(p['folio']):05d}"


def _m(v):
    return "—" if v is None else f"${v:,.2f}"


def cotizacion(p, empresa):
    buf = BytesIO()
    acento = _acento(empresa)
    st = _estilos(acento)
    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=1.4 * cm, bottomMargin=1.4 * cm,
                            title=f"Cotización {folio_txt(p)}")
    el = []
    izq = _imagen(empresa["logo_base64"], 5 * cm, 1.8 * cm) if empresa.get("logo_base64") else None
    izq = izq or Paragraph(_e(empresa.get("nombre") or ""), st["titulo"])
    from reportlab.lib.styles import ParagraphStyle
    tder, sder = ParagraphStyle("td", parent=st["titulo"], alignment=2), ParagraphStyle("sd", parent=st["sub"], alignment=2)
    der = [Paragraph("COTIZACIÓN", tder), Paragraph(f"{folio_txt(p)} · {_fecha_larga((p.get('cotizacion_enviada_en') or p['creado_en'])[:10])}", sder)]
    t = Table([[izq, der]], colWidths=[ANCHO * 0.5, ANCHO * 0.5])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (1, 0), (1, 0), "RIGHT")]))
    el += [t, Spacer(1, 10)]

    def dato(et, val):
        return [Paragraph(_e(et).upper(), st["et"]), Paragraph(_e(val or "—"), st["val"])]
    cli = Table([dato("Cliente", p["cliente"]) + dato("Contacto", p.get("contacto") or p.get("cliente_contacto")),
                 dato("Teléfono", p.get("telefono") or p.get("cliente_telefono")) + dato("RFC", p.get("cliente_rfc")),
                 dato("Entrega en", p.get("direccion_entrega") or p.get("cliente_direccion")) + dato("Ciudad", p.get("cliente_ciudad"))],
                colWidths=[2.3 * cm, ANCHO / 2 - 2.3 * cm, 2.3 * cm, ANCHO / 2 - 2.3 * cm])
    cli.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), CLARO), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                             ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    el += [cli, Spacer(1, 12)]

    filas = [[Paragraph(x, st["encab"]) for x in ("Cant.", "Descripción", "P. unitario", "Desc.", "Importe")]]
    for x in p["partidas"]:
        desc = _e(x["descripcion"]) + (f"<br/><font size=8 color='#5B5D62'>Color / tapicería: {_e(x['color'])}</font>" if x.get("color") else "") \
            + (f"<br/><font size=8 color='#5B5D62'>{_e(x['nota'])}</font>" if x.get("nota") else "")
        filas.append([Paragraph(str(x["cantidad"]), st["celda"]), Paragraph(desc, st["celda"]),
                      Paragraph("—" if x.get("regalo") else _m(x.get("precio_unit")), st["celda"]),
                      Paragraph(f"{x.get('descuento_pct') or 0:g}%" if x.get("descuento_pct") else "", st["celda"]),
                      Paragraph("Regalo" if x.get("regalo") else _m(x.get("importe")), st["celda"])])
    tp = Table(filas, colWidths=[1.4 * cm, ANCHO - 1.4 * cm - 3 * cm - 1.6 * cm - 3 * cm, 3 * cm, 1.6 * cm, 3 * cm], repeatRows=1)
    tp.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), acento), ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINEA),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (2, 1), (-1, -1), "RIGHT")]))
    el += [tp, Spacer(1, 6)]
    tot = Table([["", Paragraph("Subtotal", st["base"]), Paragraph(_m(p["subtotal"]), st["val"])],
                 ["", Paragraph(f"IVA {float(p.get('iva_pct') or 0):g}%", st["base"]), Paragraph(_m(p["iva"]), st["val"])],
                 ["", Paragraph("<b>Total</b>", st["base"]), Paragraph(f"<b>{_m(p['total'])}</b>", st["val"])]],
                colWidths=[ANCHO - 6.5 * cm, 3.5 * cm, 3 * cm])
    tot.setStyle(TableStyle([("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("LINEABOVE", (1, 2), (-1, 2), 0.8, acento)]))
    el += [tot, Spacer(1, 12)]

    cond = []
    if p.get("tiempo_entrega"):
        cond.append(f"<b>Tiempo de entrega:</b> {_e(p['tiempo_entrega'])}")
    if p.get("vigencia"):
        cond.append(f"<b>Vigencia:</b> {_e(p['vigencia'])}")
    if p.get("condiciones"):
        cond.append(_e(p["condiciones"]).replace("\n", "<br/>"))
    if p.get("notas_cliente"):
        cond.append(f"<b>Notas del pedido:</b> {_e(p['notas_cliente'])}")
    for c in cond:
        el.append(Paragraph(c, st["base"]))
    el.append(Spacer(1, 18))

    if p.get("firma_base64"):
        img = _imagen(p["firma_base64"], 6 * cm, 2.4 * cm)
        bloque = [img or Spacer(1, 1), Paragraph(f"<b>{_e(p.get('firma_nombre'))}</b>", st["base"]),
                  Paragraph(f"Aceptó la cotización el {_fecha_larga((p.get('firma_en') or '')[:10])}"
                            + (" (firmó en la liga del pedido)" if p.get("firma_origen") == "link" else " (firmó en persona)"), st["chico"])]
    else:
        bloque = [Spacer(1, 2 * cm), Paragraph("_______________________________", st["base"]),
                  Paragraph("Nombre y firma de aceptación", st["chico"])]
    el.append(KeepTogether(bloque))
    el.append(Spacer(1, 10))
    el.append(Paragraph("Precios en pesos mexicanos. La producción inicia al recibir la cotización firmada.", st["chico"]))
    doc.build(el)
    return buf.getvalue()
