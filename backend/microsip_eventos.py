"""Eventos (expos/congresos): qué artículos se vendieron en los almacenes de eventos (AMIC, ARIC, MARKINC, EXPO…) en
varias bases de Microsip (años anteriores + la actual), cuáles se repiten de un evento a otro y qué conviene llevar al
próximo. Solo lectura. Pedido de David (1 dic 2026)."""
import math
import re
from datetime import date, timedelta

from microsip_surtido import EVENTOS, _cols, _conectar, _t, nombre_corto, TIPOS_PV_VENTA

ES_EVENTO = re.compile(EVENTOS.pattern + r"|\bEXPO\b", re.I)
HUECO_DIAS = 4          # más de esto sin vender = otra edición del evento
MIN_TICKETS_EDICION = 5  # menos tickets que esto = venta suelta, no un evento
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def _llave(clave, nombre):
    c = (clave or "").strip().upper()
    return c if c else "N:" + re.sub(r"\s+", " ", (nombre or "").strip().upper())


def leer_base(config, etiqueta, todos_almacenes=False):
    """Ventas por (almacén de evento, fecha, artículo) de una base. Regresa lista de dicts."""
    con = _conectar(config)
    try:
        cur = con.cursor()
        cur.execute("SELECT ALMACEN_ID, NOMBRE FROM ALMACENES")
        alms = {a: nombre_corto(n) for a, n in cur.fetchall()}
        ev = {a: n for a, n in alms.items() if todos_almacenes or ES_EVENTO.search(n or "")}
        if not ev:
            return [], alms
        ph = ",".join(str(int(a)) for a in ev)
        filas = {}

        def sumar(alm, f, art, u, imp, n):
            x = filas.setdefault((alm, f, art), [0.0, 0.0, 0])
            x[0] += float(u or 0); x[1] += float(imp or 0); x[2] += int(n or 0)

        cpv = _cols(cur, "DOCTOS_PV")
        if cpv:
            cancel = " AND p.FECHA_HORA_CANCELACION IS NULL" if "FECHA_HORA_CANCELACION" in cpv else ""
            if "ESTATUS" in cpv:
                cancel += " AND COALESCE(p.ESTATUS, '') <> 'C'"
            imp = "d.PRECIO_TOTAL_NETO" if "PRECIO_TOTAL_NETO" in _cols(cur, "DOCTOS_PV_DET") else "0"
            tipos = ",".join(f"'{x}'" for x in TIPOS_PV_VENTA)
            cancel_pv = cancel
            cur.execute(f"""SELECT p.ALMACEN_ID, p.FECHA, d.ARTICULO_ID,
                                   SUM(CASE WHEN p.TIPO_DOCTO = 'D' THEN -ABS(d.UNIDADES) ELSE d.UNIDADES END),
                                   SUM(CASE WHEN p.TIPO_DOCTO = 'D' THEN -ABS({imp}) ELSE {imp} END),
                                   COUNT(DISTINCT CASE WHEN p.TIPO_DOCTO <> 'D' THEN p.DOCTO_PV_ID END)
                            FROM DOCTOS_PV p JOIN DOCTOS_PV_DET d ON d.DOCTO_PV_ID = p.DOCTO_PV_ID
                            WHERE p.TIPO_DOCTO IN ({tipos}, 'D') AND p.ALMACEN_ID IN ({ph}){cancel}
                            GROUP BY 1, 2, 3""")
            for a, f, art, u, i, n in cur.fetchall():
                sumar(a, f, art, u, i, n)
        cve = _cols(cur, "DOCTOS_VE")
        if cve and "ALMACEN_ID" in cve:
            cancel = " AND p.FECHA_HORA_CANCELACION IS NULL" if "FECHA_HORA_CANCELACION" in cve else ""
            cancel += " AND COALESCE(p.ESTATUS, '') <> 'C'"
            excluir = ""
            if _cols(cur, "DOCTOS_VE_LIGAS") >= {"DOCTO_VE_FTE_ID", "DOCTO_VE_DEST_ID"}:
                # La factura de una remisión no se cuenta dos veces; y lo que sale de un PEDIDO se cuenta en "pedidos".
                excluir = (" AND NOT EXISTS (SELECT 1 FROM DOCTOS_VE_LIGAS l JOIN DOCTOS_VE r ON r.DOCTO_VE_ID = l.DOCTO_VE_FTE_ID"
                           " WHERE l.DOCTO_VE_DEST_ID = p.DOCTO_VE_ID AND (r.TIPO_DOCTO = 'P' OR (p.TIPO_DOCTO = 'F' AND r.TIPO_DOCTO = 'R')))")
            imp = "d.PRECIO_TOTAL_NETO" if "PRECIO_TOTAL_NETO" in _cols(cur, "DOCTOS_VE_DET") else "0"
            cur.execute(f"""SELECT p.ALMACEN_ID, p.FECHA, d.ARTICULO_ID, SUM(d.UNIDADES), SUM({imp}), COUNT(DISTINCT p.DOCTO_VE_ID)
                            FROM DOCTOS_VE p JOIN DOCTOS_VE_DET d ON d.DOCTO_VE_ID = p.DOCTO_VE_ID
                            WHERE p.TIPO_DOCTO IN ('F', 'R') AND p.ALMACEN_ID IN ({ph}){cancel}{excluir}
                            GROUP BY 1, 2, 3""")
            for a, f, art, u, i, n in cur.fetchall():
                sumar(a, f, art, u, i, n)
        # Pedidos (DOCTOS_VE tipo P, sin cancelar) capturados en el almacén del evento
        pedidos = {}
        if cve and "ALMACEN_ID" in cve:
            cdet = _cols(cur, "DOCTOS_VE_DET")
            surt = "d.UNIDADES_SURT_DEV" if "UNIDADES_SURT_DEV" in cdet else "0"
            imp = "d.PRECIO_TOTAL_NETO" if "PRECIO_TOTAL_NETO" in cdet else "0"
            cur.execute(f"""SELECT p.ALMACEN_ID, p.FECHA, d.ARTICULO_ID, SUM(d.UNIDADES), SUM(COALESCE({surt}, 0)), SUM({imp}),
                                   COUNT(DISTINCT p.DOCTO_VE_ID)
                            FROM DOCTOS_VE p JOIN DOCTOS_VE_DET d ON d.DOCTO_VE_ID = p.DOCTO_VE_ID
                            WHERE p.TIPO_DOCTO = 'P' AND COALESCE(p.ESTATUS, '') <> 'C' AND p.ALMACEN_ID IN ({ph})
                            GROUP BY 1, 2, 3""")
            for a, f, art, u, sd, i, n in cur.fetchall():
                x = pedidos.setdefault((a, f, art), [0.0, 0.0, 0.0, 0])
                x[0] += float(u or 0); x[1] += float(sd or 0); x[2] += float(i or 0); x[3] += int(n or 0)
        # tickets por día y almacén (para separar evento de venta suelta)
        tickets = {}
        if cpv:
            cur.execute(f"""SELECT p.ALMACEN_ID, p.FECHA, COUNT(*) FROM DOCTOS_PV p
                            WHERE p.TIPO_DOCTO IN ({tipos}) AND p.ALMACEN_ID IN ({ph}){cancel_pv}
                            GROUP BY 1, 2""")
            for a, f, n in cur.fetchall():
                tickets[(a, f)] = tickets.get((a, f), 0) + int(n or 0)
        ids = sorted({k[2] for k in filas} | {k[2] for k in pedidos})
        info = {}
        ca = _cols(cur, "ARTICULOS")
        c_uv = "UNIDAD_VENTA" if "UNIDAD_VENTA" in ca else "NULL"
        c_lin = "LINEA_ARTICULO_ID" if "LINEA_ARTICULO_ID" in ca else "NULL"
        lineas = {}
        if _cols(cur, "LINEAS_ARTICULOS"):
            cur.execute("SELECT LINEA_ARTICULO_ID, NOMBRE FROM LINEAS_ARTICULOS")
            lineas = {a: _t(n) or "" for a, n in cur.fetchall()}
        for i in range(0, len(ids), 1000):
            lote = ids[i:i + 1000]
            q = ",".join("?" * len(lote))
            cur.execute(f"SELECT ARTICULO_ID, NOMBRE, {c_uv}, {c_lin} FROM ARTICULOS WHERE ARTICULO_ID IN ({q})", tuple(lote))
            for a, n, u, lin in cur.fetchall():
                info[a] = {"nombre": _t(n) or f"Artículo {a}", "unidad": (_t(u) or "").strip().capitalize(), "clave": "",
                           "es_unidad": es_unidad_dental(_t(n), lineas.get(lin, ""))}
            cur.execute(f"SELECT ARTICULO_ID, CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID IN ({q})", tuple(lote))
            for a, c in cur.fetchall():
                if a in info and not info[a]["clave"] and c:
                    info[a]["clave"] = _t(c).strip()
    finally:
        con.close()
    out = []
    vacio = {"nombre": "", "unidad": "", "clave": "", "es_unidad": False}
    for (a, f, art), (u, i, n) in filas.items():
        inf = info.get(art) or dict(vacio, nombre=f"Artículo {art}")
        out.append({"base": etiqueta, "evento": ev[a], "fecha": f, "llave": _llave(inf["clave"], inf["nombre"]), "clave": inf["clave"],
                    "articulo": inf["nombre"], "unidad": inf["unidad"], "unidades": u, "importe": i, "es_unidad": inf["es_unidad"],
                    "tickets_dia": tickets.get((a, f), n)})
    ped = []
    for (a, f, art), (u, sd, i, n) in pedidos.items():
        inf = info.get(art) or dict(vacio, nombre=f"Artículo {art}")
        ped.append({"base": etiqueta, "evento": ev[a], "fecha": f, "llave": _llave(inf["clave"], inf["nombre"]), "clave": inf["clave"],
                    "articulo": inf["nombre"], "unidad": inf["unidad"], "es_unidad": inf["es_unidad"], "pedidas": u,
                    "surtidas": min(sd, u), "importe": i, "pedidos": n})
    return out, alms, ped


