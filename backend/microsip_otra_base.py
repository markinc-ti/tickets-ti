"""Consultar OTRA base de Microsip (ej. "MARK INC", la de años anteriores) que está en la misma carpeta y servidor que
la base configurada (ej. C:\\Microsip datos\\MARK INC 2026.FDB). Solo lectura: ventas por artículo en un periodo.
Pedido de David (1 dic 2026)."""
import re
from datetime import date

import microsip
from microsip_surtido import _cols, _conectar, _t, TIPOS_PV_VENTA


def ruta_otra_base(config, nombre):
    """Misma carpeta que la base configurada + el nombre que se pide (sin carpetas, para no salirse)."""
    nombre = (nombre or "").strip()
    if not nombre or not re.fullmatch(r"[A-Za-z0-9 ._()\-ÁÉÍÓÚÑáéíóúñ]{1,80}", nombre) or ".." in nombre:
        raise ValueError("Escribe solo el nombre de la base (ej. MARK INC), sin carpetas.")
    if not nombre.upper().endswith(".FDB"):
        nombre += ".FDB"
    ruta = config["microsip_ruta_db"]
    sep = "\\" if "\\" in ruta else "/"
    carpeta = ruta.rsplit(sep, 1)[0] if sep in ruta else ""
    return f"{carpeta}{sep}{nombre}" if carpeta else nombre


def config_otra_base(config, nombre):
    return dict(config, microsip_ruta_db=ruta_otra_base(config, nombre))


def probar(config):
    """Conecta y dice de qué fecha a qué fecha hay ventas en esa base."""
    con = _conectar(config)
    try:
        cur = con.cursor()
        out = {"ruta": config["microsip_ruta_db"]}
        for t in ("DOCTOS_PV", "DOCTOS_VE"):
            if _cols(cur, t):
                cur.execute(f"SELECT MIN(FECHA), MAX(FECHA), COUNT(*) FROM {t}")
                a, b, n = cur.fetchone()
                out[t] = {"desde": a.isoformat() if a else None, "hasta": b.isoformat() if b else None, "documentos": n}
        return out
    finally:
        con.close()


def _importe(cols):
    for c in ("PRECIO_TOTAL_NETO", "IMPORTE_NETO", "IMPORTE"):
        if c in cols:
            return f"d.{c}"
    return "d.UNIDADES * d.PRECIO_UNITARIO" if "PRECIO_UNITARIO" in cols else "0"


