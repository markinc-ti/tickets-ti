# -*- coding: utf-8 -*-
"""Pestañas separadas Documentos | Calendario SGC, botón propio en el menú, oculta el aviso de Microsip de pruebas dentro del calendario y deja a sysdba como administrador fijo del módulo."""
import os, sys

NOMBRE = 'Documentos SGC: pestañas Documentos/Calendario, botón Calendario SGC en el menú y sysdba administrador fijo'
CARPETA = 'tickets-ti'
MARCA = 'backend/docs_sgc.py'

ARCHIVOS = {
 "backend/docs_sgc.py": [
  [
   "ver_calendario = None   # app.py pone aquí quién puede ver el Calendario SGC (acceso a Proyectos)\n\n\ndef es_admin(u):\n    eid = u[\"empresa_id\"]\n    if ddb.es_admin_modulo(eid, u[\"id\"]):\n        return True\n    return u.get(\"rol\") == \"admin\" and not ddb.hay_admin_modulo(eid)\n",
   "ver_calendario = None   # app.py pone aquí quién puede ver el Calendario SGC (acceso a Proyectos)\n\n\n# Administradores fijos del módulo (además de los que agregue Mejora Continua): no se pueden quitar.\n# Por default sysdba (Sistemas). Se cambia con DOCS_SGC_ADMINS_FIJOS=\"usuario1,usuario2\".\ndef admins_fijos():\n    return {x.strip().lower() for x in (os.getenv(\"DOCS_SGC_ADMINS_FIJOS\") or \"sysdba\").split(\",\") if x.strip()}\n\n\ndef es_admin_fijo(u):\n    return u.get(\"rol\") == \"admin\" and (u.get(\"username\") or \"\").strip().lower() in admins_fijos()\n\n\ndef es_admin(u):\n    eid = u[\"empresa_id\"]\n    if es_admin_fijo(u) or ddb.es_admin_modulo(eid, u[\"id\"]):\n        return True\n    return u.get(\"rol\") == \"admin\" and not ddb.hay_admin_modulo(eid)\n"
  ],
  [
   "                                            \"departamento\": ctx.u.get(\"departamento\")},\n           \"dav_url\": _base(request) + DAV, \"clave\": ddb.limpia(clave and {\"creada_en\": clave[\"creada_en\"], \"ultimo_uso\": clave[\"ultimo_uso\"]}),\n           \"almacen\": \"r2\" if r2_ok else \"base\", \"max_mb\": 100 if r2_ok else 25,\n           \"bootstrap\": ctx.admin and not ddb.hay_admin_modulo(ctx.eid),\n           \"calendario_sgc\": _puede_calendario(ctx.u)}\n    if ctx.admin:\n        out[\"uso\"] = ddb.uso(ctx.eid)",
   "                                            \"departamento\": ctx.u.get(\"departamento\")},\n           \"dav_url\": _base(request) + DAV, \"clave\": ddb.limpia(clave and {\"creada_en\": clave[\"creada_en\"], \"ultimo_uso\": clave[\"ultimo_uso\"]}),\n           \"almacen\": \"r2\" if r2_ok else \"base\", \"max_mb\": 100 if r2_ok else 25,\n           \"bootstrap\": ctx.admin and not es_admin_fijo(ctx.u) and not ddb.hay_admin_modulo(ctx.eid),\n           \"admin_fijo\": es_admin_fijo(ctx.u),\n           \"calendario_sgc\": _puede_calendario(ctx.u)}\n    if ctx.admin:\n        out[\"uso\"] = ddb.uso(ctx.eid)"
  ],
  [
   "@router.get(\"/api/docs/catalogos\")\ndef api_catalogos(ctx: Contexto = Depends(_ctx_admin)):\n    return {\"departamentos\": ddb.listar_departamentos(ctx.eid), \"usuarios\": ddb.listar_usuarios(ctx.eid),\n            \"admins\": ddb.listar_admins(ctx.eid)}\n\n\nclass AdminIn(BaseModel):",
   "@router.get(\"/api/docs/catalogos\")\ndef api_catalogos(ctx: Contexto = Depends(_ctx_admin)):\n    return {\"departamentos\": ddb.listar_departamentos(ctx.eid), \"usuarios\": ddb.listar_usuarios(ctx.eid),\n            \"admins\": ddb.listar_admins(ctx.eid), \"fijos\": _fijos(ctx.eid)}\n\n\ndef _fijos(eid):\n    fijos = admins_fijos()\n    return [{\"id\": u[\"id\"], \"nombre_completo\": u[\"nombre_completo\"], \"username\": u.get(\"username\")}\n            for u in ddb.listar_usuarios(eid)\n            if (u.get(\"username\") or \"\").strip().lower() in fijos and u.get(\"rol\") == \"admin\"]\n\n\nclass AdminIn(BaseModel):"
  ]
 ],
 "backend/docs_sgc_db.py": [
  [
   "\n\ndef listar_usuarios(empresa_id):\n    return _q(\"\"\"SELECT u.id, u.nombre_completo, u.username,\n                        COALESCE(NULLIF(TRIM(u.departamento), ''), s.departamento) AS departamento\n                 FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id\n                 WHERE u.empresa_id = %s AND u.activo AND COALESCE(TRIM(u.username), '') <> ''",
   "\n\ndef listar_usuarios(empresa_id):\n    return _q(\"\"\"SELECT u.id, u.nombre_completo, u.username, u.rol,\n                        COALESCE(NULLIF(TRIM(u.departamento), ''), s.departamento) AS departamento\n                 FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id\n                 WHERE u.empresa_id = %s AND u.activo AND COALESCE(TRIM(u.username), '') <> ''"
  ]
 ],
 "frontend/docs_sgc.html": [
  [
   "  ol li { margin: 6px 0; }\n  .vacio { color: var(--gris); padding: 18px 4px; }\n  .fila { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }\n  .vistas { display: inline-flex; border: 1px solid var(--linea); border-radius: 10px; overflow: hidden; }\n  .vistas button { border: 0; border-radius: 0; }\n  .vistas button.on { background: var(--acento); color: #fff; }\n  #vistaCal { display: none; height: calc(100vh - 70px); }\n  #vistaCal iframe { width: 100%; height: 100%; border: 0; display: block; background: #1a1b1d; }\n  @media (max-width: 820px) { .cuerpo { grid-template-columns: 1fr; } .arbol { position: static; max-height: none; } .buscar { width: 100%; } }\n</style>\n</head>\n<body>\n<header>\n  <div><h1>🗂️ Documentos SGC</h1><div class=\"sub\" id=\"subt\">Cargando…</div></div>\n  <span class=\"vistas\" id=\"vistas\" style=\"display:none\"><button class=\"on\" id=\"vDocs\" onclick=\"vista('docs')\">🗂️ Documentos</button><button id=\"vCal\" onclick=\"vista('cal')\">📅 Calendario SGC</button></span>\n  <div class=\"esp\"></div>\n  <input class=\"buscar solo-docs\" id=\"q\" placeholder=\"Buscar documento…\" oninput=\"buscar()\" />\n  <button class=\"solo-docs\" onclick=\"verWindows()\" title=\"Abrir estas carpetas desde el Explorador de Windows\">🪟 Conectar desde Windows</button>",
   "  ol li { margin: 6px 0; }\n  .vacio { color: var(--gris); padding: 18px 4px; }\n  .fila { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }\n  .pestanas { display: none; gap: 10px; padding: 12px 20px 0; border-bottom: 2px solid var(--linea); background: #fff; flex-wrap: wrap; }\n  .pestanas button { border: 1px solid var(--linea); border-bottom: 0; border-radius: 12px 12px 0 0; padding: 10px 22px; font-size: 15px; font-weight: 700;\n    background: #f2f4f8; color: var(--gris); margin-bottom: -2px; }\n  .pestanas button.on { background: #fff; color: var(--acento); border-color: var(--linea); border-bottom: 2px solid #fff; box-shadow: inset 0 3px 0 var(--acento); }\n  .pestanas button:disabled { opacity: .45; cursor: default; }\n  #vistaCal { display: none; }\n  #vistaCal iframe { width: 100%; height: 100%; border: 0; display: block; background: #fff; }\n  @media (max-width: 820px) { .cuerpo { grid-template-columns: 1fr; } .arbol { position: static; max-height: none; } .buscar { width: 100%; } }\n</style>\n</head>\n<body>\n<header>\n  <div><h1>🗂️ Documentos SGC</h1><div class=\"sub\" id=\"subt\">Cargando…</div></div>\n  <div class=\"esp\"></div>\n  <input class=\"buscar solo-docs\" id=\"q\" placeholder=\"Buscar documento…\" oninput=\"buscar()\" />\n  <button class=\"solo-docs\" onclick=\"verWindows()\" title=\"Abrir estas carpetas desde el Explorador de Windows\">🪟 Conectar desde Windows</button>"
  ],
  [
   "  </span>\n  <button onclick=\"location.href='/'\">← Regresar</button>\n</header>\n<div id=\"vistaCal\"></div>\n<div class=\"cuerpo\" id=\"vistaDocs\">\n  <div class=\"panel arbol\"><div class=\"fila\" style=\"justify-content:space-between;margin-bottom:6px\"><b>Carpetas</b>",
   "  </span>\n  <button onclick=\"location.href='/'\">← Regresar</button>\n</header>\n<nav class=\"pestanas\" id=\"vistas\"><button class=\"on\" id=\"vDocs\" onclick=\"vista('docs')\">🗂️ Documentos</button><button id=\"vCal\" onclick=\"vista('cal')\">📅 Calendario SGC</button></nav>\n<div id=\"vistaCal\"></div>\n<div class=\"cuerpo\" id=\"vistaDocs\">\n  <div class=\"panel arbol\"><div class=\"fila\" style=\"justify-content:space-between;margin-bottom:6px\"><b>Carpetas</b>"
  ],
  [
   "  document.querySelectorAll('.solo-docs').forEach(x => x.style.display = cal ? 'none' : '');\n  if (S.meta && !S.meta.solo_calendario) $('botonesAdmin').style.display = (!cal && admin()) ? 'inline-flex' : 'none';\n  if (cal && !$('vistaCal').firstChild) $('vistaCal').innerHTML = '<iframe src=\"/?vista=calendario-sgc&embed=1\" title=\"Calendario SGC\"></iframe>';\n  const u = new URL(location.href); cal ? u.searchParams.set('vista', 'calendario') : u.searchParams.delete('vista'); history.replaceState(null, '', u);\n}\n\nasync function iniciar() {\n  try { S.meta = await api('/api/docs/meta'); }",
   "  document.querySelectorAll('.solo-docs').forEach(x => x.style.display = cal ? 'none' : '');\n  if (S.meta && !S.meta.solo_calendario) $('botonesAdmin').style.display = (!cal && admin()) ? 'inline-flex' : 'none';\n  if (cal && !$('vistaCal').firstChild) $('vistaCal').innerHTML = '<iframe src=\"/?vista=calendario-sgc&embed=1\" title=\"Calendario SGC\"></iframe>';\n  altoCal();\n  const u = new URL(location.href); cal ? u.searchParams.set('vista', 'calendario') : u.searchParams.delete('vista'); history.replaceState(null, '', u);\n}\n\nfunction altoCal() {   // el calendario ocupa todo lo que queda de pantalla debajo de las pestañas\n  const c = $('vistaCal'); if (c.style.display === 'none') return;\n  c.style.height = Math.max(420, window.innerHeight - c.getBoundingClientRect().top) + 'px';\n}\nwindow.addEventListener('resize', altoCal);\n\nasync function iniciar() {\n  try { S.meta = await api('/api/docs/meta'); }"
  ],
  [
   "  if (S.meta.solo_calendario) {\n    $('subt').textContent = u.nombre || u.username || '';\n    document.querySelectorAll('.solo-docs, #botonesAdmin').forEach(x => x.style.display = 'none');\n    $('vistas').style.display = 'none';\n    vista('cal'); return;\n  }\n  $('subt').textContent = `${u.nombre || u.username}${u.departamento ? ' · ' + u.departamento : ''}${admin() ? ' · Mejora Continua (administrador)' : ''}`;\n  $('botonesAdmin').style.display = admin() ? 'inline-flex' : 'none';\n  $('btnRaiz').style.display = admin() ? 'inline-block' : 'none';\n  $('vistas').style.display = S.meta.calendario_sgc ? 'inline-flex' : 'none';\n  await cargarArbol();\n  if (S.meta.calendario_sgc && new URLSearchParams(location.search).get('vista') === 'calendario') vista('cal');\n  const desde = new URLSearchParams(location.search).get('carpeta');",
   "  if (S.meta.solo_calendario) {\n    $('subt').textContent = u.nombre || u.username || '';\n    document.querySelectorAll('.solo-docs, #botonesAdmin').forEach(x => x.style.display = 'none');\n    $('vistas').style.display = 'flex';\n    $('vDocs').disabled = true; $('vDocs').title = 'Todavía no tienes carpetas asignadas';\n    vista('cal'); return;\n  }\n  $('subt').textContent = `${u.nombre || u.username}${u.departamento ? ' · ' + u.departamento : ''}${admin() ? (S.meta.admin_fijo ? ' · Administrador (Sistemas)' : ' · Mejora Continua (administrador)') : ''}`;\n  $('botonesAdmin').style.display = admin() ? 'inline-flex' : 'none';\n  $('btnRaiz').style.display = admin() ? 'inline-block' : 'none';\n  $('vistas').style.display = S.meta.calendario_sgc ? 'flex' : 'none';\n  await cargarArbol();\n  if (S.meta.calendario_sgc && new URLSearchParams(location.search).get('vista') === 'calendario') vista('cal');\n  const desde = new URLSearchParams(location.search).get('carpeta');"
  ],
  [
   "  S.cat = null; const cat = await catalogos();\n  modal(`<h2>👥 Administradores de Documentos SGC</h2>\n    <p class=\"muted\">Son Mejora Continua: crean carpetas, dan permisos, ven el historial de versiones, la bitácora y la papelera. Mientras no haya ninguno, los administradores de la empresa entran como administradores; quien agregue al primero se queda también como administrador.</p>\n    <ul>${cat.admins.map(a => `<li>${esc(a.nombre_completo)} <button class=\"mini peligro\" onclick=\"ponerAdmin(${a.id}, false)\">Quitar</button></li>`).join('') || '<li class=\"muted\">Todavía nadie.</li>'}</ul>\n    <div class=\"fila\"><select id=\"adUsuario\"><option value=\"\">Agregar persona…</option>${cat.usuarios.filter(u => !cat.admins.some(a => a.id === u.id)).map(u => `<option value=\"${u.id}\">${esc(u.nombre_completo)}${u.departamento ? ' · ' + esc(u.departamento) : ''}</option>`).join('')}</select>\n    <button class=\"pri\" onclick=\"$('adUsuario').value && ponerAdmin(+$('adUsuario').value, true)\">Agregar</button></div>",
   "  S.cat = null; const cat = await catalogos();\n  modal(`<h2>👥 Administradores de Documentos SGC</h2>\n    <p class=\"muted\">Son Mejora Continua: crean carpetas, dan permisos, ven el historial de versiones, la bitácora y la papelera. Mientras no haya ninguno, los administradores de la empresa entran como administradores; quien agregue al primero se queda también como administrador.</p>\n    ${(cat.fijos || []).length ? `<p class=\"muted\">Siempre administrador (Sistemas, no se puede quitar): <b>${cat.fijos.map(f => esc(f.nombre_completo)).join(', ')}</b></p>` : ''}\n    <ul>${cat.admins.map(a => `<li>${esc(a.nombre_completo)} <button class=\"mini peligro\" onclick=\"ponerAdmin(${a.id}, false)\">Quitar</button></li>`).join('') || '<li class=\"muted\">Todavía nadie.</li>'}</ul>\n    <div class=\"fila\"><select id=\"adUsuario\"><option value=\"\">Agregar persona…</option>${cat.usuarios.filter(u => !cat.admins.some(a => a.id === u.id)).map(u => `<option value=\"${u.id}\">${esc(u.nombre_completo)}${u.departamento ? ' · ' + esc(u.departamento) : ''}</option>`).join('')}</select>\n    <button class=\"pri\" onclick=\"$('adUsuario').value && ponerAdmin(+$('adUsuario').value, true)\">Agregar</button></div>"
  ]
 ],
 "frontend/index.html": [
  [
   "          <button class=\"menu-boton\" id=\"btnSoporte\" onclick=\"abrirSoporte()\" style=\"display:none;\"><span class=\"menu-icono\">🛠️</span>Soporte técnico</button>\n          <button class=\"menu-boton\" id=\"btnPedidosDist\" onclick=\"location.href='/pedidos-distribuidor'\" style=\"display:none;\"><span class=\"menu-icono\">🧾</span>Pedidos de distribuidor</button>\n          <button class=\"menu-boton\" id=\"btnDocsSgc\" onclick=\"location.href='/documentos-sgc'\" style=\"display:none;\" title=\"Documentos del sistema de gestión (ISO) por departamento, también como unidad de red en Windows\"><span class=\"menu-icono\">🗂️</span>Documentos SGC</button>\n          <button class=\"menu-boton\" id=\"btnMaquila\" onclick=\"abrirMaquila('menu')\" style=\"display:none;\" title=\"Checadas de entrada y salida del personal de la maquila\"><span class=\"menu-icono\">🧪</span>Personal de la maquila</button>\n          <button class=\"menu-boton\" id=\"btnMiPedido\" onclick=\"descargarMiPedido(this)\" style=\"display:none;\" title=\"Excel con el pedido de tu sucursal: ventas del último mes, surtir 1 semana, CEDIS y traspasos entre sucursales\"><span class=\"menu-icono\">📦</span>Mi pedido (Excel)</button>\n          <button class=\"menu-boton\" id=\"btnFirmasDireccion\" onclick=\"abrirFirmasDireccion()\" style=\"display:none;\"><span class=\"menu-icono\">✍️</span>Firmas de Dirección <span id=\"badgeFirmasDireccion\" style=\"margin-left:6px; background:#D8192F; color:#fff; border-radius:10px; padding:0 7px; font-size:12px; display:none;\"></span></button>",
   "          <button class=\"menu-boton\" id=\"btnSoporte\" onclick=\"abrirSoporte()\" style=\"display:none;\"><span class=\"menu-icono\">🛠️</span>Soporte técnico</button>\n          <button class=\"menu-boton\" id=\"btnPedidosDist\" onclick=\"location.href='/pedidos-distribuidor'\" style=\"display:none;\"><span class=\"menu-icono\">🧾</span>Pedidos de distribuidor</button>\n          <button class=\"menu-boton\" id=\"btnDocsSgc\" onclick=\"location.href='/documentos-sgc'\" style=\"display:none;\" title=\"Documentos del sistema de gestión (ISO) por departamento, también como unidad de red en Windows\"><span class=\"menu-icono\">🗂️</span>Documentos SGC</button>\n          <button class=\"menu-boton\" id=\"btnCalSgc\" onclick=\"location.href='/documentos-sgc?vista=calendario'\" style=\"display:none;\" title=\"Calendario de difusión y capacitación del SGC\"><span class=\"menu-icono\">📅</span>Calendario SGC</button>\n          <button class=\"menu-boton\" id=\"btnMaquila\" onclick=\"abrirMaquila('menu')\" style=\"display:none;\" title=\"Checadas de entrada y salida del personal de la maquila\"><span class=\"menu-icono\">🧪</span>Personal de la maquila</button>\n          <button class=\"menu-boton\" id=\"btnMiPedido\" onclick=\"descargarMiPedido(this)\" style=\"display:none;\" title=\"Excel con el pedido de tu sucursal: ventas del último mes, surtir 1 semana, CEDIS y traspasos entre sucursales\"><span class=\"menu-icono\">📦</span>Mi pedido (Excel)</button>\n          <button class=\"menu-boton\" id=\"btnFirmasDireccion\" onclick=\"abrirFirmasDireccion()\" style=\"display:none;\"><span class=\"menu-icono\">✍️</span>Firmas de Dirección <span id=\"badgeFirmasDireccion\" style=\"margin-left:6px; background:#D8192F; color:#fff; border-radius:10px; padding:0 7px; font-size:12px; display:none;\"></span></button>"
  ],
  [
   "/* Calendario del SGC (ahora dentro de Documentos SGC → 📅 Calendario SGC) */\nbody.cal-sgc-embebido #proyectosScreen > header, body.cal-sgc-embebido #asistenteBoton, body.cal-sgc-embebido #asistentePanel,\nbody.cal-sgc-embebido #misVacacionesBoton, body.cal-sgc-embebido #menuScreen, body.cal-sgc-embebido #navLateral,\nbody.cal-sgc-embebido #campanitaWrap, body.cal-sgc-embebido .nav-hamburguesa { display:none !important; }\nbody.cal-sgc-embebido, body.cal-sgc-embebido.con-lateral { padding-left:0 !important; }\nbody.cal-sgc-embebido #proyectosScreen main { padding-top:12px; }\n.proy-tabs { display:flex; gap:8px; margin-bottom:12px; }",
   "/* Calendario del SGC (ahora dentro de Documentos SGC → 📅 Calendario SGC) */\nbody.cal-sgc-embebido #proyectosScreen > header, body.cal-sgc-embebido #asistenteBoton, body.cal-sgc-embebido #asistentePanel,\nbody.cal-sgc-embebido #misVacacionesBoton, body.cal-sgc-embebido #menuScreen, body.cal-sgc-embebido #navLateral,\nbody.cal-sgc-embebido #campanitaWrap, body.cal-sgc-embebido .nav-hamburguesa, body.cal-sgc-embebido #avisoMicrosipPruebas { display:none !important; }\nbody.cal-sgc-embebido, body.cal-sgc-embebido.con-lateral { padding-left:0 !important; }\nbody.cal-sgc-embebido #proyectosScreen main { padding-top:12px; }\n.proy-tabs { display:flex; gap:8px; margin-bottom:12px; }"
  ],
  [
   "  document.getElementById('btnSoporte').style.display = (META.mis_permisos.acceso_soporte && !_soporteEnLogistica()) ? 'flex' : 'none';\n  document.getElementById('btnPedidosDist').style.display = META.mis_permisos.rol_pedidos_dist ? 'flex' : 'none';\n  document.getElementById('btnDocsSgc').style.display = META.mis_permisos.acceso_docs_sgc ? 'flex' : 'none';\n  // Personal de la maquila: la encargada del laboratorio (permiso «Asistencia maquila»). RH lo ve dentro de Asistencia.\n  document.getElementById('btnMaquila').style.display = META.mis_permisos.acceso_asistencia_maquila ? 'flex' : 'none';\n  // Dirección: firma los pendientes de Soporte (el número rojo es cuántos tiene).",
   "  document.getElementById('btnSoporte').style.display = (META.mis_permisos.acceso_soporte && !_soporteEnLogistica()) ? 'flex' : 'none';\n  document.getElementById('btnPedidosDist').style.display = META.mis_permisos.rol_pedidos_dist ? 'flex' : 'none';\n  document.getElementById('btnDocsSgc').style.display = META.mis_permisos.acceso_docs_sgc ? 'flex' : 'none';\n  document.getElementById('btnCalSgc').style.display = (META.mis_permisos.modulo_docs_sgc && META.mis_permisos.acceso_proyectos !== false) ? 'flex' : 'none';\n  // Personal de la maquila: la encargada del laboratorio (permiso «Asistencia maquila»). RH lo ve dentro de Asistencia.\n  document.getElementById('btnMaquila').style.display = META.mis_permisos.acceso_asistencia_maquila ? 'flex' : 'none';\n  // Dirección: firma los pendientes de Soporte (el número rojo es cuántos tiene)."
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
