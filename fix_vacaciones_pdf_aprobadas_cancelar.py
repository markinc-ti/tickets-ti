# -*- coding: utf-8 -*-
"""Vacaciones: el PDF solo cuando RH aprobo; la persona cancela las pendientes y las aprobadas que no han empezado (se borran de Microsip y se avisa a RH)."""
import os, sys

NOMBRE = 'fix_vacaciones_pdf_aprobadas_cancelar.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/app.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "    return {\"id\": ids[0], \"ids\": ids, \"dias\": total, \"tramos\": len(tramos), \"estado\": \"pendiente\", \"tipo\": \"microsip\"}\n\n\n@app.post(\"/api/mis-vacaciones/solicitudes/{solicitud_id}/cancelar\")\ndef api_cancelar_mi_solicitud_vacaciones(solicitud_id: int, usuario: dict = Depends(requiere_empresa)):\n    if db.empleado_prueba_activo_de_usuario(usuario[\"empresa_id\"], usuario[\"id\"]):\n        if not db.cancelar_vacacion_prueba_usuario(solicitud_id, usuario[\"id\"]):\n            raise HTTPException(status_code=400, detail=\"Solo puedes cancelar tus solicitudes que siguen pendientes.\")\n        return {\"ok\": True}\n    if not db.cancelar_solicitud_vacaciones_microsip(solicitud_id, usuario[\"id\"]):\n        raise HTTPException(status_code=400, detail=\"Solo puedes cancelar tus solicitudes que siguen pendientes.\")\n    return {\"ok\": True}\n\n\nclass ResolverVacacionPruebaIn(BaseModel):",
   "    return {\"id\": ids[0], \"ids\": ids, \"dias\": total, \"tramos\": len(tramos), \"estado\": \"pendiente\", \"tipo\": \"microsip\"}\n\n\nclass CancelarMiVacacionIn(BaseModel):\n    motivo: Optional[str] = Field(default=None, max_length=500)\n\n\ndef _tipo_mis_vacaciones(empresa_id, usuario_id):\n    \"\"\"Por qué vía van las vacaciones de esta persona: prueba, ajuste o microsip.\"\"\"\n    if db.empleado_prueba_activo_de_usuario(empresa_id, usuario_id):\n        return \"prueba\"\n    persona = db.obtener_usuario_por_id(empresa_id, usuario_id) or {}\n    return \"ajuste\" if persona.get(\"fecha_ingreso_ajustada\") else \"microsip\"\n\n\ndef _config_escritura_de_base(empresa_id, base):\n    \"\"\"Conexión de escritura a la base donde quedó la vacación (real o pruebas), sin\n    importar en qué base esté quien hace la petición.\"\"\"\n    if base not in (\"real\", \"pruebas\"):\n        return _config_escritura_o_error(empresa_id)\n    tok = db.MICROSIP_CTX.set(None)\n    try:\n        cfg = _config_escritura_o_error(empresa_id)\n    finally:\n        db.MICROSIP_CTX.reset(tok)\n    if base == \"pruebas\":\n        p = db.config_microsip_pruebas(empresa_id, cfg)\n        if not p:\n            raise HTTPException(status_code=400, detail=\"Se registró en la base de pruebas, que ya no está configurada. Pídele a RH que la cancele.\")\n        p[\"_pruebas\"] = True\n        return p\n    return cfg\n\n\ndef _avisar_rh_vacacion_cancelada_por_persona(usuario, fecha_inicio, dias, motivo, estaba):\n    try:\n        avisos.avisar_seguro(db.ids_usuarios_con_permiso(usuario[\"empresa_id\"], \"acceso_datos_empleado_rh\", incluir_admin=False),\n                             \"🏖️ Vacaciones canceladas\",\n                             (f\"{usuario.get('nombre', '')} canceló sus vacaciones {'ya aprobadas' if estaba == 'aprobada' else 'pendientes'}: \"\n                              f\"{float(dias or 0):g} día(s) desde el {str(fecha_inicio)[:10]}\" + (f\". Motivo: {motivo}\" if motivo else \"\"))[:300],\n                             modulo=\"rh\", extra={\"pantalla\": \"vacaciones_rh\"}, excluir=[usuario[\"id\"]])\n    except Exception as e:\n        print(f\"[avisos] vacación cancelada por la persona: {e}\")\n\n\n@app.post(\"/api/mis-vacaciones/solicitudes/{solicitud_id}/cancelar\")\ndef api_cancelar_mi_solicitud_vacaciones(solicitud_id: int, payload: Optional[CancelarMiVacacionIn] = None,\n                                        usuario: dict = Depends(requiere_empresa)):\n    \"\"\"La persona cancela sus vacaciones: las pendientes siempre, y las aprobadas mientras no\n    hayan empezado (si estaban en Microsip, se borran de allá y los días regresan). Se avisa a RH.\"\"\"\n    eid, yo = usuario[\"empresa_id\"], usuario[\"id\"]\n    motivo = ((payload.motivo if payload else None) or \"\").strip() or None\n    tipo = _tipo_mis_vacaciones(eid, yo)\n    hoy = db.ahora().date().isoformat()\n    if tipo == \"prueba\":\n        v = db.obtener_vacacion_prueba(eid, solicitud_id)\n        if not v or v.get(\"usuario_id\") != yo:\n            raise HTTPException(status_code=404, detail=\"Solicitud no encontrada\")\n        if v.get(\"solicitado_por_id\") != yo:\n            raise HTTPException(status_code=400, detail=\"Esta la capturó RH: pídele a RH que la cancele.\")\n    elif tipo == \"ajuste\":\n        v = db.obtener_vacacion_ajuste_usuario(solicitud_id)\n        if not v or v.get(\"usuario_id\") != yo:\n            raise HTTPException(status_code=404, detail=\"Solicitud no encontrada\")\n    else:\n        v = db.obtener_solicitud_vacaciones_microsip(eid, solicitud_id)\n        if not v or v.get(\"usuario_id\") != yo:\n            raise HTTPException(status_code=404, detail=\"Solicitud no encontrada\")\n    estado = v.get(\"estado\")\n    if estado not in (\"pendiente\", \"aprobada\"):\n        raise HTTPException(status_code=400, detail=\"Solo puedes cancelar vacaciones pendientes o aprobadas.\")\n    if estado == \"aprobada\" and str(v.get(\"fecha_inicio\") or \"\")[:10] <= hoy:\n        raise HTTPException(status_code=400, detail=\"Estas vacaciones ya empezaron o ya pasaron: pídele a RH que las cancele.\")\n\n    resultado = None\n    if tipo == \"microsip\" and estado == \"aprobada\" and v.get(\"microsip_vacacion_id\"):\n        cfg = _config_escritura_de_base(eid, v.get(\"microsip_base\"))\n        try:\n            resultado = microsip_vacaciones.cancelar_vacacion(cfg, numero_empleado=v.get(\"numero_empleado\"),\n                                                              vacacion_id=v[\"microsip_vacacion_id\"], dias=v[\"dias\"] or 0,\n                                                              usuario=cfg.get(\"rh_vac_microsip_usuario\"))\n        except microsip_escritura.ErrorMicrosip as e:\n            if \"ya no existe en Microsip\" in str(e):\n                resultado = {\"ya_no_existia\": True}\n            else:\n                raise HTTPException(status_code=400, detail=f\"Microsip no dejó cancelarla — {e}\")\n        except HTTPException:\n            raise\n        except Exception as e:\n            raise HTTPException(status_code=400, detail=f\"No se pudo conectar con Microsip: {e}\")\n\n    if tipo == \"prueba\":\n        ok = db.resolver_vacacion_prueba(solicitud_id, yo, \"cancelada\",\n                                         f\"Cancelada por la persona{': ' + motivo if motivo else ''}\", estados_desde=(estado,))\n    else:\n        ok = db.cancelar_vacacion_por_persona(tipo, solicitud_id, yo, motivo, estados=(estado,))\n    if not ok:\n        raise HTTPException(status_code=409, detail=\"Esta solicitud ya cambió; recarga la pantalla.\")\n    _avisar_rh_vacacion_cancelada_por_persona(usuario, v.get(\"fecha_inicio\"), v.get(\"dias\"), motivo, estado)\n    return {\"ok\": True, \"estaba\": estado, \"microsip\": resultado}\n\n\nclass ResolverVacacionPruebaIn(BaseModel):"
  ],
  [
   "def api_pdf_mi_solicitud_vacaciones(solicitud_id: int, usuario: dict = Depends(requiere_empresa)):\n    \"\"\"El formato de MI solicitud: busca en la vía que me toca (prueba, ajuste o Microsip).\"\"\"\n    eid = usuario[\"empresa_id\"]\n    persona = db.obtener_usuario_por_id(eid, usuario[\"id\"]) or {}\n    if db.empleado_prueba_activo_de_usuario(eid, usuario[\"id\"]):\n        tipo = \"prueba\"\n    elif persona.get(\"fecha_ingreso_ajustada\"):\n        tipo = \"ajuste\"\n    else:\n        tipo = \"microsip\"\n    v = _vacacion_para_pdf(eid, tipo, solicitud_id)\n    if not v or v.get(\"usuario_id\") != usuario[\"id\"]:\n        raise HTTPException(status_code=404, detail=\"Solicitud no encontrada\")\n    return _pdf_vacacion(eid, tipo, v)\n\n",
   "def api_pdf_mi_solicitud_vacaciones(solicitud_id: int, usuario: dict = Depends(requiere_empresa)):\n    \"\"\"El formato de MI solicitud: busca en la vía que me toca (prueba, ajuste o Microsip).\"\"\"\n    eid = usuario[\"empresa_id\"]\n    tipo = _tipo_mis_vacaciones(eid, usuario[\"id\"])\n    v = _vacacion_para_pdf(eid, tipo, solicitud_id)\n    if not v or v.get(\"usuario_id\") != usuario[\"id\"]:\n        raise HTTPException(status_code=404, detail=\"Solicitud no encontrada\")\n    if v.get(\"estado\") != \"aprobada\":\n        raise HTTPException(status_code=400, detail=\"El formato se puede enviar hasta que RH apruebe tus vacaciones.\")\n    return _pdf_vacacion(eid, tipo, v)\n\n"
  ]
 ],
 "backend/db.py": [
  [
   "    return ok\n\n\ndef cancelar_solicitud_vacaciones_microsip(solicitud_id, usuario_id):\n    conn = get_connection()\n    cur = conn.cursor()",
   "    return ok\n\n\ndef cancelar_vacacion_por_persona(tabla, registro_id, usuario_id, motivo, estados=(\"pendiente\",)):\n    \"\"\"La persona cancela SUS vacaciones. tabla: 'microsip' | 'ajuste'. Queda quién y por qué,\n    igual que cuando cancela RH (estado_antes_cancelar, cancelada_por_id, motivo_cancelacion).\"\"\"\n    nombre = \"vacaciones_microsip_solicitudes\" if tabla == \"microsip\" else \"vacaciones_ajuste_usuario\"\n    texto = f\"Cancelada por la persona{': ' + motivo if motivo else ''}\"\n    conn = get_connection()\n    cur = conn.cursor()\n    cur.execute(f\"\"\"UPDATE {nombre} SET estado_antes_cancelar = estado, estado = 'cancelada', cancelada_por_id = %s,\n                           cancelada_en = %s, motivo_cancelacion = %s, respuesta_admin = %s\n                    WHERE id = %s AND usuario_id = %s AND estado IN ({','.join(['%s'] * len(estados))})\"\"\",\n                (usuario_id, ahora().isoformat(timespec=\"seconds\"), motivo or \"Cancelada por la persona\", texto,\n                 registro_id, usuario_id, *estados))\n    ok = cur.rowcount > 0\n    conn.commit()\n    cur.close(); conn.close()\n    return ok\n\n\ndef cancelar_solicitud_vacaciones_microsip(solicitud_id, usuario_id):\n    conn = get_connection()\n    cur = conn.cursor()"
  ]
 ],
 "frontend/index.html": [
  [
   "    const sa = datos.saldo_ajustado;\n    const s = sa || datos.saldo;\n    const esPrueba = datos.tipo === 'prueba';\n    const pdfMio = r => `<button class=\"secondary\" style=\"padding:3px 8px; font-size:11px;\" title=\"Formato PDF media carta\" onclick=\"descargarFormatoSolicitud('/api/mis-vacaciones/solicitudes/${r.id}/pdf', 'Vacaciones_${r.fecha_inicio}', this)\">📄 PDF</button>`;\n    document.getElementById('modalContent').innerHTML = `\n      <button class=\"close-btn\" onclick=\"cerrarModal()\">cerrar</button>\n      <h2>🏖️ Mis vacaciones</h2>\n      ${nuevaId ? `<div class=\"card\" style=\"background:rgba(26,127,55,0.1); margin:8px 0; display:flex; gap:10px; align-items:center; flex-wrap:wrap;\">\n        <div style=\"flex:1; min-width:180px; font-size:13px;\"><b>✅ Solicitud enviada.</b> Baja el formato en PDF para compartirlo (no lleva el motivo).</div>\n        <button class=\"primary\" onclick=\"descargarFormatoSolicitud('/api/mis-vacaciones/solicitudes/${nuevaId}/pdf', 'Vacaciones_${nuevaId}', this)\">📄 Descargar PDF</button></div>` : ''}\n      ${sa ? `<p style=\"font-size:11px; color:var(--muted);\">${rhSinMicrosip() ? 'Calculadas por ley con tu fecha de ingreso.' : 'Tu antigüedad se corrigió en esta app — estos números ya son los correctos, no los de Microsip.'}</p>` : ''}\n      <div style=\"display:flex; gap:16px; flex-wrap:wrap; margin:10px 0;\">\n        <div class=\"card\" style=\"flex:1; min-width:120px; text-align:center;\">",
   "    const sa = datos.saldo_ajustado;\n    const s = sa || datos.saldo;\n    const esPrueba = datos.tipo === 'prueba';\n    // El formato PDF solo cuando RH ya aprobó; cancelar: pendientes, o aprobadas que todavía no empiezan.\n    const pdfMio = r => r.estado === 'aprobada' ? `<button class=\"secondary\" style=\"padding:3px 8px; font-size:11px;\" title=\"Formato PDF media carta\" onclick=\"descargarFormatoSolicitud('/api/mis-vacaciones/solicitudes/${r.id}/pdf', 'Vacaciones_${r.fecha_inicio}', this)\">📄 PDF</button>` : '';\n    const hoyMv = new Date().toLocaleDateString('sv-SE');\n    const cancelarMio = r => (r.pedida_por_mi !== false && (r.estado === 'pendiente' || (r.estado === 'aprobada' && String(r.fecha_inicio).slice(0, 10) > hoyMv)))\n      ? `<button class=\"secondary\" style=\"padding:3px 8px; font-size:11px;\" onclick=\"cancelarMiSolicitudVacacionesUI(${r.id}, this, '${r.estado}')\">Cancelar</button>` : '';\n    document.getElementById('modalContent').innerHTML = `\n      <button class=\"close-btn\" onclick=\"cerrarModal()\">cerrar</button>\n      <h2>🏖️ Mis vacaciones</h2>\n      ${nuevaId ? `<div class=\"card\" style=\"background:rgba(26,127,55,0.1); margin:8px 0; font-size:13px;\">\n        <b>✅ Solicitud enviada.</b> Cuando RH la apruebe podrás bajar el formato en PDF para compartirlo.</div>` : ''}\n      ${sa ? `<p style=\"font-size:11px; color:var(--muted);\">${rhSinMicrosip() ? 'Calculadas por ley con tu fecha de ingreso.' : 'Tu antigüedad se corrigió en esta app — estos números ya son los correctos, no los de Microsip.'}</p>` : ''}\n      <div style=\"display:flex; gap:16px; flex-wrap:wrap; margin:10px 0;\">\n        <div class=\"card\" style=\"flex:1; min-width:120px; text-align:center;\">"
  ],
  [
   "          <label style=\"font-family:'JetBrains Mono',monospace; font-size:11px; color:var(--muted); text-transform:uppercase; display:block; margin-top:16px;\">Ya pedidas desde la app</label>\n          <table class=\"users\">\n            <thead><tr><th>Fecha</th><th>Días</th><th>Nota</th><th>Estado</th><th></th></tr></thead>\n            <tbody>${sa.registros_app.map(r => `<tr><td>${r.fecha_inicio}</td><td>${r.dias}</td><td>${r.descripcion ? escapeHtml(r.descripcion) : '—'}</td><td>${{pendiente:'⏳ Pendiente', aprobada:'✅ Aprobada', rechazada:'❌ Rechazada'}[r.estado] || escapeHtml(r.estado)}</td><td>${pdfMio(r)}</td></tr>`).join('')}</tbody>\n          </table>\n        ` : ''}\n      ` : `",
   "          <label style=\"font-family:'JetBrains Mono',monospace; font-size:11px; color:var(--muted); text-transform:uppercase; display:block; margin-top:16px;\">Ya pedidas desde la app</label>\n          <table class=\"users\">\n            <thead><tr><th>Fecha</th><th>Días</th><th>Nota</th><th>Estado</th><th></th></tr></thead>\n            <tbody>${sa.registros_app.map(r => `<tr><td>${r.fecha_inicio}</td><td>${r.dias}</td><td>${r.descripcion ? escapeHtml(r.descripcion) : '—'}</td><td>${{pendiente:'⏳ Pendiente', aprobada:'✅ Aprobada', rechazada:'❌ Rechazada', cancelada:'Cancelada'}[r.estado] || escapeHtml(r.estado)}</td><td style=\"display:flex; gap:4px;\">${cancelarMio(r)}${pdfMio(r)}</td></tr>`).join('')}</tbody>\n          </table>\n        ` : ''}\n      ` : `"
  ],
  [
   "          <label style=\"font-family:'JetBrains Mono',monospace; font-size:11px; color:var(--muted); text-transform:uppercase; display:block; margin-top:16px;\">Mis solicitudes</label>\n          <table class=\"users\">\n            <thead><tr><th>Desde</th><th>Días</th><th>Nota</th><th>Estado</th><th></th></tr></thead>\n            <tbody>${datos.solicitudes.map(r => `<tr><td>${r.fecha_inicio}${r.fecha_regreso ? `<div style=\"font-size:10px; color:var(--muted);\">al ${r.fecha_fin} · regresas ${r.fecha_regreso}</div>` : ''}</td><td>${r.dias}</td><td>${r.descripcion ? escapeHtml(r.descripcion) : '—'}${r.respuesta_admin ? `<div style=\"font-size:11px; color:var(--muted);\">RH: ${escapeHtml(r.respuesta_admin)}</div>` : ''}</td><td>${{pendiente:'⏳ Pendiente', aprobada:'✅ Aprobada', rechazada:'❌ Rechazada', cancelada:'Cancelada'}[r.estado] || escapeHtml(r.estado)}</td><td style=\"display:flex; gap:4px;\">${r.estado === 'pendiente' && r.pedida_por_mi !== false ? `<button class=\"secondary\" style=\"padding:3px 8px; font-size:11px;\" onclick=\"cancelarMiSolicitudVacacionesUI(${r.id}, this)\">Cancelar</button>` : ''}${r.estado !== 'cancelada' ? pdfMio(r) : ''}</td></tr>`).join('')}</tbody>\n          </table>` : ''}\n      `}\n    `;",
   "          <label style=\"font-family:'JetBrains Mono',monospace; font-size:11px; color:var(--muted); text-transform:uppercase; display:block; margin-top:16px;\">Mis solicitudes</label>\n          <table class=\"users\">\n            <thead><tr><th>Desde</th><th>Días</th><th>Nota</th><th>Estado</th><th></th></tr></thead>\n            <tbody>${datos.solicitudes.map(r => `<tr><td>${r.fecha_inicio}${r.fecha_regreso ? `<div style=\"font-size:10px; color:var(--muted);\">al ${r.fecha_fin} · regresas ${r.fecha_regreso}</div>` : ''}</td><td>${r.dias}</td><td>${r.descripcion ? escapeHtml(r.descripcion) : '—'}${r.respuesta_admin ? `<div style=\"font-size:11px; color:var(--muted);\">RH: ${escapeHtml(r.respuesta_admin)}</div>` : ''}</td><td>${{pendiente:'⏳ Pendiente', aprobada:'✅ Aprobada', rechazada:'❌ Rechazada', cancelada:'Cancelada'}[r.estado] || escapeHtml(r.estado)}</td><td style=\"display:flex; gap:4px;\">${cancelarMio(r)}${pdfMio(r)}</td></tr>`).join('')}</tbody>\n          </table>` : ''}\n      `}\n    `;"
  ],
  [
   "  }, 250);\n}\n\nasync function cancelarMiSolicitudVacacionesUI(id, btn) {\n  if (!confirm('¿Cancelar esta solicitud de vacaciones?')) return;\n  await conBloqueoDeBoton(btn, async () => {\n    try { await api(`/api/mis-vacaciones/solicitudes/${id}/cancelar`, { method: 'POST' }); } catch (e) { alert(e.message); }\n    await abrirMisVacaciones();\n  });\n}",
   "  }, 250);\n}\n\nasync function cancelarMiSolicitudVacacionesUI(id, btn, estado) {\n  let motivo = null;\n  if (estado === 'aprobada') {\n    motivo = prompt('Estas vacaciones ya están aprobadas. Al cancelarlas se quitan de Microsip, tus días regresan y se le avisa a RH.\\n\\nMotivo (opcional):', '');\n    if (motivo === null) return;\n  } else if (!confirm('¿Cancelar esta solicitud de vacaciones?')) return;\n  await conBloqueoDeBoton(btn, async () => {\n    try {\n      await api(`/api/mis-vacaciones/solicitudes/${id}/cancelar`, { method: 'POST', body: JSON.stringify({ motivo: (motivo || '').trim() || null }) });\n    } catch (e) { alert(e.message); }\n    await abrirMisVacaciones();\n  });\n}"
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
