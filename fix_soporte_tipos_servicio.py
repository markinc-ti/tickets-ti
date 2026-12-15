# -*- coding: utf-8 -*-
"""Soporte: + y - para agregar/quitar tipos de servicio (Mantenimiento y Garantia fijos). Incluye fix_cambio_usuario_pantalla_doble"""
import os, sys

NOMBRE = 'fix_soporte_tipos_servicio'
CARPETA = 'tickets-ti'
MARCA = 'backend/app.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "    }\n\n\ndef _limpiar_soporte(datos: dict):\n    for k, v in list(datos.items()):\n        if isinstance(v, str):\n            datos[k] = v.strip() or None",
   "    }\n\n\ndef _limpiar_soporte(datos: dict, empresa_id=None):\n    for k, v in list(datos.items()):\n        if isinstance(v, str):\n            datos[k] = v.strip() or None"
  ],
  [
   "                    vistas.add(f.lower()); fallas.append(f)\n            datos[campo] = fallas\n    if \"tipo_servicio\" in datos and datos[\"tipo_servicio\"] not in db.TIPOS_SERVICIO_SOPORTE:\n        raise HTTPException(status_code=400, detail=\"Elige el tipo de servicio: mantenimiento, garantía, asesoría u otro.\")\n    if \"refacciones\" in datos and datos[\"refacciones\"] is not None:\n        limpias = []\n        for x in datos[\"refacciones\"][:100]:",
   "                    vistas.add(f.lower()); fallas.append(f)\n            datos[campo] = fallas\n    if \"tipo_servicio\" in datos and datos[\"tipo_servicio\"] not in db.TIPOS_SERVICIO_SOPORTE:\n        # Tipos de servicio que agregó la empresa con el + (se guardan con su nombre).\n        extras = _tipos_servicio_extra(empresa_id) if empresa_id else []\n        extra = next((x for x in extras if x.lower() == str(datos[\"tipo_servicio\"] or \"\").strip().lower()), None)\n        if not extra:\n            raise HTTPException(status_code=400, detail=\"Elige el tipo de servicio de la lista.\")\n        datos[\"tipo_servicio\"] = extra\n    if \"refacciones\" in datos and datos[\"refacciones\"] is not None:\n        limpias = []\n        for x in datos[\"refacciones\"][:100]:"
  ],
  [
   "    return datos\n\n\n@app.get(\"/api/soporte\")\ndef api_soporte_lista(estado: Optional[str] = None, q: Optional[str] = None, desde: Optional[str] = None,\n                      hasta: Optional[str] = None, tipo: Optional[str] = None, usuario: dict = Depends(requiere_acceso_soporte)):\n    reportes = db.listar_soporte(usuario[\"empresa_id\"], estado or None, (q or \"\").strip() or None,\n                                 desde=(desde or \"\").strip() or None, hasta=(hasta or \"\").strip() or None,\n                                 tipo=tipo if tipo in db.TIPOS_SERVICIO_SOPORTE else None)\n    for r in reportes:\n        r[\"folio_txt\"] = soporte_pdf.folio_txt(r)\n        r[\"estado_nombre\"] = db.ESTADOS_SOPORTE.get(r[\"estado\"], r[\"estado\"])\n        r[\"costo_total\"] = (r.pop(\"interno\", None) or {}).get(\"costo_total\")\n    return {\"reportes\": reportes, \"estados\": db.ESTADOS_SOPORTE, \"tipos\": db.TIPOS_SERVICIO_SOPORTE,\n            \"causas\": db.causas_soporte(usuario[\"empresa_id\"]), \"tipos_paqueteria\": TIPOS_PAQUETERIA_SOPORTE,\n            \"paqueterias\": PAQUETERIAS_SOPORTE, \"sugerencias\": db.sugerencias_soporte(usuario[\"empresa_id\"]),\n            \"listas\": db.listar_catalogos_soporte(usuario[\"empresa_id\"]), \"veredictos\": VEREDICTOS_SOPORTE, \"marcas\": MARCAS_SOPORTE}",
   "    return datos\n\n\ndef _tipos_servicio_extra(empresa_id):\n    return db.listar_catalogos_soporte(empresa_id).get(\"servicio\", [])\n\n\ndef _tipos_servicio_todos(empresa_id):\n    return {**db.TIPOS_SERVICIO_SOPORTE, **{x: x for x in _tipos_servicio_extra(empresa_id)}}\n\n\n@app.get(\"/api/soporte\")\ndef api_soporte_lista(estado: Optional[str] = None, q: Optional[str] = None, desde: Optional[str] = None,\n                      hasta: Optional[str] = None, tipo: Optional[str] = None, usuario: dict = Depends(requiere_acceso_soporte)):\n    reportes = db.listar_soporte(usuario[\"empresa_id\"], estado or None, (q or \"\").strip() or None,\n                                 desde=(desde or \"\").strip() or None, hasta=(hasta or \"\").strip() or None,\n                                 tipo=tipo if (tipo in db.TIPOS_SERVICIO_SOPORTE or tipo in _tipos_servicio_extra(usuario[\"empresa_id\"])) else None)\n    for r in reportes:\n        r[\"folio_txt\"] = soporte_pdf.folio_txt(r)\n        r[\"estado_nombre\"] = db.ESTADOS_SOPORTE.get(r[\"estado\"], r[\"estado\"])\n        r[\"costo_total\"] = (r.pop(\"interno\", None) or {}).get(\"costo_total\")\n    return {\"reportes\": reportes, \"estados\": db.ESTADOS_SOPORTE, \"tipos\": _tipos_servicio_todos(usuario[\"empresa_id\"]),\n            \"causas\": db.causas_soporte(usuario[\"empresa_id\"]), \"tipos_paqueteria\": TIPOS_PAQUETERIA_SOPORTE,\n            \"paqueterias\": PAQUETERIAS_SOPORTE, \"sugerencias\": db.sugerencias_soporte(usuario[\"empresa_id\"]),\n            \"listas\": db.listar_catalogos_soporte(usuario[\"empresa_id\"]), \"veredictos\": VEREDICTOS_SOPORTE, \"marcas\": MARCAS_SOPORTE}"
  ],
  [
   "\n@app.post(\"/api/soporte\")\ndef api_soporte_crear(payload: SoporteIn, usuario: dict = Depends(requiere_acceso_soporte)):\n    datos = _limpiar_soporte(payload.model_dump(exclude_unset=True))\n    if not datos.get(\"tipo_servicio\"):\n        raise HTTPException(status_code=400, detail=\"Elige el tipo de servicio: mantenimiento o garantía.\")\n    if not datos.get(\"numero_serie\"):",
   "\n@app.post(\"/api/soporte\")\ndef api_soporte_crear(payload: SoporteIn, usuario: dict = Depends(requiere_acceso_soporte)):\n    datos = _limpiar_soporte(payload.model_dump(exclude_unset=True), usuario[\"empresa_id\"])\n    if not datos.get(\"tipo_servicio\"):\n        raise HTTPException(status_code=400, detail=\"Elige el tipo de servicio: mantenimiento o garantía.\")\n    if not datos.get(\"numero_serie\"):"
  ],
  [
   "    _soporte_bloqueado(r)\n    if r[\"estado\"] in (\"cerrado\", \"cancelado\"):\n        raise HTTPException(status_code=400, detail=\"El reporte está cerrado. Reábrelo para cambiarlo.\")\n    datos = _limpiar_soporte(payload.model_dump(exclude_unset=True))\n    # Los datos de la orden no se mueven una vez creada: si vienen iguales se ignoran; si cambian, se rechaza.\n    for k in CAMPOS_ORDEN_SOPORTE:\n        if k in datos:",
   "    _soporte_bloqueado(r)\n    if r[\"estado\"] in (\"cerrado\", \"cancelado\"):\n        raise HTTPException(status_code=400, detail=\"El reporte está cerrado. Reábrelo para cambiarlo.\")\n    datos = _limpiar_soporte(payload.model_dump(exclude_unset=True), usuario[\"empresa_id\"])\n    # Los datos de la orden no se mueven una vez creada: si vienen iguales se ignoran; si cambian, se rechaza.\n    for k in CAMPOS_ORDEN_SOPORTE:\n        if k in datos:"
  ]
 ],
 "backend/db.py": [
  [
   "\n# Listas de Soporte que se arman con el botón +. Las de base salen aunque nadie haya agregado nada.\nCATALOGOS_SOPORTE = {\"tipo_cliente\": \"Tipo de cliente\", \"tecnico\": \"Técnico que instaló\", \"deposito\": \"Depósito dental\",\n                     \"falla\": \"Falla general\", \"falla_especifica\": \"Falla específica\", \"modelo\": \"Modelo\"}\n# Tipos de cliente de siempre: se guardan una vez como opciones normales para que el administrador también las pueda quitar.\nTIPOS_CLIENTE_SOPORTE_INICIALES = [\"Doctor / consultorio\", \"Clínica\", \"Escuela / universidad\", \"Hospital / gobierno\", \"Depósito dental\"]\nCATALOGOS_SOPORTE_BASE = {\n    \"tipo_cliente\": [], \"falla_especifica\": [],\n    \"tecnico\": [], \"deposito\": [],\n    # Fallas: empiezan en cero (pedido de Soporte, 9 dic 2026) y se van creando con el botón +.\n    \"falla\": [],",
   "\n# Listas de Soporte que se arman con el botón +. Las de base salen aunque nadie haya agregado nada.\nCATALOGOS_SOPORTE = {\"tipo_cliente\": \"Tipo de cliente\", \"tecnico\": \"Técnico que instaló\", \"deposito\": \"Depósito dental\",\n                     \"falla\": \"Falla general\", \"falla_especifica\": \"Falla específica\", \"modelo\": \"Modelo\",\n                     # Tipos de servicio extra (además de Mantenimiento y Garantía, que son fijos): 15 dic 2026.\n                     \"servicio\": \"Tipo de servicio\"}\n# Tipos de cliente de siempre: se guardan una vez como opciones normales para que el administrador también las pueda quitar.\nTIPOS_CLIENTE_SOPORTE_INICIALES = [\"Doctor / consultorio\", \"Clínica\", \"Escuela / universidad\", \"Hospital / gobierno\", \"Depósito dental\"]\nCATALOGOS_SOPORTE_BASE = {\n    \"tipo_cliente\": [], \"falla_especifica\": [], \"servicio\": [],\n    \"tecnico\": [], \"deposito\": [],\n    # Fallas: empiezan en cero (pedido de Soporte, 9 dic 2026) y se van creando con el botón +.\n    \"falla\": [],"
  ]
 ],
 "frontend/index.html": [
  [
   "  document.getElementById('checadorPrecioScreen').style.display = 'none';\n  document.getElementById('menuScreen').style.display = 'none';\n  document.getElementById('dashboardScreen').style.display = 'none';\n  cerrarModal();\n\n  // Limpia todo el estado en memoria de la sesión anterior, para que",
   "  document.getElementById('checadorPrecioScreen').style.display = 'none';\n  document.getElementById('menuScreen').style.display = 'none';\n  document.getElementById('dashboardScreen').style.display = 'none';\n  // Y cualquier otra pantalla de módulo (Soporte, Turnos…): al cambiar de usuario se quedaban\n  // abiertas debajo del menú de la sesión nueva y la pantalla se veía duplicada.\n  document.querySelectorAll('[id$=\"Screen\"]').forEach(el => { if (el.id !== 'loginScreen') el.style.display = 'none'; });\n  cerrarModal();\n\n  // Limpia todo el estado en memoria de la sesión anterior, para que"
  ],
  [
   "  document.getElementById('checadorPrecioScreen').style.display = 'none';\n  document.getElementById('menuScreen').style.display = 'none';\n  document.getElementById('dashboardScreen').style.display = 'none';\n  reiniciarTimerInactividad();\n\n  if (SESION.usuario.rol === 'superadmin') {",
   "  document.getElementById('checadorPrecioScreen').style.display = 'none';\n  document.getElementById('menuScreen').style.display = 'none';\n  document.getElementById('dashboardScreen').style.display = 'none';\n  // Cualquier otra pantalla de módulo que se haya quedado abierta (Soporte, Turnos…).\n  document.querySelectorAll('[id$=\"Screen\"]').forEach(el => { if (el.id !== 'loginScreen') el.style.display = 'none'; });\n  reiniciarTimerInactividad();\n\n  if (SESION.usuario.rol === 'superadmin') {"
  ],
  [
   "const sopTipo = (t) => t === 'garantia' ? '<span style=\"font-size:11px; font-weight:800; color:#0E4C92;\">🛡️ GARANTÍA</span>'\n  : t === 'asesoria' ? '<span style=\"font-size:11px; font-weight:800; color:#8E6BD1;\">💬 ASESORÍA</span>'\n  : t === 'otro' ? '<span style=\"font-size:11px; font-weight:800; color:#777;\">• OTRO</span>'\n  : '<span style=\"font-size:11px; font-weight:800; color:#2E7D4F;\">🛠️ MANTENIMIENTO</span>';\nconst sopLiga = (r) => `${window.location.origin}/soporte/${r.token}`;\n",
   "const sopTipo = (t) => t === 'garantia' ? '<span style=\"font-size:11px; font-weight:800; color:#0E4C92;\">🛡️ GARANTÍA</span>'\n  : t === 'asesoria' ? '<span style=\"font-size:11px; font-weight:800; color:#8E6BD1;\">💬 ASESORÍA</span>'\n  : t === 'otro' ? '<span style=\"font-size:11px; font-weight:800; color:#777;\">• OTRO</span>'\n  : (t && t !== 'mantenimiento') ? `<span style=\"font-size:11px; font-weight:800; color:#B5651D;\">🔹 ${escapeHtml(String(t).toUpperCase())}</span>`\n  : '<span style=\"font-size:11px; font-weight:800; color:#2E7D4F;\">🛠️ MANTENIMIENTO</span>';\nconst sopLiga = (r) => `${window.location.origin}/soporte/${r.token}`;\n"
  ],
  [
   "// queda como etiquetas con ✕. El + agrega una opción nueva (y la deja elegida); el − (solo administrador) quita opciones\n// de la lista (los reportes que ya la tenían la conservan).\nconst SOP_CB = {};\nconst SOP_CB_NOMBRE = { tipo_cliente: 'tipo de cliente', tecnico: 'técnico', deposito: 'depósito dental', modelo: 'modelo',\n  falla: 'falla general', falla_especifica: 'falla específica', causa: 'problema' };\nfunction _sopCbNorm(s) { return String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim(); }\nfunction _sopCbOpciones(cb) {",
   "// queda como etiquetas con ✕. El + agrega una opción nueva (y la deja elegida); el − (solo administrador) quita opciones\n// de la lista (los reportes que ya la tenían la conservan).\nconst SOP_CB = {};\nconst SOP_CB_NOMBRE = { servicio: 'tipo de servicio', tipo_cliente: 'tipo de cliente', tecnico: 'técnico', deposito: 'depósito dental', modelo: 'modelo',\n  falla: 'falla general', falla_especifica: 'falla específica', causa: 'problema' };\nfunction _sopCbNorm(s) { return String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim(); }\nfunction _sopCbOpciones(cb) {"
  ],
  [
   "  pintar();\n}\n\nlet SOP_NUEVO = { fotoSerie: null };\nasync function abrirNuevoSoporte() {\n  if (!SOP.catalogos || !SOP.catalogos.listas) { try { SOP.catalogos = await api('/api/soporte?estado=abiertos'); } catch (e) { SOP.catalogos = SOP.catalogos || {}; } }",
   "  pintar();\n}\n\n// ---- 2. Tipo de servicio: Mantenimiento y Garantía (fijos) + los que agregue Admin. Soporte con + (15 dic 2026) ----\nfunction _sopTiposServicioHtml(sel) {\n  const tipos = [['mantenimiento', '🛠️ Mantenimiento'], ['garantia', '🛡️ Garantía'],\n                 ...(_sopListas().servicio || []).map(x => [x, '🔹 ' + escapeHtml(x)])];\n  return `<div style=\"display:flex; gap:10px; margin:6px 0 4px; flex-wrap:wrap; align-items:stretch;\">\n    ${tipos.map(([v, t]) => `<label class=\"cv-caja\" style=\"flex:1; min-width:150px; cursor:pointer; display:flex; gap:8px; align-items:center;\"><input style=\"width:auto;\" type=\"radio\" name=\"sn_tipo\" value=\"${escapeHtml(v)}\" ${v === sel ? 'checked' : ''} /> <b>${t}</b></label>`).join('')}\n    ${_sopEsAdmin() ? `<button type=\"button\" class=\"secondary\" style=\"padding:6px 14px; font-size:18px;\" title=\"Agregar tipo de servicio\" onclick=\"sopServicioMas()\">+</button>\n      <button type=\"button\" class=\"secondary\" style=\"padding:6px 14px; font-size:18px;\" title=\"Quitar tipos de servicio\" onclick=\"sopServicioMenos()\">−</button>` : ''}\n  </div>`;\n}\nfunction _sopRepintarTipos(sel) {\n  const caja = document.getElementById('sn_tipos'); if (!caja) return;\n  const actual = sel !== undefined ? sel : ((document.querySelector('input[name=\"sn_tipo\"]:checked') || {}).value || '');\n  caja.innerHTML = _sopTiposServicioHtml(actual);\n}\nfunction sopServicioMas() {\n  const capa = _sopCbCapa(`<h3 style=\"margin:0 0 8px;\">➕ Nuevo tipo de servicio</h3>\n    <input id=\"sop_mini_txt\" placeholder=\"Ej. Instalación, Capacitación…\" maxlength=\"60\" />\n    <div id=\"sop_mini_err\" class=\"error-msg\"></div>\n    <div style=\"display:flex; gap:8px; margin-top:10px;\"><button class=\"secondary\" style=\"flex:1;\" id=\"sop_mini_no\">Cancelar</button>\n      <button class=\"primary\" style=\"flex:1;\" id=\"sop_mini_ok\">Agregar</button></div>`);\n  const txt = document.getElementById('sop_mini_txt');\n  const guardar = async () => {\n    const nombre = txt.value.trim();\n    if (nombre.length < 2) { document.getElementById('sop_mini_err').textContent = 'Escribe el nombre.'; return; }\n    if (['mantenimiento', 'garantia', 'garantía'].includes(nombre.toLowerCase())) { document.getElementById('sop_mini_err').textContent = 'Ese ya existe.'; return; }\n    try {\n      const r = await api('/api/soporte/catalogos', { method: 'POST', body: JSON.stringify({ tipo: 'servicio', nombre }) });\n      _sopCbUsarListas(r);\n      capa.remove();\n      _sopRepintarTipos(r.nombre || nombre);\n    } catch (e) { document.getElementById('sop_mini_err').textContent = e.message; }\n  };\n  document.getElementById('sop_mini_ok').onclick = guardar;\n  document.getElementById('sop_mini_no').onclick = () => capa.remove();\n  txt.addEventListener('keydown', (e) => { if (e.key === 'Enter') guardar(); });\n  txt.focus();\n}\nfunction sopServicioMenos() {\n  let capa;\n  const pintar = (msg) => {\n    const lst = _sopListas().servicio || [];\n    const html = `<h3 style=\"margin:0 0 4px;\">➖ Quitar tipos de servicio</h3>\n      <p style=\"font-size:12px; color:var(--muted); margin:0 0 10px;\">Mantenimiento y Garantía son fijos. Quitar uno solo lo saca de la lista; los reportes que ya lo tenían lo conservan.</p>\n      ${lst.map(c => `<div style=\"display:flex; justify-content:space-between; align-items:center; gap:8px; padding:6px 0; border-bottom:1px dashed var(--line);\">\n        <span style=\"font-size:13px;\">${escapeHtml(c)}</span>\n        <button class=\"secondary\" style=\"font-size:11px; padding:3px 10px; color:#D8192F;\" data-q=\"${escapeHtml(c)}\">− Quitar</button></div>`).join('') || '<p style=\"font-size:12px; color:var(--muted);\">No hay tipos agregados.</p>'}\n      <div class=\"error-msg\">${msg ? escapeHtml(msg) : ''}</div>\n      <button class=\"secondary\" style=\"width:100%; margin-top:10px;\" id=\"sop_quitar_ok\">Listo</button>`;\n    if (!capa) capa = _sopCbCapa(html); else capa.firstElementChild.innerHTML = html;\n    capa.querySelectorAll('[data-q]').forEach(b => b.onclick = async () => {\n      if (!confirm(`¿Quitar \"${b.dataset.q}\" de la lista?`)) return;\n      try {\n        _sopCbUsarListas(await api(`/api/soporte/catalogos?tipo=servicio&nombre=${encodeURIComponent(b.dataset.q)}`, { method: 'DELETE' }));\n        _sopRepintarTipos();\n        pintar();\n      } catch (e) { pintar(e.message); }\n    });\n    document.getElementById('sop_quitar_ok').onclick = () => capa.remove();\n  };\n  pintar();\n}\n\nlet SOP_NUEVO = { fotoSerie: null };\nasync function abrirNuevoSoporte() {\n  if (!SOP.catalogos || !SOP.catalogos.listas) { try { SOP.catalogos = await api('/api/soporte?estado=abiertos'); } catch (e) { SOP.catalogos = SOP.catalogos || {}; } }"
  ],
  [
   "    <label style=\"font-size:12px; display:inline-flex; gap:6px; align-items:center; margin-top:4px;\"><input type=\"checkbox\" id=\"sn_sinserie\" style=\"width:auto;\" onchange=\"document.getElementById('sn_serie').disabled = this.checked\" /> No tiene / no se lee la serie</label>\n    <div id=\"sn_serie_info\" style=\"font-size:12px; margin-top:4px;\"></div>\n    ${et('2. Tipo de servicio *')}\n    <div style=\"display:flex; gap:10px; margin:6px 0 4px;\">\n      <label class=\"cv-caja\" style=\"flex:1; cursor:pointer; display:flex; gap:8px; align-items:center;\"><input style=\"width:auto;\" type=\"radio\" name=\"sn_tipo\" value=\"mantenimiento\" /> <b>🛠️ Mantenimiento</b></label>\n      <label class=\"cv-caja\" style=\"flex:1; cursor:pointer; display:flex; gap:8px; align-items:center;\"><input style=\"width:auto;\" type=\"radio\" name=\"sn_tipo\" value=\"garantia\" /> <b>🛡️ Garantía</b></label>\n    </div>\n    ${et('3. Datos del cliente (todo es obligatorio, menos el correo)')}\n    <div class=\"row-2\">\n      <div class=\"field\"><label>Tipo de cliente *</label>${_sopSelectMas('sn_ctipo', 'tipo_cliente', '')}</div>",
   "    <label style=\"font-size:12px; display:inline-flex; gap:6px; align-items:center; margin-top:4px;\"><input type=\"checkbox\" id=\"sn_sinserie\" style=\"width:auto;\" onchange=\"document.getElementById('sn_serie').disabled = this.checked\" /> No tiene / no se lee la serie</label>\n    <div id=\"sn_serie_info\" style=\"font-size:12px; margin-top:4px;\"></div>\n    ${et('2. Tipo de servicio *')}\n    <div id=\"sn_tipos\">${_sopTiposServicioHtml('')}</div>\n    ${et('3. Datos del cliente (todo es obligatorio, menos el correo)')}\n    <div class=\"row-2\">\n      <div class=\"field\"><label>Tipo de cliente *</label>${_sopSelectMas('sn_ctipo', 'tipo_cliente', '')}</div>"
  ],
  [
   "  const r = SOP.actual;\n  const empresa = META.empresa_nombre || '';\n  const texto = cual === 'orden'\n    ? `Hola ${r.cliente_nombre}, te saluda Soporte Técnico de ${empresa}. Generamos tu orden de servicio ${r.folio_txt} (${r.tipo_servicio === 'garantia' ? 'garantía' : 'mantenimiento'}${r.numero_serie ? ', serie ' + r.numero_serie : ''}). Por favor revísala y fírmala aquí desde tu celular: ${sopLiga(r)}`\n    : `Hola ${r.cliente_nombre}, ya tenemos el diagnóstico de tu equipo (orden ${r.folio_txt}). Aquí puedes ver el diagnóstico, qué se le va a hacer y ${((r.seguimiento || {}).atencion || 'envio') === 'visita' ? 'los datos de la visita' : 'el envío'}: ${sopLiga(r)}`;\n  const tel = _telWhatsApp(r.cliente_telefono);\n  window.open(`https://wa.me/${tel}?text=${encodeURIComponent(texto)}`, '_blank');",
   "  const r = SOP.actual;\n  const empresa = META.empresa_nombre || '';\n  const texto = cual === 'orden'\n    ? `Hola ${r.cliente_nombre}, te saluda Soporte Técnico de ${empresa}. Generamos tu orden de servicio ${r.folio_txt} (${r.tipo_servicio === 'garantia' ? 'garantía' : r.tipo_servicio === 'mantenimiento' ? 'mantenimiento' : String(r.tipo_servicio || '').toLowerCase()}${r.numero_serie ? ', serie ' + r.numero_serie : ''}). Por favor revísala y fírmala aquí desde tu celular: ${sopLiga(r)}`\n    : `Hola ${r.cliente_nombre}, ya tenemos el diagnóstico de tu equipo (orden ${r.folio_txt}). Aquí puedes ver el diagnóstico, qué se le va a hacer y ${((r.seguimiento || {}).atencion || 'envio') === 'visita' ? 'los datos de la visita' : 'el envío'}: ${sopLiga(r)}`;\n  const tel = _telWhatsApp(r.cliente_telefono);\n  window.open(`https://wa.me/${tel}?text=${encodeURIComponent(texto)}`, '_blank');"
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
