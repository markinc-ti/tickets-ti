# -*- coding: utf-8 -*-
"""Revisión general: corrige la ventana 'Guía de paquetería' de Cotizaciones (chocaba con Estudiantes) y acelera la Sugerencia de compras con 1 año (venta por semana)."""
import os, sys

NOMBRE = 'fix_revision_general.py'
CARPETA = 'tickets-ti'
MARCA = 'frontend/index.html'

ARCHIVOS = {
 "frontend/index.html": [
  [
   "  ['traspaso_frecuente', '🔄 Piden traspaso y sí venden', 'Traspasos entre sucursales (lo que manda CEDIS no cuenta). Dejarles un mínimo fijo y que lo mande CEDIS.'],\n  ['traspaso_no_vende', '⚠️ Piden traspaso y NO venden', 'Traspasos de otras sucursales (lo que manda CEDIS no cuenta). No pedir más y mover lo que tienen a donde sí se vende.'],\n  ['parado', '💤 Parado', 'Tiene existencia y no se vendió en ninguna sucursal en el periodo: no comprar.'],\n  ['atipicas', '🧾 Ventas atípicas', 'Ventas que no se usaron para calcular: esporádicas (vendió en menos de 3 días del periodo, ej. una sola venta grande) o días que vendió mucho más de lo normal (se tomó solo el tope).'],\n];\nasync function abrirSurtido() {\n  document.getElementById('modalContent').innerHTML = `",
   "  ['traspaso_frecuente', '🔄 Piden traspaso y sí venden', 'Traspasos entre sucursales (lo que manda CEDIS no cuenta). Dejarles un mínimo fijo y que lo mande CEDIS.'],\n  ['traspaso_no_vende', '⚠️ Piden traspaso y NO venden', 'Traspasos de otras sucursales (lo que manda CEDIS no cuenta). No pedir más y mover lo que tienen a donde sí se vende.'],\n  ['parado', '💤 Parado', 'Tiene existencia y no se vendió en ninguna sucursal en el periodo: no comprar.'],\n  ['atipicas', '🧾 Ventas atípicas', 'Ventas que no se usaron para calcular: esporádicas (vendió en menos de 3 semanas del periodo, ej. una sola venta grande) o semanas que vendió mucho más de lo normal (se tomó solo el tope).'],\n];\nasync function abrirSurtido() {\n  document.getElementById('modalContent').innerHTML = `"
  ],
  [
   "  const q = _surLeer();\n  if (!(SUR.tiendas || []).length) { alert('Marca al menos una sucursal.'); return; }\n  const cuerpo = document.getElementById('sur_cuerpo');\n  cuerpo.innerHTML = '<p style=\"font-size:12px; color:var(--muted);\">Leyendo ventas, existencias y traspasos de Microsip… (con un año puede tardar 1 a 2 minutos; después, cambiar las semanas o bajar el PDF/Excel es rápido)</p>';\n  try { SUR.r = await api(`/api/microsip/surtido?${q}`); pintarSurtido(); }\n  catch (e) { cuerpo.innerHTML = `<p style=\"color:var(--copper);\">${escapeHtml(e.message)}</p>`; }\n}",
   "  const q = _surLeer();\n  if (!(SUR.tiendas || []).length) { alert('Marca al menos una sucursal.'); return; }\n  const cuerpo = document.getElementById('sur_cuerpo');\n  cuerpo.innerHTML = '<p style=\"font-size:12px; color:var(--muted);\">Leyendo ventas, existencias y traspasos de Microsip… (con un año puede tardar un par de minutos; después, durante 20 minutos, cambiar las semanas o bajar el PDF/Excel es rápido)</p>';\n  try { SUR.r = await api(`/api/microsip/surtido?${q}`); pintarSurtido(); }\n  catch (e) { cuerpo.innerHTML = `<p style=\"color:var(--copper);\">${escapeHtml(e.message)}</p>`; }\n}"
  ],
  [
   "    traspaso_frecuente: [['Sucursal', x => `<b>${escapeHtml(x.sucursal)}</b>`], ['Artículo', x => escapeHtml(x.articulo)], ['Traspasos', x => _surNum(x.traspasos)], ['Recibió', x => _surNum(x.recibido)], ['Vendió', x => _surNum(x.vendido)], ['Tiene', x => _surNum(x.existencia)], ['De dónde vino', x => escapeHtml(x.de_donde)], ['Recomendación', x => escapeHtml(x.recomendacion)]],\n    traspaso_no_vende: [['Sucursal', x => `<b>${escapeHtml(x.sucursal)}</b>`], ['Artículo', x => escapeHtml(x.articulo)], ['Traspasos', x => _surNum(x.traspasos)], ['Recibió', x => _surNum(x.recibido)], ['Vendió', x => `<b style=\"color:var(--copper);\">${_surNum(x.vendido)}</b>`], ['Tiene', x => _surNum(x.existencia)], ['De dónde vino', x => escapeHtml(x.de_donde)], ['Recomendación', x => escapeHtml(x.recomendacion)]],\n    parado: [['Sucursal', x => `<b>${escapeHtml(x.sucursal)}</b>`], ['Artículo', x => escapeHtml(x.articulo)], ['Clave', x => escapeHtml(x.clave || '')], ['Existencia', x => _surNum(x.existencia)], ['Recomendación', x => escapeHtml(x.recomendacion)]],\n    atipicas: [['Sucursal', x => `<b>${escapeHtml(x.sucursal)}</b>`], ['Artículo', x => `${escapeHtml(x.articulo)}<div style=\"font-size:10px; color:var(--muted);\">${escapeHtml(x.clave || '')}</div>`], ['Fecha', x => escapeHtml(x.fecha)], ['Piezas ese día', x => `<b>${_surNum(x.piezas)}</b>`], ['Se tomaron', x => _surNum(x.se_tomaron)], ['Por qué', x => escapeHtml(x.motivo)]],\n  }[sec[0]];\n  const max = 300;\n  document.getElementById('sur_cuerpo').innerHTML = `",
   "    traspaso_frecuente: [['Sucursal', x => `<b>${escapeHtml(x.sucursal)}</b>`], ['Artículo', x => escapeHtml(x.articulo)], ['Traspasos', x => _surNum(x.traspasos)], ['Recibió', x => _surNum(x.recibido)], ['Vendió', x => _surNum(x.vendido)], ['Tiene', x => _surNum(x.existencia)], ['De dónde vino', x => escapeHtml(x.de_donde)], ['Recomendación', x => escapeHtml(x.recomendacion)]],\n    traspaso_no_vende: [['Sucursal', x => `<b>${escapeHtml(x.sucursal)}</b>`], ['Artículo', x => escapeHtml(x.articulo)], ['Traspasos', x => _surNum(x.traspasos)], ['Recibió', x => _surNum(x.recibido)], ['Vendió', x => `<b style=\"color:var(--copper);\">${_surNum(x.vendido)}</b>`], ['Tiene', x => _surNum(x.existencia)], ['De dónde vino', x => escapeHtml(x.de_donde)], ['Recomendación', x => escapeHtml(x.recomendacion)]],\n    parado: [['Sucursal', x => `<b>${escapeHtml(x.sucursal)}</b>`], ['Artículo', x => escapeHtml(x.articulo)], ['Clave', x => escapeHtml(x.clave || '')], ['Existencia', x => _surNum(x.existencia)], ['Recomendación', x => escapeHtml(x.recomendacion)]],\n    atipicas: [['Sucursal', x => `<b>${escapeHtml(x.sucursal)}</b>`], ['Artículo', x => `${escapeHtml(x.articulo)}<div style=\"font-size:10px; color:var(--muted);\">${escapeHtml(x.clave || '')}</div>`], ['Semana del', x => escapeHtml(x.fecha)], ['Piezas esa semana', x => `<b>${_surNum(x.piezas)}</b>`], ['Se tomaron', x => _surNum(x.se_tomaron)], ['Por qué', x => escapeHtml(x.motivo)]],\n  }[sec[0]];\n  const max = 300;\n  document.getElementById('sur_cuerpo').innerHTML = `"
  ],
  [
   "              servicios: env.servicio_id ? [{ clave_servicio: `${paq}:${env.servicio_id}`, paqueteria: paq, paqueteria_nombre: env.paqueteria_nombre || 'Estafeta',\n                                             servicio_id: env.servicio_id, servicio: env.servicio || env.servicio_id }] : [],\n              contenido: 'Equipo dental', error: '', rastreo: {} };\n    est_render();\n  } catch (e) {\n    document.getElementById('modalContent').innerHTML = `<button class=\"close-btn\" onclick=\"cerrarModal()\">cerrar</button><div class=\"cv-aviso\">⚠️ ${escapeHtml(e.message)}</div>`;\n  }",
   "              servicios: env.servicio_id ? [{ clave_servicio: `${paq}:${env.servicio_id}`, paqueteria: paq, paqueteria_nombre: env.paqueteria_nombre || 'Estafeta',\n                                             servicio_id: env.servicio_id, servicio: env.servicio || env.servicio_id }] : [],\n              contenido: 'Equipo dental', error: '', rastreo: {} };\n    estg_render();\n  } catch (e) {\n    document.getElementById('modalContent').innerHTML = `<button class=\"close-btn\" onclick=\"cerrarModal()\">cerrar</button><div class=\"cv-aviso\">⚠️ ${escapeHtml(e.message)}</div>`;\n  }"
  ],
  [
   "  return (EST_G.servicios || []).find(s => s.clave_servicio === EST_G.clave) || null;\n}\n\nfunction est_render() {\n  const g = EST_G, d = g.d;\n  const sel = est_servicioSel();\n  const simuladas = (d.paqueterias || []).filter(p => p.estado.simulado).map(p => p.nombre);",
   "  return (EST_G.servicios || []).find(s => s.clave_servicio === EST_G.clave) || null;\n}\n\nfunction estg_render() {\n  const g = EST_G, d = g.d;\n  const sel = est_servicioSel();\n  const simuladas = (d.paqueterias || []).filter(p => p.estado.simulado).map(p => p.nombre);"
  ],
  [
   "      if ((r.errores || []).length) g.error = r.errores.map(x => `${x.paqueteria_nombre}: ${x.error}`).join(' · ');\n    } catch (e) { g.error = e.message; }\n  });\n  est_render();\n}\n\nasync function est_generar(btn) {\n  const g = EST_G, s = est_servicioSel();\n  if (!s) { g.error = 'Elige la paquetería y el servicio (botón \"Ver servicios\").'; est_render(); return; }\n  if (!confirm(`¿Generar la guía con ${s.paqueteria_nombre}? La paquetería la cobra a tu cuenta.`)) return;\n  await conBloqueoDeBoton(btn, async () => {\n    g.error = '';",
   "      if ((r.errores || []).length) g.error = r.errores.map(x => `${x.paqueteria_nombre}: ${x.error}`).join(' · ');\n    } catch (e) { g.error = e.message; }\n  });\n  estg_render();\n}\n\nasync function est_generar(btn) {\n  const g = EST_G, s = est_servicioSel();\n  if (!s) { g.error = 'Elige la paquetería y el servicio (botón \"Ver servicios\").'; estg_render(); return; }\n  if (!confirm(`¿Generar la guía con ${s.paqueteria_nombre}? La paquetería la cobra a tu cuenta.`)) return;\n  await conBloqueoDeBoton(btn, async () => {\n    g.error = '';"
  ],
  [
   "      await est_descargarPdf(r.id, r.numero_guia);\n    } catch (e) { g.error = e.message; }\n  });\n  est_render();\n}\n\nasync function est_descargarPdf(guiaId, numero) {",
   "      await est_descargarPdf(r.id, r.numero_guia);\n    } catch (e) { g.error = e.message; }\n  });\n  estg_render();\n}\n\nasync function est_descargarPdf(guiaId, numero) {"
  ],
  [
   "    try { EST_G.rastreo[guiaId] = await api(`/api/paqueteria/guias/${guiaId}/rastreo`); }\n    catch (e) { EST_G.error = e.message; }\n  });\n  est_render();\n}\n\n// ---------- Conceptos libres (envío, paquetería, instalación…) ----------",
   "    try { EST_G.rastreo[guiaId] = await api(`/api/paqueteria/guias/${guiaId}/rastreo`); }\n    catch (e) { EST_G.error = e.message; }\n  });\n  estg_render();\n}\n\n// ---------- Conceptos libres (envío, paquetería, instalación…) ----------"
  ]
 ],
 "backend/microsip_surtido.py": [
  [
   "# Tipos de documento de Punto de venta que son venta real. Visto en la base real (nov 2026): \"O\" = orden del mostrador\n# que se convierte en ticket \"V\" (liga O->V); \"T\" = pendiente que pasa a \"O\"; las facturas \"F\" salen de tickets (V->F)\n# y no traen almacén. Por eso solo cuentan V (y F que no venga de un ticket); D resta.\nTIPOS_PV_VENTA = (\"V\", \"F\")\n\n\ndef _diag_pv(cur, desde, hasta, cancel, diag):",
   "# Tipos de documento de Punto de venta que son venta real. Visto en la base real (nov 2026): \"O\" = orden del mostrador\n# que se convierte en ticket \"V\" (liga O->V); \"T\" = pendiente que pasa a \"O\"; las facturas \"F\" salen de tickets (V->F)\n# y no traen almacén. Por eso solo cuentan V (y F que no venga de un ticket); D resta.\nTIPOS_PV_VENTA = (\"V\",)   # las F de Punto de venta salen de tickets y no traen almacén\n\n\ndef _diag_pv(cur, desde, hasta, cancel, diag):"
  ],
  [
   "    diag[\"detalle_pv\"] = d\n\n\ndef _ventas(cur, desde, hasta, corte_reciente, diag, detalle_pv=False):\n    \"\"\"{(almacen, articulo): {\"u\": unidades, \"dias\": set(fechas), \"u30\": unidades recientes}}\"\"\"\n    v = {}\n\n    def sumar(alm, art, fecha, u):\n        if not alm or not art:",
   "    diag[\"detalle_pv\"] = d\n\n\nLUNES_BASE = date(2000, 1, 3)   # lunes: las semanas se cuentan desde aquí\n\n\ndef _lunes(n):\n    return LUNES_BASE + timedelta(days=int(n) * 7)\n\n\ndef _ventas(cur, desde, hasta, corte_reciente, diag, detalle_pv=False):\n    \"\"\"{(almacen, articulo): {\"u\": unidades, \"dias\": set(semanas), \"u30\": unidades recientes, \"por_dia\": {lunes: u}}}\n    Para que un año completo sea rápido, la venta se trae SUMADA POR SEMANA (lunes a domingo) y no por día.\n    Aparte se leen los días que abrió cada almacén (para los días hábiles).\"\"\"\n    v = {}\n    abiertos = {}\n\n    def sumar(alm, art, fecha, u):\n        if not alm or not art:"
  ],
  [
   "            # vienen de la orden \"O\" del mostrador, y esos sí son la venta).\n            excluir = \" AND NOT (p.TIPO_DOCTO = 'F' AND EXISTS (SELECT 1 FROM DOCTOS_PV_LIGAS l WHERE l.DOCTO_PV_DEST_ID = p.DOCTO_PV_ID))\"\n            diag[\"pv_ligas\"] = True\n        tipos = \",\".join(f\"'{x}'\" for x in TIPOS_PV_VENTA + (\"D\",))\n        cur.execute(f\"\"\"SELECT p.ALMACEN_ID, d.ARTICULO_ID, p.FECHA, p.TIPO_DOCTO, SUM(d.UNIDADES)\n                        FROM DOCTOS_PV p JOIN DOCTOS_PV_DET d ON d.DOCTO_PV_ID = p.DOCTO_PV_ID\n                        WHERE p.TIPO_DOCTO IN ({tipos}) AND p.FECHA >= ? AND p.FECHA <= ?{cancel}{excluir}\n                        GROUP BY p.ALMACEN_ID, d.ARTICULO_ID, p.FECHA, p.TIPO_DOCTO\"\"\", (desde, hasta))\n        for alm, art, fecha, tipo, u in cur.fetchall():\n            u = float(u or 0)\n            tipo = _t(tipo) or \"\"\n            sumar(alm, art, fecha, -abs(u) if tipo == \"D\" else u)\n\n    # Ventas: facturas y remisiones (sin contar dos veces la factura que sale de una remisión)\n    cols_ve = _cols(cur, \"DOCTOS_VE\")",
   "            # vienen de la orden \"O\" del mostrador, y esos sí son la venta).\n            excluir = \" AND NOT (p.TIPO_DOCTO = 'F' AND EXISTS (SELECT 1 FROM DOCTOS_PV_LIGAS l WHERE l.DOCTO_PV_DEST_ID = p.DOCTO_PV_ID))\"\n            diag[\"pv_ligas\"] = True\n        tipos = \",\".join(f\"'{x}'\" for x in TIPOS_PV_VENTA)\n        if \"F\" not in TIPOS_PV_VENTA:\n            excluir = \"\"\n        cur.execute(f\"\"\"SELECT p.ALMACEN_ID, d.ARTICULO_ID, DATEDIFF(DAY FROM DATE '{LUNES_BASE.isoformat()}' TO p.FECHA) / 7,\n                               SUM(CASE WHEN p.TIPO_DOCTO = 'D' THEN -ABS(d.UNIDADES) ELSE d.UNIDADES END)\n                        FROM DOCTOS_PV p JOIN DOCTOS_PV_DET d ON d.DOCTO_PV_ID = p.DOCTO_PV_ID\n                        WHERE p.TIPO_DOCTO IN ({tipos}, 'D') AND p.FECHA >= ? AND p.FECHA <= ?{cancel}{excluir}\n                        GROUP BY 1, 2, 3\"\"\", (desde, hasta))\n        for alm, art, sem, u in cur.fetchall():\n            sumar(alm, art, _lunes(sem), float(u or 0))\n        cur.execute(f\"\"\"SELECT p.ALMACEN_ID, p.FECHA FROM DOCTOS_PV p\n                        WHERE p.TIPO_DOCTO IN ({tipos}) AND p.FECHA >= ? AND p.FECHA <= ?{cancel} GROUP BY 1, 2\"\"\", (desde, hasta))\n        for alm, f in cur.fetchall():\n            abiertos.setdefault(alm, set()).add(f)\n\n    # Ventas: facturas y remisiones (sin contar dos veces la factura que sale de una remisión)\n    cols_ve = _cols(cur, \"DOCTOS_VE\")"
  ],
  [
   "        if _cols(cur, \"DOCTOS_VE_LIGAS\") >= {\"DOCTO_VE_FTE_ID\", \"DOCTO_VE_DEST_ID\"}:\n            excluir = (\" AND NOT (p.TIPO_DOCTO = 'F' AND EXISTS (SELECT 1 FROM DOCTOS_VE_LIGAS l JOIN DOCTOS_VE r\"\n                       \" ON r.DOCTO_VE_ID = l.DOCTO_VE_FTE_ID WHERE l.DOCTO_VE_DEST_ID = p.DOCTO_VE_ID AND r.TIPO_DOCTO = 'R'))\")\n        cur.execute(f\"\"\"SELECT p.ALMACEN_ID, d.ARTICULO_ID, p.FECHA, SUM(d.UNIDADES)\n                        FROM DOCTOS_VE p JOIN DOCTOS_VE_DET d ON d.DOCTO_VE_ID = p.DOCTO_VE_ID\n                        WHERE p.TIPO_DOCTO IN ('F', 'R') AND p.FECHA >= ? AND p.FECHA <= ?{cancel}{excluir}\n                        GROUP BY p.ALMACEN_ID, d.ARTICULO_ID, p.FECHA\"\"\", (desde, hasta))\n        n = 0\n        for alm, art, fecha, u in cur.fetchall():\n            sumar(alm, art, fecha, float(u or 0)); n += 1\n        diag[\"renglones_ventas_ve\"] = n\n    return v\n\n\ndef _existencias(cur):",
   "        if _cols(cur, \"DOCTOS_VE_LIGAS\") >= {\"DOCTO_VE_FTE_ID\", \"DOCTO_VE_DEST_ID\"}:\n            excluir = (\" AND NOT (p.TIPO_DOCTO = 'F' AND EXISTS (SELECT 1 FROM DOCTOS_VE_LIGAS l JOIN DOCTOS_VE r\"\n                       \" ON r.DOCTO_VE_ID = l.DOCTO_VE_FTE_ID WHERE l.DOCTO_VE_DEST_ID = p.DOCTO_VE_ID AND r.TIPO_DOCTO = 'R'))\")\n        cur.execute(f\"\"\"SELECT p.ALMACEN_ID, d.ARTICULO_ID, DATEDIFF(DAY FROM DATE '{LUNES_BASE.isoformat()}' TO p.FECHA) / 7, SUM(d.UNIDADES)\n                        FROM DOCTOS_VE p JOIN DOCTOS_VE_DET d ON d.DOCTO_VE_ID = p.DOCTO_VE_ID\n                        WHERE p.TIPO_DOCTO IN ('F', 'R') AND p.FECHA >= ? AND p.FECHA <= ?{cancel}{excluir}\n                        GROUP BY 1, 2, 3\"\"\", (desde, hasta))\n        n = 0\n        for alm, art, sem, u in cur.fetchall():\n            sumar(alm, art, _lunes(sem), float(u or 0)); n += 1\n        diag[\"renglones_ventas_ve\"] = n\n        cur.execute(f\"\"\"SELECT p.ALMACEN_ID, p.FECHA FROM DOCTOS_VE p\n                        WHERE p.TIPO_DOCTO IN ('F', 'R') AND p.FECHA >= ? AND p.FECHA <= ?{cancel} GROUP BY 1, 2\"\"\", (desde, hasta))\n        for alm, f in cur.fetchall():\n            abiertos.setdefault(alm, set()).add(f)\n    return v, abiertos\n\n\ndef _existencias(cur):"
  ],
  [
   "    return f\"{s:.1f} semanas\".replace(\".0 \", \" \")\n\n\ndef dias_abiertos(ventas):\n    \"\"\"Días que abrió cada almacén en el periodo = días con al menos una venta de cualquier artículo.\n    Así no cuentan domingos, festivos, vacaciones ni días que la sucursal estuvo cerrada.\"\"\"\n    dias = {}\n    for (alm, _), v in ventas.items():\n        for f, u in v.get(\"por_dia\", {}).items():\n            if u > 0:\n                dias.setdefault(alm, set()).add(f)\n    return {a: len(d) for a, d in dias.items()}\n\n\ndef habiles_por_semana(ventas, hasta):\n    \"\"\"Días hábiles por semana de cada almacén, contados desde su primer día con venta en el periodo\n    (una sucursal nueva no se castiga por las semanas en que todavía no existía).\"\"\"\n    dias = {}\n    for (alm, _), v in ventas.items():\n        for f, u in v.get(\"por_dia\", {}).items():\n            if u > 0:\n                dias.setdefault(alm, set()).add(f)\n    salida = {}\n    for a, d in dias.items():\n        primero = min(d)",
   "    return f\"{s:.1f} semanas\".replace(\".0 \", \" \")\n\n\ndef dias_abiertos(abiertos):\n    \"\"\"Días que abrió cada almacén en el periodo = días con al menos un ticket, factura o remisión.\n    Así no cuentan domingos, festivos, vacaciones ni días que la sucursal estuvo cerrada.\"\"\"\n    return {a: len(d) for a, d in (abiertos or {}).items()}\n\n\ndef habiles_por_semana(abiertos, hasta):\n    \"\"\"Días hábiles por semana de cada almacén, contados desde su primer día con venta en el periodo\n    (una sucursal nueva no se castiga por las semanas en que todavía no existía).\"\"\"\n    dias = abiertos or {}\n    salida = {}\n    for a, d in dias.items():\n        primero = min(d)"
  ],
  [
   "    return salida\n\n\nMIN_DIAS_VENTA = 3      # con menos días con venta en el periodo es venta esporádica\nTOPE_ESPORADICA = 2     # en venta esporádica cada día cuenta como máximo 2 piezas (venta normal de mostrador)\nFACTOR_ATIPICO = 3      # un día que vende más de 3 veces lo normal (mediana) se recorta a ese tope\n\n\ndef ajustar_venta(v, ignorar_atipicas=True):",
   "    return salida\n\n\nMIN_DIAS_VENTA = 3      # con menos de 3 SEMANAS con venta en el periodo es venta esporádica\nTOPE_ESPORADICA = 2     # en venta esporádica cada semana cuenta como máximo 2 piezas (venta normal de mostrador)\nFACTOR_ATIPICO = 3      # una semana que vende más de 3 veces lo normal (mediana) se recorta a ese tope\n\n\ndef ajustar_venta(v, ignorar_atipicas=True):"
  ],
  [
   "\n\ndef calcular(ventas, existencias, traspasos, info, nombres_alm, tiendas, cedis, dias, semanas, dias_recientes, texto=None,\n             lineas=None, min_traspasos=3, ignorar_atipicas=True, hasta=None):\n    \"\"\"semanas = para cuántas semanas surtir. Todo se mide en DÍAS HÁBILES de cada sucursal (los días que abrió).\"\"\"\n    tiendas = [t for t in tiendas if t != cedis]\n    abiertos = dias_abiertos(ventas)\n    por_sem = habiles_por_semana(ventas, hasta or date.today())\n    abre = {t: por_sem.get(t, 6.0) for t in list(tiendas) + ([cedis] if cedis else [])}   # días hábiles por semana\n    habiles = {t: max(1, abiertos.get(t, 0)) for t in abre}\n    arts = set()",
   "\n\ndef calcular(ventas, existencias, traspasos, info, nombres_alm, tiendas, cedis, dias, semanas, dias_recientes, texto=None,\n             lineas=None, min_traspasos=3, ignorar_atipicas=True, hasta=None, abiertos_sets=None):\n    \"\"\"semanas = para cuántas semanas surtir. Todo se mide en DÍAS HÁBILES de cada sucursal (los días que abrió).\"\"\"\n    tiendas = [t for t in tiendas if t != cedis]\n    abiertos = dias_abiertos(abiertos_sets)\n    por_sem = habiles_por_semana(abiertos_sets, hasta or date.today())\n    abre = {t: por_sem.get(t, 6.0) for t in list(tiendas) + ([cedis] if cedis else [])}   # días hábiles por semana\n    habiles = {t: max(1, abiertos.get(t, 0)) for t in abre}\n    arts = set()"
  ],
  [
   "                atipicas.append({\"articulo_id\": a, \"clave\": i[\"clave\"], \"articulo\": i[\"nombre\"], \"sucursal\": nom(t),\n                                 \"fecha\": fch.isoformat() if hasattr(fch, \"isoformat\") else str(fch), \"piezas\": pzs,\n                                 \"se_tomaron\": round(tope, 1),\n                                 \"motivo\": (f\"Solo vendió en {len(v['dias'])} día(s) de {dias} (venta esporádica): se tomaron {tope:,.0f} pzas de ese día.\"\n                                            if esporadica else f\"Ese día vendió {pzs:,.0f} y en un día normal vende {med:,.0f}: solo se tomaron {tope:,.0f}.\")})\n            vd = u / habiles[t]                     # venta por día hábil\n            cob_t = semanas * abre[t]                # días hábiles a cubrir en esta sucursal\n            e = max(0.0, existencias.get((t, a), 0.0))",
   "                atipicas.append({\"articulo_id\": a, \"clave\": i[\"clave\"], \"articulo\": i[\"nombre\"], \"sucursal\": nom(t),\n                                 \"fecha\": fch.isoformat() if hasattr(fch, \"isoformat\") else str(fch), \"piezas\": pzs,\n                                 \"se_tomaron\": round(tope, 1),\n                                 \"motivo\": (f\"Solo vendió en {len(v['dias'])} semana(s) del periodo (venta esporádica): de esa semana se tomaron {tope:,.0f} pzas.\"\n                                            if esporadica else f\"Esa semana vendió {pzs:,.0f} y en una semana normal vende {med:,.0f}: solo se tomaron {tope:,.0f}.\")})\n            vd = u / habiles[t]                     # venta por día hábil\n            cob_t = semanas * abre[t]                # días hábiles a cubrir en esta sucursal\n            e = max(0.0, existencias.get((t, a), 0.0))"
  ],
  [
   "            if e <= 0:\n                continue\n            if f[\"vendido\"] <= 0:\n                sobra[t] = {\"cant\": e, \"motivo\": (f\"casi no lo vende (solo en {f['dias_con_venta']} día(s) de {dias})\" if f[\"vendido_real\"] > 0\n                                                  else f\"no vendió ninguna en {dias} días\")}\n            elif f[\"cobertura\"] and f[\"cobertura\"] > f[\"cob_t\"] * 3:\n                extra = e - 2 * f[\"objetivo\"]",
   "            if e <= 0:\n                continue\n            if f[\"vendido\"] <= 0:\n                sobra[t] = {\"cant\": e, \"motivo\": (f\"casi no lo vende (solo en {f['dias_con_venta']} semana(s) del periodo)\" if f[\"vendido_real\"] > 0\n                                                  else f\"no vendió ninguna en {dias} días\")}\n            elif f[\"cobertura\"] and f[\"cobertura\"] > f[\"cob_t\"] * 3:\n                extra = e - 2 * f[\"objetivo\"]"
  ],
  [
   "        cur = con.cursor()\n        cur.execute(\"SELECT ALMACEN_ID, NOMBRE FROM ALMACENES\")\n        crudos = {i: (_t(n) or \"\") for i, n in cur.fetchall()}\n        ventas = _ventas(cur, desde, hasta, hasta - timedelta(days=29), diag, diagnostico)\n        existencias = _existencias(cur)\n        traspasos = _traspasos(cur, desde, hasta, diag)\n        ids = {a for (_, a) in ventas} | {t[\"articulo\"] for t in traspasos} | {a for (_, a) in existencias}\n        info = _articulos(cur, ids)\n    finally:\n        con.close()\n    datos = {\"crudos\": crudos, \"ventas\": ventas, \"existencias\": existencias, \"traspasos\": traspasos, \"info\": info, \"diag\": diag}\n    _CACHE[clave] = (time.time(), datos)\n    return datos\n",
   "        cur = con.cursor()\n        cur.execute(\"SELECT ALMACEN_ID, NOMBRE FROM ALMACENES\")\n        crudos = {i: (_t(n) or \"\") for i, n in cur.fetchall()}\n        ventas, abiertos_sets = _ventas(cur, desde, hasta, hasta - timedelta(days=29), diag, diagnostico)\n        existencias = _existencias(cur)\n        traspasos = _traspasos(cur, desde, hasta, diag)\n        ids = {a for (_, a) in ventas} | {t[\"articulo\"] for t in traspasos} | {a for (_, a) in existencias}\n        info = _articulos(cur, ids)\n    finally:\n        con.close()\n    datos = {\"crudos\": crudos, \"ventas\": ventas, \"abiertos\": abiertos_sets, \"existencias\": existencias, \"traspasos\": traspasos, \"info\": info, \"diag\": diag}\n    _CACHE[clave] = (time.time(), datos)\n    return datos\n"
  ],
  [
   "        con_venta = {alm for (alm, _), v in ventas.items() if v[\"u\"] > 0}\n        tiendas = sorted(a for a in con_venta if a != cedis and a != ALMACEN_TRANSITO_ID and not NO_TIENDA.search(crudos.get(a, \"\")))\n    res = calcular(ventas, existencias, traspasos, info, nombres, tiendas, cedis, dias, semanas, 30, texto, lineas, min_traspasos,\n                   ignorar_atipicas, hasta)\n    abiertos = dias_abiertos(ventas)\n    por_sem = habiles_por_semana(ventas, hasta)\n    res.update({\n        \"desde\": desde.isoformat(), \"hasta\": hasta.isoformat(), \"dias\": dias, \"semanas\": semanas, \"cobertura\": round(semanas * 7),\n        \"dias_habiles\": [{\"sucursal\": nombres.get(t, str(t)), \"dias_que_abrio\": abiertos.get(t, 0),",
   "        con_venta = {alm for (alm, _), v in ventas.items() if v[\"u\"] > 0}\n        tiendas = sorted(a for a in con_venta if a != cedis and a != ALMACEN_TRANSITO_ID and not NO_TIENDA.search(crudos.get(a, \"\")))\n    res = calcular(ventas, existencias, traspasos, info, nombres, tiendas, cedis, dias, semanas, 30, texto, lineas, min_traspasos,\n                   ignorar_atipicas, hasta, datos[\"abiertos\"])\n    abiertos = dias_abiertos(datos[\"abiertos\"])\n    por_sem = habiles_por_semana(datos[\"abiertos\"], hasta)\n    res.update({\n        \"desde\": desde.isoformat(), \"hasta\": hasta.isoformat(), \"dias\": dias, \"semanas\": semanas, \"cobertura\": round(semanas * 7),\n        \"dias_habiles\": [{\"sucursal\": nombres.get(t, str(t)), \"dias_que_abrio\": abiertos.get(t, 0),"
  ],
  [
   "     [(\"Sucursal\", \"sucursal\", 0.12), (\"Artículo\", \"articulo\", 0.40), (\"Clave\", \"clave\", 0.12), (\"Existencia\", \"existencia\", 0.08),\n      (\"Recomendación\", \"recomendacion\", 0.28)]),\n    (\"atipicas\", \"7. Ventas atípicas que no se tomaron en cuenta\",\n     \"Ventas esporádicas (vendió en menos de 3 días del periodo, ej. una sola venta grande) o días que vendió mucho más de lo normal. \"\n     \"No se usan para calcular la venta diaria, para no surtir ni comprar de más.\",\n     [(\"Sucursal\", \"sucursal\", 0.10), (\"Artículo\", \"articulo\", 0.30), (\"Clave\", \"clave\", 0.09), (\"Fecha\", \"fecha\", 0.08),\n      (\"Piezas ese día\", \"piezas\", 0.08), (\"Se tomaron\", \"se_tomaron\", 0.07), (\"Por qué\", \"motivo\", 0.28)]),\n]\n\n",
   "     [(\"Sucursal\", \"sucursal\", 0.12), (\"Artículo\", \"articulo\", 0.40), (\"Clave\", \"clave\", 0.12), (\"Existencia\", \"existencia\", 0.08),\n      (\"Recomendación\", \"recomendacion\", 0.28)]),\n    (\"atipicas\", \"7. Ventas atípicas que no se tomaron en cuenta\",\n     \"Ventas esporádicas (vendió en menos de 3 semanas del periodo, ej. una sola venta grande) o semanas que vendió mucho más de lo normal. \"\n     \"No se usan para calcular la venta diaria, para no surtir ni comprar de más.\",\n     [(\"Sucursal\", \"sucursal\", 0.10), (\"Artículo\", \"articulo\", 0.30), (\"Clave\", \"clave\", 0.09), (\"Semana del\", \"fecha\", 0.08),\n      (\"Piezas esa semana\", \"piezas\", 0.08), (\"Se tomaron\", \"se_tomaron\", 0.07), (\"Por qué\", \"motivo\", 0.28)]),\n]\n\n"
  ],
  [
   "    ws = wb.create_sheet(\"Detalle por sucursal\")\n    ws[\"A1\"] = \"Detalle por artículo y sucursal\"; ws[\"A1\"].font = Font(name=A, size=13, bold=True)\n    ws[\"A2\"] = _encabezado(r); ws[\"A2\"].font = Font(name=A, size=9, color=\"595959\")\n    hdr = [\"Artículo\", \"Clave\", \"Sucursal\", \"Vendió (sin atípicas)\", \"Venta por día hábil\", \"Días con venta\", \"Últimos 30 días\", \"Existencia\",\n           \"Le alcanza (días hábiles)\",\n           \"Objetivo\", \"Traspasos recibidos\", \"Pzas recibidas\", \"CEDIS tiene\", \"Vendió (todo)\"]\n    for i, c in enumerate(hdr, 1):",
   "    ws = wb.create_sheet(\"Detalle por sucursal\")\n    ws[\"A1\"] = \"Detalle por artículo y sucursal\"; ws[\"A1\"].font = Font(name=A, size=13, bold=True)\n    ws[\"A2\"] = _encabezado(r); ws[\"A2\"].font = Font(name=A, size=9, color=\"595959\")\n    hdr = [\"Artículo\", \"Clave\", \"Sucursal\", \"Vendió (sin atípicas)\", \"Venta por día hábil\", \"Semanas con venta\", \"Últimos 30 días\", \"Existencia\",\n           \"Le alcanza (días hábiles)\",\n           \"Objetivo\", \"Traspasos recibidos\", \"Pzas recibidas\", \"CEDIS tiene\", \"Vendió (todo)\"]\n    for i, c in enumerate(hdr, 1):"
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
