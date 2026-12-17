# -*- coding: utf-8 -*-
"""Pedidos de distribuidor: en cuanto el pedido cambia de estatus, ya no se modifica (17 dic 2026).

- La cotizacion solo se edita en "Pedido recibido"; al enviarla queda bloqueada (se puede volver a mandar el link).
- Las series y NIP solo se capturan en "Confirmado"; al pasar a produccion quedan bloqueadas.
- Para corregir algo, un administrador usa "Regresar un paso" (queda el motivo en el historial).
Requiere fix_pedidos_distribuidor.py. Correr en la carpeta tickets-ti:  py -3 fix_pedidos_bloqueo_estatus.py
"""
import os, sys

NOMBRE = 'fix_pedidos_bloqueo_estatus.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/pedidos_dist.py'

ARCHIVOS = {
 "backend/pedidos_dist.py": [
  [
   "\n@router.put(\"/api/pd/pedidos/{pid}/cotizacion\")\ndef api_guardar_cotizacion(pid: int, payload: CotizacionIn, u: dict = Depends(ventas)):\n    \"\"\"Revisar el pedido y convertirlo en cotización. Se puede corregir mientras el cliente no la firme.\"\"\"\n    eid = u[\"empresa_id\"]\n    p = _pedido_o_404(eid, pid)\n    if p[\"estado\"] not in (\"recibido\", \"cotizacion\") or p[\"firmada\"]:\n        raise HTTPException(status_code=400, detail=\"La cotización ya está firmada: ya no se puede cambiar.\")\n    pdb.reemplazar_partidas(pid, _partidas(eid, payload.partidas, True))\n    cambios = payload.model_dump(exclude={\"partidas\"}, exclude_unset=True)\n    for k in (\"tiempo_entrega\", \"vigencia\", \"condiciones\", \"notas_internas\", \"contacto\", \"telefono\", \"direccion_entrega\"):\n        if k in cambios:\n            cambios[k] = _limpio(cambios[k])\n    pdb.actualizar_pedido(eid, pid, cambios)\n    if p[\"estado\"] == \"cotizacion\":\n        pdb.historial(pid, None, \"Se corrigió la cotización\", u[\"id\"], _quien(u))\n    return {\"ok\": True}\n\n\n@router.post(\"/api/pd/pedidos/{pid}/enviar-cotizacion\")\ndef api_enviar_cotizacion(pid: int, request: Request, u: dict = Depends(ventas)):\n    eid = u[\"empresa_id\"]\n    p = _pedido_o_404(eid, pid)\n    if p[\"estado\"] not in (\"recibido\", \"cotizacion\") or p[\"firmada\"]:\n        raise HTTPException(status_code=400, detail=\"Este pedido ya no está en cotización.\")\n    if not p[\"cotizada\"]:\n        raise HTTPException(status_code=400, detail=\"A todas las partidas les falta poner precio.\")\n    pdb.actualizar_pedido(eid, pid, {\"cotizacion_enviada_en\": db_ahora()})\n    if p[\"estado\"] != \"cotizacion\":\n        pdb.cambiar_estado(eid, pid, \"cotizacion\", \"Cotización enviada al cliente\", u[\"id\"], _quien(u))\n    p = _pedido_o_404(eid, pid)\n    return {\"ok\": True, \"link\": _link(request, p[\"cliente_token\"]), \"whatsapp\": _texto_estado(p, request, \"cotizacion\")}\n",
   "\n@router.put(\"/api/pd/pedidos/{pid}/cotizacion\")\ndef api_guardar_cotizacion(pid: int, payload: CotizacionIn, u: dict = Depends(ventas)):\n    \"\"\"Revisar el pedido y convertirlo en cotización. Solo mientras está en «Pedido recibido»: en cuanto cambia\n    de estatus ya no se modifica (para corregir, un admin lo regresa un paso).\"\"\"\n    eid = u[\"empresa_id\"]\n    p = _pedido_o_404(eid, pid)\n    if p[\"estado\"] != \"recibido\":\n        raise HTTPException(status_code=400, detail=_BLOQUEADO)\n    pdb.reemplazar_partidas(pid, _partidas(eid, payload.partidas, True))\n    cambios = payload.model_dump(exclude={\"partidas\"}, exclude_unset=True)\n    for k in (\"tiempo_entrega\", \"vigencia\", \"condiciones\", \"notas_internas\", \"contacto\", \"telefono\", \"direccion_entrega\"):\n        if k in cambios:\n            cambios[k] = _limpio(cambios[k])\n    pdb.actualizar_pedido(eid, pid, cambios)\n    return {\"ok\": True}\n\n\n@router.post(\"/api/pd/pedidos/{pid}/enviar-cotizacion\")\ndef api_enviar_cotizacion(pid: int, request: Request, u: dict = Depends(ventas)):\n    eid = u[\"empresa_id\"]\n    p = _pedido_o_404(eid, pid)\n    if p[\"estado\"] != \"recibido\":\n        raise HTTPException(status_code=400, detail=_BLOQUEADO)\n    if not p[\"cotizada\"]:\n        raise HTTPException(status_code=400, detail=\"A todas las partidas les falta poner precio.\")\n    pdb.actualizar_pedido(eid, pid, {\"cotizacion_enviada_en\": db_ahora()})\n    pdb.cambiar_estado(eid, pid, \"cotizacion\", \"Cotización enviada al cliente\", u[\"id\"], _quien(u))\n    p = _pedido_o_404(eid, pid)\n    return {\"ok\": True, \"link\": _link(request, p[\"cliente_token\"]), \"whatsapp\": _texto_estado(p, request, \"cotizacion\")}\n"
  ],
  [
   "    p = _pedido_o_404(eid, pid)\n    if p[\"estado\"] in (\"recibido\", \"cotizacion\", \"cancelado\"):\n        raise HTTPException(status_code=400, detail=\"Las series se capturan cuando el cliente ya firmó la cotización.\")\n    mias = {x[\"id\"] for x in p[\"unidades\"]}\n    vistas = set()\n    datos = []",
   "    p = _pedido_o_404(eid, pid)\n    if p[\"estado\"] in (\"recibido\", \"cotizacion\", \"cancelado\"):\n        raise HTTPException(status_code=400, detail=\"Las series se capturan cuando el cliente ya firmó la cotización.\")\n    if p[\"estado\"] != \"confirmado\":\n        raise HTTPException(status_code=400, detail=_BLOQUEADO)\n    mias = {x[\"id\"] for x in p[\"unidades\"]}\n    vistas = set()\n    datos = []"
  ],
  [
   "\n\n_PRODUCCION = (\"produccion\", \"fabricacion\", \"embalaje\", \"listo\")\n\n\n@router.post(\"/api/pd/pedidos/{pid}/estado\")",
   "\n\n_PRODUCCION = (\"produccion\", \"fabricacion\", \"embalaje\", \"listo\")\n_BLOQUEADO = (\"El pedido ya cambió de estatus y ya no se puede modificar. \"\n              \"Si hay que corregir algo, un administrador lo regresa un paso («Regresar un paso», con el motivo).\")\n\n\n@router.post(\"/api/pd/pedidos/{pid}/estado\")"
  ]
 ],
 "frontend/pedidos_dist.html": [
  [
   "  M.edit = (M.pedido.partidas || []).map(x => ({ ...x }));\n  pintarPedido();\n}\nfunction editable() { const p = M.pedido; return esVentas() && ['recibido', 'cotizacion'].includes(p.estado) && !p.firmada; }\nfunction pintarPedido() {\n  const p = M.pedido;\n  const sig = siguienteEstado(p);",
   "  M.edit = (M.pedido.partidas || []).map(x => ({ ...x }));\n  pintarPedido();\n}\n// En cuanto el pedido cambia de estatus, lo de la etapa anterior queda bloqueado (un admin puede regresar un paso).\nfunction editable() { const p = M.pedido; return esVentas() && p.estado === 'recibido'; }\nfunction pintarPedido() {\n  const p = M.pedido;\n  const sig = siguienteEstado(p);"
  ],
  [
   "      ${conPrecio ? `<div style=\"text-align:right; margin-top:8px;\">Subtotal ${dinero(p.subtotal)} · IVA ${dinero(p.iva)} · <b>Total ${dinero(p.total)}</b></div>\n        <div class=\"muted\">${esc([p.tiempo_entrega && 'Entrega: ' + p.tiempo_entrega, p.vigencia && 'Vigencia: ' + p.vigencia].filter(Boolean).join(' · '))}</div>\n        ${p.notas_internas ? `<div class=\"muted\">🔒 ${esc(p.notas_internas)}</div>` : ''}` : ''}\n      ${esVentas() && p.cotizacion_enviada_en ? `<div class=\"fila\" style=\"margin-top:10px;\"><button onclick=\"verPdf()\">📄 Cotización PDF</button></div>` : ''}\n    </div>`;\n  }\n  const colores = cat('color').filter(c => c.activo);\n  return `<div class=\"tarjeta\"><h2>${p.estado === 'recibido' ? 'Revisar pedido y convertir en cotización' : 'Cotización (enviada, sin firmar: aún se puede corregir)'}</h2>\n    <div style=\"overflow-x:auto;\"><table><thead><tr><th style=\"width:70px\">Cant.</th><th>Artículo / descripción</th><th style=\"width:150px\">Color / tapicería</th><th style=\"width:120px\">P. unitario</th><th style=\"width:70px\">Desc. %</th><th style=\"width:110px; text-align:right\">Importe</th><th></th></tr></thead>\n    <tbody>${M.edit.map((x, i) => `<tr>\n      <td><input type=\"number\" min=\"1\" value=\"${x.cantidad}\" oninput=\"M.edit[${i}].cantidad=Number(this.value)||1; recalcular()\" /></td>",
   "      ${conPrecio ? `<div style=\"text-align:right; margin-top:8px;\">Subtotal ${dinero(p.subtotal)} · IVA ${dinero(p.iva)} · <b>Total ${dinero(p.total)}</b></div>\n        <div class=\"muted\">${esc([p.tiempo_entrega && 'Entrega: ' + p.tiempo_entrega, p.vigencia && 'Vigencia: ' + p.vigencia].filter(Boolean).join(' · '))}</div>\n        ${p.notas_internas ? `<div class=\"muted\">🔒 ${esc(p.notas_internas)}</div>` : ''}` : ''}\n      ${esVentas() && p.cotizacion_enviada_en ? `<div class=\"fila\" style=\"margin-top:10px;\"><button onclick=\"verPdf()\">📄 Cotización PDF</button>\n        ${p.estado === 'cotizacion' ? `<button onclick=\"reenviarCotizacion()\">📲 Volver a mandar el link</button>` : ''}</div>` : ''}\n      ${p.estado !== 'recibido' && p.estado !== 'cancelado' ? `<p class=\"muted\" style=\"margin:8px 0 0\">🔒 Bloqueada: el pedido ya cambió de estatus.${esAdmin() ? ' Para corregirla usa «Regresar un paso».' : ' Para corregirla, pídele a un administrador que la regrese un paso.'}</p>` : ''}\n    </div>`;\n  }\n  const colores = cat('color').filter(c => c.activo);\n  return `<div class=\"tarjeta\"><h2>Revisar pedido y convertir en cotización</h2>\n    <div style=\"overflow-x:auto;\"><table><thead><tr><th style=\"width:70px\">Cant.</th><th>Artículo / descripción</th><th style=\"width:150px\">Color / tapicería</th><th style=\"width:120px\">P. unitario</th><th style=\"width:70px\">Desc. %</th><th style=\"width:110px; text-align:right\">Importe</th><th></th></tr></thead>\n    <tbody>${M.edit.map((x, i) => `<tr>\n      <td><input type=\"number\" min=\"1\" value=\"${x.cantidad}\" oninput=\"M.edit[${i}].cantidad=Number(this.value)||1; recalcular()\" /></td>"
  ],
  [
   "    <div class=\"fila\" style=\"margin-top:8px; justify-content:flex-end;\">\n      <button onclick=\"guardarCotizacion()\">💾 Guardar</button>\n      ${p.cotizacion_enviada_en ? '<button onclick=\"verPdf()\">📄 PDF</button>' : ''}\n      <button class=\"pri\" onclick=\"enviarCotizacion()\">📤 ${p.estado === 'cotizacion' ? 'Volver a enviar' : 'Enviar cotización'}</button>\n    </div></div>`;\n}\nfunction elegirArticulo(i, v) {",
   "    <div class=\"fila\" style=\"margin-top:8px; justify-content:flex-end;\">\n      <button onclick=\"guardarCotizacion()\">💾 Guardar</button>\n      ${p.cotizacion_enviada_en ? '<button onclick=\"verPdf()\">📄 PDF</button>' : ''}\n      <button class=\"pri\" onclick=\"enviarCotizacion()\">📤 Enviar cotización</button>\n    </div></div>`;\n}\nfunction elegirArticulo(i, v) {"
  ],
  [
   "    await abrirPedido(M.pedido.id);\n    ofrecerWhatsapp(r.whatsapp, 'Cotización enviada', r.link);\n  } catch (e) { $('errCot').textContent = e.message; }\n}\nfunction ofrecerWhatsapp(w, titulo, link) {\n  if (!w) return toast(titulo);",
   "    await abrirPedido(M.pedido.id);\n    ofrecerWhatsapp(r.whatsapp, 'Cotización enviada', r.link);\n  } catch (e) { $('errCot').textContent = e.message; }\n}\nfunction reenviarCotizacion() {\n  const p = M.pedido, tel = (p.telefono || p.cliente_telefono || '').replace(/\\D/g, '');\n  ofrecerWhatsapp({ telefono: tel.length === 10 ? '52' + tel : (tel || null),\n    texto: `Hola ${p.cliente}, te compartimos la cotización de tu pedido ${folio(p)}. Revísala y fírmala aquí para confirmarlo: ${p.link}` }, 'Cotización', p.link);\n}\nfunction ofrecerWhatsapp(w, titulo, link) {\n  if (!w) return toast(titulo);"
  ],
  [
   "\nfunction seccionUnidades(p) {\n  if (!p.unidades.length) return '';\n  const ed = esVentas() && !['cancelado', 'entregado'].includes(p.estado);\n  const faltan = p.unidades.filter(u => !u.serie || !u.nip).length;\n  return `<div class=\"tarjeta\"><h2>Unidades: No. de serie y NIP</h2>\n    ${p.estado === 'confirmado' ? `<p class=\"muted\" style=\"margin-top:0\">Al completar serie y NIP de todas (${faltan} pendiente${faltan === 1 ? '' : 's'}), el pedido pasa solo a <b>Entró a producción</b>.</p>` : ''}\n    <table><thead><tr><th>Unidad</th><th>Color</th><th>No. de serie</th><th>NIP (interno)</th></tr></thead><tbody>\n    ${p.unidades.map(u => `<tr><td>${esc(u.descripcion)} <span class=\"muted\">#${u.n}</span></td><td>${esc(u.color || '')}</td>\n      <td>${ed ? `<input data-u=\"${u.id}\" data-k=\"serie\" value=\"${esc(u.serie || '')}\" style=\"text-transform:uppercase\" />` : esc(u.serie || '—')}</td>\n      <td>${ed ? `<input data-u=\"${u.id}\" data-k=\"nip\" value=\"${esc(u.nip || '')}\" />` : esc(u.nip || '—')}</td></tr>`).join('')}</tbody></table>\n    ${ed ? '<div class=\"err\" id=\"errUni\"></div><div class=\"fila\" style=\"justify-content:flex-end\"><button class=\"pri\" onclick=\"guardarUnidades()\">💾 Guardar series y NIP</button></div>' : ''}</div>`;\n}\nasync function guardarUnidades() {\n  const por = {};",
   "\nfunction seccionUnidades(p) {\n  if (!p.unidades.length) return '';\n  const ed = esVentas() && p.estado === 'confirmado';\n  const faltan = p.unidades.filter(u => !u.serie || !u.nip).length;\n  return `<div class=\"tarjeta\"><h2>Unidades: No. de serie y NIP</h2>\n    ${p.estado === 'confirmado' ? `<p class=\"muted\" style=\"margin-top:0\">Al completar serie y NIP de todas (${faltan} pendiente${faltan === 1 ? '' : 's'}), el pedido pasa solo a <b>Entró a producción</b>.</p>` : ''}\n    <table><thead><tr><th>Unidad</th><th>Color</th><th>No. de serie</th><th>NIP (interno)</th></tr></thead><tbody>\n    ${p.unidades.map(u => `<tr><td>${esc(u.descripcion)} <span class=\"muted\">#${u.n}</span></td><td>${esc(u.color || '')}</td>\n      <td>${ed ? `<input data-u=\"${u.id}\" data-k=\"serie\" value=\"${esc(u.serie || '')}\" style=\"text-transform:uppercase\" />` : esc(u.serie || '—')}</td>\n      <td>${ed ? `<input data-u=\"${u.id}\" data-k=\"nip\" value=\"${esc(u.nip || '')}\" />` : esc(u.nip || '—')}</td></tr>`).join('')}</tbody></table>\n    ${ed ? '<div class=\"err\" id=\"errUni\"></div><div class=\"fila\" style=\"justify-content:flex-end\"><button class=\"pri\" onclick=\"guardarUnidades()\">💾 Guardar series y NIP</button></div>'\n      : (p.estado !== 'cancelado' ? `<p class=\"muted\" style=\"margin:8px 0 0\">🔒 Bloqueadas: el pedido ya pasó a producción.${esAdmin() ? ' Para corregirlas usa «Regresar un paso».' : ''}</p>` : '')}</div>`;\n}\nasync function guardarUnidades() {\n  const por = {};"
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
