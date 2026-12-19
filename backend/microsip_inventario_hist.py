"""Costo del inventario por periodo (Microsip, solo lectura).

De dónde sale:
  - SALDOS_IN guarda, por artículo, almacén, año y mes, las entradas y salidas en unidades y a COSTO.
    El valor del inventario al cierre de un mes = suma acumulada de (ENTRADAS_COSTO - SALIDAS_COSTO)
    desde el inicio hasta ese mes. Es lo mismo con lo que Microsip arma sus saldos.
  - La tarjeta "Valor del inventario" de hoy sale de CAPAS_COSTOS; se regresa también para comparar.

Qué NO se toma en cuenta (no es mercancía):
  - Artículos marcados en Microsip como NO almacenables (servicios).
  - El artículo ANTICIPO (cobro adelantado).
  - Artículos cuyo nombre indica un servicio: paquetería, envío, flete, guía, reparación, mano de obra, servicio...
  Se regresan en "excluidos" con su valor, para revisarlos.
"""
import re
from collections import defaultdict
from datetime import date

# El nombre EMPIEZA con alguna de estas (así "Kit de servicio pieza de mano" o "Caja de envío" sí cuentan como mercancía).
PALABRAS_EXCLUIR = ["ANTICIPO", "SERVICIO", "PAQUETERIA", "ENVIO", "COSTO DE ENVIO", "GASTOS DE ENVIO", "FLETE", "GUIA",
                    "REPARACION", "MANO DE OBRA", "MENSAJERIA", "MANIOBRA", "COMISION", "INSTALACION DE", "MANTENIMIENTO"]
# Paqueterías: en cualquier parte del nombre.
PAQUETERIAS = ["ESTAFETA", "FEDEX", "DHL", "PAQUETEXPRESS", "CASTORES", "TRES GUERRAS", "REDPACK", "UPS ", "99 MINUTOS"]
LOTE = 900


def _f(v):
    return float(v or 0)


def _lotes(ids):
    ids = list(ids)
    for i in range(0, len(ids), LOTE):
        yield ids[i:i + LOTE]


def _sin_acentos(t):
    import unicodedata
    t = unicodedata.normalize("NFKD", (t or "").strip().upper())
    return re.sub(r"\s+", " ", "".join(c for c in t if not unicodedata.combining(c)))


def motivo_exclusion(nombre, es_almacenable):
    n = _sin_acentos(nombre)
    if n.startswith("ANTICIPO"):
        return "Anticipo"
    if (es_almacenable or "S").strip().upper() == "N":
        return "No almacenable (servicio)"
    for p in PALABRAS_EXCLUIR:
        if n.startswith(p):
            return f"Servicio ({p.title()})"
    for p in PAQUETERIAS:
        if p in n + " ":
            return f"Paquetería ({p.strip().title()})"
    return None


def _per(a, m):
    return int(a) * 100 + int(m)


def _meses(desde, hasta):
    """Lista de (año, mes) de desde a hasta, ambos 'AAAA-MM'."""
    a, m = map(int, desde.split("-")); a2, m2 = map(int, hasta.split("-"))
    out = []
    while (a, m) <= (a2, m2):
        out.append((a, m)); m += 1
        if m > 12:
            a, m = a + 1, 1
    return out


MESES_ES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def etiqueta_periodo(clave, agrupar):
    if agrupar == "anio":
        return str(clave)
    if agrupar == "trimestre":
        a, t = clave
        return f"T{t} {a}"
    a, m = clave
    return f"{MESES_ES[m - 1]} {a}"


def clave_periodo(a, m, agrupar):
    if agrupar == "anio":
        return a
    if agrupar == "trimestre":
        return (a, (m - 1) // 3 + 1)
    return (a, m)


def acumular(filas, desde, hasta, agrupar="mes"):
    """filas: [(almacen_id, año, mes, ent_costo, sal_costo, ent_u, sal_u)] (ya sin excluidos).
    Regresa por almacén y total: valor al cierre de cada periodo, entradas y salidas a costo del periodo."""
    meses = _meses(desde, hasta)
    ini = _per(*meses[0])
    por_alm = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0, 0.0, 0.0]))
    saldo_ini = defaultdict(lambda: [0.0, 0.0])
    for alm, a, m, ec, sc, eu, su in filas:
        p = _per(a, m)
        if p < ini:
            s = saldo_ini[alm]; s[0] += _f(ec) - _f(sc); s[1] += _f(eu) - _f(su)
        elif p <= _per(*meses[-1]):
            x = por_alm[alm][(int(a), int(m))]
            x[0] += _f(ec); x[1] += _f(sc); x[2] += _f(eu); x[3] += _f(su)
    claves = []
    for a, m in meses:
        k = clave_periodo(a, m, agrupar)
        if not claves or claves[-1] != k:
            claves.append(k)
    almacenes = set(por_alm) | set(saldo_ini)
    series = {}
    for alm in almacenes:
        valor, unidades = saldo_ini[alm]
        inicial = valor
        res = {k: {"valor": 0.0, "unidades": 0.0, "entradas": 0.0, "salidas": 0.0} for k in claves}
        for a, m in meses:
            k = clave_periodo(a, m, agrupar)
            ec, sc, eu, su = por_alm[alm].get((a, m), (0, 0, 0, 0))
            valor += ec - sc; unidades += eu - su
            r = res[k]; r["entradas"] += ec; r["salidas"] += sc; r["valor"] = valor; r["unidades"] = unidades
        series[alm] = {"inicial": inicial, "periodos": [res[k] for k in claves]}
    total = {"inicial": sum(s["inicial"] for s in series.values()),
             "periodos": [{c: sum(s["periodos"][i][c] for s in series.values()) for c in ("valor", "unidades", "entradas", "salidas")}
                          for i in range(len(claves))]}
    return claves, series, total


