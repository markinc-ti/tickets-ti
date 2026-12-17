# -*- coding: utf-8 -*-
"""Pedidos de distribuidor: solo entran los de la lista de Accesos, aunque sean administradores de la empresa (17 dic 2026).

- Mientras no haya ningun Admin en la lista, los administradores de la empresa entran como Admin (para configurarlo).
- En cuanto agregas un Admin, solo entran los de la lista.
- No deja quitar ni cambiar al ultimo Admin de la lista.
Requiere fix_pedidos_accesos_lista.py. Correr en la carpeta tickets-ti:  py -3 fix_pedidos_solo_lista.py
"""
import os, sys

NOMBRE = 'fix_pedidos_solo_lista.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/pedidos_dist.py'

ARCHIVOS = {
 "backend/pedidos_dist.py": [
  [
   "    eid = usuario.get(\"empresa_id\")\n    if not eid or usuario.get(\"rol\") in (\"superadmin\", \"master\") or not pdb.modulo_activo(eid):\n        return None\n    if usuario.get(\"rol\") == \"admin\":\n        return \"admin\"\n    return pdb.rol_usuario(eid, usuario[\"id\"])\n\n\ndef _con_rol(*roles):",
   "    eid = usuario.get(\"empresa_id\")\n    if not eid or usuario.get(\"rol\") in (\"superadmin\", \"master\") or not pdb.modulo_activo(eid):\n        return None\n    rol = pdb.rol_usuario(eid, usuario[\"id\"])\n    if rol:\n        return rol\n    # Solo entran los de la lista de Accesos, aunque sean administradores de la empresa. Excepción: mientras\n    # nadie sea Admin del módulo, los administradores de la empresa entran como Admin para configurarlo.\n    if usuario.get(\"rol\") == \"admin\" and not pdb.hay_admin_modulo(eid):\n        return \"admin\"\n    return None\n\n\ndef _con_rol(*roles):"
  ],
  [
   "def api_accesos(u: dict = Depends(admin)):\n    \"\"\"En la lista solo salen los que el admin agregó; los demás usuarios con cuenta se pueden agregar.\"\"\"\n    todos = pdb.listar_accesos(u[\"empresa_id\"])\n    return {\"usuarios\": [x for x in todos if x[\"rol\"]], \"disponibles\": [x for x in todos if not x[\"rol\"]]}\n\n\nclass AccesoIn(BaseModel):",
   "def api_accesos(u: dict = Depends(admin)):\n    \"\"\"En la lista solo salen los que el admin agregó; los demás usuarios con cuenta se pueden agregar.\"\"\"\n    todos = pdb.listar_accesos(u[\"empresa_id\"])\n    return {\"usuarios\": [x for x in todos if x[\"rol\"]], \"disponibles\": [x for x in todos if not x[\"rol\"]],\n            \"hay_admin\": any(x[\"rol\"] == \"admin\" for x in todos), \"yo\": u[\"id\"]}\n\n\nclass AccesoIn(BaseModel):"
  ],
  [
   "def api_poner_acceso(usuario_id: int, payload: AccesoIn, u: dict = Depends(admin)):\n    if payload.rol and payload.rol not in pdb.ROLES:\n        raise HTTPException(status_code=400, detail=\"Permiso no válido.\")\n    if not any(x[\"id\"] == usuario_id for x in pdb.listar_accesos(u[\"empresa_id\"])):\n        raise HTTPException(status_code=404, detail=\"Usuario no encontrado.\")\n    pdb.poner_acceso(u[\"empresa_id\"], usuario_id, payload.rol)\n    return {\"ok\": True}\n",
   "def api_poner_acceso(usuario_id: int, payload: AccesoIn, u: dict = Depends(admin)):\n    if payload.rol and payload.rol not in pdb.ROLES:\n        raise HTTPException(status_code=400, detail=\"Permiso no válido.\")\n    lista = pdb.listar_accesos(u[\"empresa_id\"])\n    if not any(x[\"id\"] == usuario_id for x in lista):\n        raise HTTPException(status_code=404, detail=\"Usuario no encontrado.\")\n    admins = [x[\"id\"] for x in lista if x[\"rol\"] == \"admin\"]\n    if payload.rol != \"admin\" and admins == [usuario_id]:\n        raise HTTPException(status_code=400, detail=\"Debe quedar al menos un Admin en la lista (si no, nadie podría administrar el módulo).\")\n    pdb.poner_acceso(u[\"empresa_id\"], usuario_id, payload.rol)\n    return {\"ok\": True}\n"
  ]
 ],
 "backend/pedidos_dist_db.py": [
  [
   "        _q(\"DELETE FROM pd_usuarios WHERE empresa_id = %s AND usuario_id = %s\", (empresa_id, usuario_id), commit=True)\n\n\ndef ids_con_rol(empresa_id, roles=ROLES):\n    \"\"\"Usuarios con ese permiso en el módulo; con 'admin' también los administradores de la empresa.\"\"\"\n    r = _q(\"\"\"SELECT usuario_id FROM pd_usuarios WHERE empresa_id = %s AND rol = ANY(%s)\n              UNION SELECT id FROM users WHERE empresa_id = %s AND rol = 'admin' AND activo AND %s\"\"\",\n           (empresa_id, list(roles), empresa_id, \"admin\" in roles), todos=True)\n    return sorted({x[\"usuario_id\"] for x in r})\n\n",
   "        _q(\"DELETE FROM pd_usuarios WHERE empresa_id = %s AND usuario_id = %s\", (empresa_id, usuario_id), commit=True)\n\n\ndef hay_admin_modulo(empresa_id):\n    return bool(_q(\"SELECT 1 FROM pd_usuarios WHERE empresa_id = %s AND rol = 'admin' LIMIT 1\", (empresa_id,), uno=True))\n\n\ndef ids_con_rol(empresa_id, roles=ROLES):\n    \"\"\"Usuarios de la lista de Accesos con ese permiso. Mientras nadie sea Admin del módulo, los\n    administradores de la empresa cuentan como Admin (para poder configurarlo la primera vez).\"\"\"\n    r = _q(\"\"\"SELECT usuario_id FROM pd_usuarios WHERE empresa_id = %s AND rol = ANY(%s)\n              UNION SELECT id FROM users WHERE empresa_id = %s AND rol = 'admin' AND activo AND %s\n                AND NOT EXISTS (SELECT 1 FROM pd_usuarios WHERE empresa_id = %s AND rol = 'admin')\"\"\",\n           (empresa_id, list(roles), empresa_id, \"admin\" in roles, empresa_id), todos=True)\n    return sorted({x[\"usuario_id\"] for x in r})\n\n"
  ]
 ],
 "frontend/pedidos_dist.html": [
  [
   "// ---------- accesos (solo admin) ----------\nasync function cargarAccesos() {\n  let r; try { r = await api('/api/pd/accesos'); } catch (e) { $('main').innerHTML = `<div class=\"tarjeta err\">${esc(e.message)}</div>`; return; }\n  const ROLES = [['ventas', 'Ventas'], ['produccion', 'Producción'], ['admin', 'Admin']];\n  const opRoles = sel => ROLES.map(([k, n]) => `<option value=\"${k}\" ${sel === k ? 'selected' : ''}>${n}</option>`).join('');\n  $('main').innerHTML = `<div class=\"tarjeta\"><h2>¿Quién entra a Pedidos de distribuidor?</h2>\n    <p class=\"muted\"><b>Ventas</b>: pedidos, cotizaciones, clientes, series/NIP y todos los estatus. <b>Producción</b>: ve los pedidos (sin precios) y mueve fabricación, embalaje y listo para embarcar.\n      <b>Admin</b>: todo, más catálogos y accesos.</p>\n    <div class=\"fila\" style=\"padding:10px; background:var(--fondo); border-radius:10px; margin-bottom:10px;\">\n      <b>+ Agregar usuario</b>\n      <select id=\"acc_nuevo\" style=\"flex:1; min-width:220px\">${r.disponibles.length ? '<option value=\"\">Elige un usuario de la app…</option>' + r.disponibles.map(u => `<option value=\"${u.id}\">${esc(u.nombre_completo || u.username)} (${esc(u.username)})</option>`).join('') : '<option value=\"\">Ya están todos agregados</option>'}</select>",
   "// ---------- accesos (solo admin) ----------\nasync function cargarAccesos() {\n  let r; try { r = await api('/api/pd/accesos'); } catch (e) { $('main').innerHTML = `<div class=\"tarjeta err\">${esc(e.message)}</div>`; return; }\n  M.yo = r.yo;\n  const ROLES = [['ventas', 'Ventas'], ['produccion', 'Producción'], ['admin', 'Admin']];\n  const opRoles = sel => ROLES.map(([k, n]) => `<option value=\"${k}\" ${sel === k ? 'selected' : ''}>${n}</option>`).join('');\n  $('main').innerHTML = `<div class=\"tarjeta\"><h2>¿Quién entra a Pedidos de distribuidor?</h2>\n    <p class=\"muted\"><b>Ventas</b>: pedidos, cotizaciones, clientes, series/NIP y todos los estatus. <b>Producción</b>: ve los pedidos (sin precios) y mueve fabricación, embalaje y listo para embarcar.\n      <b>Admin</b>: todo, más catálogos y accesos. <b>Solo entran los de esta lista</b>, aunque sean administradores de la empresa.</p>\n    ${r.hay_admin ? '' : `<p style=\"background:#fff4e0; color:#7a4a00; padding:10px; border-radius:10px; font-weight:600;\">⚠️ Todavía no hay ningún Admin en la lista: mientras tanto, los administradores de la empresa entran como Admin.\n      Agrégate como <b>Admin</b> (y a quien más quieras); desde ese momento solo entrarán los de la lista.</p>`}\n    <div class=\"fila\" style=\"padding:10px; background:var(--fondo); border-radius:10px; margin-bottom:10px;\">\n      <b>+ Agregar usuario</b>\n      <select id=\"acc_nuevo\" style=\"flex:1; min-width:220px\">${r.disponibles.length ? '<option value=\"\">Elige un usuario de la app…</option>' + r.disponibles.map(u => `<option value=\"${u.id}\">${esc(u.nombre_completo || u.username)} (${esc(u.username)})</option>`).join('') : '<option value=\"\">Ya están todos agregados</option>'}</select>"
  ],
  [
   "    </div>\n    <table><thead><tr><th>Usuario</th><th>Permiso</th><th></th></tr></thead><tbody>\n    ${r.usuarios.map(u => `<tr><td>${esc(u.nombre_completo || u.username)} <span class=\"muted\">${esc(u.username)}</span>\n        ${u.rol_app === 'admin' ? '<div class=\"muted\">Administrador de la empresa: tiene acceso de Admin aunque lo quites de la lista.</div>' : ''}</td>\n      <td><select style=\"width:180px\" onchange=\"ponerAcceso(${u.id}, this.value)\">${opRoles(u.rol)}</select></td>\n      <td style=\"text-align:right\"><button class=\"mini peligro\" onclick=\"quitarAcceso(${u.id}, ${JSON.stringify(u.nombre_completo || u.username).replace(/\"/g, '&quot;')})\">Quitar</button></td></tr>`).join('')\n      || '<tr><td colspan=\"3\" class=\"muted\">Nadie agregado todavía. Usa «+ Agregar usuario».</td></tr>'}\n    </tbody></table></div>`;\n}\nasync function ponerAcceso(id, rol) { try { await api(`/api/pd/accesos/${id}`, { method: 'PUT', body: JSON.stringify({ rol: rol || null }) }); toast('Guardado'); } catch (e) { alert(e.message); } }\nasync function agregarAcceso() {\n  const id = Number($('acc_nuevo').value); if (!id) { alert('Elige el usuario.'); return; }\n  try { await api(`/api/pd/accesos/${id}`, { method: 'PUT', body: JSON.stringify({ rol: $('acc_rol').value }) }); toast('Agregado'); cargarAccesos(); } catch (e) { alert(e.message); }\n}\nasync function quitarAcceso(id, nombre) {\n  if (!confirm(`¿Quitar a ${nombre} de Pedidos de distribuidor?`)) return;\n  try { await api(`/api/pd/accesos/${id}`, { method: 'PUT', body: JSON.stringify({ rol: null }) }); toast('Quitado'); cargarAccesos(); } catch (e) { alert(e.message); }\n}\n\niniciar();",
   "    </div>\n    <table><thead><tr><th>Usuario</th><th>Permiso</th><th></th></tr></thead><tbody>\n    ${r.usuarios.map(u => `<tr><td>${esc(u.nombre_completo || u.username)} <span class=\"muted\">${esc(u.username)}</span>\n        ${u.id === r.yo ? '<span class=\"muted\">(tú)</span>' : ''}</td>\n      <td><select style=\"width:180px\" onchange=\"ponerAcceso(${u.id}, this.value)\">${opRoles(u.rol)}</select></td>\n      <td style=\"text-align:right\"><button class=\"mini peligro\" onclick=\"quitarAcceso(${u.id}, ${JSON.stringify(u.nombre_completo || u.username).replace(/\"/g, '&quot;')})\">Quitar</button></td></tr>`).join('')\n      || '<tr><td colspan=\"3\" class=\"muted\">Nadie agregado todavía. Usa «+ Agregar usuario».</td></tr>'}\n    </tbody></table></div>`;\n}\nasync function ponerAcceso(id, rol) { try { await api(`/api/pd/accesos/${id}`, { method: 'PUT', body: JSON.stringify({ rol: rol || null }) }); toast('Guardado'); } catch (e) { alert(e.message); } if (id === M.yo) location.reload(); else cargarAccesos(); }\nasync function agregarAcceso() {\n  const id = Number($('acc_nuevo').value); if (!id) { alert('Elige el usuario.'); return; }\n  try { await api(`/api/pd/accesos/${id}`, { method: 'PUT', body: JSON.stringify({ rol: $('acc_rol').value }) }); toast('Agregado'); cargarAccesos(); } catch (e) { alert(e.message); }\n}\nasync function quitarAcceso(id, nombre) {\n  if (!confirm(`¿Quitar a ${nombre} de Pedidos de distribuidor?`)) return;\n  try { await api(`/api/pd/accesos/${id}`, { method: 'PUT', body: JSON.stringify({ rol: null }) }); toast('Quitado'); }\n  catch (e) { alert(e.message); }\n  cargarAccesos();\n}\n\niniciar();"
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
