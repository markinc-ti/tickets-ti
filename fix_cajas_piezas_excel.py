# -*- coding: utf-8 -*-
"""Cajas y piezas: boton para descargar el Excel de las parejas caja / pieza suelta."""
import os, sys

NOMBRE = 'fix_cajas_piezas_excel'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_surtido.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "    except Exception as e:\n        raise HTTPException(status_code=400, detail=f\"Error consultando Microsip: {e}\")\n    return {\"parejas\": microsip_surtido.revisar_pares(arts, db.listar_cajas_piezas(usuario.get(\"empresa_id\")))}\n\n\nclass CajaPiezaIn(BaseModel):",
   "    except Exception as e:\n        raise HTTPException(status_code=400, detail=f\"Error consultando Microsip: {e}\")\n    return {\"parejas\": microsip_surtido.revisar_pares(arts, db.listar_cajas_piezas(usuario.get(\"empresa_id\")))}\n\n\n@app.get(\"/api/microsip/surtido/cajas-piezas/excel\")\ndef api_surtido_cajas_piezas_excel(usuario: dict = Depends(requiere_surtido)):\n    config = _config_microsip_o_error(usuario)\n    try:\n        arts = microsip_surtido.articulos_para_cajas(config)\n    except Exception as e:\n        raise HTTPException(status_code=400, detail=f\"Error consultando Microsip: {e}\")\n    filas = microsip_surtido.revisar_pares(arts, db.listar_cajas_piezas(usuario.get(\"empresa_id\")))\n    empresa = (db.obtener_empresa(usuario[\"empresa_id\"]) or {}).get(\"nombre\", \"\") if usuario.get(\"empresa_id\") else \"\"\n    return Response(content=microsip_surtido.cajas_piezas_excel(filas, empresa),\n                    media_type=\"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\",\n                    headers={\"Content-Disposition\": f'attachment; filename=\"cajas_y_piezas_{db.ahora().strftime(\"%Y%m%d\")}.xlsx\"'})\n\n\nclass CajaPiezaIn(BaseModel):"
  ]
 ],
 "backend/microsip_surtido.py": [
  [
   "        con.close()\n    _ARTS_CP[k] = (time.time(), arts)\n    return arts\n\n\ndef revisar_pares(arts, ajustes):",
   "        con.close()\n    _ARTS_CP[k] = (time.time(), arts)\n    return arts\n\n\ndef cajas_piezas_excel(filas, empresa_nombre=\"\"):\n    \"\"\"Excel de la pantalla 📦 Cajas y piezas: qué caja se junta con qué pieza suelta y cuántas piezas trae.\"\"\"\n    from io import BytesIO\n    from openpyxl import Workbook\n    from openpyxl.styles import Alignment, Font, PatternFill\n    from openpyxl.utils import get_column_letter\n    A = \"Arial\"\n    EST = {\"sugerencia\": (\"💡 Sugerencia: revisar\", \"FFE699\"), \"confirmado\": (\"✔ Confirmado\", \"C6EFCE\"),\n           \"automatico\": (\"✔ Automático (mismo nombre)\", \"E2EFDA\"), \"quitado\": (\"✖ No se juntan\", \"EDEDED\")}\n    wb = Workbook(); ws = wb.active; ws.title = \"Cajas y piezas\"\n    ws.append([\"Cajas y piezas: la pieza suelta se surte en cajas completas\"]); ws[\"A1\"].font = Font(name=A, size=13, bold=True)\n    cnt = {k: sum(1 for f in filas if f[\"estado\"] == k) for k in EST}\n    ws.append([f\"{empresa_nombre} · {cnt['automatico'] + cnt['confirmado']} juntas · {cnt['sugerencia']} por revisar · {cnt['quitado']} no se juntan\"])\n    ws[\"A2\"].font = Font(name=A, size=9, color=\"595959\")\n    ws.append([\"Juntas = la venta y existencia de la pieza se pasan a cajas (25 pzas de una caja de 50 = 0.5 caja) y se piden cajas completas. \"\n               \"Lo cambias en Sugerencia de compras → 📦 Cajas y piezas.\"])\n    ws[\"A3\"].font = Font(name=A, size=9, italic=True)\n    heads = [\"Estado\", \"¿Se juntan?\", \"Caja\", \"Clave caja\", \"Pieza suelta\", \"Clave pieza\", \"Piezas por caja\", \"Parecido del nombre\"]\n    ws.append(heads)\n    for i, w in enumerate([28, 11, 50, 16, 46, 16, 12, 12], 1):\n        ws.column_dimensions[get_column_letter(i)].width = w\n        x = ws.cell(row=4, column=i); x.font = Font(name=A, bold=True, color=\"FFFFFF\"); x.fill = PatternFill(\"solid\", fgColor=\"D8192F\")\n        x.alignment = Alignment(horizontal=\"center\", vertical=\"center\", wrap_text=True)\n    for f in filas:\n        nombre, color = EST.get(f[\"estado\"], (f[\"estado\"], \"FFFFFF\"))\n        ws.append([nombre, \"Sí\" if f[\"junta\"] else \"No\", f[\"caja\"], f[\"clave_caja\"], f[\"pieza\"], f[\"clave_pieza\"], f[\"piezas\"] or None,\n                   f[\"parecido\"] if f[\"parecido\"] is not None else None])\n        n = ws.max_row\n        for k in range(1, 9):\n            ws.cell(row=n, column=k).font = Font(name=A, size=9, bold=k in (3, 5))\n        ws.cell(row=n, column=1).fill = PatternFill(\"solid\", fgColor=color)\n        ws.cell(row=n, column=8).number_format = \"0%\"\n    ws.freeze_panes = \"A5\"\n    ws.auto_filter.ref = f\"A4:H{max(ws.max_row, 5)}\"\n    out = BytesIO(); wb.save(out)\n    return out.getvalue()\n\n\ndef revisar_pares(arts, ajustes):"
  ]
 ],
 "frontend/index.html": [
  [
   "    <p style=\"font-size:12px; color:var(--muted);\">Cuando un producto está en Microsip como caja y como pieza suelta (ej. <b>ANESTESICO LIDOCAINA FD C/50 PZAS ZEYCO</b> y\n      <b>CARTUCHO DE LIDOCAINA FD ZEYCO</b>), la sugerencia pasa las piezas a cajas y pide <b>cajas completas</b>: vendió 3 cajas + 25 pzas = 3.5 cajas → mandar 4 cajas.\n      Las que se llaman igual se juntan solas; las parecidas (💡) júntalas tú si sí son el mismo producto. Vuelve a consultar la sugerencia para ver el cambio.</p>\n    <p style=\"font-size:12px;\">💡 ${n('sugerencia')} por revisar · ✔ ${n('automatico') + n('confirmado')} juntas · ✖ ${n('quitado')} no se juntan</p>\n    <div style=\"display:flex; gap:6px; flex-wrap:wrap; align-items:flex-end; margin-bottom:10px;\">\n      <div class=\"field\" style=\"margin:0;\"><label>Clave de la caja</label><input id=\"cp_cc\" style=\"width:140px;\" /></div>\n      <div class=\"field\" style=\"margin:0;\"><label>Clave de la pieza</label><input id=\"cp_cp\" style=\"width:140px;\" /></div>",
   "    <p style=\"font-size:12px; color:var(--muted);\">Cuando un producto está en Microsip como caja y como pieza suelta (ej. <b>ANESTESICO LIDOCAINA FD C/50 PZAS ZEYCO</b> y\n      <b>CARTUCHO DE LIDOCAINA FD ZEYCO</b>), la sugerencia pasa las piezas a cajas y pide <b>cajas completas</b>: vendió 3 cajas + 25 pzas = 3.5 cajas → mandar 4 cajas.\n      Las que se llaman igual se juntan solas; las parecidas (💡) júntalas tú si sí son el mismo producto. Vuelve a consultar la sugerencia para ver el cambio.</p>\n    <p style=\"font-size:12px; display:flex; gap:10px; align-items:center; flex-wrap:wrap;\">💡 ${n('sugerencia')} por revisar · ✔ ${n('automatico') + n('confirmado')} juntas · ✖ ${n('quitado')} no se juntan\n      <button class=\"secondary\" style=\"font-size:12px;\" onclick=\"descargarCajasPiezas(this)\">⬇️ Excel</button></p>\n    <div style=\"display:flex; gap:6px; flex-wrap:wrap; align-items:flex-end; margin-bottom:10px;\">\n      <div class=\"field\" style=\"margin:0;\"><label>Clave de la caja</label><input id=\"cp_cc\" style=\"width:140px;\" /></div>\n      <div class=\"field\" style=\"margin:0;\"><label>Clave de la pieza</label><input id=\"cp_cp\" style=\"width:140px;\" /></div>"
  ],
  [
   "        ${x.estado === 'confirmado' || x.estado === 'quitado' ? `<button class=\"secondary\" style=\"font-size:11px; padding:3px 8px;\" title=\"Regresar a lo automático\" onclick=\"guardarCajaPieza({caja_id: ${x.caja_id}, quitar_ajuste: true}, this)\">↺</button>` : ''}\n      </td></tr>`).join('') || '<tr><td colspan=\"5\">No encontré cajas con su pieza suelta.</td></tr>'}\n    </tbody></table></div>`;\n}\nasync function guardarCajaPieza(datos, btn) {\n  await conBloqueoDeBoton(btn, async () => {",
   "        ${x.estado === 'confirmado' || x.estado === 'quitado' ? `<button class=\"secondary\" style=\"font-size:11px; padding:3px 8px;\" title=\"Regresar a lo automático\" onclick=\"guardarCajaPieza({caja_id: ${x.caja_id}, quitar_ajuste: true}, this)\">↺</button>` : ''}\n      </td></tr>`).join('') || '<tr><td colspan=\"5\">No encontré cajas con su pieza suelta.</td></tr>'}\n    </tbody></table></div>`;\n}\nasync function descargarCajasPiezas(btn) {\n  await conBloqueoDeBoton(btn, async () => {\n    try {\n      const r = await fetch(`${API}/api/microsip/surtido/cajas-piezas/excel`, { headers: { 'Authorization': `Bearer ${SESION.token}` } });\n      if (!r.ok) { const e = await r.json().catch(() => ({})); throw new Error(e.detail || `Error (${r.status})`); }\n      const nombre = ((r.headers.get('content-disposition') || '').match(/filename=\"([^\"]+)\"/) || [])[1] || 'cajas_y_piezas.xlsx';\n      const url = URL.createObjectURL(await r.blob());\n      const a = document.createElement('a'); a.href = url; a.download = nombre; document.body.appendChild(a); a.click(); a.remove();\n      setTimeout(() => URL.revokeObjectURL(url), 5000);\n    } catch (e) { alert(e.message); }\n  });\n}\nasync function guardarCajaPieza(datos, btn) {\n  await conBloqueoDeBoton(btn, async () => {"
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