VENTANA_PEDIDOS = 3     # pedidos capturados hasta 3 días después del último día del evento cuentan para esa edición


def es_unidad_dental(nombre, linea=""):
    """Mismo criterio que el reporte de unidades dentales: nombre que empieza con UNIDAD DENTAL o línea con UNIDAD."""
    import unicodedata
    n = unicodedata.normalize("NFKD", f"{nombre or ''}").encode("ascii", "ignore").decode().upper().strip()
    l = unicodedata.normalize("NFKD", f"{linea or ''}").encode("ascii", "ignore").decode().upper()
    return n.startswith("UNIDAD DENTAL") or n.startswith("UNIDADES DENTALES") or "UNIDAD" in l


def _ediciones(filas):
    """Agrupa por evento los días con venta en ediciones (días seguidos, huecos ≤ HUECO_DIAS)."""
    dias = {}
    for x in filas:
        d = dias.setdefault(x["evento"], {})
        d[x["fecha"]] = max(d.get(x["fecha"], 0), x["tickets_dia"])
    eds = {}
    for evn, d in dias.items():
        grupos, actual = [], []
        for f in sorted(d):
            if actual and (f - actual[-1]).days > HUECO_DIAS:
                grupos.append(actual); actual = []
            actual.append(f)
        if actual:
            grupos.append(actual)
        lista = []
        for g in grupos:
            tk = sum(d[f] for f in g)
            nombre = f"{evn} {g[0].year} ({g[0].day} {MESES[g[0].month - 1]}" + \
                     (f"–{g[-1].day} {MESES[g[-1].month - 1]})" if g[-1] != g[0] else ")")
            lista.append({"evento": evn, "desde": g[0], "hasta": g[-1], "dias": len(g), "tickets": tk, "nombre": nombre,
                          "real": tk >= MIN_TICKETS_EDICION})
        eds[evn] = lista
    return eds


