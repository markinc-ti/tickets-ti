# -*- coding: utf-8 -*-
"""Sugerencia de compras: no se surten almacenes de eventos (AMIC, ARIC, MARKINC), los que solo tienen traspasos ni los que venden por temporadas."""
import os, sys

NOMBRE = 'fix_surtido_sin_eventos.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_surtido.py'

ARCHIVOS = {
 "backend/microsip_surtido.py": [
  [
   "NO_TIENDA = re.compile(r\"TRANSITO|TRÁNSITO|CUARENTENA|REPARACION|LABORATORIO|PREPARACION|LICITACION|EXPO\", re.I)\n# DEPOSITO CORPO sí cuenta como sucursal: vende poco, pero su existencia se puede pasar a otras.\nES_CEDIS = re.compile(r\"GENERAL|CEDIS\", re.I)\n# Artículos que no son mercancía (cobros, servicios): no se surten ni se compran.\nNO_MERCANCIA = re.compile(r\"^(ANTICIPO|FLETE|SERVICIO|ENVIO|ENVÍO|MANO DE OBRA|INSTALACION|INSTALACIÓN|DESCUENTO|REDONDEO)\\b\", re.I)\n",
   "NO_TIENDA = re.compile(r\"TRANSITO|TRÁNSITO|CUARENTENA|REPARACION|LABORATORIO|PREPARACION|LICITACION|EXPO\", re.I)\n# DEPOSITO CORPO sí cuenta como sucursal: vende poco, pero su existencia se puede pasar a otras.\nES_CEDIS = re.compile(r\"GENERAL|CEDIS\", re.I)\n# Almacenes de eventos (expos): venden solo en ciertos días; no se surten como sucursal (decisión de David, 30 nov 2026).\nEVENTOS = re.compile(r\"\\b(AMIC|ARIC|MARKINC|MARK INC)\\b|EVENTO\", re.I)\n# Además, un almacén que vende por temporadas tampoco se surte: debe haber vendido en al menos el 60% de las semanas\n# (desde su primera venta del periodo) y abrir en promedio 2 días o más por semana.\nMIN_SEMANAS_ACTIVA = 0.6\nMIN_DIAS_SEMANA = 2.0\n# Artículos que no son mercancía (cobros, servicios): no se surten ni se compran.\nNO_MERCANCIA = re.compile(r\"^(ANTICIPO|FLETE|SERVICIO|ENVIO|ENVÍO|MANO DE OBRA|INSTALACION|INSTALACIÓN|DESCUENTO|REDONDEO)\\b\", re.I)\n"
  ],
  [
   "        cedis = next((a[\"id\"] for a in alms if ES_CEDIS.search(a[\"nombre\"])), None)\n        for a in alms:\n            a[\"es_cedis\"] = a[\"id\"] == cedis\n            a[\"tienda_sugerida\"] = a[\"id\"] != cedis and not NO_TIENDA.search(a[\"nombre\"])\n        cur.execute(\"SELECT LINEA_ARTICULO_ID, NOMBRE FROM LINEAS_ARTICULOS ORDER BY NOMBRE\")\n        lineas = [{\"id\": i, \"nombre\": _t(n)} for i, n in cur.fetchall()]\n        return {\"almacenes\": alms, \"cedis_sugerido\": cedis, \"lineas\": lineas}",
   "        cedis = next((a[\"id\"] for a in alms if ES_CEDIS.search(a[\"nombre\"])), None)\n        for a in alms:\n            a[\"es_cedis\"] = a[\"id\"] == cedis\n            a[\"eventos\"] = bool(EVENTOS.search(a[\"nombre\"]))\n            a[\"tienda_sugerida\"] = a[\"id\"] != cedis and not NO_TIENDA.search(a[\"nombre\"]) and not a[\"eventos\"]\n        cur.execute(\"SELECT LINEA_ARTICULO_ID, NOMBRE FROM LINEAS_ARTICULOS ORDER BY NOMBRE\")\n        lineas = [{\"id\": i, \"nombre\": _t(n)} for i, n in cur.fetchall()]\n        return {\"almacenes\": alms, \"cedis_sugerido\": cedis, \"lineas\": lineas}"
  ],
  [
   "    tiendas = [t for t in tiendas if t != cedis]\n    abiertos = dias_abiertos(abiertos_sets)\n    por_sem = habiles_por_semana(abiertos_sets, hasta or date.today())\n    abre = {t: por_sem.get(t, 6.0) for t in list(tiendas) + ([cedis] if cedis else [])}   # días hábiles por semana\n    habiles = {t: max(1, abiertos.get(t, 0)) for t in abre}\n    arts = set()",
   "    tiendas = [t for t in tiendas if t != cedis]\n    abiertos = dias_abiertos(abiertos_sets)\n    por_sem = habiles_por_semana(abiertos_sets, hasta or date.today())\n    # No se surten: almacenes de eventos, los que no venden (solo traspasos, ej. reparaciones) y los que venden por temporadas.\n    no_surtir = []\n    for t in tiendas:\n        d = (abiertos_sets or {}).get(t) or set()\n        n = nombres_alm.get(t, str(t))\n        motivo = None\n        if EVENTOS.search(n):\n            motivo = \"almacén de eventos: solo vende en ciertos días\"\n        elif not d:\n            motivo = \"no tuvo ventas en el periodo (solo traspasos)\"\n        else:\n            sem_v = {(x - LUNES_BASE).days // 7 for x in d}\n            tot = (((hasta or date.today()) - min(d)).days // 7) + 1\n            if len(sem_v) / max(1, tot) < MIN_SEMANAS_ACTIVA or por_sem.get(t, 0) < MIN_DIAS_SEMANA:\n                motivo = (f\"solo vendió en {len(sem_v)} de {tot} semanas ({por_sem.get(t, 0):.1f} días por semana): \"\n                          \"vende por temporadas o eventos\")\n        if motivo:\n            no_surtir.append({\"id\": t, \"sucursal\": n, \"motivo\": motivo})\n    quitar = {x[\"id\"] for x in no_surtir}\n    tiendas = [t for t in tiendas if t not in quitar]\n    abre = {t: por_sem.get(t, 6.0) for t in list(tiendas) + ([cedis] if cedis else [])}   # días hábiles por semana\n    habiles = {t: max(1, abiertos.get(t, 0)) for t in abre}\n    arts = set()"
  ],
  [
   "    parados.sort(key=lambda x: (x[\"sucursal\"], -x[\"existencia\"]))\n    atipicas.sort(key=lambda x: (x[\"sucursal\"], -x[\"piezas\"]))\n    pedidos.sort(key=lambda x: (x[\"sucursal\"], -x[\"venta_semana\"]))\n    return {\"pedidos\": pedidos, \"comprar\": comprar, \"de_cedis\": de_cedis, \"entre_sucursales\": entre, \"traspaso_frecuente\": frecuentes,\n            \"traspaso_no_vende\": no_vende, \"parado\": parados, \"atipicas\": atipicas, \"detalle\": detalle}\n\n",
   "    parados.sort(key=lambda x: (x[\"sucursal\"], -x[\"existencia\"]))\n    atipicas.sort(key=lambda x: (x[\"sucursal\"], -x[\"piezas\"]))\n    pedidos.sort(key=lambda x: (x[\"sucursal\"], -x[\"venta_semana\"]))\n    return {\"no_se_surten\": no_surtir, \"pedidos\": pedidos, \"comprar\": comprar, \"de_cedis\": de_cedis, \"entre_sucursales\": entre, \"traspaso_frecuente\": frecuentes,\n            \"traspaso_no_vende\": no_vende, \"parado\": parados, \"atipicas\": atipicas, \"detalle\": detalle}\n\n"
  ],
  [
   "        diag[\"datos_compra\"] = dc[\"errores\"]\n    abiertos = dias_abiertos(datos[\"abiertos\"])\n    por_sem = habiles_por_semana(datos[\"abiertos\"], hasta)\n    res.update({\n        \"desde\": desde.isoformat(), \"hasta\": hasta.isoformat(), \"dias\": dias, \"semanas\": semanas, \"cobertura\": round(semanas * 7),\n        \"dias_habiles\": [{\"sucursal\": nombres.get(t, str(t)), \"dias_que_abrio\": abiertos.get(t, 0),",
   "        diag[\"datos_compra\"] = dc[\"errores\"]\n    abiertos = dias_abiertos(datos[\"abiertos\"])\n    por_sem = habiles_por_semana(datos[\"abiertos\"], hasta)\n    fuera = {x[\"id\"] for x in res.get(\"no_se_surten\") or []}\n    tiendas = [t for t in tiendas if t not in fuera]\n    res.update({\n        \"desde\": desde.isoformat(), \"hasta\": hasta.isoformat(), \"dias\": dias, \"semanas\": semanas, \"cobertura\": round(semanas * 7),\n        \"dias_habiles\": [{\"sucursal\": nombres.get(t, str(t)), \"dias_que_abrio\": abiertos.get(t, 0),"
  ]
 ],
 "frontend/index.html": [
  [
   "    if (!SUR.cedis && SUR.op.cedis_sugerido) SUR.cedis = String(SUR.op.cedis_sugerido);\n    document.getElementById('sur_cedis').innerHTML = '<option value=\"\">— sin CEDIS —</option>' + alms.map(a => `<option value=\"${a.id}\" ${String(a.id) === SUR.cedis ? 'selected' : ''}>${escapeHtml(a.nombre)}</option>`).join('');\n    document.getElementById('sur_tiendas').innerHTML = alms.filter(a => !a.es_cedis).map(a => `<label style=\"display:inline-flex; gap:4px; align-items:center; margin:2px 10px 2px 0; color:var(--text);\">\n      <input type=\"checkbox\" class=\"sur_t\" value=\"${a.id}\" ${SUR.tiendas.includes(a.id) ? 'checked' : ''} style=\"width:auto;\" />${escapeHtml(a.nombre)}</label>`).join('');\n  } catch (e) { document.getElementById('sur_tiendas').innerHTML = `<span style=\"color:var(--copper);\">${escapeHtml(e.message)}</span>`; }\n}\nfunction _surLeer() {",
   "    if (!SUR.cedis && SUR.op.cedis_sugerido) SUR.cedis = String(SUR.op.cedis_sugerido);\n    document.getElementById('sur_cedis').innerHTML = '<option value=\"\">— sin CEDIS —</option>' + alms.map(a => `<option value=\"${a.id}\" ${String(a.id) === SUR.cedis ? 'selected' : ''}>${escapeHtml(a.nombre)}</option>`).join('');\n    document.getElementById('sur_tiendas').innerHTML = alms.filter(a => !a.es_cedis).map(a => `<label style=\"display:inline-flex; gap:4px; align-items:center; margin:2px 10px 2px 0; color:var(--text);\">\n      <input type=\"checkbox\" class=\"sur_t\" value=\"${a.id}\" ${SUR.tiendas.includes(a.id) ? 'checked' : ''} style=\"width:auto;\" />${escapeHtml(a.nombre)}${a.eventos ? ' <span style=\"font-size:10px; color:var(--muted);\">(eventos: no se surte)</span>' : ''}</label>`).join('');\n  } catch (e) { document.getElementById('sur_tiendas').innerHTML = `<span style=\"color:var(--copper);\">${escapeHtml(e.message)}</span>`; }\n}\nfunction _surLeer() {"
  ],
  [
   "  document.getElementById('sur_cuerpo').innerHTML = `\n    <div style=\"font-size:12px; color:var(--muted); margin-bottom:8px;\">Ventas del ${escapeHtml(r.desde)} al ${escapeHtml(r.hasta)} (${r.dias} días) · surtir para ${r.semanas} semana${r.semanas === 1 ? '' : 's'} de días hábiles ·\n      Sucursales: ${escapeHtml(r.tiendas.map(t => t.nombre).join(', '))} · CEDIS: ${escapeHtml((r.cedis || {}).nombre || '—')} · ${s.articulos} artículos con venta o traspasos\n      <div style=\"margin-top:4px;\">📅 Días que abrió cada sucursal: ${(r.dias_habiles || []).map(x => `<b>${escapeHtml(x.sucursal)}</b> ${x.dias_que_abrio} (${x.por_semana}/semana)`).join(' · ')}</div></div>\n    <div style=\"display:flex; gap:6px; flex-wrap:wrap; margin-bottom:10px;\">\n      ${SUR_SECCIONES.map(([k, t]) => `<button class=\"${SUR.vista === k ? 'primary' : 'secondary'}\" style=\"font-size:12px;\" onclick=\"SUR.vista='${k}'; pintarSurtido()\">${t} <b>(${cuenta[k]})</b></button>`).join('')}\n    </div>",
   "  document.getElementById('sur_cuerpo').innerHTML = `\n    <div style=\"font-size:12px; color:var(--muted); margin-bottom:8px;\">Ventas del ${escapeHtml(r.desde)} al ${escapeHtml(r.hasta)} (${r.dias} días) · surtir para ${r.semanas} semana${r.semanas === 1 ? '' : 's'} de días hábiles ·\n      Sucursales: ${escapeHtml(r.tiendas.map(t => t.nombre).join(', '))} · CEDIS: ${escapeHtml((r.cedis || {}).nombre || '—')} · ${s.articulos} artículos con venta o traspasos\n      <div style=\"margin-top:4px;\">📅 Días que abrió cada sucursal: ${(r.dias_habiles || []).map(x => `<b>${escapeHtml(x.sucursal)}</b> ${x.dias_que_abrio} (${x.por_semana}/semana)`).join(' · ')}</div>\n      ${(r.no_se_surten || []).length ? `<div style=\"margin-top:4px; color:#e8a33d;\">🚫 No se surten: ${r.no_se_surten.map(x => `<b>${escapeHtml(x.sucursal)}</b> (${escapeHtml(x.motivo)})`).join(' · ')}</div>` : ''}</div>\n    <div style=\"display:flex; gap:6px; flex-wrap:wrap; margin-bottom:10px;\">\n      ${SUR_SECCIONES.map(([k, t]) => `<button class=\"${SUR.vista === k ? 'primary' : 'secondary'}\" style=\"font-size:12px;\" onclick=\"SUR.vista='${k}'; pintarSurtido()\">${t} <b>(${cuenta[k]})</b></button>`).join('')}\n    </div>"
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
