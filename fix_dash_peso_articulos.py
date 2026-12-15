# -*- coding: utf-8 -*-
"""Dashboard: consulta Peso de los articulos (web) y la misma consulta en la app (Direccion -> Consultas). Va despues de fix_checador_peso.py.
Correr en la carpeta del repo tickets-ti: py -3 fix_dash_peso_articulos.py"""
import os, sys

NOMBRE = 'Dashboard: peso de los articulos'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip.py'

ARCHIVOS = {
 "backend/microsip.py": [
  [
   "    col = \"PESO_UNITARIO\" if \"PESO_UNITARIO\" in cols else (cols[0] if cols else \"\")\n    _COLUMNA_PESO[\"col\"] = col\n    return col\n\n\ndef _peso_seguro(cur, articulo_id):",
   "    col = \"PESO_UNITARIO\" if \"PESO_UNITARIO\" in cols else (cols[0] if cols else \"\")\n    _COLUMNA_PESO[\"col\"] = col\n    return col\n\n\ndef listar_articulos_peso(config: dict, texto: str | None = None, solo_con_peso: bool = False, limite: int = 20000):\n    \"\"\"Artículos activos con su peso (Peso unitario de Microsip), para la consulta\n    del Dashboard. texto: palabras del nombre o la clave (todas, en cualquier orden).\"\"\"\n    con = _conectar(config)\n    cur = con.cursor()\n    try:\n        col = _columna_peso(cur)\n        campo = f\"a.{col}\" if col else \"CAST(NULL AS NUMERIC(15,4))\"\n        cond, par = [\"a.ESTATUS = 'A'\"], []\n        for p in (texto or \"\").split():\n            cond.append(\"(a.NOMBRE CONTAINING ? OR EXISTS (SELECT 1 FROM CLAVES_ARTICULOS c2 \"\n                        \"WHERE c2.ARTICULO_ID = a.ARTICULO_ID AND c2.CLAVE_ARTICULO CONTAINING ?))\")\n            par += [p, p]\n        if solo_con_peso and col:\n            cond.append(f\"a.{col} > 0\")\n        cur.execute(f\"\"\"SELECT FIRST {int(limite)} a.ARTICULO_ID, a.NOMBRE, {campo},\n                               (SELECT FIRST 1 c.CLAVE_ARTICULO FROM CLAVES_ARTICULOS c\n                                 WHERE c.ARTICULO_ID = a.ARTICULO_ID ORDER BY c.CLAVE_ARTICULO_ID)\n                        FROM ARTICULOS a WHERE {' AND '.join(cond)} ORDER BY a.NOMBRE\"\"\", tuple(par))\n        out = []\n        for aid, nombre, peso, clave in cur.fetchall():\n            try:\n                peso = float(peso) if peso is not None and float(peso) > 0 else None\n            except (TypeError, ValueError):\n                peso = None\n            out.append({\"articulo_id\": aid, \"clave\": (clave or \"\").strip(), \"nombre\": (nombre or \"\").strip(), \"peso\": peso})\n        return {\"articulos\": out, \"columna_peso\": col or None}\n    finally:\n        con.close()\n\n\ndef _peso_seguro(cur, articulo_id):"
  ]
 ],
 "backend/app.py": [
  [
   "        return {\"almacenes\": microsip.listar_almacenes_con_pedidos_de_sucursal(config, sucursal_id)}\n    except Exception as e:\n        raise HTTPException(status_code=400, detail=f\"Error consultando Microsip (almacenes de sucursal): {e}\")\n\n\n@app.get(\"/api/dashboard/pedidos-pendientes\")",
   "        return {\"almacenes\": microsip.listar_almacenes_con_pedidos_de_sucursal(config, sucursal_id)}\n    except Exception as e:\n        raise HTTPException(status_code=400, detail=f\"Error consultando Microsip (almacenes de sucursal): {e}\")\n\n\n@app.get(\"/api/dashboard/articulos-peso\")\ndef api_dashboard_articulos_peso(q: Optional[str] = None, solo_con_peso: bool = False, usuario: dict = Depends(requiere_dashboard)):\n    \"\"\"Consulta de artículos con su peso (Peso unitario de Microsip).\"\"\"\n    config = _config_microsip_o_error(usuario)\n    try:\n        return microsip.listar_articulos_peso(config, q, solo_con_peso)\n    except Exception as e:\n        raise HTTPException(status_code=400, detail=f\"Error consultando Microsip (artículos): {e}\")\n\n\n@app.get(\"/api/dashboard/pedidos-pendientes\")"
  ]
 ],
 "backend/direccion.py": [
  [
   "                             \"precio_unitario\", \"Precio\")\n\n\ndef _c_sin_movimiento(cfg, p):\n    r = microsip.obtener_articulos_sin_movimiento_por_almacen(cfg, None, None, \"con_stock\", None, True)\n    v = _vista_inventario(r, \"Valor detenido (precio de venta)\", \"precio_unitario\", \"Precio\")",
   "                             \"precio_unitario\", \"Precio\")\n\n\ndef _c_articulos_peso(cfg, p):\n    r = microsip.listar_articulos_peso(cfg, None, False)\n    arts = r[\"articulos\"]\n    con = [a for a in arts if a[\"peso\"]]\n    return {\"subtitulo\": \"Peso unitario capturado en Microsip (kg)\",\n            \"resumen\": [{\"etiqueta\": \"Artículos activos\", \"valor\": len(arts), \"formato\": \"numero\"},\n                        {\"etiqueta\": \"Con peso\", \"valor\": len(con), \"formato\": \"numero\"},\n                        {\"etiqueta\": \"Sin peso\", \"valor\": len(arts) - len(con), \"formato\": \"numero\"}],\n            \"tablas\": [{\"titulo\": \"Artículos con peso\", \"columnas\": [_col(\"clave\", \"Clave\"), _col(\"nombre\", \"Artículo\"), _col(\"peso\", \"Peso (kg)\", \"numero\")],\n                        \"filas\": con}]}\n\n\ndef _c_sin_movimiento(cfg, p):\n    r = microsip.obtener_articulos_sin_movimiento_por_almacen(cfg, None, None, \"con_stock\", None, True)\n    v = _vista_inventario(r, \"Valor detenido (precio de venta)\", \"precio_unitario\", \"Precio\")"
  ],
  [
   "    {\"clave\": \"traspasos\", \"titulo\": \"Traspasos entre sucursales\", \"icono\": \"traspaso\",\n     \"descripcion\": \"Mercancía que se movió entre sucursales y lo que sigue en tránsito.\",\n     \"parametros\": [{\"clave\": \"periodo\", \"tipo\": \"periodo\", \"etiqueta\": \"Periodo\", \"defecto\": \"mes\"}], \"fn\": _c_traspasos},\n    {\"clave\": \"inventario_costo\", \"titulo\": \"Valor del inventario (costo)\", \"icono\": \"inventario\",\n     \"descripcion\": \"Cuánto vale lo que hay en cada sucursal, a costo.\", \"parametros\": [], \"fn\": _c_inventario_costo},\n    {\"clave\": \"inventario_venta\", \"titulo\": \"Valor del inventario (venta)\", \"icono\": \"inventario\",",
   "    {\"clave\": \"traspasos\", \"titulo\": \"Traspasos entre sucursales\", \"icono\": \"traspaso\",\n     \"descripcion\": \"Mercancía que se movió entre sucursales y lo que sigue en tránsito.\",\n     \"parametros\": [{\"clave\": \"periodo\", \"tipo\": \"periodo\", \"etiqueta\": \"Periodo\", \"defecto\": \"mes\"}], \"fn\": _c_traspasos},\n    {\"clave\": \"articulos_peso\", \"titulo\": \"Peso de los artículos\", \"icono\": \"inventario\",\n     \"descripcion\": \"El peso unitario de cada artículo capturado en Microsip.\", \"parametros\": [], \"fn\": _c_articulos_peso},\n    {\"clave\": \"inventario_costo\", \"titulo\": \"Valor del inventario (costo)\", \"icono\": \"inventario\",\n     \"descripcion\": \"Cuánto vale lo que hay en cada sucursal, a costo.\", \"parametros\": [], \"fn\": _c_inventario_costo},\n    {\"clave\": \"inventario_venta\", \"titulo\": \"Valor del inventario (venta)\", \"icono\": \"inventario\","
  ]
 ],
 "frontend/index.html": [
  [
   "            ${puedeVerFlotilla ? `\n              <div class=\"dash-tarjeta\">\n                <div class=\"dash-tarjeta-header\">\n                  <span class=\"dash-icono\">🏬</span>\n                  <div>\n                    <div class=\"dash-titulo\">Pedidos por almacén</div>",
   "            ${puedeVerFlotilla ? `\n              <div class=\"dash-tarjeta\">\n                <div class=\"dash-tarjeta-header\">\n                  <span class=\"dash-icono\">⚖️</span>\n                  <div>\n                    <div class=\"dash-titulo\">Peso de los artículos</div>\n                    <div class=\"dash-total\" style=\"font-size:12px; font-weight:400; color:var(--muted);\">Peso unitario capturado en Microsip</div>\n                  </div>\n                </div>\n                <button class=\"secondary\" style=\"width:100%; margin-top:14px; font-size:11px; padding:7px;\" onclick=\"abrirArticulosPesoDashboard()\">🔎 Consultar</button>\n              </div>\n            ` : ''}\n            ${puedeVerFlotilla ? `\n              <div class=\"dash-tarjeta\">\n                <div class=\"dash-tarjeta-header\">\n                  <span class=\"dash-icono\">🏬</span>\n                  <div>\n                    <div class=\"dash-titulo\">Pedidos por almacén</div>"
  ],
  [
   "let PEDIDOS_PEND_SUCURSAL_SELECCIONADA = null;\nlet PEDIDOS_PEND_ALMACENES_CACHE = null;\nlet PEDIDOS_PEND_ALMACEN_SELECCIONADO = null;\n\n// ===== Pedidos: % pagado (anticipos del cliente en Punto de Venta) y orden de compra =====\n// Usa la consulta genérica /api/direccion/consultas/pedidos_pagos (la misma que ve la app).",
   "let PEDIDOS_PEND_SUCURSAL_SELECCIONADA = null;\nlet PEDIDOS_PEND_ALMACENES_CACHE = null;\nlet PEDIDOS_PEND_ALMACEN_SELECCIONADO = null;\n\n// ===== Peso de los artículos (Peso unitario de Microsip) =====\nlet ARTP = [];\nfunction abrirArticulosPesoDashboard() {\n  document.getElementById('modalContent').innerHTML = `\n    <button class=\"close-btn\" onclick=\"cerrarModal()\">cerrar</button>\n    <h2>⚖️ Peso de los artículos</h2>\n    <p style=\"font-size:12px; color:var(--muted);\">Peso unitario (kg) de cada artículo activo, tal como está capturado en Microsip.</p>\n    <div class=\"row-2\">\n      <div class=\"field\"><label>Buscar por nombre o clave (opcional)</label><input type=\"text\" id=\"artpQ\" placeholder=\"Ej. unidad luxor, CF-PRO…\" onkeydown=\"if(event.key==='Enter') cargarArticulosPeso()\" /></div>\n      <div class=\"field\"><label>Mostrar</label><select id=\"artpFiltro\" onchange=\"pintarArticulosPeso()\">\n        <option value=\"\">Todos</option><option value=\"con\">Solo con peso</option><option value=\"sin\">Solo sin peso</option></select></div>\n    </div>\n    <button class=\"primary\" onclick=\"cargarArticulosPeso()\">🔎 Consultar</button>\n    <div id=\"artpContenido\" style=\"margin-top:12px;\"></div>`;\n  abrirModal('admin');\n}\nasync function cargarArticulosPeso() {\n  const cont = document.getElementById('artpContenido');\n  cont.innerHTML = '<p style=\"font-size:12px; color:var(--muted);\">Consultando Microsip…</p>';\n  try {\n    const q = document.getElementById('artpQ').value.trim();\n    const r = await api(`/api/dashboard/articulos-peso?q=${encodeURIComponent(q)}`);\n    ARTP = r.articulos || [];\n    if (!r.columna_peso) cont.dataset.aviso = 'Esta base de Microsip no tiene el campo de peso en los artículos.'; else delete cont.dataset.aviso;\n    pintarArticulosPeso();\n  } catch (e) { cont.innerHTML = `<p style=\"font-size:12px; color:var(--copper);\">${escapeHtml(e.message)}</p>`; }\n}\nfunction pintarArticulosPeso() {\n  const cont = document.getElementById('artpContenido'); if (!cont) return;\n  const f = document.getElementById('artpFiltro').value;\n  const lista = ARTP.filter(a => !f || (f === 'con' ? a.peso : !a.peso));\n  const con = ARTP.filter(a => a.peso).length;\n  const MAX = 1500;\n  cont.innerHTML = `\n    ${cont.dataset.aviso ? `<p style=\"font-size:12px; color:var(--copper);\">${escapeHtml(cont.dataset.aviso)}</p>` : ''}\n    <div style=\"display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;\">\n      <span style=\"font-size:12px; color:var(--muted);\">${ARTP.length} artículo(s) · ${con} con peso · ${ARTP.length - con} sin peso${lista.length > MAX ? ` · se muestran los primeros ${MAX} (el Excel trae todos)` : ''}</span>\n      <button class=\"secondary\" style=\"font-size:11px; padding:5px 10px;\" onclick=\"excelArticulosPeso()\">⬇️ Excel</button>\n    </div>\n    <div style=\"overflow-x:auto; max-height:60vh; overflow-y:auto;\"><table class=\"users\" style=\"margin-top:8px;\">\n      <tr><th>Clave</th><th>Artículo</th><th style=\"text-align:right;\">Peso (kg)</th></tr>\n      ${lista.slice(0, MAX).map(a => `<tr><td>${escapeHtml(a.clave)}</td><td>${escapeHtml(a.nombre)}</td>\n        <td style=\"text-align:right;\">${a.peso ? Number(a.peso).toLocaleString('es-MX', { maximumFractionDigits: 3 }) : '<span style=\"color:var(--muted);\">—</span>'}</td></tr>`).join('')\n        || '<tr><td colspan=\"3\" style=\"color:var(--muted);\">Sin artículos.</td></tr>'}\n    </table></div>`;\n}\nfunction excelArticulosPeso() {\n  if (typeof XLSX === 'undefined') return;\n  const f = document.getElementById('artpFiltro').value;\n  const filas = ARTP.filter(a => !f || (f === 'con' ? a.peso : !a.peso)).map(a => ({ Clave: a.clave, 'Artículo': a.nombre, 'Peso (kg)': a.peso || '' }));\n  const libro = XLSX.utils.book_new();\n  XLSX.utils.book_append_sheet(libro, XLSX.utils.json_to_sheet(filas), 'Peso de articulos');\n  XLSX.writeFile(libro, `peso_articulos_${new Date().toISOString().slice(0, 10)}.xlsx`);\n}\n\n// ===== Pedidos: % pagado (anticipos del cliente en Punto de Venta) y orden de compra =====\n// Usa la consulta genérica /api/direccion/consultas/pedidos_pagos (la misma que ve la app)."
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
