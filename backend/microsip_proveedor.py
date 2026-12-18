"""Consulta por proveedor (etiqueta PROVEEDOR de los artículos en Microsip). Solo lectura.

Pedido de David (18 dic 2026): en el Dashboard de Mark Inc elegir un proveedor (la etiqueta / clasificador
PROVEEDOR de los artículos, ej. VILLA DE CORTES) y ver de sus productos:
  - lo más comprado y lo más vendido;
  - lo vendido en cada sucursal, por mes y por año;
  - una gráfica de línea de las ventas por mes;
  - todo en un Excel.

Datos (las mismas reglas que la Sugerencia de compras, ya confirmadas con la base real):
  - Venta de Punto de venta: DOCTOS_PV tipo 'V' (tickets); la devolución 'D' resta. Sin cancelados.
  - Venta del módulo de Ventas: DOCTOS_VE tipo F/R; no se cuenta la factura que viene de una remisión. Sin cancelados.
  - Importe de venta: PRECIO_TOTAL_NETO del renglón (sin IVA).
  - Compras: DOCTOS_CM tipo 'R' (recepción) y 'C' (compra) sin cancelar; la compra que viene de una recepción no se
    vuelve a contar (DOCTOS_CM_LIGAS). Devolución 'D' resta. Costo = precio con descuento × tipo de cambio (sin IVA).
  - Sucursal = el almacén del documento (nombre corto, sin "ALMACÉN").
"""
import io
import re
from collections import defaultdict
from datetime import date

import microsip

MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
ALMACEN_TRANSITO_ID = 645


def _t(v):
    return (v or "").strip() if isinstance(v, str) else v


def _cols(cur, tabla):
    cur.execute("SELECT TRIM(RDB$FIELD_NAME) FROM RDB$RELATION_FIELDS WHERE RDB$RELATION_NAME = ?", (tabla,))
    return {r[0] for r in cur.fetchall()}


def _lotes(ids, n=900):
    ids = list(ids)
    for i in range(0, len(ids), n):
        yield ids[i:i + n]


def _conectar(config):
    import fdb
    microsip._asegurar_cargado()
    try:
        return fdb.connect(dsn=microsip._dsn(config), user=config["microsip_usuario"], password=config["microsip_password"],
                           charset="ISO8859_1")
    except Exception:
        return microsip._conectar(config)


def nombre_almacen(nombre):
    n = _t(nombre) or ""
    n = re.sub(r"^ALMAC[EÉ�]N\s+", "", n, flags=re.I).strip()
    return n or _t(nombre)


def _clasificador_proveedor(cur):
    cur.execute("SELECT CLASIFICADOR_ID, NOMBRE FROM CLASIFICADORES_CAT WHERE TIPO_OBJETO = 'A'")
    cl = {cid: (_t(n) or "").upper() for cid, n in cur.fetchall()}
    return next((c for c, n in cl.items() if n == "PROVEEDOR"), None) or next((c for c, n in cl.items() if "PROVEEDOR" in n), None)


def opciones(config):
    """Los valores de la etiqueta PROVEEDOR con cuántos artículos tiene cada uno."""
    con = _conectar(config)
    try:
        cur = con.cursor()
        cid = _clasificador_proveedor(cur)
        if not cid:
            return {"proveedores": [], "aviso": "En Microsip no hay un clasificador de artículos llamado PROVEEDOR."}
        cur.execute("""SELECT v.VALOR_CLASIF_ID, v.VALOR, COUNT(e.ELEMENTO_ID)
                       FROM CLASIFICADORES_CAT_VALORES v
                       LEFT JOIN ELEMENTOS_CAT_CLASIF e ON e.VALOR_CLASIF_ID = v.VALOR_CLASIF_ID
                       WHERE v.CLASIFICADOR_ID = ? GROUP BY 1, 2""", (cid,))
        provs = [{"id": i, "nombre": _t(v) or f"Valor {i}", "articulos": int(n or 0)} for i, v, n in cur.fetchall()]
        provs = [p for p in provs if p["articulos"]]
        provs.sort(key=lambda p: p["nombre"])
        return {"proveedores": provs}
    finally:
        con.close()


