# -*- coding: utf-8 -*-
"""Dashboard → Descuentos otorgados: cuenta las ventas reales de PV (tipo V no canceladas; antes ESTATUS=S solo tomaba órdenes y dejaba fuera Corporativo, Laboratorio, CEDIS y Eventos), agrega vendedor y botón 📊 Descargar Excel (por sucursal, por vendedor y detalle). Correr con:  py -3 fix_descuentos_pv_excel_corporativo.py"""
import os, sys

NOMBRE = 'fix_descuentos_pv_excel_corporativo.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip.py'

ARCHIVOS = {
 "backend/microsip.py": [
  [
   "def obtener_descuentos_pv(config: dict, fecha_inicio: str, fecha_fin: str):\n    \"\"\"Descuento total (en dinero) por sucursal entre fecha_inicio (incluida)\n    y fecha_fin (excluida), y los 50 descuentos más altos otorgados en cada\n    una, con el cliente y el monto del ticket.\"\"\"\n    con = _conectar(config)\n    cur = con.cursor()\n\n    cur.execute(\"\"\"\n        SELECT p.SUCURSAL_ID, COALESCE(s.NOMBRE, 'Sin sucursal'), SUM(d.DSCTO_ART + d.DSCTO_EXTRA), SUM(d.PRECIO_TOTAL_NETO)\n        FROM DOCTOS_PV_DET d\n        JOIN DOCTOS_PV p ON p.DOCTO_PV_ID = d.DOCTO_PV_ID\n        LEFT JOIN SUCURSALES s ON s.SUCURSAL_ID = p.SUCURSAL_ID\n        WHERE p.FECHA >= ? AND p.FECHA < ? AND p.ESTATUS = 'S'\n        GROUP BY p.SUCURSAL_ID, s.NOMBRE\n    \"\"\", (fecha_inicio, fecha_fin))\n    totales = {}\n    for sucursal_id, nombre, descuento, venta_total in cur.fetchall():\n        totales[sucursal_id] = {\n            \"sucursal_id\": sucursal_id,\n            \"sucursal\": (nombre or \"Sin sucursal\").strip(),\n            \"descuento_total\": float(descuento or 0),\n            \"venta_total\": float(venta_total or 0),\n        }\n\n    cur.execute(\"\"\"\n        SELECT p.SUCURSAL_ID, COALESCE(c.NOMBRE, 'Público en general'),\n               p.FOLIO, p.FECHA, p.HORA, (d.DSCTO_ART + d.DSCTO_EXTRA), d.PRECIO_TOTAL_NETO, p.DSCTO_PCTJE\n        FROM DOCTOS_PV_DET d\n        JOIN DOCTOS_PV p ON p.DOCTO_PV_ID = d.DOCTO_PV_ID\n        LEFT JOIN CLIENTES c ON c.CLIENTE_ID = p.CLIENTE_ID\n        WHERE p.FECHA >= ? AND p.FECHA < ? AND p.ESTATUS = 'S' AND (d.DSCTO_ART + d.DSCTO_EXTRA) > 0\n        ORDER BY (d.DSCTO_ART + d.DSCTO_EXTRA) DESC\n    \"\"\", (fecha_inicio, fecha_fin))\n    filas = cur.fetchall()\n    con.close()\n\n    # Como la consulta ya viene ordenada de mayor a menor descuento, ir\n    # repartiendo cada fila en su sucursal y cortar en 50 mantiene el orden\n    # correcto dentro de cada sucursal sin tener que reordenar después.\n    por_sucursal_desc = {}\n    for sucursal_id, cliente, folio, fecha, hora, descuento, monto, pctje_docto in filas:\n        lista = por_sucursal_desc.setdefault(sucursal_id, [])\n        if len(lista) >= 50:\n            continue\n        lista.append({\n            \"cliente\": (cliente or \"Público en general\").strip(),\n            \"folio\": folio,\n            \"fecha\": str(fecha)[:10] if fecha else None,\n            \"hora\": str(hora)[:8] if hora else None,\n            \"descuento\": float(descuento or 0),\n            \"monto\": float(monto or 0),\n            # Porcentaje real del documento en Microsip (no uno calculado\n            # por nosotros) — es el mismo % para todas las líneas de un\n            # mismo ticket, porque el descuento se aplica a nivel documento.\n            \"porcentaje\": float(pctje_docto or 0),\n        })\n\n    resultado = []\n    for sucursal_id, datos in sorted(totales.items(), key=lambda kv: -kv[1][\"descuento_total\"]):\n        datos = dict(datos)\n        datos[\"top_descuentos\"] = por_sucursal_desc.get(sucursal_id, [])\n        resultado.append(datos)\n\n    total_general = sum(d[\"descuento_total\"] for d in resultado)\n    return {\"por_sucursal\": resultado, \"total_general\": total_general}\n\n\n",
   "def obtener_descuentos_pv(config: dict, fecha_inicio: str, fecha_fin: str):\n    \"\"\"Descuentos otorgados en Punto de Venta entre fecha_inicio (incluida) y fecha_fin (excluida).\n\n    Cuenta solo las VENTAS de mostrador (DOCTOS_PV.TIPO_DOCTO = 'V') que no se cancelaron\n    (FECHA_HORA_CANCELACION IS NULL). Antes se filtraba con ESTATUS = 'S', que en Microsip solo\n    cumplen las órdenes (tipo 'O') de 13 Sur, Dentigo y 33 Pte: dejaba fuera Corporativo,\n    Laboratorio, CEDIS y Eventos, y no eran las ventas. Las facturas de PV (tipo 'F') no se suman\n    porque todas vienen de tickets que ya están contados (DOCTOS_PV_LIGAS).\n\n    Regresa por sucursal: total vendido, descuento, top 50 descuentos y descuento por vendedor;\n    y \"detalle\" con todas las líneas con descuento (para el Excel).\"\"\"\n    con = _conectar(config)\n    cur = con.cursor()\n    cur.execute(\"\"\"\n        SELECT p.SUCURSAL_ID, COALESCE(s.NOMBRE, 'Sin sucursal'), SUM(d.DSCTO_ART + d.DSCTO_EXTRA), SUM(d.PRECIO_TOTAL_NETO)\n        FROM DOCTOS_PV_DET d\n        JOIN DOCTOS_PV p ON p.DOCTO_PV_ID = d.DOCTO_PV_ID\n        LEFT JOIN SUCURSALES s ON s.SUCURSAL_ID = p.SUCURSAL_ID\n        WHERE p.FECHA >= ? AND p.FECHA < ? AND p.TIPO_DOCTO = 'V' AND p.FECHA_HORA_CANCELACION IS NULL\n        GROUP BY p.SUCURSAL_ID, s.NOMBRE\n    \"\"\", (fecha_inicio, fecha_fin))\n    totales = {}\n    for sucursal_id, nombre, descuento, venta_total in cur.fetchall():\n        totales[sucursal_id] = {\n            \"sucursal_id\": sucursal_id,\n            \"sucursal\": (nombre or \"Sin sucursal\").strip(),\n            \"descuento_total\": float(descuento or 0),\n            \"venta_total\": float(venta_total or 0),\n        }\n    cur.close()\n\n    cur = con.cursor()\n    cur.execute(\"\"\"\n        SELECT p.SUCURSAL_ID, COALESCE(c.NOMBRE, 'Público en general'),\n               p.FOLIO, p.FECHA, p.HORA, (d.DSCTO_ART + d.DSCTO_EXTRA), d.PRECIO_TOTAL_NETO, p.DSCTO_PCTJE,\n               COALESCE(v.NOMBRE, vp.NOMBRE, ''), p.USUARIO_CREADOR, a.NOMBRE, d.CLAVE_ARTICULO, d.UNIDADES, d.PRECIO_UNITARIO, d.PCTJE_DSCTO\n        FROM DOCTOS_PV_DET d\n        JOIN DOCTOS_PV p ON p.DOCTO_PV_ID = d.DOCTO_PV_ID\n        LEFT JOIN CLIENTES c ON c.CLIENTE_ID = p.CLIENTE_ID\n        LEFT JOIN VENDEDORES v ON v.VENDEDOR_ID = d.VENDEDOR_ID\n        LEFT JOIN VENDEDORES vp ON vp.VENDEDOR_ID = p.VENDEDOR_ID\n        LEFT JOIN ARTICULOS a ON a.ARTICULO_ID = d.ARTICULO_ID\n        WHERE p.FECHA >= ? AND p.FECHA < ? AND p.TIPO_DOCTO = 'V' AND p.FECHA_HORA_CANCELACION IS NULL\n          AND (d.DSCTO_ART + d.DSCTO_EXTRA) > 0\n        ORDER BY (d.DSCTO_ART + d.DSCTO_EXTRA) DESC\n    \"\"\", (fecha_inicio, fecha_fin))\n    filas = cur.fetchall()\n    con.close()\n\n    por_sucursal_desc, por_vendedor, detalle = {}, {}, []\n    for (sucursal_id, cliente, folio, fecha, hora, descuento, monto, pctje_docto,\n         vendedor, usuario, articulo, clave, unidades, precio_u, pctje_linea) in filas:\n        vendedor = (vendedor or \"\").strip() or \"Sin vendedor\"\n        fila = {\n            \"cliente\": (cliente or \"Público en general\").strip(),\n            \"folio\": folio,\n            \"fecha\": str(fecha)[:10] if fecha else None,\n            \"hora\": str(hora)[:8] if hora else None,\n            \"descuento\": float(descuento or 0),\n            \"monto\": float(monto or 0),\n            # % del documento en Microsip (el mismo para todas las líneas del ticket).\n            \"porcentaje\": float(pctje_docto or 0),\n            \"vendedor\": vendedor,\n            \"capturo\": (usuario or \"\").strip(),\n        }\n        lista = por_sucursal_desc.setdefault(sucursal_id, [])\n        if len(lista) < 50:\n            lista.append(fila)\n        pv = por_vendedor.setdefault(sucursal_id, {}).setdefault(vendedor, {\"vendedor\": vendedor, \"descuento\": 0.0, \"lineas\": 0, \"tickets\": set()})\n        pv[\"descuento\"] += fila[\"descuento\"]\n        pv[\"lineas\"] += 1\n        pv[\"tickets\"].add(folio)\n        detalle.append({**fila, \"sucursal\": totales.get(sucursal_id, {}).get(\"sucursal\", \"Sin sucursal\"),\n                        \"clave\": (clave or \"\").strip(), \"articulo\": (articulo or \"\").strip(), \"unidades\": float(unidades or 0),\n                        \"precio_unitario\": float(precio_u or 0), \"pctje_linea\": float(pctje_linea or 0)})\n\n    resultado = []\n    for sucursal_id, datos in sorted(totales.items(), key=lambda kv: -kv[1][\"descuento_total\"]):\n        datos = dict(datos)\n        datos[\"top_descuentos\"] = por_sucursal_desc.get(sucursal_id, [])\n        datos[\"por_vendedor\"] = sorted(({\"vendedor\": x[\"vendedor\"], \"descuento\": x[\"descuento\"], \"lineas\": x[\"lineas\"],\n                                         \"tickets\": len(x[\"tickets\"])} for x in por_vendedor.get(sucursal_id, {}).values()),\n                                       key=lambda x: -x[\"descuento\"])\n        resultado.append(datos)\n\n    total_general = sum(d[\"descuento_total\"] for d in resultado)\n    return {\"por_sucursal\": resultado, \"total_general\": total_general, \"detalle\": detalle[:20000]}\n\n\n"
  ]
 ],
 "frontend/index.html": [
  [
   "      <button id=\"dashDescuentosTabDia\" class=\"secondary\" style=\"padding:4px 10px;\" onclick=\"cambiarPeriodoDescuentos('dia')\">Día</button>",
   "      <button class=\"secondary\" style=\"padding:4px 10px;\" onclick=\"exportarDescuentosExcel()\">📊 Descargar Excel</button>\n      <button id=\"dashDescuentosTabDia\" class=\"secondary\" style=\"padding:4px 10px;\" onclick=\"cambiarPeriodoDescuentos('dia')\">Día</button>"
  ],
  [
   "        <thead><tr><th>#</th><th>Cliente</th><th>Folio</th><th>Fecha / Hora</th><th>Descuento</th><th>% aplicado</th><th>Monto del ticket</th></tr></thead>",
   "        <thead><tr><th>#</th><th>Cliente</th><th>Vendedor</th><th>Folio</th><th>Fecha / Hora</th><th>Descuento</th><th>% aplicado</th><th>Monto del ticket</th></tr></thead>"
  ],
  [
   "              <td>${escapeHtml(v.cliente)}</td>\n              <td>${escapeHtml(v.folio || '—')}</td>",
   "              <td>${escapeHtml(v.cliente)}</td>\n              <td>${escapeHtml(v.vendedor || '—')}</td>\n              <td>${escapeHtml(v.folio || '—')}</td>"
  ],
  [
   "`).join('') : `<tr><td colspan=\"7\" class=\"empty-col\">— sin descuentos en esta sucursal —</td></tr>`}",
   "`).join('') : `<tr><td colspan=\"8\" class=\"empty-col\">— sin descuentos en esta sucursal —</td></tr>`}"
  ],
  [
   "  const pagina = lista.slice(inicio, inicio + porPagina);\n  cont.innerHTML = `\n    <div style=\"overflow-x:auto;\">",
   "  const pagina = lista.slice(inicio, inicio + porPagina);\n  const vendedores = (sucursal && sucursal.por_vendedor) || [];\n  cont.innerHTML = `\n    ${vendedores.length ? `<h4 style=\"margin:0 0 6px; font-size:13px;\">Descuento por vendedor</h4>\n    <div style=\"overflow-x:auto; margin-bottom:14px;\"><table class=\"users\">\n      <thead><tr><th>Vendedor</th><th>Tickets</th><th>Líneas</th><th>Descuento</th></tr></thead>\n      <tbody>${vendedores.map(x => `<tr><td>${escapeHtml(x.vendedor)}</td><td>${x.tickets}</td><td>${x.lineas}</td><td>$${x.descuento.toLocaleString('es-MX', {minimumFractionDigits:2})}</td></tr>`).join('')}</tbody>\n    </table></div>` : ''}\n    <div style=\"overflow-x:auto;\">"
  ],
  [
   "function cambiarPaginaDescuentos(delta) {",
   "// 📊 Excel de descuentos: por sucursal, por vendedor y todas las líneas con descuento del periodo.\nfunction exportarDescuentosExcel() {\n  if (typeof XLSX === 'undefined') { alert('No se pudo cargar el generador de Excel — revisa tu conexión e intenta de nuevo.'); return; }\n  const d = DESCUENTOS_DATOS_ACTUALES;\n  if (!d || !d.por_sucursal || !d.por_sucursal.length) { alert('No hay descuentos que exportar en este periodo.'); return; }\n  const periodo = String(d.fecha || '');\n  const libro = XLSX.utils.book_new();\n  const r2 = n => Math.round((n || 0) * 100) / 100;\n  XLSX.utils.book_append_sheet(libro, XLSX.utils.json_to_sheet(d.por_sucursal.map(s => ({\n    'Sucursal': s.sucursal, 'Monto vendido': r2(s.venta_total), 'Descuento total': r2(s.descuento_total),\n    '% del vendido': s.venta_total ? r2(s.descuento_total / (s.venta_total + s.descuento_total) * 100) : 0,\n  })).concat([{ 'Sucursal': 'TOTAL', 'Monto vendido': r2(d.por_sucursal.reduce((a, x) => a + x.venta_total, 0)), 'Descuento total': r2(d.total_general) }])), 'Por sucursal');\n  const vend = [];\n  d.por_sucursal.forEach(s => (s.por_vendedor || []).forEach(v => vend.push({ 'Sucursal': s.sucursal, 'Vendedor': v.vendedor, 'Tickets': v.tickets, 'Líneas': v.lineas, 'Descuento': r2(v.descuento) })));\n  XLSX.utils.book_append_sheet(libro, XLSX.utils.json_to_sheet(vend.length ? vend : [{ 'Sucursal': '', 'Vendedor': '', 'Tickets': 0, 'Líneas': 0, 'Descuento': 0 }]), 'Por vendedor');\n  const det = (d.detalle || []).map(x => ({\n    'Sucursal': x.sucursal, 'Fecha': x.fecha || '', 'Hora': x.hora || '', 'Folio': x.folio || '', 'Cliente': x.cliente,\n    'Vendedor': x.vendedor, 'Capturó': x.capturo || '', 'Clave': x.clave || '', 'Artículo': x.articulo || '', 'Unidades': x.unidades,\n    'Precio unitario': r2(x.precio_unitario), '% desc. línea': r2(x.pctje_linea), '% desc. ticket': r2(x.porcentaje),\n    'Descuento': r2(x.descuento), 'Importe neto': r2(x.monto),\n  }));\n  XLSX.utils.book_append_sheet(libro, XLSX.utils.json_to_sheet(det.length ? det : [{ 'Sucursal': 'Sin descuentos' }]), 'Detalle');\n  XLSX.writeFile(libro, `Descuentos_PV_${periodo || new Date().toISOString().slice(0, 10)}.xlsx`);\n}\n\nfunction cambiarPaginaDescuentos(delta) {"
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
