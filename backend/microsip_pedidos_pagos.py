"""Pedidos pendientes: cuánto lleva pagado cada uno y si ya tiene orden de compra.

Cómo se calcula (lo mismo que se hace hoy a mano en Microsip):

* **Pedidos:** DOCTOS_VE con TIPO_DOCTO='P' y ESTATUS='P' (pendientes) de la
  sucursal y periodo elegidos. El total con IVA es IMPORTE_NETO + TOTAL_IMPUESTOS
  del encabezado; como en los pedidos Microsip suele dejar el impuesto en 0, si
  viene en 0 se usa IMPORTE_NETO × 1.16 (P370: 76,034.48 × 1.16 = 88,200).
* **Pagos — dos caminos:**
  1. *Punto de Venta:* el cliente deposita / paga en sucursal y se captura un
     ticket con la línea "ANTICIPO" (no cancelado), en cualquier sucursal. El
     importe es lo cobrado en el ticket (FORMAS_COBRO_DOCTOS) o, si no tiene
     forma de cobro, IMPORTE_NETO + TOTAL_IMPUESTOS.
  2. *Cuentas por Cobrar (contabilidad):* se crea un documento con concepto
     "Anticipo…" y se le aplica un cobro. Cuenta lo cobrado a ese anticipo
     (IMPORTES_DOCTOS_CC de cobros no cancelados que acreditan al anticipo). Si el
     anticipo se capturó directamente como crédito, cuenta su propio importe.
     No se cuentan "Aplicación de anticipo" ni devoluciones (no es dinero nuevo).
* **A qué pedido va cada pago:** si la descripción del pago menciona el folio de
  un pedido del mismo cliente (ej. "ANTICIPO P370"), va primero a ese pedido.
  Si no, cuenta para un pedido si se hizo desde DIAS_ANTES días antes del
  pedido; con varios pedidos del cliente se reparten en orden: primero llenan el
  más antiguo y lo que sobra pasa al siguiente.
* **Factura / remisión:** documentos de Ventas ligados al pedido en
  DOCTOS_VE_LIGAS (pedido → remisión → factura), no cancelados.
* **Orden de compra:** órdenes de compra (DOCTOS_CM TIPO_DOCTO='O', no
  canceladas) cuya descripción menciona el folio del pedido (P370, AMC203…).
  Se compara serie + número sin ceros a la izquierda: "P370", "p-370" y
  "P00000370" son el mismo.
"""
import re
from datetime import date, datetime, timedelta

import microsip

DIAS_ANTES = 15
IVA = 1.16
_LOTE = 400
_EST_PED = {"P": "Pendiente", "F": "Facturado", "R": "Remisionado", "S": "Surtido", "C": "Cancelado"}
_EST_OC = {"P": "Pendiente", "N": "Parcial", "R": "Recibida", "S": "Recibida", "T": "Cerrada", "C": "Cancelada"}
_TOKEN = re.compile(r"([A-Z]{1,5})\s*[-#]?\s*0*(\d{1,9})")


def _t(v):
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


def clave_folio(folio: str) -> str | None:
    """'P00000370' / 'P370' / 'p-370' → 'P370'."""
    m = _TOKEN.fullmatch(_t(folio).upper().replace(" ", ""))
    return f"{m.group(1)}{int(m.group(2))}" if m else (_t(folio).upper() or None)


def claves_en_texto(texto: str) -> set:
    return {f"{a}{int(n)}" for a, n in _TOKEN.findall(_t(texto).upper())}


def folio_visible(folio: str) -> str:
    return clave_folio(folio) or _t(folio)


def _cols(cur, tabla):
    cur.execute("SELECT TRIM(RDB$FIELD_NAME) FROM RDB$RELATION_FIELDS WHERE RDB$RELATION_NAME = ?", (tabla,))
    return {r[0] for r in cur.fetchall()}


def _lotes(ids):
    ids = sorted(ids)
    for i in range(0, len(ids), _LOTE):
        yield ids[i:i + _LOTE]


