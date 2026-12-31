"""Pedidos pendientes: cuánto lleva pagado cada uno y si ya tiene orden de compra.

Cómo se calcula (lo mismo que se hace hoy a mano en Microsip):

* **Pedidos:** DOCTOS_VE con TIPO_DOCTO='P' y ESTATUS='P' (pendientes) de la
  sucursal y periodo elegidos. El total con IVA es IMPORTE_NETO + TOTAL_IMPUESTOS
  del encabezado; como en los pedidos Microsip suele dejar el impuesto en 0, si
  viene en 0 se usa IMPORTE_NETO × 1.16 (P370: 76,034.48 × 1.16 = 88,200).
* **Pagos — dos caminos:**
  1. *Punto de Venta:* el cliente deposita / paga en sucursal y se captura un
     ticket de venta con la línea "ANTICIPO" (no cancelado), en cualquier sucursal,
     a nombre del cliente; en las notas adicionales de la línea ponen a qué pedido
     pertenece (ej. "P548", "LIQUIDACION MII24") — con eso va directo a ese pedido,
     aunque el ticket esté a nombre de otro cliente. Si el ticket generó un cargo en
     Cuentas por Cobrar, cuenta lo cobrado a ese cargo (cobros fiscales con CFDI y no
     fiscales de caja); si no, lo cobrado en el ticket (FORMAS_COBRO_DOCTOS) o
     IMPORTE_NETO + TOTAL_IMPUESTOS.
  2. *Cuentas por Cobrar (contabilidad):* se crea un documento con concepto
     "Anticipo…" y se le aplica un cobro. Cuenta lo cobrado a ese anticipo
     (IMPORTES_DOCTOS_CC de cobros no cancelados que acreditan al anticipo). Si el
     anticipo se capturó directamente como crédito, cuenta su propio importe.
     No se cuentan "Aplicación de anticipo" ni devoluciones (no es dinero nuevo).
  3. *Factura cobrada:* si el pedido ya tiene factura y la factura se cobró en Cuentas por Cobrar (factura de
     contado cobrada al facturar, o cobro posterior), ese cobro completa lo que le falte al pedido. No cuenta la
     aplicación de anticipos (el anticipo ya se contó) ni devoluciones / notas de crédito.
* **A qué pedido va cada pago:** si la descripción del pago menciona el folio de
  un pedido del mismo cliente (ej. "ANTICIPO P370"), va primero a ese pedido.
  Si no, cuenta para un pedido si se hizo desde DIAS_ANTES días antes del
  pedido; con varios pedidos del cliente se reparten en orden: primero llenan el
  más antiguo y lo que sobra pasa al siguiente.
* **Factura / remisión:** documentos de Ventas ligados al pedido en
  DOCTOS_VE_LIGAS (pedido → remisión → factura), no cancelados.
* **Fecha de entrega (Datos particulares):** se lee de la tabla de datos
  particulares del pedido (LIBRES_PED_VE, llave DOCTO_VE_ID), de la(s)
  columna(s) cuyo nombre contiene "ENTREGA". Acepta fecha o texto (15/12/2026,
  2026-12-15…); si el texto dice "INMEDIATA" es entrega inmediata.
* **Semáforo de prioridad** (días hábiles lun–vie sin días festivos oficiales):
  🔴 Urgente = entrega inmediata, vencida o a 20 días hábiles o menos (ya
  debería tener orden de compra); 🟡 Próxima = 21 a 30 días hábiles;
  🟢 En tiempo = más de 30; ⚪ Sin fecha. Pedidos ya surtidos / facturados por
  completo no llevan semáforo.
* **Orden de compra:** órdenes de compra (DOCTOS_CM TIPO_DOCTO='O', no
  canceladas) cuya descripción menciona el folio del pedido (P370, AMC203…).
  Se compara serie + número sin ceros a la izquierda: "P370", "p-370" y
  "P00000370" son el mismo.
"""
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import microsip

DIAS_ANTES = 15
DIAS_URGENTE = 20      # días hábiles antes de la entrega en que ya debe existir la orden de compra
DIAS_PROXIMA = 30
_SEMAFORO = {1: "🔴 Urgente", 2: "🟡 Próxima", 3: "🟢 En tiempo", 4: "⚪ Sin fecha", 5: "✔ Surtido", 6: "✔ Entregado"}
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


_FOLIO_OC = re.compile(r"[A-Z]{1,6}\s*[-#]?\s*\d{1,9}")


def tipos_articulos(cur, tabla_det, campo_doc, ids):
    """{doc_id: {"unidades": n, "muebles": n}}: unidades dentales (artículo "UNIDAD DENTAL…") y muebles ("MUEBLE…")
    que trae cada documento (pedido de venta u orden de compra)."""
    out = {}
    for lote in _lotes(ids):
        cur.execute(f"""SELECT d.{campo_doc}, a.NOMBRE, d.UNIDADES FROM {tabla_det} d
                        JOIN ARTICULOS a ON a.ARTICULO_ID = d.ARTICULO_ID
                        WHERE d.{campo_doc} IN ({','.join('?' * len(lote))})
                          AND (UPPER(a.NOMBRE) STARTING WITH 'UNIDAD DENTAL' OR UPPER(a.NOMBRE) STARTING WITH 'MUEBLE')""", tuple(lote))
        for did, nom, uni in cur.fetchall():
            n = _t(nom).upper()
            o = out.setdefault(did, {"unidades": 0, "muebles": 0})
            if n.startswith("UNIDAD DENTAL"):
                o["unidades"] += float(uni or 0)
            elif n.startswith("MUEBLE"):
                o["muebles"] += float(uni or 0)
    return out


def parece_folio_oc(texto) -> bool:
    """El campo FOLIO ORDEN DE COMPRA de los datos particulares trae a veces textos de ejemplo
    ("AQUI NUMERO DE FOLIO") o un proveedor ("JAMEC"): solo cuenta si parece folio (ej. OCM1457)."""
    return bool(_FOLIO_OC.fullmatch(_t(texto).upper()))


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
    cols = _cols(cur, "DOCTOS_VE")
    extra = ", ".join(f"p.{c}" if c in cols else "NULL" for c in ("USUARIO_CREADOR", "FECHA_HORA_CREACION", "USUARIO_ULT_MODIF", "FECHA_HORA_ULT_MODIF"))
    cur.execute(f"""SELECT p.DOCTO_VE_ID, p.FOLIO, p.FECHA, p.CLIENTE_ID, p.IMPORTE_NETO, p.TOTAL_IMPUESTOS, p.DESCRIPCION, p.SUCURSAL_ID,
                           p.ESTATUS, v.NOMBRE, {extra} FROM DOCTOS_VE p LEFT JOIN VENDEDORES v ON v.VENDEDOR_ID = p.VENDEDOR_ID
                    WHERE {' AND '.join(cond)}""", tuple(par))
    out = []
    for did, folio, fecha, cid, neto, imp, desc, suc, est, vend, ucre, fcre, umod, fmod in cur.fetchall():
        neto, imp = float(neto or 0), float(imp or 0)
        out.append({"docto_ve_id": did, "folio": folio_visible(folio), "clave": clave_folio(folio), "fecha": _d(fecha),
                    "cliente_id": cid, "total": round(neto + imp if imp > 0 else neto * IVA, 2), "descripcion": _t(desc),
                    "sucursal_id": suc, "estatus": _EST_PED.get(_t(est), _t(est) or "—"), "vendedor": _t(vend),
                    "creado_por": _t(ucre), "creado_el": _fecha_hora(fcre), "modificado_por": _t(umod), "modificado_el": _fecha_hora(fmod)})
    return out