def _articulos_de(cur, valor_id):
    cur.execute("SELECT ELEMENTO_ID FROM ELEMENTOS_CAT_CLASIF WHERE VALOR_CLASIF_ID = ?", (valor_id,))
    ids = {r[0] for r in cur.fetchall()}
    info = {}
    cols = _cols(cur, "ARTICULOS")
    c_lin = "LINEA_ARTICULO_ID" if "LINEA_ARTICULO_ID" in cols else "NULL"
    c_est = "ESTATUS" if "ESTATUS" in cols else "NULL"
    c_uv = "UNIDAD_VENTA" if "UNIDAD_VENTA" in cols else "NULL"
    lineas = {}
    try:
        cur.execute("SELECT LINEA_ARTICULO_ID, NOMBRE FROM LINEAS_ARTICULOS")
        lineas = {i: _t(n) for i, n in cur.fetchall()}
    except Exception:
        pass
    for lote in _lotes(ids):
        ph = ",".join("?" * len(lote))
        cur.execute(f"SELECT ARTICULO_ID, NOMBRE, {c_lin}, {c_est}, {c_uv} FROM ARTICULOS WHERE ARTICULO_ID IN ({ph})", tuple(lote))
        for aid, nom, lin, est, uv in cur.fetchall():
            info[aid] = {"id": aid, "nombre": _t(nom) or f"Artículo {aid}", "linea": lineas.get(lin, ""), "estatus": _t(est) or "",
                         "unidad": (_t(uv) or "").capitalize(), "clave": ""}
        cur.execute(f"SELECT ARTICULO_ID, CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID IN ({ph})", tuple(lote))
        for aid, clave in cur.fetchall():
            if aid in info and not info[aid]["clave"] and _t(clave):
                info[aid]["clave"] = _t(clave)
    return info


def _ventas(cur, ids, desde, hasta_excl):
    """[(almacen_id, articulo_id, año, mes, unidades, importe)] de Punto de venta + Ventas."""
    out = []
    cols_pv = _cols(cur, "DOCTOS_PV")
    if cols_pv:
        cancel = " AND p.FECHA_HORA_CANCELACION IS NULL" if "FECHA_HORA_CANCELACION" in cols_pv else ""
        if "ESTATUS" in cols_pv:
            cancel += " AND COALESCE(p.ESTATUS, '') <> 'C'"
        imp = "d.PRECIO_TOTAL_NETO" if "PRECIO_TOTAL_NETO" in _cols(cur, "DOCTOS_PV_DET") else "0"
        cur.execute(f"""SELECT p.ALMACEN_ID, d.ARTICULO_ID, EXTRACT(YEAR FROM p.FECHA), EXTRACT(MONTH FROM p.FECHA),
                               SUM(CASE WHEN p.TIPO_DOCTO = 'D' THEN -ABS(d.UNIDADES) ELSE d.UNIDADES END),
                               SUM(CASE WHEN p.TIPO_DOCTO = 'D' THEN -ABS({imp}) ELSE {imp} END)
                        FROM DOCTOS_PV p JOIN DOCTOS_PV_DET d ON d.DOCTO_PV_ID = p.DOCTO_PV_ID
                        WHERE p.TIPO_DOCTO IN ('V', 'D') AND p.FECHA >= ? AND p.FECHA < ?{cancel}
                        GROUP BY 1, 2, 3, 4""", (desde, hasta_excl))
        out += [r for r in cur.fetchall() if r[1] in ids]
    cols_ve = _cols(cur, "DOCTOS_VE")
    if cols_ve and "ALMACEN_ID" in cols_ve:
        cancel = " AND p.FECHA_HORA_CANCELACION IS NULL" if "FECHA_HORA_CANCELACION" in cols_ve else ""
        cancel += " AND COALESCE(p.ESTATUS, '') <> 'C'"
        excluir = ""
        if _cols(cur, "DOCTOS_VE_LIGAS") >= {"DOCTO_VE_FTE_ID", "DOCTO_VE_DEST_ID"}:
            excluir = (" AND NOT (p.TIPO_DOCTO = 'F' AND EXISTS (SELECT 1 FROM DOCTOS_VE_LIGAS l JOIN DOCTOS_VE r"
                       " ON r.DOCTO_VE_ID = l.DOCTO_VE_FTE_ID WHERE l.DOCTO_VE_DEST_ID = p.DOCTO_VE_ID AND r.TIPO_DOCTO = 'R'))")
        imp = "d.PRECIO_TOTAL_NETO" if "PRECIO_TOTAL_NETO" in _cols(cur, "DOCTOS_VE_DET") else "0"
        cur.execute(f"""SELECT p.ALMACEN_ID, d.ARTICULO_ID, EXTRACT(YEAR FROM p.FECHA), EXTRACT(MONTH FROM p.FECHA),
                               SUM(d.UNIDADES), SUM({imp})
                        FROM DOCTOS_VE p JOIN DOCTOS_VE_DET d ON d.DOCTO_VE_ID = p.DOCTO_VE_ID
                        WHERE p.TIPO_DOCTO IN ('F', 'R') AND p.FECHA >= ? AND p.FECHA < ?{cancel}{excluir}
                        GROUP BY 1, 2, 3, 4""", (desde, hasta_excl))
        out += [r for r in cur.fetchall() if r[1] in ids]
    return out


