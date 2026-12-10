# -*- coding: utf-8 -*-
"""PDFs del módulo de Soporte técnico (Peymar): orden de servicio (con la firma
del cliente) y diagnóstico / resolución para el cliente. Llevan el logo de la
empresa (Superadmin → logo). Nunca incluyen el apartado interno ni costos."""
import base64
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from minuta_ia import _fecha_corta, _fecha_larga, _fuentes

TIPOS = {"mantenimiento": "Mantenimiento", "garantia": "Garantía"}
AZUL = colors.HexColor("#0E4C92")      # acento por default si la empresa no tiene color
TINTA = colors.HexColor("#1B1B1D")
GRIS = colors.HexColor("#5B5D62")
LINEA = colors.HexColor("#D9D4CF")
CLARO = colors.HexColor("#F4F6FA")
ANCHO = letter[0] - 3.6 * cm


def _logo_de(empresa):
    """Solo el logo de ESTA empresa (Superadmin → logo); sin logo, va su nombre en texto."""
    datos = (empresa or {}).get("logo_base64") if isinstance(empresa, dict) else None
    if not datos:
        return None
    try:
        return base64.b64decode(datos.split(",", 1)[1] if "," in datos else datos)
    except Exception:
        return None


def folio_txt(r):
    return f"SOP-{int(r['folio']):06d}"


def _acento(empresa):
    c = (empresa or {}).get("color_acento") if isinstance(empresa, dict) else None
    try:
        return colors.HexColor(c) if c and c.startswith("#") and len(c) in (4, 7) else AZUL
    except Exception:
        return AZUL


def _estilos(acento):
    F, FB, _ = _fuentes()
    st = getSampleStyleSheet()
    base = ParagraphStyle("b", parent=st["BodyText"], fontName=F, fontSize=9.6, leading=13.4, textColor=TINTA)
    return {
        "base": base,
        "chico": ParagraphStyle("c", parent=base, fontSize=8, leading=10.5, textColor=GRIS),
        "et": ParagraphStyle("e", parent=base, fontName=FB, fontSize=7.4, leading=9, textColor=GRIS),
        "val": ParagraphStyle("v", parent=base, fontName=FB, fontSize=9.6, leading=12),
        "celda": ParagraphStyle("ce", parent=base, fontSize=8.8, leading=11.4),
        "encab": ParagraphStyle("en", parent=base, fontName=FB, fontSize=8.2, leading=10.5, textColor=colors.white),
        "titulo": ParagraphStyle("t", parent=base, fontName=FB, fontSize=16, leading=19),
        "sub": ParagraphStyle("s", parent=base, fontName=FB, fontSize=9, leading=11, textColor=acento),
        "sec": ParagraphStyle("se", parent=base, fontName=FB, fontSize=9.6, leading=12),
        "F": F, "FB": FB,
    }


def _e(t):
    return escape(str(t if t is not None else ""))


def _imagen(datos_b64, max_w, max_h):
    try:
        raw = base64.b64decode(datos_b64.split(",", 1)[1] if "," in datos_b64 else datos_b64)
        iw, ih = ImageReader(BytesIO(raw)).getSize()
        k = min(max_w / iw, max_h / ih, 1e9)
        return Image(BytesIO(raw), width=iw * k, height=ih * k)
    except Exception:
        return None