def _texto(v):
    if isinstance(v, bytes):
        v = v.decode("latin-1", "replace")
    return " ".join(_t(v).replace("\r", " ").replace("\n", " ").split())


_RE_ENTREGA_OBS = re.compile(r"ENTREG|SE LLEV|LLEVO|LLEVÓ|RECOGI|SE DIO|SE LE DIO|PENDIENTE DE ENTREGAR|FALTA", re.I)


def partidas(cur, pedido_ids):
    """{pedido_id: [{clave, nombre, tipo, unidades, surtidas, falta, notas}]} con lo pedido y lo ya surtido
    (UNIDADES_SURT_DEV: lo que ya salió en remisión / factura). tipo: unidad | mueble | tapiceria | piecera | ''."""
    out = {}
    cd = _cols(cur, "DOCTOS_VE_DET")
    surt = "d.UNIDADES_SURT_DEV" if "UNIDADES_SURT_DEV" in cd else "0"
    notas = "d.NOTAS" if "NOTAS" in cd else "NULL"
    pos = "d.POSICION" if "POSICION" in cd else "d.DOCTO_VE_DET_ID"
    for lote in _lotes(pedido_ids):
        cur.execute(f"""SELECT d.DOCTO_VE_ID, d.CLAVE_ARTICULO, a.NOMBRE, d.UNIDADES, {surt}, {notas} FROM DOCTOS_VE_DET d
                        LEFT JOIN ARTICULOS a ON a.ARTICULO_ID = d.ARTICULO_ID
                        WHERE d.DOCTO_VE_ID IN ({','.join('?' * len(lote))}) ORDER BY d.DOCTO_VE_ID, {pos}""", tuple(lote))
        for did, clave, nom, uni, su, nt in cur.fetchall():
            n = _texto(nom)
            u = n.upper()
            tipo = "unidad" if u.startswith("UNIDAD DENTAL") else "mueble" if u.startswith("MUEBLE") else \
                "tapiceria" if u.startswith("TAPI") else "piecera" if u.startswith("PIECER") else ""
            uni, su = float(uni or 0), float(su or 0)
            out.setdefault(did, []).append({"clave": _texto(clave), "nombre": n, "tipo": tipo, "unidades": uni, "surtidas": su,
                                            "falta": round(max(0.0, uni - su), 4), "notas": _texto(nt)})
    return out


_MARCAS = ("CINGOL", "PEYMAR", "JAMEC", "MARK INC", "AIPPO")
# Color dentro del nombre del artículo: JAMEC "…L500 LDP-03 GEM ORCHID", "…JMC-3068 P15 BLACK"; AIPPO "…A001 ASK002 AZUL".
_RE_COLOR_NOMBRE = re.compile(r"\b((?:LDP|ASK)-?\d+\s+[A-Z][A-Z ]*|P\d{1,2}\s+[A-Z][A-Z ]*)$")


_RE_PREFIJO = re.compile(r"^\s*(COLOR|TAPIZ|TAPICERIA|TAPICERÍA|PIECERA)(\s*[:.\-]\s*|\s+)", re.I)


def sin_prefijo(texto):
    """'COLOR: ALMENDRA' → 'ALMENDRA' (para no mostrar 'Color: COLOR: ALMENDRA')."""
    return _RE_PREFIJO.sub("", _t(texto)).strip()


def color_en_nombre(nombre):
    m = _RE_COLOR_NOMBRE.search(_t(nombre).upper())
    return m.group(1).strip() if m and "RETAP" not in _t(nombre).upper() else ""


def color_de_tapiz(l):
    """Color de un artículo de tapiz / piecera: sus notas, o lo que dice el nombre ("TAPIZ CINGOL 605 GRIS" → "605 GRIS"),
    o la clave ("PIE-GRIS" → "GRIS")."""
    if l.get("notas"):
        return sin_prefijo(l["notas"])
    n = re.sub(r"^(TAPIZ|TAPICERIA|PIECERA)\s*", "", _t(l.get("nombre")).upper())
    for m in _MARCAS:
        n = n.replace(m, " ")
    n = " ".join(n.split())
    if n and "VARIOS COLORES" not in n and not n.startswith("P/"):
        return n
    c = _t(l.get("clave")).upper()
    return c.split("-", 1)[1] if "-" in c and c.split("-", 1)[0] in ("PIE", "TA", "TAP") and c.split("-", 1)[1] not in ("PEY",) else ""


def detalle_partidas(lineas):
    """Lo que el módulo muestra de las partidas: color de la unidad, modelo del mueble y si el surtido va incompleto.
    Color de la unidad (en este orden): el que trae el nombre (JAMEC L500 / JMC-3068, AIPPO ASK…), el tapiz que va como
    artículo aparte (CINGOL: "TAPIZ CINGOL 605 GRIS") y las notas del artículo de la unidad."""
    tapices = [l for l in lineas if l["tipo"] == "tapiceria"]
    pieceras = [l for l in lineas if l["tipo"] == "piecera"]
    colores_tapiz = [c for c in (color_de_tapiz(l) for l in tapices) if c]
    unidades, uso_tapiz = [], False
    for l in lineas:
        if l["tipo"] != "unidad":
            continue
        color = color_en_nombre(l["nombre"])
        if not color and colores_tapiz and not any(t.get("notas") for t in tapices):
            color, uso_tapiz = " / ".join(colores_tapiz), True
        if not color:
            color, nota = sin_prefijo(l["notas"]), ""
        else:
            nota = l["notas"]
        unidades.append({"nombre": l["nombre"], "unidades": l["unidades"], "color": color, "nota": nota})
    tap = ([] if uso_tapiz else [f"Tapiz: {c}" for c in colores_tapiz]) + \
        [f"Piecera: {c}" for c in (color_de_tapiz(l) for l in pieceras) if c]
    muebles = [{"nombre": l["nombre"], "unidades": l["unidades"], "modelo": l["notas"]} for l in lineas if l["tipo"] == "mueble"]
    surtidas = [l for l in lineas if l["surtidas"] > 0]
    faltan = [l for l in lineas if l["falta"] > 0]
    return {"unidades_det": unidades, "tapiceria": " · ".join(tap), "muebles_det": muebles,
            "surtido_parcial": bool(surtidas) and bool(faltan),
            "entregado_det": [{"nombre": l["nombre"], "clave": l["clave"], "unidades": l["unidades"], "surtidas": l["surtidas"]} for l in surtidas],
            "faltan_det": [{"nombre": l["nombre"], "clave": l["clave"], "unidades": l["unidades"], "surtidas": l["surtidas"], "falta": l["falta"]} for l in faltan],
            "articulos_total": len(lineas)}