def _compras(cur, ids, desde, hasta_excl, diag):
    """[(articulo_id, año, mes, proveedor_id, almacen_id, unidades, importe, fecha, folio)]."""
    cols = _cols(cur, "DOCTOS_CM")
    if not cols:
        return []
    excluir = ""
    if _cols(cur, "DOCTOS_CM_LIGAS") >= {"DOCTO_CM_FTE_ID", "DOCTO_CM_DEST_ID"}:
        excluir = (" AND NOT (c.TIPO_DOCTO = 'C' AND EXISTS (SELECT 1 FROM DOCTOS_CM_LIGAS l JOIN DOCTOS_CM r"
                   " ON r.DOCTO_CM_ID = l.DOCTO_CM_FTE_ID WHERE l.DOCTO_CM_DEST_ID = c.DOCTO_CM_ID AND r.TIPO_DOCTO = 'R'))")
    else:
        diag["compras"] = "Sin DOCTOS_CM_LIGAS: se cuentan recepciones y compras."
    c_alm = "c.ALMACEN_ID" if "ALMACEN_ID" in cols else "NULL"
    c_tc = "c.TIPO_CAMBIO" if "TIPO_CAMBIO" in cols else "1"
    cdet = _cols(cur, "DOCTOS_CM_DET")
    c_dsc = "d.PCTJE_DSCTO" if "PCTJE_DSCTO" in cdet else "0"
    cur.execute(f"""SELECT d.ARTICULO_ID, c.FECHA, c.PROVEEDOR_ID, {c_alm}, c.TIPO_DOCTO, d.UNIDADES, d.PRECIO_UNITARIO, {c_dsc}, {c_tc}, c.FOLIO
                    FROM DOCTOS_CM c JOIN DOCTOS_CM_DET d ON d.DOCTO_CM_ID = c.DOCTO_CM_ID
                    WHERE c.TIPO_DOCTO IN ('R', 'C', 'D') AND COALESCE(c.ESTATUS, '') <> 'C' AND c.FECHA >= ? AND c.FECHA < ?{excluir}""",
                (desde, hasta_excl))
    out = []
    for a, f, prov, alm, tipo, u, pu, dsc, tc, folio in cur.fetchall():
        if a not in ids:
            continue
        signo = -1 if _t(tipo) == "D" else 1
        u = float(u or 0) * signo
        imp = abs(float(u)) * float(pu or 0) * (1 - float(dsc or 0) / 100.0) * float(tc or 1) * signo
        out.append((a, f.year, f.month, prov, alm, u, imp, f, _t(folio)))
    return out


def _nombres(cur, tabla, campo_id, ids):
    out = {}
    for lote in _lotes([i for i in ids if i]):
        cur.execute(f"SELECT {campo_id}, NOMBRE FROM {tabla} WHERE {campo_id} IN ({','.join('?' * len(lote))})", tuple(lote))
        out.update({i: _t(n) for i, n in cur.fetchall()})
    return out


def _mes_key(a, m):
    return f"{int(a):04d}-{int(m):02d}"


