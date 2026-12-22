"""Órdenes de compra: quién y cuándo se crean, y con qué documento se relacionan (Microsip, solo lectura).

Pedido de David (21 dic 2026): "un reporte de cuándo y quién crea la orden de compra y cuándo y con qué documento
se relaciona, con un filtro por mes, en el dash".

Reglas (confirmadas con la base real MARK INC):
  - Orden de compra: DOCTOS_CM TIPO_DOCTO = 'O'. Quién = USUARIO_CREADOR; cuándo = FECHA_HORA_CREACION (y FECHA del documento).
  - Estatus vistos en la base: P pendiente, N sin recibir, E parcial, R recibida, C cancelada.
  - Documentos relacionados: DOCTOS_CM_LIGAS (DOCTO_CM_FTE_ID = la OC → DOCTO_CM_DEST_ID = recepción 'R' o compra 'C').
    Segundo nivel: la recepción que después se volvió compra (R → C), también por DOCTOS_CM_LIGAS.
  - Pedido de venta relacionado: el folio del pedido escrito en la descripción de la OC (ej. "AMI156"), validado contra
    los pedidos (DOCTOS_VE 'P') que existen, igual que la consulta de Pedidos: % pagado.
"""
from collections import Counter
from datetime import date, datetime, timedelta

import microsip
from microsip_pedidos_pagos import claves_en_texto, clave_folio, folio_visible

EST_OC = {"P": "Pendiente", "N": "Sin recibir", "E": "Parcial", "R": "Recibida", "C": "Cancelada"}
TIPOS = {"O": "Orden de compra", "R": "Recepción", "C": "Compra (factura)", "D": "Devolución", "Q": "Requisición"}
EST_DOC = {"F": "Facturada", "N": "Normal", "C": "Cancelada", "P": "Pendiente", "R": "Recibida", "E": "Parcial"}
_LOTE = 400


def _t(v):
    if isinstance(v, bytes):
        v = v.decode("latin-1", "replace")
    return (v or "").strip() if isinstance(v, str) else ("" if v is None else str(v).strip())