def ventas_por_articulo(config, desde, hasta):
    """Ventas (Punto de venta: tickets − devoluciones; Ventas: facturas y remisiones, sin contar dos veces la factura de una
    remisión) por artículo y almacén. Importe sin IVA (precio total neto del renglón)."""
    con = _conectar(config)
    try:
        cur = con.cursor()
        v = {}   # (art, alm) → [unidades, importe, documentos]

        def sumar(art, alm, u, imp, n):
            x = v.setdefault((art, alm), [0.0, 0.0, 0])
            x[0] += float(u or 0); x[1] += float(imp or 0); x[2] += int(n or 0)

        cols_pv = _cols(cur, "DOCTOS_PV")
        if cols_pv:
            cancel = " AND p.FECHA_HORA_CANCELACION IS NULL" if "FECHA_HORA_CANCELACION" in cols_pv else ""
            if "ESTATUS" in cols_pv:
                cancel += " AND COALESCE(p.ESTATUS, '') <> 'C'"
            tipos = ",".join(f"'{x}'" for x in TIPOS_PV_VENTA)
            excluir = ""
            if "F" in TIPOS_PV_VENTA and _cols(cur, "DOCTOS_PV_LIGAS") >= {"DOCTO_PV_FTE_ID", "DOCTO_PV_DEST_ID"}:
                excluir = " AND NOT (p.TIPO_DOCTO = 'F' AND EXISTS (SELECT 1 FROM DOCTOS_PV_LIGAS l WHERE l.DOCTO_PV_DEST_ID = p.DOCTO_PV_ID))"
            imp = _importe(_cols(cur, "DOCTOS_PV_DET"))
            cur.execute(f"""SELECT d.ARTICULO_ID, p.ALMACEN_ID,
                                   SUM(CASE WHEN p.TIPO_DOCTO = 'D' THEN -ABS(d.UNIDADES) ELSE d.UNIDADES END),
                                   SUM(CASE WHEN p.TIPO_DOCTO = 'D' THEN -ABS({imp}) ELSE {imp} END),
                                   COUNT(DISTINCT p.DOCTO_PV_ID)
                            FROM DOCTOS_PV p JOIN DOCTOS_PV_DET d ON d.DOCTO_PV_ID = p.DOCTO_PV_ID
                            WHERE p.TIPO_DOCTO IN ({tipos}, 'D') AND p.FECHA >= ? AND p.FECHA <= ?{cancel}{excluir}
                            GROUP BY 1, 2""", (desde, hasta))
            for art, alm, u, i, n in cur.fetchall():
                sumar(art, alm, u, i, n)
        cols_ve = _cols(cur, "DOCTOS_VE")
        if cols_ve and "ALMACEN_ID" in cols_ve:
            cancel = " AND p.FECHA_HORA_CANCELACION IS NULL" if "FECHA_HORA_CANCELACION" in cols_ve else ""
            cancel += " AND COALESCE(p.ESTATUS, '') <> 'C'"
            excluir = ""
            if _cols(cur, "DOCTOS_VE_LIGAS") >= {"DOCTO_VE_FTE_ID", "DOCTO_VE_DEST_ID"}:
                excluir = (" AND NOT (p.TIPO_DOCTO = 'F' AND EXISTS (SELECT 1 FROM DOCTOS_VE_LIGAS l JOIN DOCTOS_VE r"
                           " ON r.DOCTO_VE_ID = l.DOCTO_VE_FTE_ID WHERE l.DOCTO_VE_DEST_ID = p.DOCTO_VE_ID AND r.TIPO_DOCTO = 'R'))")
            imp = _importe(_cols(cur, "DOCTOS_VE_DET"))
            cur.execute(f"""SELECT d.ARTICULO_ID, p.ALMACEN_ID, SUM(d.UNIDADES), SUM({imp}), COUNT(DISTINCT p.DOCTO_VE_ID)
                            FROM DOCTOS_VE p JOIN DOCTOS_VE_DET d ON d.DOCTO_VE_ID = p.DOCTO_VE_ID
                            WHERE p.TIPO_DOCTO IN ('F', 'R') AND p.FECHA >= ? AND p.FECHA <= ?{cancel}{excluir}
                            GROUP BY 1, 2""", (desde, hasta))
            for art, alm, u, i, n in cur.fetchall():
                sumar(art, alm, u, i, n)
        # nombres
        almacenes = {}
        cur.execute("SELECT ALMACEN_ID, NOMBRE FROM ALMACENES")
        for a, n in cur.fetchall():
            almacenes[a] = _t(n) or f"Almacén {a}"
        ids = sorted({a for a, _ in v})
        info = {}
        c_uv = "UNIDAD_VENTA" if "UNIDAD_VENTA" in _cols(cur, "ARTICULOS") else "NULL"
        for i in range(0, len(ids), 1000):
            lote = ids[i:i + 1000]
            cur.execute(f"SELECT ARTICULO_ID, NOMBRE, {c_uv} FROM ARTICULOS WHERE ARTICULO_ID IN ({','.join('?' * len(lote))})", tuple(lote))
            for a, n, u in cur.fetchall():
                info[a] = {"nombre": _t(n) or f"Artículo {a}", "unidad": (_t(u) or "").strip().capitalize(), "clave": ""}
            cur.execute(f"SELECT ARTICULO_ID, CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID IN ({','.join('?' * len(lote))})", tuple(lote))
            for a, c in cur.fetchall():
                if a in info and not info[a]["clave"] and c:
                    info[a]["clave"] = _t(c)
    finally:
        con.close()
    arts = {}
    for (a, alm), (u, i, n) in v.items():
        x = arts.setdefault(a, {"articulo_id": a, **info.get(a, {"nombre": f"Artículo {a}", "unidad": "", "clave": ""}),
                                "unidades": 0.0, "importe": 0.0, "documentos": 0, "por_almacen": {}})
        x["unidades"] += u; x["importe"] += i; x["documentos"] += n
        nom = almacenes.get(alm, f"Almacén {alm}")
        x["por_almacen"][nom] = x["por_almacen"].get(nom, 0.0) + u
    filas = sorted(arts.values(), key=lambda x: (-x["importe"], -x["unidades"]))
    for x in filas:
        x["unidades"] = round(x["unidades"], 2); x["importe"] = round(x["importe"], 2)
        x["por_almacen"] = {k: round(u, 2) for k, u in x["por_almacen"].items() if round(u, 2)}
    tot_alm = {}
    for x in filas:
        for k, u in x["por_almacen"].items():
            tot_alm[k] = tot_alm.get(k, 0.0) + u
    return {"desde": str(desde), "hasta": str(hasta), "ruta": config["microsip_ruta_db"], "articulos": filas,
            "almacenes": sorted(tot_alm, key=lambda k: -tot_alm[k]),
            "totales": {"articulos": len(filas), "unidades": round(sum(x["unidades"] for x in filas), 2),
                        "importe": round(sum(x["importe"] for x in filas), 2)}}


