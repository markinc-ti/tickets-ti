# -*- coding: utf-8 -*-
"""RH: quitar faltas que no deben contar (quedan justificadas) y marcar personas que no checan; lista para regresarlas."""
import os, sys

NOMBRE = 'fix_rh_quitar_faltas.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/app.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "    if (h - d).days + 1 > maximo:\n        raise HTTPException(status_code=400, detail=f\"El rango es muy grande: máximo {maximo} días.\")\n    return d, h\n\n\n@app.get(\"/api/rh/ausencias\")",
   "    if (h - d).days + 1 > maximo:\n        raise HTTPException(status_code=400, detail=f\"El rango es muy grande: máximo {maximo} días.\")\n    return d, h\n\n\nclass QuitarFaltaIn(BaseModel):\n    usuario_id: int\n    desde: str\n    hasta: Optional[str] = None\n    motivo: str = Field(min_length=3, max_length=300)\n\n\nclass SinAsistenciaIn(BaseModel):\n    sin_asistencia: bool = True\n    motivo: Optional[str] = Field(default=None, max_length=300)\n\n\n@app.get(\"/api/rh/asistencia/quitadas\")\ndef api_faltas_quitadas_rh(usuario: dict = Depends(requiere_datos_empleado_rh)):\n    \"\"\"Lo que RH quitó: faltas que no cuentan y personas que no checan (para poder regresarlo).\"\"\"\n    eid = usuario[\"empresa_id\"]\n    return {\"faltas\": db.listar_faltas_quitadas(eid), \"personas\": db.listar_sin_asistencia(eid)}\n\n\n@app.post(\"/api/rh/asistencia/quitar-falta\")\ndef api_quitar_falta_rh(payload: QuitarFaltaIn, usuario: dict = Depends(requiere_datos_empleado_rh)):\n    \"\"\"La falta (o faltas de un rango) ya no cuenta: queda como justificada con el motivo, en\n    asistencia, calendario, Excel y nómina.\"\"\"\n    eid = usuario[\"empresa_id\"]\n    if not db.obtener_usuario_por_id(eid, payload.usuario_id):\n        raise HTTPException(status_code=404, detail=\"Persona no encontrada\")\n    d, h = _rango_ausencias(payload.desde, payload.hasta, 186)\n    nuevo = db.quitar_falta(eid, payload.usuario_id, d.isoformat(), h.isoformat(), payload.motivo.strip(), usuario[\"id\"])\n    return {\"ok\": True, \"id\": nuevo}\n\n\n@app.delete(\"/api/rh/asistencia/quitadas/{registro_id}\")\ndef api_regresar_falta_rh(registro_id: int, usuario: dict = Depends(requiere_datos_empleado_rh)):\n    if not db.borrar_falta_quitada(usuario[\"empresa_id\"], registro_id):\n        raise HTTPException(status_code=404, detail=\"No encontrado\")\n    return {\"ok\": True}\n\n\n@app.post(\"/api/rh/asistencia/sin-asistencia/{usuario_id}\")\ndef api_sin_asistencia_rh(usuario_id: int, payload: SinAsistenciaIn, usuario: dict = Depends(requiere_datos_empleado_rh)):\n    \"\"\"Marca (o desmarca) a alguien que no checa: deja de salir en asistencia, calendario y Excel.\"\"\"\n    if not db.poner_sin_asistencia(usuario[\"empresa_id\"], usuario_id, payload.sin_asistencia, (payload.motivo or \"\").strip() or None):\n        raise HTTPException(status_code=404, detail=\"Persona no encontrada\")\n    return {\"ok\": True}\n\n\n@app.get(\"/api/rh/ausencias\")"
  ],
  [
   "    for e in reporte[\"empleados\"]:\n        if e[\"usuario_id\"] in sin_numero_ids:\n            e[\"numero_empleado\"] = None\n    # Checadores fuera de línea: esas \"faltas\" se marcan \"sin conexión del checador\".\n    conexion = db.estado_conexion_checadores(empresa_id)\n    reporte[\"conexion_checadores\"] = conexion",
   "    for e in reporte[\"empleados\"]:\n        if e[\"usuario_id\"] in sin_numero_ids:\n            e[\"numero_empleado\"] = None\n    # Quien RH marcó \"no checa\" no sale en asistencia (ni faltas ni retardos).\n    fuera = db.ids_sin_asistencia(empresa_id)\n    if fuera:\n        reporte[\"empleados\"] = [e for e in reporte[\"empleados\"] if e[\"usuario_id\"] not in fuera]\n        reporte[\"sin_asistencia\"] = len(fuera)\n    # Checadores fuera de línea: esas \"faltas\" se marcan \"sin conexión del checador\".\n    conexion = db.estado_conexion_checadores(empresa_id)\n    reporte[\"conexion_checadores\"] = conexion"
  ]
 ],
 "backend/db.py": [
  [
   "        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS aprob_firma_base64 TEXT;\n        -- Quién firma como Dirección los pendientes de Soporte (lo ve en \"✍️ Firmas de Dirección\").\n        ALTER TABLE users ADD COLUMN IF NOT EXISTS firma_direccion_soporte BOOLEAN NOT NULL DEFAULT FALSE;\n        -- Listas que el área de Soporte va armando con el botón +: tipos de cliente, técnicos que instalan,\n        -- depósitos dentales y fallas.\n        CREATE TABLE IF NOT EXISTS soporte_catalogos (",
   "        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS aprob_firma_base64 TEXT;\n        -- Quién firma como Dirección los pendientes de Soporte (lo ve en \"✍️ Firmas de Dirección\").\n        ALTER TABLE users ADD COLUMN IF NOT EXISTS firma_direccion_soporte BOOLEAN NOT NULL DEFAULT FALSE;\n        -- RH: faltas del checador que RH quitó (no cuentan: se vuelven \"justificadas\" en todos lados)\n        -- y personas que no checan (no salen en asistencia, calendario ni Excel de faltas).\n        CREATE TABLE IF NOT EXISTS rh_faltas_quitadas (\n            id SERIAL PRIMARY KEY,\n            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,\n            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,\n            fecha_desde TEXT NOT NULL,\n            fecha_hasta TEXT NOT NULL,\n            motivo TEXT NOT NULL,\n            creado_por_id INTEGER REFERENCES users(id),\n            creado_en TEXT NOT NULL\n        );\n        CREATE INDEX IF NOT EXISTS idx_rh_faltas_quitadas ON rh_faltas_quitadas (empresa_id, fecha_desde);\n        ALTER TABLE users ADD COLUMN IF NOT EXISTS sin_asistencia BOOLEAN NOT NULL DEFAULT FALSE;\n        ALTER TABLE users ADD COLUMN IF NOT EXISTS sin_asistencia_motivo TEXT;\n        -- Listas que el área de Soporte va armando con el botón +: tipos de cliente, técnicos que instalan,\n        -- depósitos dentales y fallas.\n        CREATE TABLE IF NOT EXISTS soporte_catalogos ("
  ],
  [
   "            r.setdefault(v[\"usuario_id\"], []).append((a, b, \"Vacaciones\"))\n    except Exception:\n        pass\n    return r\n\n\n# ---- CRM de ventas: clientes/prospectos ----",
   "            r.setdefault(v[\"usuario_id\"], []).append((a, b, \"Vacaciones\"))\n    except Exception:\n        pass\n    # Faltas que RH quitó a mano: cuentan como justificadas.\n    for q in listar_faltas_quitadas(empresa_id, desde, hasta):\n        try:\n            a = _date_asis.fromisoformat(q[\"fecha_desde\"][:10])\n            b = _date_asis.fromisoformat(q[\"fecha_hasta\"][:10])\n        except ValueError:\n            continue\n        r.setdefault(q[\"usuario_id\"], []).append((a, b, f\"No cuenta (RH): {q['motivo']}\"))\n    return r\n\n\ndef listar_faltas_quitadas(empresa_id, desde=None, hasta=None):\n    conn = get_connection()\n    cur = conn.cursor()\n    filtro, params = \"\", [empresa_id]\n    if desde and hasta:\n        filtro = \" AND q.fecha_desde <= %s AND q.fecha_hasta >= %s\"\n        params += [hasta.isoformat() if hasattr(hasta, \"isoformat\") else str(hasta),\n                   desde.isoformat() if hasattr(desde, \"isoformat\") else str(desde)]\n    cur.execute(f\"\"\"SELECT q.*, u.nombre_completo AS usuario_nombre, u.numero_empleado, c.nombre_completo AS creado_por_nombre\n                     FROM rh_faltas_quitadas q\n                     JOIN users u ON u.id = q.usuario_id\n                     LEFT JOIN users c ON c.id = q.creado_por_id\n                     WHERE q.empresa_id = %s{filtro}\n                     ORDER BY q.fecha_desde DESC, q.id DESC\"\"\", params)\n    rows = [dict(x) for x in cur.fetchall()]\n    cur.close(); conn.close()\n    return rows\n\n\ndef quitar_falta(empresa_id, usuario_id, desde, hasta, motivo, por_id):\n    conn = get_connection()\n    cur = conn.cursor()\n    cur.execute(\"\"\"INSERT INTO rh_faltas_quitadas (empresa_id, usuario_id, fecha_desde, fecha_hasta, motivo, creado_por_id, creado_en)\n                   VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id\"\"\",\n                (empresa_id, usuario_id, desde, hasta, motivo, por_id, ahora().isoformat(timespec=\"seconds\")))\n    nuevo = cur.fetchone()[\"id\"]\n    conn.commit()\n    cur.close(); conn.close()\n    return nuevo\n\n\ndef borrar_falta_quitada(empresa_id, registro_id):\n    conn = get_connection()\n    cur = conn.cursor()\n    cur.execute(\"DELETE FROM rh_faltas_quitadas WHERE id = %s AND empresa_id = %s\", (registro_id, empresa_id))\n    ok = cur.rowcount > 0\n    conn.commit()\n    cur.close(); conn.close()\n    return ok\n\n\ndef ids_sin_asistencia(empresa_id):\n    conn = get_connection()\n    cur = conn.cursor()\n    cur.execute(\"SELECT id FROM users WHERE empresa_id = %s AND sin_asistencia = TRUE\", (empresa_id,))\n    r = {x[\"id\"] for x in cur.fetchall()}\n    cur.close(); conn.close()\n    return r\n\n\ndef listar_sin_asistencia(empresa_id):\n    conn = get_connection()\n    cur = conn.cursor()\n    cur.execute(\"\"\"SELECT id, nombre_completo, numero_empleado, sin_asistencia_motivo FROM users\n                   WHERE empresa_id = %s AND sin_asistencia = TRUE ORDER BY nombre_completo\"\"\", (empresa_id,))\n    r = [dict(x) for x in cur.fetchall()]\n    cur.close(); conn.close()\n    return r\n\n\ndef poner_sin_asistencia(empresa_id, usuario_id, sin, motivo=None):\n    conn = get_connection()\n    cur = conn.cursor()\n    cur.execute(\"UPDATE users SET sin_asistencia = %s, sin_asistencia_motivo = %s WHERE id = %s AND empresa_id = %s\",\n                (bool(sin), motivo if sin else None, usuario_id, empresa_id))\n    ok = cur.rowcount > 0\n    conn.commit()\n    cur.close(); conn.close()\n    return ok\n\n\n# ---- CRM de ventas: clientes/prospectos ----"
  ]
 ],
 "frontend/index.html": [
  [
   "          <button class=\"primary\" onclick=\"_ausExcelMes(this)\">📥 Excel del mes</button>\n          <button class=\"secondary\" onclick=\"abrirExcelAusenciasUI('dia')\">📥 De un día</button>\n          <button class=\"secondary\" onclick=\"abrirExcelAusenciasUI('periodo')\">📥 De un periodo</button>\n        </div>\n      </div>\n      <div style=\"display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-bottom:10px;\">",
   "          <button class=\"primary\" onclick=\"_ausExcelMes(this)\">📥 Excel del mes</button>\n          <button class=\"secondary\" onclick=\"abrirExcelAusenciasUI('dia')\">📥 De un día</button>\n          <button class=\"secondary\" onclick=\"abrirExcelAusenciasUI('periodo')\">📥 De un periodo</button>\n          <button class=\"secondary\" title=\"Faltas que quitaste y personas que no checan\" onclick=\"abrirQuitadasAusenciasUI()\">🧹 Quitadas</button>\n        </div>\n      </div>\n      <div style=\"display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-bottom:10px;\">"
  ],
  [
   "\nfunction abrirDetalleDiaAusenciasRH(fecha) {\n  const eventos = (window.__AUSENCIAS_POR_DIA || {})[fecha] || [];\n  const [anio, mes, dia] = fecha.split('-').map(Number);\n  const diaSemana = NOMBRES_DIA_SEMANA[new Date(anio, mes - 1, dia).getDay()];\n  const grupos = ['falta', 'incidencia', 'vacaciones', 'retardo', 'sin_salida'].map(cat => ({ cat, lista: eventos.filter(e => _ausCategoria(e) === cat) })).filter(g => g.lista.length);",
   "\nfunction abrirDetalleDiaAusenciasRH(fecha) {\n  const eventos = (window.__AUSENCIAS_POR_DIA || {})[fecha] || [];\n  window.__AUS_DIA = { fecha, eventos };\n  const [anio, mes, dia] = fecha.split('-').map(Number);\n  const diaSemana = NOMBRES_DIA_SEMANA[new Date(anio, mes - 1, dia).getDay()];\n  const grupos = ['falta', 'incidencia', 'vacaciones', 'retardo', 'sin_salida'].map(cat => ({ cat, lista: eventos.filter(e => _ausCategoria(e) === cat) })).filter(g => g.lista.length);"
  ],
  [
   "            ${e.fecha_fin && e.fecha_fin !== e.fecha_inicio ? ` · del ${e.fecha_inicio} al ${e.fecha_fin}` : ''}\n          </div>\n          ${e.detalle ? `<div style=\"font-size:12px; margin-top:4px;\">${escapeHtml(e.detalle)}</div>` : ''}\n        </div>\n      `).join('')}\n    `).join('') || '<p style=\"color:var(--muted);\">Nadie falta este día (con los filtros que tienes puestos).</p>'}\n  `;\n  abrirModal();\n}\n\nasync function _ausExcel(btn, desde, hasta, por) {",
   "            ${e.fecha_fin && e.fecha_fin !== e.fecha_inicio ? ` · del ${e.fecha_inicio} al ${e.fecha_fin}` : ''}\n          </div>\n          ${e.detalle ? `<div style=\"font-size:12px; margin-top:4px;\">${escapeHtml(e.detalle)}</div>` : ''}\n          ${_ausCategoria(e) === 'falta' && e.usuario_id ? `\n            <div style=\"display:flex; gap:6px; margin-top:6px; flex-wrap:wrap;\">\n              <button class=\"secondary\" style=\"padding:4px 10px; font-size:11px;\" onclick=\"quitarFaltaUI(${eventos.indexOf(e)})\">🧹 Quitar falta</button>\n              <button class=\"secondary\" style=\"padding:4px 10px; font-size:11px;\" onclick=\"noChecaUI(${eventos.indexOf(e)})\">🚫 No checa (quitar de asistencia)</button>\n            </div>` : ''}\n        </div>\n      `).join('')}\n    `).join('') || '<p style=\"color:var(--muted);\">Nadie falta este día (con los filtros que tienes puestos).</p>'}\n  `;\n  abrirModal();\n}\n\n// ---- Quitar faltas que no deben contar ----\nfunction _ausRefrescar() {\n  AUSENCIAS_CHK = {};\n  if (document.getElementById('ausGrid')) { _ausPintar(); _ausCargarChecador(); }\n}\n\nfunction quitarFaltaUI(idx) {\n  const e = ((window.__AUS_DIA || {}).eventos || [])[idx];\n  if (!e) return;\n  const fecha = window.__AUS_DIA.fecha;\n  document.getElementById('modalContent').innerHTML = `\n    <button class=\"close-btn\" onclick=\"cerrarModal()\">cerrar</button>\n    <h2>🧹 Quitar falta</h2>\n    <p style=\"font-size:13px;\"><b>${escapeHtml(e.persona || '')}</b></p>\n    <p style=\"font-size:12px; color:var(--muted);\">La falta deja de contar en asistencia, el calendario, el Excel y la nómina; queda como justificada con el motivo. Se puede regresar en 🧹 Quitadas.</p>\n    <div style=\"display:flex; gap:10px;\">\n      <div class=\"field\" style=\"flex:1;\"><label>Desde</label><input type=\"date\" id=\"qfDesde\" value=\"${fecha}\"></div>\n      <div class=\"field\" style=\"flex:1;\"><label>Hasta</label><input type=\"date\" id=\"qfHasta\" value=\"${fecha}\"></div>\n    </div>\n    <div class=\"field\"><label>Motivo</label>\n      <input type=\"text\" id=\"qfMotivo\" maxlength=\"300\" placeholder=\"Ej. Sí vino, el checador no la registró · Trabajó en otra sucursal\">\n    </div>\n    <div id=\"qfError\" class=\"error-msg\"></div>\n    <button class=\"primary\" style=\"width:100%; margin-top:10px; padding:10px;\" onclick=\"_guardarQuitarFalta(this, ${e.usuario_id})\">Quitar falta</button>\n  `;\n  abrirModal();\n  setTimeout(() => { const m = document.getElementById('qfMotivo'); if (m) m.focus(); }, 50);\n}\n\nasync function _guardarQuitarFalta(btn, usuarioId) {\n  const desde = document.getElementById('qfDesde').value, hasta = document.getElementById('qfHasta').value;\n  const motivo = document.getElementById('qfMotivo').value.trim();\n  if (!desde) return document.getElementById('qfError').textContent = 'Elige la fecha.';\n  if (motivo.length < 3) return document.getElementById('qfError').textContent = 'Escribe el motivo.';\n  await conBloqueoDeBoton(btn, async () => {\n    try {\n      await api('/api/rh/asistencia/quitar-falta', { method: 'POST', body: JSON.stringify({ usuario_id: usuarioId, desde, hasta: hasta || desde, motivo }) });\n      cerrarModal();\n      mostrarExito('Falta quitada: ya no cuenta.');\n      _ausRefrescar();\n    } catch (err) { document.getElementById('qfError').textContent = err.message; }\n  });\n}\n\nasync function noChecaUI(idx) {\n  const e = ((window.__AUS_DIA || {}).eventos || [])[idx];\n  if (!e) return;\n  const motivo = prompt(`${e.persona || ''} ya no saldrá en asistencia: ni faltas ni retardos, en ningún día (calendario, Excel y nómina).\\nÚsalo para quien no checa (por ejemplo, dirección). Se puede regresar en 🧹 Quitadas.\\n\\nMotivo (opcional):`, '');\n  if (motivo === null) return;\n  try {\n    await api(`/api/rh/asistencia/sin-asistencia/${e.usuario_id}`, { method: 'POST', body: JSON.stringify({ sin_asistencia: true, motivo: motivo.trim() || null }) });\n    cerrarModal();\n    mostrarExito('Listo: ya no sale en asistencia.');\n    _ausRefrescar();\n  } catch (err) { alert(err.message); }\n}\n\nasync function abrirQuitadasAusenciasUI() {\n  let d;\n  try { d = await api('/api/rh/asistencia/quitadas'); } catch (e) { return alert(e.message); }\n  document.getElementById('modalContent').innerHTML = `\n    <button class=\"close-btn\" onclick=\"cerrarModal()\">cerrar</button>\n    <h2>🧹 Quitadas</h2>\n    <h3 style=\"font-size:13px; margin:12px 0 4px;\">Faltas que no cuentan (${d.faltas.length})</h3>\n    ${d.faltas.length ? `<table class=\"users\"><thead><tr><th>Persona</th><th>Fechas</th><th>Motivo</th><th>Quién</th><th></th></tr></thead><tbody>\n      ${d.faltas.map(q => `<tr><td>${escapeHtml(q.usuario_nombre || '')}</td>\n        <td>${q.fecha_desde}${q.fecha_hasta !== q.fecha_desde ? ' al ' + q.fecha_hasta : ''}</td>\n        <td>${escapeHtml(q.motivo || '')}</td>\n        <td style=\"font-size:11px; color:var(--muted);\">${escapeHtml(q.creado_por_nombre || '')}<br>${String(q.creado_en || '').slice(0, 10)}</td>\n        <td><button class=\"secondary\" style=\"padding:3px 8px; font-size:11px;\" onclick=\"_regresarFalta(${q.id}, this)\">Regresar</button></td></tr>`).join('')}\n    </tbody></table>` : '<p style=\"font-size:12px; color:var(--muted);\">No has quitado faltas.</p>'}\n    <h3 style=\"font-size:13px; margin:16px 0 4px;\">Personas que no checan (${d.personas.length})</h3>\n    ${d.personas.length ? `<table class=\"users\"><thead><tr><th>Persona</th><th>No.</th><th>Motivo</th><th></th></tr></thead><tbody>\n      ${d.personas.map(p => `<tr><td>${escapeHtml(p.nombre_completo || '')}</td><td>${escapeHtml(p.numero_empleado || '')}</td>\n        <td>${escapeHtml(p.sin_asistencia_motivo || '—')}</td>\n        <td><button class=\"secondary\" style=\"padding:3px 8px; font-size:11px;\" onclick=\"_regresarPersonaAsistencia(${p.id}, this)\">Regresar a asistencia</button></td></tr>`).join('')}\n    </tbody></table>` : '<p style=\"font-size:12px; color:var(--muted);\">Todas las personas con número de empleado salen en asistencia.</p>'}\n  `;\n  abrirModal();\n}\n\nasync function _regresarFalta(id, btn) {\n  if (!confirm('¿Regresar esta falta? Vuelve a contar.')) return;\n  await conBloqueoDeBoton(btn, async () => {\n    try { await api(`/api/rh/asistencia/quitadas/${id}`, { method: 'DELETE' }); _ausRefrescar(); await abrirQuitadasAusenciasUI(); }\n    catch (e) { alert(e.message); }\n  });\n}\n\nasync function _regresarPersonaAsistencia(id, btn) {\n  await conBloqueoDeBoton(btn, async () => {\n    try {\n      await api(`/api/rh/asistencia/sin-asistencia/${id}`, { method: 'POST', body: JSON.stringify({ sin_asistencia: false }) });\n      _ausRefrescar(); await abrirQuitadasAusenciasUI();\n    } catch (e) { alert(e.message); }\n  });\n}\n\nasync function _ausExcel(btn, desde, hasta, por) {"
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