def _cobros_de_cargos(cur, cargo_de):
    """{fuente: total cobrado} sumando los cobros (fiscales o no) que acreditan a cada cargo de CxC.
    `cargo_de`: {cargo_cc_id: fuente}. No cuenta aplicación de anticipos, devoluciones ni notas de crédito."""
    out = {}
    if not cargo_de:
        return out
    ci = _cols(cur, "IMPORTES_DOCTOS_CC")
    imp = "COALESCE(i.IMPORTE, 0) + COALESCE(i.IMPUESTO, 0)" if "IMPUESTO" in ci else "COALESCE(i.IMPORTE, 0)"
    canc_i = " AND COALESCE(i.CANCELADO, 'N') <> 'S'" if "CANCELADO" in ci else ""
    for lote in _lotes(cargo_de):
        cur.execute(f"""SELECT i.DOCTO_CC_ACR_ID, k.NOMBRE, {imp} FROM IMPORTES_DOCTOS_CC i
                        JOIN DOCTOS_CC c ON c.DOCTO_CC_ID = i.DOCTO_CC_ID LEFT JOIN CONCEPTOS_CC k ON k.CONCEPTO_CC_ID = c.CONCEPTO_CC_ID
                        WHERE i.DOCTO_CC_ACR_ID IN ({','.join('?' * len(lote))}) AND i.TIPO_IMPTE = 'R'
                          AND i.DOCTO_CC_ID <> i.DOCTO_CC_ACR_ID AND COALESCE(c.CANCELADO, 'N') <> 'S'{canc_i}""", tuple(lote))
        for acr, concepto, monto in cur.fetchall():
            n = _t(concepto).upper()
            if "ANTICIPO" in n or any(x in n for x in ("DEVOL", "NOTA DE CRED", "CANCEL", "BONIF")):
                continue
            f = cargo_de[acr]
            out[f] = round(out.get(f, 0.0) + float(monto or 0), 2)
    return out


def _pagos(cur, cliente_ids, desde, claves_pedidos=frozenset()):
    """Anticipos en Punto de Venta: tickets de venta (no cancelados) con la línea "ANTICIPO" desde `desde`.
    Se toman los del cliente del pedido y también los de cualquier cliente cuyas notas adicionales (o la
    descripción del ticket) digan a qué pedido pertenecen (ej. "P548", "LIQUIDACION MII24").
    Importe: si el ticket generó un cargo en Cuentas por Cobrar (contado o crédito), lo que se le ha cobrado a ese
    cargo — cobros fiscales (con CFDI) y no fiscales (de caja); si no, lo cobrado en el ticket (FORMAS_COBRO_DOCTOS)."""
    cur.execute("SELECT ARTICULO_ID FROM ARTICULOS WHERE NOMBRE = 'ANTICIPO'")
    arts = [r[0] for r in cur.fetchall()]
    if not arts:
        return []
    cp = _cols(cur, "DOCTOS_PV")
    tipo = " AND p.TIPO_DOCTO = 'V'" if "TIPO_DOCTO" in cp else ""
    desc = "p.DESCRIPCION" if "DESCRIPCION" in cp else "NULL"
    cur.execute(f"""SELECT p.DOCTO_PV_ID, p.CLIENTE_ID, d.NOTAS, {desc} FROM DOCTOS_PV p JOIN DOCTOS_PV_DET d ON d.DOCTO_PV_ID = p.DOCTO_PV_ID
                    WHERE d.ARTICULO_ID IN ({','.join('?' * len(arts))}) AND p.FECHA >= ? AND p.FECHA_HORA_CANCELACION IS NULL
                      AND d.UNIDADES > 0{tipo}""", (*arts, desde))
    tickets = {}
    for did, cli, notas, ds in cur.fetchall():
        claves = claves_en_texto(f"{_texto(notas)} {_texto(ds)}")
        if cli in cliente_ids or claves & claves_pedidos:
            t = tickets.setdefault(did, {"claves": set(), "notas": []})
            t["claves"] |= claves
            if _texto(notas):
                t["notas"].append(_texto(notas))
    pagos = {}
    for lt in _lotes(tickets):
        ph2 = ",".join("?" * len(lt))
        cur.execute(f"""SELECT p.DOCTO_PV_ID, p.FOLIO, p.FECHA, p.CLIENTE_ID, p.IMPORTE_NETO, p.TOTAL_IMPUESTOS,
                               fc.NOMBRE, fcd.IMPORTE
                        FROM DOCTOS_PV p
                        LEFT JOIN FORMAS_COBRO_DOCTOS fcd ON fcd.DOCTO_ID = p.DOCTO_PV_ID AND fcd.NOM_TABLA_DOCTOS = 'DOCTOS_PV'
                        LEFT JOIN FORMAS_COBRO fc ON fc.FORMA_COBRO_ID = fcd.FORMA_COBRO_ID
                        WHERE p.DOCTO_PV_ID IN ({ph2})""", tuple(lt))
        for did, folio, fecha, cid, neto, imp, forma, importe in cur.fetchall():
            x = pagos.setdefault(did, {"id": f"PV{did}", "folio": folio_visible(folio), "fecha": _d(fecha), "cliente_id": cid,
                                       "origen": "Punto de venta", "claves": tickets[did]["claves"], "notas": " · ".join(tickets[did]["notas"]),
                                       "importe": 0.0, "formas": [], "_respaldo": float(neto or 0) + float(imp or 0)})
            if importe is not None:
                x["importe"] += float(importe)
                f = _t(forma) or "Sin especificar"
                if f not in x["formas"]:
                    x["formas"].append(f)
    # Ticket que generó cargo en CxC: cuenta lo cobrado a ese cargo (si es a crédito y no se ha cobrado, no cuenta).
    cobrado = {}
    try:
        if pagos and _cols(cur, "DOCTOS_ENTRE_SIS") >= {"CLAVE_SIS_FTE", "CLAVE_SIS_DEST", "DOCTO_FTE_ID", "DOCTO_DEST_ID"}:
            cargo_de = {}
            for lt in _lotes(pagos):
                cur.execute(f"""SELECT e.DOCTO_FTE_ID, e.DOCTO_DEST_ID FROM DOCTOS_ENTRE_SIS e JOIN DOCTOS_CC c ON c.DOCTO_CC_ID = e.DOCTO_DEST_ID
                                WHERE e.CLAVE_SIS_FTE = 'PV' AND e.CLAVE_SIS_DEST = 'CC' AND c.NATURALEZA_CONCEPTO = 'C'
                                  AND e.DOCTO_FTE_ID IN ({','.join('?' * len(lt))})""", tuple(lt))
                for f, c in cur.fetchall():
                    cargo_de[c] = f
            cobrado = _cobros_de_cargos(cur, cargo_de)
            for f in set(cargo_de.values()):
                cobrado.setdefault(f, 0.0)
    except Exception:
        cobrado = {}
    for did, x in pagos.items():
        respaldo = x.pop("_respaldo")
        if did in cobrado:
            x["importe"] = cobrado[did]
            x["formas"] = x["formas"] + ["cobrado en CxC"]
        else:
            x["importe"] = round(x["importe"] or respaldo, 2)
    return [x for x in pagos.values() if x["importe"] > 0.004]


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
    cv = _cols(cur, "DOCTOS_VE")
    extra = ", ".join(c if c in cv else "NULL" for c in ("METODO_PAGO_SAT", "COND_PAGO_ID"))
    conds = {}
    try:
        cur.execute("SELECT COND_PAGO_ID, NOMBRE FROM CONDICIONES_PAGO")
        conds = {c: {"nombre": _texto(n), "dias": 0} for c, n in cur.fetchall()}
        cur.execute("SELECT COND_PAGO_ID, MAX(DIAS_PLAZO) FROM PLAZOS_COND_PAG GROUP BY COND_PAGO_ID")
        for c, d in cur.fetchall():
            if c in conds:
                conds[c]["dias"] = int(d or 0)
    except Exception:
        pass
    for lote in _lotes({d for _, d in nivel1} | {d for _, d in nivel2}):
        cur.execute(f"""SELECT DOCTO_VE_ID, TIPO_DOCTO, FOLIO, FECHA, ESTATUS, IMPORTE_NETO, TOTAL_IMPUESTOS, {extra} FROM DOCTOS_VE
                        WHERE DOCTO_VE_ID IN ({','.join('?' * len(lote))})""", tuple(lote))
        for did, tipo, folio, fecha, est, neto, imp, metodo, cond in cur.fetchall():
            if _t(tipo) in ("F", "R") and _t(est) != "C":
                c = conds.get(cond) or {}
                fch = _d(fecha)
                docs[did] = {"id": did, "tipo": "Factura" if _t(tipo) == "F" else "Remisión", "folio": folio_visible(folio), "fecha": fch,
                             "total": round(float(neto or 0) + float(imp or 0), 2), "metodo": _t(metodo).upper(),
                             "condicion": c.get("nombre", ""), "dias_credito": c.get("dias", 0),
                             "vence": (fch + timedelta(days=c["dias"])) if fch and c.get("dias") else None}
    hijos = {}
    for f, d in nivel2:
        hijos.setdefault(f, []).append(d)
    for ped, d in nivel1:
        for x in [d, *hijos.get(d, [])]:
            if x in docs and docs[x] not in out.setdefault(ped, []):
                out[ped].append(docs[x])
    return out