def analizar(filas, novedades=None, existencias=None, pedidos=None):
    eds = _ediciones(filas)
    reales = {evn: [e for e in l if e["real"]] for evn, l in eds.items()}
    pedidos = pedidos or []

    def edicion_ped(x):
        for e in reales.get(x["evento"], []):
            if e["desde"] - timedelta(days=1) <= x["fecha"] <= e["hasta"] + timedelta(days=VENTANA_PEDIDOS):
                return e
        return None

    def edicion_de(x):
        for e in reales.get(x["evento"], []):
            if e["desde"] <= x["fecha"] <= e["hasta"]:
                return e
        return None

    # artículo × edición
    art = {}
    for x in filas:
        e = edicion_de(x)
        if not e:
            continue
        a = _art(art, x)
        a["por_ed"][e["nombre"]] = a["por_ed"].get(e["nombre"], 0.0) + x["unidades"]
        a["importe"] += x["importe"]; a["piezas"] += x["unidades"]
    # Pedidos tomados en el evento: se suman a la venta para la sugerencia (venta al momento + pedidos = lo que se movió)
    detalle_ped = {}   # (edición, llave) → [pedidas, surtidas, importe, pedidos]
    for x in pedidos:
        e = edicion_ped(x)
        if not e:
            continue
        a = _art(art, x)
        a["ped_ed"][e["nombre"]] = a["ped_ed"].get(e["nombre"], 0.0) + x["pedidas"]
        a["importe_ped"] += x["importe"]
        d = detalle_ped.setdefault((e["nombre"], x["llave"]), [0.0, 0.0, 0.0, 0])
        d[0] += x["pedidas"]; d[1] += x["surtidas"]; d[2] += x["importe"]; d[3] += x["pedidos"]
    todas = sorted((e for l in reales.values() for e in l), key=lambda e: e["desde"])
    # Hoja "Ventas + pedidos": por edición y artículo
    vent_ped = []
    for e in todas:
        for a in art.values():
            v, pe = a["por_ed"].get(e["nombre"], 0.0), detalle_ped.get((e["nombre"], a["llave"]))
            if not v and not pe:
                continue
            pd = pe or [0.0, 0.0, 0.0, 0]
            vent_ped.append({"evento": e["evento"], "edicion": e["nombre"], "desde": e["desde"], "articulo": a["articulo"], "clave": a["clave"],
                       "unidad": a["unidad"], "es_unidad": a["es_unidad"], "vendido": round(v, 2), "pedidas": round(pd[0], 2),
                       "surtidas": round(pd[1], 2), "pendientes": round(max(0.0, pd[0] - pd[1]), 2), "total": round(v + pd[0], 2),
                       "importe_ped": round(pd[2], 2), "n_pedidos": pd[3],
                       "importe_venta": round(v * (a["importe"] / a["piezas"]), 2) if a["piezas"] else None})
    orden = {e["nombre"]: i for i, e in enumerate(todas)}
    eventos = sorted(reales, key=lambda k: -len(reales[k]))
    por_evento = {}
    for evn in eventos:
        ed = sorted(reales[evn], key=lambda e: e["desde"])
        if not ed:
            continue
        filas_ev = []
        for a in art.values():
            vv = [a["por_ed"].get(e["nombre"], 0.0) for e in ed]
            vp = [a["ped_ed"].get(e["nombre"], 0.0) for e in ed]
            v = [x + y for x, y in zip(vv, vp)]
            con = [i for i, u in enumerate(v) if u > 0]
            if not con:
                continue
            filas_ev.append(_sugerir(a, ed, v, con, sum(vv), sum(vp)))
        filas_ev.sort(key=lambda x: (x["_o"], -x["ediciones_con_venta"], -x["piezas"]))
        por_evento[evn] = {"ediciones": ed, "articulos": filas_ev}
    # General: todas las ediciones de todos los eventos, en orden de fecha (para "nuestro evento" en general)
    gen = []
    for a in art.values():
        vv = [a["por_ed"].get(e["nombre"], 0.0) for e in todas]
        vp = [a["ped_ed"].get(e["nombre"], 0.0) for e in todas]
        v = [x + y for x, y in zip(vv, vp)]
        con = [i for i, u in enumerate(v) if u > 0]
        if con:
            x = _sugerir(a, todas, v, con, sum(vv), sum(vp))
            x["eventos"] = sorted({n.split(" ")[0] for n, u in list(a["por_ed"].items()) + list(a["ped_ed"].items()) if u > 0})
            gen.append(x)
    gen.sort(key=lambda x: (x["_o"], -x["ediciones_con_venta"], -x["piezas"]))
    if existencias:
        for lista in [gen] + [p["articulos"] for p in por_evento.values()]:
            for x in lista:
                x["existencia_cedis"] = existencias.get(x["llave"])
    claves_evento = set(art)
    nov = [n for n in (novedades or []) if n["llave"] not in claves_evento][:60]
    return {"ediciones": eds, "por_evento": por_evento, "general": gen, "todas": todas, "novedades": nov, "ventas_pedidos": vent_ped}


