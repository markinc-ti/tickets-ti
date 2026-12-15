# -*- coding: utf-8 -*-
"""Checador de precio: muestra el peso de cada articulo (Peso unitario de Microsip) en la busqueda y en el detalle.
Correr en la carpeta del repo tickets-ti: py -3 fix_checador_peso.py"""
import os, sys

NOMBRE = 'Checador de precio: peso del articulo'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip.py'

ARCHIVOS = {
 "backend/microsip.py": [
  [
   "    return tasas\n\n\ndef _consultar_producto_por_articulo_id(cur, articulo_id):\n    cur.execute(\"SELECT NOMBRE FROM ARTICULOS WHERE ARTICULO_ID = ?\", (articulo_id,))\n    row = cur.fetchone()",
   "    return tasas\n\n\n_COLUMNA_PESO = {}  # dsn → nombre de la columna de peso en ARTICULOS ('' si no tiene)\n\n\ndef _columna_peso(cur):\n    \"\"\"Columna del peso del artículo en ARTICULOS (en Microsip: Peso unitario).\n    Se busca por nombre porque varía entre versiones; se recuerda por conexión.\"\"\"\n    if \"col\" in _COLUMNA_PESO:\n        return _COLUMNA_PESO[\"col\"]\n    try:\n        cur.execute(\"\"\"SELECT TRIM(RDB$FIELD_NAME) FROM RDB$RELATION_FIELDS\n                       WHERE RDB$RELATION_NAME = 'ARTICULOS' AND RDB$FIELD_NAME CONTAINING 'PESO'\"\"\")\n        cols = [r[0].strip() for r in cur.fetchall()]\n    except Exception:\n        cols = []\n    col = \"PESO_UNITARIO\" if \"PESO_UNITARIO\" in cols else (cols[0] if cols else \"\")\n    _COLUMNA_PESO[\"col\"] = col\n    return col\n\n\ndef _peso_seguro(cur, articulo_id):\n    try:\n        return pesos_articulos(cur, [articulo_id]).get(articulo_id)\n    except Exception:\n        return None\n\n\ndef pesos_articulos(cur, articulo_ids):\n    \"\"\"{articulo_id: peso (float) o None} — el peso tal como está capturado en Microsip.\"\"\"\n    ids = [int(x) for x in articulo_ids if x]\n    col = _columna_peso(cur) if ids else \"\"\n    if not col:\n        return {}\n    out = {}\n    for i in range(0, len(ids), 500):\n        lote = ids[i:i + 500]\n        cur.execute(f\"SELECT ARTICULO_ID, {col} FROM ARTICULOS WHERE ARTICULO_ID IN ({','.join('?' * len(lote))})\", tuple(lote))\n        for aid, peso in cur.fetchall():\n            try:\n                out[aid] = float(peso) if peso is not None and float(peso) > 0 else None\n            except (TypeError, ValueError):\n                out[aid] = None\n    return out\n\n\ndef _consultar_producto_por_articulo_id(cur, articulo_id):\n    cur.execute(\"SELECT NOMBRE FROM ARTICULOS WHERE ARTICULO_ID = ?\", (articulo_id,))\n    row = cur.fetchone()"
  ],
  [
   "        \"ultimo_movimiento\": ultimo_movimiento,\n        \"almacenes\": almacenes,\n        \"capas_detalle\": sorted(capas_detalle, key=lambda c: -c[\"capa_id\"]),\n    }\n\n",
   "        \"ultimo_movimiento\": ultimo_movimiento,\n        \"almacenes\": almacenes,\n        \"capas_detalle\": sorted(capas_detalle, key=lambda c: -c[\"capa_id\"]),\n        \"peso\": _peso_seguro(cur, articulo_id),\n    }\n\n"
  ],
  [
   "            \"nombre\": (nombre or \"\").strip(),\n            \"clave\": (clave_row[0] if clave_row else \"\") or \"\",\n        })\n    con.close()\n    return resultados\n",
   "            \"nombre\": (nombre or \"\").strip(),\n            \"clave\": (clave_row[0] if clave_row else \"\") or \"\",\n        })\n    try:\n        pesos = pesos_articulos(cur, [r[\"articulo_id\"] for r in resultados])\n    except Exception:\n        pesos = {}\n    for r in resultados:\n        r[\"peso\"] = pesos.get(r[\"articulo_id\"])\n    con.close()\n    return resultados\n"
  ]
 ],
 "frontend/index.html": [
  [
   "        ${resultados.map((r, i) => `\n          <li style=\"cursor:pointer; padding:8px 0; border-bottom:1px solid rgba(155,157,159,0.15);\" onclick=\"seleccionarProductoChecadorPrecio(${i})\">\n            <b>${escapeHtml(r.nombre)}</b>\n            ${r.clave ? `<br><span style=\"font-size:11px; color:var(--muted);\">Clave: ${escapeHtml(r.clave)}</span>` : ''}\n          </li>\n        `).join('')}\n      </ul>",
   "        ${resultados.map((r, i) => `\n          <li style=\"cursor:pointer; padding:8px 0; border-bottom:1px solid rgba(155,157,159,0.15);\" onclick=\"seleccionarProductoChecadorPrecio(${i})\">\n            <b>${escapeHtml(r.nombre)}</b>\n            ${r.clave ? `<br><span style=\"font-size:11px; color:var(--muted);\">Clave: ${escapeHtml(r.clave)}</span>` : ''}${r.peso ? `<span style=\"font-size:11px; color:var(--muted);\"> · ⚖️ ${Number(r.peso).toLocaleString('es-MX')} kg</span>` : ''}\n          </li>\n        `).join('')}\n      </ul>"
  ],
  [
   "    <div style=\"border:1px solid rgba(155,157,159,0.3); border-radius:6px; padding:14px; margin-top:14px;\">\n      <h3 style=\"margin-top:0;\">${escapeHtml(datos.nombre)}</h3>\n      ${datos.claves.length ? `<p style=\"font-size:11px; color:var(--muted);\">Clave(s): ${datos.claves.map(escapeHtml).join(', ')}</p>` : ''}\n      <p style=\"font-size:20px; margin:10px 0;\"><b>Precio de lista:</b> $${fmt(datos.precio_con_impuesto)} <span style=\"font-size:11px; color:var(--muted); font-weight:400;\">${datos.pct_iva === 0 ? '(exento de IVA)' : '(con IVA)'}</span></p>\n      <p style=\"font-size:13px; color:var(--muted);\">\n        Total: ${fmt(datos.existencia_total)} en existencia — ${fmt(datos.comprometido_total)} comprometidas — <b style=\"color:var(--trace);\">${fmt(datos.disponible_total)} disponibles</b>${datos.totales_sin_reservados ? ' <span style=\"font-size:11px;\">(sin contar CEDIS)</span>' : ''}",
   "    <div style=\"border:1px solid rgba(155,157,159,0.3); border-radius:6px; padding:14px; margin-top:14px;\">\n      <h3 style=\"margin-top:0;\">${escapeHtml(datos.nombre)}</h3>\n      ${datos.claves.length ? `<p style=\"font-size:11px; color:var(--muted);\">Clave(s): ${datos.claves.map(escapeHtml).join(', ')}</p>` : ''}\n      ${datos.peso === undefined ? '' : `<p style=\"font-size:14px; margin:6px 0;\"><b>⚖️ Peso:</b> ${datos.peso ? `${fmt(datos.peso)} kg` : '<span style=\"color:var(--muted);\">sin capturar en Microsip</span>'}</p>`}\n      <p style=\"font-size:20px; margin:10px 0;\"><b>Precio de lista:</b> $${fmt(datos.precio_con_impuesto)} <span style=\"font-size:11px; color:var(--muted); font-weight:400;\">${datos.pct_iva === 0 ? '(exento de IVA)' : '(con IVA)'}</span></p>\n      <p style=\"font-size:13px; color:var(--muted);\">\n        Total: ${fmt(datos.existencia_total)} en existencia — ${fmt(datos.comprometido_total)} comprometidas — <b style=\"color:var(--trace);\">${fmt(datos.disponible_total)} disponibles</b>${datos.totales_sin_reservados ? ' <span style=\"font-size:11px;\">(sin contar CEDIS)</span>' : ''}"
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