def _sql_meses(cur, ids=None, almacenes=None):
    """Suma por almacén/año/mes. ids: limitar a esos artículos (en lotes)."""
    base = """SELECT ALMACEN_ID, ANO, MES, SUM(CAST(ENTRADAS_COSTO AS DOUBLE PRECISION)), SUM(CAST(SALIDAS_COSTO AS DOUBLE PRECISION)),
                     SUM(CAST(ENTRADAS_UNIDADES AS DOUBLE PRECISION)), SUM(CAST(SALIDAS_UNIDADES AS DOUBLE PRECISION))
              FROM SALDOS_IN WHERE 1=1"""
    filtro_alm = ""
    if almacenes:
        filtro_alm = f" AND ALMACEN_ID IN ({','.join(str(int(a)) for a in almacenes)})"
    out = []
    if ids is None:
        cur.execute(base + filtro_alm + " GROUP BY ALMACEN_ID, ANO, MES")
        return list(cur.fetchall())
    for lote in _lotes(ids):
        cur.execute(base + filtro_alm + f" AND ARTICULO_ID IN ({','.join(str(int(x)) for x in lote)}) GROUP BY ALMACEN_ID, ANO, MES")
        out.extend(cur.fetchall())
    return out


def _restar(total, menos):
    d = {}
    for alm, a, m, *v in total:
        d[(alm, a, m)] = [_f(x) for x in v]
    for alm, a, m, *v in menos:
        x = d.setdefault((alm, a, m), [0.0, 0.0, 0.0, 0.0])
        for i in range(4):
            x[i] -= _f(v[i])
    return [(k[0], k[1], k[2], *v) for k, v in d.items()]


def _por_articulo(cur, corte_ini, corte_fin, almacenes=None):
    """Valor y unidades acumulados por artículo a dos cortes (AAAAMM inclusive)."""
    filtro_alm = f" WHERE ALMACEN_ID IN ({','.join(str(int(a)) for a in almacenes)})" if almacenes else ""
    cur.execute(f"""SELECT ARTICULO_ID,
        SUM(CASE WHEN ANO * 100 + MES <= {int(corte_ini)} THEN CAST(ENTRADAS_COSTO AS DOUBLE PRECISION) - CAST(SALIDAS_COSTO AS DOUBLE PRECISION) ELSE 0 END),
        SUM(CASE WHEN ANO * 100 + MES <= {int(corte_fin)} THEN CAST(ENTRADAS_COSTO AS DOUBLE PRECISION) - CAST(SALIDAS_COSTO AS DOUBLE PRECISION) ELSE 0 END),
        SUM(CASE WHEN ANO * 100 + MES <= {int(corte_ini)} THEN CAST(ENTRADAS_UNIDADES AS DOUBLE PRECISION) - CAST(SALIDAS_UNIDADES AS DOUBLE PRECISION) ELSE 0 END),
        SUM(CASE WHEN ANO * 100 + MES <= {int(corte_fin)} THEN CAST(ENTRADAS_UNIDADES AS DOUBLE PRECISION) - CAST(SALIDAS_UNIDADES AS DOUBLE PRECISION) ELSE 0 END)
        FROM SALDOS_IN{filtro_alm} GROUP BY ARTICULO_ID""")
    return {r[0]: (_f(r[1]), _f(r[2]), _f(r[3]), _f(r[4])) for r in cur.fetchall()}


def _mes_anterior(a, m):
    return (a - 1, 12) if m == 1 else (a, m - 1)