def _art(art, x):
    a = art.setdefault(x["llave"], {"llave": x["llave"], "clave": x["clave"], "articulo": x["articulo"], "unidad": x["unidad"],
                                    "es_unidad": x.get("es_unidad", False), "por_ed": {}, "ped_ed": {}, "importe": 0.0,
                                    "importe_ped": 0.0, "piezas": 0.0, "_f": x["fecha"]})
    if x["fecha"] > a["_f"]:   # el nombre más reciente
        a["articulo"], a["unidad"], a["_f"] = x["articulo"], x["unidad"] or a["unidad"], x["fecha"]
    a["es_unidad"] = a["es_unidad"] or x.get("es_unidad", False)
    return a


def _sugerir(a, ed, v, con, vendido=0.0, en_pedidos=0.0):
    n = len(ed)
    ult = n - 1
    pesos = [3, 2, 1]
    recientes = [i for i in reversed(con)][:3]
    prom = sum(v[i] * pesos[k] for k, i in enumerate(recientes)) / sum(pesos[:len(recientes)])
    freq = len(con) / n
    en_ultima = (ult in con) or (n >= 2 and (n - 2) in con)
    if len(con) >= 2 and freq >= 0.6 and en_ultima:
        cat, o = "✅ Llevar seguro", 0
    elif len(con) >= 2:
        cat, o = "👍 Probable", 1
    elif con[-1] >= n - 2:
        cat, o = "🧪 Probar (se vendió una vez, reciente)", 2
    else:
        cat, o = "⏸ No se ha vuelto a vender", 3
    factor = {0: 1.15, 1: 1.0, 2: 0.8, 3: 0}[o]
    sug = math.ceil(max(prom, 0) * factor) if factor else 0
    ped_total = sum(a["ped_ed"].values())
    precio = (a["importe"] + a["importe_ped"]) / (a["piezas"] + ped_total) if (a["piezas"] + ped_total) else None
    return {"llave": a["llave"], "clave": a["clave"], "articulo": a["articulo"], "unidad": a["unidad"], "por_ed": v,
            "ediciones_con_venta": len(con), "ediciones": n, "piezas": round(sum(v), 2), "vendido": round(vendido, 2),
            "en_pedidos": round(en_pedidos, 2), "es_unidad": a["es_unidad"], "promedio": round(sum(v) / len(con), 1),
            "precio": round(precio, 2) if precio else None, "importe": round((precio or 0) * sum(v), 2), "categoria": cat, "_o": o,
            "sugerido": sug, "por_que": (f"Se movió (venta al momento + pedidos) en {len(con)} de {n} ediciones; en las más recientes se movieron "
                                         f"{', '.join(f'{v[i]:,.0f}' for i in recientes)} (promedio ponderado {prom:,.1f})."
                                         + (f" Sugerido = promedio × {factor:g}." if factor else ""))}


