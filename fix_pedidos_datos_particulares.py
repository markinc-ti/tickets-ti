# -*- coding: utf-8 -*-
"""Pedidos % pagado: usa los datos particulares reales (Fecha estimada de entrega, Entrega al doctor, Folio/Fecha orden de compra)."""
import os, sys

NOMBRE = 'fix_pedidos_datos_particulares.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_pedidos_pagos.py'

ARCHIVOS = {
 "backend/microsip_pedidos_pagos.py": [
  [
   "DIAS_ANTES = 15\nDIAS_URGENTE = 20      # días hábiles antes de la entrega en que ya debe existir la orden de compra\nDIAS_PROXIMA = 30\n_SEMAFORO = {1: \"🔴 Urgente\", 2: \"🟡 Próxima\", 3: \"🟢 En tiempo\", 4: \"⚪ Sin fecha\", 5: \"✔ Surtido\"}\nIVA = 1.16\n_LOTE = 400\n_EST_PED = {\"P\": \"Pendiente\", \"F\": \"Facturado\", \"R\": \"Remisionado\", \"S\": \"Surtido\", \"C\": \"Cancelado\"}",
   "DIAS_ANTES = 15\nDIAS_URGENTE = 20      # días hábiles antes de la entrega en que ya debe existir la orden de compra\nDIAS_PROXIMA = 30\n_SEMAFORO = {1: \"🔴 Urgente\", 2: \"🟡 Próxima\", 3: \"🟢 En tiempo\", 4: \"⚪ Sin fecha\", 5: \"✔ Surtido\", 6: \"✔ Entregado\"}\nIVA = 1.16\n_LOTE = 400\n_EST_PED = {\"P\": \"Pendiente\", \"F\": \"Facturado\", \"R\": \"Remisionado\", \"S\": \"Surtido\", \"C\": \"Cancelado\"}"
  ],
  [
   "    return signo * n\n\n\n_FECHA_TXT = [(re.compile(r\"(\\d{1,2})[/.-](\\d{1,2})[/.-](\\d{2,4})\"), \"dmy\"), (re.compile(r\"(\\d{4})[/.-](\\d{1,2})[/.-](\\d{1,2})\"), \"ymd\")]\n\n\ndef _fecha_de_texto(txt):\n    for rx, orden in _FECHA_TXT:\n        m = rx.search(txt)\n        if not m:\n            continue\n        a, b, c = (int(x) for x in m.groups())",
   "    return signo * n\n\n\n_FECHA_TXT = [(re.compile(r\"(\\d{4})[/.-](\\d{1,2})[/.-](\\d{1,2})\"), \"ymd\"), (re.compile(r\"(\\d{1,2})[/.-](\\d{1,2})[/.-](\\d{2,4})\"), \"dmy\")]\n_MESES = {\"ENE\": 1, \"FEB\": 2, \"MAR\": 3, \"ABR\": 4, \"MAY\": 5, \"JUN\": 6, \"JUL\": 7, \"AGO\": 8, \"SEP\": 9, \"SET\": 9, \"OCT\": 10,\n          \"NOV\": 11, \"DIC\": 12, \"JAN\": 1, \"APR\": 4, \"AUG\": 8, \"DEC\": 12}\n_FECHA_MES = re.compile(r\"(\\d{1,2})\\s*[/.\\- ]?\\s*([A-Z]{3})[A-Z]*\\.?\\s*[/.\\- ]?\\s*(\\d{2,4})\")\n\n\ndef _fecha_de_texto(txt):\n    \"\"\"'15/12/2026', '2026-12-15', '25NOV2026', '25/nov./2026', '25-NOV-26' → date.\"\"\"\n    t = _t(txt).upper()\n    m = _FECHA_MES.search(t)\n    if m and m.group(2) in _MESES:\n        y = int(m.group(3))\n        try:\n            return date(y + 2000 if y < 100 else y, _MESES[m.group(2)], int(m.group(1)))\n        except ValueError:\n            pass\n    for rx, orden in _FECHA_TXT:\n        m = rx.search(t)\n        if not m:\n            continue\n        a, b, c = (int(x) for x in m.groups())"
  ],
  [
   "    return None\n\n\ndef _entregas(cur, pedido_ids):\n    \"\"\"({pedido_id: {\"fecha\": date|None, \"inmediata\": bool, \"texto\": str}}, \"TABLA.COLUMNA\" usada).\"\"\"\n    out = {}\n    if not pedido_ids:\n        return out, \"\"",
   "    return None\n\n\ndef _valor_fecha(v):\n    if isinstance(v, (date, datetime)):\n        return _d(v)\n    return _fecha_de_texto(v) if v not in (None, \"\") else None\n\n\ndef _norm(txt):\n    return re.sub(r\"[^A-Z]\", \"\", _t(txt).upper().replace(\"Ó\", \"O\").replace(\"Í\", \"I\").replace(\"É\", \"E\").replace(\"Á\", \"A\"))\n\n\ndef _clasificar_columna(nombre, descripcion):\n    \"\"\"Qué es cada dato particular del pedido, por su nombre de columna o su etiqueta (RDB$DESCRIPTION).\n    Campos de Mark·Inc: (LOG) FECHA ESTIMADA DE ENTREGA = entrega al cliente; (LOG) ENTREGA AL DOCTOR = ya\n    se entregó; (COMPRAS) FOLIO ORDEN DE COMPRA / FECHA ORDEN DE COMPRA = OC capturada a mano.\n    (COMPRAS) ENTREGA FABRICA es la entrega del proveedor y no se usa para el semáforo.\"\"\"\n    for n in (_norm(descripcion), _norm(nombre)):\n        if not n:\n            continue\n        if \"ENTREG\" in n and (\"DOCTOR\" in n or \"DR\" == n[-2:] or \"REAL\" in n):\n            return \"entregado\"\n        if \"ENTREG\" in n and (\"ESTIMAD\" in n or \"CLIENT\" in n):\n            return \"entrega\"\n        if \"FOLIO\" in n and (\"ORDEN\" in n or \"OC\" in n) and \"COMPR\" in n or n.endswith(\"FOLIOOC\") or \"FOLIOORDEN\" in n:\n            return \"folio_oc\"\n        if \"FECHA\" in n and \"ORDEN\" in n and \"COMPR\" in n or \"FECHAORDEN\" in n:\n            return \"fecha_oc\"\n    return None\n\n\ndef _entregas(cur, pedido_ids):\n    \"\"\"({pedido_id: {fecha, inmediata, texto, entregado, folio_oc, fecha_oc}}, descripción de los campos usados).\"\"\"\n    out = {}\n    if not pedido_ids:\n        return out, \"\""
  ],
  [
   "    tabla = next((t for t in tablas if t == \"LIBRES_PED_VE\"), None) or next((t for t in tablas if \"PED\" in t), None)\n    if not tabla:\n        return out, \"\"\n    cols = sorted((c for c in _cols(cur, tabla) if \"ENTREGA\" in c), key=lambda c: (0 if \"FEC\" in c else 1, c))\n    if not cols:\n        return out, tabla\n    for lote in _lotes(pedido_ids):\n        cur.execute(f\"\"\"SELECT DOCTO_VE_ID, {', '.join(f'\"{c}\"' for c in cols)} FROM \"{tabla}\"\n                        WHERE DOCTO_VE_ID IN ({','.join('?' * len(lote))})\"\"\", tuple(lote))\n        for fila in cur.fetchall():\n            fecha, inmediata, textos = None, False, []\n            for v in fila[1:]:\n                if v is None or v == \"\":\n                    continue\n                if isinstance(v, (date, datetime)):\n                    fecha = fecha or _d(v)\n                    continue\n                t = _t(v)\n                textos.append(t)\n                if \"INMEDIAT\" in t.upper():\n                    inmediata = True\n                fecha = fecha or _fecha_de_texto(t)\n            out[fila[0]] = {\"fecha\": fecha, \"inmediata\": inmediata, \"texto\": \" · \".join(textos)}\n    return out, f\"{tabla}.{'/'.join(cols)}\"\n\n\ndef _semaforo(p, hoy):\n    \"\"\"Prioridad 1 urgente … 5 surtido, días hábiles que faltan y texto de entrega.\"\"\"\n    e = p.get(\"_entrega\") or {}\n    fecha, inm = e.get(\"fecha\"), e.get(\"inmediata\")\n    dh = dias_habiles(hoy, fecha) if fecha else None",
   "    tabla = next((t for t in tablas if t == \"LIBRES_PED_VE\"), None) or next((t for t in tablas if \"PED\" in t), None)\n    if not tabla:\n        return out, \"\"\n    cur.execute(\"SELECT TRIM(RDB$FIELD_NAME), RDB$DESCRIPTION FROM RDB$RELATION_FIELDS WHERE RDB$RELATION_NAME = ? ORDER BY RDB$FIELD_POSITION\",\n                (tabla,))\n    todas = [(n, _t(d)) for n, d in cur.fetchall() if n != \"DOCTO_VE_ID\"]\n    tipo = {n: _clasificar_columna(n, d) for n, d in todas}\n    if \"entrega\" not in tipo.values():\n        # Respaldo: una columna con FECHA + ENTREGA que no sea de fábrica / proveedor / CEDIS.\n        for n, d in todas:\n            x = _norm(d) + _norm(n)\n            if tipo[n] is None and \"ENTREG\" in x and \"FECH\" in x and not any(k in x for k in (\"FABRIC\", \"PROVEE\", \"CEDIS\")):\n                tipo[n] = \"entrega\"\n                break\n    usadas = [n for n, _ in todas if tipo[n]]\n    if not todas:\n        return out, tabla\n    nombres = [n for n, _ in todas]\n    for lote in _lotes(pedido_ids):\n        cur.execute(f\"\"\"SELECT DOCTO_VE_ID, {', '.join(f'\"{c}\"' for c in nombres)} FROM \"{tabla}\"\n                        WHERE DOCTO_VE_ID IN ({','.join('?' * len(lote))})\"\"\", tuple(lote))\n        for fila in cur.fetchall():\n            e = {\"fecha\": None, \"inmediata\": False, \"texto\": \"\", \"entregado\": None, \"folio_oc\": \"\", \"fecha_oc\": None}\n            for col, v in zip(nombres, fila[1:]):\n                if v is None or v == \"\":\n                    continue\n                if isinstance(v, str) and \"INMEDIAT\" in v.upper():\n                    e[\"inmediata\"] = True\n                k = tipo[col]\n                if k == \"entrega\":\n                    e[\"fecha\"] = e[\"fecha\"] or _valor_fecha(v)\n                    if not isinstance(v, (date, datetime)):\n                        e[\"texto\"] = _t(v)\n                elif k == \"entregado\":\n                    e[\"entregado\"] = _valor_fecha(v) or _t(v)\n                elif k == \"folio_oc\":\n                    e[\"folio_oc\"] = _t(v)\n                elif k == \"fecha_oc\":\n                    e[\"fecha_oc\"] = _valor_fecha(v)\n            out[fila[0]] = e\n    etiquetas = {n: d for n, d in todas}\n    return out, \", \".join(f\"{etiquetas[n] or n} → {tipo[n]}\" for n in usadas) or f\"{tabla} (sin campos de entrega reconocidos: \" \\\n        + \", \".join(etiquetas[n] or n for n in nombres) + \")\"\n\n\ndef _semaforo(p, hoy):\n    \"\"\"Prioridad 1 urgente … 5 surtido / 6 entregado al doctor, días hábiles que faltan y texto de entrega.\"\"\"\n    e = p.get(\"_entrega\") or {}\n    fecha, inm = e.get(\"fecha\"), e.get(\"inmediata\")\n    dh = dias_habiles(hoy, fecha) if fecha else None"
  ],
  [
   "        texto += f\" · vencida hace {-dh} días háb.\" if dh < 0 else \" · hoy\" if dh == 0 else f\" · {dh} días háb.\"\n    else:\n        texto = e.get(\"texto\") or \"Sin fecha\"\n    if p.get(\"estatus\") not in (\"Pendiente\", \"—\", \"\"):\n        pr = 5\n    elif inm or (dh is not None and dh <= DIAS_URGENTE):\n        pr = 1",
   "        texto += f\" · vencida hace {-dh} días háb.\" if dh < 0 else \" · hoy\" if dh == 0 else f\" · {dh} días háb.\"\n    else:\n        texto = e.get(\"texto\") or \"Sin fecha\"\n    if e.get(\"entregado\"):\n        ent = e[\"entregado\"]\n        pr = 6\n        texto = (fecha.strftime(\"%d/%m/%Y\") + \" · \" if fecha else \"\") + \"entregado \" + (\n            ent.strftime(\"%d/%m/%Y\") if isinstance(ent, date) else _t(ent))\n    elif p.get(\"estatus\") not in (\"Pendiente\", \"—\", \"\"):\n        pr = 5\n    elif inm or (dh is not None and dh <= DIAS_URGENTE):\n        pr = 1"
  ],
  [
   "    for p in pedidos:\n        p[\"porcentaje\"] = 100.0 if p[\"total\"] <= 0 else min(100.0, round(p[\"pagado\"] * 100 / p[\"total\"], 1))\n        p[\"saldo\"] = round(max(0.0, p[\"total\"] - p[\"pagado\"]), 2)\n        lista = ocs.get(p[\"clave\"]) or []\n        p[\"ordenes_compra\"] = lista\n        p[\"oc\"] = \", \".join(f\"{o['folio']} ({o['estatus']})\" for o in lista) if lista else \"Sin OC\"\n        p[\"tiene_oc\"] = bool(lista)",
   "    for p in pedidos:\n        p[\"porcentaje\"] = 100.0 if p[\"total\"] <= 0 else min(100.0, round(p[\"pagado\"] * 100 / p[\"total\"], 1))\n        p[\"saldo\"] = round(max(0.0, p[\"total\"] - p[\"pagado\"]), 2)\n        lista = list(ocs.get(p[\"clave\"]) or [])\n        e0 = p.get(\"_entrega\") or {}\n        if e0.get(\"folio_oc\") and clave_folio(e0[\"folio_oc\"]) not in {clave_folio(o[\"folio\"]) for o in lista}:\n            lista.append({\"folio\": folio_visible(e0[\"folio_oc\"]), \"fecha\": e0.get(\"fecha_oc\"), \"estatus\": \"Datos particulares\",\n                          \"proveedor\": \"\", \"descripcion\": \"Folio capturado por Compras en los datos particulares del pedido\"})\n        p[\"ordenes_compra\"] = lista\n        p[\"oc\"] = \", \".join(f\"{o['folio']} ({o['estatus']})\" for o in lista) if lista else \"Sin OC\"\n        p[\"tiene_oc\"] = bool(lista)"
  ]
 ],
 "backend/direccion.py": [
  [
   "    # Lo más urgente arriba: urgentes sin OC, urgentes con OC, próximos… y por días hábiles que faltan.\n    filas.sort(key=lambda f: (f[\"prioridad\"], not f[\"urgente_sin_oc\"], f[\"dias_habiles\"] if f[\"dias_habiles\"] is not None else 99999))\n    sub = f\"Todas las sucursales · {et}\" if todas else et\n    if not r.get(\"campo_entrega\") and ped:\n        sub += \" · Aviso: no encontré la fecha de entrega en los datos particulares del pedido\"\n    if r.get(\"errores\"):\n        sub = f\"{et} · Aviso: no se pudo leer \" + \", \".join(r[\"errores\"])\n    return {\"subtitulo\": sub,",
   "    # Lo más urgente arriba: urgentes sin OC, urgentes con OC, próximos… y por días hábiles que faltan.\n    filas.sort(key=lambda f: (f[\"prioridad\"], not f[\"urgente_sin_oc\"], f[\"dias_habiles\"] if f[\"dias_habiles\"] is not None else 99999))\n    sub = f\"Todas las sucursales · {et}\" if todas else et\n    if \"→ entrega\" not in (r.get(\"campo_entrega\") or \"\") and ped:\n        sub += \" · Aviso: no encontré la fecha de entrega en los datos particulares del pedido\" + (\n            f\" ({r['campo_entrega']})\" if r.get(\"campo_entrega\") else \"\")\n    if r.get(\"errores\"):\n        sub = f\"{et} · Aviso: no se pudo leer \" + \", \".join(r[\"errores\"])\n    return {\"subtitulo\": sub,"
  ],
  [
   "                    {\"clave\": \"periodo\", \"tipo\": \"periodo\", \"etiqueta\": \"Periodo\", \"defecto\": \"todo\", \"permite_todo\": True,\n                     \"permite_rango\": True}], \"fn\": _c_pedidos},\n    {\"clave\": \"pedidos_pagos\", \"titulo\": \"Pedidos: % pagado, orden de compra, factura y entrega\", \"icono\": \"pedidos\",\n     \"descripcion\": \"Cuánto lleva pagado cada pedido (anticipos en Punto de Venta y en Cuentas por Cobrar), si ya tiene orden de compra y factura o remisión, y semáforo por la fecha de entrega al cliente (urgente a 20 días hábiles o entrega inmediata).\",\n     \"parametros\": [{\"clave\": \"sucursal_venta\", \"tipo\": \"sucursal_venta_todas\", \"etiqueta\": \"Sucursal\", \"requerido\": True,\n                     \"defecto\": \"todas\"},\n                    {\"clave\": \"estado\", \"tipo\": \"estado_pedido\", \"etiqueta\": \"Pedidos\", \"defecto\": \"pendientes\"},",
   "                    {\"clave\": \"periodo\", \"tipo\": \"periodo\", \"etiqueta\": \"Periodo\", \"defecto\": \"todo\", \"permite_todo\": True,\n                     \"permite_rango\": True}], \"fn\": _c_pedidos},\n    {\"clave\": \"pedidos_pagos\", \"titulo\": \"Pedidos: % pagado, orden de compra, factura y entrega\", \"icono\": \"pedidos\",\n     \"descripcion\": \"Cuánto lleva pagado cada pedido (anticipos en Punto de Venta y en Cuentas por Cobrar), si ya tiene orden de compra y factura o remisión, y semáforo por la fecha de entrega al cliente (urgente a 20 días hábiles o entrega inmediata; usa «Fecha estimada de entrega» y «Entrega al doctor» de los datos particulares).\",\n     \"parametros\": [{\"clave\": \"sucursal_venta\", \"tipo\": \"sucursal_venta_todas\", \"etiqueta\": \"Sucursal\", \"requerido\": True,\n                     \"defecto\": \"todas\"},\n                    {\"clave\": \"estado\", \"tipo\": \"estado_pedido\", \"etiqueta\": \"Pedidos\", \"defecto\": \"pendientes\"},"
  ]
 ],
 "frontend/index.html": [
  [
   "  const verSuc = tPed.columnas.some(c => c.clave === 'sucursal');\n  const verEst = tPed.columnas.some(c => c.clave === 'estatus');\n  const nCol = 10 + (verSuc ? 1 : 0) + (verEst ? 1 : 0);\n  const colSem = { 1: '#dc2626', 2: '#d97706', 3: '#16a34a', 4: '#9ca3af', 5: '#6b7280' };\n  const fondoSem = (x) => x.urgente_sin_oc ? 'background:rgba(220,38,38,.08);' : '';\n  const fmt = (c) => c.formato === 'dinero' ? _ppagDinero(c.valor) : c.formato === 'porcentaje' ? `${c.valor}%` : escapeHtml(String(c.valor));\n  const color = (p) => p >= 100 ? '#16a34a' : p > 0 ? '#d97706' : '#dc2626';",
   "  const verSuc = tPed.columnas.some(c => c.clave === 'sucursal');\n  const verEst = tPed.columnas.some(c => c.clave === 'estatus');\n  const nCol = 10 + (verSuc ? 1 : 0) + (verEst ? 1 : 0);\n  const colSem = { 1: '#dc2626', 2: '#d97706', 3: '#16a34a', 4: '#9ca3af', 5: '#6b7280', 6: '#16a34a' };\n  const fondoSem = (x) => x.urgente_sin_oc ? 'background:rgba(220,38,38,.08);' : '';\n  const fmt = (c) => c.formato === 'dinero' ? _ppagDinero(c.valor) : c.formato === 'porcentaje' ? `${c.valor}%` : escapeHtml(String(c.valor));\n  const color = (p) => p >= 100 ? '#16a34a' : p > 0 ? '#d97706' : '#dc2626';"
  ],
  [
   "    ${sinPedido.length ? `<p style=\"font-size:11px; color:var(--muted); margin-top:10px;\">Hay ${sinPedido.length} anticipo(s) que sobran después de cubrir los pedidos de su cliente (saldo a favor).</p>` : ''}\n    <p style=\"font-size:11px; color:var(--muted); margin-top:10px;\">Regla: cuenta los anticipos del cliente (Punto de Venta y Cuentas por Cobrar) desde 15 días antes del pedido; si la descripción del anticipo trae el folio del pedido va directo a ese pedido; si no, con varios pedidos del cliente los pagos llenan primero el más antiguo. Factura / remisión: documentos de Ventas ligados al pedido.\n      Prioridad por la fecha de entrega de los datos particulares del pedido${r.campo_entrega ? ` (${escapeHtml(r.campo_entrega)})` : ''}, en días hábiles (lunes a viernes sin festivos oficiales):\n      🔴 entrega inmediata, vencida o a 20 días hábiles o menos — ya debería tener orden de compra; 🟡 21 a 30; 🟢 más de 30; ⚪ sin fecha.</p>`;\n}\n\nfunction excelPedidosPagos() {",
   "    ${sinPedido.length ? `<p style=\"font-size:11px; color:var(--muted); margin-top:10px;\">Hay ${sinPedido.length} anticipo(s) que sobran después de cubrir los pedidos de su cliente (saldo a favor).</p>` : ''}\n    <p style=\"font-size:11px; color:var(--muted); margin-top:10px;\">Regla: cuenta los anticipos del cliente (Punto de Venta y Cuentas por Cobrar) desde 15 días antes del pedido; si la descripción del anticipo trae el folio del pedido va directo a ese pedido; si no, con varios pedidos del cliente los pagos llenan primero el más antiguo. Factura / remisión: documentos de Ventas ligados al pedido.\n      Prioridad por la fecha de entrega de los datos particulares del pedido${r.campo_entrega ? ` (${escapeHtml(r.campo_entrega)})` : ''}, en días hábiles (lunes a viernes sin festivos oficiales):\n      🔴 entrega inmediata, vencida o a 20 días hábiles o menos — ya debería tener orden de compra; 🟡 21 a 30; 🟢 más de 30; ⚪ sin fecha; ✔ Entregado = ya tiene fecha en «Entrega al doctor». La orden de compra también se toma del folio que Compras captura en los datos particulares.</p>`;\n}\n\nfunction excelPedidosPagos() {"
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
