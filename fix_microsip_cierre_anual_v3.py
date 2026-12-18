# -*- coding: utf-8 -*-
"""Cierre del año v3: las ventas a Peymar (importación al costo) se quitan del total y se reportan aparte. Requiere v2."""
import os, sys

NOMBRE = 'fix_microsip_cierre_anual_v3.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_cierre.py'

ARCHIVOS = {
 "backend/microsip_cierre.py": [
  [
   "  - Importe: PRECIO_TOTAL_NETO del renglón (sin IVA). El artículo ANTICIPO no es venta (es un cobro adelantado que\n    luego se vuelve a vender con el producto): se quita de las ventas y se reporta aparte, igual que en el Dashboard.\n  - Sucursal: DOCTOS_xx.SUCURSAL_ID (catálogo SUCURSALES).\n  - Compras: DOCTOS_CM 'R' y 'C' (sin la C que viene de una R), devolución 'D' resta.\n  - Órdenes de compra: DOCTOS_CM 'O'. Estatus N (sin recibir), P (parcial), R (recibida), C (cancelada).\n    Días para recibir = de la fecha de la OC a la primera recepción/compra ligada (DOCTOS_CM_LIGAS).",
   "  - Importe: PRECIO_TOTAL_NETO del renglón (sin IVA). El artículo ANTICIPO no es venta (es un cobro adelantado que\n    luego se vuelve a vender con el producto): se quita de las ventas y se reporta aparte, igual que en el Dashboard.\n  - Sucursal: DOCTOS_xx.SUCURSAL_ID (catálogo SUCURSALES).\n  - Ventas a clientes del grupo (nombre con PEYMAR): producto de importación que se da al costo. Se quitan de las\n    ventas y se reportan aparte en \"ventas_grupo\".\n  - Compras: DOCTOS_CM 'R' y 'C' (sin la C que viene de una R), devolución 'D' resta.\n  - Órdenes de compra: DOCTOS_CM 'O'. Estatus N (sin recibir), P (parcial), R (recibida), C (cancelada).\n    Días para recibir = de la fecha de la OC a la primera recepción/compra ligada (DOCTOS_CM_LIGAS)."
  ],
  [
   "\n\n# ------------------------------------------------------------------------------------------------ ventas\ndef _ventas(cur, desde, hasta, diag):\n    \"\"\"[(canal, sucursal_id, articulo_id, mes, unidades, importe)] + tickets por sucursal/mes + devoluciones.\"\"\"\n    filas = []\n    tickets = defaultdict(int)          # (suc, mes) -> número de tickets\n    docs_ve = defaultdict(int)\n    devol = defaultdict(lambda: [0, 0.0])",
   "\n\n# ------------------------------------------------------------------------------------------------ ventas\nGRUPO_PALABRAS = (\"PEYMAR\",)    # clientes del grupo (Peymarmex): venta de importación al costo, se reporta aparte\n\n\ndef _clientes_grupo(cur):\n    cur.execute(\"SELECT CLIENTE_ID, NOMBRE FROM CLIENTES\")\n    return {i: _t(n) for i, n in cur.fetchall() if any(p in (_t(n) or \"\").upper() for p in GRUPO_PALABRAS)}\n\n\ndef _ventas(cur, desde, hasta, diag):\n    \"\"\"[(canal, sucursal_id, articulo_id, mes, unidades, importe)] + tickets por sucursal/mes + devoluciones.\n    Las ventas a clientes del grupo (Peymar) van en una lista aparte.\"\"\"\n    filas, filas_grupo = [], []\n    try:\n        grupo = _clientes_grupo(cur)\n    except Exception as e:\n        grupo = {}\n        diag[\"clientes_grupo\"] = str(e)[:200]\n\n    def repartir(canal, rows):\n        for r in rows:\n            (filas_grupo if r[3] in grupo else filas).append((canal, r[0], r[1], r[2], r[4], r[5]))\n    tickets = defaultdict(int)          # (suc, mes) -> número de tickets\n    docs_ve = defaultdict(int)\n    devol = defaultdict(lambda: [0, 0.0])"
  ],
  [
   "        if \"ESTATUS\" in cols_pv:\n            cancel += \" AND COALESCE(p.ESTATUS, '') <> 'C'\"\n        imp = \"d.PRECIO_TOTAL_NETO\" if \"PRECIO_TOTAL_NETO\" in _cols(cur, \"DOCTOS_PV_DET\") else \"0\"\n        cur.execute(f\"\"\"SELECT {c_suc}, d.ARTICULO_ID, EXTRACT(MONTH FROM p.FECHA),\n                               SUM(CASE WHEN p.TIPO_DOCTO = 'D' THEN -ABS(d.UNIDADES) ELSE d.UNIDADES END),\n                               SUM(CASE WHEN p.TIPO_DOCTO = 'D' THEN -ABS({imp}) ELSE {imp} END)\n                        FROM DOCTOS_PV p JOIN DOCTOS_PV_DET d ON d.DOCTO_PV_ID = p.DOCTO_PV_ID\n                        WHERE p.TIPO_DOCTO IN ('V', 'D') AND p.FECHA >= ? AND p.FECHA < ?{cancel}\n                        GROUP BY 1, 2, 3\"\"\", (desde, hasta))\n        filas += [(\"Punto de venta\",) + tuple(r) for r in cur.fetchall()]\n        cur.execute(f\"\"\"SELECT {c_suc}, EXTRACT(MONTH FROM p.FECHA), COUNT(*) FROM DOCTOS_PV p\n                        WHERE p.TIPO_DOCTO = 'V' AND p.FECHA >= ? AND p.FECHA < ?{cancel} GROUP BY 1, 2\"\"\", (desde, hasta))\n        for s, m, n in cur.fetchall():",
   "        if \"ESTATUS\" in cols_pv:\n            cancel += \" AND COALESCE(p.ESTATUS, '') <> 'C'\"\n        imp = \"d.PRECIO_TOTAL_NETO\" if \"PRECIO_TOTAL_NETO\" in _cols(cur, \"DOCTOS_PV_DET\") else \"0\"\n        cur.execute(f\"\"\"SELECT {c_suc}, d.ARTICULO_ID, EXTRACT(MONTH FROM p.FECHA), p.CLIENTE_ID,\n                               SUM(CASE WHEN p.TIPO_DOCTO = 'D' THEN -ABS(d.UNIDADES) ELSE d.UNIDADES END),\n                               SUM(CASE WHEN p.TIPO_DOCTO = 'D' THEN -ABS({imp}) ELSE {imp} END)\n                        FROM DOCTOS_PV p JOIN DOCTOS_PV_DET d ON d.DOCTO_PV_ID = p.DOCTO_PV_ID\n                        WHERE p.TIPO_DOCTO IN ('V', 'D') AND p.FECHA >= ? AND p.FECHA < ?{cancel}\n                        GROUP BY 1, 2, 3, 4\"\"\", (desde, hasta))\n        repartir(\"Punto de venta\", cur.fetchall())\n        cur.execute(f\"\"\"SELECT {c_suc}, EXTRACT(MONTH FROM p.FECHA), COUNT(*) FROM DOCTOS_PV p\n                        WHERE p.TIPO_DOCTO = 'V' AND p.FECHA >= ? AND p.FECHA < ?{cancel} GROUP BY 1, 2\"\"\", (desde, hasta))\n        for s, m, n in cur.fetchall():"
  ],
  [
   "            excluir = (\" AND NOT (p.TIPO_DOCTO = 'F' AND EXISTS (SELECT 1 FROM DOCTOS_VE_LIGAS l JOIN DOCTOS_VE r\"\n                       \" ON r.DOCTO_VE_ID = l.DOCTO_VE_FTE_ID WHERE l.DOCTO_VE_DEST_ID = p.DOCTO_VE_ID AND r.TIPO_DOCTO = 'R'))\")\n        imp = \"d.PRECIO_TOTAL_NETO\" if \"PRECIO_TOTAL_NETO\" in _cols(cur, \"DOCTOS_VE_DET\") else \"0\"\n        cur.execute(f\"\"\"SELECT {c_suc}, d.ARTICULO_ID, EXTRACT(MONTH FROM p.FECHA), SUM(d.UNIDADES), SUM({imp})\n                        FROM DOCTOS_VE p JOIN DOCTOS_VE_DET d ON d.DOCTO_VE_ID = p.DOCTO_VE_ID\n                        WHERE p.TIPO_DOCTO IN ('F', 'R') AND p.FECHA >= ? AND p.FECHA < ?{cancel}{excluir}\n                        GROUP BY 1, 2, 3\"\"\", (desde, hasta))\n        filas += [(\"Ventas (facturas/remisiones)\",) + tuple(r) for r in cur.fetchall()]\n        cur.execute(f\"\"\"SELECT {c_suc}, EXTRACT(MONTH FROM p.FECHA), COUNT(*) FROM DOCTOS_VE p\n                        WHERE p.TIPO_DOCTO IN ('F', 'R') AND p.FECHA >= ? AND p.FECHA < ?{cancel}{excluir} GROUP BY 1, 2\"\"\",\n                    (desde, hasta))\n        for s, m, n in cur.fetchall():\n            docs_ve[(s, int(m))] += int(n or 0)\n    return filas, tickets, docs_ve, devol, cancelados\n\n\ndef _info_articulos(cur, ids):",
   "            excluir = (\" AND NOT (p.TIPO_DOCTO = 'F' AND EXISTS (SELECT 1 FROM DOCTOS_VE_LIGAS l JOIN DOCTOS_VE r\"\n                       \" ON r.DOCTO_VE_ID = l.DOCTO_VE_FTE_ID WHERE l.DOCTO_VE_DEST_ID = p.DOCTO_VE_ID AND r.TIPO_DOCTO = 'R'))\")\n        imp = \"d.PRECIO_TOTAL_NETO\" if \"PRECIO_TOTAL_NETO\" in _cols(cur, \"DOCTOS_VE_DET\") else \"0\"\n        cur.execute(f\"\"\"SELECT {c_suc}, d.ARTICULO_ID, EXTRACT(MONTH FROM p.FECHA), p.CLIENTE_ID, SUM(d.UNIDADES), SUM({imp})\n                        FROM DOCTOS_VE p JOIN DOCTOS_VE_DET d ON d.DOCTO_VE_ID = p.DOCTO_VE_ID\n                        WHERE p.TIPO_DOCTO IN ('F', 'R') AND p.FECHA >= ? AND p.FECHA < ?{cancel}{excluir}\n                        GROUP BY 1, 2, 3, 4\"\"\", (desde, hasta))\n        repartir(\"Ventas (facturas/remisiones)\", cur.fetchall())\n        cur.execute(f\"\"\"SELECT {c_suc}, EXTRACT(MONTH FROM p.FECHA), COUNT(*) FROM DOCTOS_VE p\n                        WHERE p.TIPO_DOCTO IN ('F', 'R') AND p.FECHA >= ? AND p.FECHA < ?{cancel}{excluir} GROUP BY 1, 2\"\"\",\n                    (desde, hasta))\n        for s, m, n in cur.fetchall():\n            docs_ve[(s, int(m))] += int(n or 0)\n    return filas, tickets, docs_ve, devol, cancelados, filas_grupo, grupo\n\n\ndef _info_articulos(cur, ids):"
  ],
  [
   "        seccion(\"traspasos\", _traspasos, cur, desde, hasta)\n        ids_art = set()\n        if secciones[\"ventas\"]:\n            ids_art = {f[2] for f in secciones[\"ventas\"][0] if f[2]}\n        info = _info_articulos(cur, ids_art) if ids_art else {}\n    finally:\n        con.close()",
   "        seccion(\"traspasos\", _traspasos, cur, desde, hasta)\n        ids_art = set()\n        if secciones[\"ventas\"]:\n            ids_art = {f[2] for f in secciones[\"ventas\"][0] if f[2]} | {f[2] for f in secciones[\"ventas\"][5] if f[2]}\n        info = _info_articulos(cur, ids_art) if ids_art else {}\n    finally:\n        con.close()"
  ],
  [
   "    # ---- Ventas\n    v = secciones.get(\"ventas\")\n    if v:\n        filas, tickets, docs_ve, devol, cancel = v\n        mes_tot = defaultdict(lambda: [0.0, 0.0])\n        canal_mes = defaultdict(lambda: defaultdict(float))\n        suc = defaultdict(lambda: {\"u\": 0.0, \"i\": 0.0, \"pv\": 0.0, \"mes\": defaultdict(float), \"art\": defaultdict(lambda: [0.0, 0.0])})",
   "    # ---- Ventas\n    v = secciones.get(\"ventas\")\n    if v:\n        filas, tickets, docs_ve, devol, cancel, filas_grupo, grupo = v\n        g_mes, g_art, g_suc = defaultdict(float), defaultdict(lambda: [0.0, 0.0]), defaultdict(float)\n        for canal, s, a, m, u, imp in filas_grupo:\n            if (info.get(a, {}).get(\"nombre\") or \"\").upper().startswith(\"ANTICIPO\"):\n                continue\n            u = float(u or 0); imp = float(imp or 0)\n            g_mes[int(m)] += imp; g_art[a][0] += u; g_art[a][1] += imp; g_suc[s] += imp\n        out[\"ventas_grupo\"] = {\n            \"clientes\": sorted(grupo.values()), \"total_importe\": _r(sum(g_mes.values())),\n            \"por_mes\": [_r(g_mes.get(m, 0)) for m in meses],\n            \"por_sucursal\": sorted([{\"sucursal\": nsuc(s), \"importe\": _r(i)} for s, i in g_suc.items()], key=lambda z: -z[\"importe\"]),\n            \"articulos\": sorted([{\"clave\": info.get(a, {}).get(\"clave\", \"\"), \"articulo\": info.get(a, {}).get(\"nombre\", str(a)),\n                                  \"linea\": info.get(a, {}).get(\"linea\", \"\"), \"marca\": info.get(a, {}).get(\"marca\", \"\"),\n                                  \"piezas\": _r(u), \"importe\": _r(i)} for a, (u, i) in g_art.items()], key=lambda z: -z[\"importe\"])[:40]}\n        mes_tot = defaultdict(lambda: [0.0, 0.0])\n        canal_mes = defaultdict(lambda: defaultdict(float))\n        suc = defaultdict(lambda: {\"u\": 0.0, \"i\": 0.0, \"pv\": 0.0, \"mes\": defaultdict(float), \"art\": defaultdict(lambda: [0.0, 0.0])})"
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