def _cobros_facturas(cur, factura_ids):
    """{factura_ve_id: [{id, folio, fecha, importe, concepto}]}: lo cobrado a cada factura en Cuentas por Cobrar
    (factura de contado cobrada al facturar, o cobros posteriores). La factura de Ventas genera un cargo en CxC
    (DOCTOS_ENTRE_SIS VE→CC, TIPO_DOCTO 'C'); los cobros son IMPORTES_DOCTOS_CC tipo 'R' que acreditan a ese cargo.
    No cuenta la aplicación de anticipos (ya se contó el anticipo) ni devoluciones / notas de crédito."""
    out = {}
    if not factura_ids or not (_cols(cur, "DOCTOS_ENTRE_SIS") >= {"CLAVE_SIS_FTE", "CLAVE_SIS_DEST", "DOCTO_FTE_ID", "DOCTO_DEST_ID"}):
        return out
    ce = _cols(cur, "DOCTOS_ENTRE_SIS")
    tipo = " AND TIPO_DOCTO = 'C'" if "TIPO_DOCTO" in ce else ""
    cargo_de = {}
    for lote in _lotes(factura_ids):
        cur.execute(f"""SELECT DOCTO_FTE_ID, DOCTO_DEST_ID FROM DOCTOS_ENTRE_SIS WHERE CLAVE_SIS_FTE = 'VE' AND CLAVE_SIS_DEST = 'CC'{tipo}
                        AND DOCTO_FTE_ID IN ({','.join('?' * len(lote))})""", tuple(lote))
        for f, c in cur.fetchall():
            cargo_de[c] = f
    if not cargo_de:
        return out
    ci = _cols(cur, "IMPORTES_DOCTOS_CC")
    imp = "COALESCE(i.IMPORTE, 0) + COALESCE(i.IMPUESTO, 0)" if "IMPUESTO" in ci else "COALESCE(i.IMPORTE, 0)"
    canc_i = " AND COALESCE(i.CANCELADO, 'N') <> 'S'" if "CANCELADO" in ci else ""
    for lote in _lotes(cargo_de):
        cur.execute(f"""SELECT i.DOCTO_CC_ACR_ID, c.DOCTO_CC_ID, c.FOLIO, c.FECHA, k.NOMBRE, {imp}
                        FROM IMPORTES_DOCTOS_CC i JOIN DOCTOS_CC c ON c.DOCTO_CC_ID = i.DOCTO_CC_ID
                        LEFT JOIN CONCEPTOS_CC k ON k.CONCEPTO_CC_ID = c.CONCEPTO_CC_ID
                        WHERE i.DOCTO_CC_ACR_ID IN ({','.join('?' * len(lote))}) AND i.TIPO_IMPTE = 'R'
                          AND i.DOCTO_CC_ID <> i.DOCTO_CC_ACR_ID AND COALESCE(c.CANCELADO, 'N') <> 'S'{canc_i}""", tuple(lote))
        for acr, cid, folio, fecha, concepto, importe in cur.fetchall():
            n = _t(concepto).upper()
            if float(importe or 0) <= 0:
                continue
            out.setdefault(cargo_de[acr], []).append({"id": f"CC{cid}", "folio": folio_visible(folio), "fecha": _d(fecha),
                                                      "importe": round(float(importe), 2), "concepto": _t(concepto) or "Cobro",
                                                      # anticipo aplicado / nota de crédito: baja el saldo de la factura pero no es dinero nuevo
                                                      "dinero": not ("ANTICIPO" in n or any(x in n for x in ("DEVOL", "NOTA DE CRED", "CANCEL", "BONIF")))})
    return out


def _hoy():
    try:
        return datetime.now(ZoneInfo("America/Mexico_City")).date()
    except Exception:
        return date.today()