def _pedidos(cur, sucursal_id, ini, fin, solo_pendientes=True):
    cond, par = ["p.TIPO_DOCTO = 'P'", "p.ESTATUS = 'P'" if solo_pendientes else "COALESCE(p.ESTATUS, '') <> 'C'"], []
    if sucursal_id:
        cond.append("p.SUCURSAL_ID = ?")
        par.append(sucursal_id)
    if ini:
        cond.append("p.FECHA >= ?")
        par.append(ini)
    if fin:
        cond.append("p.FECHA < ?")
        par.append(fin)
    cur.execute(f"""SELECT p.DOCTO_VE_ID, p.FOLIO, p.FECHA, p.CLIENTE_ID, p.IMPORTE_NETO, p.TOTAL_IMPUESTOS, p.DESCRIPCION, p.SUCURSAL_ID,
                           p.ESTATUS FROM DOCTOS_VE p WHERE {' AND '.join(cond)}""", tuple(par))
    out = []
    for did, folio, fecha, cid, neto, imp, desc, suc, est in cur.fetchall():
        neto, imp = float(neto or 0), float(imp or 0)
        out.append({"docto_ve_id": did, "folio": folio_visible(folio), "clave": clave_folio(folio), "fecha": _d(fecha),
                    "cliente_id": cid, "total": round(neto + imp if imp > 0 else neto * IVA, 2), "descripcion": _t(desc),
                    "sucursal_id": suc, "estatus": _EST_PED.get(_t(est), _t(est) or "—")})
    return out


def _pagos(cur, cliente_ids, desde):
    """Anticipos en Punto de Venta de esos clientes desde `desde`."""
    pagos = {}
    for lote in _lotes(cliente_ids):
        ph = ",".join("?" * len(lote))
        cur.execute(f"""SELECT DISTINCT p.DOCTO_PV_ID FROM DOCTOS_PV p
                        JOIN DOCTOS_PV_DET d ON d.DOCTO_PV_ID = p.DOCTO_PV_ID
                        JOIN ARTICULOS a ON a.ARTICULO_ID = d.ARTICULO_ID
                        WHERE p.CLIENTE_ID IN ({ph}) AND p.FECHA >= ? AND p.FECHA_HORA_CANCELACION IS NULL
                          AND a.NOMBRE = 'ANTICIPO' AND d.UNIDADES > 0""", (*lote, desde))
        ids = [r[0] for r in cur.fetchall()]
        for lt in _lotes(ids):
            ph2 = ",".join("?" * len(lt))
            cur.execute(f"""SELECT p.DOCTO_PV_ID, p.FOLIO, p.FECHA, p.CLIENTE_ID, p.IMPORTE_NETO, p.TOTAL_IMPUESTOS,
                                   fc.NOMBRE, fcd.IMPORTE
                            FROM DOCTOS_PV p
                            LEFT JOIN FORMAS_COBRO_DOCTOS fcd ON fcd.DOCTO_ID = p.DOCTO_PV_ID AND fcd.NOM_TABLA_DOCTOS = 'DOCTOS_PV'
                            LEFT JOIN FORMAS_COBRO fc ON fc.FORMA_COBRO_ID = fcd.FORMA_COBRO_ID
                            WHERE p.DOCTO_PV_ID IN ({ph2})""", tuple(lt))
            for did, folio, fecha, cid, neto, imp, forma, importe in cur.fetchall():
                x = pagos.setdefault(did, {"id": f"PV{did}", "folio": folio_visible(folio), "fecha": _d(fecha), "cliente_id": cid,
                                           "origen": "Punto de venta", "claves": set(),
                                           "importe": 0.0, "formas": [], "_respaldo": float(neto or 0) + float(imp or 0)})
                if importe is not None:
                    x["importe"] += float(importe)
                    f = _t(forma) or "Sin especificar"
                    if f not in x["formas"]:
                        x["formas"].append(f)
    for x in pagos.values():
        respaldo = x.pop("_respaldo")
        x["importe"] = round(x["importe"] or respaldo, 2)
    return list(pagos.values())


_NO_ANTICIPO = ("APLIC", "DEVOL", "CANCEL", "NOTA DE CRED")