def _etq(k):
    a, m = k.split("-")
    return f"{MESES[int(m) - 1]} {a}"


def reporte(config, valor_id, desde, hasta_excl):
    con = _conectar(config)
    diag = {}
    try:
        cur = con.cursor()
        cur.execute("SELECT VALOR FROM CLASIFICADORES_CAT_VALORES WHERE VALOR_CLASIF_ID = ?", (valor_id,))
        r = cur.fetchone()
        if not r:
            raise ValueError("Ese proveedor no existe en Microsip.")
        proveedor = _t(r[0])
        info = _articulos_de(cur, valor_id)
        ids = set(info)
        ventas = _ventas(cur, ids, desde, hasta_excl) if ids else []
        compras = _compras(cur, ids, desde, hasta_excl, diag) if ids else []
        alm_n = _nombres(cur, "ALMACENES", "ALMACEN_ID", {v[0] for v in ventas} | {c[4] for c in compras})
        prov_n = _nombres(cur, "PROVEEDORES", "PROVEEDOR_ID", {c[3] for c in compras})
    finally:
        con.close()

    # Meses del periodo (aunque no haya venta, para que la gráfica no salte meses)
    meses = []
    a, m = desde.year, desde.month
    ult = date.fromordinal(hasta_excl.toordinal() - 1)
    while (a, m) <= (ult.year, ult.month):
        meses.append(_mes_key(a, m))
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)

    def nuevo():
        return {"vu": 0.0, "vi": 0.0, "cu": 0.0, "ci": 0.0}

    por_mes = {k: nuevo() for k in meses}
    por_art = defaultdict(lambda: {**nuevo(), "suc": defaultdict(float), "mes": defaultdict(float), "ult": None})
    por_suc = defaultdict(lambda: {"u": 0.0, "i": 0.0, "mes": defaultdict(float), "mes_i": defaultdict(float)})
    por_suc_art = defaultdict(float)
    for alm, art, an, me, u, imp in ventas:
        k = _mes_key(an, me)
        u, imp = float(u or 0), float(imp or 0)
        x = por_mes.setdefault(k, nuevo()); x["vu"] += u; x["vi"] += imp
        pa = por_art[art]; pa["vu"] += u; pa["vi"] += imp; pa["suc"][alm] += u; pa["mes"][k] += u
        ps = por_suc[alm]; ps["u"] += u; ps["i"] += imp; ps["mes"][k] += u; ps["mes_i"][k] += imp
        por_suc_art[(alm, art)] += u
    por_prov = defaultdict(lambda: {"u": 0.0, "i": 0.0, "docs": set()})
    detalle_compras = []
    for art, an, me, prov, alm, u, imp, f, folio in compras:
        k = _mes_key(an, me)
        x = por_mes.setdefault(k, nuevo()); x["cu"] += u; x["ci"] += imp
        pa = por_art[art]; pa["cu"] += u; pa["ci"] += imp
        if u > 0 and (not pa["ult"] or f > pa["ult"]["f"]):
            pa["ult"] = {"f": f, "folio": folio, "proveedor": prov_n.get(prov, "")}
        pp = por_prov[prov]; pp["u"] += u; pp["i"] += imp; pp["docs"].add(folio)
        detalle_compras.append({"fecha": f.isoformat()[:10], "folio": folio, "proveedor": prov_n.get(prov, ""),
                                "almacen": nombre_almacen(alm_n.get(alm, "")) if alm else "", "clave": info[art]["clave"],
                                "articulo": info[art]["nombre"], "unidades": round(u, 2), "importe": round(imp, 2)})

    def r2(v):
        return round(v, 2)

    tabla_meses = [{"mes": k, "etiqueta": _etq(k), "ventas_u": r2(v["vu"]), "ventas_importe": r2(v["vi"]),
                    "compras_u": r2(v["cu"]), "compras_importe": r2(v["ci"])} for k, v in sorted(por_mes.items())]
    anios = defaultdict(nuevo)
    for k, v in por_mes.items():
        y = anios[k[:4]]
        for c in v:
            y[c] += v[c]
    tabla_anios = [{"anio": k, "ventas_u": r2(v["vu"]), "ventas_importe": r2(v["vi"]), "compras_u": r2(v["cu"]),
                    "compras_importe": r2(v["ci"])} for k, v in sorted(anios.items())]
    sucs = sorted(por_suc, key=lambda s: -por_suc[s]["u"])
    tabla_suc = [{"almacen_id": s, "sucursal": nombre_almacen(alm_n.get(s, f"Almacén {s}")), "unidades": r2(por_suc[s]["u"]),
                  "importe": r2(por_suc[s]["i"]),
                  "por_mes": {k: r2(por_suc[s]["mes"].get(k, 0)) for k in meses},
                  "por_mes_importe": {k: r2(por_suc[s]["mes_i"].get(k, 0)) for k in meses},
                  "por_anio": {y: r2(sum(v for k, v in por_suc[s]["mes"].items() if k[:4] == y)) for y in anios}}
                 for s in sucs if s != ALMACEN_TRANSITO_ID]
    arts = []
    for aid, i in info.items():
        x = por_art.get(aid)
        x = x if x is not None else {**nuevo(), "suc": {}, "mes": {}, "ult": None}
        arts.append({"id": aid, "clave": i["clave"], "articulo": i["nombre"], "linea": i["linea"], "unidad": i["unidad"],
                     "estatus": "Activo" if i["estatus"] in ("", "A") else ("Baja" if i["estatus"] == "B" else i["estatus"]),
                     "vendidas": r2(x["vu"]), "importe_venta": r2(x["vi"]), "compradas": r2(x["cu"]), "importe_compra": r2(x["ci"]),
                     "ultima_compra": x["ult"]["f"].isoformat()[:10] if x["ult"] else "",
                     "ultimo_proveedor": x["ult"]["proveedor"] if x["ult"] else "",
                     "por_sucursal": {nombre_almacen(alm_n.get(s, str(s))): r2(u) for s, u in x["suc"].items() if u},
                     "por_mes": {k: r2(v) for k, v in x["mes"].items() if v}})
    arts.sort(key=lambda z: (-z["vendidas"], z["articulo"]))
    mas_vendidos = [z for z in arts if z["vendidas"] > 0][:50]
    mas_comprados = sorted([z for z in arts if z["compradas"] > 0], key=lambda z: -z["compradas"])[:50]
    top_por_suc = []
    for s in sucs:
        if s == ALMACEN_TRANSITO_ID:
            continue
        top = sorted(((u, a) for (ss, a), u in por_suc_art.items() if ss == s and u > 0), key=lambda t: -t[0])[:10]
        for n, (u, a) in enumerate(top, 1):
            top_por_suc.append({"sucursal": nombre_almacen(alm_n.get(s, str(s))), "lugar": n, "clave": info[a]["clave"],
                                "articulo": info[a]["nombre"], "unidades": r2(u)})
    tv = sum(v["vu"] for v in por_mes.values()); ti = sum(v["vi"] for v in por_mes.values())
    mejor = max(tabla_meses, key=lambda z: z["ventas_u"], default=None)
    return {
        "proveedor": proveedor, "valor_id": valor_id,
        "desde": desde.isoformat(), "hasta": ult.isoformat(), "meses": meses,
        "resumen": {"articulos": len(info), "articulos_con_venta": sum(1 for z in arts if z["vendidas"] > 0),
                    "articulos_sin_venta": sum(1 for z in arts if z["vendidas"] <= 0),
                    "vendidas": r2(tv), "importe_venta": r2(ti),
                    "compradas": r2(sum(v["cu"] for v in por_mes.values())), "importe_compra": r2(sum(v["ci"] for v in por_mes.values())),
                    "mejor_mes": {"etiqueta": mejor["etiqueta"], "unidades": mejor["ventas_u"]} if mejor and mejor["ventas_u"] > 0 else None,
                    "sucursal_top": tabla_suc[0]["sucursal"] if tabla_suc and tabla_suc[0]["unidades"] > 0 else None},
        "por_mes": tabla_meses, "por_anio": tabla_anios, "por_sucursal": tabla_suc,
        "articulos": arts, "mas_vendidos": mas_vendidos, "mas_comprados": mas_comprados, "top_por_sucursal": top_por_suc,
        "compras_por_proveedor": sorted([{"proveedor": prov_n.get(p, f"Proveedor {p}"), "unidades": r2(v["u"]), "importe": r2(v["i"]),
                                          "documentos": len(v["docs"])} for p, v in por_prov.items()], key=lambda z: -z["importe"]),
        "detalle_compras": sorted(detalle_compras, key=lambda z: z["fecha"], reverse=True),
        "diagnostico": diag,
    }


