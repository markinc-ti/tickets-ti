# -*- coding: utf-8 -*-
"""RH: PDF de faltas e incidencias (para WhatsApp) y vacaciones por aprobar en 'Por autorizar' de la app."""
import os, sys

NOMBRE = 'fix_rh_calendario_pdf_vacaciones.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/app.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "    hoja Detalle (un renglón por persona y día), Resumen por persona y Por día.\"\"\"\n    d, h = _rango_ausencias(desde, hasta, 186)\n    eid = usuario[\"empresa_id\"]\n    eventos = [e for e in _eventos_ausencias(eid) if rh_ausencias.dias_del_evento(e, d, h)]\n    avisos = []\n    try:",
   "    hoja Detalle (un renglón por persona y día), Resumen por persona y Por día.\"\"\"\n    d, h = _rango_ausencias(desde, hasta, 186)\n    eid = usuario[\"empresa_id\"]\n    eventos, avisos = _eventos_reporte_ausencias(eid, d, h)\n    empresa = db.obtener_empresa(eid) or {}\n    contenido = rh_ausencias.excel(eventos, d, h, empresa.get(\"nombre\") or \"\", por or \"periodo\", avisos)\n    nombre = f\"faltas_incidencias_{d.isoformat()}\" + (\"\" if d == h else f\"_al_{h.isoformat()}\") + \".xlsx\"\n    return Response(content=contenido, media_type=\"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\",\n                    headers={\"Content-Disposition\": f\"attachment; filename={nombre}\"})\n\n\ndef _eventos_reporte_ausencias(eid, d, h):\n    eventos = [e for e in _eventos_ausencias(eid) if rh_ausencias.dias_del_evento(e, d, h)]\n    avisos = []\n    try:"
  ],
  [
   "    except Exception as e:\n        print(f\"[rh_ausencias] checador: {e}\")\n        avisos.append(f\"No se pudieron calcular las faltas del checador: {e}\")\n    empresa = db.obtener_empresa(eid) or {}\n    contenido = rh_ausencias.excel(eventos, d, h, empresa.get(\"nombre\") or \"\", por or \"periodo\", avisos)\n    nombre = f\"faltas_incidencias_{d.isoformat()}\" + (\"\" if d == h else f\"_al_{h.isoformat()}\") + \".xlsx\"\n    return Response(content=contenido, media_type=\"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\",\n                    headers={\"Content-Disposition\": f\"attachment; filename={nombre}\"})\n\n",
   "    except Exception as e:\n        print(f\"[rh_ausencias] checador: {e}\")\n        avisos.append(f\"No se pudieron calcular las faltas del checador: {e}\")\n    return eventos, avisos\n\n\n@app.get(\"/api/rh/ausencias/pdf\")\ndef api_ausencias_pdf_rh(desde: str, hasta: Optional[str] = None, por: Optional[str] = \"periodo\",\n                         usuario: dict = Depends(requiere_datos_empleado_rh)):\n    \"\"\"El mismo reporte del Excel en PDF (para mandarlo por WhatsApp desde la app).\"\"\"\n    d, h = _rango_ausencias(desde, hasta, 186)\n    eid = usuario[\"empresa_id\"]\n    eventos, avisos = _eventos_reporte_ausencias(eid, d, h)\n    contenido = rh_ausencias.pdf(eventos, d, h, db.obtener_empresa(eid) or {}, por or \"periodo\", avisos)\n    nombre = f\"faltas_incidencias_{d.isoformat()}\" + (\"\" if d == h else f\"_al_{h.isoformat()}\") + \".pdf\"\n    return Response(content=contenido, media_type=\"application/pdf\",\n                    headers={\"Content-Disposition\": f\"attachment; filename={nombre}\"})\n\n"
  ],
  [
   "    autorizar. Encargada: los de su sucursal. RH / administrador: todos.\"\"\"\n    tipo = _tipo_autorizador_rh(usuario)\n    if not tipo:\n        return {\"rol\": None, \"incidencias\": [], \"horas\": [], \"saldos\": []}\n    yo = usuario[\"id\"]\n    if tipo == \"rh\":\n        incidencias = [i for i in db.listar_incidencias_rh(usuario[\"empresa_id\"])",
   "    autorizar. Encargada: los de su sucursal. RH / administrador: todos.\"\"\"\n    tipo = _tipo_autorizador_rh(usuario)\n    if not tipo:\n        return {\"rol\": None, \"incidencias\": [], \"horas\": [], \"saldos\": [], \"vacaciones\": [], \"puede_vacaciones\": False}\n    yo = usuario[\"id\"]\n    if tipo == \"rh\":\n        incidencias = [i for i in db.listar_incidencias_rh(usuario[\"empresa_id\"])"
  ],
  [
   "            m[\"saldo_actual\"] = db.saldo_horas_usuario(usuario[\"empresa_id\"], m[\"usuario_id\"])[\"saldo\"]\n        except Exception:\n            m[\"saldo_actual\"] = None\n    return {\"rol\": tipo, \"incidencias\": incidencias, \"horas\": horas, \"saldos\": saldos}\n\n\nclass FirmaAprobacionHoras(BaseModel):",
   "            m[\"saldo_actual\"] = db.saldo_horas_usuario(usuario[\"empresa_id\"], m[\"usuario_id\"])[\"saldo\"]\n        except Exception:\n            m[\"saldo_actual\"] = None\n    # Vacaciones por aprobar (solo quien tiene \"Datos RH\", como en la web): de Microsip, por ajuste y en prueba.\n    puede_vac = tipo == \"rh\" and bool(_con_permisos(usuario).get(\"acceso_datos_empleado_rh\"))\n    vacaciones = _vacaciones_por_aprobar(usuario[\"empresa_id\"], yo) if puede_vac else []\n    return {\"rol\": tipo, \"incidencias\": incidencias, \"horas\": horas, \"saldos\": saldos,\n            \"vacaciones\": vacaciones, \"puede_vacaciones\": puede_vac}\n\n\ndef _vacaciones_por_aprobar(empresa_id, yo):\n    \"\"\"Las tres listas de vacaciones pendientes con el mismo formato para la app.\n    tipo dice a qué endpoint se manda: /api/rh/vacaciones-{tipo}/{id}/resolver.\"\"\"\n    usuarios = {u[\"id\"]: u for u in db.listar_usuarios(empresa_id)}\n    r = []\n\n    def agregar(tipo, v, nombre=None):\n        uid = v.get(\"usuario_id\")\n        if uid == yo:\n            return  # lo suyo lo aprueba otra persona de RH\n        u = usuarios.get(uid) or {}\n        per = _periodo_vacacion(v[\"fecha_inicio\"], v.get(\"dias\") or 1)\n        r.append({\"tipo\": tipo, \"id\": v[\"id\"], \"usuario_id\": uid,\n                  \"usuario_nombre\": u.get(\"nombre_completo\") or nombre or v.get(\"usuario_nombre\") or v.get(\"nombre_completo\"),\n                  \"usuario_puesto\": u.get(\"puesto\"), \"sucursal_nombre\": u.get(\"sucursal_nombre\"),\n                  \"fecha_inicio\": str(v[\"fecha_inicio\"])[:10], \"dias\": float(v.get(\"dias\") or 0),\n                  \"fecha_fin\": per.get(\"fecha_fin\"), \"fecha_regreso\": per.get(\"fecha_regreso\"),\n                  \"descripcion\": v.get(\"descripcion\"), \"error\": v.get(\"microsip_error\"), \"creado_en\": v.get(\"creado_en\")})\n\n    for v in db.listar_solicitudes_vacaciones_microsip(empresa_id, None, \"pendiente\"):\n        agregar(\"microsip\", v)\n    for v in db.listar_vacaciones_ajuste_empresa(empresa_id, \"pendiente\"):\n        agregar(\"ajuste\", v)\n    for v in db.listar_vacaciones_prueba_empresa(empresa_id, \"pendiente\"):\n        agregar(\"prueba\", v)\n    r.sort(key=lambda x: (x[\"fecha_inicio\"] or \"\", x[\"id\"]))\n    return r\n\n\nclass FirmaAprobacionHoras(BaseModel):"
  ]
 ],
 "backend/rh_ausencias.py": [
  [
   "    libro.save(salida)\n    return salida.getvalue()\n",
   "    libro.save(salida)\n    return salida.getvalue()\n\n\ndef _resumen_por_persona(filas):\n    r = {}\n    for f in filas:\n        p = r.setdefault(f.get(\"persona\") or \"—\", {\"numero\": f.get(\"numero_empleado\") or \"\", \"sucursal\": f.get(\"sucursal\") or \"\",\n                                                   \"falta\": 0, \"retardo\": 0, \"min\": 0, \"sin_salida\": 0, \"vacaciones\": 0,\n                                                   \"incidencia\": 0, \"horas\": 0.0})\n        cat = f[\"categoria\"]\n        if cat in p:\n            p[cat] += 1\n        if cat == \"retardo\":\n            p[\"min\"] += int(f.get(\"minutos\") or 0)\n        if cat == \"incidencia\" and f.get(\"horas\"):\n            p[\"horas\"] += float(f.get(\"horas\") or 0)\n    return r\n\n\ndef pdf(eventos, desde: date, hasta: date, empresa: dict, por: str = \"periodo\", avisos=None) -> bytes:\n    \"\"\"PDF para mandar por WhatsApp: totales, resumen por persona y el detalle día por día.\"\"\"\n    import base64\n    from reportlab.lib import colors\n    from reportlab.lib.pagesizes import landscape, letter\n    from reportlab.lib.styles import ParagraphStyle\n    from reportlab.lib.units import cm\n    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle\n\n    empresa = empresa or {}\n    acento = colors.HexColor(\"#D8192F\")\n    try:\n        if (empresa.get(\"color_acento\") or \"\").startswith(\"#\") and len(empresa[\"color_acento\"]) == 7:\n            acento = colors.HexColor(empresa[\"color_acento\"])\n    except Exception:\n        pass\n    gris = colors.HexColor(\"#5A5C61\")\n    fondo = {\"falta\": \"#F8CBAD\", \"retardo\": \"#FFF2CC\", \"sin_salida\": \"#FCE4D6\", \"vacaciones\": \"#E2F0D9\", \"incidencia\": \"#DDEBF7\"}\n    meses = [\"\", \"enero\", \"febrero\", \"marzo\", \"abril\", \"mayo\", \"junio\", \"julio\", \"agosto\", \"septiembre\", \"octubre\", \"noviembre\", \"diciembre\"]\n    dias_c = [\"Lun\", \"Mar\", \"Mié\", \"Jue\", \"Vie\", \"Sáb\", \"Dom\"]\n\n    def fecha_larga(d):\n        return f\"{DIAS_SEMANA[d.weekday()].lower()} {d.day} de {meses[d.month]} de {d.year}\"\n\n    if desde == hasta:\n        rango = fecha_larga(desde)\n    elif por == \"mes\":\n        rango = f\"{meses[desde.month]} {desde.year}\"\n    else:\n        rango = f\"del {desde.day} de {meses[desde.month]} {desde.year} al {hasta.day} de {meses[hasta.month]} {hasta.year}\"\n\n    st = lambda tam=8, negrita=False, color=colors.black, al=0: ParagraphStyle(\n        \"x\", fontName=\"Helvetica-Bold\" if negrita else \"Helvetica\", fontSize=tam, leading=tam + 2, textColor=color, alignment=al)\n    P = lambda t, **k: Paragraph(str(t).replace(\"&\", \"&amp;\").replace(\"<\", \"&lt;\").replace(\">\", \"&gt;\"), st(**k))\n\n    filas = renglones(eventos, desde, hasta)\n    tot = {k: 0 for k in CATEGORIAS}\n    for f in filas:\n        tot[f[\"categoria\"]] = tot.get(f[\"categoria\"], 0) + 1\n\n    salida = io.BytesIO()\n    doc = SimpleDocTemplate(salida, pagesize=landscape(letter), leftMargin=1.2 * cm, rightMargin=1.2 * cm,\n                            topMargin=1.0 * cm, bottomMargin=1.0 * cm,\n                            title=f\"Faltas e incidencias {rango}\", author=empresa.get(\"nombre\") or \"\")\n    h = []\n    logo = None\n    if empresa.get(\"logo_base64\"):\n        try:\n            datos = empresa[\"logo_base64\"].split(\",\", 1)[-1]\n            logo = Image(io.BytesIO(base64.b64decode(datos)))\n            esc = min(3.2 * cm / logo.imageWidth, 1.3 * cm / logo.imageHeight)\n            logo.drawWidth, logo.drawHeight = logo.imageWidth * esc, logo.imageHeight * esc\n        except Exception:\n            logo = None\n    titulo = [P(\"Faltas e incidencias\", tam=16, negrita=True), P(rango.capitalize(), tam=11, color=gris),\n              P(empresa.get(\"nombre\") or \"\", tam=8, color=gris)]\n    cab = Table([[logo or \"\", titulo]], colWidths=[3.6 * cm, None])\n    cab.setStyle(TableStyle([(\"VALIGN\", (0, 0), (-1, -1), \"MIDDLE\"), (\"LINEBELOW\", (0, 0), (-1, 0), 2, acento),\n                             (\"BOTTOMPADDING\", (0, 0), (-1, -1), 6)]))\n    h += [cab, Spacer(1, 8)]\n\n    # Totales\n    caja = [[P(f\"{tot['falta']}\", tam=16, negrita=True, al=1), P(f\"{tot['retardo']}\", tam=16, negrita=True, al=1),\n             P(f\"{tot['sin_salida']}\", tam=16, negrita=True, al=1), P(f\"{tot['vacaciones']}\", tam=16, negrita=True, al=1),\n             P(f\"{tot['incidencia']}\", tam=16, negrita=True, al=1)],\n            [P(\"Faltas\", al=1), P(\"Retardos\", al=1), P(\"Sin checada de salida\", al=1), P(\"Días de vacaciones\", al=1),\n             P(\"Días con incidencia\", al=1)]]\n    t = Table(caja, colWidths=[5 * cm] * 5)\n    estilo = [(\"BOX\", (i, 0), (i, 1), 0.5, colors.HexColor(\"#D0D0D0\")) for i in range(5)]\n    for i, cat in enumerate([\"falta\", \"retardo\", \"sin_salida\", \"vacaciones\", \"incidencia\"]):\n        estilo.append((\"BACKGROUND\", (i, 0), (i, 1), colors.HexColor(fondo[cat])))\n    t.setStyle(TableStyle(estilo + [(\"TOPPADDING\", (0, 0), (-1, -1), 3), (\"BOTTOMPADDING\", (0, 0), (-1, -1), 3)]))\n    h += [t, Spacer(1, 10)]\n\n    enc = lambda cols: [P(c, negrita=True, color=colors.white) for c in cols]\n    base_estilo = [(\"BACKGROUND\", (0, 0), (-1, 0), colors.HexColor(\"#3A3A3A\")), (\"VALIGN\", (0, 0), (-1, -1), \"TOP\"),\n                   (\"GRID\", (0, 0), (-1, -1), 0.3, colors.HexColor(\"#D9D9D9\")),\n                   (\"TOPPADDING\", (0, 0), (-1, -1), 2), (\"BOTTOMPADDING\", (0, 0), (-1, -1), 2)]\n\n    if not filas:\n        h.append(P(\"Sin faltas, retardos, vacaciones ni incidencias en este rango.\", tam=11))\n    else:\n        # Resumen por persona\n        res = _resumen_por_persona(filas)\n        h.append(P(\"Resumen por persona\", tam=11, negrita=True))\n        h.append(Spacer(1, 4))\n        datos = [enc([\"Persona\", \"No.\", \"Sucursal\", \"Faltas\", \"Retardos\", \"Min. retardo\", \"Sin salida\", \"Vacaciones\", \"Incidencias\", \"Horas permiso\"])]\n        for nombre in sorted(res, key=lambda x: (-res[x][\"falta\"], -res[x][\"retardo\"], x.lower())):\n            p = res[nombre]\n            datos.append([P(nombre, negrita=True), P(p[\"numero\"]), P(p[\"sucursal\"])] +\n                         [P(v if v else \"–\", al=1) for v in (p[\"falta\"], p[\"retardo\"], p[\"min\"], p[\"sin_salida\"], p[\"vacaciones\"],\n                                                              p[\"incidencia\"], round(p[\"horas\"], 2))])\n        t = Table(datos, colWidths=[5.4 * cm, 1.3 * cm, 3.6 * cm] + [2.17 * cm] * 7, repeatRows=1)\n        est = list(base_estilo)\n        for i, nombre in enumerate(sorted(res, key=lambda x: (-res[x][\"falta\"], -res[x][\"retardo\"], x.lower())), 1):\n            if res[nombre][\"falta\"]:\n                est.append((\"BACKGROUND\", (3, i), (3, i), colors.HexColor(fondo[\"falta\"])))\n        t.setStyle(TableStyle(est))\n        h += [t, Spacer(1, 12)]\n\n        # Detalle\n        h.append(P(\"Detalle día por día\", tam=11, negrita=True))\n        h.append(Spacer(1, 4))\n        datos = [enc([\"Fecha\", \"Persona\", \"Sucursal\", \"Qué\", \"Estado\", \"Detalle\"])]\n        est = list(base_estilo)\n        for i, f in enumerate(filas, 1):\n            datos.append([P(f\"{dias_c[f['fecha'].weekday()]} {f['fecha'].strftime('%d/%m/%Y')}\"), P(f.get(\"persona\") or \"—\", negrita=True),\n                          P(f.get(\"sucursal\") or \"\"), P(f.get(\"tipo\") or CATEGORIAS.get(f[\"categoria\"], \"\")),\n                          P(NOMBRES_ESTADO.get(f.get(\"estado\") or \"\", f.get(\"estado\") or \"\")),\n                          # Va por WhatsApp: el motivo de una incidencia no se manda (lo conocen su jefe y RH).\n                          P(((f\"{f['horas']} h\" if f.get(\"horas\") else \"\") if f[\"categoria\"] == \"incidencia\"\n                             else (f.get(\"detalle\") or \"\"))[:220])])\n            est.append((\"BACKGROUND\", (3, i), (3, i), colors.HexColor(fondo.get(f[\"categoria\"], \"#FFFFFF\"))))\n        t = Table(datos, colWidths=[2.6 * cm, 5.4 * cm, 3.6 * cm, 4.2 * cm, 3 * cm, None], repeatRows=1)\n        t.setStyle(TableStyle(est))\n        h.append(t)\n\n    h.append(Spacer(1, 8))\n    nota = (\"Faltas y retardos salen del checador (una falta cubierta por vacaciones o una incidencia aprobada no cuenta). \"\n            \"Sin incidencias rechazadas ni canceladas. El motivo de las incidencias no se incluye: lo conocen su jefe directo y RH.\")\n    h.append(P(nota, tam=7, color=gris))\n    for a in avisos or []:\n        h.append(P(f\"Aviso: {a}\", tam=7, color=acento))\n\n    def pie(canvas, d):\n        canvas.saveState()\n        canvas.setFont(\"Helvetica\", 7)\n        canvas.setFillColor(gris)\n        canvas.drawRightString(landscape(letter)[0] - 1.2 * cm, 0.6 * cm, f\"Página {d.page}\")\n        canvas.restoreState()\n\n    doc.build(h, onFirstPage=pie, onLaterPages=pie)\n    return salida.getvalue()\n"
  ]
 ]
}