def _pagos_cxc(cur, cliente_ids, desde):
    """Anticipos capturados en Cuentas por Cobrar (contabilidad) y lo que se les ha cobrado."""
    if not cliente_ids:
        return []
    cd, ci, cc = _cols(cur, "DOCTOS_CC"), _cols(cur, "IMPORTES_DOCTOS_CC"), _cols(cur, "CONCEPTOS_CC")
    if not ({"DOCTO_CC_ID", "CONCEPTO_CC_ID", "FOLIO", "FECHA", "CLIENTE_ID"} <= cd and {"DOCTO_CC_ID", "IMPORTE"} <= ci
            and {"CONCEPTO_CC_ID", "NOMBRE"} <= cc):
        return []
    nat_c = "NATURALEZA" if "NATURALEZA" in cc else "NULL"
    cur.execute(f"SELECT CONCEPTO_CC_ID, NOMBRE, {nat_c} FROM CONCEPTOS_CC")
    conceptos = {}
    for cid, nom, nat in cur.fetchall():
        n = _t(nom).upper()
        if "ANTICIPO" in n and not any(x in n for x in _NO_ANTICIPO):
            conceptos[cid] = (_t(nom), _t(nat).upper())
    if not conceptos:
        return []
    desc = "d.DESCRIPCION" if "DESCRIPCION" in cd else "''"
    nat_d = "d.NATURALEZA_CONCEPTO" if "NATURALEZA_CONCEPTO" in cd else "NULL"
    canc_d = " AND COALESCE(d.CANCELADO, 'N') <> 'S'" if "CANCELADO" in cd else ""
    canc_i = " AND COALESCE(i.CANCELADO, 'N') <> 'S'" if "CANCELADO" in ci else ""
    canc_c = " AND COALESCE(c.CANCELADO, 'N') <> 'S'" if "CANCELADO" in cd else ""
    imp = "COALESCE(i.IMPORTE, 0) + COALESCE(i.IMPUESTO, 0)" if "IMPUESTO" in ci else "COALESCE(i.IMPORTE, 0)"
    tipo_r = " AND i.TIPO_IMPTE = 'R'" if "TIPO_IMPTE" in ci else ""
    anticipos = {}
    cids = list(conceptos)
    for lote in _lotes(cliente_ids):
        cur.execute(f"""SELECT d.DOCTO_CC_ID, d.FOLIO, d.FECHA, d.CLIENTE_ID, d.CONCEPTO_CC_ID, {nat_d}, {desc}
                        FROM DOCTOS_CC d WHERE d.CONCEPTO_CC_ID IN ({','.join('?' * len(cids))})
                          AND d.CLIENTE_ID IN ({','.join('?' * len(lote))}) AND d.FECHA >= ?{canc_d}""", (*cids, *lote, desde))
        for did, folio, fecha, cli, con, nat, ds in cur.fetchall():
            nom, nat_con = conceptos[con]
            anticipos[did] = {"folio": folio_visible(folio), "fecha": _d(fecha), "cliente_id": cli, "concepto": nom,
                              "naturaleza": _t(nat).upper() or nat_con, "descripcion": _t(ds)}
    if not anticipos:
        return []
    pagos = []
    cargos = [k for k, a in anticipos.items() if a["naturaleza"] != "R"]
    creditos = [k for k, a in anticipos.items() if a["naturaleza"] == "R"]
    cubiertos = set()
    # a) Anticipo como cargo + cobro: cuenta cada cobro aplicado al anticipo.
    if cargos and "DOCTO_CC_ACR_ID" in ci:
        for lote in _lotes(cargos):
            cur.execute(f"""SELECT i.DOCTO_CC_ACR_ID, c.DOCTO_CC_ID, c.FOLIO, c.FECHA, {imp}, {desc.replace('d.', 'c.')}
                            FROM IMPORTES_DOCTOS_CC i JOIN DOCTOS_CC c ON c.DOCTO_CC_ID = i.DOCTO_CC_ID
                            WHERE i.DOCTO_CC_ACR_ID IN ({','.join('?' * len(lote))}) AND i.DOCTO_CC_ID <> i.DOCTO_CC_ACR_ID{tipo_r}{canc_i}{canc_c}""",
                        tuple(lote))
            for acr, cob_id, cob_folio, cob_fecha, monto, cob_desc in cur.fetchall():
                a = anticipos[acr]
                cubiertos.add(cob_id)
                if float(monto or 0) <= 0.004:
                    continue
                pagos.append({"id": f"CC{cob_id}-{acr}", "folio": f"{folio_visible(cob_folio)} (anticipo {a['folio']})",
                              "fecha": _d(cob_fecha) or a["fecha"], "cliente_id": a["cliente_id"], "origen": "Cuentas por cobrar",
                              "importe": round(float(monto), 2), "formas": [a["concepto"]],
                              "claves": claves_en_texto(f"{a['descripcion']} {_t(cob_desc)}")})
    # b) Anticipo capturado directo como crédito: cuenta su importe.
    creditos = [k for k in creditos if k not in cubiertos]
    for lote in _lotes(creditos):
        cur.execute(f"""SELECT i.DOCTO_CC_ID, SUM({imp}) FROM IMPORTES_DOCTOS_CC i
                        WHERE i.DOCTO_CC_ID IN ({','.join('?' * len(lote))}){canc_i} GROUP BY i.DOCTO_CC_ID""", tuple(lote))
        for did, monto in cur.fetchall():
            a = anticipos[did]
            if float(monto or 0) <= 0.004:
                continue
            pagos.append({"id": f"CC{did}", "folio": a["folio"], "fecha": a["fecha"], "cliente_id": a["cliente_id"],
                          "origen": "Cuentas por cobrar", "importe": round(float(monto), 2), "formas": [a["concepto"]],
                          "claves": claves_en_texto(a["descripcion"])})
    return pagos


