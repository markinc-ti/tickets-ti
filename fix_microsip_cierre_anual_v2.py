# -*- coding: utf-8 -*-
"""Cierre del año v2: quita ANTICIPO de las ventas (se reporta aparte), arregla el desbordamiento en compras y agrega detalle por estatus. Requiere fix_microsip_cierre_anual.py."""
import os, sys

NOMBRE = 'fix_microsip_cierre_anual_v2.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_cierre.py'

ARCHIVOS = {
 "backend/microsip_cierre.py": [
  [
   "Reglas (las mismas que la Sugerencia de compras y la consulta por proveedor, confirmadas con la base real):\n  - Venta de Punto de venta: DOCTOS_PV tipo 'V' (tickets); la devolución 'D' resta. Sin cancelados.\n  - Venta del módulo de Ventas: DOCTOS_VE tipo F/R; no se cuenta la factura que viene de una remisión. Sin cancelados.\n  - Importe: PRECIO_TOTAL_NETO del renglón (sin IVA).\n  - Sucursal: DOCTOS_xx.SUCURSAL_ID (catálogo SUCURSALES).\n  - Compras: DOCTOS_CM 'R' y 'C' (sin la C que viene de una R), devolución 'D' resta.\n  - Órdenes de compra: DOCTOS_CM 'O'. Estatus N (sin recibir), P (parcial), R (recibida), C (cancelada).",
   "Reglas (las mismas que la Sugerencia de compras y la consulta por proveedor, confirmadas con la base real):\n  - Venta de Punto de venta: DOCTOS_PV tipo 'V' (tickets); la devolución 'D' resta. Sin cancelados.\n  - Venta del módulo de Ventas: DOCTOS_VE tipo F/R; no se cuenta la factura que viene de una remisión. Sin cancelados.\n  - Importe: PRECIO_TOTAL_NETO del renglón (sin IVA). El artículo ANTICIPO no es venta (es un cobro adelantado que\n    luego se vuelve a vender con el producto): se quita de las ventas y se reporta aparte, igual que en el Dashboard.\n  - Sucursal: DOCTOS_xx.SUCURSAL_ID (catálogo SUCURSALES).\n  - Compras: DOCTOS_CM 'R' y 'C' (sin la C que viene de una R), devolución 'D' resta.\n  - Órdenes de compra: DOCTOS_CM 'O'. Estatus N (sin recibir), P (parcial), R (recibida), C (cancelada)."
  ],
  [
   "    c_tc = \"c.TIPO_CAMBIO\" if \"TIPO_CAMBIO\" in cols else \"1\"\n    c_dsc = \"d.PCTJE_DSCTO\" if \"PCTJE_DSCTO\" in _cols(cur, \"DOCTOS_CM_DET\") else \"0\"\n    cur.execute(f\"\"\"SELECT EXTRACT(MONTH FROM c.FECHA), c.PROVEEDOR_ID, c.TIPO_DOCTO,\n                           SUM(d.UNIDADES * d.PRECIO_UNITARIO * (1 - COALESCE({c_dsc}, 0) / 100.0) * COALESCE({c_tc}, 1)),\n                           SUM(d.UNIDADES), COUNT(DISTINCT c.DOCTO_CM_ID)\n                    FROM DOCTOS_CM c JOIN DOCTOS_CM_DET d ON d.DOCTO_CM_ID = c.DOCTO_CM_ID\n                    WHERE c.TIPO_DOCTO IN ('R', 'C', 'D') AND COALESCE(c.ESTATUS, '') <> 'C' AND c.FECHA >= ? AND c.FECHA < ?{excluir}\n                    GROUP BY 1, 2, 3\"\"\", (desde, hasta))",
   "    c_tc = \"c.TIPO_CAMBIO\" if \"TIPO_CAMBIO\" in cols else \"1\"\n    c_dsc = \"d.PCTJE_DSCTO\" if \"PCTJE_DSCTO\" in _cols(cur, \"DOCTOS_CM_DET\") else \"0\"\n    cur.execute(f\"\"\"SELECT EXTRACT(MONTH FROM c.FECHA), c.PROVEEDOR_ID, c.TIPO_DOCTO,\n                           SUM(CAST(d.UNIDADES AS DOUBLE PRECISION) * CAST(d.PRECIO_UNITARIO AS DOUBLE PRECISION)\n                               * (1 - CAST(COALESCE({c_dsc}, 0) AS DOUBLE PRECISION) / 100.0)\n                               * CAST(COALESCE({c_tc}, 1) AS DOUBLE PRECISION)),\n                           SUM(CAST(d.UNIDADES AS DOUBLE PRECISION)), COUNT(DISTINCT c.DOCTO_CM_ID)\n                    FROM DOCTOS_CM c JOIN DOCTOS_CM_DET d ON d.DOCTO_CM_ID = c.DOCTO_CM_ID\n                    WHERE c.TIPO_DOCTO IN ('R', 'C', 'D') AND COALESCE(c.ESTATUS, '') <> 'C' AND c.FECHA >= ? AND c.FECHA < ?{excluir}\n                    GROUP BY 1, 2, 3\"\"\", (desde, hasta))"
  ],
  [
   "        canal_mes = defaultdict(lambda: defaultdict(float))\n        suc = defaultdict(lambda: {\"u\": 0.0, \"i\": 0.0, \"pv\": 0.0, \"mes\": defaultdict(float), \"art\": defaultdict(lambda: [0.0, 0.0])})\n        art = defaultdict(lambda: {\"u\": 0.0, \"i\": 0.0, \"mes\": defaultdict(float), \"suc\": defaultdict(float)})\n        for canal, s, a, m, u, imp in filas:\n            m = int(m); u = float(u or 0); imp = float(imp or 0)\n            mes_tot[m][0] += u; mes_tot[m][1] += imp\n            canal_mes[canal][m] += imp\n            x = suc[s]",
   "        canal_mes = defaultdict(lambda: defaultdict(float))\n        suc = defaultdict(lambda: {\"u\": 0.0, \"i\": 0.0, \"pv\": 0.0, \"mes\": defaultdict(float), \"art\": defaultdict(lambda: [0.0, 0.0])})\n        art = defaultdict(lambda: {\"u\": 0.0, \"i\": 0.0, \"mes\": defaultdict(float), \"suc\": defaultdict(float)})\n        anticipos = defaultdict(float)      # el ANTICIPO es un cobro adelantado, no venta: se reporta aparte\n        anticipos_mes = defaultdict(float)\n        for canal, s, a, m, u, imp in filas:\n            m = int(m); u = float(u or 0); imp = float(imp or 0)\n            if (info.get(a, {}).get(\"nombre\") or \"\").upper().startswith(\"ANTICIPO\"):\n                anticipos[s] += imp; anticipos_mes[m] += imp\n                continue\n            mes_tot[m][0] += u; mes_tot[m][1] += imp\n            canal_mes[canal][m] += imp\n            x = suc[s]"
  ],
  [
   "        out[\"ventas\"] = {\n            \"total_importe\": _r(total_i), \"total_piezas\": _r(sum(x[0] for x in mes_tot.values())),\n            \"tickets_pv\": total_t, \"documentos_ventas\": sum(docs_ve.values()),\n            \"por_mes\": [{\"mes\": MESES[m - 1], \"importe\": _r(mes_tot[m][1]), \"piezas\": _r(mes_tot[m][0]),\n                         \"tickets\": sum(n for (s, mm), n in tickets.items() if mm == m)} for m in meses],\n            \"por_canal\": [{\"canal\": c, \"importe\": _r(sum(d.values())), \"por_mes\": [_r(d.get(m, 0)) for m in meses]}",
   "        out[\"ventas\"] = {\n            \"total_importe\": _r(total_i), \"total_piezas\": _r(sum(x[0] for x in mes_tot.values())),\n            \"tickets_pv\": total_t, \"documentos_ventas\": sum(docs_ve.values()),\n            \"anticipos_excluidos\": _r(sum(anticipos.values())), \"anticipos_por_mes\": [_r(anticipos_mes.get(m, 0)) for m in meses],\n            \"por_mes\": [{\"mes\": MESES[m - 1], \"importe\": _r(mes_tot[m][1]), \"piezas\": _r(mes_tot[m][0]),\n                         \"tickets\": sum(n for (s, mm), n in tickets.items() if mm == m)} for m in meses],\n            \"por_canal\": [{\"canal\": c, \"importe\": _r(sum(d.values())), \"por_mes\": [_r(d.get(m, 0)) for m in meses]}"
  ],
  [
   "                \"documentos_ventas\": sum(n for (ss, m), n in docs_ve.items() if ss == s),\n                \"por_mes\": [_r(x[\"mes\"].get(m, 0)) for m in meses],\n                \"devoluciones\": devol.get(s, [0, 0])[0], \"importe_devuelto\": _r(devol.get(s, [0, 0])[1]),\n                \"tickets_cancelados\": cancel.get(s, 0),\n                \"top\": [{\"clave\": info.get(a, {}).get(\"clave\", \"\"), \"articulo\": info.get(a, {}).get(\"nombre\", str(a)),\n                         \"piezas\": _r(u), \"importe\": _r(i)} for a, (u, i) in top],\n            })",
   "                \"documentos_ventas\": sum(n for (ss, m), n in docs_ve.items() if ss == s),\n                \"por_mes\": [_r(x[\"mes\"].get(m, 0)) for m in meses],\n                \"devoluciones\": devol.get(s, [0, 0])[0], \"importe_devuelto\": _r(devol.get(s, [0, 0])[1]),\n                \"tickets_cancelados\": cancel.get(s, 0), \"anticipos_excluidos\": _r(anticipos.get(s, 0)),\n                \"top\": [{\"clave\": info.get(a, {}).get(\"clave\", \"\"), \"articulo\": info.get(a, {}).get(\"nombre\", str(a)),\n                         \"piezas\": _r(u), \"importe\": _r(i)} for a, (u, i) in top],\n            })"
  ],
  [
   "        nombres = {\"N\": \"Sin recibir\", \"P\": \"Recibida parcial\", \"R\": \"Recibida\", \"C\": \"Cancelada\"}\n        est = defaultdict(lambda: [0, 0.0])\n        dias, por_alm, por_usr, abiertas = [], defaultdict(list), defaultdict(list), []\n        for o in oc:\n            est[o[\"estatus\"]][0] += 1; est[o[\"estatus\"]][1] += o[\"importe\"]\n            if o[\"estatus\"] == \"C\":\n                continue\n            clave_alm = almacenes.get(o[\"almacen_id\"]) or \"Sin almacén\"",
   "        nombres = {\"N\": \"Sin recibir\", \"P\": \"Recibida parcial\", \"R\": \"Recibida\", \"C\": \"Cancelada\"}\n        est = defaultdict(lambda: [0, 0.0])\n        dias, por_alm, por_usr, abiertas = [], defaultdict(list), defaultdict(list), []\n        ligadas = defaultdict(int)\n        for o in oc:\n            est[o[\"estatus\"]][0] += 1; est[o[\"estatus\"]][1] += o[\"importe\"]\n            if o[\"primera\"]:\n                ligadas[o[\"estatus\"]] += 1\n            if o[\"estatus\"] == \"C\":\n                continue\n            clave_alm = almacenes.get(o[\"almacen_id\"]) or \"Sin almacén\""
  ],
  [
   "                            \"a_tiempo_15d\": round(sum(1 for d in v if d <= 15) / len(v) * 100, 1)} for k, v in g.items()],\n                          key=lambda z: -z[\"ordenes\"])\n        out[\"ordenes_compra\"] = {\n            \"total\": len(oc), \"por_estatus\": [{\"estatus\": nombres.get(k, k or \"?\"), \"ordenes\": n, \"importe\": _r(i)}\n                                              for k, (n, i) in est.items()],\n            \"dias_promedio_recepcion\": _prom(dias), \"mediana_recepcion\": _mediana(dias),\n            \"recibidas_en_15_dias\": round(sum(1 for d in dias if d <= 15) / len(dias) * 100, 1) if dias else None,\n            \"por_almacen\": grupo(por_alm), \"por_usuario\": grupo(por_usr),",
   "                            \"a_tiempo_15d\": round(sum(1 for d in v if d <= 15) / len(v) * 100, 1)} for k, v in g.items()],\n                          key=lambda z: -z[\"ordenes\"])\n        out[\"ordenes_compra\"] = {\n            \"total\": len(oc), \"por_estatus\": [{\"estatus\": nombres.get(k, k or \"?\"), \"clave\": k, \"ordenes\": n, \"importe\": _r(i),\n                                               \"con_recepcion\": ligadas.get(k, 0)} for k, (n, i) in est.items()],\n            \"dias_promedio_recepcion\": _prom(dias), \"mediana_recepcion\": _mediana(dias),\n            \"recibidas_en_15_dias\": round(sum(1 for d in dias if d <= 15) / len(dias) * 100, 1) if dias else None,\n            \"por_almacen\": grupo(por_alm), \"por_usuario\": grupo(por_usr),"
  ],
  [
   "                                       \"cancelados\": 0})\n        por_usr = defaultdict(lambda: {\"total\": 0, \"pendientes\": 0, \"dias\": []})\n        abiertos, dias_all = [], []\n        for p in pe:\n            est[p[\"estatus\"]][0] += 1; est[p[\"estatus\"]][1] += p[\"importe\"]\n            s = por_suc[nsuc(p[\"sucursal_id\"])]\n            quien = _t(vendedores.get(p[\"vendedor_id\"])) or p[\"usuario\"] or \"?\"\n            u = por_usr[quien]",
   "                                       \"cancelados\": 0})\n        por_usr = defaultdict(lambda: {\"total\": 0, \"pendientes\": 0, \"dias\": []})\n        abiertos, dias_all = [], []\n        ligados = defaultdict(int)\n        for p in pe:\n            est[p[\"estatus\"]][0] += 1; est[p[\"estatus\"]][1] += p[\"importe\"]\n            if p[\"cierre\"]:\n                ligados[p[\"estatus\"]] += 1\n            s = por_suc[nsuc(p[\"sucursal_id\"])]\n            quien = _t(vendedores.get(p[\"vendedor_id\"])) or p[\"usuario\"] or \"?\"\n            u = por_usr[quien]"
  ],
  [
   "                s[\"cerrados\"] += 1\n        abiertos.sort(key=lambda z: -z[\"dias_abierto\"])\n        out[\"pedidos\"] = {\n            \"total\": len(pe), \"por_estatus\": [{\"estatus\": nombres.get(k, k or \"?\"), \"pedidos\": n, \"importe\": _r(i)}\n                                              for k, (n, i) in est.items()],\n            \"dias_promedio_cierre\": _prom(dias_all), \"mediana_cierre\": _mediana(dias_all),\n            \"cerrados_en_7_dias\": round(sum(1 for d in dias_all if d <= 7) / len(dias_all) * 100, 1) if dias_all else None,\n            \"por_sucursal\": sorted([{\"sucursal\": k, \"pedidos\": v[\"total\"], \"cerrados\": v[\"cerrados\"], \"pendientes\": v[\"pendientes\"],",
   "                s[\"cerrados\"] += 1\n        abiertos.sort(key=lambda z: -z[\"dias_abierto\"])\n        out[\"pedidos\"] = {\n            \"total\": len(pe), \"por_estatus\": [{\"estatus\": nombres.get(k, k or \"?\"), \"clave\": k, \"pedidos\": n, \"importe\": _r(i),\n                                               \"con_documento\": ligados.get(k, 0)} for k, (n, i) in est.items()],\n            \"dias_promedio_cierre\": _prom(dias_all), \"mediana_cierre\": _mediana(dias_all),\n            \"cerrados_en_7_dias\": round(sum(1 for d in dias_all if d <= 7) / len(dias_all) * 100, 1) if dias_all else None,\n            \"por_sucursal\": sorted([{\"sucursal\": k, \"pedidos\": v[\"total\"], \"cerrados\": v[\"cerrados\"], \"pendientes\": v[\"pendientes\"],"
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
