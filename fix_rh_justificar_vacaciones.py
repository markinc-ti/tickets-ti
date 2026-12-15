# -*- coding: utf-8 -*-
"""RH Justificar faltas: tipo Vacaciones (Mark Inc) = vacaciones aprobadas por RH, se descuentan y se registran en Microsip."""
import os, sys

NOMBRE = 'fix_rh_justificar_vacaciones'
CARPETA = 'tickets-ti'
MARCA = 'backend/app.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "    return \"domingo\" if d.weekday() == 6 else f\"día festivo ({calendario_laboral.festivos(d.year)[d]})\"\n\n\ndef _dias_de_vacaciones(payload):\n    \"\"\"Días que se piden → (fechas laborables, tramos [(inicio, n_dias)]). Un tramo = días laborables seguidos.\n    Días completos: no hay medios días.\"\"\"\n    hoy = db.ahora().date()\n\n    def f(x):",
   "    return \"domingo\" if d.weekday() == 6 else f\"día festivo ({calendario_laboral.festivos(d.year)[d]})\"\n\n\ndef _dias_de_vacaciones(payload, permitir_pasado=False):\n    \"\"\"Días que se piden → (fechas laborables, tramos [(inicio, n_dias)]). Un tramo = días laborables seguidos.\n    Días completos: no hay medios días. permitir_pasado: RH registra vacaciones de días que ya pasaron.\"\"\"\n    hoy = db.ahora().date()\n\n    def f(x):"
  ],
  [
   "        fechas = calendario_laboral.rango_laboral(ini, int(payload.dias))[0]\n    else:\n        raise HTTPException(status_code=400, detail=\"Elige el rango de fechas o los días que quieres.\")\n    if fechas[0] < hoy:\n        raise HTTPException(status_code=400, detail=f\"El {fechas[0].strftime('%d/%m/%Y')} ya pasó.\")\n    if len(fechas) > 60:\n        raise HTTPException(status_code=400, detail=\"Son demasiados días en una sola solicitud.\")",
   "        fechas = calendario_laboral.rango_laboral(ini, int(payload.dias))[0]\n    else:\n        raise HTTPException(status_code=400, detail=\"Elige el rango de fechas o los días que quieres.\")\n    if fechas[0] < hoy and not permitir_pasado:\n        raise HTTPException(status_code=400, detail=f\"El {fechas[0].strftime('%d/%m/%Y')} ya pasó.\")\n    if len(fechas) > 60:\n        raise HTTPException(status_code=400, detail=\"Son demasiados días en una sola solicitud.\")"
  ],
  [
   "        db.resolver_solicitud_vacaciones_microsip(solicitud_id, usuario[\"id\"], \"rechazada\", respuesta)\n        _avisar_vacaciones_resueltas(sol[\"usuario_id\"], \"rechazada\", sol[\"fecha_inicio\"], sol[\"dias\"] or 0, respuesta)\n        return {\"ok\": True, \"estado\": \"rechazada\"}\n    cfg = _config_escritura_o_error(usuario[\"empresa_id\"])\n    if not sol.get(\"numero_empleado\"):\n        raise HTTPException(status_code=400, detail=\"Esa persona no tiene número de empleado de Microsip.\")",
   "        db.resolver_solicitud_vacaciones_microsip(solicitud_id, usuario[\"id\"], \"rechazada\", respuesta)\n        _avisar_vacaciones_resueltas(sol[\"usuario_id\"], \"rechazada\", sol[\"fecha_inicio\"], sol[\"dias\"] or 0, respuesta)\n        return {\"ok\": True, \"estado\": \"rechazada\"}\n    r = _aprobar_vacacion_microsip(usuario, sol, respuesta)\n    _avisar_vacaciones_resueltas(sol[\"usuario_id\"], \"aprobada\", sol[\"fecha_inicio\"], sol[\"dias\"] or 0, respuesta)\n    return {\"ok\": True, \"estado\": \"aprobada\", \"microsip\": r}\n\n\ndef _aprobar_vacacion_microsip(usuario, sol, respuesta=None):\n    \"\"\"Registra la solicitud en Microsip y la deja aprobada (si Microsip no la acepta, queda pendiente con el error).\"\"\"\n    solicitud_id = sol[\"id\"]\n    cfg = _config_escritura_o_error(usuario[\"empresa_id\"])\n    if not sol.get(\"numero_empleado\"):\n        raise HTTPException(status_code=400, detail=\"Esa persona no tiene número de empleado de Microsip.\")"
  ],
  [
   "        raise HTTPException(status_code=400, detail=f\"No se pudo conectar con Microsip: {e}\")\n    db.resolver_solicitud_vacaciones_microsip(solicitud_id, usuario[\"id\"], \"aprobada\", respuesta, r.get(\"vacacion_id\"),\n                                              \"pruebas\" if cfg.get(\"_pruebas\") else \"real\")\n    _avisar_vacaciones_resueltas(sol[\"usuario_id\"], \"aprobada\", sol[\"fecha_inicio\"], sol[\"dias\"] or 0, respuesta)\n    return {\"ok\": True, \"estado\": \"aprobada\", \"microsip\": r}\n\n\nclass CancelarVacacionIn(BaseModel):",
   "        raise HTTPException(status_code=400, detail=f\"No se pudo conectar con Microsip: {e}\")\n    db.resolver_solicitud_vacaciones_microsip(solicitud_id, usuario[\"id\"], \"aprobada\", respuesta, r.get(\"vacacion_id\"),\n                                              \"pruebas\" if cfg.get(\"_pruebas\") else \"real\")\n    return r\n\n\nclass JustificarVacacionesIn(BaseModel):\n    usuario_id: int\n    desde: str\n    hasta: Optional[str] = None\n    motivo: Optional[str] = Field(default=None, max_length=300)\n\n\n@app.post(\"/api/rh/asistencia/justificar-vacaciones\")\ndef api_justificar_con_vacaciones_rh(payload: JustificarVacacionesIn, usuario: dict = Depends(requiere_datos_empleado_rh)):\n    \"\"\"✅ Justificar faltas → tipo Vacaciones (solo Mark Inc): la persona no subió sus vacaciones en la app.\n    RH las registra ya aprobadas: se descuentan de sus días y se registran en Microsip, como al aprobar una solicitud.\"\"\"\n    eid = usuario[\"empresa_id\"]\n    if not _nomina_microsip_aplica(eid):\n        raise HTTPException(status_code=400, detail=\"Esta empresa lleva RH sin Microsip.\")\n    persona = db.obtener_usuario_por_id(eid, payload.usuario_id)\n    if not persona:\n        raise HTTPException(status_code=404, detail=\"Persona no encontrada\")\n    if not persona.get(\"numero_empleado\"):\n        raise HTTPException(status_code=400, detail=\"Esa persona no tiene número de empleado de Microsip.\")\n    datos = type(\"P\", (), {\"fechas\": None, \"fecha_inicio\": payload.desde, \"fecha_fin\": payload.hasta or payload.desde, \"dias\": None})()\n    fechas, tramos = _dias_de_vacaciones(datos, permitir_pasado=True)\n    total = float(len(fechas))\n    if _vacaciones_manuales(eid):\n        sal = db.saldo_vacaciones_manual(eid, payload.usuario_id)\n        if sal[\"asignados\"] is None:\n            raise HTTPException(status_code=400, detail=\"RH todavía no le asigna sus días de vacaciones (Vacaciones → Días por empleado).\")\n        if total > sal[\"para_pedir\"] + 1e-6:\n            raise HTTPException(status_code=400, detail=f\"No le alcanzan los días: tiene {sal['para_pedir']:g} disponibles y son {total:g} día(s).\")\n    desc = _limpio(payload.motivo) or \"Registrada por RH (no la subió en la app)\"\n    hechas, errores = [], []\n    for i, (ini, n) in enumerate(tramos):\n        sid = db.crear_solicitud_vacaciones_microsip(eid, payload.usuario_id, ini, float(n), _texto_tramo(desc, i, len(tramos), ini, n))\n        sol = db.obtener_solicitud_vacaciones_microsip(eid, sid)\n        try:\n            _aprobar_vacacion_microsip(usuario, sol, \"Registrada por RH\")\n            hechas.append({\"inicio\": ini.isoformat(), \"dias\": n})\n        except HTTPException as e:\n            errores.append(f\"{ini.strftime('%d/%m/%Y')} ({n:g} día(s)): {e.detail}\")\n    if hechas:\n        _avisar_vacaciones_resueltas(payload.usuario_id, \"aprobada\", hechas[0][\"inicio\"], sum(h[\"dias\"] for h in hechas), \"Registrada por RH\")\n    if errores and not hechas:\n        raise HTTPException(status_code=400, detail=\"No se registraron: \" + \" · \".join(errores)\n                            + \". Quedaron pendientes en Vacaciones para reintentar.\")\n    return {\"ok\": True, \"dias\": sum(h[\"dias\"] for h in hechas), \"tramos\": hechas, \"errores\": errores,\n            \"saldo\": db.saldo_vacaciones_manual(eid, payload.usuario_id) if _vacaciones_manuales(eid) else None}\n\n\nclass CancelarVacacionIn(BaseModel):"
  ]
 ],
 "frontend/index.html": [
  [
   "}\n\n// ---- Justificar faltas (RH, a mano y rápido): incapacidad, accidente, permiso… con documento opcional ----\nconst TIPOS_JUSTIFICACION = ['Incapacidad (IMSS)', 'Accidente / enfermedad', 'Permiso', 'Asunto familiar', 'Sí vino (error del checador)', 'Otro'];\nlet JF = { personas: null, doc: null };\n",
   "}\n\n// ---- Justificar faltas (RH, a mano y rápido): incapacidad, accidente, permiso… con documento opcional ----\nconst JF_VACACIONES = 'Vacaciones';\nconst TIPOS_JUSTIFICACION = ['Incapacidad (IMSS)', 'Accidente / enfermedad', 'Permiso', 'Asunto familiar', 'Sí vino (error del checador)', 'Otro'];\nlet JF = { personas: null, doc: null };\n"
  ],
  [
   "    <div class=\"field\"><label>Persona</label>\n      ${usuarioId ? `<div style=\"font-weight:700;\">${escapeHtml(nombre || '')}</div><input type=\"hidden\" id=\"jfPersona\" value=\"${usuarioId}\">`\n        : `<input id=\"jfBuscar\" placeholder=\"Buscar por nombre o No…\" oninput=\"_jfFiltrar()\" autocomplete=\"off\">\n           <select id=\"jfPersona\" size=\"6\" style=\"margin-top:6px;\"><option value=\"\">Cargando…</option></select>`}\n    </div>\n    <div style=\"display:flex; gap:10px;\">\n      <div class=\"field\" style=\"flex:1;\"><label>Desde</label><input type=\"date\" id=\"qfDesde\" value=\"${fecha || hoy}\"></div>\n      <div class=\"field\" style=\"flex:1;\"><label>Hasta</label><input type=\"date\" id=\"qfHasta\" value=\"${fecha || hoy}\"></div>\n    </div>\n    <div class=\"field\"><label>Tipo</label>\n      <select id=\"jfTipo\">${TIPOS_JUSTIFICACION.map(t => `<option>${t}</option>`).join('')}</select></div>\n    <div class=\"field\"><label>Motivo / nota</label>\n      <input type=\"text\" id=\"qfMotivo\" maxlength=\"300\" placeholder=\"Ej. Accidente, reposo por indicación del IMSS · avisó su hermana\"></div>\n    <div class=\"field\"><label>Documento (opcional: foto o PDF del IMSS, receta…)</label>\n      <input type=\"file\" id=\"jfDoc\" accept=\"image/*,application/pdf\" onchange=\"_jfLeerDoc(this)\">\n      <div id=\"jfDocInfo\" style=\"font-size:11px; color:var(--muted); margin-top:4px;\"></div></div>\n    <div id=\"qfError\" class=\"error-msg\"></div>",
   "    <div class=\"field\"><label>Persona</label>\n      ${usuarioId ? `<div style=\"font-weight:700;\">${escapeHtml(nombre || '')}</div><input type=\"hidden\" id=\"jfPersona\" value=\"${usuarioId}\">`\n        : `<input id=\"jfBuscar\" placeholder=\"Buscar por nombre o No…\" oninput=\"_jfFiltrar()\" autocomplete=\"off\">\n           <select id=\"jfPersona\" size=\"6\" style=\"margin-top:6px;\" onchange=\"if (document.getElementById('jfTipo').value === JF_VACACIONES) _jfCambioTipo()\"><option value=\"\">Cargando…</option></select>`}\n    </div>\n    <div style=\"display:flex; gap:10px;\">\n      <div class=\"field\" style=\"flex:1;\"><label>Desde</label><input type=\"date\" id=\"qfDesde\" value=\"${fecha || hoy}\"></div>\n      <div class=\"field\" style=\"flex:1;\"><label>Hasta</label><input type=\"date\" id=\"qfHasta\" value=\"${fecha || hoy}\"></div>\n    </div>\n    <div class=\"field\"><label>Tipo</label>\n      <select id=\"jfTipo\" onchange=\"_jfCambioTipo()\">${TIPOS_JUSTIFICACION.map(t => `<option>${t}</option>`).join('')}\n        ${rhSinMicrosip() ? '' : `<option value=\"${JF_VACACIONES}\">🏖️ Vacaciones (se descuentan de sus días)</option>`}</select>\n      <div id=\"jfVacInfo\" style=\"display:none; font-size:12px; margin-top:6px; padding:8px 10px; border-radius:8px; background:rgba(40,160,80,.10);\"></div></div>\n    <div class=\"field\"><label>Motivo / nota</label>\n      <input type=\"text\" id=\"qfMotivo\" maxlength=\"300\" placeholder=\"Ej. Accidente, reposo por indicación del IMSS · avisó su hermana\"></div>\n    <div class=\"field\" id=\"jfDocCampo\"><label>Documento (opcional: foto o PDF del IMSS, receta…)</label>\n      <input type=\"file\" id=\"jfDoc\" accept=\"image/*,application/pdf\" onchange=\"_jfLeerDoc(this)\">\n      <div id=\"jfDocInfo\" style=\"font-size:11px; color:var(--muted); margin-top:4px;\"></div></div>\n    <div id=\"qfError\" class=\"error-msg\"></div>"
  ],
  [
   "    _jfFiltrar();\n    setTimeout(() => { const b = document.getElementById('jfBuscar'); if (b) b.focus(); }, 50);\n  } else setTimeout(() => { const m = document.getElementById('qfMotivo'); if (m) m.focus(); }, 50);\n}\n\nfunction _jfFiltrar() {",
   "    _jfFiltrar();\n    setTimeout(() => { const b = document.getElementById('jfBuscar'); if (b) b.focus(); }, 50);\n  } else setTimeout(() => { const m = document.getElementById('qfMotivo'); if (m) m.focus(); }, 50);\n}\n\n// Vacaciones: no solo justifica, se registran como vacaciones aprobadas (se descuentan y van a Microsip).\nasync function _jfCambioTipo() {\n  const vac = document.getElementById('jfTipo').value === JF_VACACIONES;\n  const info = document.getElementById('jfVacInfo');\n  document.getElementById('jfDocCampo').style.display = vac ? 'none' : '';\n  info.style.display = vac ? '' : 'none';\n  if (!vac) return;\n  const uid = Number(document.getElementById('jfPersona').value || 0);\n  info.innerHTML = '🏖️ Se registran como <b>vacaciones aprobadas por RH</b>: se descuentan de sus días disponibles y se registran en Microsip (sin domingos ni festivos).'\n    + (uid ? ' <span id=\"jfSaldo\">Consultando sus días…</span>' : ' Elige primero a la persona para ver sus días.');\n  if (!uid) return;\n  try {\n    const r = await api(`/api/rh/empleado/${uid}/vacaciones-dias`);\n    const sal = r.saldo || {};\n    document.getElementById('jfSaldo').innerHTML = sal.asignados == null ? '<br>⚠️ RH todavía no le asigna sus días de vacaciones.'\n      : `<br>Tiene <b>${Number(sal.para_pedir ?? sal.disponibles ?? 0)}</b> día(s) disponibles.`;\n  } catch (_) { const x = document.getElementById('jfSaldo'); if (x) x.textContent = ''; }\n}\n\nfunction _jfFiltrar() {"
  ],
  [
   "  if (!usuarioId) return err('Elige a la persona.');\n  if (!desde) return err('Elige la fecha.');\n  if (hasta && hasta < desde) return err('\"Hasta\" no puede ser antes de \"Desde\".');\n  await conBloqueoDeBoton(btn, async () => {\n    try {\n      await api('/api/rh/asistencia/quitar-falta', { method: 'POST', body: JSON.stringify({ usuario_id: usuarioId, desde, hasta: hasta || desde,",
   "  if (!usuarioId) return err('Elige a la persona.');\n  if (!desde) return err('Elige la fecha.');\n  if (hasta && hasta < desde) return err('\"Hasta\" no puede ser antes de \"Desde\".');\n  if (tipo === JF_VACACIONES) {\n    if (!confirm('¿Registrar esos días como vacaciones? Se descuentan de sus días disponibles y se registran en Microsip.')) return;\n    return conBloqueoDeBoton(btn, async () => {\n      try {\n        const r = await api('/api/rh/asistencia/justificar-vacaciones', { method: 'POST', body: JSON.stringify({ usuario_id: usuarioId, desde, hasta: hasta || desde,\n          motivo: document.getElementById('qfMotivo').value.trim() || null }) });\n        cerrarModal();\n        alert(`🏖️ Listo: ${r.dias} día(s) de vacaciones registrados.` + (r.saldo ? `\\nLe quedan ${r.saldo.para_pedir ?? r.saldo.disponibles} día(s).` : '')\n          + (r.errores && r.errores.length ? `\\n\\n⚠️ Estos no se pudieron registrar en Microsip (quedaron pendientes en Vacaciones):\\n${r.errores.join('\\n')}` : ''));\n        _ausRefrescar();\n      } catch (e) { err(e.message); }\n    });\n  }\n  await conBloqueoDeBoton(btn, async () => {\n    try {\n      await api('/api/rh/asistencia/quitar-falta', { method: 'POST', body: JSON.stringify({ usuario_id: usuarioId, desde, hasta: hasta || desde,"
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