def historial(cur, desde, hasta, agrupar="mes", almacenes=None, permitidos=None, valor_capas_hoy=None):
    """cur: cursor de Microsip. desde/hasta 'AAAA-MM'. almacenes: lista de ALMACEN_ID (None = todos).
    permitidos: set de ARTICULO_ID (filtro de clasificador) o None."""
    if agrupar not in ("mes", "trimestre", "anio"):
        agrupar = "mes"
    hoy = date.today()
    if hasta > f"{hoy.year:04d}-{hoy.month:02d}":
        hasta = f"{hoy.year:04d}-{hoy.month:02d}"
    if desde > hasta:
        desde = hasta

    # Artículos y exclusiones
    cur.execute("SELECT ARTICULO_ID, NOMBRE, ES_ALMACENABLE, LINEA_ARTICULO_ID FROM ARTICULOS")
    info, excluidos = {}, {}
    for aid, nombre, alm, linea in cur.fetchall():
        info[aid] = {"nombre": (nombre or "").strip(), "linea_id": linea}
        mot = motivo_exclusion(nombre, alm)
        if mot:
            excluidos[aid] = mot

    # Sumas por almacén/mes sin los excluidos
    if permitidos is not None:
        ids = [a for a in permitidos if a not in excluidos]
        filas = _sql_meses(cur, ids, almacenes)
    else:
        total = _sql_meses(cur, None, almacenes)
        filas = _restar(total, _sql_meses(cur, list(excluidos), almacenes)) if excluidos else total
    claves, series, tot = acumular(filas, desde, hasta, agrupar)

    # Nombres de almacenes
    cur.execute("SELECT ALMACEN_ID, NOMBRE FROM ALMACENES")
    nombres_alm = {a: (n or "Sin nombre").strip() for a, n in cur.fetchall()}

    # Por artículo: cómo cambió entre el inicio y el final del rango
    a0, m0 = map(int, desde.split("-")); a1, m1 = map(int, hasta.split("-"))
    corte_ini = _per(*_mes_anterior(a0, m0)); corte_fin = _per(a1, m1)
    arts = _por_articulo(cur, corte_ini, corte_fin, almacenes)
    claves_art = {}
    try:
        ids_cambio = [a for a, v in arts.items() if abs(v[1] - v[0]) > 0.5 and a not in excluidos]
        for lote in _lotes(ids_cambio):
            cur.execute(f"SELECT ARTICULO_ID, CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID IN ({','.join(str(int(x)) for x in lote)})")
            for aid, cl in cur.fetchall():
                if aid not in claves_art and cl:
                    claves_art[aid] = cl.strip()
    except Exception:
        pass
    cambios = []
    for aid, (v0, v1, u0, u1) in arts.items():
        if aid in excluidos or (permitidos is not None and aid not in permitidos):
            continue
        if abs(v1 - v0) <= 0.5:
            continue
        cambios.append({"articulo_id": aid, "nombre": info.get(aid, {}).get("nombre", "(sin nombre)"), "clave": claves_art.get(aid),
                        "valor_inicio": round(v0, 2), "valor_fin": round(v1, 2), "cambio": round(v1 - v0, 2),
                        "unidades_inicio": round(u0, 2), "unidades_fin": round(u1, 2)})
    subieron = sorted([c for c in cambios if c["cambio"] > 0], key=lambda c: -c["cambio"])[:20]
    bajaron = sorted([c for c in cambios if c["cambio"] < 0], key=lambda c: c["cambio"])[:20]

    # Excluidos con valor (al final del rango), para revisarlos
    lista_exc = []
    for aid, mot in excluidos.items():
        v = arts.get(aid)
        if not v or (abs(v[1]) < 0.5 and abs(v[3]) < 0.01):
            continue
        lista_exc.append({"articulo_id": aid, "nombre": info.get(aid, {}).get("nombre", ""), "motivo": mot,
                          "valor_fin": round(v[1], 2), "unidades_fin": round(v[3], 2)})
    lista_exc.sort(key=lambda x: -abs(x["valor_fin"]))

    def redondear(p):
        return {k: round(v, 2) for k, v in p.items()}

    salida_alm = []
    for alm, s in series.items():
        if all(abs(p["valor"]) < 0.5 and abs(p["entradas"]) < 0.5 and abs(p["salidas"]) < 0.5 for p in s["periodos"]) and abs(s["inicial"]) < 0.5:
            continue
        salida_alm.append({"almacen_id": alm, "almacen": nombres_alm.get(alm, f"Almacén {alm}"), "inicial": round(s["inicial"], 2),
                           "periodos": [redondear(p) for p in s["periodos"]]})
    salida_alm.sort(key=lambda x: -(x["periodos"][-1]["valor"] if x["periodos"] else 0))
    total_p = [redondear(p) for p in tot["periodos"]]
    fin = total_p[-1]["valor"] if total_p else 0
    ini = round(tot["inicial"], 2)
    valores = [p["valor"] for p in total_p]
    resumen = {
        "valor_inicio": ini, "valor_fin": fin, "cambio": round(fin - ini, 2),
        "cambio_pct": round((fin - ini) / ini * 100, 1) if abs(ini) > 0.5 else None,
        "maximo": max(valores) if valores else 0, "minimo": min(valores) if valores else 0,
        "periodo_maximo": etiqueta_periodo(claves[valores.index(max(valores))], agrupar) if valores else None,
        "periodo_minimo": etiqueta_periodo(claves[valores.index(min(valores))], agrupar) if valores else None,
        "entradas": round(sum(p["entradas"] for p in total_p), 2), "salidas": round(sum(p["salidas"] for p in total_p), 2),
        "promedio": round(sum(valores) / len(valores), 2) if valores else 0,
    }
    return {
        "desde": desde, "hasta": hasta, "agrupar": agrupar,
        "periodos": [{"clave": str(k) if not isinstance(k, tuple) else f"{k[0]}-{k[1]:02d}" if agrupar == "mes" else f"{k[0]}-T{k[1]}",
                      "etiqueta": etiqueta_periodo(k, agrupar)} for k in claves],
        "total": {"inicial": ini, "periodos": total_p},
        "por_almacen": salida_alm,
        "resumen": resumen,
        "subieron": subieron, "bajaron": bajaron,
        "excluidos": lista_exc[:300], "excluidos_total": round(sum(x["valor_fin"] for x in lista_exc), 2),
        "palabras_excluidas": PALABRAS_EXCLUIR, "paqueterias": PAQUETERIAS,
        "valor_capas_hoy": valor_capas_hoy,
        "almacenes_disponibles": sorted([{"almacen_id": a, "almacen": nombres_alm.get(a, f"Almacén {a}")} for a in series],
                                        key=lambda x: x["almacen"]),
    }


