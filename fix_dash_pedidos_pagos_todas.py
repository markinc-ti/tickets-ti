# -*- coding: utf-8 -*-
"""Agrega la opcion Todas las sucursales a la consulta de pedidos % pagado (web y app). Requiere haber corrido antes fix_dash_pedidos_pagos2.py.
Correr en la carpeta del repo tickets-ti: py -3 fix_dash_pedidos_pagos_todas.py"""
import os, sys

NOMBRE = 'Dash pedidos pagados: opcion Todas las sucursales'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_pedidos_pagos.py'

ARCHIVOS = {
 "backend/direccion.py": [
  [
   "    \"\"\"Pedidos pendientes con lo pagado (anticipos del cliente en Punto de Venta) y su orden de compra.\"\"\"\n    import microsip_pedidos_pagos as mpp\n    ini, fin, et = rango_periodo(p.get(\"periodo\"), \"todo\")\n    r = mpp.reporte(cfg, int(p[\"sucursal_venta\"]), ini, fin)\n    ped = r[\"pedidos\"]\n    total = round(sum(x[\"total\"] for x in ped), 2)\n    pagado = round(sum(x[\"pagado\"] for x in ped), 2)\n    filas = [{\"folio\": x[\"folio\"], \"fecha\": _iso(x[\"fecha\"]), \"cliente\": x[\"cliente\"], \"total\": x[\"total\"], \"pagado\": x[\"pagado\"],\n              \"porcentaje\": x[\"porcentaje\"], \"saldo\": x[\"saldo\"], \"oc\": x[\"oc\"]} for x in ped]\n    sub = et\n    if r.get(\"errores\"):\n        sub = f\"{et} · Aviso: no se pudo leer \" + \", \".join(r[\"errores\"])\n    return {\"subtitulo\": sub,",
   "    \"\"\"Pedidos pendientes con lo pagado (anticipos del cliente en Punto de Venta) y su orden de compra.\"\"\"\n    import microsip_pedidos_pagos as mpp\n    ini, fin, et = rango_periodo(p.get(\"periodo\"), \"todo\")\n    suc = str(p.get(\"sucursal_venta\") or \"\").strip()\n    todas = suc in (\"\", \"todas\")\n    r = mpp.reporte(cfg, None if todas else int(suc), ini, fin)\n    ped = r[\"pedidos\"]\n    total = round(sum(x[\"total\"] for x in ped), 2)\n    pagado = round(sum(x[\"pagado\"] for x in ped), 2)\n    nombres_suc = {}\n    if todas:\n        try:\n            nombres_suc = {s[\"sucursal_id\"]: s[\"nombre\"] for s in microsip.listar_sucursales_venta(cfg)}\n        except Exception:\n            pass\n    filas = [{\"folio\": x[\"folio\"], \"fecha\": _iso(x[\"fecha\"]), \"cliente\": x[\"cliente\"], \"total\": x[\"total\"], \"pagado\": x[\"pagado\"],\n              \"porcentaje\": x[\"porcentaje\"], \"saldo\": x[\"saldo\"], \"oc\": x[\"oc\"],\n              \"sucursal\": nombres_suc.get(x.get(\"sucursal_id\"), \"\")} for x in ped]\n    sub = f\"Todas las sucursales · {et}\" if todas else et\n    if r.get(\"errores\"):\n        sub = f\"{et} · Aviso: no se pudo leer \" + \", \".join(r[\"errores\"])\n    return {\"subtitulo\": sub,"
  ],
  [
   "                        {\"etiqueta\": \"Pagado\", \"valor\": pagado, \"formato\": \"dinero\"},\n                        {\"etiqueta\": \"% pagado\", \"valor\": round(pagado * 100 / total, 1) if total else 0, \"formato\": \"porcentaje\"}],\n            \"tablas\": [{\"titulo\": \"Pedidos\", \"columnas\": [_col(\"folio\", \"Pedido\"), _col(\"fecha\", \"Fecha\", \"fecha\"), _col(\"cliente\", \"Cliente\"),\n                                                           _col(\"total\", \"Total con IVA\", \"dinero\"), _col(\"pagado\", \"Pagado\", \"dinero\"),\n                                                           _col(\"porcentaje\", \"% pagado\", \"porcentaje\"), _col(\"saldo\", \"Falta\", \"dinero\"),\n                                                           _col(\"oc\", \"Orden de compra\")],",
   "                        {\"etiqueta\": \"Pagado\", \"valor\": pagado, \"formato\": \"dinero\"},\n                        {\"etiqueta\": \"% pagado\", \"valor\": round(pagado * 100 / total, 1) if total else 0, \"formato\": \"porcentaje\"}],\n            \"tablas\": [{\"titulo\": \"Pedidos\", \"columnas\": [_col(\"folio\", \"Pedido\"), _col(\"fecha\", \"Fecha\", \"fecha\"), _col(\"cliente\", \"Cliente\"),\n                                                           *([_col(\"sucursal\", \"Sucursal\")] if todas else []),\n                                                           _col(\"total\", \"Total con IVA\", \"dinero\"), _col(\"pagado\", \"Pagado\", \"dinero\"),\n                                                           _col(\"porcentaje\", \"% pagado\", \"porcentaje\"), _col(\"saldo\", \"Falta\", \"dinero\"),\n                                                           _col(\"oc\", \"Orden de compra\")],"
  ],
  [
   "                     \"permite_rango\": True}], \"fn\": _c_pedidos},\n    {\"clave\": \"pedidos_pagos\", \"titulo\": \"Pedidos: % pagado y orden de compra\", \"icono\": \"pedidos\",\n     \"descripcion\": \"Cuánto lleva pagado cada pedido pendiente (anticipos del cliente) y si ya tiene orden de compra.\",\n     \"parametros\": [{\"clave\": \"sucursal_venta\", \"tipo\": \"sucursal_venta\", \"etiqueta\": \"Sucursal\", \"requerido\": True},\n                    {\"clave\": \"periodo\", \"tipo\": \"periodo\", \"etiqueta\": \"Periodo\", \"defecto\": \"todo\", \"permite_todo\": True,\n                     \"permite_rango\": True}], \"fn\": _c_pedidos_pagos},\n    {\"clave\": \"descuentos\", \"titulo\": \"Descuentos otorgados\", \"icono\": \"descuento\",",
   "                     \"permite_rango\": True}], \"fn\": _c_pedidos},\n    {\"clave\": \"pedidos_pagos\", \"titulo\": \"Pedidos: % pagado y orden de compra\", \"icono\": \"pedidos\",\n     \"descripcion\": \"Cuánto lleva pagado cada pedido pendiente (anticipos del cliente) y si ya tiene orden de compra.\",\n     \"parametros\": [{\"clave\": \"sucursal_venta\", \"tipo\": \"sucursal_venta_todas\", \"etiqueta\": \"Sucursal\", \"requerido\": True,\n                     \"defecto\": \"todas\"},\n                    {\"clave\": \"periodo\", \"tipo\": \"periodo\", \"etiqueta\": \"Periodo\", \"defecto\": \"todo\", \"permite_todo\": True,\n                     \"permite_rango\": True}], \"fn\": _c_pedidos_pagos},\n    {\"clave\": \"descuentos\", \"titulo\": \"Descuentos otorgados\", \"icono\": \"descuento\","
  ],
  [
   "        return [{\"valor\": v, \"etiqueta\": e} for v, e in PERIODOS]\n    if tipo == \"sucursal_venta\":\n        return [{\"valor\": str(s[\"sucursal_id\"]), \"etiqueta\": s[\"nombre\"]} for s in microsip.listar_sucursales_venta(cfg)]\n    if tipo == \"almacen\":\n        return [{\"valor\": str(a[\"almacen_id\"]), \"etiqueta\": a[\"nombre\"]} for a in microsip.listar_almacenes(cfg)]\n    raise KeyError(tipo)",
   "        return [{\"valor\": v, \"etiqueta\": e} for v, e in PERIODOS]\n    if tipo == \"sucursal_venta\":\n        return [{\"valor\": str(s[\"sucursal_id\"]), \"etiqueta\": s[\"nombre\"]} for s in microsip.listar_sucursales_venta(cfg)]\n    if tipo == \"sucursal_venta_todas\":\n        return [{\"valor\": \"todas\", \"etiqueta\": \"Todas las sucursales\"}] + opciones(\"sucursal_venta\", cfg)\n    if tipo == \"almacen\":\n        return [{\"valor\": str(a[\"almacen_id\"]), \"etiqueta\": a[\"nombre\"]} for a in microsip.listar_almacenes(cfg)]\n    raise KeyError(tipo)"
  ]
 ],
 "frontend/index.html": [
  [
   "  try {\n    if (!PEDIDOS_PEND_SUCURSALES_CACHE) PEDIDOS_PEND_SUCURSALES_CACHE = (await api('/api/dashboard/sucursales-venta')).sucursales;\n    const sel = document.getElementById('ppagSucursal');\n    if (!PEDIDOS_PEND_SUCURSALES_CACHE.length) { sel.innerHTML = '<option value=\"\">— sin sucursales —</option>'; return; }\n    const elegida = PEDIDOS_PEND_SUCURSAL_SELECCIONADA ?? PEDIDOS_PEND_SUCURSALES_CACHE[0].sucursal_id;\n    sel.innerHTML = PEDIDOS_PEND_SUCURSALES_CACHE.map(s => `<option value=\"${s.sucursal_id}\" ${s.sucursal_id === elegida ? 'selected' : ''}>${escapeHtml(s.nombre)}</option>`).join('');\n    await cargarPedidosPagos();\n  } catch (e) {\n    document.getElementById('ppagContenido').innerHTML = `<p style=\"font-size:12px; color:var(--copper);\">${escapeHtml(e.message)}</p>`;",
   "  try {\n    if (!PEDIDOS_PEND_SUCURSALES_CACHE) PEDIDOS_PEND_SUCURSALES_CACHE = (await api('/api/dashboard/sucursales-venta')).sucursales;\n    const sel = document.getElementById('ppagSucursal');\n    sel.innerHTML = '<option value=\"todas\" selected>— Todas las sucursales —</option>' +\n      PEDIDOS_PEND_SUCURSALES_CACHE.map(s => `<option value=\"${s.sucursal_id}\">${escapeHtml(s.nombre)}</option>`).join('');\n    await cargarPedidosPagos();\n  } catch (e) {\n    document.getElementById('ppagContenido').innerHTML = `<p style=\"font-size:12px; color:var(--copper);\">${escapeHtml(e.message)}</p>`;"
  ],
  [
   "  const filtro = document.getElementById('ppagFiltro').value;\n  const q = (document.getElementById('ppagBuscar').value || '').trim().toUpperCase();\n  const filas = tPed.filas.filter(x => {\n    if (q && !(`${x.folio} ${x.cliente}`.toUpperCase().includes(q))) return false;\n    if (filtro === '100') return x.porcentaje >= 100;\n    if (filtro === 'parcial') return x.porcentaje > 0 && x.porcentaje < 100;\n    if (filtro === 'cero') return !x.pagado;",
   "  const filtro = document.getElementById('ppagFiltro').value;\n  const q = (document.getElementById('ppagBuscar').value || '').trim().toUpperCase();\n  const filas = tPed.filas.filter(x => {\n    if (q && !(`${x.folio} ${x.cliente} ${x.sucursal || ''}`.toUpperCase().includes(q))) return false;\n    if (filtro === '100') return x.porcentaje >= 100;\n    if (filtro === 'parcial') return x.porcentaje > 0 && x.porcentaje < 100;\n    if (filtro === 'cero') return !x.pagado;"
  ],
  [
   "  const detalle = (folio) => {\n    const pagos = tPag.filas.filter(p => p.pedido === folio);\n    const ocs = tOc.filas.filter(o => o.pedido === folio);\n    return `<tr><td colspan=\"7\" style=\"background:var(--bg-2, rgba(0,0,0,.03)); font-size:12px; padding:8px 12px;\">\n      <b>Pagos aplicados</b>${pagos.length ? `<table style=\"width:100%; margin:4px 0 8px; font-size:12px;\"><tr><th align=\"left\">Ticket</th><th align=\"left\">Fecha</th><th align=\"left\">Forma</th><th align=\"right\">Aplicado</th></tr>\n        ${pagos.map(p => `<tr><td>${escapeHtml(p.ticket)}</td><td>${_ppagFecha(p.fecha)}</td><td>${escapeHtml(p.forma)}</td><td align=\"right\">${_ppagDinero(p.aplicado)}${p.importe > p.aplicado + 0.01 ? ` <span style=\"color:var(--muted);\">(de ${_ppagDinero(p.importe)})</span>` : ''}</td></tr>`).join('')}</table>`\n        : '<div style=\"color:var(--muted); margin:4px 0 8px;\">Sin anticipos encontrados.</div>'}",
   "  const detalle = (folio) => {\n    const pagos = tPag.filas.filter(p => p.pedido === folio);\n    const ocs = tOc.filas.filter(o => o.pedido === folio);\n    return `<tr><td colspan=\"${tPed.columnas.some(c => c.clave === 'sucursal') ? 8 : 7}\" style=\"background:var(--bg-2, rgba(0,0,0,.03)); font-size:12px; padding:8px 12px;\">\n      <b>Pagos aplicados</b>${pagos.length ? `<table style=\"width:100%; margin:4px 0 8px; font-size:12px;\"><tr><th align=\"left\">Ticket</th><th align=\"left\">Fecha</th><th align=\"left\">Forma</th><th align=\"right\">Aplicado</th></tr>\n        ${pagos.map(p => `<tr><td>${escapeHtml(p.ticket)}</td><td>${_ppagFecha(p.fecha)}</td><td>${escapeHtml(p.forma)}</td><td align=\"right\">${_ppagDinero(p.aplicado)}${p.importe > p.aplicado + 0.01 ? ` <span style=\"color:var(--muted);\">(de ${_ppagDinero(p.importe)})</span>` : ''}</td></tr>`).join('')}</table>`\n        : '<div style=\"color:var(--muted); margin:4px 0 8px;\">Sin anticipos encontrados.</div>'}"
  ],
  [
   "        : '<div style=\"color:var(--muted); margin-top:4px;\">Ninguna orden de compra menciona este folio en su descripción.</div>'}\n    </td></tr>`;\n  };\n  const sinPedido = tPag.filas.filter(p => p.pedido.startsWith('Sin pedido'));\n  cont.innerHTML = `\n    ${r.subtitulo && r.subtitulo.includes('Aviso') ? `<p style=\"font-size:12px; color:var(--copper);\">${escapeHtml(r.subtitulo)}</p>` : ''}",
   "        : '<div style=\"color:var(--muted); margin-top:4px;\">Ninguna orden de compra menciona este folio en su descripción.</div>'}\n    </td></tr>`;\n  };\n  const verSuc = tPed.columnas.some(c => c.clave === 'sucursal');\n  const nCol = verSuc ? 8 : 7;\n  const sinPedido = tPag.filas.filter(p => p.pedido.startsWith('Sin pedido'));\n  cont.innerHTML = `\n    ${r.subtitulo && r.subtitulo.includes('Aviso') ? `<p style=\"font-size:12px; color:var(--copper);\">${escapeHtml(r.subtitulo)}</p>` : ''}"
  ],
  [
   "      <button class=\"secondary\" style=\"font-size:11px; padding:5px 10px;\" onclick=\"excelPedidosPagos()\">⬇️ Excel</button>\n    </div>\n    <div style=\"overflow-x:auto;\"><table style=\"width:100%; font-size:12px; border-collapse:collapse;\">\n      <tr style=\"text-align:left; border-bottom:1px solid var(--border);\"><th>Pedido</th><th>Fecha</th><th>Cliente</th><th align=\"right\">Total c/IVA</th><th align=\"right\">Pagado</th><th style=\"min-width:110px;\">% pagado</th><th>Orden de compra</th></tr>\n      ${filas.length ? filas.map(x => `\n        <tr style=\"border-bottom:1px solid var(--border); cursor:pointer;\" onclick=\"verPagosPedido('${escapeHtml(x.folio)}')\">\n          <td><b>${escapeHtml(x.folio)}</b></td><td>${_ppagFecha(x.fecha)}</td><td>${escapeHtml(x.cliente)}</td>\n          <td align=\"right\">${_ppagDinero(x.total)}</td><td align=\"right\">${_ppagDinero(x.pagado)}</td>\n          <td><div style=\"display:flex; align-items:center; gap:6px;\"><div style=\"flex:1; height:7px; background:rgba(127,127,127,.2); border-radius:4px;\">\n            <div style=\"width:${Math.min(100, x.porcentaje)}%; height:7px; border-radius:4px; background:${color(x.porcentaje)};\"></div></div>\n            <span style=\"color:${color(x.porcentaje)}; font-weight:600;\">${x.porcentaje}%</span></div>\n            ${x.saldo > 0 ? `<div style=\"font-size:10px; color:var(--muted);\">Falta ${_ppagDinero(x.saldo)}</div>` : ''}</td>\n          <td>${x.oc === 'Sin OC' ? '<span style=\"color:var(--muted);\">Sin OC</span>' : `✅ ${escapeHtml(x.oc)}`}</td>\n        </tr>${PPAG.abierto === x.folio ? detalle(x.folio) : ''}`).join('')\n        : '<tr><td colspan=\"7\" style=\"color:var(--muted); padding:10px;\">Sin pedidos con ese filtro.</td></tr>'}\n    </table></div>\n    ${sinPedido.length ? `<p style=\"font-size:11px; color:var(--muted); margin-top:10px;\">Hay ${sinPedido.length} anticipo(s) que sobran después de cubrir los pedidos de su cliente (saldo a favor).</p>` : ''}\n    <p style=\"font-size:11px; color:var(--muted); margin-top:10px;\">Regla: cuenta los anticipos del cliente desde 15 días antes del pedido; si el cliente tiene varios pedidos pendientes, los pagos llenan primero el más antiguo.</p>`;",
   "      <button class=\"secondary\" style=\"font-size:11px; padding:5px 10px;\" onclick=\"excelPedidosPagos()\">⬇️ Excel</button>\n    </div>\n    <div style=\"overflow-x:auto;\"><table style=\"width:100%; font-size:12px; border-collapse:collapse;\">\n      <tr style=\"text-align:left; border-bottom:1px solid var(--border);\"><th>Pedido</th><th>Fecha</th><th>Cliente</th>${verSuc ? '<th>Sucursal</th>' : ''}<th align=\"right\">Total c/IVA</th><th align=\"right\">Pagado</th><th style=\"min-width:110px;\">% pagado</th><th>Orden de compra</th></tr>\n      ${filas.length ? filas.map(x => `\n        <tr style=\"border-bottom:1px solid var(--border); cursor:pointer;\" onclick=\"verPagosPedido('${escapeHtml(x.folio)}')\">\n          <td><b>${escapeHtml(x.folio)}</b></td><td>${_ppagFecha(x.fecha)}</td><td>${escapeHtml(x.cliente)}</td>${verSuc ? `<td>${escapeHtml(x.sucursal || '')}</td>` : ''}\n          <td align=\"right\">${_ppagDinero(x.total)}</td><td align=\"right\">${_ppagDinero(x.pagado)}</td>\n          <td><div style=\"display:flex; align-items:center; gap:6px;\"><div style=\"flex:1; height:7px; background:rgba(127,127,127,.2); border-radius:4px;\">\n            <div style=\"width:${Math.min(100, x.porcentaje)}%; height:7px; border-radius:4px; background:${color(x.porcentaje)};\"></div></div>\n            <span style=\"color:${color(x.porcentaje)}; font-weight:600;\">${x.porcentaje}%</span></div>\n            ${x.saldo > 0 ? `<div style=\"font-size:10px; color:var(--muted);\">Falta ${_ppagDinero(x.saldo)}</div>` : ''}</td>\n          <td>${x.oc === 'Sin OC' ? '<span style=\"color:var(--muted);\">Sin OC</span>' : `✅ ${escapeHtml(x.oc)}`}</td>\n        </tr>${PPAG.abierto === x.folio ? detalle(x.folio) : ''}`).join('')\n        : '<tr><td colspan=\"${nCol}\" style=\"color:var(--muted); padding:10px;\">Sin pedidos con ese filtro.</td></tr>'}\n    </table></div>\n    ${sinPedido.length ? `<p style=\"font-size:11px; color:var(--muted); margin-top:10px;\">Hay ${sinPedido.length} anticipo(s) que sobran después de cubrir los pedidos de su cliente (saldo a favor).</p>` : ''}\n    <p style=\"font-size:11px; color:var(--muted); margin-top:10px;\">Regla: cuenta los anticipos del cliente desde 15 días antes del pedido; si el cliente tiene varios pedidos pendientes, los pagos llenan primero el más antiguo.</p>`;"
  ]
 ],
 "backend/microsip_pedidos_pagos.py": [
  [
   "    if fin:\n        cond.append(\"p.FECHA < ?\")\n        par.append(fin)\n    cur.execute(f\"\"\"SELECT p.DOCTO_VE_ID, p.FOLIO, p.FECHA, p.CLIENTE_ID, p.IMPORTE_NETO, p.TOTAL_IMPUESTOS, p.DESCRIPCION\n                    FROM DOCTOS_VE p WHERE {' AND '.join(cond)}\"\"\", tuple(par))\n    out = []\n    for did, folio, fecha, cid, neto, imp, desc in cur.fetchall():\n        neto, imp = float(neto or 0), float(imp or 0)\n        out.append({\"docto_ve_id\": did, \"folio\": folio_visible(folio), \"clave\": clave_folio(folio), \"fecha\": _d(fecha),\n                    \"cliente_id\": cid, \"total\": round(neto + imp if imp > 0 else neto * IVA, 2), \"descripcion\": _t(desc)})\n    return out\n\n",
   "    if fin:\n        cond.append(\"p.FECHA < ?\")\n        par.append(fin)\n    cur.execute(f\"\"\"SELECT p.DOCTO_VE_ID, p.FOLIO, p.FECHA, p.CLIENTE_ID, p.IMPORTE_NETO, p.TOTAL_IMPUESTOS, p.DESCRIPCION, p.SUCURSAL_ID\n                    FROM DOCTOS_VE p WHERE {' AND '.join(cond)}\"\"\", tuple(par))\n    out = []\n    for did, folio, fecha, cid, neto, imp, desc, suc in cur.fetchall():\n        neto, imp = float(neto or 0), float(imp or 0)\n        out.append({\"docto_ve_id\": did, \"folio\": folio_visible(folio), \"clave\": clave_folio(folio), \"fecha\": _d(fecha),\n                    \"cliente_id\": cid, \"total\": round(neto + imp if imp > 0 else neto * IVA, 2), \"descripcion\": _t(desc),\n                    \"sucursal_id\": suc})\n    return out\n\n"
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