class _Doc:
    """Encabezado (logo | título | folio), secciones numeradas y pie con 'Página X de Y'."""

    def __init__(self, empresa, titulo, r):
        self.empresa = empresa or {}
        self.acento = _acento(self.empresa)
        self.s = _estilos(self.acento)
        self.titulo = titulo
        self.r = r
        self.h = []
        self.n = 0
        self.nombre_empresa = (self.empresa.get("nombre") if isinstance(self.empresa, dict) else str(self.empresa)) or ""

    def encabezado(self, fecha):
        s = self.s
        logo = _logo_de(self.empresa)
        celda_logo = Paragraph(_e(self.nombre_empresa), ParagraphStyle("ln", parent=s["titulo"], fontSize=13, leading=15))
        if logo:
            try:
                iw, ih = ImageReader(BytesIO(logo)).getSize()
                w = 4.3 * cm
                hh = w * ih / iw
                if hh > 1.9 * cm:
                    hh = 1.9 * cm
                    w = hh * iw / ih
                celda_logo = Image(BytesIO(logo), width=w, height=hh)
            except Exception:
                pass
        blanco = lambda st, **k: ParagraphStyle("x", parent=st, textColor=colors.white, alignment=TA_CENTER, **k)
        caja = Table([[Paragraph("FOLIO", blanco(s["et"]))],
                      [Paragraph(_e(folio_txt(self.r)), blanco(s["val"], fontSize=11))],
                      [Paragraph(_e(_fecha_corta(fecha)), blanco(s["chico"]))]], colWidths=[3.4 * cm])
        caja.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), self.acento), ("TOPPADDING", (0, 0), (-1, -1), 2),
                                  ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        cab = Table([[celda_logo, [Paragraph(_e(self.titulo), s["titulo"]), Spacer(1, 2),
                                   Paragraph(_e(self.nombre_empresa).upper() + " · SOPORTE TÉCNICO", s["sub"])], caja]],
                    colWidths=[4.8 * cm, ANCHO - 4.8 * cm - 3.6 * cm, 3.6 * cm])
        cab.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                 ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("LINEBELOW", (0, 0), (-1, 0), 2, self.acento),
                                 ("BOTTOMPADDING", (0, 0), (-1, 0), 8)]))
        self.h += [cab, Spacer(1, 10)]

    def seccion(self, texto, devolver=False):
        self.n += 1
        t = Table([[Paragraph(f"{self.n}.&nbsp;&nbsp;{_e(texto.upper())}", self.s["sec"])]], colWidths=[ANCHO])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), CLARO), ("LINEBEFORE", (0, 0), (0, -1), 3.2, self.acento),
                               ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 5),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
        if devolver:
            return [Spacer(1, 10), t, Spacer(1, 5)]
        self.h += [Spacer(1, 10), t, Spacer(1, 5)]

    def datos(self, pares):
        """pares: [(etiqueta, valor), ...] en 2 columnas."""
        s = self.s
        filas = []
        for i in range(0, len(pares), 2):
            fila = []
            for et, val in pares[i:i + 2]:
                fila += [Paragraph(_e(et).upper(), s["et"]), Paragraph(_e(val) if val not in (None, "") else "—", s["val"])]
            while len(fila) < 4:
                fila.append("")
            filas.append(fila)
        t = Table(filas, colWidths=[3.1 * cm, ANCHO / 2 - 3.1 * cm, 3.1 * cm, ANCHO / 2 - 3.1 * cm])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BOX", (0, 0), (-1, -1), 0.6, LINEA),
                               ("INNERGRID", (0, 0), (-1, -1), 0.4, LINEA),
                               ("BACKGROUND", (0, 0), (0, -1), CLARO), ("BACKGROUND", (2, 0), (2, -1), CLARO),
                               ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
        self.h.append(t)

    def texto(self, t):
        for parrafo in str(t or "—").split("\n"):
            self.h.append(Paragraph(_e(parrafo) or "&nbsp;", self.s["base"]))

    def tabla(self, filas, anchos):
        t = Table(filas, colWidths=anchos, repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), TINTA), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINEA), ("BOX", (0, 0), (-1, -1), 0.5, LINEA),
                               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, CLARO]),
                               ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        self.h.append(t)

    def fotos(self, evidencias, max_fotos=6, titulo=None):
        """evidencias: [{archivo_base64, tipo, descripcion}] — solo imágenes, 3 por renglón."""
        imgs = []
        for ev in evidencias:
            if len(imgs) >= max_fotos:
                break
            if (ev.get("tipo") or "").startswith("image") and ev.get("archivo_base64"):
                im = _imagen(ev["archivo_base64"], ANCHO / 3 - 0.4 * cm, 4.6 * cm)
                if im:
                    imgs.append([im, Paragraph(_e(ev.get("descripcion") or ""), self.s["chico"])])
        if not imgs:
            return False
        filas = []
        for i in range(0, len(imgs), 3):
            grupo = imgs[i:i + 3]
            filas.append([g[0] for g in grupo] + [""] * (3 - len(grupo)))
            filas.append([g[1] for g in grupo] + [""] * (3 - len(grupo)))
        t = Table(filas, colWidths=[ANCHO / 3] * 3)
        t.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
        self.h.append(KeepTogether((self.seccion(titulo, devolver=True) if titulo else []) + [t]))
        return True

    def construir(self, pie):
        acento = self.acento
        F = self.s["F"]

        class _Lienzo(rl_canvas.Canvas):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                self._paginas = []

            def showPage(self):
                self._paginas.append(dict(self.__dict__))
                self._startPage()

            def save(self):
                total = len(self._paginas)
                for estado in self._paginas:
                    self.__dict__.update(estado)
                    self.setStrokeColor(acento)
                    self.setLineWidth(0.8)
                    self.line(1.8 * cm, 1.35 * cm, letter[0] - 1.8 * cm, 1.35 * cm)
                    self.setFont(F, 7.5)
                    self.setFillColor(GRIS)
                    self.drawString(1.8 * cm, 0.95 * cm, pie)
                    self.drawRightString(letter[0] - 1.8 * cm, 0.95 * cm, f"Página {self._pageNumber} de {total}")
                    super().showPage()
                super().save()

        buf = BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=1.5 * cm,
                                bottomMargin=1.9 * cm, title=f"{self.titulo} {folio_txt(self.r)}", author=self.nombre_empresa)
        doc.build(self.h, canvasmaker=_Lienzo)
        return buf.getvalue()


