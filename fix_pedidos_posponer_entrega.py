# -*- coding: utf-8 -*-
"""Pedidos % pagado: boton para posponer la entrega con motivo (se guarda en tickets-ti con historial)."""
import os, sys

NOMBRE = 'fix_pedidos_posponer_entrega.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_pedidos_pagos.py'

ARCHIVOS = {
 "backend/microsip_pedidos_pagos.py": [
  [
   "        texto += f\" · vencida hace {-dh} días háb.\" if dh < 0 else \" · hoy\" if dh == 0 else f\" · {dh} días háb.\"\n    else:\n        texto = e.get(\"texto\") or \"Sin fecha\"\n    if e.get(\"entregado\"):\n        ent = e[\"entregado\"]\n        pr = 6",
   "        texto += f\" · vencida hace {-dh} días háb.\" if dh < 0 else \" · hoy\" if dh == 0 else f\" · {dh} días háb.\"\n    else:\n        texto = e.get(\"texto\") or \"Sin fecha\"\n    if e.get(\"pospuesta\"):\n        n = len(p.get(\"posposiciones\") or []) or 1\n        texto += f\" · pospuesta{f' {n} veces' if n > 1 else ''}: {e['pospuesta'].get('motivo', '')}\"\n    if e.get(\"entregado\"):\n        ent = e[\"entregado\"]\n        pr = 6"
  ],
  [
   "\n\ndef reporte(config: dict, sucursal_id: int | None, fecha_inicio: str | None, fecha_fin: str | None, dias_antes: int = DIAS_ANTES,\n            solo_pendientes: bool = True) -> dict:\n    con = microsip._conectar(config)\n    try:\n        cur = con.cursor()",
   "\n\ndef reporte(config: dict, sucursal_id: int | None, fecha_inicio: str | None, fecha_fin: str | None, dias_antes: int = DIAS_ANTES,\n            solo_pendientes: bool = True, pospuestas: dict | None = None) -> dict:\n    con = microsip._conectar(config)\n    try:\n        cur = con.cursor()"
  ],
  [
   "                            \"importe\": pago[\"importe\"], \"aplicado\": round(resto, 2)})\n\n    hoy = _hoy()\n    for p in pedidos:\n        p[\"porcentaje\"] = 100.0 if p[\"total\"] <= 0 else min(100.0, round(p[\"pagado\"] * 100 / p[\"total\"], 1))\n        p[\"saldo\"] = round(max(0.0, p[\"total\"] - p[\"pagado\"]), 2)\n        lista = list(ocs.get(p[\"clave\"]) or [])",
   "                            \"importe\": pago[\"importe\"], \"aplicado\": round(resto, 2)})\n\n    hoy = _hoy()\n    pospuestas = pospuestas or {}\n    for p in pedidos:\n        hist = pospuestas.get(p[\"docto_ve_id\"]) or pospuestas.get(str(p[\"docto_ve_id\"])) or []\n        p[\"posposiciones\"] = hist\n        if hist:\n            e = dict(p.get(\"_entrega\") or {})\n            e[\"fecha_microsip\"] = e.get(\"fecha\")\n            e[\"fecha\"] = _fecha_de_texto(hist[-1][\"fecha_nueva\"]) or e.get(\"fecha\")\n            e[\"pospuesta\"] = hist[-1]\n            p[\"_entrega\"] = e\n        p[\"porcentaje\"] = 100.0 if p[\"total\"] <= 0 else min(100.0, round(p[\"pagado\"] * 100 / p[\"total\"], 1))\n        p[\"saldo\"] = round(max(0.0, p[\"total\"] - p[\"pagado\"]), 2)\n        lista = list(ocs.get(p[\"clave\"]) or [])"
  ],
  [
   "        p[\"facturacion\"] = \", \".join(f\"{f['tipo']} {f['folio']}\" for f in fx) if fx else \"Sin factura ni remisión\"\n        e = p.pop(\"_entrega\", None) or {}\n        p[\"fecha_entrega\"] = e.get(\"fecha\")\n        p[\"entrega_inmediata\"] = bool(e.get(\"inmediata\"))\n        p[\"prioridad\"], p[\"dias_habiles\"], p[\"entrega\"] = _semaforo({**p, \"_entrega\": e}, hoy)\n        p[\"semaforo\"] = _SEMAFORO[p[\"prioridad\"]]",
   "        p[\"facturacion\"] = \", \".join(f\"{f['tipo']} {f['folio']}\" for f in fx) if fx else \"Sin factura ni remisión\"\n        e = p.pop(\"_entrega\", None) or {}\n        p[\"fecha_entrega\"] = e.get(\"fecha\")\n        p[\"fecha_entrega_microsip\"] = e.get(\"fecha_microsip\", e.get(\"fecha\"))\n        p[\"pospuesta\"] = bool(e.get(\"pospuesta\"))\n        p[\"entrega_inmediata\"] = bool(e.get(\"inmediata\"))\n        p[\"prioridad\"], p[\"dias_habiles\"], p[\"entrega\"] = _semaforo({**p, \"_entrega\": e}, hoy)\n        p[\"semaforo\"] = _SEMAFORO[p[\"prioridad\"]]"
  ]
 ],
 "backend/direccion.py": [
  [
   "    suc = str(p.get(\"sucursal_venta\") or \"\").strip()\n    todas = suc in (\"\", \"todas\")\n    solo_pend = str(p.get(\"estado\") or \"pendientes\").strip() != \"todos\"\n    r = mpp.reporte(cfg, None if todas else int(suc), ini, fin, solo_pendientes=solo_pend)\n    ped = r[\"pedidos\"]\n    total = round(sum(x[\"total\"] for x in ped), 2)\n    pagado = round(sum(x[\"pagado\"] for x in ped), 2)",
   "    suc = str(p.get(\"sucursal_venta\") or \"\").strip()\n    todas = suc in (\"\", \"todas\")\n    solo_pend = str(p.get(\"estado\") or \"pendientes\").strip() != \"todos\"\n    r = mpp.reporte(cfg, None if todas else int(suc), ini, fin, solo_pendientes=solo_pend, pospuestas=p.get(\"_pospuestas\"))\n    ped = r[\"pedidos\"]\n    total = round(sum(x[\"total\"] for x in ped), 2)\n    pagado = round(sum(x[\"pagado\"] for x in ped), 2)"
  ],
  [
   "              \"porcentaje\": x[\"porcentaje\"], \"saldo\": x[\"saldo\"], \"oc\": x[\"oc\"], \"facturacion\": x[\"facturacion\"],\n              \"semaforo\": x[\"semaforo\"], \"prioridad\": x[\"prioridad\"], \"entrega\": x[\"entrega\"], \"fecha_entrega\": _iso(x[\"fecha_entrega\"]),\n              \"dias_habiles\": x[\"dias_habiles\"], \"urgente_sin_oc\": x[\"urgente_sin_oc\"],\n              \"estatus\": x.get(\"estatus\", \"\"), \"sucursal\": nombres_suc.get(x.get(\"sucursal_id\"), \"\")} for x in ped]\n    et = et if solo_pend else f\"{et} · incluye pedidos ya surtidos\"\n    # Lo más urgente arriba: urgentes sin OC, urgentes con OC, próximos… y por días hábiles que faltan.",
   "              \"porcentaje\": x[\"porcentaje\"], \"saldo\": x[\"saldo\"], \"oc\": x[\"oc\"], \"facturacion\": x[\"facturacion\"],\n              \"semaforo\": x[\"semaforo\"], \"prioridad\": x[\"prioridad\"], \"entrega\": x[\"entrega\"], \"fecha_entrega\": _iso(x[\"fecha_entrega\"]),\n              \"dias_habiles\": x[\"dias_habiles\"], \"urgente_sin_oc\": x[\"urgente_sin_oc\"],\n              \"docto_ve_id\": x[\"docto_ve_id\"], \"pospuesta\": x[\"pospuesta\"], \"posposiciones\": x[\"posposiciones\"],\n              \"fecha_entrega_microsip\": _iso(x[\"fecha_entrega_microsip\"]),\n              \"estatus\": x.get(\"estatus\", \"\"), \"sucursal\": nombres_suc.get(x.get(\"sucursal_id\"), \"\")} for x in ped]\n    et = et if solo_pend else f\"{et} · incluye pedidos ya surtidos\"\n    # Lo más urgente arriba: urgentes sin OC, urgentes con OC, próximos… y por días hábiles que faltan."
  ]
 ],
 "frontend/index.html": [
  [
   "function _ppagDinero(v) { return '$' + Number(v || 0).toLocaleString('es-MX', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }\nfunction _ppagFecha(v) { return v ? v.split('-').reverse().join('/') : ''; }\n\nfunction verPagosPedido(folio) { PPAG.abierto = PPAG.abierto === folio ? null : folio; pintarPedidosPagos(); }\n\nfunction pintarPedidosPagos() {",
   "function _ppagDinero(v) { return '$' + Number(v || 0).toLocaleString('es-MX', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }\nfunction _ppagFecha(v) { return v ? v.split('-').reverse().join('/') : ''; }\n\nfunction ppagFormPosponer(folio) {\n  const f = document.getElementById('ppagPosp_' + folio);\n  if (f) f.style.display = f.style.display === 'none' ? 'block' : 'none';\n}\n\nasync function ppagGuardarPosponer(folio) {\n  const ped = (PPAG.r.tablas[0].filas || []).find(x => x.folio === folio);\n  const fecha = document.getElementById('ppagPospFecha_' + folio).value;\n  const motivo = document.getElementById('ppagPospMotivo_' + folio).value.trim();\n  const msg = document.getElementById('ppagPospMsg_' + folio);\n  if (!fecha) { msg.textContent = 'Escoge la nueva fecha.'; return; }\n  if (motivo.length < 3) { msg.textContent = 'Escribe el motivo.'; return; }\n  try {\n    await api('/api/direccion/pedidos/posponer-entrega', { method: 'POST', body: JSON.stringify({\n      docto_ve_id: ped.docto_ve_id, folio, fecha_anterior: ped.fecha_entrega || null, fecha_nueva: fecha, motivo }) });\n  } catch (e) { msg.textContent = e.message || 'No se pudo guardar.'; return; }\n  PPAG.abierto = folio;\n  await cargarPedidosPagos();\n  PPAG.abierto = folio;\n  pintarPedidosPagos();\n}\n\nfunction verPagosPedido(folio) { PPAG.abierto = PPAG.abierto === folio ? null : folio; pintarPedidosPagos(); }\n\nfunction pintarPedidosPagos() {"
  ],
  [
   "    const pagos = tPag.filas.filter(p => p.pedido === folio);\n    const ocs = tOc.filas.filter(o => o.pedido === folio);\n    const facs = tFac ? tFac.filas.filter(f => f.pedido === folio) : [];\n    return `<tr><td colspan=\"${nCol}\" style=\"background:var(--bg-2, rgba(0,0,0,.03)); font-size:12px; padding:8px 12px;\">\n      <b>Pagos aplicados</b>${pagos.length ? `<table style=\"width:100%; margin:4px 0 8px; font-size:12px;\"><tr><th align=\"left\">Origen</th><th align=\"left\">Ticket / cobro</th><th align=\"left\">Fecha</th><th align=\"left\">Forma / concepto</th><th align=\"right\">Aplicado</th></tr>\n        ${pagos.map(p => `<tr><td>${escapeHtml(p.origen || 'Punto de venta')}</td><td>${escapeHtml(p.ticket)}</td><td>${_ppagFecha(p.fecha)}</td><td>${escapeHtml(p.forma)}</td><td align=\"right\">${_ppagDinero(p.aplicado)}${p.importe > p.aplicado + 0.01 ? ` <span style=\"color:var(--muted);\">(de ${_ppagDinero(p.importe)})</span>` : ''}</td></tr>`).join('')}</table>`\n        : '<div style=\"color:var(--muted); margin:4px 0 8px;\">Sin anticipos encontrados.</div>'}\n      <b>Órdenes de compra</b>${ocs.length ? `<table style=\"width:100%; margin-top:4px; font-size:12px;\"><tr><th align=\"left\">OC</th><th align=\"left\">Fecha</th><th align=\"left\">Estatus</th><th align=\"left\">Proveedor</th></tr>",
   "    const pagos = tPag.filas.filter(p => p.pedido === folio);\n    const ocs = tOc.filas.filter(o => o.pedido === folio);\n    const facs = tFac ? tFac.filas.filter(f => f.pedido === folio) : [];\n    const ped = tPed.filas.find(x => x.folio === folio) || {};\n    const posp = ped.posposiciones || [];\n    return `<tr><td colspan=\"${nCol}\" style=\"background:var(--bg-2, rgba(0,0,0,.03)); font-size:12px; padding:8px 12px;\">\n      <div style=\"display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;\">\n        <div><b>Entrega al cliente:</b> ${escapeHtml(ped.entrega || 'Sin fecha')}\n          ${ped.pospuesta && ped.fecha_entrega_microsip ? `<span style=\"color:var(--muted);\"> · en Microsip: ${_ppagFecha(ped.fecha_entrega_microsip)}</span>` : ''}</div>\n        ${ped.docto_ve_id ? `<button class=\"secondary\" style=\"font-size:12px; padding:5px 10px;\" onclick=\"event.stopPropagation(); ppagFormPosponer('${escapeHtml(folio)}')\">📅 Posponer entrega</button>` : ''}\n      </div>\n      <div id=\"ppagPosp_${escapeHtml(folio)}\" style=\"display:none; margin:6px 0; padding:8px; border:1px solid var(--border); border-radius:8px;\" onclick=\"event.stopPropagation()\">\n        <div class=\"row-2\">\n          <div class=\"field\"><label>Nueva fecha de entrega</label><input type=\"date\" id=\"ppagPospFecha_${escapeHtml(folio)}\" value=\"${escapeHtml(ped.fecha_entrega || '')}\"></div>\n          <div class=\"field\"><label>Motivo</label><input type=\"text\" id=\"ppagPospMotivo_${escapeHtml(folio)}\" maxlength=\"500\" placeholder=\"Ej. el proveedor retrasó la fábrica\"></div>\n        </div>\n        <button class=\"primary\" style=\"font-size:12px; padding:6px 12px;\" onclick=\"conBloqueoDeBoton(this, () => ppagGuardarPosponer('${escapeHtml(folio)}'))\">Guardar</button>\n        <button class=\"secondary\" style=\"font-size:12px; padding:6px 12px;\" onclick=\"ppagFormPosponer('${escapeHtml(folio)}')\">Cancelar</button>\n        <span id=\"ppagPospMsg_${escapeHtml(folio)}\" style=\"margin-left:8px; color:#dc2626;\"></span>\n      </div>\n      ${posp.length ? `<table style=\"width:100%; margin:4px 0 8px; font-size:12px;\"><tr><th align=\"left\">Pospuesta el</th><th align=\"left\">De</th><th align=\"left\">A</th><th align=\"left\">Motivo</th><th align=\"left\">Quién</th></tr>\n        ${posp.slice().reverse().map(h => `<tr><td>${_ppagFecha(String(h.creado_en || '').slice(0, 10))}</td><td>${h.fecha_anterior ? _ppagFecha(h.fecha_anterior) : 'Sin fecha'}</td><td>${_ppagFecha(h.fecha_nueva)}</td><td>${escapeHtml(h.motivo || '')}</td><td>${escapeHtml(h.usuario || '')}</td></tr>`).join('')}</table>` : ''}\n      <div style=\"margin-top:6px;\"><b>Pagos aplicados</b></div>${pagos.length ? `<table style=\"width:100%; margin:4px 0 8px; font-size:12px;\"><tr><th align=\"left\">Origen</th><th align=\"left\">Ticket / cobro</th><th align=\"left\">Fecha</th><th align=\"left\">Forma / concepto</th><th align=\"right\">Aplicado</th></tr>\n        ${pagos.map(p => `<tr><td>${escapeHtml(p.origen || 'Punto de venta')}</td><td>${escapeHtml(p.ticket)}</td><td>${_ppagFecha(p.fecha)}</td><td>${escapeHtml(p.forma)}</td><td align=\"right\">${_ppagDinero(p.aplicado)}${p.importe > p.aplicado + 0.01 ? ` <span style=\"color:var(--muted);\">(de ${_ppagDinero(p.importe)})</span>` : ''}</td></tr>`).join('')}</table>`\n        : '<div style=\"color:var(--muted); margin:4px 0 8px;\">Sin anticipos encontrados.</div>'}\n      <b>Órdenes de compra</b>${ocs.length ? `<table style=\"width:100%; margin-top:4px; font-size:12px;\"><tr><th align=\"left\">OC</th><th align=\"left\">Fecha</th><th align=\"left\">Estatus</th><th align=\"left\">Proveedor</th></tr>"
  ]
 ],
 "backend/app.py": [
  [
   "import rh_ausencias\nimport sgc\nimport cotizacion_colores\nimport calendario_laboral\nimport pdfs_equipos\nimport pdfs_cotizaciones",
   "import rh_ausencias\nimport sgc\nimport cotizacion_colores\nimport pedidos_posponer\nimport calendario_laboral\nimport pdfs_equipos\nimport pdfs_cotizaciones"
  ],
  [
   "@app.get(\"/api/direccion/consultas/{clave}\")\ndef api_direccion_ejecutar(clave: str, request: Request, usuario: dict = Depends(requiere_dashboard)):\n    config = _config_microsip_o_error(usuario)\n    try:\n        return direccion.ejecutar(clave, config, dict(request.query_params))\n    except KeyError:\n        raise HTTPException(status_code=404, detail=\"Esa consulta ya no existe\")\n    except ValueError as e:\n        raise HTTPException(status_code=400, detail=str(e))\n    except Exception as e:\n        raise HTTPException(status_code=400, detail=f\"Error consultando Microsip: {e}\")\n\n\n# ---- Unidades dentales vendidas (Dashboard → tarjeta, y Dirección → Consultas en la app) ----",
   "@app.get(\"/api/direccion/consultas/{clave}\")\ndef api_direccion_ejecutar(clave: str, request: Request, usuario: dict = Depends(requiere_dashboard)):\n    config = _config_microsip_o_error(usuario)\n    params = dict(request.query_params)\n    if clave == \"pedidos_pagos\":\n        try:\n            params[\"_pospuestas\"] = pedidos_posponer.por_pedido(usuario[\"empresa_id\"])\n        except Exception:\n            params[\"_pospuestas\"] = {}\n    try:\n        return direccion.ejecutar(clave, config, params)\n    except KeyError:\n        raise HTTPException(status_code=404, detail=\"Esa consulta ya no existe\")\n    except ValueError as e:\n        raise HTTPException(status_code=400, detail=str(e))\n    except Exception as e:\n        raise HTTPException(status_code=400, detail=f\"Error consultando Microsip: {e}\")\n\n\nclass PosponerEntregaIn(BaseModel):\n    docto_ve_id: int\n    folio: str = \"\"\n    fecha_anterior: Optional[str] = None\n    fecha_nueva: str\n    motivo: str\n\n\n@app.post(\"/api/direccion/pedidos/posponer-entrega\")\ndef api_posponer_entrega(datos: PosponerEntregaIn, usuario: dict = Depends(requiere_dashboard)):\n    \"\"\"Mueve la fecha de entrega de un pedido con su motivo (se guarda en tickets-ti, no en Microsip).\"\"\"\n    try:\n        return pedidos_posponer.guardar(usuario[\"empresa_id\"], usuario, datos.docto_ve_id, datos.folio,\n                                        datos.fecha_anterior, datos.fecha_nueva, datos.motivo)\n    except ValueError as e:\n        raise HTTPException(status_code=400, detail=str(e))\n\n\n# ---- Unidades dentales vendidas (Dashboard → tarjeta, y Dirección → Consultas en la app) ----"
  ]
 ],
 "backend/db.py": [
  [
   "            creado_en TEXT NOT NULL\n        );\n        CREATE INDEX IF NOT EXISTS idx_cotizacion_colores_empresa ON cotizacion_colores(empresa_id, orden);\n\n        CREATE TABLE IF NOT EXISTS videos_subidos (\n            id SERIAL PRIMARY KEY,",
   "            creado_en TEXT NOT NULL\n        );\n        CREATE INDEX IF NOT EXISTS idx_cotizacion_colores_empresa ON cotizacion_colores(empresa_id, orden);\n\n        -- Posponer entrega de pedidos (pedidos_posponer.py)\n        CREATE TABLE IF NOT EXISTS pedido_entrega_posposiciones (\n            id SERIAL PRIMARY KEY,\n            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,\n            docto_ve_id INTEGER NOT NULL,\n            folio TEXT,\n            fecha_anterior TEXT,\n            fecha_nueva TEXT NOT NULL,\n            motivo TEXT NOT NULL,\n            usuario_id INTEGER REFERENCES users(id) ON DELETE SET NULL,\n            usuario_nombre TEXT,\n            creado_en TEXT NOT NULL\n        );\n        CREATE INDEX IF NOT EXISTS idx_pedido_posp_empresa ON pedido_entrega_posposiciones(empresa_id, docto_ve_id);\n\n        CREATE TABLE IF NOT EXISTS videos_subidos (\n            id SERIAL PRIMARY KEY,"
  ]
 ]
}