def _facturacion(cur, pedido_ids):
    """{pedido_id: [{tipo, folio, fecha, total}]} con remisiones y facturas ligadas al pedido."""
    out = {}
    if not pedido_ids or not (_cols(cur, "DOCTOS_VE_LIGAS") >= {"DOCTO_VE_FTE_ID", "DOCTO_VE_DEST_ID"}):
        return out

    def ligas(ids):
        r = []
        for lote in _lotes(ids):
            cur.execute(f"SELECT DOCTO_VE_FTE_ID, DOCTO_VE_DEST_ID FROM DOCTOS_VE_LIGAS WHERE DOCTO_VE_FTE_ID IN ({','.join('?' * len(lote))})",
                        tuple(lote))
            r += cur.fetchall()
        return r

    nivel1 = ligas(pedido_ids)
    nivel2 = ligas({d for _, d in nivel1})
    docs = {}
    for lote in _lotes({d for _, d in nivel1} | {d for _, d in nivel2}):
        cur.execute(f"""SELECT DOCTO_VE_ID, TIPO_DOCTO, FOLIO, FECHA, ESTATUS, IMPORTE_NETO, TOTAL_IMPUESTOS FROM DOCTOS_VE
                        WHERE DOCTO_VE_ID IN ({','.join('?' * len(lote))})""", tuple(lote))
        for did, tipo, folio, fecha, est, neto, imp in cur.fetchall():
            if _t(tipo) in ("F", "R") and _t(est) != "C":
                docs[did] = {"tipo": "Factura" if _t(tipo) == "F" else "Remisión", "folio": folio_visible(folio), "fecha": _d(fecha),
                             "total": round(float(neto or 0) + float(imp or 0), 2)}
    hijos = {}
    for f, d in nivel2:
        hijos.setdefault(f, []).append(d)
    for ped, d in nivel1:
        for x in [d, *hijos.get(d, [])]:
            if x in docs and docs[x] not in out.setdefault(ped, []):
                out[ped].append(docs[x])
    return out


def _ordenes_compra(cur, claves, desde):
    """{clave_pedido: [orden, ...]} buscando el folio del pedido en la descripción de la OC."""
    out = {}
    if not claves:
        return out
    cur.execute("""SELECT c.DOCTO_CM_ID, c.FOLIO, c.FECHA, c.ESTATUS, c.DESCRIPCION, c.PROVEEDOR_ID
                   FROM DOCTOS_CM c WHERE c.TIPO_DOCTO = 'O' AND COALESCE(c.ESTATUS, '') <> 'C' AND c.FECHA >= ?""", (desde,))
    filas = cur.fetchall()
    provs = {}
    for _, _, _, _, desc, prov in filas:
        if prov and claves_en_texto(desc) & claves:
            provs[prov] = None
    for lote in _lotes(provs):
        cur.execute(f"SELECT PROVEEDOR_ID, NOMBRE FROM PROVEEDORES WHERE PROVEEDOR_ID IN ({','.join('?' * len(lote))})", tuple(lote))
        for pid, nom in cur.fetchall():
            provs[pid] = _t(nom)
    for did, folio, fecha, est, desc, prov in filas:
        for k in claves_en_texto(desc) & claves:
            out.setdefault(k, []).append({"folio": folio_visible(folio), "fecha": _d(fecha), "estatus": _EST_OC.get(_t(est), _t(est) or "—"),
                                          "proveedor": provs.get(prov) or "", "descripcion": _t(desc)})
    return out


