# -*- coding: utf-8 -*-
"""Soporte: el boton de borrar toda la informacion pasa a Administrar > Zona de riesgo > Borrar datos (se quita de Soporte)."""
import os, sys

NOMBRE = 'fix_soporte_borrar_en_admin'
CARPETA = 'tickets-ti'
MARCA = 'backend/app.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "    return {\"eliminados\": eliminados}\n\n\n# ==================== ENTREGAS (módulo de Logística fusionado) ====================\n\nclass ChecklistItemPayload(BaseModel):",
   "    return {\"eliminados\": eliminados}\n\n\nclass BorrarTodoSoporteIn(BaseModel):\n    confirmacion: str\n\n\n@app.get(\"/api/admin/soporte-borrar-todo\")\ndef api_soporte_borrar_todo_resumen(usuario: dict = Depends(requiere_admin_completo)):\n    \"\"\"Administrar → Zona de riesgo → Borrar datos: cuántos reportes, evidencias y opciones de Soporte se borrarían.\"\"\"\n    return db.resumen_borrado_soporte(usuario[\"empresa_id\"])\n\n\n@app.post(\"/api/admin/soporte-borrar-todo\")\ndef api_soporte_borrar_todo(payload: BorrarTodoSoporteIn, usuario: dict = Depends(requiere_admin_completo)):\n    \"\"\"Soporte en cero: borra TODOS los reportes de soporte de la empresa con la que entró el administrador\n    (no se puede deshacer). Hay que escribir BORRAR para confirmar.\"\"\"\n    if (payload.confirmacion or \"\").strip().upper() != \"BORRAR\":\n        raise HTTPException(status_code=400, detail=\"Para confirmar escribe BORRAR.\")\n    borrado = db.borrar_todo_soporte(usuario[\"empresa_id\"])\n    print(f\"[soporte] borrar-todo empresa={usuario['empresa_id']} por usuario={usuario['id']}: {borrado}\", flush=True)\n    return {\"ok\": True, \"borrado\": borrado}\n\n\n# ==================== ENTREGAS (módulo de Logística fusionado) ====================\n\nclass ChecklistItemPayload(BaseModel):"
  ],
  [
   "            for x in reportes if db.serie_normal(x.get(\"numero_serie\")) == db.serie_normal(serie)]\n\n\nclass BorrarTodoSoporteIn(BaseModel):\n    confirmacion: str\n\n\n@app.get(\"/api/soporte/borrar-todo\")\ndef api_soporte_borrar_todo_resumen(usuario: dict = Depends(requiere_acceso_soporte)):\n    \"\"\"Cuántos reportes, evidencias y opciones se borrarían (solo el administrador).\"\"\"\n    if usuario.get(\"rol\") not in (\"admin\", \"master\"):\n        raise HTTPException(status_code=403, detail=\"Solo el administrador puede borrar la información de soporte.\")\n    return db.resumen_borrado_soporte(usuario[\"empresa_id\"])\n\n\n@app.post(\"/api/soporte/borrar-todo\")\ndef api_soporte_borrar_todo(payload: BorrarTodoSoporteIn, usuario: dict = Depends(requiere_acceso_soporte)):\n    \"\"\"Empezar en cero: borra TODOS los reportes de soporte de la empresa con la que entró el administrador\n    (no se puede deshacer). Hay que escribir BORRAR para confirmar.\"\"\"\n    if usuario.get(\"rol\") not in (\"admin\", \"master\"):\n        raise HTTPException(status_code=403, detail=\"Solo el administrador puede borrar la información de soporte.\")\n    if (payload.confirmacion or \"\").strip().upper() != \"BORRAR\":\n        raise HTTPException(status_code=400, detail=\"Para confirmar escribe BORRAR.\")\n    borrado = db.borrar_todo_soporte(usuario[\"empresa_id\"])\n    print(f\"[soporte] borrar-todo empresa={usuario['empresa_id']} por usuario={usuario['id']}: {borrado}\", flush=True)\n    return {\"ok\": True, \"borrado\": borrado}\n\n\n@app.get(\"/api/soporte/por-serie\")\ndef api_soporte_por_serie(serie: str, usuario: dict = Depends(requiere_acceso_soporte)):\n    \"\"\"Reportes anteriores de la misma serie y los datos del último, para no volver a capturar al cliente.\"\"\"",
   "            for x in reportes if db.serie_normal(x.get(\"numero_serie\")) == db.serie_normal(serie)]\n\n\n@app.get(\"/api/soporte/por-serie\")\ndef api_soporte_por_serie(serie: str, usuario: dict = Depends(requiere_acceso_soporte)):\n    \"\"\"Reportes anteriores de la misma serie y los datos del último, para no volver a capturar al cliente.\"\"\""
  ]
 ],
 "frontend/index.html": [
  [
   "          </tr>`).join('') || '<tr><td colspan=\"7\" class=\"empty-col\">— no hay reportes con este filtro —</td></tr>'}\n      </tbody>\n    </table>\n    </div>\n    ${_sopEsAdmin() ? `<div style=\"margin-top:28px; text-align:right;\">\n      <button class=\"secondary\" style=\"font-size:11px; color:#D8192F; border-color:#D8192F;\" onclick=\"sopBorrarTodo(this)\">🗑️ Borrar toda la información de soporte</button></div>` : ''}`;\n}\n\n// Solo el administrador: deja Soporte en cero para la empresa con la que entró (no se puede deshacer).\nasync function sopBorrarTodo(btn) {\n  let r;\n  try { r = await api('/api/soporte/borrar-todo'); } catch (e) { return alert(e.message); }\n  const txt = `⚠️ BORRAR TODA LA INFORMACIÓN DE SOPORTE de ${r.empresa || 'esta empresa'}\\n\\n`\n    + `Se borran ${r.reportes} reporte(s) con sus ${r.evidencias} foto(s)/video(s), guías, firmas e historial, `\n    + `y las listas de fallas (${r.fallas}) y de \"El problema fue por\" (${r.causas}).\\n`\n    + `El siguiente reporte empezará en el folio 1. Los modelos y las demás empresas no se tocan.\\n\\n`\n    + `NO SE PUEDE DESHACER. Para confirmar escribe BORRAR:`;\n  const conf = prompt(txt, '');\n  if (conf === null) return;\n  if (conf.trim().toUpperCase() !== 'BORRAR') return alert('No se borró nada (no escribiste BORRAR).');\n  if (btn) btn.disabled = true;\n  try {\n    const out = await api('/api/soporte/borrar-todo', { method: 'POST', body: JSON.stringify({ confirmacion: 'BORRAR' }) });\n    mostrarExito(`Soporte quedó en cero: se borraron ${out.borrado.reportes} reporte(s).`);\n    SOP.filtro = 'abiertos'; SOP.q = ''; SOP.tipo = ''; SOP.desde = SOP.hasta = '';\n    await cargarSoporte();\n  } catch (e) { alert(e.message); if (btn) btn.disabled = false; }\n}\n\n// ---- Datos del Excel histórico (reportes importados) ----",
   "          </tr>`).join('') || '<tr><td colspan=\"7\" class=\"empty-col\">— no hay reportes con este filtro —</td></tr>'}\n      </tbody>\n    </table>\n    </div>`;\n}\n\n// ---- Datos del Excel histórico (reportes importados) ----"
  ],
  [
   "    <button class=\"secondary\" style=\"width:100%;\" onclick=\"contarBorradoMasivo()\">Ver cuántos registros son</button>\n    <div id=\"bmResultado\" style=\"margin-top:12px;\"></div>\n    <div id=\"bmError\" class=\"error-msg\"></div>\n  `;\n}\n\nasync function contarBorradoMasivo() {",
   "    <button class=\"secondary\" style=\"width:100%;\" onclick=\"contarBorradoMasivo()\">Ver cuántos registros son</button>\n    <div id=\"bmResultado\" style=\"margin-top:12px;\"></div>\n    <div id=\"bmError\" class=\"error-msg\"></div>\n    ${META.modulo_soporte ? `<div id=\"sop_borrar_todo\" style=\"margin-top:28px; border-top:1px solid var(--border, #ddd); padding-top:16px;\">\n      <button class=\"secondary\" style=\"width:100%; color:var(--urgente);\" onclick=\"sopAbrirBorrarTodo()\">🛠️ Soporte técnico: borrar toda la información (empezar en cero)</button>\n    </div>` : ''}\n  `;\n}\n\n// ---------- Soporte técnico en cero (Administrar → Zona de riesgo → Borrar datos) ----------\n// Borra TODOS los reportes de soporte de la empresa con la que entró el administrador (con fotos, videos, guías,\n// firmas e historial) y las listas de fallas y de \"El problema fue por\". El folio vuelve a 1.\nasync function sopAbrirBorrarTodo() {\n  const caja = document.getElementById('sop_borrar_todo');\n  if (!caja) return;\n  caja.innerHTML = '<p style=\"font-size:12px; color:var(--muted);\">Contando…</p>';\n  let r;\n  try { r = await api('/api/admin/soporte-borrar-todo'); }\n  catch (e) { caja.innerHTML = `<div class=\"error-msg\">${escapeHtml(e.message)}</div>`; return; }\n  caja.innerHTML = `\n    <h3 style=\"margin:0 0 8px; color:var(--urgente);\">🛠️ Borrar toda la información de soporte${r.empresa ? ' de ' + escapeHtml(r.empresa) : ''}</h3>\n    <p style=\"font-size:13px; margin:0 0 8px;\">Se borran <b>${r.reportes}</b> reporte(s) con sus <b>${r.evidencias}</b> foto(s)/video(s), guías, firmas e historial,\n      y las listas de fallas (${r.fallas}) y de \"El problema fue por\" (${r.causas}). El siguiente reporte empieza en el folio 1.</p>\n    <p style=\"font-size:12px; margin:0 0 10px;\">Esto <b>no se puede deshacer</b>. No toca los modelos, tipos de cliente, técnicos, depósitos, el WhatsApp de Dirección ni a las demás empresas.</p>\n    <div class=\"field\"><label>Escribe BORRAR para confirmar</label><input type=\"text\" id=\"sop_bt_conf\" autocomplete=\"off\" placeholder=\"BORRAR\"></div>\n    <div id=\"sop_bt_msg\"></div>\n    <div style=\"display:flex; gap:8px;\">\n      <button class=\"secondary\" style=\"flex:1;\" onclick=\"sopCancelarBorrarTodo()\">Cancelar</button>\n      <button class=\"primary\" style=\"flex:1; background:var(--urgente);\" onclick=\"sopEjecutarBorrarTodo(this)\">Borrar</button>\n    </div>`;\n}\n\nfunction sopCancelarBorrarTodo() {\n  const caja = document.getElementById('sop_borrar_todo');\n  if (caja) caja.innerHTML = `<button class=\"secondary\" style=\"width:100%; color:var(--urgente);\" onclick=\"sopAbrirBorrarTodo()\">🛠️ Soporte técnico: borrar toda la información (empezar en cero)</button>`;\n}\n\nasync function sopEjecutarBorrarTodo(btn) {\n  const msg = document.getElementById('sop_bt_msg');\n  const confirmacion = document.getElementById('sop_bt_conf').value;\n  if (confirmacion.trim().toUpperCase() !== 'BORRAR') { msg.innerHTML = '<div class=\"error-msg\">Escribe BORRAR para confirmar.</div>'; return; }\n  btn.disabled = true; btn.textContent = 'Borrando…';\n  try {\n    const r = await api('/api/admin/soporte-borrar-todo', { method: 'POST', body: JSON.stringify({ confirmacion }) });\n    document.getElementById('sop_borrar_todo').innerHTML = `<div style=\"font-size:13px; color:#4caf50; font-weight:700;\">✓ Listo: Soporte quedó en cero (se borraron ${r.borrado.reportes} reporte(s)).</div>`;\n  } catch (e) {\n    msg.innerHTML = `<div class=\"error-msg\">${escapeHtml(e.message)}</div>`;\n    btn.disabled = false; btn.textContent = 'Borrar';\n  }\n}\n\nasync function contarBorradoMasivo() {"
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
