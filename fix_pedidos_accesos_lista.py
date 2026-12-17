# -*- coding: utf-8 -*-
"""Pedidos de distribuidor: Accesos con lista propia (17 dic 2026).

- En Accesos solo salen los usuarios que el admin agrega.
- "+ Agregar usuario": elige de los usuarios que ya tienen cuenta en la app y su permiso (Ventas, Produccion, Admin).
- "Quitar" los saca de la lista y les quita el acceso (los administradores de la empresa conservan su acceso).
Requiere fix_pedidos_bloqueo_estatus.py. Correr en la carpeta tickets-ti:  py -3 fix_pedidos_accesos_lista.py
"""
import os, sys

NOMBRE = 'fix_pedidos_accesos_lista.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/pedidos_dist.py'

ARCHIVOS = {
 "backend/pedidos_dist.py": [
  [
   "\n@router.get(\"/api/pd/accesos\")\ndef api_accesos(u: dict = Depends(admin)):\n    return {\"usuarios\": pdb.listar_accesos(u[\"empresa_id\"])}\n\n\nclass AccesoIn(BaseModel):",
   "\n@router.get(\"/api/pd/accesos\")\ndef api_accesos(u: dict = Depends(admin)):\n    \"\"\"En la lista solo salen los que el admin agregó; los demás usuarios con cuenta se pueden agregar.\"\"\"\n    todos = pdb.listar_accesos(u[\"empresa_id\"])\n    return {\"usuarios\": [x for x in todos if x[\"rol\"]], \"disponibles\": [x for x in todos if not x[\"rol\"]]}\n\n\nclass AccesoIn(BaseModel):"
  ]
 ],
 "backend/pedidos_dist_db.py": [
  [
   "\n\ndef listar_accesos(empresa_id):\n    return _q(\"\"\"SELECT u.id, u.nombre_completo, u.username, u.rol AS rol_app, p.rol\n                 FROM users u LEFT JOIN pd_usuarios p ON p.usuario_id = u.id AND p.empresa_id = u.empresa_id\n                 WHERE u.empresa_id = %s AND u.activo AND COALESCE(u.acceso_app, TRUE)\n                 ORDER BY (p.rol IS NULL), u.nombre_completo\"\"\", (empresa_id,), todos=True)\n\n\ndef poner_acceso(empresa_id, usuario_id, rol):",
   "\n\ndef listar_accesos(empresa_id):\n    \"\"\"Todos los usuarios activos con cuenta en la app; rol = su permiso en el módulo (None = no está en la lista).\"\"\"\n    return _q(\"\"\"SELECT u.id, u.nombre_completo, u.username, u.rol AS rol_app, p.rol\n                 FROM users u LEFT JOIN pd_usuarios p ON p.usuario_id = u.id AND p.empresa_id = u.empresa_id\n                 WHERE u.empresa_id = %s AND u.activo AND COALESCE(u.acceso_app, TRUE)\n                   AND COALESCE(TRIM(u.username), '') <> '' AND COALESCE(u.maquila, FALSE) = FALSE\n                 ORDER BY u.nombre_completo\"\"\", (empresa_id,), todos=True)\n\n\ndef poner_acceso(empresa_id, usuario_id, rol):"
  ]
 ],
 "frontend/pedidos_dist.html": [
  [
   "// ---------- accesos (solo admin) ----------\nasync function cargarAccesos() {\n  let r; try { r = await api('/api/pd/accesos'); } catch (e) { $('main').innerHTML = `<div class=\"tarjeta err\">${esc(e.message)}</div>`; return; }\n  $('main').innerHTML = `<div class=\"tarjeta\"><h2>¿Quién entra a Pedidos de distribuidor?</h2>\n    <p class=\"muted\"><b>Ventas</b>: pedidos, cotizaciones, clientes, series/NIP y todos los estatus. <b>Producción</b>: ve los pedidos (sin precios) y mueve fabricación, embalaje y listo para embarcar.\n      <b>Admin</b>: todo, más catálogos y accesos. Los administradores de la empresa siempre son Admin.</p>\n    <table><thead><tr><th>Usuario</th><th>Permiso</th></tr></thead><tbody>\n    ${r.usuarios.map(u => `<tr><td>${esc(u.nombre_completo || u.username)} <span class=\"muted\">${esc(u.username)}</span></td><td>${u.rol_app === 'admin' ? '<b>Admin</b> <span class=\"muted\">(administrador de la empresa)</span>'\n      : `<select style=\"width:180px\" onchange=\"ponerAcceso(${u.id}, this.value)\"><option value=\"\">— sin acceso —</option>${[['ventas', 'Ventas'], ['produccion', 'Producción'], ['admin', 'Admin']].map(([k, n]) => `<option value=\"${k}\" ${u.rol === k ? 'selected' : ''}>${n}</option>`).join('')}</select>`}</td></tr>`).join('')}\n    </tbody></table></div>`;\n}\nasync function ponerAcceso(id, rol) { try { await api(`/api/pd/accesos/${id}`, { method: 'PUT', body: JSON.stringify({ rol: rol || null }) }); toast('Guardado'); } catch (e) { alert(e.message); } }\n\niniciar();\n</script>",
   "// ---------- accesos (solo admin) ----------\nasync function cargarAccesos() {\n  let r; try { r = await api('/api/pd/accesos'); } catch (e) { $('main').innerHTML = `<div class=\"tarjeta err\">${esc(e.message)}</div>`; return; }\n  const ROLES = [['ventas', 'Ventas'], ['produccion', 'Producción'], ['admin', 'Admin']];\n  const opRoles = sel => ROLES.map(([k, n]) => `<option value=\"${k}\" ${sel === k ? 'selected' : ''}>${n}</option>`).join('');\n  $('main').innerHTML = `<div class=\"tarjeta\"><h2>¿Quién entra a Pedidos de distribuidor?</h2>\n    <p class=\"muted\"><b>Ventas</b>: pedidos, cotizaciones, clientes, series/NIP y todos los estatus. <b>Producción</b>: ve los pedidos (sin precios) y mueve fabricación, embalaje y listo para embarcar.\n      <b>Admin</b>: todo, más catálogos y accesos.</p>\n    <div class=\"fila\" style=\"padding:10px; background:var(--fondo); border-radius:10px; margin-bottom:10px;\">\n      <b>+ Agregar usuario</b>\n      <select id=\"acc_nuevo\" style=\"flex:1; min-width:220px\">${r.disponibles.length ? '<option value=\"\">Elige un usuario de la app…</option>' + r.disponibles.map(u => `<option value=\"${u.id}\">${esc(u.nombre_completo || u.username)} (${esc(u.username)})</option>`).join('') : '<option value=\"\">Ya están todos agregados</option>'}</select>\n      <select id=\"acc_rol\" style=\"width:160px\">${opRoles('ventas')}</select>\n      <button class=\"pri\" onclick=\"agregarAcceso()\">Agregar</button>\n    </div>\n    <table><thead><tr><th>Usuario</th><th>Permiso</th><th></th></tr></thead><tbody>\n    ${r.usuarios.map(u => `<tr><td>${esc(u.nombre_completo || u.username)} <span class=\"muted\">${esc(u.username)}</span>\n        ${u.rol_app === 'admin' ? '<div class=\"muted\">Administrador de la empresa: tiene acceso de Admin aunque lo quites de la lista.</div>' : ''}</td>\n      <td><select style=\"width:180px\" onchange=\"ponerAcceso(${u.id}, this.value)\">${opRoles(u.rol)}</select></td>\n      <td style=\"text-align:right\"><button class=\"mini peligro\" onclick=\"quitarAcceso(${u.id}, ${JSON.stringify(u.nombre_completo || u.username).replace(/\"/g, '&quot;')})\">Quitar</button></td></tr>`).join('')\n      || '<tr><td colspan=\"3\" class=\"muted\">Nadie agregado todavía. Usa «+ Agregar usuario».</td></tr>'}\n    </tbody></table></div>`;\n}\nasync function ponerAcceso(id, rol) { try { await api(`/api/pd/accesos/${id}`, { method: 'PUT', body: JSON.stringify({ rol: rol || null }) }); toast('Guardado'); } catch (e) { alert(e.message); } }\nasync function agregarAcceso() {\n  const id = Number($('acc_nuevo').value); if (!id) { alert('Elige el usuario.'); return; }\n  try { await api(`/api/pd/accesos/${id}`, { method: 'PUT', body: JSON.stringify({ rol: $('acc_rol').value }) }); toast('Agregado'); cargarAccesos(); } catch (e) { alert(e.message); }\n}\nasync function quitarAcceso(id, nombre) {\n  if (!confirm(`¿Quitar a ${nombre} de Pedidos de distribuidor?`)) return;\n  try { await api(`/api/pd/accesos/${id}`, { method: 'PUT', body: JSON.stringify({ rol: null }) }); toast('Quitado'); cargarAccesos(); } catch (e) { alert(e.message); }\n}\n\niniciar();\n</script>"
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
