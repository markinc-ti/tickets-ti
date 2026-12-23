"""Trazabilidad de números de serie de un pedido de Microsip (solo lectura).

Junta las series que tocan al pedido en toda su cadena:
  * Ventas: el pedido y sus remisiones / facturas (DOCTOS_VE_LIGAS, dos niveles) → DESGLOSE_EN_DISCRETOS_VE.
  * Compras: las órdenes de compra del pedido y sus recepciones / compras (DOCTOS_CM_LIGAS) → DESGLOSE_EN_DISCRETOS_CM.
  * Inventario: las salidas / entradas que generaron esos documentos (DOCTOS_ENTRE_SIS VE→IN, CM→IN) → DESGLOSE_EN_DISCRETOS.
Y de cada serie arma su historia completa en Microsip (Ventas, Compras, Inventario y Punto de venta) para avisar
si la misma serie se usó en OTRO pedido o en otra venta (pasa cuando toman la serie de un pedido para otro).
Solo series (ARTICULOS_DISCRETOS.TIPO = 'S'); los lotes no cuentan.
"""
import microsip
from datetime import timedelta
import microsip_pedidos_pagos as mpp
from microsip_pedidos_pagos import _cols, _lotes, _t, _d, _texto, folio_visible

_TIPO_VE = {"P": "Pedido", "R": "Remisión", "F": "Factura", "D": "Devolución", "C": "Cotización", "V": "Devolución de remisión"}
_TIPO_CM = {"O": "Orden de compra", "R": "Recepción de mercancía", "C": "Compra", "D": "Devolución de compra"}
_TIPO_PV = {"V": "Venta de mostrador", "D": "Devolución de mostrador", "F": "Factura global", "O": "Ticket"}


def _in(cur, sql, ids, extra=()):
    """Corre `sql` (con {ph}) por lotes de ids y regresa todas las filas."""
    out = []
    for lote in _lotes(ids):
        cur.execute(sql.format(ph=",".join("?" * len(lote))), (*extra, *lote))
        out += cur.fetchall()
    return out


def _ligas(cur, tabla, fte, dest, ids, hacia_arriba=False):
    if not ids:
        return []
    a, b = (dest, fte) if hacia_arriba else (fte, dest)
    return _in(cur, f"SELECT {a}, {b} FROM {tabla} WHERE {a} IN ({{ph}})", ids)


def ocs_del_pedido(cur, pedido_id, folio, fecha):
    """Las OC que el módulo le asocia al pedido: las que mencionan su folio y la que Compras capturó en datos particulares."""
    extra = []
    try:
        ent, _ = mpp._entregas(cur, {pedido_id})
        if (ent.get(pedido_id) or {}).get("folio_oc"):
            extra.append(ent[pedido_id]["folio_oc"])
    except Exception:
        pass
    desde = (fecha - timedelta(days=60)) if fecha else None
    por_ped, por_folio = mpp._ordenes_compra(cur, {mpp.clave_folio(folio)}, desde or "2000-01-01", extra)
    return {o["id"] for v in por_ped.values() for o in v} | {o["id"] for o in por_folio.values()}