NUEVOS = {}


def leer(ruta):
    with open(ruta, "rb") as f:
        crudo = f.read().decode("utf-8")
    return crudo.replace("\r\n", "\n"), "\r\n" in crudo


def escribir(ruta, texto, crlf):
    if crlf:
        texto = texto.replace("\n", "\r\n")
    with open(ruta, "wb") as f:
        f.write(texto.encode("utf-8"))


def main():
    if sys.version_info < (3, 0):
        print("Este script necesita Python 3. Correlo con:  py -3 " + NOMBRE)
        sys.exit(1)
    if not os.path.exists(MARCA):
        print("Corre el script dentro de la carpeta " + CARPETA + " (no encontre " + MARCA + ").")
        sys.exit(1)
    cambios, errores = {}, []
    for ruta, pasos in ARCHIVOS.items():
        texto, crlf = leer(ruta)
        original = texto
        for i, (viejo, nuevo) in enumerate(pasos, 1):
            if nuevo in texto:
                continue
            n = texto.count(viejo)
            if n == 1:
                texto = texto.replace(viejo, nuevo)
            else:
                errores.append("{}: cambio #{} -- {}".format(ruta, i, "no encontre el texto donde va" if n == 0 else "el texto aparece varias veces"))
        if texto != original:
            cambios[ruta] = (texto, crlf)
    if errores:
        print("No se cambio nada. Problemas:")
        for e in errores:
            print("  - " + e)
        sys.exit(1)
    nuevos = 0
    for ruta, contenido in NUEVOS.items():
        if os.path.exists(ruta) and leer(ruta)[0] == contenido:
            continue
        os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
        escribir(ruta, contenido, False)
        print("Creado/actualizado:", ruta)
        nuevos += 1
    for ruta, (texto, crlf) in cambios.items():
        escribir(ruta, texto, crlf)
        print("Actualizado:", ruta)
    if not cambios and not nuevos:
        print("Todo ya estaba aplicado, no hubo cambios.")
    else:
        print("Listo. Ahora sube los cambios con git (add, commit, push).")


if __name__ == "__main__":
    main()