VEREDICTOS = {"ajuste_sencillo": "Ajuste sencillo", "aplica_garantia": "Aplica garantía", "no_aplica_garantia": "No aplica garantía"}


def _fallas_pdf(d, r):
    """Problema reportado: fallas generales, fallas específicas y lo que escribió Soporte (si es distinto)."""
    filas = [(t, ", ".join(r.get(k) or [])) for t, k in (("Fallas generales", "fallas"), ("Fallas específicas", "fallas_esp")) if r.get(k)]
    if filas:
        d.datos(filas)
    if (r.get("problema") or "") not in (", ".join((r.get("fallas") or []) + (r.get("fallas_esp") or [])), ", ".join(r.get("fallas") or [])):
        d.texto(r.get("problema"))


def lugar_cliente(r):
    """'Puebla, Puebla 72820' con lo que haya (ciudad, estado y código postal)."""
    txt = ", ".join(x for x in (r.get("cliente_ciudad"), r.get("cliente_estado")) if x)
    if r.get("cliente_cp"):
        txt = f"{txt} {r['cliente_cp']}".strip() if txt else f"C.P. {r['cliente_cp']}"
    return txt or None


def _txt_fecha_o(v):
    v = str(v or "").strip()
    if len(v) == 10 and v[4] == "-" and v[7] == "-":
        return _fecha_larga(v)
    return v or None


def _datos_equipo(d, r):
    d.datos([("Número de serie", r.get("numero_serie")), ("Marca", r.get("tipo_unidad")), ("Modelo", r.get("modelo")),
             ("Tipo de servicio", TIPOS.get(r.get("tipo_servicio"), r.get("tipo_servicio")))])
    extra = [("Técnico que lo instaló", r.get("tecnico_instalo")), ("Depósito dental que lo vendió", r.get("deposito_venta")),
             ("Fecha de instalación", _txt_fecha_o(r.get("fecha_instalacion"))), ("Último servicio", _txt_fecha_o(r.get("ultimo_servicio"))),
             ("Tipo de cliente", r.get("cliente_tipo"))]
    if any(v for _, v in extra):
        d.datos(extra)


def _datos_cliente(d, r):
    d.datos([("Cliente", r.get("cliente_nombre")), ("Teléfono", r.get("cliente_telefono")),
             ("Correo", r.get("cliente_email")), ("Ciudad, estado y C.P.", lugar_cliente(r)),
             ("Dirección", r.get("cliente_direccion"))])