def excel(r, empresa_nombre="", bases=()):
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter as L
    A = "Arial"
    ROJO = PatternFill("solid", fgColor="D8192F"); AMAR = PatternFill("solid", fgColor="FFF2CC")
    CAT = {0: "C6EFCE", 1: "DDEBF7", 2: "FFE699", 3: "EDEDED"}
    F_T = Font(name=A, size=13, bold=True); F_S = Font(name=A, size=9, color="595959"); F_N = Font(name=A, size=9)
    F_B = Font(name=A, size=9, bold=True); F_C = Font(name=A, size=9, bold=True, color="FFFFFF")
    AC = Alignment(horizontal="center", vertical="center", wrap_text=True); AW = Alignment(wrap_text=True, vertical="top")
    wb = Workbook()

    def encab(ws, fila, heads, anchos):
        for i, h in enumerate(heads, 1):
            c = ws.cell(row=fila, column=i, value=h); c.font = F_C; c.fill = ROJO; c.alignment = AC
            ws.column_dimensions[L(i)].width = anchos[i - 1] if i <= len(anchos) else 11

    # Resumen
    ws = wb.active; ws.title = "Resumen"
    ws.append(["Eventos: qué se vendió, qué se repite y qué llevar al próximo"]); ws["A1"].font = F_T
    ws.append([f"{empresa_nombre} · bases: {', '.join(bases)} · almacenes de eventos (AMIC, ARIC, MARKINC, EXPO…) · solo lectura"]); ws["A2"].font = F_S
    ws.append([f"Una edición = días seguidos con venta en el almacén del evento (huecos de hasta {HUECO_DIAS} días). "
               f"Menos de {MIN_TICKETS_EDICION} tickets = venta suelta, no cuenta como evento."]); ws["A3"].font = F_S
    ws.append([])
    encab(ws, 5, ["Evento (almacén)", "Edición", "Desde", "Hasta", "Días", "Tickets", "Vendido al momento (pzas)", "En pedidos (pzas)",
                  "Total movido (pzas)", "Unidades dentales (venta + pedidos)", "Importe venta (sin IVA)", "Importe pedidos (sin IVA)",
                  "Artículos distintos", "¿Cuenta?"], [18, 34, 11, 11, 7, 9, 12, 11, 11, 12, 15, 15, 11, 12])
    por_ed = {}
    for x in r["ventas_pedidos"]:
        t = por_ed.setdefault(x["edicion"], [0.0, 0.0, 0.0, 0.0, 0.0, 0])
        t[0] += x["vendido"]; t[1] += x["pedidas"]; t[2] += x["total"] if x["es_unidad"] else 0
        t[3] += x["importe_venta"] or 0; t[4] += x["importe_ped"]; t[5] += 1
    for evn, l in r["ediciones"].items():
        for e in sorted(l, key=lambda e: e["desde"]):
            t = por_ed.get(e["nombre"]) if e["real"] else None
            ws.append([evn, e["nombre"], e["desde"], e["hasta"], e["dias"], e["tickets"]] +
                      ([round(t[0], 2), round(t[1], 2), round(t[0] + t[1], 2), round(t[2], 2), round(t[3], 2), round(t[4], 2), t[5]] if t else [None] * 7) +
                      ["Sí" if e["real"] else "Venta suelta"])
            for c in ws[ws.max_row]:
                c.font = F_N
            ws.cell(row=ws.max_row, column=3).number_format = ws.cell(row=ws.max_row, column=4).number_format = "dd/mm/yyyy"
            ws.cell(row=ws.max_row, column=11).number_format = ws.cell(row=ws.max_row, column=12).number_format = '$#,##0'
    ws.append([])
    ws.append(["Cómo se sugiere"]); ws.cell(row=ws.max_row, column=1).font = F_B
    for t in [f"Lo que se movió en un evento = vendido al momento (tickets, facturas y remisiones del almacén del evento en esos días) + lo que se tomó en PEDIDOS "
              f"(Microsip, pedidos sin cancelar capturados en el almacén del evento, hasta {VENTANA_PEDIDOS} días después). Lo que sale de un pedido "
              "(su remisión o factura) se cuenta en el pedido, no otra vez como venta. Hoja 'Ventas + pedidos': de cada pedido, cuánto ya se surtió y cuánto sigue pendiente.",
              "La sugerencia se calcula con lo que se movió (venta + pedidos).",
              "✅ Llevar seguro: se vendió en 2 o más ediciones, en al menos 60% de ellas y en alguna de las 2 últimas. Sugerido = promedio ponderado de sus 3 ediciones más recientes con venta (3-2-1) × 1.15.",
              "👍 Probable: se vendió en 2 o más ediciones. Sugerido = promedio ponderado.",
              "🧪 Probar: se vendió una sola vez, en una de las 2 últimas ediciones. Sugerido = 80% de lo que se vendió.",
              "⏸ No se ha vuelto a vender: solo salió en ediciones viejas. No se sugiere.",
              "Hoja 'Novedades para probar': lo que más se vende hoy en las sucursales (últimos 12 meses) y nunca se ha llevado a un evento.",
              "Los artículos se juntan entre bases por su CLAVE (si no tiene clave, por nombre). Importe sin IVA (precio total neto)."]:
        ws.append(["• " + t]); ws.cell(row=ws.max_row, column=1).font = F_N

    def hoja_art(nombre, titulo, eds, filas, con_eventos=False):
        ws = wb.create_sheet(nombre[:31])
        ws.append([titulo]); ws["A1"].font = F_T
        ws.append([f"{len(eds)} ediciones · {len(filas)} artículos · verde = llevar seguro · azul = probable · amarillo = probar"]); ws["A2"].font = F_S
        ws.append([])
        heads = ["Sugerencia", "Llevar (sugerido)", "Artículo", "Clave", "Unidad"] + (["Eventos"] if con_eventos else []) + \
                ["Ediciones con venta", "Total movido (pzas)", "Promedio por edición", "Precio promedio", "Importe (venta + pedidos)", "Existencia CEDIS hoy",
                 "Vendido al momento", "En pedidos", "¿Unidad dental?"] + \
                [e["nombre"] + " (venta + pedidos)" for e in eds] + ["Por qué"]
        base_w = [24, 10, 44, 14, 9] + ([16] if con_eventos else []) + [10, 10, 10, 11, 13, 11, 10, 10, 9]
        encab(ws, 4, heads, base_w + [12] * len(eds) + [60])
        ws.freeze_panes = "D5"
        for x in filas:
            fila = [x["categoria"], x["sugerido"] or None, x["articulo"], x["clave"], x["unidad"]] + \
                   ([", ".join(x.get("eventos") or [])] if con_eventos else []) + \
                   [f"{x['ediciones_con_venta']} de {x['ediciones']}", x["piezas"], x["promedio"], x["precio"], x["importe"],
                    x.get("existencia_cedis"), x["vendido"] or None, x["en_pedidos"] or None, "Sí" if x["es_unidad"] else None] + \
                   [u or None for u in x["por_ed"]] + [x["por_que"]]
            ws.append(fila)
            n = ws.max_row
            for k, c in enumerate(ws[n], 1):
                c.font = F_B if k in (2, 3) else F_N
            ws.cell(row=n, column=1).fill = PatternFill("solid", fgColor=CAT[x["_o"]])
            ws.cell(row=n, column=2).fill = AMAR
            off = 6 if con_eventos else 5
            ws.cell(row=n, column=off + 4).number_format = ws.cell(row=n, column=off + 5).number_format = '$#,##0.00'
            ws.cell(row=n, column=len(heads)).alignment = AW
        ws.auto_filter.ref = f"A4:{L(len(heads))}{max(ws.max_row, 5)}"

    hoja_art("Sugerencia (todos)", "Sugerencia para el próximo evento · todas las ediciones de todos los eventos",
             r["todas"], [x for x in r["general"] if x["_o"] < 3], con_eventos=True)
    for evn, pe in r["por_evento"].items():
        hoja_art(f"Evento {evn}", f"Evento {evn}: artículos por edición y sugerencia", pe["ediciones"], pe["articulos"])
    # Ventas + pedidos por edición
    ws = wb.create_sheet("Ventas + pedidos")
    ws.append(["Por edición: lo que se vendió al momento + lo que se tomó en pedidos = lo que se movió en el evento"]); ws["A1"].font = F_T
    ws.append([f"Ejemplo: se vendieron 10 en el evento y se tomaron 5 en pedidos → se movieron 15. De los pedidos: cuánto ya se surtió y cuánto sigue pendiente hoy. "
               f"Pedidos = Microsip, tipo pedido, sin cancelar, capturados en el almacén del evento (hasta {VENTANA_PEDIDOS} días después)."]); ws["A2"].font = F_S
    vp = r["ventas_pedidos"]
    # Unidades dentales por edición (arriba)
    ws.append([])
    ws.append(["🦷 Unidades dentales por edición"]); ws.cell(row=ws.max_row, column=1).font = F_B
    fila_u = ws.max_row + 1
    encab(ws, fila_u, ["Evento", "Edición", "Vendidas al momento", "En pedidos", "Surtidas", "Pendientes hoy", "Total"], [14, 34, 12, 11, 11, 11, 11])
    ud = {}
    for x in vp:
        if x["es_unidad"]:
            t = ud.setdefault((x["evento"], x["edicion"], x["desde"]), [0.0] * 5)
            t[0] += x["vendido"]; t[1] += x["pedidas"]; t[2] += x["surtidas"]; t[3] += x["pendientes"]; t[4] += x["total"]
    for (evn, ed, _), t in sorted(ud.items(), key=lambda k: k[0][2]):
        ws.append([evn, ed] + [round(v, 2) for v in t])
        for c in ws[ws.max_row]:
            c.font = F_N
    if not ud:
        ws.append(["(no hubo unidades dentales en estos eventos)"])
    ws.append([])
    fila_h = ws.max_row + 1
    heads = ["Evento", "Edición", "Artículo", "Clave", "Unidad", "¿Unidad dental?", "Vendido al momento", "En pedidos", "De los pedidos: surtidas",
             "De los pedidos: pendientes hoy", "Total movido", "Importe venta (sin IVA)", "Importe pedidos (sin IVA)", "Pedidos"]
    encab(ws, fila_h, heads, [14, 34, 44, 14, 9, 9, 12, 11, 12, 13, 11, 15, 15, 9])
    for x in sorted(vp, key=lambda x: (x["desde"], -x["total"])):
        ws.append([x["evento"], x["edicion"], x["articulo"], x["clave"], x["unidad"], "Sí" if x["es_unidad"] else None, x["vendido"] or None,
                   x["pedidas"] or None, x["surtidas"] or None, x["pendientes"] or None, x["total"], x["importe_venta"], x["importe_ped"] or None,
                   x["n_pedidos"] or None])
        n = ws.max_row
        for k, c in enumerate(ws[n], 1):
            c.font = F_B if k in (3, 11) else F_N
        ws.cell(row=n, column=11).fill = AMAR
        ws.cell(row=n, column=12).number_format = ws.cell(row=n, column=13).number_format = '$#,##0.00'
    ws.auto_filter.ref = f"A{fila_h}:{L(len(heads))}{max(ws.max_row, fila_h + 1)}"
    ws.freeze_panes = ws.cell(row=fila_h + 1, column=4)
    # Artículos que se repiten entre eventos distintos
    ws = wb.create_sheet("Entre eventos")
    evs = list(r["por_evento"])
    ws.append(["Artículos que se vendieron en 2 o más eventos distintos (piezas totales por evento)"]); ws["A1"].font = F_T
    ws.append([])
    encab(ws, 3, ["Artículo", "Clave", "Unidad", "Eventos", "Piezas total"] + evs, [44, 14, 9, 9, 11] + [12] * len(evs))
    tot = {}
    for evn, pe in r["por_evento"].items():
        for x in pe["articulos"]:
            t = tot.setdefault(x["llave"], {"x": x, "ev": {}})
            t["ev"][evn] = x["piezas"]
    rep = sorted((t for t in tot.values() if len(t["ev"]) >= 2), key=lambda t: (-len(t["ev"]), -sum(t["ev"].values())))
    for t in rep:
        ws.append([t["x"]["articulo"], t["x"]["clave"], t["x"]["unidad"], len(t["ev"]), round(sum(t["ev"].values()), 2)] +
                  [t["ev"].get(e) for e in evs])
        for c in ws[ws.max_row]:
            c.font = F_N
    ws.freeze_panes = "B4"
    # Novedades
    ws = wb.create_sheet("Novedades para probar")
    ws.append(["Lo que más se vende hoy en las sucursales y nunca se ha llevado a un evento"]); ws["A1"].font = F_T
    ws.append(["Últimos 12 meses en la base actual, sin almacenes de eventos. 'Llevar para probar' es una estimación: ~¼ de lo que vende toda la red en una semana (mínimo 3)."])
    ws["A2"].font = F_S
    encab(ws, 3, ["Artículo", "Clave", "Unidad", "Piezas 12 meses (sucursales)", "Importe 12 meses", "Piezas por semana", "Llevar para probar", "Existencia CEDIS hoy"],
          [46, 14, 9, 14, 15, 11, 11, 12])
    for x in r["novedades"]:
        sem = x["unidades"] / 52
        ws.append([x["nombre"], x["clave"], x["unidad"], x["unidades"], x["importe"], round(sem, 1), max(3, math.ceil(sem / 4)),
                   x.get("existencia_cedis")])
        for c in ws[ws.max_row]:
            c.font = F_N
        ws.cell(row=ws.max_row, column=5).number_format = '$#,##0'
        ws.cell(row=ws.max_row, column=7).fill = AMAR
    ws.freeze_panes = "B4"
    out = BytesIO(); wb.save(out)
    return out.getvalue()


