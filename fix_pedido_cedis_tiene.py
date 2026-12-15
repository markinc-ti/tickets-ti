# -*- coding: utf-8 -*-
"""Pedido por sucursal: columna CEDIS tiene (cuanto tiene CEDIS de cada articulo) junto a De CEDIS, en pantalla, Excel y PDF."""
import os, sys

NOMBRE = 'fix_pedido_cedis_tiene.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_surtido.py'

ARCHIVOS = {
 "backend/microsip_surtido.py": [
  [
   "            pedidos.append({\"articulo_id\": a, \"clave\": i[\"clave\"], \"articulo\": i[\"nombre\"], \"sucursal\": nom(t),\n                            \"venta_semana\": round(f[\"vd\"] * f[\"abre\"], 1), \"existencia\": f[\"existencia\"],\n                            \"alcanza\": None if f[\"cobertura\"] is None else round(min(f[\"cobertura\"], 999), 1), \"objetivo\": f[\"objetivo\"],\n                            \"pedir\": p[\"pedir\"], \"de_cedis\": p[\"cedis\"], \"de_sucursales\": \", \".join(p[\"suc\"]), \"por_comprar\": p[\"sin\"],\n                            \"traspasos\": r[\"n\"] if r else 0, \"pide_a\": pide_a, \"otras\": \" · \".join(otras), \"motivo\": mot})\n\n        detalle.append({\"articulo_id\": a, \"clave\": i[\"clave\"], \"articulo\": i[\"nombre\"], \"vd_red\": vd_red, \"cedis\": e_cedis,",
   "            pedidos.append({\"articulo_id\": a, \"clave\": i[\"clave\"], \"articulo\": i[\"nombre\"], \"sucursal\": nom(t),\n                            \"venta_semana\": round(f[\"vd\"] * f[\"abre\"], 1), \"existencia\": f[\"existencia\"],\n                            \"alcanza\": None if f[\"cobertura\"] is None else round(min(f[\"cobertura\"], 999), 1), \"objetivo\": f[\"objetivo\"],\n                            \"pedir\": p[\"pedir\"], \"de_cedis\": p[\"cedis\"], \"cedis_tiene\": int(math.floor(e_cedis or 0)), \"de_sucursales\": \", \".join(p[\"suc\"]), \"por_comprar\": p[\"sin\"],\n                            \"traspasos\": r[\"n\"] if r else 0, \"pide_a\": pide_a, \"otras\": \" · \".join(otras), \"motivo\": mot})\n\n        detalle.append({\"articulo_id\": a, \"clave\": i[\"clave\"], \"articulo\": i[\"nombre\"], \"vd_red\": vd_red, \"cedis\": e_cedis,"
  ],
  [
   "# Pedido de una sucursal (Excel / PDF)\n# ---------------------------------------------------------------------------------------------\nPEDIDO_COLS = [(\"Artículo\", \"articulo\", 0.22), (\"Clave\", \"clave\", 0.08), (\"Vende por semana\", \"venta_semana\", 0.06), (\"Tiene\", \"existencia\", 0.05),\n               (\"Le alcanza (días hábiles)\", \"alcanza\", 0.06), (\"Pedir\", \"pedir\", 0.05), (\"De CEDIS\", \"de_cedis\", 0.05),\n               (\"De otra sucursal\", \"de_sucursales\", 0.09), (\"Por comprar\", \"por_comprar\", 0.05), (\"Pidió prestado a\", \"pide_a\", 0.1),\n               (\"Otras sucursales: cuánto se les puede pedir sin afectarlas\", \"otras\", 0.2), (\"Por qué\", \"motivo\", 0.19)]\n",
   "# Pedido de una sucursal (Excel / PDF)\n# ---------------------------------------------------------------------------------------------\nPEDIDO_COLS = [(\"Artículo\", \"articulo\", 0.22), (\"Clave\", \"clave\", 0.08), (\"Vende por semana\", \"venta_semana\", 0.06), (\"Tiene\", \"existencia\", 0.05),\n               (\"Le alcanza (días hábiles)\", \"alcanza\", 0.06), (\"Pedir\", \"pedir\", 0.05), (\"De CEDIS\", \"de_cedis\", 0.05), (\"CEDIS tiene\", \"cedis_tiene\", 0.05),\n               (\"De otra sucursal\", \"de_sucursales\", 0.09), (\"Por comprar\", \"por_comprar\", 0.05), (\"Pidió prestado a\", \"pide_a\", 0.1),\n               (\"Otras sucursales: cuánto se les puede pedir sin afectarlas\", \"otras\", 0.2), (\"Por qué\", \"motivo\", 0.19)]\n"
  ],
  [
   "    sucs = [sucursal] if sucursal else sorted({x[\"sucursal\"] for x in todas})\n    if not sucs:\n        sucs = [\"Sin pedido\"]\n    anchos = [44, 16, 11, 9, 12, 9, 9, 22, 10, 26, 55, 70]\n    for s in sucs:\n        filas = [x for x in todas if x[\"sucursal\"] == s]\n        ws = wb.create_sheet(_corto(s)[:31] or \"Pedido\")\n        for i, w in enumerate(anchos, 1):\n            ws.column_dimensions[L(i)].width = w\n        ws.freeze_panes = \"B5\"\n        ws.auto_filter.ref = f\"A4:L{4 + max(len(filas), 1)}\"\n        ws.append([c(ws, f\"Pedido sugerido de {_corto(s)}\", F_T)])\n        ws.append([c(ws, f\"{empresa_nombre} · {_encabezado(r)}\" if empresa_nombre else _encabezado(r), F_S)])\n        ws.append([c(ws, \"Según su venta por día hábil y lo que pide prestado a otras sucursales. 'Pedir' se surte así: 1) lo que otra sucursal tiene \"",
   "    sucs = [sucursal] if sucursal else sorted({x[\"sucursal\"] for x in todas})\n    if not sucs:\n        sucs = [\"Sin pedido\"]\n    anchos = [44, 16, 11, 9, 12, 9, 9, 10, 22, 10, 26, 55, 70]\n    for s in sucs:\n        filas = [x for x in todas if x[\"sucursal\"] == s]\n        ws = wb.create_sheet(_corto(s)[:31] or \"Pedido\")\n        for i, w in enumerate(anchos, 1):\n            ws.column_dimensions[L(i)].width = w\n        ws.freeze_panes = \"B5\"\n        ws.auto_filter.ref = f\"A4:M{4 + max(len(filas), 1)}\"\n        ws.append([c(ws, f\"Pedido sugerido de {_corto(s)}\", F_T)])\n        ws.append([c(ws, f\"{empresa_nombre} · {_encabezado(r)}\" if empresa_nombre else _encabezado(r), F_S)])\n        ws.append([c(ws, \"Según su venta por día hábil y lo que pide prestado a otras sucursales. 'Pedir' se surte así: 1) lo que otra sucursal tiene \""
  ],
  [
   "        for x in filas:\n            ws.append([c(ws, x[\"articulo\"], F_B), c(ws, x[\"clave\"]), c(ws, x[\"venta_semana\"], fmt=\"0.0\"), c(ws, x[\"existencia\"], fmt=ENT),\n                       c(ws, x[\"alcanza\"], fmt=\"0.0\"), c(ws, x[\"pedir\"], F_B, AMAR, fmt=ENT), c(ws, x[\"de_cedis\"] or None, fmt=ENT),\n                       c(ws, x[\"de_sucursales\"] or None), c(ws, x[\"por_comprar\"] or None, fmt=ENT), c(ws, x[\"pide_a\"] or None, al=AW),\n                       c(ws, x.get(\"otras\") or None, al=AW), c(ws, x[\"motivo\"], al=AW)])\n            n += 1\n        if filas:\n            ws.append([c(ws, \"TOTAL\", F_B), c(ws, f\"{len(filas)} artículos\", F_B), c(ws, \"\"), c(ws, \"\"), c(ws, \"\"),\n                       c(ws, f\"=SUM(F5:F{n - 1})\", F_B, AMAR, fmt=ENT), c(ws, f\"=SUM(G5:G{n - 1})\", F_B, fmt=ENT), c(ws, \"\"),\n                       c(ws, f\"=SUM(I5:I{n - 1})\", F_B, fmt=ENT)])\n        else:\n            ws.append([c(ws, \"No necesita pedir nada con estos filtros.\")])\n    try:",
   "        for x in filas:\n            ws.append([c(ws, x[\"articulo\"], F_B), c(ws, x[\"clave\"]), c(ws, x[\"venta_semana\"], fmt=\"0.0\"), c(ws, x[\"existencia\"], fmt=ENT),\n                       c(ws, x[\"alcanza\"], fmt=\"0.0\"), c(ws, x[\"pedir\"], F_B, AMAR, fmt=ENT), c(ws, x[\"de_cedis\"] or None, fmt=ENT),\n                       c(ws, x.get(\"cedis_tiene\", 0), fmt=\"#,##0\"), c(ws, x[\"de_sucursales\"] or None), c(ws, x[\"por_comprar\"] or None, fmt=ENT), c(ws, x[\"pide_a\"] or None, al=AW),\n                       c(ws, x.get(\"otras\") or None, al=AW), c(ws, x[\"motivo\"], al=AW)])\n            n += 1\n        if filas:\n            ws.append([c(ws, \"TOTAL\", F_B), c(ws, f\"{len(filas)} artículos\", F_B), c(ws, \"\"), c(ws, \"\"), c(ws, \"\"),\n                       c(ws, f\"=SUM(F5:F{n - 1})\", F_B, AMAR, fmt=ENT), c(ws, f\"=SUM(G5:G{n - 1})\", F_B, fmt=ENT), c(ws, \"\"), c(ws, \"\"),\n                       c(ws, f\"=SUM(J5:J{n - 1})\", F_B, fmt=ENT)])\n        else:\n            ws.append([c(ws, \"No necesita pedir nada con estos filtros.\")])\n    try:"
  ],
  [
   "    doc = SimpleDocTemplate(buf, pagesize=landscape(letter), leftMargin=0.4 * inch, rightMargin=0.4 * inch, topMargin=0.4 * inch,\n                            bottomMargin=0.4 * inch, title=\"Pedido sugerido por sucursal\")\n    cols = [(\"Artículo\", 0.20), (\"Clave\", 0.08), (\"Vende por semana\", 0.06), (\"Tiene\", 0.05), (\"Alcanza (días)\", 0.06), (\"Pedir\", 0.05),\n            (\"De CEDIS\", 0.05), (\"De otra sucursal\", 0.10), (\"Por comprar\", 0.06), (\"Pidió prestado a\", 0.10),\n            (\"Otras sucursales: cuánto se les puede pedir\", 0.19)]\n    n0 = lambda v: \"\" if not v else f\"{v:,.0f}\"\n    story = []\n    for k, s in enumerate(sucs or [\"—\"]):",
   "    doc = SimpleDocTemplate(buf, pagesize=landscape(letter), leftMargin=0.4 * inch, rightMargin=0.4 * inch, topMargin=0.4 * inch,\n                            bottomMargin=0.4 * inch, title=\"Pedido sugerido por sucursal\")\n    cols = [(\"Artículo\", 0.20), (\"Clave\", 0.08), (\"Vende por semana\", 0.06), (\"Tiene\", 0.05), (\"Alcanza (días)\", 0.06), (\"Pedir\", 0.05),\n            (\"De CEDIS\", 0.05), (\"CEDIS tiene\", 0.05), (\"De otra sucursal\", 0.09), (\"Por comprar\", 0.05), (\"Pidió prestado a\", 0.10),\n            (\"Otras sucursales: cuánto se les puede pedir\", 0.16)]\n    n0 = lambda v: \"\" if not v else f\"{v:,.0f}\"\n    story = []\n    for k, s in enumerate(sucs or [\"—\"]):"
  ],
  [
   "        for x in filas:\n            datos.append([Paragraph(escape(x[\"articulo\"]), p), Paragraph(escape(x[\"clave\"] or \"\"), p), Paragraph(f\"{x['venta_semana']:.1f}\", pd),\n                          Paragraph(n0(x[\"existencia\"]) or \"0\", pd), Paragraph(\"—\" if x[\"alcanza\"] is None else f\"{x['alcanza']:.1f}\", pd),\n                          Paragraph(f\"<b>{x['pedir']:,}</b>\", pd), Paragraph(n0(x[\"de_cedis\"]), pd), Paragraph(escape(x[\"de_sucursales\"]), p),\n                          Paragraph(n0(x[\"por_comprar\"]), pd), Paragraph(escape(x[\"pide_a\"]), p), Paragraph(escape(x.get(\"otras\") or \"\"), p)])\n        if len(datos) == 1:\n            datos.append([Paragraph(\"No necesita pedir nada con estos filtros.\", p)] + [\"\"] * (len(cols) - 1))",
   "        for x in filas:\n            datos.append([Paragraph(escape(x[\"articulo\"]), p), Paragraph(escape(x[\"clave\"] or \"\"), p), Paragraph(f\"{x['venta_semana']:.1f}\", pd),\n                          Paragraph(n0(x[\"existencia\"]) or \"0\", pd), Paragraph(\"—\" if x[\"alcanza\"] is None else f\"{x['alcanza']:.1f}\", pd),\n                          Paragraph(f\"<b>{x['pedir']:,}</b>\", pd), Paragraph(n0(x[\"de_cedis\"]), pd), Paragraph(f\"{x.get('cedis_tiene', 0):,}\", pd), Paragraph(escape(x[\"de_sucursales\"]), p),\n                          Paragraph(n0(x[\"por_comprar\"]), pd), Paragraph(escape(x[\"pide_a\"]), p), Paragraph(escape(x.get(\"otras\") or \"\"), p)])\n        if len(datos) == 1:\n            datos.append([Paragraph(\"No necesita pedir nada con estos filtros.\", p)] + [\"\"] * (len(cols) - 1))"
  ]
 ],
 "frontend/index.html": [
  [
   "    comprar: [['Artículo', x => `<b>${escapeHtml(x.articulo)}</b><div style=\"font-size:10px; color:var(--muted);\">${escapeHtml(x.clave || '')}</div>`], ['Marca / proveedor', x => `<b>${escapeHtml(x.marca || '')}</b><div style=\"font-size:10px; color:var(--muted);\">${escapeHtml(x.proveedor || '')}</div>`], ['Venta por semana', x => _surNum(x.vd_red)], ['Hay en total', x => _surNum(x.existencia_red)], ['Para sucursales', x => _surNum(x.para_sucursales)], ['Para CEDIS', x => _surNum(x.para_cedis)], ['Ya pedido (OC)', x => x.ya_pedido ? `<span title=\"${escapeHtml(x.oc_pendientes || '')}\">${_surNum(x.ya_pedido)}</span>` : '—'], ['Comprar', x => `<b style=\"color:var(--copper);\">${_surNum(x.comprar)}</b>`], ['Costo', x => x.costo == null ? '—' : _surDinero(x.costo)], ['Importe', x => x.importe == null ? '—' : _surDinero(x.importe)], ['Por qué', x => escapeHtml(x.motivo)]],\n    traspaso_frecuente: [['Sucursal', x => `<b>${escapeHtml(x.sucursal)}</b>`], ['Artículo', x => escapeHtml(x.articulo)], ['Traspasos', x => _surNum(x.traspasos)], ['Recibió', x => _surNum(x.recibido)], ['Vendió', x => _surNum(x.vendido)], ['Tiene', x => _surNum(x.existencia)], ['De dónde vino', x => escapeHtml(x.de_donde)], ['Recomendación', x => escapeHtml(x.recomendacion)]],\n    traspaso_no_vende: [['Sucursal', x => `<b>${escapeHtml(x.sucursal)}</b>`], ['Artículo', x => escapeHtml(x.articulo)], ['Traspasos', x => _surNum(x.traspasos)], ['Recibió', x => _surNum(x.recibido)], ['Vendió', x => `<b style=\"color:var(--copper);\">${_surNum(x.vendido)}</b>`], ['Tiene', x => _surNum(x.existencia)], ['De dónde vino', x => escapeHtml(x.de_donde)], ['Recomendación', x => escapeHtml(x.recomendacion)]],\n    pedidos: [['Artículo', x => `<b>${escapeHtml(x.articulo)}</b><div style=\"font-size:10px; color:var(--muted);\">${escapeHtml(x.clave || '')}</div>`], ['Vende por semana', x => _surNum(x.venta_semana)], ['Tiene', x => _surNum(x.existencia)], ['Le alcanza', x => x.alcanza == null ? '—' : `${_surNum(x.alcanza)} días`], ['Pedir', x => `<b style=\"color:var(--copper);\">${_surNum(x.pedir)}</b>`], ['De CEDIS', x => x.de_cedis ? _surNum(x.de_cedis) : '—'], ['De otra sucursal', x => escapeHtml(x.de_sucursales || '—')], ['Por comprar', x => x.por_comprar ? _surNum(x.por_comprar) : '—'], ['Pidió prestado a', x => x.pide_a ? `${escapeHtml(x.pide_a)}<div style=\"font-size:10px; color:var(--muted);\">${x.traspasos} traspaso(s)</div>` : '—'], ['Otras sucursales (cuánto se les puede pedir sin afectarlas)', x => x.otras ? x.otras.split(' · ').map(t => `<div style=\"margin-bottom:3px; ${/no pedirle/.test(t) ? 'color:var(--copper);' : ''}\">${escapeHtml(t)}</div>`).join('') : '—'], ['Por qué', x => escapeHtml(x.motivo)]],\n    parado: [['Sucursal', x => `<b>${escapeHtml(x.sucursal)}</b>`], ['Artículo', x => escapeHtml(x.articulo)], ['Clave', x => escapeHtml(x.clave || '')], ['Existencia', x => _surNum(x.existencia)], ['Recomendación', x => escapeHtml(x.recomendacion)]],\n    atipicas: [['Sucursal', x => `<b>${escapeHtml(x.sucursal)}</b>`], ['Artículo', x => `${escapeHtml(x.articulo)}<div style=\"font-size:10px; color:var(--muted);\">${escapeHtml(x.clave || '')}</div>`], ['Semana del', x => escapeHtml(x.fecha)], ['Piezas esa semana', x => `<b>${_surNum(x.piezas)}</b>`], ['Se tomaron', x => _surNum(x.se_tomaron)], ['Por qué', x => escapeHtml(x.motivo)]],\n  }[sec[0]];",
   "    comprar: [['Artículo', x => `<b>${escapeHtml(x.articulo)}</b><div style=\"font-size:10px; color:var(--muted);\">${escapeHtml(x.clave || '')}</div>`], ['Marca / proveedor', x => `<b>${escapeHtml(x.marca || '')}</b><div style=\"font-size:10px; color:var(--muted);\">${escapeHtml(x.proveedor || '')}</div>`], ['Venta por semana', x => _surNum(x.vd_red)], ['Hay en total', x => _surNum(x.existencia_red)], ['Para sucursales', x => _surNum(x.para_sucursales)], ['Para CEDIS', x => _surNum(x.para_cedis)], ['Ya pedido (OC)', x => x.ya_pedido ? `<span title=\"${escapeHtml(x.oc_pendientes || '')}\">${_surNum(x.ya_pedido)}</span>` : '—'], ['Comprar', x => `<b style=\"color:var(--copper);\">${_surNum(x.comprar)}</b>`], ['Costo', x => x.costo == null ? '—' : _surDinero(x.costo)], ['Importe', x => x.importe == null ? '—' : _surDinero(x.importe)], ['Por qué', x => escapeHtml(x.motivo)]],\n    traspaso_frecuente: [['Sucursal', x => `<b>${escapeHtml(x.sucursal)}</b>`], ['Artículo', x => escapeHtml(x.articulo)], ['Traspasos', x => _surNum(x.traspasos)], ['Recibió', x => _surNum(x.recibido)], ['Vendió', x => _surNum(x.vendido)], ['Tiene', x => _surNum(x.existencia)], ['De dónde vino', x => escapeHtml(x.de_donde)], ['Recomendación', x => escapeHtml(x.recomendacion)]],\n    traspaso_no_vende: [['Sucursal', x => `<b>${escapeHtml(x.sucursal)}</b>`], ['Artículo', x => escapeHtml(x.articulo)], ['Traspasos', x => _surNum(x.traspasos)], ['Recibió', x => _surNum(x.recibido)], ['Vendió', x => `<b style=\"color:var(--copper);\">${_surNum(x.vendido)}</b>`], ['Tiene', x => _surNum(x.existencia)], ['De dónde vino', x => escapeHtml(x.de_donde)], ['Recomendación', x => escapeHtml(x.recomendacion)]],\n    pedidos: [['Artículo', x => `<b>${escapeHtml(x.articulo)}</b><div style=\"font-size:10px; color:var(--muted);\">${escapeHtml(x.clave || '')}</div>`], ['Vende por semana', x => _surNum(x.venta_semana)], ['Tiene', x => _surNum(x.existencia)], ['Le alcanza', x => x.alcanza == null ? '—' : `${_surNum(x.alcanza)} días`], ['Pedir', x => `<b style=\"color:var(--copper);\">${_surNum(x.pedir)}</b>`], ['De CEDIS', x => x.de_cedis ? _surNum(x.de_cedis) : '—'], ['CEDIS tiene', x => `<span style=\"color:${(x.cedis_tiene || 0) > 0 ? 'var(--text)' : 'var(--muted)'};\">${_surNum(x.cedis_tiene || 0)}</span>`], ['De otra sucursal', x => escapeHtml(x.de_sucursales || '—')], ['Por comprar', x => x.por_comprar ? _surNum(x.por_comprar) : '—'], ['Pidió prestado a', x => x.pide_a ? `${escapeHtml(x.pide_a)}<div style=\"font-size:10px; color:var(--muted);\">${x.traspasos} traspaso(s)</div>` : '—'], ['Otras sucursales (cuánto se les puede pedir sin afectarlas)', x => x.otras ? x.otras.split(' · ').map(t => `<div style=\"margin-bottom:3px; ${/no pedirle/.test(t) ? 'color:var(--copper);' : ''}\">${escapeHtml(t)}</div>`).join('') : '—'], ['Por qué', x => escapeHtml(x.motivo)]],\n    parado: [['Sucursal', x => `<b>${escapeHtml(x.sucursal)}</b>`], ['Artículo', x => escapeHtml(x.articulo)], ['Clave', x => escapeHtml(x.clave || '')], ['Existencia', x => _surNum(x.existencia)], ['Recomendación', x => escapeHtml(x.recomendacion)]],\n    atipicas: [['Sucursal', x => `<b>${escapeHtml(x.sucursal)}</b>`], ['Artículo', x => `${escapeHtml(x.articulo)}<div style=\"font-size:10px; color:var(--muted);\">${escapeHtml(x.clave || '')}</div>`], ['Semana del', x => escapeHtml(x.fecha)], ['Piezas esa semana', x => `<b>${_surNum(x.piezas)}</b>`], ['Se tomaron', x => _surNum(x.se_tomaron)], ['Por qué', x => escapeHtml(x.motivo)]],\n  }[sec[0]];"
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