def excel(r, empresa_nombre="", base=""):
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter as L
    A = "Arial"
    wb = Workbook(); ws = wb.active; ws.title = "Por artículo"
    alms = r["almacenes"]
    ws.append([f"Ventas por artículo · base {base}"]); ws["A1"].font = Font(name=A, size=13, bold=True)
    ws.append([f"{empresa_nombre} · del {r['desde']} al {r['hasta']} · {r['ruta']} · solo lectura"]); ws["A2"].font = Font(name=A, size=9, color="595959")
    ws.append(["Punto de venta (tickets − devoluciones) + Ventas (facturas y remisiones, sin contar dos veces la factura de una remisión). "
               "Importe sin IVA. Las columnas de la derecha son las piezas por almacén."])
    ws["A3"].font = Font(name=A, size=9, italic=True)
    heads = ["Artículo", "Clave", "Unidad", "Piezas vendidas", "Importe (sin IVA)", "Documentos"] + alms
    ws.append(heads)
    for i, h in enumerate(heads, 1):
        x = ws.cell(row=4, column=i); x.font = Font(name=A, bold=True, color="FFFFFF", size=9); x.fill = PatternFill("solid", fgColor="D8192F")
        x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[L(i)].width = [48, 16, 10, 12, 16, 11][i - 1] if i <= 6 else 13
    for x in r["articulos"]:
        ws.append([x["nombre"], x["clave"], x["unidad"], x["unidades"], x["importe"], x["documentos"]] + [x["por_almacen"].get(a) for a in alms])
    n = ws.max_row
    ws.append(["TOTAL", f"{len(r['articulos'])} artículos", "", f"=SUM(D5:D{n})", f"=SUM(E5:E{n})", ""] +
              [f"=SUM({L(7 + k)}5:{L(7 + k)}{n})" for k in range(len(alms))])
    for row in ws.iter_rows(min_row=5, max_row=n + 1):
        for k, c in enumerate(row, 1):
            c.font = Font(name=A, size=9, bold=(k == 1 or c.row == n + 1))
            if k == 4 or k >= 7:
                c.number_format = '#,##0.##;-#,##0.##;""'
            elif k == 5:
                c.number_format = '$#,##0.00;-$#,##0.00;"-"'
    ws.freeze_panes = "B5"
    ws.auto_filter.ref = f"A4:{L(len(heads))}{n}"
    out = BytesIO(); wb.save(out)
    return out.getvalue()