def reporte(config: dict, sucursal_id: int | None, fecha_inicio: str | None, fecha_fin: str | None, dias_antes: int = DIAS_ANTES,
            solo_pendientes: bool = True) -> dict:
    con = microsip._conectar(config)
    try:
        cur = con.cursor()
        pedidos = _pedidos(cur, sucursal_id, fecha_inicio, fecha_fin, solo_pendientes)
        if not pedidos:
            return {"pedidos": [], "pagos": [], "errores": {}}
        errores = {}
        clientes = {p["cliente_id"] for p in pedidos if p["cliente_id"]}
        nombres = {}
        for lote in _lotes(clientes):
            cur.execute(f"SELECT CLIENTE_ID, NOMBRE FROM CLIENTES WHERE CLIENTE_ID IN ({','.join('?' * len(lote))})", tuple(lote))
            nombres.update({cid: _t(n) for cid, n in cur.fetchall()})
        primero = min(p["fecha"] for p in pedidos if p["fecha"]) if any(p["fecha"] for p in pedidos) else date.today()
        desde = primero - timedelta(days=dias_antes)
        pagos = []
        try:
            pagos += _pagos(cur, clientes, desde)
        except Exception as e:
            errores["pagos de punto de venta"] = str(e)[-200:]
        try:
            pagos += _pagos_cxc(cur, clientes, desde)
        except Exception as e:
            errores["anticipos de cuentas por cobrar"] = str(e)[-200:]
        pagos.sort(key=lambda x: (x["fecha"] or date.min, x["id"]))
        try:
            facts = _facturacion(cur, {p["docto_ve_id"] for p in pedidos})
        except Exception as e:
            facts, errores["facturas/remisiones"] = {}, str(e)[-200:]
        try:
            ocs = _ordenes_compra(cur, {p["clave"] for p in pedidos if p["clave"]}, desde - timedelta(days=30))
        except Exception as e:
            ocs, errores["ordenes_compra"] = {}, str(e)[-200:]
    finally:
        con.close()

    # Reparto: por cliente, pedidos del más antiguo al más nuevo; cada pago llena el
    # primer pedido que aún no está pagado y que sea de a lo más `dias_antes` días después del pago.
    por_cliente = {}
    for p in sorted(pedidos, key=lambda x: (x["fecha"] or date.min, x["docto_ve_id"])):
        p.update(pagado=0.0, pagos=[], cliente=nombres.get(p["cliente_id"], ""))
        por_cliente.setdefault(p["cliente_id"], []).append(p)
    detalle = []
    for pago in pagos:
        resto = pago["importe"]
        lista = por_cliente.get(pago["cliente_id"], [])
        marcados = [p for p in lista if p["clave"] in pago.get("claves", ())]
        orden = marcados + [p for p in lista if p not in marcados]
        for p in orden:
            if resto <= 0.004:
                break
            if p not in marcados and p["fecha"] and pago["fecha"] and pago["fecha"] < p["fecha"] - timedelta(days=dias_antes):
                continue
            falta = round(p["total"] - p["pagado"], 2)
            if falta <= 0.004:
                continue
            aplica = min(resto, falta)
            p["pagado"] = round(p["pagado"] + aplica, 2)
            p["pagos"].append(pago["folio"])
            resto = round(resto - aplica, 2)
            detalle.append({"pedido": p["folio"], "cliente": p["cliente"], "ticket": pago["folio"], "fecha": pago["fecha"],
                            "origen": pago["origen"], "forma": ", ".join(pago["formas"]) or "—", "importe": pago["importe"],
                            "aplicado": round(aplica, 2)})
        if resto > 0.004:
            detalle.append({"pedido": "Sin pedido (saldo a favor)", "cliente": nombres.get(pago["cliente_id"], ""), "ticket": pago["folio"],
                            "fecha": pago["fecha"], "origen": pago["origen"], "forma": ", ".join(pago["formas"]) or "—",
                            "importe": pago["importe"], "aplicado": round(resto, 2)})

    for p in pedidos:
        p["porcentaje"] = 100.0 if p["total"] <= 0 else min(100.0, round(p["pagado"] * 100 / p["total"], 1))
        p["saldo"] = round(max(0.0, p["total"] - p["pagado"]), 2)
        lista = ocs.get(p["clave"]) or []
        p["ordenes_compra"] = lista
        p["oc"] = ", ".join(f"{o['folio']} ({o['estatus']})" for o in lista) if lista else "Sin OC"
        p["tiene_oc"] = bool(lista)
        fx = facts.get(p["docto_ve_id"]) or []
        p["facturas"] = fx
        p["tiene_factura"] = any(f["tipo"] == "Factura" for f in fx)
        p["tiene_remision"] = any(f["tipo"] == "Remisión" for f in fx)
        p["facturacion"] = ", ".join(f"{f['tipo']} {f['folio']}" for f in fx) if fx else "Sin factura ni remisión"
    pedidos.sort(key=lambda x: (x["fecha"] or date.min, x["docto_ve_id"]), reverse=True)
    detalle.sort(key=lambda x: (x["fecha"] or date.min), reverse=True)
    return {"pedidos": pedidos, "pagos": detalle, "errores": errores}