# ------------------------------------------------------------------------------------------------ Excel
def excel(r, empresa_nombre=""):
    from openpyxl import Workbook
    from openpyxl.chart import LineChart, Reference
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    A = "Arial"
    cab = PatternFill("solid", fgColor="D8192F")
    wb = Workbook()
    sub = f"{empresa_nombre} · Proveedor {r['proveedor']} · del {r['desde']} al {r['hasta']} · importes sin IVA"
    DIN = '$#,##0.00;($#,##0.00);-'
    NUM = '#,##0.##;(#,##0.##);-'

    def encabezado(ws, titulo, columnas, fila=4):
        ws["A1"] = titulo; ws["A1"].font = Font(name=A, size=14, bold=True)
        ws["A2"] = sub; ws["A2"].font = Font(name=A, size=9, color="595959")
        for i, t in enumerate(columnas, 1):
            c = ws.cell(row=fila, column=i, value=t)
            c.font = Font(name=A, bold=True, color="FFFFFF"); c.fill = cab
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.freeze_panes = ws.cell(row=fila + 1, column=1)

    def celda(ws, f, c, v, fmt=None, bold=False):
        x = ws.cell(row=f, column=c, value=v); x.font = Font(name=A, bold=bold)
        if fmt:
            x.number_format = fmt
        return x

    def anchos(ws, lista):
        for i, w in enumerate(lista, 1):
            ws.column_dimensions[get_column_letter(i)].width = w

    def totales(ws, fila, primera, ultima, cols_fmt):
        celda(ws, fila, 1, "Total", bold=True)
        for col, fmt in cols_fmt:
            L = get_column_letter(col)
            celda(ws, fila, col, f"=SUM({L}{primera}:{L}{ultima})" if ultima >= primera else 0, fmt, True)

    # Resumen
    ws = wb.active; ws.title = "Resumen"
    ws["A1"] = f"Proveedor: {r['proveedor']}"; ws["A1"].font = Font(name=A, size=16, bold=True)
    ws["A2"] = sub; ws["A2"].font = Font(name=A, size=9, color="595959")
    res = r["resumen"]
    filas = [("Artículos con esta etiqueta", res["articulos"], NUM), ("Con venta en el periodo", res["articulos_con_venta"], NUM),
             ("Sin venta en el periodo", res["articulos_sin_venta"], NUM),
             ("Piezas vendidas", res["vendidas"], NUM), ("Venta (sin IVA)", res["importe_venta"], DIN),
             ("Piezas compradas", res["compradas"], NUM), ("Compras (sin IVA)", res["importe_compra"], DIN),
             ("Mes con más venta", f"{res['mejor_mes']['etiqueta']} ({res['mejor_mes']['unidades']:g} pzas)" if res["mejor_mes"] else "—", None),
             ("Sucursal que más vende", res["sucursal_top"] or "—", None)]
    for i, (k, v, fmt) in enumerate(filas, 4):
        celda(ws, i, 1, k, bold=True); celda(ws, i, 2, v, fmt)
    celda(ws, 15, 1, "Cómo se cuenta", bold=True)
    notas = ["Venta: tickets de Punto de venta (menos devoluciones) + facturas y remisiones de Ventas, sin cancelados.",
             "La factura que sale de una remisión no se cuenta dos veces. Importes sin IVA.",
             "Compras: recepciones y compras sin cancelar (la compra que viene de una recepción no se repite), menos devoluciones.",
             "Sucursal = almacén del documento."]
    for i, n in enumerate(notas, 16):
        celda(ws, i, 1, n)
    anchos(ws, [34, 40])

    # Por mes con gráfica de línea
    ws = wb.create_sheet("Por mes")
    encabezado(ws, "Ventas y compras por mes", ["Mes", "Piezas vendidas", "Venta sin IVA", "Piezas compradas", "Compras sin IVA"])
    for j, m in enumerate(r["por_mes"], 5):
        celda(ws, j, 1, m["etiqueta"]); celda(ws, j, 2, m["ventas_u"], NUM); celda(ws, j, 3, m["ventas_importe"], DIN)
        celda(ws, j, 4, m["compras_u"], NUM); celda(ws, j, 5, m["compras_importe"], DIN)
    ult = 4 + len(r["por_mes"])
    totales(ws, ult + 1, 5, ult, [(2, NUM), (3, DIN), (4, NUM), (5, DIN)])
    anchos(ws, [14, 16, 18, 17, 18])
    if r["por_mes"]:
        for cols, titulo, eje, ancla in (((2, 4), "Piezas vendidas y compradas por mes", "Piezas", "G4"),
                                         ((3, 5), "Venta y compras por mes (sin IVA)", "$", "G22")):
            ch = LineChart(); ch.title = titulo; ch.y_axis.title = eje; ch.height = 8; ch.width = 22
            for c in cols:
                ch.add_data(Reference(ws, min_col=c, min_row=4, max_row=ult), titles_from_data=True)
            ch.set_categories(Reference(ws, min_col=1, min_row=5, max_row=ult))
            ch.x_axis.delete = False; ch.y_axis.delete = False; ch.roundedCorners = False
            ch.legend.overlay = False
            for se in ch.series:
                se.smooth = False
            ws.add_chart(ch, ancla)

    # Por año
    ws = wb.create_sheet("Por año")
    encabezado(ws, "Ventas y compras por año", ["Año", "Piezas vendidas", "Venta sin IVA", "Piezas compradas", "Compras sin IVA"])
    for j, y in enumerate(r["por_anio"], 5):
        celda(ws, j, 1, str(y["anio"])); celda(ws, j, 2, y["ventas_u"], NUM); celda(ws, j, 3, y["ventas_importe"], DIN)
        celda(ws, j, 4, y["compras_u"], NUM); celda(ws, j, 5, y["compras_importe"], DIN)
    anchos(ws, [10, 16, 18, 17, 18])

    # Sucursal por mes (piezas) con gráfica de línea por sucursal
    meses = r["meses"]
    for titulo_h, clave, fmt in (("Sucursal por mes", "por_mes", NUM), ("Sucursal por mes ($)", "por_mes_importe", DIN)):
        ws = wb.create_sheet(titulo_h)
        encabezado(ws, f"Vendido en cada sucursal por mes ({'piezas' if fmt == NUM else 'importe sin IVA'})",
                   ["Mes"] + [s["sucursal"] for s in r["por_sucursal"]] + ["Total"])
        for j, k in enumerate(meses, 5):
            celda(ws, j, 1, _etq(k))
            for i, s in enumerate(r["por_sucursal"], 2):
                celda(ws, j, i, s[clave].get(k, 0), fmt)
            n = len(r["por_sucursal"])
            celda(ws, j, n + 2, f"=SUM(B{j}:{get_column_letter(n + 1)}{j})" if n else 0, fmt, True)
        ult = 4 + len(meses)
        totales(ws, ult + 1, 5, ult, [(i, fmt) for i in range(2, len(r["por_sucursal"]) + 3)])
        anchos(ws, [12] + [14] * (len(r["por_sucursal"]) + 1))
        if fmt == NUM and r["por_sucursal"] and meses:
            ch = LineChart(); ch.title = "Piezas vendidas por sucursal y mes"; ch.height = 10; ch.width = 26
            ch.add_data(Reference(ws, min_col=2, max_col=1 + min(len(r["por_sucursal"]), 10), min_row=4, max_row=ult), titles_from_data=True)
            ch.set_categories(Reference(ws, min_col=1, min_row=5, max_row=ult))
            ch.x_axis.delete = False; ch.y_axis.delete = False; ch.roundedCorners = False; ch.legend.overlay = False
            for se in ch.series:
                se.smooth = False
            ws.add_chart(ch, f"A{ult + 4}")

    # Sucursal por año
    ws = wb.create_sheet("Sucursal por año")
    anios = [y["anio"] for y in r["por_anio"]]
    encabezado(ws, "Vendido en cada sucursal por año (piezas)", ["Sucursal"] + anios + ["Total piezas", "Venta sin IVA"])
    for j, s in enumerate(r["por_sucursal"], 5):
        celda(ws, j, 1, s["sucursal"])
        for i, y in enumerate(anios, 2):
            celda(ws, j, i, s["por_anio"].get(y, 0), NUM)
        celda(ws, j, len(anios) + 2, s["unidades"], NUM); celda(ws, j, len(anios) + 3, s["importe"], DIN)
    anchos(ws, [26] + [12] * len(anios) + [14, 16])

    def hoja_arts(nombre, titulo, lista, extra_suc=False):
        ws = wb.create_sheet(nombre)
        cols = ["Clave", "Artículo", "Línea", "Piezas vendidas", "Venta sin IVA", "Piezas compradas", "Compras sin IVA",
                "Última compra", "Último proveedor", "Estatus"]
        sucs = [s["sucursal"] for s in r["por_sucursal"]] if extra_suc else []
        encabezado(ws, titulo, cols + sucs)
        for j, a in enumerate(lista, 5):
            for i, (v, fmt) in enumerate([(a["clave"], None), (a["articulo"], None), (a["linea"], None), (a["vendidas"], NUM),
                                          (a["importe_venta"], DIN), (a["compradas"], NUM), (a["importe_compra"], DIN),
                                          (a["ultima_compra"], None), (a["ultimo_proveedor"], None), (a["estatus"], None)], 1):
                celda(ws, j, i, v, fmt)
            for i, s in enumerate(sucs, len(cols) + 1):
                celda(ws, j, i, a["por_sucursal"].get(s, 0), NUM)
        ult = 4 + len(lista)
        totales(ws, ult + 1, 5, ult, [(4, NUM), (5, DIN), (6, NUM), (7, DIN)])
        anchos(ws, [14, 50, 18, 12, 15, 12, 15, 13, 28, 9] + [12] * len(sucs))
        ws.auto_filter.ref = f"A4:{get_column_letter(len(cols) + len(sucs))}{max(ult, 5)}"

    hoja_arts("Más vendidos", "Lo más vendido (top 50)", r["mas_vendidos"])
    hoja_arts("Más comprados", "Lo más comprado (top 50)", r["mas_comprados"])
    hoja_arts("Todos los artículos", "Todos los artículos del proveedor (con lo vendido en cada sucursal)", r["articulos"], True)

    ws = wb.create_sheet("Top por sucursal")
    encabezado(ws, "Los 10 más vendidos de cada sucursal", ["Sucursal", "Lugar", "Clave", "Artículo", "Piezas"])
    for j, x in enumerate(r["top_por_sucursal"], 5):
        for i, (v, fmt) in enumerate([(x["sucursal"], None), (x["lugar"], None), (x["clave"], None), (x["articulo"], None),
                                      (x["unidades"], NUM)], 1):
            celda(ws, j, i, v, fmt)
    anchos(ws, [24, 7, 14, 50, 10])

    ws = wb.create_sheet("Compras")
    encabezado(ws, "Compras de estos artículos", ["Fecha", "Folio", "Proveedor", "Almacén", "Clave", "Artículo", "Piezas", "Importe sin IVA"])
    for j, x in enumerate(r["detalle_compras"], 5):
        for i, (v, fmt) in enumerate([(x["fecha"], None), (x["folio"], None), (x["proveedor"], None), (x["almacen"], None),
                                      (x["clave"], None), (x["articulo"], None), (x["unidades"], NUM), (x["importe"], DIN)], 1):
            celda(ws, j, i, v, fmt)
    ult = 4 + len(r["detalle_compras"])
    totales(ws, ult + 1, 5, ult, [(7, NUM), (8, DIN)])
    anchos(ws, [11, 12, 30, 18, 14, 48, 10, 15])
    if r["detalle_compras"]:
        ws.auto_filter.ref = f"A4:H{ult}"

    out = io.BytesIO(); wb.save(out)
    return out.getvalue()
