# -*- coding: utf-8 -*-
"""Documentos SGC: el Calendario SGC sale de Proyectos y vive en Documentos SGC (pestaña 📅); quien agrega al primer administrador del módulo se queda también como administrador. Requiere fix_documentos_sgc.py."""
import os, sys

NOMBRE = 'fix_documentos_sgc_calendario.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/docs_sgc.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "            \"acceso_soporte\": usuario.get(\"acceso_soporte\", False),\n            \"rol_pedidos_dist\": _rol_pedidos_dist(usuario),\n            \"acceso_docs_sgc\": _acceso_docs_sgc(usuario),\n            \"admin_soporte\": bool(usuario.get(\"admin_soporte\", False) or usuario[\"rol\"] == \"admin\"),\n            \"acceso_sistemas\": bool(usuario.get(\"acceso_sistemas\", False)),\n            \"acceso_asistencia_maquila\": bool(usuario.get(\"acceso_asistencia_maquila\", False)),",
   "            \"acceso_soporte\": usuario.get(\"acceso_soporte\", False),\n            \"rol_pedidos_dist\": _rol_pedidos_dist(usuario),\n            \"acceso_docs_sgc\": _acceso_docs_sgc(usuario),\n            \"modulo_docs_sgc\": docs_sgc.modulo_activo(usuario.get(\"empresa_id\")),\n            \"admin_soporte\": bool(usuario.get(\"admin_soporte\", False) or usuario[\"rol\"] == \"admin\"),\n            \"acceso_sistemas\": bool(usuario.get(\"acceso_sistemas\", False)),\n            \"acceso_asistencia_maquila\": bool(usuario.get(\"acceso_asistencia_maquila\", False)),"
  ],
  [
   "app.include_router(manuales_rutas.router)\napp.include_router(pedidos_dist.router)\napp.include_router(docs_sgc.router)\napp.mount(\"/static\", StaticFiles(directory=FRONTEND_DIR), name=\"static\")\n\n",
   "app.include_router(manuales_rutas.router)\napp.include_router(pedidos_dist.router)\napp.include_router(docs_sgc.router)\n\n\ndef _docs_ver_calendario(u):\n    try:\n        requiere_ver_proyectos(u)\n        return True\n    except HTTPException:\n        return False\n\n\ndocs_sgc.ver_calendario = _docs_ver_calendario\napp.mount(\"/static\", StaticFiles(directory=FRONTEND_DIR), name=\"static\")\n\n"
  ]
 ],
 "frontend/index.html": [
  [
   "    </div>\n  </header>\n<style>\n/* Calendario del SGC (Proyectos → 📅 Calendario SGC) */\n.proy-tabs { display:flex; gap:8px; margin-bottom:12px; }\n.sgc { font-size:14px; }\n.sgc h3 { font-size:15px; margin:0 0 8px; border-bottom:1px solid rgba(155,157,159,0.3); padding-bottom:5px; }",
   "    </div>\n  </header>\n<style>\n/* Calendario del SGC (ahora dentro de Documentos SGC → 📅 Calendario SGC) */\nbody.cal-sgc-embebido #proyectosScreen > header, body.cal-sgc-embebido #asistenteBoton, body.cal-sgc-embebido #asistentePanel,\nbody.cal-sgc-embebido #misVacacionesBoton, body.cal-sgc-embebido #menuScreen, body.cal-sgc-embebido #navLateral,\nbody.cal-sgc-embebido #campanitaWrap, body.cal-sgc-embebido .nav-hamburguesa { display:none !important; }\nbody.cal-sgc-embebido, body.cal-sgc-embebido.con-lateral { padding-left:0 !important; }\nbody.cal-sgc-embebido #proyectosScreen main { padding-top:12px; }\n.proy-tabs { display:flex; gap:8px; margin-bottom:12px; }\n.sgc { font-size:14px; }\n.sgc h3 { font-size:15px; margin:0 0 8px; border-bottom:1px solid rgba(155,157,159,0.3); padding-bottom:5px; }"
  ],
  [
   "  .sgc-mrow.o, .sgc-mrow.a, .sgc-mcap { grid-template-columns:28px minmax(0,1fr) 40px; } .sgc-mcap { display:none; } }\n</style>\n  <main>\n    <div class=\"proy-tabs\">\n      <button id=\"proyTabProyectos\" onclick=\"cambiarVistaProyectos('proyectos')\">📋 Proyectos</button>\n      <button id=\"proyTabSgc\" class=\"secondary\" onclick=\"cambiarVistaProyectos('sgc')\">📅 Calendario SGC</button>\n    </div>",
   "  .sgc-mrow.o, .sgc-mrow.a, .sgc-mcap { grid-template-columns:28px minmax(0,1fr) 40px; } .sgc-mcap { display:none; } }\n</style>\n  <main>\n    <div class=\"proy-tabs\" style=\"display:none;\"><!-- El Calendario SGC se mudó a Documentos SGC (dic 2026) -->\n      <button id=\"proyTabProyectos\" onclick=\"cambiarVistaProyectos('proyectos')\">📋 Proyectos</button>\n      <button id=\"proyTabSgc\" class=\"secondary\" onclick=\"cambiarVistaProyectos('sgc')\">📅 Calendario SGC</button>\n    </div>"
  ],
  [
   "  // Al volver a entrar se recargan catálogo y personal (pudo cambiar de empresa o de usuario).\n  SGC.cat = null; SGC.personal = { personas: [], areas: [] };\n  if (document.getElementById('proyVistaSgc')) document.getElementById('proyVistaSgc').innerHTML = '';\n  if (PROY_VISTA === 'sgc') sgcAbrir(true);\n}\n\nasync function cargarBoardProyectos() {",
   "  // Al volver a entrar se recargan catálogo y personal (pudo cambiar de empresa o de usuario).\n  SGC.cat = null; SGC.personal = { personas: [], areas: [] };\n  if (document.getElementById('proyVistaSgc')) document.getElementById('proyVistaSgc').innerHTML = '';\n  // Con Documentos SGC prendido, el calendario vive allá; si no, sigue como pestaña de Proyectos.\n  const _calEnDocs = !!(META.mis_permisos && META.mis_permisos.modulo_docs_sgc);\n  const _tabs = document.querySelector('#proyectosScreen .proy-tabs');\n  if (_tabs) _tabs.style.display = (_calEnDocs || CAL_SGC_SOLO) ? 'none' : '';\n  if (CAL_SGC_SOLO) { cambiarVistaProyectos('sgc'); } else if (_calEnDocs && PROY_VISTA === 'sgc') { cambiarVistaProyectos('proyectos'); }\n  else if (PROY_VISTA === 'sgc') sgcAbrir(true);\n}\n\n// ---------- Calendario SGC suelto (vive dentro de Documentos SGC: /?vista=calendario-sgc&embed=1) ----------\nlet CAL_SGC_SOLO = false;\nasync function abrirCalendarioSgcSolo(embebido) {\n  CAL_SGC_SOLO = true;\n  PROY_VISTA = 'sgc';\n  if (embebido) document.body.classList.add('cal-sgc-embebido');\n  await abrirProyectos();\n  const pantalla = document.getElementById('proyectosScreen');\n  const h1 = pantalla.querySelector('header h1'), sub = pantalla.querySelector('header .subtitle');\n  if (h1) h1.textContent = 'Calendario SGC';\n  if (sub) sub.textContent = 'difusiones, capacitaciones y reuniones del SGC';\n}\n\nasync function cargarBoardProyectos() {"
  ],
  [
   "    try {\n      SESION = JSON.parse(guardada);\n      await iniciarApp();\n    } catch (e) {\n      cerrarSesion();\n    }",
   "    try {\n      SESION = JSON.parse(guardada);\n      await iniciarApp();\n      const _vista = new URLSearchParams(location.search);\n      if (_vista.get('vista') === 'calendario-sgc') await abrirCalendarioSgcSolo(_vista.get('embed') === '1');\n    } catch (e) {\n      cerrarSesion();\n    }"
  ]
 ],
 "backend/docs_sgc.py": [
  [
   "        return self.admin or bool(self.propio)\n\n\ndef es_admin(u):\n    eid = u[\"empresa_id\"]\n    if ddb.es_admin_modulo(eid, u[\"id\"]):",
   "        return self.admin or bool(self.propio)\n\n\nver_calendario = None   # app.py pone aquí quién puede ver el Calendario SGC (acceso a Proyectos)\n\n\ndef es_admin(u):\n    eid = u[\"empresa_id\"]\n    if ddb.es_admin_modulo(eid, u[\"id\"]):"
  ],
  [
   "\n\ndef tiene_acceso(token_user):\n    try:\n        return bool(contexto_de(token_user))\n    except Exception:\n        return False\n",
   "\n\ndef tiene_acceso(token_user):\n    \"\"\"Ve el botón Documentos SGC: tiene carpetas, o al menos puede ver el Calendario SGC (que vive ahí).\"\"\"\n    try:\n        if contexto_de(token_user):\n            return True\n        eid = token_user.get(\"empresa_id\")\n        return bool(eid and token_user.get(\"rol\") not in (\"superadmin\", \"master\") and ddb.modulo_activo(eid)\n                    and _puede_calendario(token_user))\n    except Exception:\n        return False\n\n\ndef modulo_activo(empresa_id):\n    try:\n        return bool(empresa_id and ddb.modulo_activo(empresa_id))\n    except Exception:\n        return False\n"
  ],
  [
   "\n\n@router.get(\"/api/docs/meta\")\ndef api_meta(request: Request, ctx: Contexto = Depends(_ctx)):\n    clave = ddb.clave_de(ctx.u[\"id\"])\n    r2_ok = bool(_r2())\n    out = {\"admin\": ctx.admin, \"usuario\": {\"id\": ctx.u[\"id\"], \"nombre\": ctx.u.get(\"nombre_completo\"), \"username\": ctx.u.get(\"username\"),\n                                            \"departamento\": ctx.u.get(\"departamento\")},\n           \"dav_url\": _base(request) + DAV, \"clave\": ddb.limpia(clave and {\"creada_en\": clave[\"creada_en\"], \"ultimo_uso\": clave[\"ultimo_uso\"]}),\n           \"almacen\": \"r2\" if r2_ok else \"base\", \"max_mb\": 100 if r2_ok else 25,\n           \"bootstrap\": ctx.admin and not ddb.hay_admin_modulo(ctx.eid)}\n    if ctx.admin:\n        out[\"uso\"] = ddb.uso(ctx.eid)\n    return out\n\n\n@router.get(\"/api/docs/arbol\")",
   "\n\n@router.get(\"/api/docs/meta\")\ndef api_meta(request: Request, usuario: dict = Depends(auth.get_current_user)):\n    ctx = contexto_de(usuario)\n    if not ctx:\n        if tiene_acceso(usuario):      # sin carpetas, pero sí el Calendario SGC\n            u = _datos_usuario(usuario)\n            return {\"solo_calendario\": True, \"calendario_sgc\": True, \"admin\": False,\n                    \"usuario\": {\"id\": u[\"id\"], \"nombre\": u.get(\"nombre_completo\"), \"username\": u.get(\"username\"),\n                                \"departamento\": u.get(\"departamento\")}}\n        raise HTTPException(status_code=403, detail=\"No tienes acceso a Documentos SGC.\")\n    clave = ddb.clave_de(ctx.u[\"id\"])\n    r2_ok = bool(_r2())\n    out = {\"admin\": ctx.admin, \"usuario\": {\"id\": ctx.u[\"id\"], \"nombre\": ctx.u.get(\"nombre_completo\"), \"username\": ctx.u.get(\"username\"),\n                                            \"departamento\": ctx.u.get(\"departamento\")},\n           \"dav_url\": _base(request) + DAV, \"clave\": ddb.limpia(clave and {\"creada_en\": clave[\"creada_en\"], \"ultimo_uso\": clave[\"ultimo_uso\"]}),\n           \"almacen\": \"r2\" if r2_ok else \"base\", \"max_mb\": 100 if r2_ok else 25,\n           \"bootstrap\": ctx.admin and not ddb.hay_admin_modulo(ctx.eid),\n           \"calendario_sgc\": _puede_calendario(ctx.u)}\n    if ctx.admin:\n        out[\"uso\"] = ddb.uso(ctx.eid)\n    return out\n\n\ndef _puede_calendario(u):\n    try:\n        return bool(ver_calendario(u)) if ver_calendario else False\n    except Exception:\n        return False\n\n\n@router.get(\"/api/docs/arbol\")"
  ],
  [
   "    if payload.usuario_id not in usuarios:\n        raise HTTPException(status_code=400, detail=\"Ese usuario no es de la empresa.\")\n    actuales = ddb.listar_admins(ctx.eid)\n    if not payload.admin and len(actuales) == 1 and actuales[0][\"id\"] == payload.usuario_id:\n        raise HTTPException(status_code=400, detail=\"Tiene que quedar al menos un administrador.\")\n    ddb.poner_admin(ctx.eid, payload.usuario_id, payload.admin)",
   "    if payload.usuario_id not in usuarios:\n        raise HTTPException(status_code=400, detail=\"Ese usuario no es de la empresa.\")\n    actuales = ddb.listar_admins(ctx.eid)\n    if payload.admin and not actuales and payload.usuario_id != ctx.u[\"id\"]:\n        # El primer administrador lo pone un administrador de la empresa (que entraba \"de paso\"):\n        # se queda también como administrador del módulo, para no perder el control.\n        ddb.poner_admin(ctx.eid, ctx.u[\"id\"], True)\n    if not payload.admin and len(actuales) == 1 and actuales[0][\"id\"] == payload.usuario_id:\n        raise HTTPException(status_code=400, detail=\"Tiene que quedar al menos un administrador.\")\n    ddb.poner_admin(ctx.eid, payload.usuario_id, payload.admin)"
  ]
 ],
 "frontend/docs_sgc.html": [
  [
   "  ol li { margin: 6px 0; }\n  .vacio { color: var(--gris); padding: 18px 4px; }\n  .fila { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }\n  @media (max-width: 820px) { .cuerpo { grid-template-columns: 1fr; } .arbol { position: static; max-height: none; } .buscar { width: 100%; } }\n</style>\n</head>\n<body>\n<header>\n  <div><h1>🗂️ Documentos SGC</h1><div class=\"sub\" id=\"subt\">Cargando…</div></div>\n  <div class=\"esp\"></div>\n  <input class=\"buscar\" id=\"q\" placeholder=\"Buscar documento…\" oninput=\"buscar()\" />\n  <button onclick=\"verWindows()\" title=\"Abrir estas carpetas desde el Explorador de Windows\">🪟 Conectar desde Windows</button>\n  <span id=\"botonesAdmin\" style=\"display:none\" class=\"fila\">\n    <button onclick=\"verBitacora()\">📋 Bitácora</button>\n    <button onclick=\"verPapelera()\">🗑️ Papelera</button>\n    <button onclick=\"verAdmins()\">👥 Administradores</button>\n  </span>\n  <button onclick=\"location.href='/'\">← Regresar</button>\n</header>\n<div class=\"cuerpo\">\n  <div class=\"panel arbol\"><div class=\"fila\" style=\"justify-content:space-between;margin-bottom:6px\"><b>Carpetas</b>\n    <button class=\"mini pri\" id=\"btnRaiz\" style=\"display:none\" onclick=\"nuevaCarpeta(null)\">+ Carpeta</button></div>\n    <div id=\"arbol\"></div></div>",
   "  ol li { margin: 6px 0; }\n  .vacio { color: var(--gris); padding: 18px 4px; }\n  .fila { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }\n  .vistas { display: inline-flex; border: 1px solid var(--linea); border-radius: 10px; overflow: hidden; }\n  .vistas button { border: 0; border-radius: 0; }\n  .vistas button.on { background: var(--acento); color: #fff; }\n  #vistaCal { display: none; height: calc(100vh - 70px); }\n  #vistaCal iframe { width: 100%; height: 100%; border: 0; display: block; background: #1a1b1d; }\n  @media (max-width: 820px) { .cuerpo { grid-template-columns: 1fr; } .arbol { position: static; max-height: none; } .buscar { width: 100%; } }\n</style>\n</head>\n<body>\n<header>\n  <div><h1>🗂️ Documentos SGC</h1><div class=\"sub\" id=\"subt\">Cargando…</div></div>\n  <span class=\"vistas\" id=\"vistas\" style=\"display:none\"><button class=\"on\" id=\"vDocs\" onclick=\"vista('docs')\">🗂️ Documentos</button><button id=\"vCal\" onclick=\"vista('cal')\">📅 Calendario SGC</button></span>\n  <div class=\"esp\"></div>\n  <input class=\"buscar solo-docs\" id=\"q\" placeholder=\"Buscar documento…\" oninput=\"buscar()\" />\n  <button class=\"solo-docs\" onclick=\"verWindows()\" title=\"Abrir estas carpetas desde el Explorador de Windows\">🪟 Conectar desde Windows</button>\n  <span id=\"botonesAdmin\" style=\"display:none\" class=\"fila solo-docs-admin\">\n    <button onclick=\"verBitacora()\">📋 Bitácora</button>\n    <button onclick=\"verPapelera()\">🗑️ Papelera</button>\n    <button onclick=\"verAdmins()\">👥 Administradores</button>\n  </span>\n  <button onclick=\"location.href='/'\">← Regresar</button>\n</header>\n<div id=\"vistaCal\"></div>\n<div class=\"cuerpo\" id=\"vistaDocs\">\n  <div class=\"panel arbol\"><div class=\"fila\" style=\"justify-content:space-between;margin-bottom:6px\"><b>Carpetas</b>\n    <button class=\"mini pri\" id=\"btnRaiz\" style=\"display:none\" onclick=\"nuevaCarpeta(null)\">+ Carpeta</button></div>\n    <div id=\"arbol\"></div></div>"
  ],
  [
   "const admin = () => S.meta && S.meta.admin;\nconst etiquetaNivel = n => n >= 2 ? '<span class=\"nivel e\">Escritura</span>' : n === 1 ? '<span class=\"nivel l\">Solo lectura</span>' : '<span class=\"nivel p\">De paso</span>';\n\nasync function iniciar() {\n  try { S.meta = await api('/api/docs/meta'); }\n  catch (e) { $('contenido').innerHTML = `<div class=\"err\">${esc(e.message)}</div>`; $('subt').textContent = ''; return; }\n  const u = S.meta.usuario;\n  $('subt').textContent = `${u.nombre || u.username}${u.departamento ? ' · ' + u.departamento : ''}${admin() ? ' · Mejora Continua (administrador)' : ''}`;\n  $('botonesAdmin').style.display = admin() ? 'inline-flex' : 'none';\n  $('btnRaiz').style.display = admin() ? 'inline-block' : 'none';\n  await cargarArbol();\n  const desde = new URLSearchParams(location.search).get('carpeta');\n  if (desde) abrirCarpeta(+desde);\n  else if (S.arbol.length) abrirCarpeta(S.arbol[0].id);",
   "const admin = () => S.meta && S.meta.admin;\nconst etiquetaNivel = n => n >= 2 ? '<span class=\"nivel e\">Escritura</span>' : n === 1 ? '<span class=\"nivel l\">Solo lectura</span>' : '<span class=\"nivel p\">De paso</span>';\n\nfunction vista(v) {\n  const cal = v === 'cal';\n  $('vCal').className = cal ? 'on' : ''; $('vDocs').className = cal ? '' : 'on';\n  $('vistaDocs').style.display = cal ? 'none' : ''; $('vistaCal').style.display = cal ? 'block' : 'none';\n  document.querySelectorAll('.solo-docs').forEach(x => x.style.display = cal ? 'none' : '');\n  if (S.meta && !S.meta.solo_calendario) $('botonesAdmin').style.display = (!cal && admin()) ? 'inline-flex' : 'none';\n  if (cal && !$('vistaCal').firstChild) $('vistaCal').innerHTML = '<iframe src=\"/?vista=calendario-sgc&embed=1\" title=\"Calendario SGC\"></iframe>';\n  const u = new URL(location.href); cal ? u.searchParams.set('vista', 'calendario') : u.searchParams.delete('vista'); history.replaceState(null, '', u);\n}\n\nasync function iniciar() {\n  try { S.meta = await api('/api/docs/meta'); }\n  catch (e) { $('contenido').innerHTML = `<div class=\"err\">${esc(e.message)}</div>`; $('subt').textContent = ''; return; }\n  const u = S.meta.usuario;\n  if (S.meta.solo_calendario) {\n    $('subt').textContent = u.nombre || u.username || '';\n    document.querySelectorAll('.solo-docs, #botonesAdmin').forEach(x => x.style.display = 'none');\n    $('vistas').style.display = 'none';\n    vista('cal'); return;\n  }\n  $('subt').textContent = `${u.nombre || u.username}${u.departamento ? ' · ' + u.departamento : ''}${admin() ? ' · Mejora Continua (administrador)' : ''}`;\n  $('botonesAdmin').style.display = admin() ? 'inline-flex' : 'none';\n  $('btnRaiz').style.display = admin() ? 'inline-block' : 'none';\n  $('vistas').style.display = S.meta.calendario_sgc ? 'inline-flex' : 'none';\n  await cargarArbol();\n  if (S.meta.calendario_sgc && new URLSearchParams(location.search).get('vista') === 'calendario') vista('cal');\n  const desde = new URLSearchParams(location.search).get('carpeta');\n  if (desde) abrirCarpeta(+desde);\n  else if (S.arbol.length) abrirCarpeta(S.arbol[0].id);"
  ],
  [
   "async function abrirCarpeta(id) {\n  try { S.carpeta = await api('/api/docs/carpetas/' + id); } catch (e) { return toast(e.message); }\n  S.carpeta.camino.forEach(c => S.abiertos.add(c.id));\n  history.replaceState(null, '', '?carpeta=' + id);\n  pintarArbol(); pintarCarpeta();\n}\n",
   "async function abrirCarpeta(id) {\n  try { S.carpeta = await api('/api/docs/carpetas/' + id); } catch (e) { return toast(e.message); }\n  S.carpeta.camino.forEach(c => S.abiertos.add(c.id));\n  const u = new URL(location.href); u.searchParams.set('carpeta', id); history.replaceState(null, '', u);\n  pintarArbol(); pintarCarpeta();\n}\n"
  ],
  [
   "async function verAdmins() {\n  S.cat = null; const cat = await catalogos();\n  modal(`<h2>👥 Administradores de Documentos SGC</h2>\n    <p class=\"muted\">Son Mejora Continua: crean carpetas, dan permisos, ven el historial de versiones, la bitácora y la papelera. Mientras no haya ninguno, los administradores de la empresa entran como administradores.</p>\n    <ul>${cat.admins.map(a => `<li>${esc(a.nombre_completo)} <button class=\"mini peligro\" onclick=\"ponerAdmin(${a.id}, false)\">Quitar</button></li>`).join('') || '<li class=\"muted\">Todavía nadie.</li>'}</ul>\n    <div class=\"fila\"><select id=\"adUsuario\"><option value=\"\">Agregar persona…</option>${cat.usuarios.filter(u => !cat.admins.some(a => a.id === u.id)).map(u => `<option value=\"${u.id}\">${esc(u.nombre_completo)}${u.departamento ? ' · ' + esc(u.departamento) : ''}</option>`).join('')}</select>\n    <button class=\"pri\" onclick=\"$('adUsuario').value && ponerAdmin(+$('adUsuario').value, true)\">Agregar</button></div>",
   "async function verAdmins() {\n  S.cat = null; const cat = await catalogos();\n  modal(`<h2>👥 Administradores de Documentos SGC</h2>\n    <p class=\"muted\">Son Mejora Continua: crean carpetas, dan permisos, ven el historial de versiones, la bitácora y la papelera. Mientras no haya ninguno, los administradores de la empresa entran como administradores; quien agregue al primero se queda también como administrador.</p>\n    <ul>${cat.admins.map(a => `<li>${esc(a.nombre_completo)} <button class=\"mini peligro\" onclick=\"ponerAdmin(${a.id}, false)\">Quitar</button></li>`).join('') || '<li class=\"muted\">Todavía nadie.</li>'}</ul>\n    <div class=\"fila\"><select id=\"adUsuario\"><option value=\"\">Agregar persona…</option>${cat.usuarios.filter(u => !cat.admins.some(a => a.id === u.id)).map(u => `<option value=\"${u.id}\">${esc(u.nombre_completo)}${u.departamento ? ' · ' + esc(u.departamento) : ''}</option>`).join('')}</select>\n    <button class=\"pri\" onclick=\"$('adUsuario').value && ponerAdmin(+$('adUsuario').value, true)\">Agregar</button></div>"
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
