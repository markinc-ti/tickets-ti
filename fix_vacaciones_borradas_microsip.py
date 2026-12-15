# -*- coding: utf-8 -*-
"""Si alguien borra en Microsip una vacación que se aprobó desde la app, la app la marca como cancelada sola."""
import os, sys

NOMBRE = 'fix_vacaciones_borradas_microsip.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/app.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "        periodos = microsip.obtener_periodos_vacacionales_empleado(config, empleado_ms[\"empleado_id\"])\n        dias_consumidos = sum(p[\"dias_consumidos\"] for p in periodos)\n        disponibles = _dias_vigentes_microsip(periodos)\n        solicitudes = db.listar_solicitudes_vacaciones_microsip(usuario[\"empresa_id\"], usuario[\"id\"])\n        pendientes = sum(s[\"dias\"] or 0 for s in solicitudes if s[\"estado\"] == \"pendiente\")\n        return {",
   "        periodos = microsip.obtener_periodos_vacacionales_empleado(config, empleado_ms[\"empleado_id\"])\n        dias_consumidos = sum(p[\"dias_consumidos\"] for p in periodos)\n        disponibles = _dias_vigentes_microsip(periodos)\n        _sincronizar_vacaciones_borradas_microsip(usuario[\"empresa_id\"], usuario[\"id\"])\n        solicitudes = db.listar_solicitudes_vacaciones_microsip(usuario[\"empresa_id\"], usuario[\"id\"])\n        pendientes = sum(s[\"dias\"] or 0 for s in solicitudes if s[\"estado\"] == \"pendiente\")\n        return {"
  ],
  [
   "                          firma_jefe=i.get(\"firma_encargado_base64\"), firma_jefe_nombre=jefe.get(\"nombre_completo\"))\n\n\n@app.get(\"/api/rh/vacaciones-microsip\")\ndef api_listar_vacaciones_microsip_rh(estado: Optional[str] = \"pendiente\", usuario: dict = Depends(requiere_datos_empleado_rh)):\n    return db.listar_solicitudes_vacaciones_microsip(usuario[\"empresa_id\"], None, None if estado in (None, \"\", \"todas\") else estado)\n\n",
   "                          firma_jefe=i.get(\"firma_encargado_base64\"), firma_jefe_nombre=jefe.get(\"nombre_completo\"))\n\n\n_ULTIMA_REVISION_VAC_MS = {}   # (empresa_id, usuario_id) -> time.monotonic() de la última revisión\n\n\ndef _sincronizar_vacaciones_borradas_microsip(empresa_id, usuario_id=None):\n    \"\"\"Si alguien borró en Microsip una vacación que se aprobó desde la app, aquí también queda cancelada\n    (antes seguía diciendo \"aprobada\"). Solo revisa las aprobadas de los últimos 4 meses, cada minuto como\n    máximo. Si una vacación se aprobó antes de guardar en qué base quedó (real/pruebas), se cancela solo si\n    no está en NINGUNA de las dos. Si Microsip no responde, no se toca nada.\"\"\"\n    import time\n    try:\n        clave = (empresa_id, usuario_id)\n        if time.monotonic() - _ULTIMA_REVISION_VAC_MS.get(clave, -1e9) < 60:\n            return 0\n        _ULTIMA_REVISION_VAC_MS[clave] = time.monotonic()\n        desde = (date.today() - timedelta(days=120)).isoformat()\n        sols = [s for s in db.listar_solicitudes_vacaciones_microsip(empresa_id, usuario_id, \"aprobada\")\n                if s.get(\"microsip_vacacion_id\") and (s.get(\"fecha_inicio\") or \"\") >= desde]\n        if not sols:\n            return 0\n        real = db.obtener_config_microsip(empresa_id, real=True)\n        if not real or not real.get(\"microsip_host\"):\n            return 0\n        bases = {\"real\": real}\n        pruebas = db.config_microsip_pruebas(empresa_id, real)\n        if pruebas:\n            bases[\"pruebas\"] = pruebas\n        ids = [s[\"microsip_vacacion_id\"] for s in sols]\n        existen = {}\n        for nombre, cfg in bases.items():\n            try:\n                existen[nombre] = microsip.vacaciones_existentes(cfg, ids)\n            except Exception as e:\n                print(f\"[vacaciones] no pude revisar la base {nombre} de Microsip: {e}\")\n        canceladas = 0\n        for s in sols:\n            revisar = [s[\"microsip_base\"]] if s.get(\"microsip_base\") in (\"real\", \"pruebas\") else list(bases)\n            if any(b not in existen for b in revisar):\n                continue   # alguna base no respondió: mejor no tocarla\n            if any(int(s[\"microsip_vacacion_id\"]) in existen[b] for b in revisar):\n                continue\n            if db.cancelar_vacacion_borrada_en_microsip(s[\"id\"]):\n                canceladas += 1\n                _avisar_vacacion_cancelada(s[\"usuario_id\"], s[\"fecha_inicio\"], s[\"dias\"], db.TEXTO_VAC_BORRADA_MICROSIP)\n        return canceladas\n    except Exception as e:\n        print(f\"[vacaciones] revisión de borradas en Microsip: {e}\")\n        return 0\n\n\n@app.get(\"/api/rh/vacaciones-microsip\")\ndef api_listar_vacaciones_microsip_rh(estado: Optional[str] = \"pendiente\", usuario: dict = Depends(requiere_datos_empleado_rh)):\n    if estado != \"pendiente\":\n        _sincronizar_vacaciones_borradas_microsip(usuario[\"empresa_id\"])\n    return db.listar_solicitudes_vacaciones_microsip(usuario[\"empresa_id\"], None, None if estado in (None, \"\", \"todas\") else estado)\n\n"
  ],
  [
   "    except Exception as e:\n        db.marcar_error_solicitud_vacaciones_microsip(solicitud_id, str(e))\n        raise HTTPException(status_code=400, detail=f\"No se pudo conectar con Microsip: {e}\")\n    db.resolver_solicitud_vacaciones_microsip(solicitud_id, usuario[\"id\"], \"aprobada\", respuesta, r.get(\"vacacion_id\"))\n    _avisar_vacaciones_resueltas(sol[\"usuario_id\"], \"aprobada\", sol[\"fecha_inicio\"], sol[\"dias\"] or 0, respuesta)\n    return {\"ok\": True, \"estado\": \"aprobada\", \"microsip\": r}\n",
   "    except Exception as e:\n        db.marcar_error_solicitud_vacaciones_microsip(solicitud_id, str(e))\n        raise HTTPException(status_code=400, detail=f\"No se pudo conectar con Microsip: {e}\")\n    db.resolver_solicitud_vacaciones_microsip(solicitud_id, usuario[\"id\"], \"aprobada\", respuesta, r.get(\"vacacion_id\"),\n                                              \"pruebas\" if cfg.get(\"_pruebas\") else \"real\")\n    _avisar_vacaciones_resueltas(sol[\"usuario_id\"], \"aprobada\", sol[\"fecha_inicio\"], sol[\"dias\"] or 0, respuesta)\n    return {\"ok\": True, \"estado\": \"aprobada\", \"microsip\": r}\n"
  ],
  [
   "    resultado = None\n    if sol[\"estado\"] == \"aprobada\" and sol.get(\"microsip_vacacion_id\") and not payload.solo_en_app:\n        cfg = _config_escritura_o_error(usuario[\"empresa_id\"])\n        try:\n            resultado = microsip_vacaciones.cancelar_vacacion(cfg, numero_empleado=sol.get(\"numero_empleado\"),\n                                                              vacacion_id=sol[\"microsip_vacacion_id\"], dias=sol[\"dias\"] or 0,\n                                                              usuario=cfg.get(\"rh_vac_microsip_usuario\"))\n        except microsip_escritura.ErrorMicrosip as e:\n            raise HTTPException(status_code=400, detail=f\"Microsip no dejó cancelarla — {e}\")\n        except Exception as e:\n            raise HTTPException(status_code=400, detail=f\"No se pudo conectar con Microsip: {e}\")\n    if not db.cancelar_vacacion_por_rh(\"microsip\", solicitud_id, usuario[\"id\"], motivo):",
   "    resultado = None\n    if sol[\"estado\"] == \"aprobada\" and sol.get(\"microsip_vacacion_id\") and not payload.solo_en_app:\n        cfg = _config_escritura_o_error(usuario[\"empresa_id\"])\n        base_actual = \"pruebas\" if cfg.get(\"_pruebas\") else \"real\"\n        if sol.get(\"microsip_base\") in (\"real\", \"pruebas\") and sol[\"microsip_base\"] != base_actual:\n            raise HTTPException(status_code=400, detail=(\n                f\"Esta vacación se registró en la base {'de PRUEBAS' if sol['microsip_base'] == 'pruebas' else 'REAL'} de Microsip \"\n                f\"y tú estás usando la {'de PRUEBAS' if base_actual == 'pruebas' else 'REAL'}. Cámbiate de base para cancelarla.\"))\n        try:\n            resultado = microsip_vacaciones.cancelar_vacacion(cfg, numero_empleado=sol.get(\"numero_empleado\"),\n                                                              vacacion_id=sol[\"microsip_vacacion_id\"], dias=sol[\"dias\"] or 0,\n                                                              usuario=cfg.get(\"rh_vac_microsip_usuario\"))\n        except microsip_escritura.ErrorMicrosip as e:\n            if \"ya no existe en Microsip\" in str(e) and sol.get(\"microsip_base\") == base_actual:\n                resultado = {\"ya_no_existia\": True, \"regresados_por_microsip\": 0, \"regresados_por_app\": 0}\n            else:\n                raise HTTPException(status_code=400, detail=f\"Microsip no dejó cancelarla — {e}\")\n        except Exception as e:\n            raise HTTPException(status_code=400, detail=f\"No se pudo conectar con Microsip: {e}\")\n    if not db.cancelar_vacacion_por_rh(\"microsip\", solicitud_id, usuario[\"id\"], motivo):"
  ]
 ],
 "backend/db.py": [
  [
   "        ALTER TABLE vacaciones_microsip_solicitudes ADD COLUMN IF NOT EXISTS cancelada_en TEXT;\n        ALTER TABLE vacaciones_microsip_solicitudes ADD COLUMN IF NOT EXISTS motivo_cancelacion TEXT;\n        ALTER TABLE vacaciones_microsip_solicitudes ADD COLUMN IF NOT EXISTS estado_antes_cancelar TEXT;\n        ALTER TABLE vacaciones_ajuste_usuario ADD COLUMN IF NOT EXISTS cancelada_por_id INTEGER REFERENCES users(id);\n        ALTER TABLE vacaciones_ajuste_usuario ADD COLUMN IF NOT EXISTS cancelada_en TEXT;\n        ALTER TABLE vacaciones_ajuste_usuario ADD COLUMN IF NOT EXISTS motivo_cancelacion TEXT;",
   "        ALTER TABLE vacaciones_microsip_solicitudes ADD COLUMN IF NOT EXISTS cancelada_en TEXT;\n        ALTER TABLE vacaciones_microsip_solicitudes ADD COLUMN IF NOT EXISTS motivo_cancelacion TEXT;\n        ALTER TABLE vacaciones_microsip_solicitudes ADD COLUMN IF NOT EXISTS estado_antes_cancelar TEXT;\n        -- En qué base de Microsip se registró al aprobarla ('real' | 'pruebas'); NULL = antes del 2 dic 2026.\n        ALTER TABLE vacaciones_microsip_solicitudes ADD COLUMN IF NOT EXISTS microsip_base TEXT;\n        ALTER TABLE vacaciones_ajuste_usuario ADD COLUMN IF NOT EXISTS cancelada_por_id INTEGER REFERENCES users(id);\n        ALTER TABLE vacaciones_ajuste_usuario ADD COLUMN IF NOT EXISTS cancelada_en TEXT;\n        ALTER TABLE vacaciones_ajuste_usuario ADD COLUMN IF NOT EXISTS motivo_cancelacion TEXT;"
  ],
  [
   "    return filas[0] if filas else None\n\n\ndef resolver_solicitud_vacaciones_microsip(solicitud_id, admin_id, estado, respuesta_admin=None, microsip_vacacion_id=None):\n    conn = get_connection()\n    cur = conn.cursor()\n    cur.execute(\"\"\"UPDATE vacaciones_microsip_solicitudes SET estado = %s, respuesta_admin = %s, resuelto_por_id = %s,\n                          resuelto_en = %s, microsip_vacacion_id = %s, microsip_error = NULL\n                   WHERE id = %s AND estado = 'pendiente'\"\"\",\n                (estado, respuesta_admin, admin_id, ahora().isoformat(timespec=\"seconds\"), microsip_vacacion_id, solicitud_id))\n    ok = cur.rowcount > 0\n    conn.commit()\n    cur.close(); conn.close()",
   "    return filas[0] if filas else None\n\n\ndef resolver_solicitud_vacaciones_microsip(solicitud_id, admin_id, estado, respuesta_admin=None, microsip_vacacion_id=None,\n                                           microsip_base=None):\n    conn = get_connection()\n    cur = conn.cursor()\n    cur.execute(\"\"\"UPDATE vacaciones_microsip_solicitudes SET estado = %s, respuesta_admin = %s, resuelto_por_id = %s,\n                          resuelto_en = %s, microsip_vacacion_id = %s, microsip_base = %s, microsip_error = NULL\n                   WHERE id = %s AND estado = 'pendiente'\"\"\",\n                (estado, respuesta_admin, admin_id, ahora().isoformat(timespec=\"seconds\"), microsip_vacacion_id,\n                 microsip_base, solicitud_id))\n    ok = cur.rowcount > 0\n    conn.commit()\n    cur.close(); conn.close()"
  ],
  [
   "                           cancelada_en = %s, motivo_cancelacion = %s, respuesta_admin = %s\n                    WHERE id = %s AND estado IN ('pendiente', 'aprobada')\"\"\",\n                (admin_id, ahora().isoformat(timespec=\"seconds\"), motivo, f\"Cancelada por RH: {motivo}\", registro_id))\n    ok = cur.rowcount > 0\n    conn.commit()\n    cur.close(); conn.close()",
   "                           cancelada_en = %s, motivo_cancelacion = %s, respuesta_admin = %s\n                    WHERE id = %s AND estado IN ('pendiente', 'aprobada')\"\"\",\n                (admin_id, ahora().isoformat(timespec=\"seconds\"), motivo, f\"Cancelada por RH: {motivo}\", registro_id))\n    ok = cur.rowcount > 0\n    conn.commit()\n    cur.close(); conn.close()\n    return ok\n\n\nTEXTO_VAC_BORRADA_MICROSIP = \"Se borró directamente en Microsip\"\n\n\ndef cancelar_vacacion_borrada_en_microsip(solicitud_id):\n    \"\"\"Una vacación aprobada cuyo folio ya no existe en Microsip (la borraron allá): queda cancelada aquí también.\"\"\"\n    conn = get_connection()\n    cur = conn.cursor()\n    cur.execute(\"\"\"UPDATE vacaciones_microsip_solicitudes SET estado_antes_cancelar = estado, estado = 'cancelada',\n                          cancelada_por_id = NULL, cancelada_en = %s, motivo_cancelacion = %s,\n                          respuesta_admin = 'Cancelada en Microsip'\n                   WHERE id = %s AND estado = 'aprobada'\"\"\",\n                (ahora().isoformat(timespec=\"seconds\"), TEXTO_VAC_BORRADA_MICROSIP, solicitud_id))\n    ok = cur.rowcount > 0\n    conn.commit()\n    cur.close(); conn.close()"
  ]
 ],
 "backend/microsip.py": [
  [
   "    return per\n\n\ndef obtener_periodos_vacacionales_empleado(config: dict, empleado_id):\n    \"\"\"Los periodos vacacionales REALES de Microsip: días otorgados (PERIODOS_VAC.DIAS), consumidos (las vacaciones\n    registradas en VACACIONES, del periodo más viejo al más nuevo) y disponibles; más recientes primero.",
   "    return per\n\n\ndef vacaciones_existentes(config: dict, folios):\n    \"\"\"De esos folios de VACACIONES, cuáles siguen existiendo en esta base (para saber cuáles borraron en Microsip).\"\"\"\n    ids = sorted({int(f) for f in folios if f})\n    if not ids:\n        return set()\n    con = _conectar(config)\n    try:\n        cur = con.cursor()\n        existen = set()\n        for i in range(0, len(ids), 200):\n            parte = ids[i:i + 200]\n            cur.execute(f\"SELECT VACACIONES_ID FROM VACACIONES WHERE VACACIONES_ID IN ({', '.join('?' * len(parte))})\", parte)\n            existen.update(int(r[0]) for r in cur.fetchall())\n        return existen\n    finally:\n        con.close()\n\n\ndef obtener_periodos_vacacionales_empleado(config: dict, empleado_id):\n    \"\"\"Los periodos vacacionales REALES de Microsip: días otorgados (PERIODOS_VAC.DIAS), consumidos (las vacaciones\n    registradas en VACACIONES, del periodo más viejo al más nuevo) y disponibles; más recientes primero."
  ]
 ],
 "frontend/index.html": [
  [
   "    try {\n      const r = await api(`/api/rh/vacaciones-${tipo}/${id}/cancelar`, { method: 'POST', body: JSON.stringify({ motivo, solo_en_app: soloApp }) });\n      cerrarModal();\n      mostrarExito(r.microsip ? `Vacaciones canceladas y borradas de Microsip (${(r.microsip.regresados_por_microsip || 0) + (r.microsip.regresados_por_app || 0)} día(s) regresados)` : 'Vacaciones canceladas');\n      await renderVacacionesAjusteRH();\n    } catch (e) {\n      err.textContent = e.message;",
   "    try {\n      const r = await api(`/api/rh/vacaciones-${tipo}/${id}/cancelar`, { method: 'POST', body: JSON.stringify({ motivo, solo_en_app: soloApp }) });\n      cerrarModal();\n      mostrarExito(r.microsip && r.microsip.ya_no_existia ? 'Vacaciones canceladas (ya no estaban en Microsip)' : r.microsip ? `Vacaciones canceladas y borradas de Microsip (${(r.microsip.regresados_por_microsip || 0) + (r.microsip.regresados_por_app || 0)} día(s) regresados)` : 'Vacaciones canceladas');\n      await renderVacacionesAjusteRH();\n    } catch (e) {\n      err.textContent = e.message;"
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