def _d(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return datetime.strptime(str(v)[:10], "%Y-%m-%d").date()
    except Exception:
        return None


def _dt(v):
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M")
    return _t(v)[:16].replace("T", " ") or None


def _cols(cur, tabla):
    cur.execute("SELECT TRIM(RDB$FIELD_NAME) FROM RDB$RELATION_FIELDS WHERE RDB$RELATION_NAME = ?", (tabla,))
    return {r[0] for r in cur.fetchall()}


def _lotes(ids):
    ids = sorted(i for i in ids if i is not None)
    for i in range(0, len(ids), _LOTE):
        yield ids[i:i + _LOTE]


def _catalogo(cur, tabla, idc, ids):
    out = {}
    for lote in _lotes(ids):
        cur.execute(f"SELECT {idc}, NOMBRE FROM {tabla} WHERE {idc} IN ({','.join('?' * len(lote))})", tuple(lote))
        out.update({i: _t(n) for i, n in cur.fetchall()})
    return out


def _docs(cur, ids, cols):
    """Datos de documentos de compras por DOCTO_CM_ID."""
    c_usr = "USUARIO_CREADOR" if "USUARIO_CREADOR" in cols else "NULL"
    c_cre = "FECHA_HORA_CREACION" if "FECHA_HORA_CREACION" in cols else "NULL"
    c_tc = "COALESCE(TIPO_CAMBIO, 1)" if "TIPO_CAMBIO" in cols else "1"
    out = {}
    for lote in _lotes(ids):
        cur.execute(f"""SELECT DOCTO_CM_ID, TIPO_DOCTO, FOLIO, FECHA, ESTATUS, {c_usr}, {c_cre}, IMPORTE_NETO * {c_tc}
                        FROM DOCTOS_CM WHERE DOCTO_CM_ID IN ({','.join('?' * len(lote))})""", tuple(lote))
        for i, tipo, folio, fecha, est, usr, cre, imp in cur.fetchall():
            out[i] = {"id": i, "tipo": _t(tipo), "folio": folio_visible(folio), "fecha": _d(fecha), "estatus": _t(est),
                      "usuario": _t(usr), "creado": _dt(cre), "importe": round(float(imp or 0), 2)}
    return out


def _ligas(cur, fuentes):
    """{fuente_id: [destino_id, ...]}"""
    out = {}
    for lote in _lotes(fuentes):
        cur.execute(f"SELECT DOCTO_CM_FTE_ID, DOCTO_CM_DEST_ID FROM DOCTOS_CM_LIGAS WHERE DOCTO_CM_FTE_ID IN ({','.join('?' * len(lote))})",
                    tuple(lote))
        for f, d in cur.fetchall():
            out.setdefault(f, []).append(d)
    return out


def reporte(config: dict, fecha_inicio: str, fecha_fin: str) -> dict:
    """OC con FECHA en [fecha_inicio, fecha_fin) y sus documentos relacionados."""
    con = microsip._conectar(config)
    avisos = []
    try:
        cur = con.cursor()
        cols = _cols(cur, "DOCTOS_CM")
        c_usr = "c.USUARIO_CREADOR" if "USUARIO_CREADOR" in cols else "NULL"
        c_cre = "c.FECHA_HORA_CREACION" if "FECHA_HORA_CREACION" in cols else "NULL"
        c_tc = "COALESCE(c.TIPO_CAMBIO, 1)" if "TIPO_CAMBIO" in cols else "1"
        c_alm = "c.ALMACEN_ID" if "ALMACEN_ID" in cols else "NULL"
        c_ucan = "c.USUARIO_CANCELACION" if "USUARIO_CANCELACION" in cols else "NULL"
        c_fcan = "c.FECHA_HORA_CANCELACION" if "FECHA_HORA_CANCELACION" in cols else "NULL"
        c_ent = "c.FECHA_ENTREGA" if "FECHA_ENTREGA" in cols else "NULL"
        cur.execute(f"""SELECT c.DOCTO_CM_ID, c.FOLIO, c.FECHA, c.ESTATUS, c.PROVEEDOR_ID, {c_alm}, {c_usr}, {c_cre},
                               c.IMPORTE_NETO * {c_tc}, c.DESCRIPCION, {c_ucan}, {c_fcan}, {c_ent}
                        FROM DOCTOS_CM c WHERE c.TIPO_DOCTO = 'O' AND c.FECHA >= ? AND c.FECHA < ?
                        ORDER BY c.FECHA, c.FOLIO""", (fecha_inicio, fecha_fin))
        ocs = []
        for r in cur.fetchall():
            ocs.append({"id": r[0], "folio": folio_visible(r[1]), "fecha": _d(r[2]), "estatus_c": _t(r[3]), "proveedor_id": r[4],
                        "almacen_id": r[5], "usuario": _t(r[6]) or "—", "creado": _dt(r[7]), "importe": round(float(r[8] or 0), 2),
                        "descripcion": " ".join(_t(r[9]).split()), "cancelo": _t(r[10]), "cancelado_el": _dt(r[11]),
                        "fecha_entrega": _d(r[12])})
        provs = _catalogo(cur, "PROVEEDORES", "PROVEEDOR_ID", {o["proveedor_id"] for o in ocs})
        alms = {}
        try:
            alms = _catalogo(cur, "ALMACENES", "ALMACEN_ID", {o["almacen_id"] for o in ocs})
        except Exception:
            pass
        n1, n2, docs = {}, {}, {}
        if _cols(cur, "DOCTOS_CM_LIGAS") >= {"DOCTO_CM_FTE_ID", "DOCTO_CM_DEST_ID"}:
            n1 = _ligas(cur, {o["id"] for o in ocs})
            ids1 = {d for v in n1.values() for d in v}
            n2 = _ligas(cur, ids1)
            docs = _docs(cur, ids1 | {d for v in n2.values() for d in v}, cols)
        else:
            avisos.append("La base no tiene DOCTOS_CM_LIGAS: no se pueden ver los documentos relacionados.")
        # Pedidos de venta mencionados en la descripción (solo los que existen)
        candidatos = {k for o in ocs for k in claves_en_texto(o["descripcion"])}
        pedidos = {}
        if candidatos:
            try:
                desde = (_d(fecha_inicio) or date.today()) - timedelta(days=365)
                cur.execute("SELECT FOLIO, FECHA FROM DOCTOS_VE WHERE TIPO_DOCTO = 'P' AND FECHA >= ?", (desde,))
                for folio, fecha in cur.fetchall():
                    k = clave_folio(_t(folio))
                    if k in candidatos:
                        pedidos[k] = _d(fecha)
            except Exception as e:
                avisos.append(f"No se pudieron validar los pedidos: {str(e)[-120:]}")
    finally:
        con.close()

    filas, relacionados = [], []
    for o in ocs:
        hijos = []
        for d in n1.get(o["id"], []):
            x = docs.get(d)
            if not x:
                continue
            hijos.append((x, 1, None))
            for d2 in n2.get(d, []):
                y = docs.get(d2)
                if y and y["tipo"] != "O":
                    hijos.append((y, 2, x))
        vivos = [h for h in hijos if h[0]["estatus"] != "C"]
        prim = min((h[0] for h in vivos if h[1] == 1), key=lambda x: (x["fecha"] or date.max, x["creado"] or ""), default=None)
        ult = max((h[0] for h in vivos), key=lambda x: (x["fecha"] or date.min, x["creado"] or ""), default=None)
        dias = (prim["fecha"] - o["fecha"]).days if prim and prim["fecha"] and o["fecha"] else None
        peds = sorted(k for k in claves_en_texto(o["descripcion"]) if k in pedidos)
        filas.append({
            "folio": o["folio"], "fecha": o["fecha"], "creado": o["creado"], "usuario": o["usuario"],
            "proveedor": provs.get(o["proveedor_id"], ""), "almacen": alms.get(o["almacen_id"], ""), "importe": o["importe"],
            "estatus": EST_OC.get(o["estatus_c"], o["estatus_c"] or "—"), "estatus_c": o["estatus_c"],
            "pedido": ", ".join(peds), "descripcion": o["descripcion"], "fecha_entrega": o["fecha_entrega"],
            "relacionado": ", ".join(f"{TIPOS.get(h[0]['tipo'], h[0]['tipo'])} {h[0]['folio']}" for h in hijos) or "—",
            "primer_doc": f"{TIPOS.get(prim['tipo'], prim['tipo'])} {prim['folio']}" if prim else "",
            "primer_fecha": prim["fecha"] if prim else None, "primer_usuario": prim["usuario"] if prim else "",
            "ultimo_doc": f"{TIPOS.get(ult['tipo'], ult['tipo'])} {ult['folio']}" if ult else "",
            "ultimo_fecha": ult["fecha"] if ult else None,
            "dias_a_recibir": dias, "n_relacionados": len(hijos),
            "cancelo": o["cancelo"], "cancelado_el": o["cancelado_el"],
        })
        for x, nivel, padre in hijos:
            relacionados.append({
                "oc": o["folio"], "oc_fecha": o["fecha"], "oc_usuario": o["usuario"], "proveedor": provs.get(o["proveedor_id"], ""),
                "tipo": TIPOS.get(x["tipo"], x["tipo"]), "folio": x["folio"], "fecha": x["fecha"], "creado": x["creado"],
                "usuario": x["usuario"], "estatus": EST_DOC.get(x["estatus"], x["estatus"] or "—"), "importe": x["importe"],
                "viene_de": f"{TIPOS.get(padre['tipo'], padre['tipo'])} {padre['folio']}" if padre else f"Orden de compra {o['folio']}",
                "dias_desde_oc": (x["fecha"] - o["fecha"]).days if x["fecha"] and o["fecha"] else None,
            })
    por_usr = {}
    for f in filas:
        u = por_usr.setdefault(f["usuario"], {"usuario": f["usuario"], "ocs": 0, "importe": 0.0, "recibidas": 0, "sin_doc": 0,
                                              "canceladas": 0, "_dias": [], "primera": None, "ultima": None})
        u["ocs"] += 1
        if f["estatus_c"] != "C":
            u["importe"] += f["importe"]
        u["canceladas"] += f["estatus_c"] == "C"
        u["recibidas"] += bool(f["primer_doc"])
        u["sin_doc"] += f["estatus_c"] != "C" and not f["primer_doc"]
        if f["dias_a_recibir"] is not None:
            u["_dias"].append(f["dias_a_recibir"])
        c = f["creado"] or (f["fecha"].isoformat() if f["fecha"] else None)
        if c:
            u["primera"] = min(u["primera"] or c, c)
            u["ultima"] = max(u["ultima"] or c, c)
    usuarios = []
    for u in sorted(por_usr.values(), key=lambda x: -x["ocs"]):
        d = u.pop("_dias")
        u["importe"] = round(u["importe"], 2)
        u["dias_prom"] = round(sum(d) / len(d), 1) if d else None
        usuarios.append(u)
    est = Counter(f["estatus"] for f in filas)
    return {"ordenes": filas, "relacionados": relacionados, "usuarios": usuarios, "por_estatus": dict(est), "avisos": avisos}