NUEVOS = {
 "backend/pedidos_posponer.py": "\"\"\"Posponer la entrega de un pedido (consulta \"Pedidos: % pagado…\" del Dashboard).\n\nLa nueva fecha y el motivo se guardan en tickets-ti (no se escribe en Microsip).\nLa consulta usa la última posposición como fecha de entrega para el semáforo y\nmuestra el historial: quién la movió, de qué fecha a cuál y por qué.\n\"\"\"\nfrom datetime import date\n\nimport db\n\n\ndef _fecha(v):\n    if isinstance(v, date):\n        return v\n    try:\n        return date.fromisoformat(str(v)[:10])\n    except Exception:\n        return None\n\n\ndef guardar(empresa_id, usuario, docto_ve_id, folio, fecha_anterior, fecha_nueva, motivo):\n    fn = _fecha(fecha_nueva)\n    if not fn:\n        raise ValueError(\"Escribe la nueva fecha de entrega.\")\n    motivo = (motivo or \"\").strip()\n    if len(motivo) < 3:\n        raise ValueError(\"Escribe el motivo de la posposición.\")\n    fa = _fecha(fecha_anterior)\n    conn = db.get_connection()\n    cur = conn.cursor()\n    cur.execute(\"\"\"INSERT INTO pedido_entrega_posposiciones\n                   (empresa_id, docto_ve_id, folio, fecha_anterior, fecha_nueva, motivo, usuario_id, usuario_nombre, creado_en)\n                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id\"\"\",\n                (empresa_id, int(docto_ve_id), (folio or \"\").strip()[:30], fa.isoformat() if fa else None, fn.isoformat(),\n                 motivo[:500], usuario.get(\"id\"), (usuario.get(\"nombre\") or usuario.get(\"username\") or \"\")[:120], db.ahora()))\n    nuevo = cur.fetchone()[\"id\"]\n    conn.commit()\n    cur.close(); conn.close()\n    return {\"id\": nuevo, \"fecha_nueva\": fn.isoformat()}\n\n\ndef por_pedido(empresa_id):\n    \"\"\"{docto_ve_id: [posposiciones de la más vieja a la más nueva]}\"\"\"\n    conn = db.get_connection()\n    cur = conn.cursor()\n    cur.execute(\"\"\"SELECT docto_ve_id, folio, fecha_anterior, fecha_nueva, motivo, usuario_nombre, creado_en\n                   FROM pedido_entrega_posposiciones WHERE empresa_id = %s ORDER BY creado_en, id\"\"\", (empresa_id,))\n    out = {}\n    for r in cur.fetchall():\n        out.setdefault(int(r[\"docto_ve_id\"]), []).append({\n            \"fecha_anterior\": r[\"fecha_anterior\"], \"fecha_nueva\": r[\"fecha_nueva\"], \"motivo\": r[\"motivo\"],\n            \"usuario\": r[\"usuario_nombre\"] or \"\", \"creado_en\": r[\"creado_en\"]})\n    cur.close(); conn.close()\n    return out\n"
}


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
