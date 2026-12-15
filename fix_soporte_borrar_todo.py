# -*- coding: utf-8 -*-
"""Soporte: boton solo para admin para borrar toda la informacion de soporte de la empresa (empezar en cero)."""
import os, sys

NOMBRE = 'fix_soporte_borrar_todo'
CARPETA = 'tickets-ti'
MARCA = 'backend/app.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "            for x in reportes if db.serie_normal(x.get(\"numero_serie\")) == db.serie_normal(serie)]\n\n\n@app.get(\"/api/soporte/por-serie\")\ndef api_soporte_por_serie(serie: str, usuario: dict = Depends(requiere_acceso_soporte)):\n    \"\"\"Reportes anteriores de la misma serie y los datos del último, para no volver a capturar al cliente.\"\"\"",
   "            for x in reportes if db.serie_normal(x.get(\"numero_serie\")) == db.serie_normal(serie)]\n\n\nclass BorrarTodoSoporteIn(BaseModel):\n    confirmacion: str\n\n\n@app.get(\"/api/soporte/borrar-todo\")\ndef api_soporte_borrar_todo_resumen(usuario: dict = Depends(requiere_acceso_soporte)):\n    \"\"\"Cuántos reportes, evidencias y opciones se borrarían (solo el administrador).\"\"\"\n    if usuario.get(\"rol\") not in (\"admin\", \"master\"):\n        raise HTTPException(status_code=403, detail=\"Solo el administrador puede borrar la información de soporte.\")\n    return db.resumen_borrado_soporte(usuario[\"empresa_id\"])\n\n\n@app.post(\"/api/soporte/borrar-todo\")\ndef api_soporte_borrar_todo(payload: BorrarTodoSoporteIn, usuario: dict = Depends(requiere_acceso_soporte)):\n    \"\"\"Empezar en cero: borra TODOS los reportes de soporte de la empresa con la que entró el administrador\n    (no se puede deshacer). Hay que escribir BORRAR para confirmar.\"\"\"\n    if usuario.get(\"rol\") not in (\"admin\", \"master\"):\n        raise HTTPException(status_code=403, detail=\"Solo el administrador puede borrar la información de soporte.\")\n    if (payload.confirmacion or \"\").strip().upper() != \"BORRAR\":\n        raise HTTPException(status_code=400, detail=\"Para confirmar escribe BORRAR.\")\n    borrado = db.borrar_todo_soporte(usuario[\"empresa_id\"])\n    print(f\"[soporte] borrar-todo empresa={usuario['empresa_id']} por usuario={usuario['id']}: {borrado}\", flush=True)\n    return {\"ok\": True, \"borrado\": borrado}\n\n\n@app.get(\"/api/soporte/por-serie\")\ndef api_soporte_por_serie(serie: str, usuario: dict = Depends(requiere_acceso_soporte)):\n    \"\"\"Reportes anteriores de la misma serie y los datos del último, para no volver a capturar al cliente.\"\"\""
  ]
 ],
 "backend/db.py": [
  [
   "    return causas_soporte(empresa_id)\n\n\ndef quitar_causa_soporte(empresa_id, nombre):\n    \"\"\"Ya no sale para elegir; los reportes que la tenían la conservan.\"\"\"\n    causas_soporte(empresa_id)",
   "    return causas_soporte(empresa_id)\n\n\ndef resumen_borrado_soporte(empresa_id):\n    \"\"\"Lo que se borraría con \"Borrar toda la información de soporte\".\"\"\"\n    conn = get_connection()\n    cur = conn.cursor()\n    cur.execute(\"SELECT nombre FROM empresas WHERE id = %s\", (empresa_id,))\n    e = cur.fetchone()\n    cur.execute(\"SELECT COUNT(*) AS n FROM soporte_reportes WHERE empresa_id = %s\", (empresa_id,))\n    reportes = cur.fetchone()[\"n\"]\n    cur.execute(\"\"\"SELECT COUNT(*) AS n FROM soporte_evidencias v JOIN soporte_reportes r ON r.id = v.reporte_id\n                   WHERE r.empresa_id = %s\"\"\", (empresa_id,))\n    evidencias = cur.fetchone()[\"n\"]\n    cur.execute(\"SELECT tipo, COUNT(*) AS n FROM soporte_catalogos WHERE empresa_id = %s AND tipo IN ('falla', 'causa') GROUP BY tipo\",\n                (empresa_id,))\n    cat = {f[\"tipo\"]: f[\"n\"] for f in cur.fetchall()}\n    cur.close(); conn.close()\n    return {\"empresa\": (e or {}).get(\"nombre\") or \"\", \"reportes\": reportes, \"evidencias\": evidencias,\n            \"fallas\": cat.get(\"falla\", 0), \"causas\": cat.get(\"causa\", 0)}\n\n\ndef borrar_todo_soporte(empresa_id):\n    \"\"\"Deja Soporte en cero para UNA empresa: borra todos sus reportes (con fotos, videos, guías, firmas e historial,\n    que se van en cascada), así el siguiente folio vuelve a ser 1, y vacía las listas de fallas y de \"El problema fue por\".\n    No toca modelos, tipos de cliente, técnicos, depósitos, WhatsApp de Dirección ni a las demás empresas.\"\"\"\n    antes = resumen_borrado_soporte(empresa_id)\n    now = ahora().isoformat(timespec=\"seconds\")\n    conn = get_connection()\n    cur = conn.cursor()\n    try:\n        cur.execute(\"DELETE FROM soporte_reportes WHERE empresa_id = %s\", (empresa_id,))\n        cur.execute(\"DELETE FROM soporte_catalogos WHERE empresa_id = %s AND tipo IN ('falla', 'causa')\", (empresa_id,))\n        # Las marcas evitan que se vuelvan a llenar solas (fallas de antes / causas de siempre).\n        for marca, nombre in ((\"falla_reinicio\", \"(hecho)\"), (\"causa_inicial\", \"(lista inicial)\")):\n            cur.execute(\"SELECT 1 FROM soporte_catalogos WHERE empresa_id = %s AND tipo = %s\", (empresa_id, marca))\n            if not cur.fetchone():\n                cur.execute(\"INSERT INTO soporte_catalogos (empresa_id, tipo, nombre, creado_en) VALUES (%s, %s, %s, %s)\",\n                            (empresa_id, marca, nombre, now))\n        conn.commit()\n    except Exception:\n        conn.rollback()\n        raise\n    finally:\n        cur.close(); conn.close()\n    return antes\n\n\ndef quitar_causa_soporte(empresa_id, nombre):\n    \"\"\"Ya no sale para elegir; los reportes que la tenían la conservan.\"\"\"\n    causas_soporte(empresa_id)"
  ]
 ],
 "frontend/index.html": [
  [
   "          </tr>`).join('') || '<tr><td colspan=\"7\" class=\"empty-col\">— no hay reportes con este filtro —</td></tr>'}\n      </tbody>\n    </table>\n    </div>`;\n}\n\n// ---- Datos del Excel histórico (reportes importados) ----",
   "          </tr>`).join('') || '<tr><td colspan=\"7\" class=\"empty-col\">— no hay reportes con este filtro —</td></tr>'}\n      </tbody>\n    </table>\n    </div>\n    ${_sopEsAdmin() ? `<div style=\"margin-top:28px; text-align:right;\">\n      <button class=\"secondary\" style=\"font-size:11px; color:#D8192F; border-color:#D8192F;\" onclick=\"sopBorrarTodo(this)\">🗑️ Borrar toda la información de soporte</button></div>` : ''}`;\n}\n\n// Solo el administrador: deja Soporte en cero para la empresa con la que entró (no se puede deshacer).\nasync function sopBorrarTodo(btn) {\n  let r;\n  try { r = await api('/api/soporte/borrar-todo'); } catch (e) { return alert(e.message); }\n  const txt = `⚠️ BORRAR TODA LA INFORMACIÓN DE SOPORTE de ${r.empresa || 'esta empresa'}\\n\\n`\n    + `Se borran ${r.reportes} reporte(s) con sus ${r.evidencias} foto(s)/video(s), guías, firmas e historial, `\n    + `y las listas de fallas (${r.fallas}) y de \"El problema fue por\" (${r.causas}).\\n`\n    + `El siguiente reporte empezará en el folio 1. Los modelos y las demás empresas no se tocan.\\n\\n`\n    + `NO SE PUEDE DESHACER. Para confirmar escribe BORRAR:`;\n  const conf = prompt(txt, '');\n  if (conf === null) return;\n  if (conf.trim().toUpperCase() !== 'BORRAR') return alert('No se borró nada (no escribiste BORRAR).');\n  if (btn) btn.disabled = true;\n  try {\n    const out = await api('/api/soporte/borrar-todo', { method: 'POST', body: JSON.stringify({ confirmacion: 'BORRAR' }) });\n    mostrarExito(`Soporte quedó en cero: se borraron ${out.borrado.reportes} reporte(s).`);\n    SOP.filtro = 'abiertos'; SOP.q = ''; SOP.tipo = ''; SOP.desde = SOP.hasta = '';\n    await cargarSoporte();\n  } catch (e) { alert(e.message); if (btn) btn.disabled = false; }\n}\n\n// ---- Datos del Excel histórico (reportes importados) ----"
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
