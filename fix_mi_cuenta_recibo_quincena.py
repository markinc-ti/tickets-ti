# -*- coding: utf-8 -*-
"""Mi cuenta: recibo unico de la quincena (nomina + efectivo - ahorro - prestamo), por defecto el mes actual con filtro de mes/año"""
import os, sys

NOMBRE = 'fix_mi_cuenta_recibo_quincena'
CARPETA = 'tickets-ti'
MARCA = 'backend/app.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "            \"empleado\": {k: emp[k] for k in (\"numero\", \"nombre\", \"rfc\", \"curp\", \"nss\", \"fecha_ingreso\")},\n            # RH decide quién puede imprimir (PDF/XML) sus recibos: RH → Empleados (Microsip).\n            \"puede_imprimir\": db.nomina_impresion_permitida(usuario[\"empresa_id\"], persona[\"numero_empleado\"]),\n            \"recibos\": recibos}\n\n\ndef _mi_recibo(usuario, pago_id):",
   "            \"empleado\": {k: emp[k] for k in (\"numero\", \"nombre\", \"rfc\", \"curp\", \"nss\", \"fecha_ingreso\")},\n            # RH decide quién puede imprimir (PDF/XML) sus recibos: RH → Empleados (Microsip).\n            \"puede_imprimir\": db.nomina_impresion_permitida(usuario[\"empresa_id\"], persona[\"numero_empleado\"]),\n            \"recibos\": recibos,\n            \"quincenas\": _mis_quincenas(usuario[\"empresa_id\"], persona[\"numero_empleado\"], recibos)}\n\n\ndef _mis_quincenas(empresa_id, numero, recibos):\n    \"\"\"Recibo único por quincena (dic 2026): nómina depositada + efectivo − ahorro − préstamo.\n    El efectivo solo cuenta en quincenas que RH ya cerró (pagadas). Recibos de nómina fuera de quincena\n    (aguinaldo, finiquito…) salen aparte con solo la nómina.\"\"\"\n    try:\n        efectivo = efectivo_rh.pagos_cerrados_empleado(empresa_id, numero)\n    except Exception:\n        efectivo = {}\n    out, usados = {}, set()\n    for r in recibos:\n        if r.get(\"cancelado\"):\n            continue\n        clave = r.get(\"periodo_inicio\") or r.get(\"fecha_pago\")\n        x = out.setdefault((clave, r.get(\"tipo\")), {\"inicio\": r.get(\"periodo_inicio\"), \"fin\": r.get(\"periodo_fin\"),\n                                                    \"fecha_pago\": r.get(\"fecha_pago\"), \"tipo\": r.get(\"tipo\"), \"nomina\": 0.0, \"pago_ids\": []})\n        x[\"nomina\"] = round(x[\"nomina\"] + (r.get(\"neto\") or 0), 2)\n        x[\"pago_ids\"].append(r[\"pago_id\"])\n        x[\"timbrado\"] = r.get(\"timbrado\")\n        if r.get(\"tipo\") in (\"Normal\", \"\") and clave in efectivo and clave not in usados:\n            x[\"efectivo\"] = efectivo[clave]\n            usados.add(clave)\n    for ini, ef in efectivo.items():\n        if ini not in usados:\n            out[(ini, \"Normal\")] = {\"inicio\": ini, \"fin\": ef[\"fin\"], \"fecha_pago\": ef[\"fin\"], \"tipo\": \"Normal\", \"nomina\": None,\n                                    \"pago_ids\": [], \"efectivo\": ef}\n    lista = []\n    for x in out.values():\n        ef = x.pop(\"efectivo\", None)\n        x.update({\"efectivo\": ef[\"efectivo\"] if ef else 0, \"ahorro\": ef[\"ahorro\"] if ef else 0, \"abono\": ef[\"abono\"] if ef else 0,\n                  \"efectivo_neto\": ef[\"neto\"] if ef else 0, \"con_efectivo\": bool(ef)})\n        x[\"total\"] = round((x[\"nomina\"] or 0) + x[\"efectivo_neto\"], 2)\n        lista.append(x)\n    lista.sort(key=lambda x: (x.get(\"fecha_pago\") or x.get(\"inicio\") or \"\"), reverse=True)\n    return lista\n\n\n@app.get(\"/api/mi-cuenta/recibo-quincena\")\ndef api_mi_recibo_quincena(inicio: str, tipo: str = \"Normal\", usuario: dict = Depends(requiere_empresa)):\n    \"\"\"PDF del recibo único de la quincena del propio empleado (nómina + efectivo − ahorro − préstamo).\"\"\"\n    import efectivo_pdf\n    persona, config, motivo = _mi_nomina_contexto(usuario)\n    if motivo:\n        raise HTTPException(status_code=400, detail=motivo)\n    eid, num = usuario[\"empresa_id\"], persona[\"numero_empleado\"]\n    try:\n        emp, recibos = microsip_nomina.listar_recibos(config, num)\n    except Exception as e:\n        raise HTTPException(status_code=400, detail=f\"No se pudo consultar Microsip: {e}\")\n    q = next((x for x in _mis_quincenas(eid, num, recibos) if x[\"inicio\"] == inicio and (x.get(\"tipo\") or \"Normal\") == tipo), None)\n    if not q:\n        raise HTTPException(status_code=404, detail=\"No hay recibo de esa quincena.\")\n    ef = efectivo_rh.pagos_cerrados_empleado(eid, num).get(inicio) if q[\"con_efectivo\"] else None\n    try:\n        puesto = microsip_nomina.puesto_empleado(config, num)\n    except Exception:\n        puesto = (ef or {}).get(\"puesto\") or \"\"\n    fila = {\"numero\": str(emp[\"numero\"]) if emp else str(num), \"nombre\": (emp or {}).get(\"nombre\") or persona.get(\"nombre_completo\") or \"\",\n            \"puesto\": puesto, \"nomina\": q[\"nomina\"], \"efectivo\": q[\"efectivo\"], \"ahorro\": q[\"ahorro\"], \"abono\": q[\"abono\"],\n            \"neto\": q[\"efectivo_neto\"], \"nota\": (ef or {}).get(\"nota\"), \"prestamo_id\": (ef or {}).get(\"prestamo_id\")}\n    datos = {\"quincena\": {\"inicio\": q[\"inicio\"] or inicio, \"fin\": q[\"fin\"] or inicio, \"cerrada\": True}, \"filas\": [fila],\n             \"totales\": {k: fila[k] for k in (\"efectivo\", \"ahorro\", \"abono\", \"neto\")}}\n    efectivo_rh.agregar_restante_prestamo(eid, datos)\n    logo = os.path.join(os.path.dirname(os.path.abspath(__file__)), \"assets\", \"logo_mark_inc.png\")\n    empresa = (db.obtener_empresa(eid) or {}).get(\"nombre\", \"\")\n    pdf = efectivo_pdf.comprobantes(datos, empresa, logo, uno=True)\n    return Response(content=pdf, media_type=\"application/pdf\",\n                    headers={\"Content-Disposition\": f'inline; filename=\"Recibo_quincena_{inicio}.pdf\"'})\n\n\ndef _mi_recibo(usuario, pago_id):"
  ]
 ],
 "frontend/index.html": [
  [
   "    <div style=\"display:flex; flex-wrap:wrap; gap:8px; margin:8px 0 16px;\">\n      ${dato('No. seguridad social', e.nss)}${dato('RFC', e.rfc)}${dato('CURP', e.curp, 190)}\n    </div>\n    <label style=\"font-family:'JetBrains Mono',monospace; font-size:11px; color:var(--muted); text-transform:uppercase;\">🧾 Mis recibos de nómina</label>\n    <div style=\"display:flex; gap:8px; align-items:center; margin:8px 0;\">\n      <select id=\"mnAnio\" onchange=\"pintarMisRecibos()\" style=\"flex:0 0 auto; width:auto; min-width:90px;\"></select>\n      <span id=\"mnResumen\" style=\"flex:1; font-size:12px; color:var(--muted);\"></span>\n    </div>\n    ${MI_NOMINA.puede_imprimir ? '' : '<p style=\"font-size:12px; color:var(--muted); margin:0 0 8px;\">🖨️ Para descargar o imprimir tus recibos, pide a RH que te habilite.</p>'}\n    <div id=\"mnLista\" style=\"max-height:320px; overflow:auto; border:1px solid var(--border); border-radius:8px;\"></div>`;\n  const anios = [...new Set(MI_NOMINA.recibos.map(r => (r.fecha_pago || '').slice(0, 4)).filter(Boolean))];\n  document.getElementById('mnAnio').innerHTML = anios.length\n    ? anios.map(a => `<option value=\"${a}\">${a}</option>`).join('') : '<option value=\"\">Sin recibos</option>';\n  pintarMisRecibos();\n}\n\nfunction pintarMisRecibos() {\n  const anio = document.getElementById('mnAnio').value;\n  const lista = (MI_NOMINA.recibos || []).filter(r => !anio || (r.fecha_pago || '').startsWith(anio));\n  const validos = lista.filter(r => !r.cancelado);\n  document.getElementById('mnResumen').textContent = lista.length\n    ? `${lista.length} recibo(s) · neto del año ${_mnDinero(validos.reduce((s, r) => s + r.neto, 0))}` : '';\n  document.getElementById('mnLista').innerHTML = lista.length ? lista.map(r => `\n    <div style=\"display:flex; gap:10px; align-items:center; padding:9px 10px; border-bottom:1px solid var(--border); ${r.cancelado ? 'opacity:.55;' : ''}\">\n      <div style=\"flex:1; min-width:0;\">\n        <div style=\"font-weight:600; font-size:13px;\">${_mnFecha(r.periodo_inicio)} al ${_mnFecha(r.periodo_fin)}\n          ${r.cancelado ? '<span style=\"color:var(--urgente); font-size:11px;\"> · CANCELADO</span>' : ''}\n          ${r.tipo && r.tipo !== 'Normal' ? `<span style=\"color:var(--muted); font-size:11px;\"> · ${escapeHtml(r.tipo)}</span>` : ''}</div>\n        <div style=\"font-size:11px; color:var(--muted);\">Pago ${_mnFecha(r.fecha_pago)} · Percepciones ${_mnDinero(r.percepciones)} · Deducciones ${_mnDinero(r.deducciones)}${r.timbrado ? '' : ' · sin timbrar'}</div>\n      </div>\n      <div style=\"font-weight:700; font-size:14px; white-space:nowrap;\">${_mnDinero(r.neto)}</div>\n      ${MI_NOMINA.puede_imprimir ? `\n      <button class=\"secondary\" style=\"padding:6px 10px;\" title=\"Imprimir\" onclick=\"imprimirReciboNomina('/api/mi-cuenta/recibos-nomina/${r.pago_id}/pdf', this)\">🖨️</button>\n      <button class=\"secondary\" style=\"padding:6px 10px;\" onclick=\"descargarMiRecibo(${r.pago_id}, 'pdf', this)\">PDF</button>\n      ${r.timbrado ? `<button class=\"secondary\" style=\"padding:6px 10px;\" onclick=\"descargarMiRecibo(${r.pago_id}, 'xml', this)\">XML</button>` : ''}` : ''}\n    </div>`).join('') : '<p style=\"padding:12px; font-size:12px; color:var(--muted);\">No hay recibos.</p>';\n}\n\nfunction descargarMiRecibo(pagoId, tipo, btn) {",
   "    <div style=\"display:flex; flex-wrap:wrap; gap:8px; margin:8px 0 16px;\">\n      ${dato('No. seguridad social', e.nss)}${dato('RFC', e.rfc)}${dato('CURP', e.curp, 190)}\n    </div>\n    <label style=\"font-family:'JetBrains Mono',monospace; font-size:11px; color:var(--muted); text-transform:uppercase;\">🧾 Mis recibos de pago</label>\n    <div style=\"display:flex; gap:8px; align-items:center; margin:8px 0; flex-wrap:wrap;\">\n      <select id=\"mnMes\" onchange=\"pintarMisRecibos()\" style=\"flex:0 0 auto; width:auto; min-width:130px;\">\n        <option value=\"\">Todo el año</option>\n        ${['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre']\n          .map((m, i) => `<option value=\"${String(i + 1).padStart(2, '0')}\" ${i === new Date().getMonth() ? 'selected' : ''}>${m}</option>`).join('')}\n      </select>\n      <select id=\"mnAnio\" onchange=\"pintarMisRecibos()\" style=\"flex:0 0 auto; width:auto; min-width:90px;\"></select>\n      <span id=\"mnResumen\" style=\"flex:1; font-size:12px; color:var(--muted);\"></span>\n    </div>\n    <p style=\"font-size:11px; color:var(--muted); margin:0 0 8px;\">Tu quincena: nómina depositada + efectivo − caja de ahorro − abono de préstamo. El efectivo aparece cuando RH ya pagó la quincena.</p>\n    <div id=\"mnLista\" style=\"max-height:320px; overflow:auto; border:1px solid var(--border); border-radius:8px;\"></div>`;\n  const actual = String(new Date().getFullYear());\n  const anios = [...new Set([actual, ...(MI_NOMINA.quincenas || []).map(r => (r.fecha_pago || r.inicio || '').slice(0, 4)).filter(Boolean)])].sort().reverse();\n  document.getElementById('mnAnio').innerHTML = anios.map(a => `<option value=\"${a}\" ${a === actual ? 'selected' : ''}>${a}</option>`).join('');\n  pintarMisRecibos();\n}\n\nfunction pintarMisRecibos() {\n  const anio = document.getElementById('mnAnio').value, mes = document.getElementById('mnMes').value;\n  const fecha = (r) => r.fecha_pago || r.inicio || '';\n  const lista = (MI_NOMINA.quincenas || []).filter(r => fecha(r).startsWith(anio) && (!mes || fecha(r).slice(5, 7) === mes));\n  document.getElementById('mnResumen').textContent = lista.length\n    ? `${lista.length} recibo(s) · total ${_mnDinero(lista.reduce((s, r) => s + r.total, 0))}` : '';\n  const menos = (v) => `−${_mnDinero(v)}`;\n  document.getElementById('mnLista').innerHTML = lista.length ? lista.map(r => `\n    <div style=\"display:flex; gap:10px; align-items:center; padding:10px; border-bottom:1px solid var(--border);\">\n      <div style=\"flex:1; min-width:0;\">\n        <div style=\"font-weight:600; font-size:13px;\">${r.inicio ? `${_mnFecha(r.inicio)} al ${_mnFecha(r.fin)}` : _mnFecha(r.fecha_pago)}\n          ${r.tipo && r.tipo !== 'Normal' ? `<span style=\"color:var(--muted); font-size:11px;\"> · ${escapeHtml(r.tipo)}</span>` : ''}</div>\n        <div style=\"font-size:11px; color:var(--muted);\">\n          ${r.nomina != null ? `Nómina ${_mnDinero(r.nomina)}` : 'Nómina pendiente'}\n          ${r.con_efectivo ? ` · Efectivo ${_mnDinero(r.efectivo)}${r.ahorro ? ' · Ahorro ' + menos(r.ahorro) : ''}${r.abono ? ' · Préstamo ' + menos(r.abono) : ''}` : ''}</div>\n      </div>\n      <div style=\"font-weight:700; font-size:15px; white-space:nowrap;\">${_mnDinero(r.total)}</div>\n      <button class=\"secondary\" style=\"padding:6px 10px;\" onclick=\"descargarReciboNomina('/api/mi-cuenta/recibo-quincena?inicio=${encodeURIComponent(r.inicio || '')}&tipo=${encodeURIComponent(r.tipo || 'Normal')}', 'pdf', this)\">🧾 Recibo</button>\n      ${MI_NOMINA.puede_imprimir && r.pago_ids && r.pago_ids.length ? `\n        <button class=\"secondary\" style=\"padding:6px 10px;\" title=\"Recibo fiscal (CFDI) de la nómina\" onclick=\"descargarMiRecibo(${r.pago_ids[0]}, 'pdf', this)\">CFDI</button>\n        ${r.timbrado ? `<button class=\"secondary\" style=\"padding:6px 10px;\" onclick=\"descargarMiRecibo(${r.pago_ids[0]}, 'xml', this)\">XML</button>` : ''}` : ''}\n    </div>`).join('') : `<p style=\"padding:12px; font-size:12px; color:var(--muted);\">No hay recibos ${mes ? 'en ese mes' : 'en ese año'}. Cambia el mes para ver los anteriores.</p>`;\n}\n\nfunction descargarMiRecibo(pagoId, tipo, btn) {"
  ]
 ],
 "backend/efectivo_rh.py": [
  [
   "            f[\"prestamo_restante\"] = _r(max(monto - pag - (0 if cerrada else f[\"abono\"]), 0))\n    return datos\n",
   "            f[\"prestamo_restante\"] = _r(max(monto - pag - (0 if cerrada else f[\"abono\"]), 0))\n    return datos\n\n\ndef pagos_cerrados_empleado(empresa_id, numero):\n    \"\"\"{inicio: renglón} de las quincenas YA CERRADAS (pagadas) de un empleado, para su recibo en Mi cuenta.\"\"\"\n    conn, cur = _con()\n    try:\n        cur.execute(\"\"\"SELECT q.inicio, q.fin, p.efectivo, p.ahorro, p.abono, p.nota, p.prestamo_id, p.nombre, p.puesto\n                       FROM efectivo_pagos p JOIN efectivo_quincenas q ON q.id = p.quincena_id\n                       WHERE q.empresa_id = %s AND q.cerrada AND p.numero_empleado = %s\"\"\", (empresa_id, str(numero)))\n        out = {}\n        for r in cur.fetchall():\n            ef, ah, ab = _r(r[\"efectivo\"]), _r(r[\"ahorro\"]), _r(r[\"abono\"])\n            out[r[\"inicio\"]] = {\"inicio\": r[\"inicio\"], \"fin\": r[\"fin\"], \"efectivo\": ef, \"ahorro\": ah, \"abono\": ab,\n                                \"neto\": _r(ef - ah - ab), \"nota\": r[\"nota\"], \"prestamo_id\": r[\"prestamo_id\"],\n                                \"nombre\": r[\"nombre\"], \"puesto\": r[\"puesto\"]}\n        return out\n    finally:\n        cur.close(); conn.close()\n"
  ]
 ],
 "backend/efectivo_pdf.py": [
  [
   "    return buf.getvalue()\n\n\ndef comprobantes(datos, empresa=\"\", logo=None):\n    \"\"\"Recibo único de la quincena, dos por hoja carta: nómina depositada + efectivo − ahorro − abono = total.\n    Sin desglose del sueldo ni datos fiscales. No muestra el saldo de la caja de ahorro (solo lo ve RH).\"\"\"\n    buf = io.BytesIO()",
   "    return buf.getvalue()\n\n\ndef comprobantes(datos, empresa=\"\", logo=None, uno=False):\n    \"\"\"Recibo único de la quincena, dos por hoja carta: nómina depositada + efectivo − ahorro − abono = total.\n    Sin desglose del sueldo ni datos fiscales. No muestra el saldo de la caja de ahorro (solo lo ve RH).\"\"\"\n    buf = io.BytesIO()"
  ],
  [
   "        renglones = []\n        if nomina is not None:\n            renglones.append((\"Nómina (depositada en tu cuenta)\", nomina, False))\n        renglones.append((\"Pago en efectivo\", f[\"efectivo\"], False))\n        if f[\"ahorro\"]:\n            renglones.append((\"Menos: caja de ahorro\", -f[\"ahorro\"], False))\n        if f[\"abono\"]:",
   "        renglones = []\n        if nomina is not None:\n            renglones.append((\"Nómina (depositada en tu cuenta)\", nomina, False))\n        if f[\"efectivo\"] or nomina is None:\n            renglones.append((\"Pago en efectivo\", f[\"efectivo\"], False))\n        if f[\"ahorro\"]:\n            renglones.append((\"Menos: caja de ahorro\", -f[\"ahorro\"], False))\n        if f[\"abono\"]:"
  ],
  [
   "                c.setStrokeColor(LINEA); c.line(M, y - 7, M + ancho, y - 7)\n            c.drawString(M + 8, y, t); c.drawRightString(M + ancho - 8, y, _m(v) if v >= 0 else f\"−{_m(-v)}\")\n            y -= 24\n        c.setFillColor(TINTA); c.setFont(\"Helvetica-Bold\", 9.5)\n        c.drawString(M, y, f\"Hoy recibes en efectivo: {_m(f['neto'])}\")\n        y -= 13\n        c.setFillColor(GRIS); c.setFont(\"Helvetica\", 8)\n        if nomina is None:\n            c.drawString(M, y, \"La nómina de esta quincena todavía no está en Microsip.\"); y -= 11",
   "                c.setStrokeColor(LINEA); c.line(M, y - 7, M + ancho, y - 7)\n            c.drawString(M + 8, y, t); c.drawRightString(M + ancho - 8, y, _m(v) if v >= 0 else f\"−{_m(-v)}\")\n            y -= 24\n        if f[\"efectivo\"]:\n            c.setFillColor(TINTA); c.setFont(\"Helvetica-Bold\", 9.5)\n            c.drawString(M, y, f\"{'Recibiste' if uno else 'Hoy recibes'} en efectivo: {_m(f['neto'])}\")\n            y -= 13\n        c.setFillColor(GRIS); c.setFont(\"Helvetica\", 8)\n        if nomina is None:\n            c.drawString(M, y, \"La nómina de esta quincena todavía no está en Microsip.\"); y -= 11"
  ],
  [
   "        c.setFillColor(GRIS); c.setFont(\"Helvetica\", 7.5)\n        c.drawCentredString(fx + 85, top - 180, \"Recibí de conformidad\")\n        c.drawCentredString(fx + 85, top - 190, f[\"nombre\"][:40])\n        if i % 2 == 0:\n            c.setStrokeColor(LINEA); c.setDash(3, 3); c.line(20, H / 2, W - 20, H / 2); c.setDash()\n    if not datos[\"filas\"]:\n        c.setFont(\"Helvetica\", 11); c.drawString(40, H - 60, \"No hay pagos en efectivo en esta quincena.\")",
   "        c.setFillColor(GRIS); c.setFont(\"Helvetica\", 7.5)\n        c.drawCentredString(fx + 85, top - 180, \"Recibí de conformidad\")\n        c.drawCentredString(fx + 85, top - 190, f[\"nombre\"][:40])\n        if i % 2 == 0 and not uno:\n            c.setStrokeColor(LINEA); c.setDash(3, 3); c.line(20, H / 2, W - 20, H / 2); c.setDash()\n    if not datos[\"filas\"]:\n        c.setFont(\"Helvetica\", 11); c.drawString(40, H - 60, \"No hay pagos en efectivo en esta quincena.\")"
  ]
 ],
 "backend/microsip_nomina.py": [
  [
   "            out[str(num)] = round(out.get(str(num), 0) + neto, 2)\n        return out\n    finally:\n        con.close()\n",
   "            out[str(num)] = round(out.get(str(num), 0) + neto, 2)\n        return out\n    finally:\n        con.close()\n\n\ndef puesto_empleado(config, numero):\n    con = microsip._conectar(config)\n    try:\n        cur = con.cursor()\n        cur.execute(\"\"\"SELECT FIRST 1 p.NOMBRE FROM EMPLEADOS e LEFT JOIN PUESTOS_NO p ON p.PUESTO_NO_ID = e.PUESTO_NO_ID\n                       WHERE e.NUMERO = ?\"\"\", (int(str(numero).strip()),))\n        r = cur.fetchone()\n        return _nombre(r[0]) if r and r[0] else \"\"\n    finally:\n        con.close()\n"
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
