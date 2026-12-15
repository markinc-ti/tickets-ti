# -*- coding: utf-8 -*-
"""Soporte: permiso Admin. Soporte por persona para agregar/quitar opciones de las listas; los demas solo llenan"""
import os, sys

NOMBRE = 'fix_soporte_admin_listas'
CARPETA = 'tickets-ti'
MARCA = 'backend/app.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "            \"acceso_shopify\": usuario.get(\"acceso_shopify\", True),\n            \"acceso_turnos\": usuario.get(\"acceso_turnos\", True),\n            \"acceso_soporte\": usuario.get(\"acceso_soporte\", False),\n            \"acceso_inventarios\": bool(usuario.get(\"acceso_inventarios\", False) or usuario[\"rol\"] == \"admin\"),\n            \"acceso_dashboard\": usuario.get(\"acceso_dashboard\", True) if es_admin else True,\n            \"restriccion_categoria\": usuario.get(\"restriccion_categoria\") if es_admin else None,",
   "            \"acceso_shopify\": usuario.get(\"acceso_shopify\", True),\n            \"acceso_turnos\": usuario.get(\"acceso_turnos\", True),\n            \"acceso_soporte\": usuario.get(\"acceso_soporte\", False),\n            \"admin_soporte\": bool(usuario.get(\"admin_soporte\", False) or usuario[\"rol\"] == \"admin\"),\n            \"acceso_inventarios\": bool(usuario.get(\"acceso_inventarios\", False) or usuario[\"rol\"] == \"admin\"),\n            \"acceso_dashboard\": usuario.get(\"acceso_dashboard\", True) if es_admin else True,\n            \"restriccion_categoria\": usuario.get(\"restriccion_categoria\") if es_admin else None,"
  ],
  [
   "    acceso_shopify: Optional[bool] = None\n    acceso_turnos: Optional[bool] = None\n    acceso_soporte: Optional[bool] = None\n    ventanilla_turnos: Optional[str] = None\n    monitoreo_activo: Optional[bool] = None\n    sucursal_id: Optional[int] = None",
   "    acceso_shopify: Optional[bool] = None\n    acceso_turnos: Optional[bool] = None\n    acceso_soporte: Optional[bool] = None\n    admin_soporte: Optional[bool] = None\n    ventanilla_turnos: Optional[str] = None\n    monitoreo_activo: Optional[bool] = None\n    sucursal_id: Optional[int] = None"
  ],
  [
   "                           acceso_monitoreo=payload.acceso_monitoreo,\n                           acceso_shopify=payload.acceso_shopify,\n                           acceso_turnos=payload.acceso_turnos,\n                           acceso_soporte=payload.acceso_soporte,\n                           monitoreo_activo=payload.monitoreo_activo,\n                           **kwargs_extra)\n    return {\"ok\": True}",
   "                           acceso_monitoreo=payload.acceso_monitoreo,\n                           acceso_shopify=payload.acceso_shopify,\n                           acceso_turnos=payload.acceso_turnos,\n                           acceso_soporte=payload.acceso_soporte, admin_soporte=payload.admin_soporte,\n                           monitoreo_activo=payload.monitoreo_activo,\n                           **kwargs_extra)\n    return {\"ok\": True}"
  ],
  [
   "    \"\"\"Botón + del reporte: agrega un tipo de cliente, técnico, depósito dental o falla y ya queda para elegirlo.\"\"\"\n    if payload.tipo not in db.CATALOGOS_SOPORTE:\n        raise HTTPException(status_code=400, detail=\"Lista desconocida\")\n    if payload.tipo == \"modelo\" and usuario.get(\"rol\") not in (\"admin\", \"master\"):\n        raise HTTPException(status_code=403, detail=\"Solo el administrador agrega modelos.\")\n    nombre = db.agregar_catalogo_soporte(usuario[\"empresa_id\"], payload.tipo, payload.nombre, usuario[\"id\"])\n    return {\"nombre\": nombre, \"listas\": db.listar_catalogos_soporte(usuario[\"empresa_id\"])}\n",
   "    \"\"\"Botón + del reporte: agrega un tipo de cliente, técnico, depósito dental o falla y ya queda para elegirlo.\"\"\"\n    if payload.tipo not in db.CATALOGOS_SOPORTE:\n        raise HTTPException(status_code=400, detail=\"Lista desconocida\")\n    _solo_admin_soporte(usuario)\n    nombre = db.agregar_catalogo_soporte(usuario[\"empresa_id\"], payload.tipo, payload.nombre, usuario[\"id\"])\n    return {\"nombre\": nombre, \"listas\": db.listar_catalogos_soporte(usuario[\"empresa_id\"])}\n"
  ],
  [
   "    nombre: str = Field(min_length=2, max_length=150)\n\n\ndef _solo_admin_soporte(usuario):\n    if usuario.get(\"rol\") not in (\"admin\", \"master\"):\n        raise HTTPException(status_code=403, detail=\"Solo el administrador puede cambiar la lista de problemas.\")\n\n\n@app.post(\"/api/soporte/causas\")",
   "    nombre: str = Field(min_length=2, max_length=150)\n\n\ndef _es_admin_soporte(usuario):\n    \"\"\"Rol administrador o el permiso \"Admin. Soporte\" (solo para Soporte, no para toda la empresa).\"\"\"\n    return usuario.get(\"rol\") in (\"admin\", \"master\") or bool(usuario.get(\"admin_soporte\"))\n\n\ndef _solo_admin_soporte(usuario):\n    if not _es_admin_soporte(usuario):\n        raise HTTPException(status_code=403, detail=\"Solo quien tiene permiso de Admin. Soporte agrega o quita opciones de las listas.\")\n\n\n@app.post(\"/api/soporte/causas\")"
  ]
 ],
 "backend/db.py": [
  [
   "            END IF;\n        END $$;\n        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_soporte BOOLEAN NOT NULL DEFAULT FALSE;\n        CREATE TABLE IF NOT EXISTS soporte_reportes (\n            id SERIAL PRIMARY KEY,\n            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,",
   "            END IF;\n        END $$;\n        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_soporte BOOLEAN NOT NULL DEFAULT FALSE;\n        -- Admin. Soporte (dic 2026): agrega/quita opciones de las listas de Soporte (modelos, fallas,\n        -- técnicos, tipos de cliente, depósitos, causas). Los demás del área solo llenan reportes.\n        ALTER TABLE users ADD COLUMN IF NOT EXISTS admin_soporte BOOLEAN NOT NULL DEFAULT FALSE;\n        CREATE TABLE IF NOT EXISTS soporte_reportes (\n            id SERIAL PRIMARY KEY,\n            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,"
  ],
  [
   "                  u.restriccion_categoria, u.acceso_equipos, u.acceso_administracion, u.acceso_compras,\n                  u.acceso_rh, u.acceso_dashboard, u.acceso_tickets, u.acceso_reparaciones, u.acceso_laboratorio, u.acceso_laboratorio_entrega, u.acceso_logistica_reparaciones, u.acceso_proyectos, u.admin_proyectos, u.acceso_checador, u.acceso_entregas,\n                  u.acceso_checador_precio, u.acceso_marketing, u.acceso_crm, u.acceso_asistente_ia, u.acceso_datos_empleado_rh, u.acceso_monitoreo, u.acceso_shopify, u.monitoreo_activo,\n                  u.acceso_turnos, u.ventanilla_turnos, u.acceso_soporte, u.acceso_inventarios,\n                  (SELECT MAX(fecha_aceptacion) FROM consentimientos_monitoreo c WHERE c.usuario_id = u.id) AS monitoreo_aceptado_en,\n                  u.numero_empleado, u.sucursal_id, s.nombre AS sucursal_nombre,\n                  u.rfc, u.curp, u.numero_licencia, u.tipo_licencia, u.vigencia_licencia,",
   "                  u.restriccion_categoria, u.acceso_equipos, u.acceso_administracion, u.acceso_compras,\n                  u.acceso_rh, u.acceso_dashboard, u.acceso_tickets, u.acceso_reparaciones, u.acceso_laboratorio, u.acceso_laboratorio_entrega, u.acceso_logistica_reparaciones, u.acceso_proyectos, u.admin_proyectos, u.acceso_checador, u.acceso_entregas,\n                  u.acceso_checador_precio, u.acceso_marketing, u.acceso_crm, u.acceso_asistente_ia, u.acceso_datos_empleado_rh, u.acceso_monitoreo, u.acceso_shopify, u.monitoreo_activo,\n                  u.acceso_turnos, u.ventanilla_turnos, u.acceso_soporte, u.admin_soporte, u.acceso_inventarios,\n                  (SELECT MAX(fecha_aceptacion) FROM consentimientos_monitoreo c WHERE c.usuario_id = u.id) AS monitoreo_aceptado_en,\n                  u.numero_empleado, u.sucursal_id, s.nombre AS sucursal_nombre,\n                  u.rfc, u.curp, u.numero_licencia, u.tipo_licencia, u.vigencia_licencia,"
  ],
  [
   "        \"\"\"SELECT restriccion_categoria, acceso_equipos, acceso_administracion, acceso_compras, acceso_rh,\n                  acceso_dashboard, acceso_tickets, acceso_reparaciones, acceso_laboratorio, acceso_laboratorio_entrega, acceso_logistica_reparaciones, acceso_proyectos, admin_proyectos, acceso_checador, acceso_entregas, acceso_checador_precio,\n                  acceso_marketing, acceso_crm, acceso_asistente_ia, acceso_datos_empleado_rh, acceso_monitoreo, acceso_shopify, monitoreo_activo,\n                  acceso_turnos, ventanilla_turnos, ver_mi_asistencia, acceso_soporte, acceso_inventarios\n           FROM users WHERE id = %s\"\"\",\n        (usuario_id,),\n    )",
   "        \"\"\"SELECT restriccion_categoria, acceso_equipos, acceso_administracion, acceso_compras, acceso_rh,\n                  acceso_dashboard, acceso_tickets, acceso_reparaciones, acceso_laboratorio, acceso_laboratorio_entrega, acceso_logistica_reparaciones, acceso_proyectos, admin_proyectos, acceso_checador, acceso_entregas, acceso_checador_precio,\n                  acceso_marketing, acceso_crm, acceso_asistente_ia, acceso_datos_empleado_rh, acceso_monitoreo, acceso_shopify, monitoreo_activo,\n                  acceso_turnos, ventanilla_turnos, ver_mi_asistencia, acceso_soporte, admin_soporte, acceso_inventarios\n           FROM users WHERE id = %s\"\"\",\n        (usuario_id,),\n    )"
  ],
  [
   "                        acceso_logistica_reparaciones=None, acceso_proyectos=None, admin_proyectos=None, acceso_checador=None,\n                        acceso_checador_precio=None, acceso_marketing=None, acceso_crm=None, acceso_asistente_ia=None, acceso_inventarios=None,\n                        acceso_datos_empleado_rh=None, acceso_monitoreo=None, acceso_shopify=None, acceso_turnos=None,\n                        acceso_soporte=None,\n                        monitoreo_activo=None,\n                        sucursal_id=\"__sin_cambio__\", numero_empleado=\"__sin_cambio__\",\n                        rfc=\"__sin_cambio__\", curp=\"__sin_cambio__\", numero_licencia=\"__sin_cambio__\",",
   "                        acceso_logistica_reparaciones=None, acceso_proyectos=None, admin_proyectos=None, acceso_checador=None,\n                        acceso_checador_precio=None, acceso_marketing=None, acceso_crm=None, acceso_asistente_ia=None, acceso_inventarios=None,\n                        acceso_datos_empleado_rh=None, acceso_monitoreo=None, acceso_shopify=None, acceso_turnos=None,\n                        acceso_soporte=None, admin_soporte=None,\n                        monitoreo_activo=None,\n                        sucursal_id=\"__sin_cambio__\", numero_empleado=\"__sin_cambio__\",\n                        rfc=\"__sin_cambio__\", curp=\"__sin_cambio__\", numero_licencia=\"__sin_cambio__\","
  ],
  [
   "        campos.append(\"acceso_turnos = %s\"); valores.append(acceso_turnos)\n    if acceso_soporte is not None:\n        campos.append(\"acceso_soporte = %s\"); valores.append(acceso_soporte)\n    if ventanilla_turnos != \"__sin_cambio__\":  # permite mandar None explícito para quitarla\n        campos.append(\"ventanilla_turnos = %s\"); valores.append(ventanilla_turnos)\n    if monitoreo_activo is not None:",
   "        campos.append(\"acceso_turnos = %s\"); valores.append(acceso_turnos)\n    if acceso_soporte is not None:\n        campos.append(\"acceso_soporte = %s\"); valores.append(acceso_soporte)\n    if admin_soporte is not None:\n        campos.append(\"admin_soporte = %s\"); valores.append(admin_soporte)\n    if ventanilla_turnos != \"__sin_cambio__\":  # permite mandar None explícito para quitarla\n        campos.append(\"ventanilla_turnos = %s\"); valores.append(ventanilla_turnos)\n    if monitoreo_activo is not None:"
  ]
 ],
 "frontend/index.html": [
  [
   "  const nota = document.getElementById('sn_modelo_nota');\n  if (nota) nota.textContent = no.length ? `${origen} \"${no.join(', ')}\" y no está en la lista de modelos${_sopEsAdmin() ? ': agrégalo con el +.' : ': pídele al administrador que lo agregue.'}` : '';\n}\nfunction _sopEsAdmin() { return !!(SESION && SESION.usuario && ['admin', 'master'].includes(SESION.usuario.rol)); }\nconst SOP_CHIP_CLASE = { falla: 'sn_falla', modelo: 'sn_modelo_op' };\nconst SOP_CB_ALTA = { falla: 'sn_fallas', modelo: 'sn_modelos', falla_especifica: 'sn_fallas_esp' };\n// Botones que se prenden/apagan (selección múltiple) para fallas y modelos del alta.",
   "  const nota = document.getElementById('sn_modelo_nota');\n  if (nota) nota.textContent = no.length ? `${origen} \"${no.join(', ')}\" y no está en la lista de modelos${_sopEsAdmin() ? ': agrégalo con el +.' : ': pídele al administrador que lo agregue.'}` : '';\n}\nfunction _sopEsAdmin() { return !!(SESION && SESION.usuario && (['admin', 'master'].includes(SESION.usuario.rol) || (META && META.mis_permisos && META.mis_permisos.admin_soporte))); }\nconst SOP_CHIP_CLASE = { falla: 'sn_falla', modelo: 'sn_modelo_op' };\nconst SOP_CB_ALTA = { falla: 'sn_fallas', modelo: 'sn_modelos', falla_especifica: 'sn_fallas_esp' };\n// Botones que se prenden/apagan (selección múltiple) para fallas y modelos del alta."
  ],
  [
   "  const lst = cb.tipo === 'causa' ? ((SOP.catalogos || {}).causas || []) : (_sopListas()[cb.tipo] || []);\n  return [...lst, ...cb.sel.filter(s => !lst.some(x => _sopCbNorm(x) === _sopCbNorm(s)))];\n}\nfunction _sopCbPuedeAgregar(tipo) { return ['modelo', 'causa'].includes(tipo) ? _sopEsAdmin() : true; }\nfunction sopComboHtml(id, tipo, opts = {}) {\n  SOP_CB[id] = { tipo, multi: !!opts.multi, sel: [...new Set((opts.sel || []).filter(Boolean))], deshabilitado: !!opts.deshabilitado, q: '' };\n  return `<div class=\"sop-cb\" id=\"cb_${id}\">${_sopCbInterior(id)}</div>`;",
   "  const lst = cb.tipo === 'causa' ? ((SOP.catalogos || {}).causas || []) : (_sopListas()[cb.tipo] || []);\n  return [...lst, ...cb.sel.filter(s => !lst.some(x => _sopCbNorm(x) === _sopCbNorm(s)))];\n}\nfunction _sopCbPuedeAgregar(tipo) { return _sopEsAdmin(); }  // solo Admin. Soporte agrega; los demás solo llenan\nfunction sopComboHtml(id, tipo, opts = {}) {\n  SOP_CB[id] = { tipo, multi: !!opts.multi, sel: [...new Set((opts.sel || []).filter(Boolean))], deshabilitado: !!opts.deshabilitado, q: '' };\n  return `<div class=\"sop-cb\" id=\"cb_${id}\">${_sopCbInterior(id)}</div>`;"
  ],
  [
   "      <thead><tr>\n        <th>Persona</th><th>Rol</th>\n        <th class=\"col-check\">Tickets${casillaTodoColumna('acceso_tickets')}</th><th class=\"col-check\">Reparaciones${casillaTodoColumna('acceso_reparaciones')}</th><th class=\"col-check\">Laboratorio${casillaTodoColumna('acceso_laboratorio')}</th><th class=\"col-check\" title=\"Puede recibir de vuelta y entregar trabajos de Laboratorio en su sucursal\">Recibir/Entregar Lab.${casillaTodoColumna('acceso_laboratorio_entrega')}</th><th class=\"col-check\" title=\"Logística de reparaciones: revisión por calidad, listo para envío y entrega al chofer (ve todas las reparaciones)\">Logística Rep.${casillaTodoColumna('acceso_logistica_reparaciones')}</th><th class=\"col-check\" title=\"Ve el módulo de Proyectos (los suyos)\">Proyectos${casillaTodoColumna('acceso_proyectos')}</th><th class=\"col-check\" title=\"Crea y administra proyectos: fechas, horas, tareas y firmas (web y app)\">Admin. Proyectos${casillaTodoColumna('admin_proyectos')}</th><th class=\"col-check\" title=\"Checa entrada, comida y salida desde la app con selfie y ubicación (RH registra su foto en RH → Checador app)\">Checador app${casillaTodoColumna('acceso_checador')}</th><th class=\"col-check\">Entregas${casillaTodoColumna('acceso_entregas')}</th><th class=\"col-check\">Precios${casillaTodoColumna('acceso_checador_precio')}</th><th class=\"col-check\" title=\"Inventarios a puerta abierta en la app (contar con lote, ubicación, máximo y mínimo)\">Inventarios${casillaTodoColumna('acceso_inventarios')}</th><th class=\"col-check\">Equipos${casillaTodoColumna('acceso_equipos')}</th>\n        <th class=\"col-check\">Compras${casillaTodoColumna('acceso_compras')}</th><th class=\"col-check\">RH${casillaTodoColumna('acceso_rh')}</th><th class=\"col-check\">Marketing${casillaTodoColumna('acceso_marketing')}</th><th class=\"col-check\">CRM${casillaTodoColumna('acceso_crm')}</th><th class=\"col-check\">🐭${casillaTodoColumna('acceso_asistente_ia')}</th><th class=\"col-check\" title=\"Ver datos sensibles de empleados\">Datos RH${casillaTodoColumna('acceso_datos_empleado_rh')}</th><th class=\"col-check\" title=\"Ver la pestaña 🕵️ Monitoreo (bitácora de actividad) — distinto de la columna 'Monitoreo' de más adelante, que es si a ESA persona se le vigila\">Ver Monitoreo${casillaTodoColumna('acceso_monitoreo')}</th><th class=\"col-check\">🛍️ Shopify${casillaTodoColumna('acceso_shopify')}</th><th class=\"col-check\" title=\"Tomar/llamar turnos en su sucursal\">🎫 Turnos${casillaTodoColumna('acceso_turnos')}</th>${META.modulo_soporte ? `<th class=\"col-check\" title=\"Área de soporte técnico: crear y atender reportes\">🛠️ Soporte${casillaTodoColumna('acceso_soporte')}</th>` : ''}\n        <th class=\"col-check\">Dashboard${casillaTodoColumna('acceso_dashboard')}</th><th class=\"col-check\">Admin.${casillaTodoColumna('acceso_administracion')}</th><th class=\"col-check\">Monitoreo${casillaTodoColumna('monitoreo_activo')}</th>\n      </tr></thead>\n      <tbody id=\"tbody_accesos\">",
   "      <thead><tr>\n        <th>Persona</th><th>Rol</th>\n        <th class=\"col-check\">Tickets${casillaTodoColumna('acceso_tickets')}</th><th class=\"col-check\">Reparaciones${casillaTodoColumna('acceso_reparaciones')}</th><th class=\"col-check\">Laboratorio${casillaTodoColumna('acceso_laboratorio')}</th><th class=\"col-check\" title=\"Puede recibir de vuelta y entregar trabajos de Laboratorio en su sucursal\">Recibir/Entregar Lab.${casillaTodoColumna('acceso_laboratorio_entrega')}</th><th class=\"col-check\" title=\"Logística de reparaciones: revisión por calidad, listo para envío y entrega al chofer (ve todas las reparaciones)\">Logística Rep.${casillaTodoColumna('acceso_logistica_reparaciones')}</th><th class=\"col-check\" title=\"Ve el módulo de Proyectos (los suyos)\">Proyectos${casillaTodoColumna('acceso_proyectos')}</th><th class=\"col-check\" title=\"Crea y administra proyectos: fechas, horas, tareas y firmas (web y app)\">Admin. Proyectos${casillaTodoColumna('admin_proyectos')}</th><th class=\"col-check\" title=\"Checa entrada, comida y salida desde la app con selfie y ubicación (RH registra su foto en RH → Checador app)\">Checador app${casillaTodoColumna('acceso_checador')}</th><th class=\"col-check\">Entregas${casillaTodoColumna('acceso_entregas')}</th><th class=\"col-check\">Precios${casillaTodoColumna('acceso_checador_precio')}</th><th class=\"col-check\" title=\"Inventarios a puerta abierta en la app (contar con lote, ubicación, máximo y mínimo)\">Inventarios${casillaTodoColumna('acceso_inventarios')}</th><th class=\"col-check\">Equipos${casillaTodoColumna('acceso_equipos')}</th>\n        <th class=\"col-check\">Compras${casillaTodoColumna('acceso_compras')}</th><th class=\"col-check\">RH${casillaTodoColumna('acceso_rh')}</th><th class=\"col-check\">Marketing${casillaTodoColumna('acceso_marketing')}</th><th class=\"col-check\">CRM${casillaTodoColumna('acceso_crm')}</th><th class=\"col-check\">🐭${casillaTodoColumna('acceso_asistente_ia')}</th><th class=\"col-check\" title=\"Ver datos sensibles de empleados\">Datos RH${casillaTodoColumna('acceso_datos_empleado_rh')}</th><th class=\"col-check\" title=\"Ver la pestaña 🕵️ Monitoreo (bitácora de actividad) — distinto de la columna 'Monitoreo' de más adelante, que es si a ESA persona se le vigila\">Ver Monitoreo${casillaTodoColumna('acceso_monitoreo')}</th><th class=\"col-check\">🛍️ Shopify${casillaTodoColumna('acceso_shopify')}</th><th class=\"col-check\" title=\"Tomar/llamar turnos en su sucursal\">🎫 Turnos${casillaTodoColumna('acceso_turnos')}</th>${META.modulo_soporte ? `<th class=\"col-check\" title=\"Área de soporte técnico: crear y atender reportes\">🛠️ Soporte${casillaTodoColumna('acceso_soporte')}</th><th class=\"col-check\" title=\"Admin. Soporte: agrega y quita opciones de las listas (modelos, fallas, técnicos…). Sin esto solo llena reportes.\">Admin. Soporte${casillaTodoColumna('admin_soporte')}</th>` : ''}\n        <th class=\"col-check\">Dashboard${casillaTodoColumna('acceso_dashboard')}</th><th class=\"col-check\">Admin.${casillaTodoColumna('acceso_administracion')}</th><th class=\"col-check\">Monitoreo${casillaTodoColumna('monitoreo_activo')}</th>\n      </tr></thead>\n      <tbody id=\"tbody_accesos\">"
  ],
  [
   "            <td class=\"col-check\"><input type=\"checkbox\" ${u.acceso_monitoreo ? 'checked' : ''} onchange=\"cambiarAccesoModuloUI(${u.id}, 'acceso_monitoreo', this)\" title=\"Ver la pestaña 🕵️ Monitoreo (bitácora de actividad de empleados)\" data-campo=\"acceso_monitoreo\" /></td>\n            <td class=\"col-check\"><input type=\"checkbox\" ${u.acceso_shopify ? 'checked' : ''} onchange=\"cambiarAccesoModuloUI(${u.id}, 'acceso_shopify', this)\" title=\"Acceso al módulo de Shopify\" data-campo=\"acceso_shopify\" /></td>\n            <td class=\"col-check\"><input type=\"checkbox\" ${u.acceso_turnos ? 'checked' : ''} onchange=\"cambiarAccesoModuloUI(${u.id}, 'acceso_turnos', this)\" title=\"Tomar/llamar turnos en su sucursal\" data-campo=\"acceso_turnos\" /></td>\n            ${META.modulo_soporte ? `<td class=\"col-check\"><input type=\"checkbox\" ${u.acceso_soporte ? 'checked' : ''} onchange=\"cambiarAccesoModuloUI(${u.id}, 'acceso_soporte', this)\" title=\"Área de soporte técnico\" data-campo=\"acceso_soporte\" /></td>` : ''}\n            ${u.rol === 'admin' ? `\n              <td class=\"col-check\"><input type=\"checkbox\" ${u.acceso_dashboard ? 'checked' : ''} onchange=\"cambiarAccesoModuloUI(${u.id}, 'acceso_dashboard', this)\" data-campo=\"acceso_dashboard\" /></td>\n              <td class=\"col-check\"><input type=\"checkbox\" ${u.acceso_administracion ? 'checked' : ''} onchange=\"cambiarAccesoModuloUI(${u.id}, 'acceso_administracion', this)\" data-campo=\"acceso_administracion\" /></td>",
   "            <td class=\"col-check\"><input type=\"checkbox\" ${u.acceso_monitoreo ? 'checked' : ''} onchange=\"cambiarAccesoModuloUI(${u.id}, 'acceso_monitoreo', this)\" title=\"Ver la pestaña 🕵️ Monitoreo (bitácora de actividad de empleados)\" data-campo=\"acceso_monitoreo\" /></td>\n            <td class=\"col-check\"><input type=\"checkbox\" ${u.acceso_shopify ? 'checked' : ''} onchange=\"cambiarAccesoModuloUI(${u.id}, 'acceso_shopify', this)\" title=\"Acceso al módulo de Shopify\" data-campo=\"acceso_shopify\" /></td>\n            <td class=\"col-check\"><input type=\"checkbox\" ${u.acceso_turnos ? 'checked' : ''} onchange=\"cambiarAccesoModuloUI(${u.id}, 'acceso_turnos', this)\" title=\"Tomar/llamar turnos en su sucursal\" data-campo=\"acceso_turnos\" /></td>\n            ${META.modulo_soporte ? `<td class=\"col-check\"><input type=\"checkbox\" ${u.acceso_soporte ? 'checked' : ''} onchange=\"cambiarAccesoModuloUI(${u.id}, 'acceso_soporte', this)\" title=\"Área de soporte técnico\" data-campo=\"acceso_soporte\" /></td><td class=\"col-check\"><input type=\"checkbox\" ${u.admin_soporte ? 'checked' : ''} onchange=\"cambiarAccesoModuloUI(${u.id}, 'admin_soporte', this)\" title=\"Admin. Soporte: agrega y quita opciones de las listas\" data-campo=\"admin_soporte\" /></td>` : ''}\n            ${u.rol === 'admin' ? `\n              <td class=\"col-check\"><input type=\"checkbox\" ${u.acceso_dashboard ? 'checked' : ''} onchange=\"cambiarAccesoModuloUI(${u.id}, 'acceso_dashboard', this)\" data-campo=\"acceso_dashboard\" /></td>\n              <td class=\"col-check\"><input type=\"checkbox\" ${u.acceso_administracion ? 'checked' : ''} onchange=\"cambiarAccesoModuloUI(${u.id}, 'acceso_administracion', this)\" data-campo=\"acceso_administracion\" /></td>"
  ],
  [
   "        </label>\n        ${META.modulo_soporte ? `<label style=\"font-size:12px; display:flex; align-items:center; gap:6px;\">\n          <input type=\"checkbox\" id=\"e_acceso_soporte\" ${u.acceso_soporte ? 'checked' : ''} /> Área de 🛠️ Soporte técnico (crear y atender reportes)\n        </label>` : ''}\n      </div>\n      <div class=\"field\"><label>Ventanilla/Caja fija para Turnos (opcional)</label><input id=\"e_ventanilla_turnos\" value=\"${u.ventanilla_turnos ? escapeHtml(u.ventanilla_turnos) : ''}\" placeholder=\"ej. Caja 1, Ventanilla 3\" /></div>",
   "        </label>\n        ${META.modulo_soporte ? `<label style=\"font-size:12px; display:flex; align-items:center; gap:6px;\">\n          <input type=\"checkbox\" id=\"e_acceso_soporte\" ${u.acceso_soporte ? 'checked' : ''} /> Área de 🛠️ Soporte técnico (crear y atender reportes)\n        </label>\n        <label style=\"font-size:12px; display:flex; align-items:center; gap:6px;\">\n          <input type=\"checkbox\" id=\"e_admin_soporte\" ${u.admin_soporte ? 'checked' : ''} /> Admin. Soporte (agrega y quita modelos, fallas y demás opciones de las listas)\n        </label>` : ''}\n      </div>\n      <div class=\"field\"><label>Ventanilla/Caja fija para Turnos (opcional)</label><input id=\"e_ventanilla_turnos\" value=\"${u.ventanilla_turnos ? escapeHtml(u.ventanilla_turnos) : ''}\" placeholder=\"ej. Caja 1, Ventanilla 3\" /></div>"
  ],
  [
   "    payload.acceso_shopify = document.getElementById('e_acceso_shopify').checked;\n    payload.acceso_turnos = document.getElementById('e_acceso_turnos').checked;\n    if (document.getElementById('e_acceso_soporte')) payload.acceso_soporte = document.getElementById('e_acceso_soporte').checked;\n    payload.ventanilla_turnos = document.getElementById('e_ventanilla_turnos').value.trim() || null;\n  }\n  if (rol === 'admin') {",
   "    payload.acceso_shopify = document.getElementById('e_acceso_shopify').checked;\n    payload.acceso_turnos = document.getElementById('e_acceso_turnos').checked;\n    if (document.getElementById('e_acceso_soporte')) payload.acceso_soporte = document.getElementById('e_acceso_soporte').checked;\n    if (document.getElementById('e_admin_soporte')) payload.admin_soporte = document.getElementById('e_admin_soporte').checked;\n    payload.ventanilla_turnos = document.getElementById('e_ventanilla_turnos').value.trim() || null;\n  }\n  if (rol === 'admin') {"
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