def orden_servicio_pdf(r, empresa, evidencias, liga=None):
    """r: reporte (con firma si ya firmó). evidencias: las de la etapa 'reporte' con archivo_base64."""
    d = _Doc(empresa, "ORDEN DE SERVICIO", r)
    fecha = r.get("creado_en") or ""
    d.encabezado(fecha)
    d.datos([("Fecha", _fecha_larga(fecha)), ("Hora", fecha[11:16] if len(fecha) >= 16 else ""),
             ("Tipo de servicio", TIPOS.get(r.get("tipo_servicio"), r.get("tipo_servicio"))), ("Atendió", r.get("creado_por_nombre"))])
    d.seccion("Datos del cliente")
    _datos_cliente(d, r)
    d.seccion("Equipo")
    _datos_equipo(d, r)
    d.seccion("Problema reportado")
    _fallas_pdf(d, r)
    if evidencias:
        if not d.fotos(evidencias, titulo="Evidencia enviada por el cliente"):
            d.seccion("Evidencia enviada por el cliente")
            d.texto(f"{len(evidencias)} archivo(s) de evidencia (videos o documentos) en el expediente.")
        else:
            otros = sum(1 for e in evidencias if not (e.get("tipo") or "").startswith("image"))
            if otros:
                d.h.append(Paragraph(f"Además, {otros} video(s)/documento(s) en el expediente.", d.s["chico"]))
    condiciones = d.seccion("Condiciones del servicio", devolver=True) + [Paragraph(
        "El cliente autoriza a " + _e(d.nombre_empresa or "la empresa") + " a revisar y diagnosticar el equipo descrito. "
        "El diagnóstico determinará la causa de la falla y la solución. "
        + ("En servicios de garantía, la cobertura queda sujeta al dictamen técnico (no cubre mal uso, golpes, "
           "instalación inadecuada ni piezas de desgaste). " if r.get("tipo_servicio") == "garantia" else
           "Cualquier costo se informa por separado antes de realizar trabajos adicionales. ")
        + "Con su firma, el cliente confirma que los datos y el problema reportado son correctos.", d.s["chico"])]
    # Firma
    s = d.s
    if r.get("firma_base64"):
        im = _imagen(r["firma_base64"], 6.5 * cm, 2.6 * cm)
        origen = "en persona" if r.get("firma_origen") == "presencial" else "electrónicamente desde la liga enviada al cliente"
        bloque = [im or Spacer(1, 30),
                  Table([[""]], colWidths=[7 * cm], style=[("LINEABOVE", (0, 0), (-1, -1), 0.8, TINTA)]),
                  Paragraph(f"<b>{_e(r.get('firma_nombre'))}</b>", ParagraphStyle("fn", parent=s["celda"], alignment=TA_CENTER)),
                  Paragraph(f"Firmó {origen} el {_e(_fecha_larga(r.get('firma_en')))} a las {_e((r.get('firma_en') or '')[11:16])}"
                            + (f" · IP {_e(r.get('firma_ip'))}" if r.get("firma_ip") and r.get("firma_origen") != "presencial" else ""),
                            ParagraphStyle("fo", parent=s["chico"], alignment=TA_CENTER))]
    else:
        bloque = [Spacer(1, 40), Table([[""]], colWidths=[7 * cm], style=[("LINEABOVE", (0, 0), (-1, -1), 0.8, TINTA)]),
                  Paragraph("Nombre y firma de conformidad del cliente", ParagraphStyle("fn", parent=s["chico"], alignment=TA_CENTER))]
        if liga:
            bloque.append(Paragraph(f"Firma desde tu celular: {_e(liga)}", ParagraphStyle("fl", parent=s["chico"], alignment=TA_CENTER)))
    t = Table([[bloque]], colWidths=[ANCHO])
    t.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER")]))
    d.h += [KeepTogether(condiciones + [Spacer(1, 14), t])]
    return d.construir(f"{d.nombre_empresa} · Orden de servicio {folio_txt(r)}")


def resolucion_pdf(r, empresa, evidencias, liga_encuesta=None):
    """Diagnóstico y resolución para el cliente. SIN costos ni apartado interno."""
    d = _Doc(empresa, "DIAGNÓSTICO Y RESOLUCIÓN", r)
    fecha = r.get("resolucion_enviada_en") or r.get("actualizado_en") or r.get("creado_en") or ""
    d.encabezado(fecha)
    d.datos([("Fecha", _fecha_larga(fecha)), ("Orden de servicio", f"{folio_txt(r)} del {_fecha_corta(r.get('creado_en'))}"),
             ("Cliente", r.get("cliente_nombre")), ("Teléfono", r.get("cliente_telefono"))])
    d.seccion("Equipo")
    _datos_equipo(d, r)
    d.seccion("Problema reportado")
    _fallas_pdf(d, r)
    if r.get("veredicto"):
        d.seccion("Veredicto de las pruebas")
        d.datos([("Dictamen", VEREDICTOS.get(r["veredicto"], r["veredicto"]))])
    d.seccion("Diagnóstico")
    d.texto(r.get("diagnostico"))
    refacciones = [x for x in (r.get("refacciones") or []) if (x.get("descripcion") or "").strip()]
    if refacciones:
        d.seccion("Refacciones")
        s = d.s
        filas = [[Paragraph(x, s["encab"]) for x in ("#", "Cantidad", "Descripción", "No. de parte")]]
        for i, x in enumerate(refacciones, 1):
            filas.append([Paragraph(str(i), s["celda"]), Paragraph(_e(x.get("cantidad") or 1), s["celda"]),
                          Paragraph(_e(x.get("descripcion")), s["celda"]), Paragraph(_e(x.get("numero_parte") or "—"), s["celda"])])
        d.tabla(filas, [0.8 * cm, 2 * cm, ANCHO - 0.8 * cm - 2 * cm - 4 * cm, 4 * cm])
    if (r.get("resolucion") or "").strip():
        d.seccion("Qué se va a hacer")
        d.texto(r.get("resolucion"))
    seg = r.get("seguimiento") or {}
    atencion = seg.get("atencion") or "envio"
    if atencion in ("visita", "ambos"):
        v = seg.get("visita") or {}
        t = seg.get("tecnico") or {}
        d.seccion("Visita a domicilio")
        d.datos([("Fecha", _fecha_larga(v.get("fecha")) if v.get("fecha") else "Por confirmar"), ("Hora aprox.", v.get("hora")),
                 ("Técnico", t.get("nombre")), ("Teléfono del técnico", t.get("telefono")),
                 ("Dirección", v.get("direccion") or r.get("cliente_direccion")), ("Ciudad", lugar_cliente(r))])
        if v.get("notas"):
            d.texto(v.get("notas"))
    if atencion in ("envio", "ambos"):
        d.seccion("Envío de refacciones")
        ocurre = r.get("ocurre")
        guia = (r.get("interno") or {}).get("guia")
        d.datos([("Paquetería", r.get("paqueteria")),
                 ("Entrega en ocurre", "Sí — se recoge en la sucursal de la paquetería" if ocurre else ("No — entrega a domicilio" if ocurre is False else "")),
                 ("Guía de envío", guia or "Se te avisará en cuanto salga el paquete"), ("Rastreo", "En tu link de seguimiento" if guia else None),
                 ("Dirección", r.get("cliente_direccion")), ("Ciudad", lugar_cliente(r))])
    if evidencias:
        d.fotos(evidencias, titulo="Material de apoyo")
    # (Ya no lleva encuesta de satisfacción: se quitó a petición de Soporte.)
    return d.construir(f"{d.nombre_empresa} · Diagnóstico y resolución {folio_txt(r)}")