def existencias_cedis(config):
    """{llave: existencia} del almacén general (CEDIS) en la base actual."""
    con = _conectar(config)
    try:
        cur = con.cursor()
        cur.execute("SELECT ALMACEN_ID, NOMBRE FROM ALMACENES")
        cedis = [a for a, n in cur.fetchall() if re.search(r"GENERAL", _t(n) or "", re.I)]
        if not cedis:
            return {}
        cur.execute(f"""SELECT s.ARTICULO_ID, SUM(s.ENTRADAS_UNIDADES - s.SALIDAS_UNIDADES) FROM SALDOS_IN s
                        WHERE s.ALMACEN_ID = {int(cedis[0])} GROUP BY 1""")
        ex = {a: float(e or 0) for a, e in cur.fetchall() if e}
        out = {}
        cur.execute("SELECT a.ARTICULO_ID, a.NOMBRE, c.CLAVE_ARTICULO FROM ARTICULOS a LEFT JOIN CLAVES_ARTICULOS c ON c.ARTICULO_ID = a.ARTICULO_ID")
        vistos = set()
        for a, n, c in cur.fetchall():
            if a in vistos or a not in ex:
                continue
            vistos.add(a)
            out[_llave(_t(c), _t(n))] = round(max(0.0, ex[a]), 2)
        return out
    finally:
        con.close()
