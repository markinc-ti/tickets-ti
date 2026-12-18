"""Cierre del año (Microsip, solo lectura) para el reporte del CEO.

Pedido de David (18 dic 2026): "un análisis completo de Microsip, cómo terminamos el año": ventas por mes y por
sucursal, productos top, compras, y qué tan a tiempo se cierran los documentos (pedidos abiertos, órdenes de
compra y traspasos con su recepción).

Reglas (las mismas que la Sugerencia de compras y la consulta por proveedor, confirmadas con la base real):
  - Venta de Punto de venta: DOCTOS_PV tipo 'V' (tickets); la devolución 'D' resta. Sin cancelados.
  - Venta del módulo de Ventas: DOCTOS_VE tipo F/R; no se cuenta la factura que viene de una remisión. Sin cancelados.
  - Importe: PRECIO_TOTAL_NETO del renglón (sin IVA). El artículo ANTICIPO no es venta (es un cobro adelantado que
    luego se vuelve a vender con el producto): se quita de las ventas y se reporta aparte, igual que en el Dashboard.
  - Sucursal: DOCTOS_xx.SUCURSAL_ID (catálogo SUCURSALES). Lo que capturó el usuario SHOPIFY (tienda en línea) cuenta
    como la sucursal "SHOPIFY", aunque el documento esté en otra sucursal.
  - Ventas a clientes del grupo (nombre con PEYMAR): producto de importación que se da al costo. Se quitan de las
    ventas y se reportan aparte en "ventas_grupo".
  - Compras: DOCTOS_CM 'R' y 'C' (sin la C que viene de una R), devolución 'D' resta.
  - Órdenes de compra: DOCTOS_CM 'O'. Estatus N (sin recibir), P (parcial), R (recibida), C (cancelada).
    Días para recibir = de la fecha de la OC a la primera recepción/compra ligada (DOCTOS_CM_LIGAS).
  - Pedidos: DOCTOS_VE 'P'. Estatus P = pendiente. Días para cerrar = de la fecha del pedido al primer documento
    ligado (DOCTOS_VE_LIGAS).
  - Traspasos: conceptos de inventario con TRASPASO en el nombre. Envío = hacia el almacén puente 645; recepción =
    salida del 645 hacia la sucursal. Se emparejan por el folio que viene al final de DESCRIPCION.
"""
import re
from collections import defaultdict
from datetime import date, datetime, timedelta

import microsip

ALMACEN_TRANSITO_ID = 645
SHOPIFY_ID = -1     # la venta capturada por el usuario SHOPIFY se reporta como su propia sucursal


def _con_shopify(expr, cols):
    """Sucursal del documento, salvo que lo haya capturado el usuario SHOPIFY (tienda en línea)."""
    if "USUARIO_CREADOR" not in cols or expr == "NULL":
        return expr
    return f"CASE WHEN COALESCE(p.USUARIO_CREADOR, '') CONTAINING 'SHOPIFY' THEN {SHOPIFY_ID} ELSE {expr} END"
MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]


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


def _d(v):
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    return v


def _catalogo(cur, tabla, campo):
    try:
        cur.execute(f"SELECT {campo}, NOMBRE FROM {tabla}")
        return {i: _t(n) for i, n in cur.fetchall()}
    except Exception:
        return {}


def nombre_almacen(n):
    n = _t(n) or ""
    return re.sub(r"^ALMAC[EÉ�]N\s+", "", n, flags=re.I).strip() or n


def _r(v):
    return round(float(v or 0), 2)


def _prom(v):
    return round(sum(v) / len(v), 1) if v else None