def excel(r, empresa=""):
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    wb = Workbook()
    neg = Font(name="Arial", bold=True, color="FFFFFF"); fill = PatternFill("solid", fgColor="D8192F"); base = Font(name="Arial")
    din = '$#,##0.00;-$#,##0.00;-'

    def hoja(ws, titulo, enc, filas, formatos):
        ws.append([titulo]); ws["A1"].font = Font(name="Arial", bold=True, size=13)
        ws.append([f"{empresa} · {r['desde']} a {r['hasta']} · sin anticipos ni servicios"]); ws["A2"].font = Font(name="Arial", italic=True, color="666666")
        ws.append([]); ws.append(enc)
        for c in ws[4]:
            c.font = neg; c.fill = fill; c.alignment = Alignment(horizontal="center", wrap_text=True)
        for f in filas:
            ws.append(f)
            for i, c in enumerate(ws[ws.max_row]):
                c.font = base
                if formatos[i] == "d":
                    c.number_format = din
                elif formatos[i] == "n":
                    c.number_format = '#,##0.##'
        for i, _ in enumerate(enc):
            ws.column_dimensions[chr(65 + i) if i < 26 else "A" + chr(65 + i - 26)].width = 16 if i else 34
        ws.freeze_panes = "B5"

    ws = wb.active; ws.title = "Total"
    hoja(ws, "Costo del inventario por periodo", ["Periodo", "Valor al cierre", "Entradas a costo", "Salidas a costo", "Unidades al cierre"],
         [[p["etiqueta"], t["valor"], t["entradas"], t["salidas"], t["unidades"]] for p, t in zip(r["periodos"], r["total"]["periodos"])],
         ["t", "d", "d", "d", "n"])
    ws2 = wb.create_sheet("Por almacén")
    hoja(ws2, "Valor al cierre por almacén", ["Almacén"] + [p["etiqueta"] for p in r["periodos"]],
         [[a["almacen"]] + [x["valor"] for x in a["periodos"]] for a in r["por_almacen"]], ["t"] + ["d"] * len(r["periodos"]))
    for nombre, lista in (("Subieron", r["subieron"]), ("Bajaron", r["bajaron"])):
        w = wb.create_sheet(nombre)
        hoja(w, f"Artículos que más {nombre.lower()}", ["Artículo", "Clave", "Valor al inicio", "Valor al final", "Cambio", "Unidades inicio", "Unidades final"],
             [[x["nombre"], x["clave"] or "", x["valor_inicio"], x["valor_fin"], x["cambio"], x["unidades_inicio"], x["unidades_fin"]] for x in lista],
             ["t", "t", "d", "d", "d", "n", "n"])
    w = wb.create_sheet("No se tomaron en cuenta")
    hoja(w, "Artículos que no se tomaron en cuenta", ["Artículo", "Motivo", "Valor al final", "Unidades al final"],
         [[x["nombre"], x["motivo"], x["valor_fin"], x["unidades_fin"]] for x in r["excluidos"]], ["t", "t", "d", "n"])
    b = io.BytesIO(); wb.save(b)
    return b.getvalue()
