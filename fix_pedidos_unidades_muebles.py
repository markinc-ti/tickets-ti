# -*- coding: utf-8 -*-
"""Pedidos (módulo 📦 Pedidos y tarjeta del dash): filtros "🦷 Unidades" y "🪑 Muebles" (pedidos que llevan artículos
UNIDAD DENTAL… o MUEBLE…), y las órdenes de compra de mueble se marcan como "🪑 OC de mueble": no se mandan por correo,
así que no salen como "⚠ sin enviar". Solo lectura de Microsip. Correr con:  py -3 fix_pedidos_unidades_muebles.py"""
import os, sys

NOMBRE = 'fix_pedidos_unidades_muebles.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/pedidos_mk.py'

ARCHIVOS = {
 "backend/microsip_pedidos_pagos.py": [
  [
   "def parece_folio_oc(texto) -> bool:",
   "def tipos_articulos(cur, tabla_det, campo_doc, ids):\n    \"\"\"{doc_id: {\"unidades\": n, \"muebles\": n}}: unidades dentales (artículo \"UNIDAD DENTAL…\") y muebles (\"MUEBLE…\")\n    que trae cada documento (pedido de venta u orden de compra).\"\"\"\n    out = {}\n    for lote in _lotes(ids):\n        cur.execute(f\"\"\"SELECT d.{campo_doc}, a.NOMBRE, d.UNIDADES FROM {tabla_det} d\n                        JOIN ARTICULOS a ON a.ARTICULO_ID = d.ARTICULO_ID\n                        WHERE d.{campo_doc} IN ({','.join('?' * len(lote))})\n                          AND (UPPER(a.NOMBRE) STARTING WITH 'UNIDAD DENTAL' OR UPPER(a.NOMBRE) STARTING WITH 'MUEBLE')\"\"\", tuple(lote))\n        for did, nom, uni in cur.fetchall():\n            n = _t(nom).upper()\n            o = out.setdefault(did, {\"unidades\": 0, \"muebles\": 0})\n            if n.startswith(\"UNIDAD DENTAL\"):\n                o[\"unidades\"] += float(uni or 0)\n            elif n.startswith(\"MUEBLE\"):\n                o[\"muebles\"] += float(uni or 0)\n    return out\n\n\ndef parece_folio_oc(texto) -> bool:"
  ],
  [
   "        oc = {\"folio\": folio_visible(folio), \"fecha\": _d(fecha), \"estatus\": _EST_OC.get(_t(est), _t(est) or \"—\"),",
   "        oc = {\"id\": did, \"folio\": folio_visible(folio), \"fecha\": _d(fecha), \"estatus\": _EST_OC.get(_t(est), _t(est) or \"—\"),"
  ],
  [
   "        for k in claves_en_texto(desc) & claves:\n            out.setdefault(k, []).append(dict(oc))\n    return out, por_folio",
   "        for k in claves_en_texto(desc) & claves:\n            out.setdefault(k, []).append(dict(oc))\n    # OC de mueble (el carpintero): no se manda por correo, así que no cuenta como \"sin enviar\".\n    todas = [*por_folio.values(), *(o for v in out.values() for o in v)]\n    try:\n        tip = tipos_articulos(cur, \"DOCTOS_CM_DET\", \"DOCTO_CM_ID\", {o[\"id\"] for o in todas})\n    except Exception:\n        tip = {}\n    for o in todas:\n        o[\"es_mueble\"] = bool((tip.get(o[\"id\"]) or {}).get(\"muebles\"))\n        o[\"tipo\"] = \"Mueble\" if o[\"es_mueble\"] else \"Producto\"\n    return out, por_folio"
  ],
  [
   "        except Exception as e:\n            facts, errores[\"facturas/remisiones\"] = {}, str(e)[-200:]",
   "        except Exception as e:\n            facts, errores[\"facturas/remisiones\"] = {}, str(e)[-200:]\n        try:\n            tipos_ped = tipos_articulos(cur, \"DOCTOS_VE_DET\", \"DOCTO_VE_ID\", {p[\"docto_ve_id\"] for p in pedidos})\n        except Exception as e:\n            tipos_ped, errores[\"unidades/muebles\"] = {}, str(e)[-200:]"
  ],
  [
   "        p[\"ordenes_compra\"] = lista\n        p[\"oc\"] = \", \".join(f\"{o['folio']} ({o['estatus']})\" for o in lista) if lista else \"Sin OC\"\n        p[\"tiene_oc\"] = bool(lista)\n        env = [o for o in lista if o.get(\"enviado\")]\n        p[\"oc_enviada\"] = bool(env)\n        p[\"oc_envio\"] = (\"✉ Pedida al proveedor: \" + \", \".join(f\"{o['folio']} el {o['enviado_el'] or ''}\".strip() for o in env)) if env else (\n            \"Sin OC\" if not lista else \"⚠ OC sin enviar por correo al proveedor\")",
   "        p[\"ordenes_compra\"] = lista\n        tp = tipos_ped.get(p[\"docto_ve_id\"]) or {}\n        p[\"unidades\"], p[\"muebles\"] = tp.get(\"unidades\", 0), tp.get(\"muebles\", 0)\n        p[\"tipo_pedido\"] = \" + \".join(t for t, n in ((\"🦷 Unidad dental\", p[\"unidades\"]), (\"🪑 Mueble\", p[\"muebles\"])) if n)\n        p[\"oc\"] = \", \".join(f\"{o['folio']} ({'Mueble · ' if o.get('es_mueble') else ''}{o['estatus']})\" for o in lista) if lista else \"Sin OC\"\n        p[\"tiene_oc\"] = bool(lista)\n        normales = [o for o in lista if not o.get(\"es_mueble\")]\n        oc_mueble = [o for o in lista if o.get(\"es_mueble\")]\n        env = [o for o in normales if o.get(\"enviado\")]\n        p[\"oc_enviada\"] = bool(env)\n        p[\"oc_solo_mueble\"] = bool(oc_mueble) and not normales\n        p[\"oc_mueble\"] = \", \".join(o[\"folio\"] for o in oc_mueble)\n        base = (\"✉ Pedida al proveedor: \" + \", \".join(f\"{o['folio']} el {o['enviado_el'] or ''}\".strip() for o in env)) if env else (\n            \"⚠ OC sin enviar por correo al proveedor\" if normales else (\"\" if oc_mueble else \"Sin OC\"))\n        p[\"oc_envio\"] = \" · \".join(t for t in (base, f\"🪑 OC de mueble {p['oc_mueble']} (no se envía por correo)\" if oc_mueble else \"\") if t)"
  ]
 ],
 "backend/direccion.py": [
  [
   "\"oc_enviada\": x.get(\"oc_enviada\", False), \"facturacion\": x[\"facturacion\"],",
   "\"oc_enviada\": x.get(\"oc_enviada\", False), \"oc_solo_mueble\": x.get(\"oc_solo_mueble\", False), \"oc_mueble\": x.get(\"oc_mueble\", \"\"),\n              \"unidades\": x.get(\"unidades\", 0), \"muebles\": x.get(\"muebles\", 0), \"tipo_pedido\": x.get(\"tipo_pedido\", \"\"), \"facturacion\": x[\"facturacion\"],"
  ],
  [
   "                        {\"etiqueta\": \"⚠ Con OC pero sin enviar por correo\", \"valor\": sum(1 for x in ped if x[\"tiene_oc\"] and not x.get(\"oc_enviada\")), \"formato\": \"numero\"},",
   "                        {\"etiqueta\": \"⚠ Con OC pero sin enviar por correo\", \"valor\": sum(1 for x in ped if x[\"tiene_oc\"] and not x.get(\"oc_enviada\") and not x.get(\"oc_solo_mueble\")), \"formato\": \"numero\"},\n                        {\"etiqueta\": \"🦷 Pedidos con unidad dental\", \"valor\": sum(1 for x in ped if x.get(\"unidades\")), \"formato\": \"numero\"},\n                        {\"etiqueta\": \"🪑 Pedidos con mueble\", \"valor\": sum(1 for x in ped if x.get(\"muebles\")), \"formato\": \"numero\"},"
  ],
  [
   "                                                           _col(\"cliente\", \"Cliente\"), _col(\"entrega\", \"Entrega al cliente\"),",
   "                                                           _col(\"cliente\", \"Cliente\"), _col(\"tipo_pedido\", \"Unidad / mueble\"), _col(\"entrega\", \"Entrega al cliente\"),"
  ],
  [
   "                                                                               _col(\"proveedor\", \"Proveedor\"), _col(\"creada_por\", \"Creada por\"),",
   "                                                                               _col(\"tipo\", \"Tipo de OC\"), _col(\"proveedor\", \"Proveedor\"), _col(\"creada_por\", \"Creada por\"),"
  ],
  [
   "                                   \"creada_por\": o.get(\"creada_por\", \"\"), \"enviado\": bool(o.get(\"enviado\")),\n                                   \"envio\": \"Sí, se pidió al proveedor\" if o.get(\"enviado\") else \"No se ha enviado por correo\",",
   "                                   \"creada_por\": o.get(\"creada_por\", \"\"), \"enviado\": bool(o.get(\"enviado\")),\n                                   \"tipo\": \"🪑 Mueble\" if o.get(\"es_mueble\") else \"Producto\", \"es_mueble\": bool(o.get(\"es_mueble\")),\n                                   \"envio\": \"No aplica: OC de mueble (no se envía por correo)\" if o.get(\"es_mueble\") and not o.get(\"enviado\")\n                                            else (\"Sí, se pidió al proveedor\" if o.get(\"enviado\") else \"No se ha enviado por correo\"),"
  ]
 ],
 "frontend/index.html": [
  [
   "        <option value=\"ocenv\">✉ OC enviada al proveedor (correo)</option><option value=\"ocnoenv\">⚠ Con OC pero sin enviar por correo</option>",
   "        <option value=\"ocenv\">✉ OC enviada al proveedor (correo)</option><option value=\"ocnoenv\">⚠ Con OC pero sin enviar por correo</option>\n        <option value=\"unidades\">🦷 Pedidos con unidad dental</option><option value=\"muebles\">🪑 Pedidos con mueble</option>"
  ],
  [
   "    if (filtro === 'ocnoenv') return x.oc !== 'Sin OC' && !x.oc_enviada;",
   "    if (filtro === 'ocnoenv') return x.oc !== 'Sin OC' && !x.oc_enviada && !x.oc_solo_mueble;\n    if (filtro === 'unidades') return x.unidades > 0;\n    if (filtro === 'muebles') return x.muebles > 0;"
  ],
  [
   "          <td>${o.enviado ? `<span style=\"color:#16a34a; font-weight:600;\">✉ Sí, enviada por correo</span> el ${_ppagDH(o.enviado_el)}${o.correo ? `<div style=\"font-size:11px; color:var(--muted);\">a ${escapeHtml(o.correo)}</div>` : ''}`\n              : '<span style=\"color:#d97706; font-weight:600;\">⚠ No se ha enviado por correo</span>'}</td></tr>`).join('')}</table>`",
   "          <td>${o.enviado ? `<span style=\"color:#16a34a; font-weight:600;\">✉ Sí, enviada por correo</span> el ${_ppagDH(o.enviado_el)}${o.correo ? `<div style=\"font-size:11px; color:var(--muted);\">a ${escapeHtml(o.correo)}</div>` : ''}`\n              : o.es_mueble ? '<span style=\"color:#7c4a1e; font-weight:600;\">🪑 OC de mueble</span> <span style=\"font-size:11px; color:var(--muted);\">(no se envía por correo)</span>'\n              : '<span style=\"color:#d97706; font-weight:600;\">⚠ No se ha enviado por correo</span>'}</td></tr>`).join('')}</table>`"
  ],
  [
   "          <td>${x.oc === 'Sin OC' ? '<span style=\"color:var(--muted);\">Sin OC</span>' : `✅ ${escapeHtml(x.oc)}${x.oc_enviada\n            ? '<div style=\"font-size:10px; color:#16a34a; font-weight:600;\">✉ Pedida al proveedor</div>'\n            : '<div style=\"font-size:10px; color:#d97706; font-weight:600;\">⚠ Sin enviar por correo</div>'}`}</td>",
   "          <td>${x.oc === 'Sin OC' ? '<span style=\"color:var(--muted);\">Sin OC</span>' : `✅ ${escapeHtml(x.oc)}${x.oc_enviada\n            ? '<div style=\"font-size:10px; color:#16a34a; font-weight:600;\">✉ Pedida al proveedor</div>'\n            : x.oc_solo_mueble ? '' : '<div style=\"font-size:10px; color:#d97706; font-weight:600;\">⚠ Sin enviar por correo</div>'}${x.oc_mueble\n            ? `<div style=\"font-size:10px; color:#7c4a1e; font-weight:600;\">🪑 OC de mueble ${escapeHtml(x.oc_mueble)}</div>` : ''}`}${x.tipo_pedido\n            ? `<div style=\"font-size:10px; color:var(--muted);\">${escapeHtml(x.tipo_pedido)}</div>` : ''}</td>"
  ]
 ],
 "frontend/pedidos_mk.html": [
  [
   "  ['', 'Todos', x => true],",
   "  ['', 'Todos', x => true],\n  ['unidades', '🦷 Unidades', x => x.unidades > 0],\n  ['muebles', '🪑 Muebles', x => x.muebles > 0],"
  ],
  [
   "  ['ocnoenv', '⚠ OC sin enviar', x => x.oc !== 'Sin OC' && !x.oc_enviada],",
   "  ['ocnoenv', '⚠ OC sin enviar', x => x.oc !== 'Sin OC' && !x.oc_enviada && !x.oc_solo_mueble],"
  ],
  [
   "      <div><b>${esc(x.cliente)}</b>${x.sucursal ? `<div class=\"muted\">${esc(x.sucursal)}</div>` : ''}",
   "      <div><b>${esc(x.cliente)}</b>${x.sucursal ? `<div class=\"muted\">${esc(x.sucursal)}</div>` : ''}\n        ${x.unidades ? `<span class=\"tag uni\">🦷 ${x.unidades} unidad${x.unidades == 1 ? '' : 'es'} dental${x.unidades == 1 ? '' : 'es'}</span>` : ''}${x.muebles ? `<span class=\"tag mue\">🪑 ${x.muebles} mueble${x.muebles == 1 ? '' : 's'}</span>` : ''}"
  ],
  [
   "      <div>${x.oc === 'Sin OC' ? '<span class=\"tag no\">Sin orden de compra</span>' : `<span class=\"tag ok\">OC ${esc(x.oc)}</span><br>${x.oc_enviada ? '<span class=\"tag ok\">✉ Pedida al proveedor</span>' : '<span class=\"tag warn\">⚠ OC sin enviar por correo</span>'}`}",
   "      <div>${x.oc === 'Sin OC' ? '<span class=\"tag no\">Sin orden de compra</span>' : ocTags(x)}"
  ],
  [
   "function ver(folio) {",
   "function ocTags(x) {\n  const ocs = M.r.tablas[2].filas.filter(o => o.pedido === x.folio);\n  const prod = ocs.filter(o => !o.es_mueble), mue = ocs.filter(o => o.es_mueble);\n  let h = prod.map(o => `<span class=\"tag ok\">OC ${esc(o.oc)} · ${esc(o.estatus)}</span>`).join('');\n  if (prod.length) h += `<br>${x.oc_enviada ? '<span class=\"tag ok\">✉ Pedida al proveedor</span>' : '<span class=\"tag warn\">⚠ OC sin enviar por correo</span>'}`;\n  if (mue.length) h += `${prod.length ? '<br>' : ''}${mue.map(o => `<span class=\"tag mue\">🪑 OC de mueble ${esc(o.oc)} · ${esc(o.estatus)}</span>`).join('')}`;\n  return h || `<span class=\"tag ok\">OC ${esc(x.oc)}</span>`;\n}\n\nfunction ver(folio) {"
  ],
  [
   "<h3>Órdenes de compra</h3>${ocs.length ? `<table><tr><th>OC</th><th>Fecha</th><th>Estatus</th><th>Proveedor</th><th>Creada por</th><th>¿Se pidió al proveedor?</th></tr>\n      ${ocs.map(o => `<tr><td><b>${esc(o.oc)}</b></td><td>${fecha(o.fecha)}</td><td>${esc(o.estatus)}</td><td>${esc(o.proveedor)}</td><td>${esc(o.creada_por || '')}</td>\n        <td>${o.enviado ? `<span class=\"tag ok\">✉ Sí, enviada por correo</span> ${fechaHora(o.enviado_el)}${o.correo ? `<div class=\"muted\">a ${esc(o.correo)}</div>` : ''}` : '<span class=\"tag warn\">⚠ No se ha enviado por correo</span>'}</td></tr>`).join('')}</table>`",
   "<h3>Órdenes de compra</h3>${ocs.length ? `<table><tr><th>OC</th><th>Tipo</th><th>Fecha</th><th>Estatus</th><th>Proveedor</th><th>Creada por</th><th>¿Se pidió al proveedor?</th></tr>\n      ${ocs.map(o => `<tr><td><b>${esc(o.oc)}</b></td><td>${o.es_mueble ? '<span class=\"tag mue\">🪑 Mueble</span>' : 'Producto'}</td><td>${fecha(o.fecha)}</td><td>${esc(o.estatus)}</td><td>${esc(o.proveedor)}</td><td>${esc(o.creada_por || '')}</td>\n        <td>${o.enviado ? `<span class=\"tag ok\">✉ Sí, enviada por correo</span> ${fechaHora(o.enviado_el)}${o.correo ? `<div class=\"muted\">a ${esc(o.correo)}</div>` : ''}`\n          : o.es_mueble ? '<span class=\"muted\">No aplica: la OC de mueble no se envía por correo</span>' : '<span class=\"tag warn\">⚠ No se ha enviado por correo</span>'}</td></tr>`).join('')}</table>`"
  ],
  [
   "  .err { color: var(--rojo);",
   "  .tag.uni { background: #e8f0fe; color: #1a56c4; } .tag.mue { background: #f6ede4; color: #7c4a1e; }\n  .err { color: var(--rojo);"
  ],
  [
   "      ✉ = la orden de compra se mandó por correo al proveedor desde Microsip.",
   "      ✉ = la orden de compra se mandó por correo al proveedor desde Microsip; 🪑 = orden de compra de mueble (no se envía por correo, no cuenta como pendiente)."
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