def _mediana(v):
    if not v:
        return None
    s = sorted(v)
    n = len(s)
    return float(s[n // 2]) if n % 2 else round((s[n // 2 - 1] + s[n // 2]) / 2, 1)


# ------------------------------------------------------------------------------------------------ ventas
GRUPO_PALABRAS = ("PEYMAR",)    # clientes del grupo (Peymarmex): venta de importación al costo, se reporta aparte


def _clientes_grupo(cur):
    cur.execute("SELECT CLIENTE_ID, NOMBRE FROM CLIENTES")
    return {i: _t(n) for i, n in cur.fetchall() if any(p in (_t(n) or "").upper() for p in GRUPO_PALABRAS)}


def _ventas(cur, desde, hasta, diag):
    """[(canal, sucursal_id, articulo_id, mes, unidades, importe)] + tickets por sucursal/mes + devoluciones.
    Las ventas a clientes del grupo (Peymar) van en una lista aparte."""
    filas, filas_grupo = [], []
    try:
        grupo = _clientes_grupo(cur)
    except Exception as e:
        grupo = {}
        diag["clientes_grupo"] = str(e)[:200]

    def repartir(canal, rows):
        for r in rows:
            (filas_grupo if r[3] in grupo else filas).append((canal, r[0], r[1], r[2], r[4], r[5]))
    tickets = defaultdict(int)          # (suc, mes) -> número de tickets
    docs_ve = defaultdict(int)
    devol = defaultdict(lambda: [0, 0.0])
    cancelados = defaultdict(int)
    cols_pv = _cols(cur, "DOCTOS_PV")
    if cols_pv:
        c_suc = _con_shopify("p.SUCURSAL_ID" if "SUCURSAL_ID" in cols_pv else "p.ALMACEN_ID", cols_pv)
        cancel = " AND p.FECHA_HORA_CANCELACION IS NULL" if "FECHA_HORA_CANCELACION" in cols_pv else ""
        if "ESTATUS" in cols_pv:
            cancel += " AND COALESCE(p.ESTATUS, '') <> 'C'"
        imp = "d.PRECIO_TOTAL_NETO" if "PRECIO_TOTAL_NETO" in _cols(cur, "DOCTOS_PV_DET") else "0"
        cur.execute(f"""SELECT {c_suc}, d.ARTICULO_ID, EXTRACT(MONTH FROM p.FECHA), p.CLIENTE_ID,
                               SUM(CASE WHEN p.TIPO_DOCTO = 'D' THEN -ABS(d.UNIDADES) ELSE d.UNIDADES END),
                               SUM(CASE WHEN p.TIPO_DOCTO = 'D' THEN -ABS({imp}) ELSE {imp} END)
                        FROM DOCTOS_PV p JOIN DOCTOS_PV_DET d ON d.DOCTO_PV_ID = p.DOCTO_PV_ID
                        WHERE p.TIPO_DOCTO IN ('V', 'D') AND p.FECHA >= ? AND p.FECHA < ?{cancel}
                        GROUP BY 1, 2, 3, 4""", (desde, hasta))
        repartir("Punto de venta", cur.fetchall())
        cur.execute(f"""SELECT {c_suc}, EXTRACT(MONTH FROM p.FECHA), COUNT(*) FROM DOCTOS_PV p
                        WHERE p.TIPO_DOCTO = 'V' AND p.FECHA >= ? AND p.FECHA < ?{cancel} GROUP BY 1, 2""", (desde, hasta))
        for s, m, n in cur.fetchall():
            tickets[(s, int(m))] += int(n or 0)
        try:
            cur.execute(f"""SELECT {c_suc}, COUNT(DISTINCT p.DOCTO_PV_ID), SUM(ABS(d.PRECIO_TOTAL_NETO))
                            FROM DOCTOS_PV p JOIN DOCTOS_PV_DET d ON d.DOCTO_PV_ID = p.DOCTO_PV_ID
                            WHERE p.TIPO_DOCTO = 'D' AND p.FECHA >= ? AND p.FECHA < ?{cancel} GROUP BY 1""", (desde, hasta))
            for s, n, i in cur.fetchall():
                devol[s] = [int(n or 0), float(i or 0)]
        except Exception as e:
            diag["devoluciones"] = str(e)[:200]
        if "ESTATUS" in cols_pv or "FECHA_HORA_CANCELACION" in cols_pv:
            cond = []
            if "ESTATUS" in cols_pv:
                cond.append("p.ESTATUS = 'C'")
            if "FECHA_HORA_CANCELACION" in cols_pv:
                cond.append("p.FECHA_HORA_CANCELACION IS NOT NULL")
            cur.execute(f"""SELECT {c_suc}, COUNT(*) FROM DOCTOS_PV p WHERE p.TIPO_DOCTO = 'V' AND p.FECHA >= ? AND p.FECHA < ?
                            AND ({' OR '.join(cond)}) GROUP BY 1""", (desde, hasta))
            for s, n in cur.fetchall():
                cancelados[s] += int(n or 0)
    cols_ve = _cols(cur, "DOCTOS_VE")
    if cols_ve:
        c_suc = _con_shopify("p.SUCURSAL_ID" if "SUCURSAL_ID" in cols_ve else ("p.ALMACEN_ID" if "ALMACEN_ID" in cols_ve else "NULL"), cols_ve)
        cancel = " AND p.FECHA_HORA_CANCELACION IS NULL" if "FECHA_HORA_CANCELACION" in cols_ve else ""
        cancel += " AND COALESCE(p.ESTATUS, '') <> 'C'"
        excluir = ""
        if _cols(cur, "DOCTOS_VE_LIGAS") >= {"DOCTO_VE_FTE_ID", "DOCTO_VE_DEST_ID"}:
            excluir = (" AND NOT (p.TIPO_DOCTO = 'F' AND EXISTS (SELECT 1 FROM DOCTOS_VE_LIGAS l JOIN DOCTOS_VE r"
                       " ON r.DOCTO_VE_ID = l.DOCTO_VE_FTE_ID WHERE l.DOCTO_VE_DEST_ID = p.DOCTO_VE_ID AND r.TIPO_DOCTO = 'R'))")
        imp = "d.PRECIO_TOTAL_NETO" if "PRECIO_TOTAL_NETO" in _cols(cur, "DOCTOS_VE_DET") else "0"
        cur.execute(f"""SELECT {c_suc}, d.ARTICULO_ID, EXTRACT(MONTH FROM p.FECHA), p.CLIENTE_ID, SUM(d.UNIDADES), SUM({imp})
                        FROM DOCTOS_VE p JOIN DOCTOS_VE_DET d ON d.DOCTO_VE_ID = p.DOCTO_VE_ID
                        WHERE p.TIPO_DOCTO IN ('F', 'R') AND p.FECHA >= ? AND p.FECHA < ?{cancel}{excluir}
                        GROUP BY 1, 2, 3, 4""", (desde, hasta))
        repartir("Ventas (facturas/remisiones)", cur.fetchall())
        cur.execute(f"""SELECT {c_suc}, EXTRACT(MONTH FROM p.FECHA), COUNT(*) FROM DOCTOS_VE p
                        WHERE p.TIPO_DOCTO IN ('F', 'R') AND p.FECHA >= ? AND p.FECHA < ?{cancel}{excluir} GROUP BY 1, 2""",
                    (desde, hasta))
        for s, m, n in cur.fetchall():
            docs_ve[(s, int(m))] += int(n or 0)
    return filas, tickets, docs_ve, devol, cancelados, filas_grupo, grupo


def _info_articulos(cur, ids):
    info = {}
    cols = _cols(cur, "ARTICULOS")
    c_lin = "LINEA_ARTICULO_ID" if "LINEA_ARTICULO_ID" in cols else "NULL"
    lineas = _catalogo(cur, "LINEAS_ARTICULOS", "LINEA_ARTICULO_ID")
    for lote in _lotes(ids):
        ph = ",".join("?" * len(lote))
        cur.execute(f"SELECT ARTICULO_ID, NOMBRE, {c_lin} FROM ARTICULOS WHERE ARTICULO_ID IN ({ph})", tuple(lote))
        for aid, nom, lin in cur.fetchall():
            info[aid] = {"nombre": _t(nom) or f"Artículo {aid}", "linea": lineas.get(lin, "") or "Sin línea", "clave": ""}
        cur.execute(f"SELECT ARTICULO_ID, CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID IN ({ph})", tuple(lote))
        for aid, clave in cur.fetchall():
            if aid in info and not info[aid]["clave"] and _t(clave):
                info[aid]["clave"] = _t(clave)
    # Etiqueta PROVEEDOR / MARCA (clasificadores de artículos)
    try:
        cur.execute("SELECT CLASIFICADOR_ID, NOMBRE FROM CLASIFICADORES_CAT WHERE TIPO_OBJETO = 'A'")
        cl = {cid: (_t(n) or "").upper() for cid, n in cur.fetchall()}
        for campo, palabra in (("proveedor", "PROVEEDOR"), ("marca", "MARCA")):
            cid = next((c for c, n in cl.items() if n == palabra), None) or next((c for c, n in cl.items() if palabra in n), None)
            if not cid:
                continue
            cur.execute("""SELECT e.ELEMENTO_ID, v.VALOR FROM ELEMENTOS_CAT_CLASIF e
                           JOIN CLASIFICADORES_CAT_VALORES v ON v.VALOR_CLASIF_ID = e.VALOR_CLASIF_ID
                           WHERE v.CLASIFICADOR_ID = ?""", (cid,))
            for aid, val in cur.fetchall():
                if aid in info:
                    info[aid][campo] = _t(val)
    except Exception:
        pass
    return info


def _vendedores(cur, desde, hasta, diag):
    """[(canal, sucursal_id, quien, importe, documentos, unidades_dentales)] sin ANTICIPO ni clientes del grupo.
    Quién = VENDEDOR_ID del documento; si el documento no tiene vendedor, el usuario que lo capturó."""
    try:
        grupo = set(_clientes_grupo(cur))
    except Exception:
        grupo = set()
    cur.execute("SELECT ARTICULO_ID FROM ARTICULOS WHERE UPPER(NOMBRE) STARTING WITH 'ANTICIPO'")
    anticipo = {r[0] for r in cur.fetchall()}
    out = []
    usados = {}
    for canal, doc, det, tipos, signo_d in (("Punto de venta", "DOCTOS_PV", "DOCTOS_PV_DET", "('V', 'D')", True),
                                          ("Ventas (facturas/remisiones)", "DOCTOS_VE", "DOCTOS_VE_DET", "('F', 'R')", False)):
        cols = _cols(cur, doc)
        if not cols:
            continue
        idc = "DOCTO_PV_ID" if doc == "DOCTOS_PV" else "DOCTO_VE_ID"
        c_suc = _con_shopify("p.SUCURSAL_ID" if "SUCURSAL_ID" in cols else "NULL", cols)
        c_ven = "p.VENDEDOR_ID" if "VENDEDOR_ID" in cols else "NULL"
        c_usr = "p.USUARIO_CREADOR" if "USUARIO_CREADOR" in cols else "NULL"
        usados[canal] = [c for c, ok in (("VENDEDOR_ID", "VENDEDOR_ID" in cols), ("USUARIO_CREADOR", "USUARIO_CREADOR" in cols)) if ok]
        cancel = " AND p.FECHA_HORA_CANCELACION IS NULL" if "FECHA_HORA_CANCELACION" in cols else ""
        if "ESTATUS" in cols:
            cancel += " AND COALESCE(p.ESTATUS, '') <> 'C'"
        excluir = ""
        if doc == "DOCTOS_VE" and _cols(cur, "DOCTOS_VE_LIGAS") >= {"DOCTO_VE_FTE_ID", "DOCTO_VE_DEST_ID"}:
            excluir = (" AND NOT (p.TIPO_DOCTO = 'F' AND EXISTS (SELECT 1 FROM DOCTOS_VE_LIGAS l JOIN DOCTOS_VE r"
                       " ON r.DOCTO_VE_ID = l.DOCTO_VE_FTE_ID WHERE l.DOCTO_VE_DEST_ID = p.DOCTO_VE_ID AND r.TIPO_DOCTO = 'R'))")
        imp = "d.PRECIO_TOTAL_NETO" if "PRECIO_TOTAL_NETO" in _cols(cur, det) else "0"
        s_imp = f"CASE WHEN p.TIPO_DOCTO = 'D' THEN -ABS({imp}) ELSE {imp} END" if signo_d else imp
        s_u = "CASE WHEN p.TIPO_DOCTO = 'D' THEN -ABS(d.UNIDADES) ELSE d.UNIDADES END" if signo_d else "d.UNIDADES"
        filtro = ""
        if grupo:
            filtro += f" AND COALESCE(p.CLIENTE_ID, 0) NOT IN ({','.join(str(int(x)) for x in grupo)})"
        if anticipo:
            filtro += f" AND d.ARTICULO_ID NOT IN ({','.join(str(int(x)) for x in anticipo)})"
        cur.execute(f"""SELECT {c_suc}, {c_ven}, {c_usr},
                               CAST(SUM({s_imp}) AS DOUBLE PRECISION), COUNT(DISTINCT p.{idc}),
                               SUM(CASE WHEN UPPER(a.NOMBRE) STARTING WITH 'UNIDAD DENTAL' THEN {s_u} ELSE 0 END)
                        FROM {doc} p JOIN {det} d ON d.{idc} = p.{idc} JOIN ARTICULOS a ON a.ARTICULO_ID = d.ARTICULO_ID
                        WHERE p.TIPO_DOCTO IN {tipos} AND p.FECHA >= ? AND p.FECHA < ?{cancel}{excluir}{filtro}
                        GROUP BY 1, 2, 3""", (desde, hasta))
        for suc, ven, usr, i, n, ud in cur.fetchall():
            out.append((canal, suc, ven, _t(usr) or "", float(i or 0), int(n or 0), float(ud or 0)))
    diag["vendedores_campos"] = usados
    return out


# ------------------------------------------------------------------------------------------------ compras / OC
def _compras(cur, desde, hasta, diag):
    cols = _cols(cur, "DOCTOS_CM")
    if not cols:
        return []
    excluir = ""
    if _cols(cur, "DOCTOS_CM_LIGAS") >= {"DOCTO_CM_FTE_ID", "DOCTO_CM_DEST_ID"}:
        excluir = (" AND NOT (c.TIPO_DOCTO = 'C' AND EXISTS (SELECT 1 FROM DOCTOS_CM_LIGAS l JOIN DOCTOS_CM r"
                   " ON r.DOCTO_CM_ID = l.DOCTO_CM_FTE_ID WHERE l.DOCTO_CM_DEST_ID = c.DOCTO_CM_ID AND r.TIPO_DOCTO = 'R'))")
    c_tc = "c.TIPO_CAMBIO" if "TIPO_CAMBIO" in cols else "1"
    c_dsc = "d.PCTJE_DSCTO" if "PCTJE_DSCTO" in _cols(cur, "DOCTOS_CM_DET") else "0"
    cur.execute(f"""SELECT EXTRACT(MONTH FROM c.FECHA), c.PROVEEDOR_ID, c.TIPO_DOCTO,
                           SUM(CAST(d.UNIDADES AS DOUBLE PRECISION) * CAST(d.PRECIO_UNITARIO AS DOUBLE PRECISION)
                               * (1 - CAST(COALESCE({c_dsc}, 0) AS DOUBLE PRECISION) / 100.0)
                               * CAST(COALESCE({c_tc}, 1) AS DOUBLE PRECISION)),
                           SUM(CAST(d.UNIDADES AS DOUBLE PRECISION)), COUNT(DISTINCT c.DOCTO_CM_ID)
                    FROM DOCTOS_CM c JOIN DOCTOS_CM_DET d ON d.DOCTO_CM_ID = c.DOCTO_CM_ID
                    WHERE c.TIPO_DOCTO IN ('R', 'C', 'D') AND COALESCE(c.ESTATUS, '') <> 'C' AND c.FECHA >= ? AND c.FECHA < ?{excluir}
                    GROUP BY 1, 2, 3""", (desde, hasta))
    out = []
    for m, prov, tipo, imp, u, n in cur.fetchall():
        s = -1 if _t(tipo) == "D" else 1
        out.append((int(m), prov, s * abs(float(imp or 0)), s * abs(float(u or 0)), int(n or 0) if s > 0 else 0))
    return out


def _ordenes_compra(cur, desde, hasta, hoy, diag):
    cols = _cols(cur, "DOCTOS_CM")
    if not cols:
        return []
    c_alm = "c.ALMACEN_ID" if "ALMACEN_ID" in cols else "NULL"
    c_usr = "c.USUARIO_CREADOR" if "USUARIO_CREADOR" in cols else "NULL"
    c_imp = "c.IMPORTE_NETO" if "IMPORTE_NETO" in cols else "0"
    c_tc = "c.TIPO_CAMBIO" if "TIPO_CAMBIO" in cols else "1"
    cur.execute(f"""SELECT c.DOCTO_CM_ID, c.FOLIO, c.FECHA, c.ESTATUS, c.PROVEEDOR_ID, {c_alm}, {c_usr}, {c_imp} * COALESCE({c_tc}, 1)
                    FROM DOCTOS_CM c WHERE c.TIPO_DOCTO = 'O' AND c.FECHA >= ? AND c.FECHA < ?""", (desde, hasta))
    ocs = {r[0]: {"id": r[0], "folio": _t(r[1]), "fecha": _d(r[2]), "estatus": _t(r[3]) or "", "proveedor_id": r[4],
                  "almacen_id": r[5], "usuario": _t(r[6]) or "", "importe": float(r[7] or 0), "primera": None, "ultima": None}
           for r in cur.fetchall()}
    if ocs and _cols(cur, "DOCTOS_CM_LIGAS") >= {"DOCTO_CM_FTE_ID", "DOCTO_CM_DEST_ID"}:
        for lote in _lotes(ocs):
            cur.execute(f"""SELECT l.DOCTO_CM_FTE_ID, MIN(d.FECHA), MAX(d.FECHA) FROM DOCTOS_CM_LIGAS l
                            JOIN DOCTOS_CM d ON d.DOCTO_CM_ID = l.DOCTO_CM_DEST_ID
                            WHERE l.DOCTO_CM_FTE_ID IN ({','.join('?' * len(lote))}) AND COALESCE(d.ESTATUS, '') <> 'C'
                            GROUP BY 1""", tuple(lote))
            for oid, f1, f2 in cur.fetchall():
                ocs[oid]["primera"], ocs[oid]["ultima"] = _d(f1), _d(f2)
    else:
        diag["ordenes_compra"] = "Sin DOCTOS_CM_LIGAS: no se pudo medir el tiempo de recepción."
    return list(ocs.values())


# ------------------------------------------------------------------------------------------------ pedidos
def _pedidos(cur, desde, hasta):
    cols = _cols(cur, "DOCTOS_VE")
    c_suc = _con_shopify("p.SUCURSAL_ID" if "SUCURSAL_ID" in cols else "NULL", cols)
    c_usr = "p.USUARIO_CREADOR" if "USUARIO_CREADOR" in cols else "NULL"
    c_ven = "p.VENDEDOR_ID" if "VENDEDOR_ID" in cols else "NULL"
    c_imp = "p.IMPORTE_NETO" if "IMPORTE_NETO" in cols else "0"
    cur.execute(f"""SELECT p.DOCTO_VE_ID, p.FOLIO, p.FECHA, p.ESTATUS, {c_suc}, {c_usr}, {c_ven}, {c_imp}, p.CLIENTE_ID
                    FROM DOCTOS_VE p WHERE p.TIPO_DOCTO = 'P' AND p.FECHA >= ? AND p.FECHA < ?""", (desde, hasta))
    ped = {r[0]: {"id": r[0], "folio": _t(r[1]), "fecha": _d(r[2]), "estatus": _t(r[3]) or "", "sucursal_id": r[4],
                  "usuario": _t(r[5]) or "", "vendedor_id": r[6], "importe": float(r[7] or 0), "cliente_id": r[8], "cierre": None}
           for r in cur.fetchall()}
    if ped and _cols(cur, "DOCTOS_VE_LIGAS") >= {"DOCTO_VE_FTE_ID", "DOCTO_VE_DEST_ID"}:
        for lote in _lotes(ped):
            cur.execute(f"""SELECT l.DOCTO_VE_FTE_ID, MIN(d.FECHA) FROM DOCTOS_VE_LIGAS l
                            JOIN DOCTOS_VE d ON d.DOCTO_VE_ID = l.DOCTO_VE_DEST_ID
                            WHERE l.DOCTO_VE_FTE_ID IN ({','.join('?' * len(lote))}) AND COALESCE(d.ESTATUS, '') <> 'C'
                            GROUP BY 1""", tuple(lote))
            for pid, f in cur.fetchall():
                ped[pid]["cierre"] = _d(f)
    return list(ped.values())


# ------------------------------------------------------------------------------------------------ traspasos
def _folio_traspaso(desc):
    if not desc or ":" not in desc:
        return None
    return desc.rsplit(":", 1)[-1].strip().upper() or None


def _traspasos(cur, desde, hasta):
    conceptos = {36}
    try:
        cur.execute("SELECT CONCEPTO_IN_ID, NOMBRE FROM CONCEPTOS_IN")
        conceptos |= {c for c, n in cur.fetchall() if "TRASPASO" in (_t(n) or "").upper()}
    except Exception:
        pass
    ph = ",".join("?" * len(conceptos))
    c_dest = "ALMACEN_DESTINO_ID" if "ALMACEN_DESTINO_ID" in _cols(cur, "DOCTOS_IN") else "NULL"
    cur.execute(f"""SELECT DOCTO_IN_ID, ALMACEN_ID, {c_dest}, FECHA, DESCRIPCION, FOLIO FROM DOCTOS_IN
                    WHERE CONCEPTO_IN_ID IN ({ph}) AND COALESCE(CANCELADO, 'N') = 'N' AND FECHA >= ?""",
                (*conceptos, desde))
    envios, recep = {}, {}
    for did, alm, dest, fecha, desc, folio in cur.fetchall():
        f = _folio_traspaso(_t(desc)) or _t(folio)
        fecha = _d(fecha)
        if dest == ALMACEN_TRANSITO_ID and alm != ALMACEN_TRANSITO_ID:
            if fecha < hasta:
                envios[f] = {"folio": f, "origen": alm, "fecha_envio": fecha}
        elif alm == ALMACEN_TRANSITO_ID and dest:
            if f not in recep or fecha < recep[f]["fecha"]:
                recep[f] = {"destino": dest, "fecha": fecha}
    out = []
    for f, e in envios.items():
        r = recep.get(f)
        out.append({**e, "destino": r["destino"] if r else None, "fecha_recepcion": r["fecha"] if r else None})
    return out


# ------------------------------------------------------------------------------------------------ reporte
def reporte(config, anio: int, hoy: date = None):
    hoy = hoy or date.today()
    desde = date(anio, 1, 1)
    hasta = min(date(anio + 1, 1, 1), hoy + timedelta(days=1))
    diag = {}
    con = _conectar(config)
    try:
        cur = con.cursor()
        sucursales = _catalogo(cur, "SUCURSALES", "SUCURSAL_ID")
        sucursales[SHOPIFY_ID] = "SHOPIFY"
        almacenes = {k: nombre_almacen(v) for k, v in _catalogo(cur, "ALMACENES", "ALMACEN_ID").items()}
        proveedores = _catalogo(cur, "PROVEEDORES", "PROVEEDOR_ID")
        vendedores = _catalogo(cur, "VENDEDORES", "VENDEDOR_ID")
        secciones = {}

        def seccion(nombre, fn, *a):
            try:
                secciones[nombre] = fn(*a)
            except Exception as e:  # una sección que falla no tumba el reporte
                diag[nombre] = f"{type(e).__name__}: {str(e)[:300]}"
                secciones[nombre] = None

        seccion("ventas", _ventas, cur, desde, hasta, diag)
        seccion("compras", _compras, cur, desde, hasta, diag)
        seccion("oc", _ordenes_compra, cur, desde, hasta, hoy, diag)
        seccion("pedidos", _pedidos, cur, desde, hasta)
        seccion("traspasos", _traspasos, cur, desde, hasta)
        seccion("vendedores", _vendedores, cur, desde, hasta, diag)
        ids_art = set()
        if secciones["ventas"]:
            ids_art = {f[2] for f in secciones["ventas"][0] if f[2]} | {f[2] for f in secciones["ventas"][5] if f[2]}
        info = _info_articulos(cur, ids_art) if ids_art else {}
    finally:
        con.close()

    meses = list(range(1, 13)) if hasta >= date(anio + 1, 1, 1) else list(range(1, hoy.month + 1))

    def nsuc(s):
        return _t(sucursales.get(s)) or (f"Sucursal {s}" if s else "Sin sucursal")

    out = {"anio": anio, "desde": desde.isoformat(), "hasta": (hasta - timedelta(days=1)).isoformat(),
           "generado": datetime.now().isoformat(timespec="minutes"), "meses": [MESES[m - 1] for m in meses], "diagnostico": diag}

    # ---- Ventas
    v = secciones.get("ventas")
    if v:
        filas, tickets, docs_ve, devol, cancel, filas_grupo, grupo = v
        g_mes, g_art, g_suc = defaultdict(float), defaultdict(lambda: [0.0, 0.0]), defaultdict(float)
        for canal, s, a, m, u, imp in filas_grupo:
            if (info.get(a, {}).get("nombre") or "").upper().startswith("ANTICIPO"):
                continue
            u = float(u or 0); imp = float(imp or 0)
            g_mes[int(m)] += imp; g_art[a][0] += u; g_art[a][1] += imp; g_suc[s] += imp
        out["ventas_grupo"] = {
            "clientes": sorted(grupo.values()), "total_importe": _r(sum(g_mes.values())),
            "por_mes": [_r(g_mes.get(m, 0)) for m in meses],
            "por_sucursal": sorted([{"sucursal": nsuc(s), "importe": _r(i)} for s, i in g_suc.items()], key=lambda z: -z["importe"]),
            "articulos": sorted([{"clave": info.get(a, {}).get("clave", ""), "articulo": info.get(a, {}).get("nombre", str(a)),
                                  "linea": info.get(a, {}).get("linea", ""), "marca": info.get(a, {}).get("marca", ""),
                                  "piezas": _r(u), "importe": _r(i)} for a, (u, i) in g_art.items()], key=lambda z: -z["importe"])[:40]}
        mes_tot = defaultdict(lambda: [0.0, 0.0])
        canal_mes = defaultdict(lambda: defaultdict(float))
        suc = defaultdict(lambda: {"u": 0.0, "i": 0.0, "pv": 0.0, "mes": defaultdict(float), "art": defaultdict(lambda: [0.0, 0.0])})
        art = defaultdict(lambda: {"u": 0.0, "i": 0.0, "mes": defaultdict(float), "suc": defaultdict(float)})
        anticipos = defaultdict(float)      # el ANTICIPO es un cobro adelantado, no venta: se reporta aparte
        anticipos_mes = defaultdict(float)
        for canal, s, a, m, u, imp in filas:
            m = int(m); u = float(u or 0); imp = float(imp or 0)
            if (info.get(a, {}).get("nombre") or "").upper().startswith("ANTICIPO"):
                anticipos[s] += imp; anticipos_mes[m] += imp
                continue
            mes_tot[m][0] += u; mes_tot[m][1] += imp
            canal_mes[canal][m] += imp
            x = suc[s]
            if canal == "Punto de venta":
                x["pv"] += imp
            x["u"] += u; x["i"] += imp; x["mes"][m] += imp; x["art"][a][0] += u; x["art"][a][1] += imp
            y = art[a]; y["u"] += u; y["i"] += imp; y["mes"][m] += imp; y["suc"][s] += imp
        total_i = sum(x[1] for x in mes_tot.values())
        total_t = sum(tickets.values())
        out["ventas"] = {
            "total_importe": _r(total_i), "total_piezas": _r(sum(x[0] for x in mes_tot.values())),
            "tickets_pv": total_t, "documentos_ventas": sum(docs_ve.values()),
            "anticipos_excluidos": _r(sum(anticipos.values())), "anticipos_por_mes": [_r(anticipos_mes.get(m, 0)) for m in meses],
            "por_mes": [{"mes": MESES[m - 1], "importe": _r(mes_tot[m][1]), "piezas": _r(mes_tot[m][0]),
                         "tickets": sum(n for (s, mm), n in tickets.items() if mm == m)} for m in meses],
            "por_canal": [{"canal": c, "importe": _r(sum(d.values())), "por_mes": [_r(d.get(m, 0)) for m in meses]}
                          for c, d in canal_mes.items()],
        }
        tabla_suc = []
        for s, x in suc.items():
            t_s = sum(n for (ss, m), n in tickets.items() if ss == s)
            top = sorted(x["art"].items(), key=lambda kv: -kv[1][1])[:10]
            tabla_suc.append({
                "sucursal": nsuc(s), "importe": _r(x["i"]), "piezas": _r(x["u"]),
                "participacion": round(x["i"] / total_i * 100, 1) if total_i else 0,
                "tickets": t_s, "ticket_promedio": _r(x["pv"] / t_s) if t_s else None, "importe_punto_venta": _r(x["pv"]),
                "documentos_ventas": sum(n for (ss, m), n in docs_ve.items() if ss == s),
                "por_mes": [_r(x["mes"].get(m, 0)) for m in meses],
                "devoluciones": devol.get(s, [0, 0])[0], "importe_devuelto": _r(devol.get(s, [0, 0])[1]),
                "tickets_cancelados": cancel.get(s, 0), "anticipos_excluidos": _r(anticipos.get(s, 0)),
                "top": [{"clave": info.get(a, {}).get("clave", ""), "articulo": info.get(a, {}).get("nombre", str(a)),
                         "piezas": _r(u), "importe": _r(i)} for a, (u, i) in top],
            })
        tabla_suc.sort(key=lambda z: -z["importe"])
        for z in tabla_suc:
            pm = [p for p in z["por_mes"]]
            act = [p for p in pm if p > 0]
            z["mejor_mes"] = MESES[meses[pm.index(max(pm))] - 1] if act else None
            z["peor_mes"] = MESES[meses[pm.index(min(act))] - 1] if act else None
            h1 = sum(pm[:6]); h2 = sum(pm[6:])
            z["primer_semestre"] = _r(h1); z["segundo_semestre"] = _r(h2)
        out["sucursales"] = tabla_suc

        arts = [{"clave": info.get(a, {}).get("clave", ""), "articulo": info.get(a, {}).get("nombre", str(a)),
                 "linea": info.get(a, {}).get("linea", ""), "proveedor": info.get(a, {}).get("proveedor", ""),
                 "marca": info.get(a, {}).get("marca", ""),
                 "piezas": _r(y["u"]), "importe": _r(y["i"]), "por_mes": [_r(y["mes"].get(m, 0)) for m in meses],
                 "sucursales": len([1 for s, i in y["suc"].items() if i > 0]),
                 "sucursal_top": nsuc(max(y["suc"], key=lambda s: y["suc"][s])) if y["suc"] else ""}
                for a, y in art.items()]
        out["articulos_con_venta"] = len([a for a in arts if a["importe"] > 0])
        out["top_importe"] = sorted(arts, key=lambda z: -z["importe"])[:40]
        out["top_piezas"] = sorted(arts, key=lambda z: -z["piezas"])[:40]
        dentales = [a for a in arts if re.match(r"^\s*(UNIDAD(ES)?\s+DENTAL|SILL[OÓ]N(ES)?\s+DENTAL|EQUIPO\s+DENTAL)",
                                                 a["articulo"] or "", re.I)]
        out["unidades_dentales_vendidas"] = sorted(dentales, key=lambda z: -z["piezas"])
        agg = {}
        for clave in ("linea", "proveedor", "marca"):
            g = defaultdict(lambda: [0.0, 0.0, 0])
            for a in arts:
                k = a[clave] or "Sin " + clave
                g[k][0] += a["importe"]; g[k][1] += a["piezas"]; g[k][2] += 1
            agg[clave] = sorted([{"nombre": k, "importe": _r(i), "piezas": _r(u), "articulos": n,
                                  "participacion": round(i / total_i * 100, 1) if total_i else 0}
                                 for k, (i, u, n) in g.items()], key=lambda z: -z["importe"])[:30]
        out["por_linea"], out["por_proveedor"], out["por_marca"] = agg["linea"], agg["proveedor"], agg["marca"]

    # ---- Vendedores: top 10 por sucursal (importe sin IVA, sin anticipos ni venta a Peymar)
    vd = secciones.get("vendedores")
    if vd:
        agg = defaultdict(lambda: {"importe": 0.0, "docs": 0, "ud": 0.0, "canales": defaultdict(float)})
        for canal, suc, ven, usr, i, n, ud in vd:
            quien = _t(vendedores.get(ven)) if ven else ""
            quien = quien or (f"{usr} (usuario)" if usr else "Sin vendedor")
            x = agg[(nsuc(suc), quien)]
            x["importe"] += i; x["docs"] += n; x["ud"] += ud; x["canales"][canal] += i
        por_suc = defaultdict(list)
        for (sucn, quien), x in agg.items():
            por_suc[sucn].append({"vendedor": quien, "importe": _r(x["importe"]), "documentos": x["docs"],
                                  "unidades_dentales": _r(x["ud"]),
                                  "ticket_promedio": _r(x["importe"] / x["docs"]) if x["docs"] else None,
                                  "mostrador": _r(x["canales"].get("Punto de venta", 0)),
                                  "facturas_remisiones": _r(x["canales"].get("Ventas (facturas/remisiones)", 0))})
        tot_suc = {k: sum(z["importe"] for z in v) for k, v in por_suc.items()}
        tot_mos = {k: sum(z["mostrador"] for z in v) for k, v in por_suc.items()}
        tot_ud = {k: sum(z["unidades_dentales"] for z in v) for k, v in por_suc.items()}

        def ranking(v, clave, tot):
            filas = [z for z in v if z[clave] > 0]
            return [{**z, "lugar": n, "participacion": round(z[clave] / tot * 100, 1) if tot else 0}
                    for n, z in enumerate(sorted(filas, key=lambda z: (-z[clave], -z["importe"]))[:10], 1)]
        out["vendedores_por_sucursal"] = [
            {"sucursal": k, "vendedores": len([z for z in v if z["importe"] > 0]),
             "top": ranking(v, "importe", tot_suc[k]),
             "top_mostrador": ranking(v, "mostrador", tot_mos[k]),
             "top_unidades": ranking(v, "unidades_dentales", tot_ud[k]),
             "total_mostrador": _r(tot_mos[k]), "total_unidades": _r(tot_ud[k])}
            for k, v in sorted(por_suc.items(), key=lambda kv: -tot_suc[kv[0]])]
        persona = defaultdict(lambda: {"importe": 0.0, "mostrador": 0.0, "ud": 0.0, "sucursales": defaultdict(float)})
        for (s_, q), x in agg.items():
            pp = persona[q]
            pp["importe"] += x["importe"]; pp["mostrador"] += x["canales"].get("Punto de venta", 0); pp["ud"] += x["ud"]
            pp["sucursales"][s_] += x["importe"]
        lista = [{"vendedor": q, "importe": _r(x["importe"]), "mostrador": _r(x["mostrador"]), "unidades_dentales": _r(x["ud"]),
                  "sucursales": [k for k, _ in sorted(x["sucursales"].items(), key=lambda kv: -kv[1]) if _ > 0]}
                 for q, x in persona.items()]
        out["vendedores_top_empresa"] = sorted([{"vendedor": q, "sucursal": s_, "importe": _r(x["importe"]),
                                                  "unidades_dentales": _r(x["ud"])} for (s_, q), x in agg.items()],
                                                key=lambda z: -z["importe"])[:15]
        out["vendedores_empresa"] = {
            "por_importe": sorted(lista, key=lambda z: -z["importe"])[:15],
            "por_mostrador": sorted([z for z in lista if z["mostrador"] > 0], key=lambda z: -z["mostrador"])[:15],
            "por_unidades": sorted([z for z in lista if z["unidades_dentales"] > 0],
                                   key=lambda z: (-z["unidades_dentales"], -z["importe"]))[:15]}

    # ---- Compras
    c = secciones.get("compras")
    if c is not None:
        cm = defaultdict(float)
        cp = defaultdict(lambda: [0.0, 0])
        for m, prov, imp, u, n in c:
            cm[m] += imp; cp[prov][0] += imp; cp[prov][1] += n
        out["compras"] = {"total": _r(sum(cm.values())), "por_mes": [_r(cm.get(m, 0)) for m in meses],
                          "por_proveedor": sorted([{"proveedor": _t(proveedores.get(p)) or f"Proveedor {p}", "importe": _r(i),
                                                    "documentos": n} for p, (i, n) in cp.items()], key=lambda z: -z["importe"])[:25]}

    # ---- Órdenes de compra
    oc = secciones.get("oc")
    if oc is not None:
        nombres = {"N": "Sin recibir", "P": "Recibida parcial", "R": "Recibida", "C": "Cancelada"}
        est = defaultdict(lambda: [0, 0.0])
        dias, por_alm, por_usr, abiertas = [], defaultdict(list), defaultdict(list), []
        ligadas = defaultdict(int)
        for o in oc:
            est[o["estatus"]][0] += 1; est[o["estatus"]][1] += o["importe"]
            if o["primera"]:
                ligadas[o["estatus"]] += 1
            if o["estatus"] == "C":
                continue
            clave_alm = almacenes.get(o["almacen_id"]) or "Sin almacén"
            if o["primera"]:
                d = (o["primera"] - o["fecha"]).days
                dias.append(d); por_alm[clave_alm].append(d); por_usr[o["usuario"] or "?"].append(d)
            if o["estatus"] in ("N", "P"):
                abiertas.append({"folio": o["folio"], "fecha": o["fecha"].isoformat(), "dias_abierta": (hoy - o["fecha"]).days,
                                 "estatus": nombres.get(o["estatus"], o["estatus"]),
                                 "proveedor": _t(proveedores.get(o["proveedor_id"])) or "", "almacen": clave_alm,
                                 "usuario": o["usuario"], "importe": _r(o["importe"])})
        abiertas.sort(key=lambda z: -z["dias_abierta"])

        def grupo(g):
            return sorted([{"nombre": k, "ordenes": len(v), "dias_promedio": _prom(v), "mediana": _mediana(v),
                            "a_tiempo_15d": round(sum(1 for d in v if d <= 15) / len(v) * 100, 1)} for k, v in g.items()],
                          key=lambda z: -z["ordenes"])
        out["ordenes_compra"] = {
            "total": len(oc), "por_estatus": [{"estatus": nombres.get(k, k or "?"), "clave": k, "ordenes": n, "importe": _r(i),
                                               "con_recepcion": ligadas.get(k, 0)} for k, (n, i) in est.items()],
            "dias_promedio_recepcion": _prom(dias), "mediana_recepcion": _mediana(dias),
            "recibidas_en_15_dias": round(sum(1 for d in dias if d <= 15) / len(dias) * 100, 1) if dias else None,
            "por_almacen": grupo(por_alm), "por_usuario": grupo(por_usr),
            "abiertas": len(abiertas), "abiertas_mas_30_dias": sum(1 for a in abiertas if a["dias_abierta"] > 30),
            "importe_abierto": _r(sum(a["importe"] for a in abiertas)), "lista_abiertas": abiertas[:40]}

    # ---- Pedidos
    pe = secciones.get("pedidos")
    if pe is not None:
        nombres = {"P": "Pendiente", "F": "Facturado", "R": "Remisionado", "S": "Surtido", "C": "Cancelado"}
        est = defaultdict(lambda: [0, 0.0])
        por_suc = defaultdict(lambda: {"total": 0, "cerrados": 0, "pendientes": 0, "dias": [], "pend_30": 0, "imp_pend": 0.0,
                                       "cancelados": 0})
        por_usr = defaultdict(lambda: {"total": 0, "pendientes": 0, "dias": []})
        abiertos, dias_all = [], []
        ligados = defaultdict(int)
        for p in pe:
            est[p["estatus"]][0] += 1; est[p["estatus"]][1] += p["importe"]
            if p["cierre"]:
                ligados[p["estatus"]] += 1
            s = por_suc[nsuc(p["sucursal_id"])]
            quien = _t(vendedores.get(p["vendedor_id"])) or p["usuario"] or "?"
            u = por_usr[quien]
            s["total"] += 1; u["total"] += 1
            if p["estatus"] == "C":
                s["cancelados"] += 1
                continue
            if p["cierre"]:
                d = max(0, (p["cierre"] - p["fecha"]).days)
                s["dias"].append(d); u["dias"].append(d); dias_all.append(d)
            if p["estatus"] == "P":
                s["pendientes"] += 1; u["pendientes"] += 1
                da = (hoy - p["fecha"]).days
                s["imp_pend"] += p["importe"]
                if da > 30:
                    s["pend_30"] += 1
                abiertos.append({"folio": p["folio"], "fecha": p["fecha"].isoformat(), "dias_abierto": da,
                                 "sucursal": nsuc(p["sucursal_id"]), "quien": quien, "importe": _r(p["importe"])})
            else:
                s["cerrados"] += 1
        abiertos.sort(key=lambda z: -z["dias_abierto"])
        out["pedidos"] = {
            "total": len(pe), "por_estatus": [{"estatus": nombres.get(k, k or "?"), "clave": k, "pedidos": n, "importe": _r(i),
                                               "con_documento": ligados.get(k, 0)} for k, (n, i) in est.items()],
            "dias_promedio_cierre": _prom(dias_all), "mediana_cierre": _mediana(dias_all),
            "cerrados_en_7_dias": round(sum(1 for d in dias_all if d <= 7) / len(dias_all) * 100, 1) if dias_all else None,
            "por_sucursal": sorted([{"sucursal": k, "pedidos": v["total"], "cerrados": v["cerrados"], "pendientes": v["pendientes"],
                                     "cancelados": v["cancelados"], "pendientes_mas_30_dias": v["pend_30"],
                                     "importe_pendiente": _r(v["imp_pend"]), "dias_promedio_cierre": _prom(v["dias"]),
                                     "cerrados_en_7_dias": round(sum(1 for d in v["dias"] if d <= 7) / len(v["dias"]) * 100, 1)
                                     if v["dias"] else None} for k, v in por_suc.items()], key=lambda z: -z["pedidos"]),
            "por_vendedor": sorted([{"nombre": k, "pedidos": v["total"], "pendientes": v["pendientes"],
                                     "dias_promedio_cierre": _prom(v["dias"])} for k, v in por_usr.items()],
                                   key=lambda z: -z["pedidos"])[:25],
            "abiertos": len(abiertos), "abiertos_mas_30_dias": sum(1 for a in abiertos if a["dias_abierto"] > 30),
            "importe_abierto": _r(sum(a["importe"] for a in abiertos)), "lista_abiertos": abiertos[:40]}

    # ---- Traspasos
    tr = secciones.get("traspasos")
    if tr is not None:
        dias, por_dest, por_ori, transito = [], defaultdict(list), defaultdict(lambda: [0, 0]), []
        for t in tr:
            o = almacenes.get(t["origen"]) or str(t["origen"])
            por_ori[o][0] += 1
            if t["fecha_recepcion"]:
                d = max(0, (t["fecha_recepcion"] - t["fecha_envio"]).days)
                dias.append(d); por_dest[almacenes.get(t["destino"]) or str(t["destino"])].append(d)
            else:
                por_ori[o][1] += 1
                transito.append({"folio": t["folio"], "origen": o, "fecha_envio": t["fecha_envio"].isoformat(),
                                 "dias": (hoy - t["fecha_envio"]).days})
        transito.sort(key=lambda z: -z["dias"])
        out["traspasos"] = {
            "enviados": len(tr), "recibidos": len(dias), "sin_recibir": len(transito),
            "sin_recibir_mas_3_dias": sum(1 for t in transito if t["dias"] > 3),
            "dias_promedio_recepcion": _prom(dias), "mediana": _mediana(dias),
            "recibidos_mismo_dia_o_siguiente": round(sum(1 for d in dias if d <= 1) / len(dias) * 100, 1) if dias else None,
            "por_destino": sorted([{"sucursal": k, "recibidos": len(v), "dias_promedio": _prom(v),
                                    "en_1_dia": round(sum(1 for d in v if d <= 1) / len(v) * 100, 1),
                                    "mas_de_3_dias": sum(1 for d in v if d > 3)} for k, v in por_dest.items()],
                                  key=lambda z: -z["recibidos"]),
            "por_origen": sorted([{"sucursal": k, "enviados": n, "sin_recibir": p} for k, (n, p) in por_ori.items()],
                                 key=lambda z: -z["enviados"]),
            "lista_sin_recibir": transito[:40]}
    return out