def trazabilidad(config: dict, pedido_id: int) -> dict:
    con = microsip._conectar(config)
    try:
        cur = con.cursor()
        cur.execute("SELECT FOLIO, CLIENTE_ID, FECHA FROM DOCTOS_VE WHERE DOCTO_VE_ID = ? AND TIPO_DOCTO = 'P'", (pedido_id,))
        f = cur.fetchone()
        if not f:
            return {"error": "No encontré el pedido en Microsip."}
        folio_ped = folio_visible(f[0])
        try:
            oc_ids = ocs_del_pedido(cur, pedido_id, f[0], _d(f[2]))
        except Exception:
            oc_ids = set()

        # --- cadena de Ventas
        ve = {pedido_id}
        n1 = {d for _, d in _ligas(cur, "DOCTOS_VE_LIGAS", "DOCTO_VE_FTE_ID", "DOCTO_VE_DEST_ID", {pedido_id})}
        n2 = {d for _, d in _ligas(cur, "DOCTOS_VE_LIGAS", "DOCTO_VE_FTE_ID", "DOCTO_VE_DEST_ID", n1)}
        n3 = {d for _, d in _ligas(cur, "DOCTOS_VE_LIGAS", "DOCTO_VE_FTE_ID", "DOCTO_VE_DEST_ID", n2)}
        ve |= n1 | n2 | n3
        # --- cadena de Compras
        cm = {int(x) for x in oc_ids if str(x).isdigit()}
        if cm and _cols(cur, "DOCTOS_CM_LIGAS") >= {"DOCTO_CM_FTE_ID", "DOCTO_CM_DEST_ID"}:
            c1 = {d for _, d in _ligas(cur, "DOCTOS_CM_LIGAS", "DOCTO_CM_FTE_ID", "DOCTO_CM_DEST_ID", cm)}
            c2 = {d for _, d in _ligas(cur, "DOCTOS_CM_LIGAS", "DOCTO_CM_FTE_ID", "DOCTO_CM_DEST_ID", c1)}
            cm |= c1 | c2
        # --- documentos de inventario generados por esa cadena
        inv = set()
        if _cols(cur, "DOCTOS_ENTRE_SIS") >= {"CLAVE_SIS_FTE", "CLAVE_SIS_DEST", "DOCTO_FTE_ID", "DOCTO_DEST_ID"}:
            for sis, ids in (("VE", ve), ("CM", cm)):
                inv |= {r[0] for r in _in(cur, "SELECT DOCTO_DEST_ID FROM DOCTOS_ENTRE_SIS WHERE CLAVE_SIS_FTE = ? AND CLAVE_SIS_DEST = 'IN' "
                                                "AND DOCTO_FTE_ID IN ({ph})", ids, (sis,))}

        # --- series de la cadena
        series = {}  # art_discreto_id -> {clave, articulo_id}
        consultas = [
            (ve, "SELECT dd.ART_DISCRETO_ID FROM DESGLOSE_EN_DISCRETOS_VE dd JOIN DOCTOS_VE_DET t ON t.DOCTO_VE_DET_ID = dd.DOCTO_VE_DET_ID "
                 "WHERE t.DOCTO_VE_ID IN ({ph})"),
            (cm, "SELECT dd.ART_DISCRETO_ID FROM DESGLOSE_EN_DISCRETOS_CM dd JOIN DOCTOS_CM_DET t ON t.DOCTO_CM_DET_ID = dd.DOCTO_CM_DET_ID "
                 "WHERE t.DOCTO_CM_ID IN ({ph})"),
            (inv, "SELECT dd.ART_DISCRETO_ID FROM DESGLOSE_EN_DISCRETOS dd JOIN DOCTOS_IN_DET t ON t.DOCTO_IN_DET_ID = dd.DOCTO_IN_DET_ID "
                  "WHERE t.DOCTO_IN_ID IN ({ph})"),
        ]
        ids_disc = set()
        for ids, sql in consultas:
            if ids:
                try:
                    ids_disc |= {r[0] for r in _in(cur, sql, ids)}
                except Exception:
                    pass
        for did, clave, art, tipo in _in(cur, "SELECT ART_DISCRETO_ID, CLAVE, ARTICULO_ID, TIPO FROM ARTICULOS_DISCRETOS WHERE ART_DISCRETO_ID IN ({ph})", ids_disc):
            if _t(tipo).upper() == "S":
                series[did] = {"serie": _texto(clave), "articulo_id": art, "movimientos": []}
        if not series:
            return {"pedido": folio_ped, "series": [], "conflictos": 0}

        arts = dict(_in(cur, "SELECT ARTICULO_ID, NOMBRE FROM ARTICULOS WHERE ARTICULO_ID IN ({ph})", {s["articulo_id"] for s in series.values()}))
        movs = []
        # Ventas
        for dd, vid, tipo, folio, fecha, est, cli, uni in _in(cur, """SELECT dd.ART_DISCRETO_ID, v.DOCTO_VE_ID, v.TIPO_DOCTO, v.FOLIO, v.FECHA, v.ESTATUS,
                    v.CLIENTE_ID, dd.UNIDADES FROM DESGLOSE_EN_DISCRETOS_VE dd JOIN DOCTOS_VE_DET t ON t.DOCTO_VE_DET_ID = dd.DOCTO_VE_DET_ID
                    JOIN DOCTOS_VE v ON v.DOCTO_VE_ID = t.DOCTO_VE_ID WHERE dd.ART_DISCRETO_ID IN ({ph})""", series):
            movs.append({"d": dd, "sis": "VE", "id": vid, "tipo": _TIPO_VE.get(_t(tipo), _t(tipo)), "t": _t(tipo), "folio": folio_visible(folio),
                         "fecha": _d(fecha), "cancelado": _t(est) == "C", "cliente_id": cli, "unidades": float(uni or 0)})
        # Compras
        try:
            for dd, cid, tipo, folio, fecha, est, prov, uni in _in(cur, """SELECT dd.ART_DISCRETO_ID, c.DOCTO_CM_ID, c.TIPO_DOCTO, c.FOLIO, c.FECHA, c.ESTATUS,
                        c.PROVEEDOR_ID, dd.UNIDADES FROM DESGLOSE_EN_DISCRETOS_CM dd JOIN DOCTOS_CM_DET t ON t.DOCTO_CM_DET_ID = dd.DOCTO_CM_DET_ID
                        JOIN DOCTOS_CM c ON c.DOCTO_CM_ID = t.DOCTO_CM_ID WHERE dd.ART_DISCRETO_ID IN ({ph})""", series):
                movs.append({"d": dd, "sis": "CM", "id": cid, "tipo": _TIPO_CM.get(_t(tipo), _t(tipo)), "t": _t(tipo), "folio": folio_visible(folio),
                             "fecha": _d(fecha), "cancelado": _t(est) == "C", "proveedor_id": prov, "unidades": float(uni or 0)})
        except Exception:
            pass
        # Inventario
        try:
            ci, cit = _cols(cur, "DOCTOS_IN"), _cols(cur, "DOCTOS_IN_DET")
            canc = "i.CANCELADO" if "CANCELADO" in ci else "NULL"
            mov = "t.TIPO_MOVTO" if "TIPO_MOVTO" in cit else "NULL"
            alm = "t.ALMACEN_ID" if "ALMACEN_ID" in cit else "i.ALMACEN_ID"
            for dd, iid, folio, fecha, conc, almacen, can, tm, uni in _in(cur, f"""SELECT dd.ART_DISCRETO_ID, i.DOCTO_IN_ID, i.FOLIO, i.FECHA, i.CONCEPTO_IN_ID,
                        {alm}, {canc}, {mov}, dd.UNIDADES FROM DESGLOSE_EN_DISCRETOS dd JOIN DOCTOS_IN_DET t ON t.DOCTO_IN_DET_ID = dd.DOCTO_IN_DET_ID
                        JOIN DOCTOS_IN i ON i.DOCTO_IN_ID = t.DOCTO_IN_ID WHERE dd.ART_DISCRETO_ID IN ({{ph}})""", series):
                movs.append({"d": dd, "sis": "IN", "id": iid, "folio": folio_visible(folio), "fecha": _d(fecha), "concepto_id": conc,
                             "almacen_id": almacen, "cancelado": _t(can) == "S", "mov": _t(tm), "unidades": float(uni or 0)})
        except Exception:
            pass
        # Punto de venta
        try:
            for dd, pid, tipo, folio, fecha, est, cli, uni in _in(cur, """SELECT dd.ART_DISCRETO_ID, p.DOCTO_PV_ID, p.TIPO_DOCTO, p.FOLIO, p.FECHA, p.ESTATUS,
                        p.CLIENTE_ID, dd.UNIDADES FROM DESGLOSE_EN_DISCRETOS_PV dd JOIN DOCTOS_PV_DET t ON t.DOCTO_PV_DET_ID = dd.DOCTO_PV_DET_ID
                        JOIN DOCTOS_PV p ON p.DOCTO_PV_ID = t.DOCTO_PV_ID WHERE dd.ART_DISCRETO_ID IN ({ph})""", series):
                movs.append({"d": dd, "sis": "PV", "id": pid, "tipo": _TIPO_PV.get(_t(tipo), "Punto de venta"), "folio": folio_visible(folio),
                             "fecha": _d(fecha), "cancelado": _t(est) == "C", "cliente_id": cli, "unidades": float(uni or 0)})
        except Exception:
            pass

        # ¿De qué pedido es cada documento de Ventas que no está en la cadena?
        fuera = {m["id"] for m in movs if m["sis"] == "VE" and m["id"] not in ve}
        raiz = {x: x for x in fuera}
        nivel = set(fuera)
        for _ in range(3):
            arriba = _ligas(cur, "DOCTOS_VE_LIGAS", "DOCTO_VE_FTE_ID", "DOCTO_VE_DEST_ID", nivel, hacia_arriba=True)
            if not arriba:
                break
            padre = dict(arriba)
            for x in fuera:
                if raiz[x] in padre:
                    raiz[x] = padre[raiz[x]]
            nivel = set(padre.values())
        info_raiz = {}
        for did, tipo, folio, cli in _in(cur, "SELECT DOCTO_VE_ID, TIPO_DOCTO, FOLIO, CLIENTE_ID FROM DOCTOS_VE WHERE DOCTO_VE_ID IN ({ph})", set(raiz.values())):
            info_raiz[did] = (_t(tipo), folio_visible(folio), cli)

        # nombres
        clis = {m.get("cliente_id") for m in movs if m.get("cliente_id")} | {v[2] for v in info_raiz.values() if v[2]}
        clientes = dict(_in(cur, "SELECT CLIENTE_ID, NOMBRE FROM CLIENTES WHERE CLIENTE_ID IN ({ph})", clis))
        provs = dict(_in(cur, "SELECT PROVEEDOR_ID, NOMBRE FROM PROVEEDORES WHERE PROVEEDOR_ID IN ({ph})", {m.get("proveedor_id") for m in movs if m.get("proveedor_id")}))
        almacenes, conceptos = {}, {}
        try:
            almacenes = dict(_in(cur, "SELECT ALMACEN_ID, NOMBRE FROM ALMACENES WHERE ALMACEN_ID IN ({ph})", {m.get("almacen_id") for m in movs if m.get("almacen_id")}))
            conceptos = dict(_in(cur, "SELECT CONCEPTO_IN_ID, NOMBRE FROM CONCEPTOS_IN WHERE CONCEPTO_IN_ID IN ({ph})", {m.get("concepto_id") for m in movs if m.get("concepto_id")}))
        except Exception:
            pass

        total_conf = 0
        for m in movs:
            s = series[m["d"]]
            fila = {"fecha": m["fecha"].isoformat() if m["fecha"] else None, "folio": m["folio"], "cancelado": m["cancelado"], "unidades": m["unidades"]}
            if m["sis"] == "VE":
                propio = m["id"] in ve
                fila.update(sistema="Ventas", tipo=m["tipo"], detalle=_texto(clientes.get(m["cliente_id"])), de_este_pedido=propio)
                if not propio:
                    t, fol, cli = info_raiz.get(raiz.get(m["id"]), ("", "", None))
                    fila["otro_pedido"] = fol if t == "P" else ""
                    fila["otro_cliente"] = _texto(clientes.get(cli or m["cliente_id"]))
                    fila["conflicto"] = not m["cancelado"] and m["t"] in ("P", "R", "F")
            elif m["sis"] == "CM":
                fila.update(sistema="Compras", tipo=m["tipo"], detalle=_texto(provs.get(m["proveedor_id"])), de_este_pedido=m["id"] in cm)
            elif m["sis"] == "IN":
                nom = _texto(conceptos.get(m["concepto_id"])) or "Movimiento de inventario"
                fila.update(sistema="Inventario", tipo=nom + (" (entrada)" if m["mov"] == "E" else " (salida)" if m["mov"] == "S" else ""),
                            detalle=_texto(almacenes.get(m["almacen_id"])), de_este_pedido=m["id"] in inv)
            else:
                fila.update(sistema="Punto de venta", tipo=m["tipo"], detalle=_texto(clientes.get(m["cliente_id"])), de_este_pedido=False,
                            otro_cliente=_texto(clientes.get(m["cliente_id"])), conflicto=not m["cancelado"])
            if fila.get("conflicto"):
                total_conf += 1
            s["movimientos"].append(fila)
        out = []
        for s in series.values():
            s["movimientos"].sort(key=lambda x: (x["fecha"] or "", {"Compras": 0, "Inventario": 1, "Ventas": 2, "Punto de venta": 3}[x["sistema"]]))
            conf = [x for x in s["movimientos"] if x.get("conflicto")]
            out.append({"serie": s["serie"], "articulo": _texto(arts.get(s["articulo_id"])), "movimientos": s["movimientos"],
                        "conflictos": [f"{x['tipo']} {x['folio']}" + (f" del pedido {x['otro_pedido']}" if x.get("otro_pedido") else "")
                                       + (f" · {x['otro_cliente']}" if x.get("otro_cliente") else "") for x in conf],
                        "en_factura": any(x["sistema"] == "Ventas" and x["de_este_pedido"] and x["tipo"] in ("Factura", "Remisión") and not x["cancelado"]
                                          for x in s["movimientos"])})
        out.sort(key=lambda x: (not x["conflictos"], x["articulo"], x["serie"]))
        return {"pedido": folio_ped, "series": out, "conflictos": total_conf}
    finally:
        con.close()