def _n_lunes(anio, mes, n):
    d = date(anio, mes, 1)
    d += timedelta(days=(0 - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _festivos(anio):
    """Descanso obligatorio (LFT art. 74), sin el 1 de octubre sexenal."""
    return {date(anio, 1, 1), _n_lunes(anio, 2, 1), _n_lunes(anio, 3, 3), date(anio, 5, 1), date(anio, 9, 16),
            _n_lunes(anio, 11, 3), date(anio, 12, 25)}


def dias_habiles(desde: date, hasta: date) -> int:
    """Días hábiles de `desde` (exclusivo) a `hasta` (inclusivo); negativo si `hasta` ya pasó."""
    if hasta == desde:
        return 0
    signo, a, b = (1, desde, hasta) if hasta > desde else (-1, hasta, desde)
    fest = set()
    for y in range(a.year, b.year + 1):
        fest |= _festivos(y)
    n, d = 0, a
    while d < b:
        d += timedelta(days=1)
        if d.weekday() < 5 and d not in fest:
            n += 1
    return signo * n


_FECHA_TXT = [(re.compile(r"(\d{4})[/.-](\d{1,2})[/.-](\d{1,2})"), "ymd"), (re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})"), "dmy")]
_MESES = {"ENE": 1, "FEB": 2, "MAR": 3, "ABR": 4, "MAY": 5, "JUN": 6, "JUL": 7, "AGO": 8, "SEP": 9, "SET": 9, "OCT": 10,
          "NOV": 11, "DIC": 12, "JAN": 1, "APR": 4, "AUG": 8, "DEC": 12}
_FECHA_MES = re.compile(r"(\d{1,2})\s*[/.\- ]?\s*([A-Z]{3})[A-Z]*\.?\s*[/.\- ]?\s*(\d{2,4})")


def _fecha_de_texto(txt):
    """'15/12/2026', '2026-12-15', '25NOV2026', '25/nov./2026', '25-NOV-26' → date."""
    t = _t(txt).upper()
    m = _FECHA_MES.search(t)
    if m and m.group(2) in _MESES:
        y = int(m.group(3))
        try:
            return date(y + 2000 if y < 100 else y, _MESES[m.group(2)], int(m.group(1)))
        except ValueError:
            pass
    for rx, orden in _FECHA_TXT:
        m = rx.search(t)
        if not m:
            continue
        a, b, c = (int(x) for x in m.groups())
        y, mo, d = (a, b, c) if orden == "ymd" else (c, b, a)
        if y < 100:
            y += 2000
        try:
            return date(y, mo, d)
        except ValueError:
            continue
    return None


def _valor_fecha(v):
    if isinstance(v, (date, datetime)):
        return _d(v)
    return _fecha_de_texto(v) if v not in (None, "") else None


def _norm(txt):
    return re.sub(r"[^A-Z]", "", _t(txt).upper().replace("Ó", "O").replace("Í", "I").replace("É", "E").replace("Á", "A"))


def _clasificar_columna(nombre, descripcion):
    """Qué es cada dato particular del pedido, por su nombre de columna o su etiqueta (RDB$DESCRIPTION).
    Campos de Mark·Inc: (LOG) FECHA ESTIMADA DE ENTREGA = entrega al cliente; (LOG) ENTREGA AL DOCTOR = ya
    se entregó; (COMPRAS) FOLIO ORDEN DE COMPRA / FECHA ORDEN DE COMPRA = OC capturada a mano.
    (COMPRAS) ENTREGA FABRICA es la entrega del proveedor y no se usa para el semáforo."""
    for n in (_norm(descripcion), _norm(nombre)):
        if not n:
            continue
        if "ENTREG" in n and ("DOCTOR" in n or "DR" == n[-2:] or "REAL" in n):
            return "entregado"
        if "ENTREG" in n and ("ESTIMAD" in n or "CLIENT" in n):
            return "entrega"
        if "FOLIO" in n and ("ORDEN" in n or "OC" in n) and "COMPR" in n or n.endswith("FOLIOOC") or "FOLIOORDEN" in n:
            return "folio_oc"
        if "FECHA" in n and "ORDEN" in n and "COMPR" in n or "FECHAORDEN" in n:
            return "fecha_oc"
    return None


def _entregas(cur, pedido_ids):
    """({pedido_id: {fecha, inmediata, texto, entregado, folio_oc, fecha_oc}}, descripción de los campos usados)."""
    out = {}
    if not pedido_ids:
        return out, ""
    cur.execute("""SELECT TRIM(RDB$RELATION_NAME) FROM RDB$RELATION_FIELDS
                   WHERE RDB$RELATION_NAME STARTING WITH 'LIBRES' AND TRIM(RDB$FIELD_NAME) = 'DOCTO_VE_ID'""")
    tablas = [r[0] for r in cur.fetchall()]
    tabla = next((t for t in tablas if t == "LIBRES_PED_VE"), None) or next((t for t in tablas if "PED" in t), None)
    if not tabla:
        return out, ""
    cur.execute("SELECT TRIM(RDB$FIELD_NAME), RDB$DESCRIPTION FROM RDB$RELATION_FIELDS WHERE RDB$RELATION_NAME = ? ORDER BY RDB$FIELD_POSITION",
                (tabla,))
    todas = [(n, _t(d)) for n, d in cur.fetchall() if n != "DOCTO_VE_ID"]
    tipo = {n: _clasificar_columna(n, d) for n, d in todas}
    if "entrega" not in tipo.values():
        # Respaldo: una columna con FECHA + ENTREGA que no sea de fábrica / proveedor / CEDIS.
        for n, d in todas:
            x = _norm(d) + _norm(n)
            if tipo[n] is None and "ENTREG" in x and "FECH" in x and not any(k in x for k in ("FABRIC", "PROVEE", "CEDIS")):
                tipo[n] = "entrega"
                break
    usadas = [n for n, _ in todas if tipo[n]]
    if not todas:
        return out, tabla
    nombres = [n for n, _ in todas]
    etq = {n: d for n, d in todas}
    for lote in _lotes(pedido_ids):
        cur.execute(f"""SELECT DOCTO_VE_ID, {', '.join(f'"{c}"' for c in nombres)} FROM "{tabla}"
                        WHERE DOCTO_VE_ID IN ({','.join('?' * len(lote))})""", tuple(lote))
        for fila in cur.fetchall():
            e = {"fecha": None, "inmediata": False, "texto": "", "entregado": None, "folio_oc": "", "fecha_oc": None,
                 "datos": {(etq.get(c) or c): (_valor_fecha(v).isoformat() if isinstance(v, (date, datetime)) else _texto(v))
                           for c, v in zip(nombres, fila[1:]) if v not in (None, "")}}
            for col, v in zip(nombres, fila[1:]):
                if v is None or v == "":
                    continue
                if isinstance(v, str) and "INMEDIAT" in v.upper():
                    e["inmediata"] = True
                k = tipo[col]
                if k == "entrega":
                    e["fecha"] = e["fecha"] or _valor_fecha(v)
                    if not isinstance(v, (date, datetime)):
                        e["texto"] = _t(v)
                elif k == "entregado":
                    e["entregado"] = _valor_fecha(v) or _t(v)
                elif k == "folio_oc":
                    e["folio_oc"] = _t(v)
                elif k == "fecha_oc":
                    e["fecha_oc"] = _valor_fecha(v)
            out[fila[0]] = e
    etiquetas = {n: d for n, d in todas}
    return out, ", ".join(f"{etiquetas[n] or n} → {tipo[n]}" for n in usadas) or f"{tabla} (sin campos de entrega reconocidos: " \
        + ", ".join(etiquetas[n] or n for n in nombres) + ")"


def _semaforo(p, hoy):
    """Prioridad 1 urgente … 5 surtido / 6 entregado al doctor, días hábiles que faltan y texto de entrega."""
    e = p.get("_entrega") or {}
    fecha, inm = e.get("fecha"), e.get("inmediata")
    dh = dias_habiles(hoy, fecha) if fecha else None
    if inm and not fecha:
        texto = "Inmediata"
    elif fecha:
        texto = fecha.strftime("%d/%m/%Y") + (" (inmediata)" if inm else "")
        texto += f" · vencida hace {-dh} días háb." if dh < 0 else " · hoy" if dh == 0 else f" · {dh} días háb."
    else:
        texto = e.get("texto") or "Sin fecha"
    if e.get("pospuesta"):
        n = len(p.get("posposiciones") or []) or 1
        texto += f" · pospuesta{f' {n} veces' if n > 1 else ''}: {e['pospuesta'].get('motivo', '')}"
    if e.get("entregado"):
        ent = e["entregado"]
        pr = 6
        texto = (fecha.strftime("%d/%m/%Y") + " · " if fecha else "") + "entregado " + (
            ent.strftime("%d/%m/%Y") if isinstance(ent, date) else _t(ent))
    elif p.get("estatus") not in ("Pendiente", "—", ""):
        pr = 5
    elif inm or (dh is not None and dh <= DIAS_URGENTE):
        pr = 1
    elif dh is not None and dh <= DIAS_PROXIMA:
        pr = 2
    elif dh is not None:
        pr = 3
    else:
        pr = 4
    return pr, dh, texto


def _fecha_hora(v):
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M")
    return _t(v)[:16].replace("T", " ") or None


def _ordenes_compra(cur, claves, desde, folios_extra=()):
    """({clave_pedido: [orden, ...]}, {clave_oc: orden}) buscando el folio del pedido en la descripción de la OC.

    Cada orden trae si se mandó por correo al proveedor desde Microsip (DOCTOS_CM.ENVIADO = 'S',
    FECHA_HORA_ENVIO, EMAIL_ENVIO): eso quiere decir que sí se le pidió al proveedor.
    El segundo diccionario sirve para completar las OC que Compras captura en los datos particulares del pedido."""
    out, por_folio = {}, {}
    extra = {clave_folio(f) for f in folios_extra if f}
    if not claves and not extra:
        return out, por_folio
    cols = _cols(cur, "DOCTOS_CM")
    c_env = "c.ENVIADO" if "ENVIADO" in cols else "NULL"
    c_fenv = "c.FECHA_HORA_ENVIO" if "FECHA_HORA_ENVIO" in cols else "NULL"
    c_mail = "c.EMAIL_ENVIO" if "EMAIL_ENVIO" in cols else "NULL"
    c_usr = "c.USUARIO_CREADOR" if "USUARIO_CREADOR" in cols else "NULL"
    cur.execute(f"""SELECT c.DOCTO_CM_ID, c.FOLIO, c.FECHA, c.ESTATUS, c.DESCRIPCION, c.PROVEEDOR_ID, {c_env}, {c_fenv}, {c_mail}, {c_usr}
                    FROM DOCTOS_CM c WHERE c.TIPO_DOCTO = 'O' AND COALESCE(c.ESTATUS, '') <> 'C' AND c.FECHA >= ?""", (desde,))
    filas = cur.fetchall()
    provs = {}
    for _, folio, _, _, desc, prov, *_ in filas:
        if prov and (claves_en_texto(desc) & claves or clave_folio(folio) in extra):
            provs[prov] = None
    for lote in _lotes(provs):
        cur.execute(f"SELECT PROVEEDOR_ID, NOMBRE FROM PROVEEDORES WHERE PROVEEDOR_ID IN ({','.join('?' * len(lote))})", tuple(lote))
        for pid, nom in cur.fetchall():
            provs[pid] = _t(nom)
    for did, folio, fecha, est, desc, prov, env, fenv, mail, usr in filas:
        enviado = _t(env).upper() == "S" or bool(fenv)
        correo = "; ".join(x.strip() for x in _t(mail).replace("\r", " ").replace("\n", " ").split(";") if x.strip())
        oc = {"id": did, "folio": folio_visible(folio), "fecha": _d(fecha), "estatus": _EST_OC.get(_t(est), _t(est) or "—"),
              "proveedor": provs.get(prov) or "", "descripcion": _t(desc), "enviado": enviado,
              "enviado_el": _fecha_hora(fenv) if enviado else None, "correo": correo if enviado else "", "creada_por": _t(usr)}
        k_oc = clave_folio(folio)
        if k_oc in extra:
            por_folio[k_oc] = oc
        for k in claves_en_texto(desc) & claves:
            out.setdefault(k, []).append(dict(oc))
    # OC de mueble (el carpintero): no se manda por correo, así que no cuenta como "sin enviar".
    todas = [*por_folio.values(), *(o for v in out.values() for o in v)]
    try:
        tip = tipos_articulos(cur, "DOCTOS_CM_DET", "DOCTO_CM_ID", {o["id"] for o in todas})
    except Exception:
        tip = {}
    for o in todas:
        o["es_mueble"] = bool((tip.get(o["id"]) or {}).get("muebles"))
        o["tipo"] = "Mueble" if o["es_mueble"] else "Producto"
    return out, por_folio


def _claves_de_pedidos(cur, claves):
    """De las claves que mencionan los pagos (MII170, P1258…), cuáles son pedidos que existen en Microsip."""
    folios = {}
    for k in claves:
        m = _TOKEN.fullmatch(k)
        if not m:
            continue
        serie, num = m.group(1), m.group(2)
        if len(serie) + len(num) <= 9:          # FOLIO es CHAR(9): un parámetro más largo truena la consulta
            folios[serie + num.zfill(9 - len(serie))] = k
    out = set()
    lista = list(folios)
    for i in range(0, len(lista), 400):
        lote = lista[i:i + 400]
        cur.execute(f"SELECT FOLIO FROM DOCTOS_VE WHERE TIPO_DOCTO = 'P' AND COALESCE(ESTATUS, '') <> 'C' AND FOLIO IN ({','.join('?' * len(lote))})",
                    tuple(lote))
        out.update(clave_folio(f) for (f,) in cur.fetchall())
    return out


def reporte(config: dict, sucursal_id: int | None, fecha_inicio: str | None, fecha_fin: str | None, dias_antes: int = DIAS_ANTES,
            solo_pendientes: bool = True, pospuestas: dict | None = None) -> dict:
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
            pagos += _pagos(cur, clientes, desde, {p["clave"] for p in pedidos})
        except Exception as e:
            errores["pagos de punto de venta"] = str(e)[-200:]
        try:
            pagos += _pagos_cxc(cur, clientes, desde)
        except Exception as e:
            errores["anticipos de cuentas por cobrar"] = str(e)[-200:]
        pagos.sort(key=lambda x: (x["fecha"] or date.min, x["id"]))
        campo_entrega = ""
        try:
            ents, campo_entrega = _entregas(cur, {p["docto_ve_id"] for p in pedidos})
            for p in pedidos:
                p["_entrega"] = ents.get(p["docto_ve_id"])
        except Exception as e:
            errores["fecha de entrega"] = str(e)[-200:]
        try:
            facts = _facturacion(cur, {p["docto_ve_id"] for p in pedidos})
        except Exception as e:
            facts, errores["facturas/remisiones"] = {}, str(e)[-200:]
        try:
            cobros_fac = _cobros_facturas(cur, {f["id"] for fx in facts.values() for f in fx if f["tipo"] == "Factura"})
        except Exception as e:
            cobros_fac, errores["cobros de facturas"] = {}, str(e)[-200:]
        try:
            parts = partidas(cur, {p["docto_ve_id"] for p in pedidos})
        except Exception as e:
            parts, errores["artículos surtidos"] = {}, str(e)[-200:]
        try:
            tipos_ped = tipos_articulos(cur, "DOCTOS_VE_DET", "DOCTO_VE_ID", {p["docto_ve_id"] for p in pedidos})
        except Exception as e:
            tipos_ped, errores["unidades/muebles"] = {}, str(e)[-200:]
        try:
            mios = {p["clave"] for p in pedidos}
            otros_pedidos = _claves_de_pedidos(cur, {k for pg in pagos for k in (pg.get("claves") or ()) if k not in mios})
        except Exception as e:
            otros_pedidos, errores["pedidos de otros pagos"] = set(), str(e)[-200:]
        try:
            ocs, ocs_folio = _ordenes_compra(cur, {p["clave"] for p in pedidos if p["clave"]}, desde - timedelta(days=30),
                                             [(p.get("_entrega") or {}).get("folio_oc") for p in pedidos])
        except Exception as e:
            ocs, ocs_folio, errores["ordenes_compra"] = {}, {}, str(e)[-200:]
    finally:
        con.close()

    # Reparto: por cliente, pedidos del más antiguo al más nuevo; cada pago llena el
    # primer pedido que aún no está pagado y que sea de a lo más `dias_antes` días después del pago.
    por_cliente = {}
    for p in sorted(pedidos, key=lambda x: (x["fecha"] or date.min, x["docto_ve_id"])):
        p.update(pagado=0.0, pagos=[], cliente=nombres.get(p["cliente_id"], ""))
        por_cliente.setdefault(p["cliente_id"], []).append(p)
    detalle = []
    por_clave = {}
    for p in pedidos:
        por_clave.setdefault(p["clave"], []).append(p)
    # 1) Primero los pagos que dicen a qué pedido son (notas / descripción), sin importar la fecha: si no, un pago anterior
    #    de otro pedido (de otra sucursal, fuera del reporte) llenaba el pedido y el pago marcado quedaba como saldo a favor.
    # 2) Luego lo que quede, por fecha, al pedido más antiguo sin pagar del cliente; pero un pago que menciona otro pedido
    #    que existe en Microsip (aunque no salga en este reporte) no se reparte a otros pedidos.
    restos = {}
    def _aplicar(pago, p, resto):
        falta = round(p["total"] - p["pagado"], 2)
        if falta <= 0.004:
            return resto
        aplica = min(resto, falta)
        p["pagado"] = round(p["pagado"] + aplica, 2)
        p["pagos"].append(pago["folio"])
        detalle.append({"pedido": p["folio"], "cliente": p["cliente"], "ticket": pago["folio"], "fecha": pago["fecha"],
                        "origen": pago["origen"], "forma": ", ".join(pago["formas"]) or "—", "importe": pago["importe"],
                        "aplicado": round(aplica, 2)})
        return round(resto - aplica, 2)
    for pago in pagos:
        resto = pago["importe"]
        marcados = [p for k in sorted(pago.get("claves", ())) for p in por_clave.get(k, [])
                    if p["cliente_id"] == pago["cliente_id"] or pago["origen"] == "Punto de venta"]
        for p in marcados:
            if resto <= 0.004:
                break
            resto = _aplicar(pago, p, resto)
        restos[pago["id"]] = (resto, marcados)
    for pago in pagos:
        resto, marcados = restos[pago["id"]]
        if resto <= 0.004:
            continue
        de_otro = sorted((pago.get("claves") or set()) & otros_pedidos) if not marcados else []
        if not de_otro:
            for p in por_cliente.get(pago["cliente_id"], []):
                if resto <= 0.004:
                    break
                if p in marcados:
                    continue
                if p["fecha"] and pago["fecha"] and pago["fecha"] < p["fecha"] - timedelta(days=dias_antes):
                    continue
                resto = _aplicar(pago, p, resto)
        if resto > 0.004:
            detalle.append({"pedido": f"De otro pedido ({', '.join(de_otro)})" if de_otro else "Sin pedido (saldo a favor)",
                            "cliente": nombres.get(pago["cliente_id"], ""), "ticket": pago["folio"],
                            "fecha": pago["fecha"], "origen": pago["origen"], "forma": ", ".join(pago["formas"]) or "—",
                            "importe": pago["importe"], "aplicado": round(resto, 2)})

    # Facturas cobradas (contado al facturar o cobro posterior en CxC): lo cobrado completa lo que falte del pedido.
    resto_cobro = {c["id"]: c["importe"] for cs in cobros_fac.values() for c in cs if c.get("dinero")}
    for p in sorted(pedidos, key=lambda x: (x["fecha"] or date.min, x["docto_ve_id"])):
        for f in facts.get(p["docto_ve_id"]) or []:
            for c in [c for c in cobros_fac.get(f["id"], []) if c.get("dinero")]:
                falta = round(p["total"] - p["pagado"], 2)
                aplica = min(resto_cobro.get(c["id"], 0), falta)
                if aplica <= 0.004:
                    continue
                resto_cobro[c["id"]] = round(resto_cobro[c["id"]] - aplica, 2)
                p["pagado"] = round(p["pagado"] + aplica, 2)
                p["pagos"].append(c["folio"])
                detalle.append({"pedido": p["folio"], "cliente": p["cliente"], "ticket": f"Factura {f['folio']}" if c["folio"] == f["folio"] else f"{c['folio']} (factura {f['folio']})",
                                "fecha": c["fecha"], "origen": "Cobro de factura (CxC)", "forma": c["concepto"],
                                "importe": c["importe"], "aplicado": round(aplica, 2)})

    hoy = _hoy()
    pospuestas = pospuestas or {}
    for p in pedidos:
        hist = pospuestas.get(p["docto_ve_id"]) or pospuestas.get(str(p["docto_ve_id"])) or []
        p["posposiciones"] = hist
        if hist:
            e = dict(p.get("_entrega") or {})
            e["fecha_microsip"] = e.get("fecha")
            e["fecha"] = _fecha_de_texto(hist[-1]["fecha_nueva"]) or e.get("fecha")
            e["pospuesta"] = hist[-1]
            p["_entrega"] = e
        p["porcentaje"] = 100.0 if p["total"] <= 0 else min(100.0, round(p["pagado"] * 100 / p["total"], 1))
        p["saldo"] = round(max(0.0, p["total"] - p["pagado"]), 2)
        lista = list(ocs.get(p["clave"]) or [])
        e0 = p.get("_entrega") or {}
        if e0.get("folio_oc") and parece_folio_oc(e0["folio_oc"]) and clave_folio(e0["folio_oc"]) not in {clave_folio(o["folio"]) for o in lista}:
            en_ms = ocs_folio.get(clave_folio(e0["folio_oc"]))
            if en_ms:
                lista.append({**en_ms, "fecha": en_ms.get("fecha") or e0.get("fecha_oc"),
                              "descripcion": "Folio capturado por Compras en los datos particulares del pedido"})
            else:
                lista.append({"folio": folio_visible(e0["folio_oc"]), "fecha": e0.get("fecha_oc"), "estatus": "Datos particulares",
                              "proveedor": "", "descripcion": "Folio capturado por Compras en los datos particulares del pedido (no se encontró en Microsip)",
                              "enviado": False, "enviado_el": None, "correo": "", "creada_por": ""})
        p["ordenes_compra"] = lista
        tp = tipos_ped.get(p["docto_ve_id"]) or {}
        p["unidades"], p["muebles"] = tp.get("unidades", 0), tp.get("muebles", 0)
        p["tipo_pedido"] = " + ".join(t for t, n in (("🦷 Unidad dental", p["unidades"]), ("🪑 Mueble", p["muebles"])) if n)
        p["oc"] = ", ".join(f"{o['folio']} ({'Mueble · ' if o.get('es_mueble') else ''}{o['estatus']})" for o in lista) if lista else "Sin OC"
        p["tiene_oc"] = bool(lista)
        normales = [o for o in lista if not o.get("es_mueble")]
        oc_mueble = [o for o in lista if o.get("es_mueble")]
        env = [o for o in normales if o.get("enviado")]
        p["oc_enviada"] = bool(env)
        p["oc_solo_mueble"] = bool(oc_mueble) and not normales
        p["oc_mueble"] = ", ".join(o["folio"] for o in oc_mueble)
        base = ("✉ Pedida al proveedor: " + ", ".join(f"{o['folio']} el {o['enviado_el'] or ''}".strip() for o in env)) if env else (
            "⚠ OC sin enviar por correo al proveedor" if normales else ("" if oc_mueble else "Sin OC"))
        p["oc_envio"] = " · ".join(t for t in (base, f"🪑 OC de mueble {p['oc_mueble']} (no se envía por correo)" if oc_mueble else "") if t)
        fx = facts.get(p["docto_ve_id"]) or []
        for f in fx:
            if f["tipo"] != "Factura" or "pago_estado" in f:
                continue
            cs = cobros_fac.get(f["id"], [])
            f["cobrado"] = round(sum(c["importe"] for c in cs), 2)
            f["saldo"] = round(max(0.0, f["total"] - f["cobrado"]), 2)
            credito = f["dias_credito"] > 0 or "CREDIT" in f["condicion"].upper()
            f["metodo"] = f["metodo"] or ("PPD" if credito else "PUE")
            pagada_al_momento = f["metodo"] == "PUE" and f["saldo"] <= 0.5 and any(c["fecha"] == f["fecha"] for c in cs)
            if f["saldo"] <= 0.5:
                f["pago_estado"] = "Pagada al momento (PUE)" if pagada_al_momento else "Pagada"
                f["pago_nivel"] = "ok"
            elif f["vence"] and f["vence"] < hoy:
                f["pago_estado"] = f"{f['metodo']} · crédito vencido hace {(hoy - f['vence']).days} días (venció {f['vence'].strftime('%d/%m/%Y')})"
                f["pago_nivel"] = "mal"
            elif f["vence"]:
                f["pago_estado"] = f"{f['metodo']} · a crédito, vence {f['vence'].strftime('%d/%m/%Y')}"
                f["pago_nivel"] = "warn"
            else:
                f["pago_estado"] = f"{f['metodo']} · pendiente de cobro"
                f["pago_nivel"] = "warn"
        p["facturas"] = fx
        p["pago_factura"] = " · ".join(f"{f['folio']}: {f['pago_estado']}" for f in fx if f.get("pago_estado"))
        p["tiene_factura"] = any(f["tipo"] == "Factura" for f in fx)
        p["tiene_remision"] = any(f["tipo"] == "Remisión" for f in fx)
        p["facturacion"] = ", ".join(f"{f['tipo']} {f['folio']}" for f in fx) if fx else "Sin factura ni remisión"
        e = p.pop("_entrega", None) or {}
        p["partidas"] = parts.get(p["docto_ve_id"]) or []
        p.update(detalle_partidas(p["partidas"]))
        p["datos_particulares"] = e.get("datos") or {}
        obs = _texto(p.get("descripcion"))
        p["observaciones"] = obs
        p["obs_entrega"] = obs if obs and _RE_ENTREGA_OBS.search(obs) else ""
        p["fecha_entrega"] = e.get("fecha")
        p["fecha_entrega_microsip"] = e.get("fecha_microsip", e.get("fecha"))
        p["pospuesta"] = bool(e.get("pospuesta"))
        p["entrega_inmediata"] = bool(e.get("inmediata"))
        p["prioridad"], p["dias_habiles"], p["entrega"] = _semaforo({**p, "_entrega": e}, hoy)
        p["semaforo"] = _SEMAFORO[p["prioridad"]]
        p["urgente_sin_oc"] = p["prioridad"] == 1 and not p["tiene_oc"]
    pedidos.sort(key=lambda x: (x["fecha"] or date.min, x["docto_ve_id"]), reverse=True)
    detalle.sort(key=lambda x: (x["fecha"] or date.min), reverse=True)
    return {"pedidos": pedidos, "pagos": detalle, "errores": errores, "campo_entrega": campo_entrega}
