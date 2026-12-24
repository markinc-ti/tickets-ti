# -*- coding: utf-8 -*-
"""Pedidos: muestra quién fue el vendedor (DOCTOS_VE.VENDEDOR_ID → VENDEDORES de Microsip) en el módulo 📦 Pedidos
(tarjeta, detalle, búsqueda y filtro por vendedor), en la tarjeta del dash, en el Excel y en el link de avance.
Correr con:  py -3 fix_pedidos_vendedor.py"""
import os, sys

NOMBRE = 'fix_pedidos_vendedor.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/pedidos_mk.py'

ARCHIVOS = {
 "backend/microsip_pedidos_pagos.py": [
  [
   "    cur.execute(f\"\"\"SELECT p.DOCTO_VE_ID, p.FOLIO, p.FECHA, p.CLIENTE_ID, p.IMPORTE_NETO, p.TOTAL_IMPUESTOS, p.DESCRIPCION, p.SUCURSAL_ID,\n                           p.ESTATUS FROM DOCTOS_VE p WHERE {' AND '.join(cond)}\"\"\", tuple(par))\n    out = []\n    for did, folio, fecha, cid, neto, imp, desc, suc, est in cur.fetchall():",
   "    cur.execute(f\"\"\"SELECT p.DOCTO_VE_ID, p.FOLIO, p.FECHA, p.CLIENTE_ID, p.IMPORTE_NETO, p.TOTAL_IMPUESTOS, p.DESCRIPCION, p.SUCURSAL_ID,\n                           p.ESTATUS, v.NOMBRE FROM DOCTOS_VE p LEFT JOIN VENDEDORES v ON v.VENDEDOR_ID = p.VENDEDOR_ID\n                    WHERE {' AND '.join(cond)}\"\"\", tuple(par))\n    out = []\n    for did, folio, fecha, cid, neto, imp, desc, suc, est, vend in cur.fetchall():"
  ],
  [
   "                    \"sucursal_id\": suc, \"estatus\": _EST_PED.get(_t(est), _t(est) or \"—\")})\n    return out",
   "                    \"sucursal_id\": suc, \"estatus\": _EST_PED.get(_t(est), _t(est) or \"—\"), \"vendedor\": _t(vend)})\n    return out"
  ]
 ],
 "backend/direccion.py": [
  [
   "    filas = [{\"folio\": x[\"folio\"], \"fecha\": _iso(x[\"fecha\"]), \"cliente\": x[\"cliente\"], \"total\": x[\"total\"], \"pagado\": x[\"pagado\"],",
   "    filas = [{\"folio\": x[\"folio\"], \"fecha\": _iso(x[\"fecha\"]), \"cliente\": x[\"cliente\"], \"vendedor\": x.get(\"vendedor\", \"\"), \"total\": x[\"total\"], \"pagado\": x[\"pagado\"],"
  ],
  [
   "_col(\"cliente\", \"Cliente\"), _col(\"tipo_pedido\", \"Unidad / mueble\"),",
   "_col(\"cliente\", \"Cliente\"), _col(\"vendedor\", \"Vendedor\"), _col(\"tipo_pedido\", \"Unidad / mueble\"),"
  ]
 ],
 "frontend/index.html": [
  [
   "<td>${_ppagFecha(x.fecha)}</td><td>${escapeHtml(x.cliente)}</td>",
   "<td>${_ppagFecha(x.fecha)}</td><td>${escapeHtml(x.cliente)}${x.vendedor ? `<div style=\"font-size:11px; color:var(--muted);\">👤 ${escapeHtml(x.vendedor)}</div>` : ''}</td>"
  ]
 ],
 "frontend/pedidos_mk.html": [
  [
   "  return M.r.tablas[0].filas.filter(x => f(x) && (!q || `${x.folio} ${x.cliente} ${x.sucursal || ''} ${x.oc || ''}`.toUpperCase().includes(q)));",
   "  return M.r.tablas[0].filas.filter(x => f(x) && (!M.vend || (x.vendedor || '') === M.vend) && (!q || `${x.folio} ${x.cliente} ${x.vendedor || ''} ${x.sucursal || ''} ${x.oc || ''}`.toUpperCase().includes(q)));"
  ],
  [
   "      <div><b>${esc(x.cliente)}</b>${x.sucursal ? `<div class=\"muted\">${esc(x.sucursal)}</div>` : ''}",
   "      <div><b>${esc(x.cliente)}</b>${x.sucursal ? `<div class=\"muted\">${esc(x.sucursal)}</div>` : ''}${x.vendedor ? `<div class=\"muted\">👤 Vendedor: ${esc(x.vendedor)}</div>` : ''}"
  ],
  [
   "      <div><b>${esc(x.cliente)}</b> <span class=\"muted\">· ${fecha(x.fecha)}${x.sucursal ? ' · ' + esc(x.sucursal) : ''}</span></div></div>",
   "      <div><b>${esc(x.cliente)}</b> <span class=\"muted\">· ${fecha(x.fecha)}${x.sucursal ? ' · ' + esc(x.sucursal) : ''}${x.vendedor ? ' · 👤 ' + esc(x.vendedor) : ''}</span></div></div>"
  ],
  [
   "        <input style=\"max-width:340px;\" placeholder=\"Buscar pedido, cliente, sucursal u OC…\" value=\"${esc(M.q)}\" oninput=\"M.q=this.value; pintarLista()\">",
   "        <div class=\"fila\" style=\"flex:1;\"><input style=\"max-width:340px;\" placeholder=\"Buscar pedido, cliente, vendedor, sucursal u OC…\" value=\"${esc(M.q)}\" oninput=\"M.q=this.value; pintarLista()\">\n        <select style=\"max-width:220px;\" onchange=\"M.vend=this.value; pintar()\"><option value=\"\">👤 Todos los vendedores</option>\n          ${[...new Set(todas.map(x => x.vendedor).filter(Boolean))].sort().map(v => `<option ${M.vend === v ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select></div>"
  ],
  [
   "const M = { meta: null, tab: 'pedidos', filtro: '', q: '',",
   "const M = { meta: null, tab: 'pedidos', filtro: '', q: '', vend: '',"
  ],
  [
   "<span class=\"chip ${M.filtro === k ? 'on' : ''}\" onclick=\"M.filtro='${k}'; pintar()\">${n}<b>${todas.filter(fn).length}</b></span>",
   "<span class=\"chip ${M.filtro === k ? 'on' : ''}\" onclick=\"M.filtro='${k}'; pintar()\">${n}<b>${todas.filter(x => fn(x) && (!M.vend || (x.vendedor || '') === M.vend)).length}</b></span>"
  ]
 ],
 "backend/pedidos_mk.py": [
  [
   "\"cliente\": p.get(\"cliente\", \"\"),\n           \"sucursal\": suc,",
   "\"cliente\": p.get(\"cliente\", \"\"),\n           \"vendedor\": p.get(\"vendedor\", \"\"), \"sucursal\": suc,"
  ]
 ],
 "frontend/pedido_avance.html": [
  [
   "      <div style=\"font-weight:700; margin-top:2px;\">${esc(D.cliente)}</div>",
   "      <div style=\"font-weight:700; margin-top:2px;\">${esc(D.cliente)}</div>\n      ${D.vendedor ? `<div class=\"muted\">👤 Vendedor: ${esc(D.vendedor)}</div>` : ''}"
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
