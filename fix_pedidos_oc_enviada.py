# -*- coding: utf-8 -*-
"""Pedidos: % pagado → la orden de compra ahora dice si ya se le pidió al proveedor: Microsip la marca como enviada por correo
(fecha, hora y correo). También completa con Microsip la OC que Compras captura en los datos particulares. Filtros nuevos:
"OC enviada al proveedor" y "Con OC pero sin enviar". Solo lectura de Microsip. Correr con:  py -3 fix_pedidos_oc_enviada.py"""
import os, sys

NOMBRE = 'fix_pedidos_oc_enviada.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_pedidos_pagos.py'

ARCHIVOS = {
 "backend/microsip_pedidos_pagos.py": [
  [
   "def _ordenes_compra(cur, claves, desde):\n    \"\"\"{clave_pedido: [orden, ...]} buscando el folio del pedido en la descripción de la OC.\"\"\"\n    out = {}\n    if not claves:\n        return out\n    cur.execute(\"\"\"SELECT c.DOCTO_CM_ID, c.FOLIO, c.FECHA, c.ESTATUS, c.DESCRIPCION, c.PROVEEDOR_ID\n                   FROM DOCTOS_CM c WHERE c.TIPO_DOCTO = 'O' AND COALESCE(c.ESTATUS, '') <> 'C' AND c.FECHA >= ?\"\"\", (desde,))\n    filas = cur.fetchall()\n    provs = {}\n    for _, _, _, _, desc, prov in filas:\n        if prov and claves_en_texto(desc) & claves:\n            provs[prov] = None\n    for lote in _lotes(provs):\n        cur.execute(f\"SELECT PROVEEDOR_ID, NOMBRE FROM PROVEEDORES WHERE PROVEEDOR_ID IN ({','.join('?' * len(lote))})\", tuple(lote))\n        for pid, nom in cur.fetchall():\n            provs[pid] = _t(nom)\n    for did, folio, fecha, est, desc, prov in filas:\n        for k in claves_en_texto(desc) & claves:\n            out.setdefault(k, []).append({\"folio\": folio_visible(folio), \"fecha\": _d(fecha), \"estatus\": _EST_OC.get(_t(est), _t(est) or \"—\"),\n                                          \"proveedor\": provs.get(prov) or \"\", \"descripcion\": _t(desc)})\n    return out\n\n\n",
   "def _fecha_hora(v):\n    if isinstance(v, datetime):\n        return v.strftime(\"%Y-%m-%d %H:%M\")\n    return _t(v)[:16].replace(\"T\", \" \") or None\n\n\ndef _ordenes_compra(cur, claves, desde, folios_extra=()):\n    \"\"\"({clave_pedido: [orden, ...]}, {clave_oc: orden}) buscando el folio del pedido en la descripción de la OC.\n\n    Cada orden trae si se mandó por correo al proveedor desde Microsip (DOCTOS_CM.ENVIADO = 'S',\n    FECHA_HORA_ENVIO, EMAIL_ENVIO): eso quiere decir que sí se le pidió al proveedor.\n    El segundo diccionario sirve para completar las OC que Compras captura en los datos particulares del pedido.\"\"\"\n    out, por_folio = {}, {}\n    extra = {clave_folio(f) for f in folios_extra if f}\n    if not claves and not extra:\n        return out, por_folio\n    cols = _cols(cur, \"DOCTOS_CM\")\n    c_env = \"c.ENVIADO\" if \"ENVIADO\" in cols else \"NULL\"\n    c_fenv = \"c.FECHA_HORA_ENVIO\" if \"FECHA_HORA_ENVIO\" in cols else \"NULL\"\n    c_mail = \"c.EMAIL_ENVIO\" if \"EMAIL_ENVIO\" in cols else \"NULL\"\n    c_usr = \"c.USUARIO_CREADOR\" if \"USUARIO_CREADOR\" in cols else \"NULL\"\n    cur.execute(f\"\"\"SELECT c.DOCTO_CM_ID, c.FOLIO, c.FECHA, c.ESTATUS, c.DESCRIPCION, c.PROVEEDOR_ID, {c_env}, {c_fenv}, {c_mail}, {c_usr}\n                    FROM DOCTOS_CM c WHERE c.TIPO_DOCTO = 'O' AND COALESCE(c.ESTATUS, '') <> 'C' AND c.FECHA >= ?\"\"\", (desde,))\n    filas = cur.fetchall()\n    provs = {}\n    for _, folio, _, _, desc, prov, *_ in filas:\n        if prov and (claves_en_texto(desc) & claves or clave_folio(folio) in extra):\n            provs[prov] = None\n    for lote in _lotes(provs):\n        cur.execute(f\"SELECT PROVEEDOR_ID, NOMBRE FROM PROVEEDORES WHERE PROVEEDOR_ID IN ({','.join('?' * len(lote))})\", tuple(lote))\n        for pid, nom in cur.fetchall():\n            provs[pid] = _t(nom)\n    for did, folio, fecha, est, desc, prov, env, fenv, mail, usr in filas:\n        enviado = _t(env).upper() == \"S\" or bool(fenv)\n        correo = \"; \".join(x.strip() for x in _t(mail).replace(\"\\r\", \" \").replace(\"\\n\", \" \").split(\";\") if x.strip())\n        oc = {\"folio\": folio_visible(folio), \"fecha\": _d(fecha), \"estatus\": _EST_OC.get(_t(est), _t(est) or \"—\"),\n              \"proveedor\": provs.get(prov) or \"\", \"descripcion\": _t(desc), \"enviado\": enviado,\n              \"enviado_el\": _fecha_hora(fenv) if enviado else None, \"correo\": correo if enviado else \"\", \"creada_por\": _t(usr)}\n        k_oc = clave_folio(folio)\n        if k_oc in extra:\n            por_folio[k_oc] = oc\n        for k in claves_en_texto(desc) & claves:\n            out.setdefault(k, []).append(dict(oc))\n    return out, por_folio\n\n\n"
  ],
  [
   "            ocs = _ordenes_compra(cur, {p[\"clave\"] for p in pedidos if p[\"clave\"]}, desde - timedelta(days=30))\n        except Exception as e:\n            ocs, errores[\"ordenes_compra\"] = {}, str(e)[-200:]",
   "            ocs, ocs_folio = _ordenes_compra(cur, {p[\"clave\"] for p in pedidos if p[\"clave\"]}, desde - timedelta(days=30),\n                                             [(p.get(\"_entrega\") or {}).get(\"folio_oc\") for p in pedidos])\n        except Exception as e:\n            ocs, ocs_folio, errores[\"ordenes_compra\"] = {}, {}, str(e)[-200:]"
  ],
  [
   "            lista.append({\"folio\": folio_visible(e0[\"folio_oc\"]), \"fecha\": e0.get(\"fecha_oc\"), \"estatus\": \"Datos particulares\",\n                          \"proveedor\": \"\", \"descripcion\": \"Folio capturado por Compras en los datos particulares del pedido\"})",
   "            en_ms = ocs_folio.get(clave_folio(e0[\"folio_oc\"]))\n            if en_ms:\n                lista.append({**en_ms, \"fecha\": en_ms.get(\"fecha\") or e0.get(\"fecha_oc\"),\n                              \"descripcion\": \"Folio capturado por Compras en los datos particulares del pedido\"})\n            else:\n                lista.append({\"folio\": folio_visible(e0[\"folio_oc\"]), \"fecha\": e0.get(\"fecha_oc\"), \"estatus\": \"Datos particulares\",\n                              \"proveedor\": \"\", \"descripcion\": \"Folio capturado por Compras en los datos particulares del pedido (no se encontró en Microsip)\",\n                              \"enviado\": False, \"enviado_el\": None, \"correo\": \"\", \"creada_por\": \"\"})"
  ],
  [
   "        p[\"tiene_oc\"] = bool(lista)\n",
   "        p[\"tiene_oc\"] = bool(lista)\n        env = [o for o in lista if o.get(\"enviado\")]\n        p[\"oc_enviada\"] = bool(env)\n        p[\"oc_envio\"] = (\"✉ Pedida al proveedor: \" + \", \".join(f\"{o['folio']} el {o['enviado_el'] or ''}\".strip() for o in env)) if env else (\n            \"Sin OC\" if not lista else \"⚠ OC sin enviar por correo al proveedor\")\n"
  ]
 ],
 "backend/direccion.py": [
  [
   "\"oc\": x[\"oc\"], \"facturacion\": x[\"facturacion\"],",
   "\"oc\": x[\"oc\"], \"oc_envio\": x.get(\"oc_envio\", \"\"), \"oc_enviada\": x.get(\"oc_enviada\", False), \"facturacion\": x[\"facturacion\"],"
  ],
  [
   "                        {\"etiqueta\": \"Con orden de compra\", \"valor\": sum(1 for x in ped if x[\"tiene_oc\"]), \"formato\": \"numero\"},\n",
   "                        {\"etiqueta\": \"Con orden de compra\", \"valor\": sum(1 for x in ped if x[\"tiene_oc\"]), \"formato\": \"numero\"},\n                        {\"etiqueta\": \"✉ OC enviada al proveedor por correo\", \"valor\": sum(1 for x in ped if x.get(\"oc_enviada\")), \"formato\": \"numero\"},\n                        {\"etiqueta\": \"⚠ Con OC pero sin enviar por correo\", \"valor\": sum(1 for x in ped if x[\"tiene_oc\"] and not x.get(\"oc_enviada\")), \"formato\": \"numero\"},\n"
  ],
  [
   "                                                           _col(\"oc\", \"Orden de compra\"), _col(\"facturacion\", \"Factura / remisión\"),",
   "                                                           _col(\"oc\", \"Orden de compra\"), _col(\"oc_envio\", \"¿Se pidió al proveedor?\"),\n                                                           _col(\"facturacion\", \"Factura / remisión\"),"
  ],
  [
   "                                                                               _col(\"fecha\", \"Fecha\", \"fecha\"), _col(\"estatus\", \"Estatus\"),\n                                                                               _col(\"proveedor\", \"Proveedor\")],\n                        \"filas\": [{\"pedido\": x[\"folio\"], \"oc\": o[\"folio\"], \"fecha\": _iso(o[\"fecha\"]), \"estatus\": o[\"estatus\"], \"proveedor\": o[\"proveedor\"]}\n                                  for x in ped for o in x[\"ordenes_compra\"]]},",
   "                                                                               _col(\"fecha\", \"Fecha\", \"fecha\"), _col(\"estatus\", \"Estatus\"),\n                                                                               _col(\"proveedor\", \"Proveedor\"), _col(\"creada_por\", \"Creada por\"),\n                                                                               _col(\"envio\", \"¿Se envió por correo al proveedor?\"),\n                                                                               _col(\"enviado_el\", \"Enviada el\"), _col(\"correo\", \"Correo(s)\")],\n                        \"filas\": [{\"pedido\": x[\"folio\"], \"oc\": o[\"folio\"], \"fecha\": _iso(o[\"fecha\"]), \"estatus\": o[\"estatus\"], \"proveedor\": o[\"proveedor\"],\n                                   \"creada_por\": o.get(\"creada_por\", \"\"), \"enviado\": bool(o.get(\"enviado\")),\n                                   \"envio\": \"Sí, se pidió al proveedor\" if o.get(\"enviado\") else \"No se ha enviado por correo\",\n                                   \"enviado_el\": o.get(\"enviado_el\") or \"\", \"correo\": o.get(\"correo\", \"\")}\n                                  for x in ped for o in x[\"ordenes_compra\"]]},"
  ]
 ],
 "frontend/index.html": [
  [
   "<option value=\"cero\">Sin pago</option><option value=\"sinoc\">Sin orden de compra</option><option value=\"conoc\">Con orden de compra</option>",
   "<option value=\"cero\">Sin pago</option><option value=\"sinoc\">Sin orden de compra</option><option value=\"conoc\">Con orden de compra</option>\n        <option value=\"ocenv\">✉ OC enviada al proveedor (correo)</option><option value=\"ocnoenv\">⚠ Con OC pero sin enviar por correo</option>"
  ],
  [
   "    if (filtro === 'conoc') return x.oc !== 'Sin OC';\n",
   "    if (filtro === 'conoc') return x.oc !== 'Sin OC';\n    if (filtro === 'ocenv') return !!x.oc_enviada;\n    if (filtro === 'ocnoenv') return x.oc !== 'Sin OC' && !x.oc_enviada;\n"
  ],
  [
   "      <b>Órdenes de compra</b>${ocs.length ? `<table style=\"width:100%; margin-top:4px; font-size:12px;\"><tr><th align=\"left\">OC</th><th align=\"left\">Fecha</th><th align=\"left\">Estatus</th><th align=\"left\">Proveedor</th></tr>\n        ${ocs.map(o => `<tr><td>${escapeHtml(o.oc)}</td><td>${_ppagFecha(o.fecha)}</td><td>${escapeHtml(o.estatus)}</td><td>${escapeHtml(o.proveedor)}</td></tr>`).join('')}</table>`",
   "      <b>Órdenes de compra</b>${ocs.length ? `<table style=\"width:100%; margin-top:4px; font-size:12px;\"><tr><th align=\"left\">OC</th><th align=\"left\">Fecha</th><th align=\"left\">Estatus</th><th align=\"left\">Proveedor</th><th align=\"left\">Creada por</th><th align=\"left\">¿Se pidió al proveedor?</th></tr>\n        ${ocs.map(o => `<tr><td>${escapeHtml(o.oc)}</td><td>${_ppagFecha(o.fecha)}</td><td>${escapeHtml(o.estatus)}</td><td>${escapeHtml(o.proveedor)}</td><td>${escapeHtml(o.creada_por || '')}</td>\n          <td>${o.enviado ? `<span style=\"color:#16a34a; font-weight:600;\">✉ Sí, enviada por correo</span> el ${_ppagDH(o.enviado_el)}${o.correo ? `<div style=\"font-size:11px; color:var(--muted);\">a ${escapeHtml(o.correo)}</div>` : ''}`\n              : '<span style=\"color:#d97706; font-weight:600;\">⚠ No se ha enviado por correo</span>'}</td></tr>`).join('')}</table>`"
  ],
  [
   "          <td>${x.oc === 'Sin OC' ? '<span style=\"color:var(--muted);\">Sin OC</span>' : `✅ ${escapeHtml(x.oc)}`}</td>",
   "          <td>${x.oc === 'Sin OC' ? '<span style=\"color:var(--muted);\">Sin OC</span>' : `✅ ${escapeHtml(x.oc)}${x.oc_enviada\n            ? '<div style=\"font-size:10px; color:#16a34a; font-weight:600;\">✉ Pedida al proveedor</div>'\n            : '<div style=\"font-size:10px; color:#d97706; font-weight:600;\">⚠ Sin enviar por correo</div>'}`}</td>"
  ],
  [
   "function _ppagDinero(v) {",
   "function _ppagDH(v) { if (!v) return ''; const m = String(v).match(/^(\\d{4})-(\\d{2})-(\\d{2})[ T](\\d{2}:\\d{2})/); return m ? `${m[3]}/${m[2]}/${m[1]} ${m[4]}` : escapeHtml(String(v)); }\nfunction _ppagDinero(v) {"
  ],
  [
   "La orden de compra también se toma del folio que Compras captura en los datos particulares.</p>`;",
   "La orden de compra también se toma del folio que Compras captura en los datos particulares.\n      ✉ Pedida al proveedor = la orden de compra se mandó por correo desde Microsip (Enviar por correo); ⚠ = existe la OC pero Microsip no tiene registrado que se haya enviado.</p>`;"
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