ATENCION = {"envio": "Envío de refacción por paquetería", "visita": "Visita a domicilio", "ambos": "Envío de refacción y visita a domicilio"}


# Formato F-35 de Peymar (Solicitud de material para garantía). Si cambian la versión o la
# revisión del formato en calidad, solo se cambia aquí.
FORMATO_MATERIAL = {"codigo": "F-35", "tipo": "FORMATO", "emision": "ENERO 2018", "version": "02", "revision": "ENERO 2022"}
COPIAS_MATERIAL = ("ALMACÉN", "ARCHIVO", "SOPORTE")
_NAVY = colors.HexColor("#4B5A96")
_GRIS_CAJA = colors.HexColor("#E3E3E3")


def material_pdf(r, empresa, solicita_nombre=None):
    """Solicitud de material para garantía (formato F-35 de Peymar): una hoja carta con 3 tantos
    iguales (Almacén, Archivo y Soporte) para recortar. Va lleno con lo del reporte; en "Autorizó"
    sale quién de Dirección lo aprobó (por WhatsApp o en papel) o queda en blanco para firmar a mano."""
    from datetime import datetime as _dt
    F, FB, _ = _fuentes()
    buf = BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=letter)
    nombre_emp = (empresa or {}).get("nombre") or "Peymar"
    c.setTitle(f"{nombre_emp} · Solicitud de material {folio_txt(r)}")
    logo = _logo_de(empresa)
    es_peymar = "peymar" in nombre_emp.lower()
    interno = r.get("interno") or {}
    seg = r.get("seguimiento") or {}
    titulo = "SOLICITUD DE MATERIAL PARA GARANTÍA" if r.get("tipo_servicio") == "garantia" else "SOLICITUD DE MATERIAL PARA MANTENIMIENTO"

    def fdmy(iso):
        iso = (iso or "")[:10]
        try:
            return _dt.strptime(iso, "%Y-%m-%d").strftime("%d/%m/%Y")
        except Exception:
            return iso
    hoy = _dt.now().strftime("%d/%m/%Y")
    refac = [x for x in (r.get("refacciones") or []) if (x.get("descripcion") or "").strip()]
    desc = "\n".join(f"{x.get('cantidad') or 1}-{(x.get('descripcion') or '').upper()}"
                      + (f" ({x.get('numero_parte')})" if x.get("numero_parte") else "") for x in refac)
    envio = interno.get("metodo_envio") or ATENCION.get(seg.get("atencion") or "envio", "")
    if (seg.get("atencion") or "envio") != "envio" and (seg.get("visita") or {}).get("fecha"):
        envio += f" · visita {fdmy(seg['visita']['fecha'])} {seg['visita'].get('hora') or ''}".rstrip()
    causa = ", ".join(interno.get("causas") or []) + (f": {interno.get('causa_otro')}" if interno.get("causa_otro") else "")
    if not causa:  # el apartado interno se llena al final; mientras, va el veredicto
        causa = {"ajuste_sencillo": "Ajuste sencillo", "aplica_garantia": "Aplica garantía",
                 "no_aplica_garantia": "No aplica garantía"}.get(r.get("veredicto") or "", "")
    aprobado = r.get("aprob_estado") == "aprobada"
    autorizo = ""
    obs = []
    if aprobado:
        autorizo = r.get("aprob_nombre") or "Dirección"
        obs.append(f"AUTORIZADO POR DIRECCIÓN ({autorizo}) el {fdmy(r.get('aprob_en'))} {(r.get('aprob_en') or '')[11:16]} "
                   + ("vía WhatsApp." if r.get("aprob_via") == "whatsapp" else "con firma en papel."))
        if r.get("aprob_comentario"):
            obs.append(r["aprob_comentario"])
    elif r.get("aprob_estado") == "rechazada":
        obs.append(f"DIRECCIÓN NO AUTORIZÓ: {r.get('aprob_comentario') or ''}")
    if interno.get("notas"):
        pass  # las notas internas no se imprimen
    direccion = ", ".join(x for x in (r.get("cliente_direccion"), lugar_cliente(r)) if x)

    def txt(x, y, t, size=7, bold=False, color=TINTA, maxw=None):
        t = str(t or "")
        fn = FB if bold else F
        if maxw:
            while t and c.stringWidth(t, fn, size) > maxw:
                t = t[:-1]
        c.setFont(fn, size); c.setFillColor(color); c.drawString(x, y, t)

    def rtxt(x, y, t, size=7, bold=True):
        c.setFont(FB if bold else F, size); c.setFillColor(TINTA); c.drawRightString(x, y, str(t or ""))

    def caja(x, y, w, h, fill=None, borde=0.6):
        c.setLineWidth(borde); c.setStrokeColor(colors.HexColor("#555555"))
        if fill is not None:
            c.setFillColor(fill); c.rect(x, y, w, h, stroke=1, fill=1)
        else:
            c.rect(x, y, w, h, stroke=1, fill=0)

    def multilinea(x, ytop, w, h, texto, size=6.6):
        """Texto en varias líneas dentro de una caja (corta lo que no cabe)."""
        lineas = []
        for parr in str(texto or "").upper().split("\n"):
            pal, actual = parr.split(" "), ""
            for p_ in pal:
                prueba = (actual + " " + p_).strip()
                if c.stringWidth(prueba, F, size) <= w - 6:
                    actual = prueba
                else:
                    lineas.append(actual); actual = p_
            lineas.append(actual)
        y = ytop - size - 2
        for ln in lineas:
            if y < ytop - h + 2:
                break
            txt(x + 3, y, ln, size); y -= size + 1.6

    def valor(x, y, w, t, size=7.2, h=10, gris=False, centro=True):
        caja(x, y - 2.5, w, h, fill=_GRIS_CAJA if gris else colors.white, borde=0.5)
        t = str(t or "")
        c.setFont(F, size); c.setFillColor(TINTA)
        while t and c.stringWidth(t, F, size) > w - 4:
            t = t[:-1]
        if centro:
            c.drawCentredString(x + w / 2, y, t)
        else:
            c.drawString(x + 2, y, t)

    W, H = letter
    M = 0.9 * cm
    ANCH = W - 2 * M
    BANDA = (H - 2 * 0.6 * cm) / 3

    for n, etiqueta in enumerate(COPIAS_MATERIAL):
        top = H - 0.6 * cm - n * BANDA
        x0 = M
        # --- logo ---
        if logo:
            try:
                img = ImageReader(BytesIO(logo))
                iw, ih = img.getSize()
                lh = 1.0 * cm; lw = min(4.0 * cm, lh * iw / ih)
                c.drawImage(img, x0 + (4.2 * cm - lw) / 2, top - 1.25 * cm, lw, lh, mask="auto")
            except Exception:
                txt(x0 + 0.3 * cm, top - 0.95 * cm, nombre_emp, 18, True, colors.HexColor("#26306B"))
        else:
            c.setFont(FB, 19); c.setFillColor(colors.HexColor("#26306B"))
            c.drawCentredString(x0 + 2.1 * cm, top - 0.95 * cm, nombre_emp if len(nombre_emp) < 14 else nombre_emp[:14])
        if es_peymar:
            c.setFont(FB, 5.6); c.setFillColor(TINTA)
            c.drawCentredString(x0 + 2.1 * cm, top - 1.32 * cm, "EQUIPOS DENTALES")
            c.drawCentredString(x0 + 2.1 * cm, top - 1.55 * cm, "PEYMARMEX S. DE R.L DE C.V.")
        # --- encabezado del documento ---
        hx = x0 + 4.4 * cm
        filas = [("Nombre del Documento:", titulo), ("Tipo de Documento:", FORMATO_MATERIAL["tipo"]), ("Código del Documento", FORMATO_MATERIAL["codigo"])]
        for k, (lab, val) in enumerate(filas):
            y = top - 0.35 * cm - k * 0.33 * cm
            c.setFillColor(_NAVY); c.rect(hx, y - 0.09 * cm, 2.6 * cm, 0.33 * cm, stroke=0, fill=1)
            txt(hx + 2, y, lab, 5.6, False, colors.white)
            caja(hx + 2.6 * cm, y - 0.09 * cm, 5.9 * cm, 0.33 * cm, borde=0.4)
            txt(hx + 2.7 * cm, y, val, 5.8, True, maxw=5.7 * cm)
        rx = x0 + ANCH - 6.0 * cm
        for k, (lab, val) in enumerate((("Emisión:", FORMATO_MATERIAL["emision"]), ("Versión:", FORMATO_MATERIAL["version"]), ("Revisión:", FORMATO_MATERIAL["revision"]))):
            y = top - 0.35 * cm - k * 0.33 * cm
            c.setFillColor(_NAVY); c.rect(rx, y - 0.09 * cm, 3.6 * cm, 0.33 * cm, stroke=0, fill=1)
            txt(rx + 2, y, lab, 5.6, False, colors.white)
            caja(rx + 3.6 * cm, y - 0.09 * cm, 2.4 * cm, 0.33 * cm, borde=0.4)
            txt(rx + 3.68 * cm, y, val, 5.8, True)
        # tanto (ALMACÉN / ARCHIVO / SOPORTE)
        c.setFillColor(_NAVY); c.rect(rx, top - 1.6 * cm, 6.0 * cm, 0.45 * cm, stroke=0, fill=1)
        c.setFont(FB, 10); c.setFillColor(colors.white); c.drawCentredString(rx + 3.0 * cm, top - 1.48 * cm, etiqueta)
        # --- datos ---
        y = top - 2.05 * cm
        rtxt(x0 + 3.1 * cm, y, "Fecha de Solicitud:", 7.4); valor(x0 + 3.25 * cm, y, 2.9 * cm, hoy, gris=True)
        rtxt(x0 + 9.4 * cm, y, "Fecha de Compra:", 7.4); valor(x0 + 9.55 * cm, y, 2.9 * cm, fdmy(interno.get("fecha_compra")))
        rtxt(rx + 3.6 * cm, y, "Folio de Reporte:", 7.4); valor(rx + 3.75 * cm, y, 2.25 * cm, folio_txt(r))
        y -= 0.42 * cm
        rtxt(x0 + 3.1 * cm, y, "Número de Serie:", 7.4); valor(x0 + 3.25 * cm, y, 3.9 * cm, r.get("numero_serie"), centro=False)
        rtxt(x0 + 9.4 * cm, y, "Modelo:", 7.4); valor(x0 + 9.55 * cm, y, 2.9 * cm, r.get("modelo"))
        rtxt(rx + 3.6 * cm, y, "Folio de Fábrica:", 7.4); valor(rx + 3.75 * cm, y, 2.25 * cm, interno.get("folio_fabrica"))
        y -= 0.42 * cm
        rtxt(x0 + 3.1 * cm, y, "Cliente:", 7.4); valor(x0 + 3.25 * cm, y, 7.2 * cm, (r.get("cliente_nombre") or "").upper(), centro=False)
        rtxt(rx + 0.6 * cm, y, "Distribuidor:", 7.4); valor(rx + 0.75 * cm, y, 5.25 * cm, (interno.get("distribuidor") or r.get("deposito_venta") or "").upper(), centro=False)
        y -= 0.5 * cm
        rtxt(x0 + 3.1 * cm, y, "Dirección:", 7.4)
        caja(x0 + 3.25 * cm, y - 0.32 * cm, ANCH - 3.25 * cm, 0.62 * cm, borde=0.5)
        multilinea(x0 + 3.25 * cm, y + 0.3 * cm, ANCH - 3.25 * cm, 0.62 * cm, direccion, 6.6)
        y -= 0.62 * cm
        rtxt(x0 + 3.1 * cm, y, "Teléfono", 7.4); valor(x0 + 3.25 * cm, y, 2.9 * cm, r.get("cliente_telefono"))
        caja(x0 + 6.2 * cm, y - 2.5, ANCH - 6.2 * cm, 10, borde=0.5)
        txt(x0 + 6.3 * cm, y, "TIPO DE ENVÍO:", 6.8, True)
        txt(x0 + 9.0 * cm, y, envio.upper(), 6.4, maxw=ANCH - 9.2 * cm)
        # descripción / guía / causa
        y -= 0.42 * cm
        txt(x0, y, "Descripción de la Refacción", 7.4, True)
        txt(x0 + 9.5 * cm, y, "GUIA:", 7, True); txt(x0 + 10.6 * cm, y, interno.get("guia") or "", 6.8, maxw=3 * cm)
        txt(rx + 0.2 * cm, y, "Baja calidad del material o componente" if not causa else causa[:60], 6.6, True, maxw=5.8 * cm)
        caja(x0, y - 1.25 * cm, ANCH, 1.15 * cm, borde=0.5)
        multilinea(x0, y - 0.1 * cm, ANCH * 0.66, 1.15 * cm, desc, 6.6)
        # justificación / observaciones
        y -= 1.25 * cm
        jw = ANCH * 0.52
        caja(x0, y - 1.25 * cm, jw, 1.25 * cm, borde=0.5)
        txt(x0 + 2, y - 0.3 * cm, "Justificación:", 7, True)
        multilinea(x0, y - 0.35 * cm, jw, 0.9 * cm, r.get("diagnostico") or r.get("problema"), 6.2)
        caja(x0 + jw, y - 1.25 * cm, ANCH - jw, 1.25 * cm, borde=0.5)
        txt(x0 + jw + 3, y - 0.3 * cm, "Observaciones:", 7, True)
        c.setFillColor(_GRIS_CAJA); c.rect(x0 + jw + 0.6, y - 1.25 * cm + 0.6, ANCH - jw - 1.2, 0.85 * cm, stroke=0, fill=1)
        multilinea(x0 + jw, y - 0.38 * cm, ANCH - jw, 0.88 * cm, " ".join(obs), 6.2)
        # firmas
        y -= 1.25 * cm
        tw = ANCH / 3
        for k, (lab, nom) in enumerate((("Recibió", ""), ("Autorizó", autorizo), ("Almacén", ""))):
            xx = x0 + k * tw
            caja(xx, y - 0.42 * cm, tw, 0.42 * cm, borde=0.5)
            c.setFont(FB, 7.4); c.setFillColor(TINTA); c.drawCentredString(xx + tw / 2, y - 0.3 * cm, lab)
            caja(xx, y - 1.15 * cm, tw, 0.73 * cm, borde=0.5)
            if nom:
                firma_dir = r.get("aprob_firma_base64") if (aprobado and lab == "Autorizó") else None
                if firma_dir:   # Dirección firmó en la app: su firma va en el recuadro
                    try:
                        raw = base64.b64decode(firma_dir.split(",", 1)[1])
                        c.drawImage(ImageReader(BytesIO(raw)), xx + tw / 2 - 1.3 * cm, y - 1.02 * cm, width=2.6 * cm, height=0.55 * cm,
                                    preserveAspectRatio=True, mask="auto")
                    except Exception:
                        pass
                c.setFont(FB, 7); c.setFillColor(TINTA); c.drawCentredString(xx + tw / 2, y - 0.66 * cm if not firma_dir else y - 0.52 * cm, nom.upper())
                if aprobado:
                    c.setFont(F, 5.4); c.setFillColor(colors.HexColor("#1F8A5B"))
                    c.drawCentredString(xx + tw / 2, y - 0.9 * cm if not firma_dir else y - 1.06 * cm,
                                        "Autorizado vía WhatsApp" if r.get("aprob_via") == "whatsapp" else
                                        "Firmó en la app" if r.get("aprob_via") == "app" else "Firmó en papel")
            c.setFont(F, 5.6); c.setFillColor(TINTA); c.drawCentredString(xx + tw / 2, y - 1.12 * cm + 1, "Nombre y Firma")
        # línea de corte entre tantos
        if n < 2:
            yc = top - BANDA + 0.12 * cm
            c.setDash(3, 3); c.setStrokeColor(colors.HexColor("#999999")); c.setLineWidth(0.4)
            c.line(0.4 * cm, yc, W - 0.4 * cm, yc); c.setDash()
    c.showPage(); c.save()
    return buf.getvalue()
