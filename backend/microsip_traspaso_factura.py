"""Traspaso → factura en Microsip (Ventas), SIN timbrar.

Pedido de David (30 dic 2026): hoy, para facturar a Peymar lo que llegó en un traspaso (ej. CDS008246, 1,000 motores
RD-398A de CEDIS a Corporativo), en Microsip se captura la factura a mano y se teclean las series una por una
(FVC000961 llevaba 1,401 de 2,000). Aquí se escribe el folio del traspaso, se elige el cliente y el precio, y se crea la
factura con los mismos artículos, cantidades y TODAS sus series/lotes. No se certifica (CFDI_CERTIFICADO = 'N'):
se timbra después en Microsip como siempre.

Cómo se escribe sin romper Microsip (igual que microsip_escritura.py y microsip_paquete_piezas.py):
- Todo en UNA transacción; si algo falla, no queda nada.
- Encabezado copiado de la última factura de esa sucursal a ese cliente (o de esa sucursal): lugar de expedición,
  moneda, tipo de descuento, impuesto incluido, CFD, uso de CFDI, condición de pago, vendedor…
- Folio con FOLIOS_VENTAS (serie + consecutivo de esa sucursal, ej. FVC).
- Renglones y series (DESGLOSE_EN_DISCRETOS_VE) se insertan con la factura SIN aplicar y al final se marca
  APLICADO = 'S' (lo que hace Microsip al guardar). Antes se revisa que cada serie/lote esté en el almacén destino.
- Después se revisa que Microsip haya generado la salida de inventario (DOCTOS_ENTRE_SIS → IN) con todas las series y
  que las series hayan salido del almacén. Si no, se deshace todo y se avisa.
- probar=True hace exactamente lo mismo y al final deshace todo (ROLLBACK).
"""
import re

import fdb

import microsip_escritura as esc

ErrorMicrosip = esc.ErrorMicrosip
_LOTE = 400  # ids por consulta IN (...)
_BLOQUE = 20  # inserts por EXECUTE BLOCK (Firebird admite máx. 256 contextos contando los triggers)


def _t(v):
    if isinstance(v, bytes):
        v = v.decode("latin-1", "replace")
    return " ".join(str(v or "").split())


def _f(v):
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _iso(v):
    return v.isoformat()[:10] if hasattr(v, "isoformat") else (_t(v)[:10] or None)


def _partes(lista, n=_LOTE):
    lista = list(lista)
    for i in range(0, len(lista), n):
        yield lista[i:i + n]


def _uno(cur, sql, args=()):
    """Consulta en un cursor nuevo (fdb falla al reusar un cursor con la misma consulta: 'reclose a closed cursor')."""
    c = cur.connection.cursor()
    try:
        c.execute(sql, args)
        return c.fetchone()
    finally:
        _cerrar(c)


def _todos(cur, sql, args=()):
    c = cur.connection.cursor()
    try:
        c.execute(sql, args)
        return c.fetchall()
    finally:
        _cerrar(c)


def variantes_folio(folio):
    """'CDS8246' / 'cds-008246' → ['CDS8246', 'CDS008246', …] (Microsip guarda la serie + ceros a 9)."""
    f = re.sub(r"[\s\-#]", "", _t(folio).upper())
    out = [f] if f else []
    m = re.fullmatch(r"([A-Z]*)0*(\d+)", f)
    if m:
        serie, num = m.group(1), m.group(2)
        for largo in (9, 10, 8, 7, 6):
            if largo > len(serie):
                out.append(serie + num.zfill(largo - len(serie)))
        out.append(serie + num)
    # FOLIO es CHAR(9) en Microsip: un parámetro más largo truena la consulta ("string truncation")
    return [x for x in dict.fromkeys(out) if len(x) <= 9]


def _cerrar(c):
    try:
        c.close()
    except Exception:
        pass


def _nombre(cur, tabla, col_id, valor):
    try:
        r = _uno(cur, f"SELECT NOMBRE FROM {tabla} WHERE {col_id} = ?", (valor,))
        return _t(r[0]) if r else None
    except fdb.DatabaseError:
        return None


def _pct_iva(cur, articulo_id):
    try:
        r = _uno(cur, """SELECT MAX(i.PCTJE_IMPUESTO) FROM IMPUESTOS_ARTICULOS ia JOIN IMPUESTOS i ON i.IMPUESTO_ID = ia.IMPUESTO_ID
                       WHERE ia.ARTICULO_ID = ?""", (articulo_id,))
        return _f(r[0]) if r and r[0] is not None else 16.0
    except fdb.DatabaseError:
        return 16.0


def _ultimo_precio(cur, cliente_id, articulo_id):
    r = _uno(cur, """SELECT FIRST 1 dd.PRECIO_UNITARIO, v.FOLIO, v.FECHA FROM DOCTOS_VE_DET dd
                   JOIN DOCTOS_VE v ON v.DOCTO_VE_ID = dd.DOCTO_VE_ID
                   WHERE v.CLIENTE_ID = ? AND v.TIPO_DOCTO = 'F' AND v.ESTATUS <> 'C' AND dd.ARTICULO_ID = ?
                     AND dd.PRECIO_UNITARIO > 0
                   ORDER BY v.FECHA DESC, v.DOCTO_VE_ID DESC""", (cliente_id, articulo_id))
    return {"precio": round(_f(r[0]), 6), "folio": _t(r[1]), "fecha": _iso(r[2])} if r else None


def _leer_uno(cur, folio):
    vs = variantes_folio(folio)
    if not vs:
        raise ErrorMicrosip("Traspaso", "escribe el folio del traspaso (ej. CDS8246)")
    r = _uno(cur, f"""SELECT TRASPASO_IN_ID, FOLIO, FECHA, ESTATUS, SUCURSAL_ORIGEN_ID, ALMACEN_ORIGEN_ID, SUCURSAL_DESTINO_ID,
                           ALMACEN_DESTINO_ID, DESCRIPCION, FECHA_HORA_CANCELACION, USUARIO_CREADOR
                    FROM TRASPASOS_IN WHERE FOLIO IN ({','.join('?' * len(vs))}) ORDER BY TRASPASO_IN_ID DESC""", vs)
    if not r:
        raise ErrorMicrosip("Traspaso", f"no encontré el traspaso {_t(folio).upper()} en esta base de Microsip")
    t = {"traspaso_in_id": r[0], "folio": _t(r[1]), "fecha": _iso(r[2]), "estatus": _t(r[3]),
         "sucursal_origen_id": r[4], "almacen_origen_id": r[5], "sucursal_destino_id": r[6], "almacen_destino_id": r[7],
         "descripcion": _t(r[8]), "cancelado": bool(r[9]), "creo": _t(r[10])}
    t["estatus_texto"] = {"R": "Recibido", "E": "Enviado (en tránsito)", "C": "Cancelado", "P": "Pendiente"}.get(t["estatus"], t["estatus"])
    t["sucursal_origen"] = _nombre(cur, "SUCURSALES", "SUCURSAL_ID", t["sucursal_origen_id"])
    t["sucursal_destino"] = _nombre(cur, "SUCURSALES", "SUCURSAL_ID", t["sucursal_destino_id"])
    t["almacen_origen"] = _nombre(cur, "ALMACENES", "ALMACEN_ID", t["almacen_origen_id"])
    t["almacen_destino"] = _nombre(cur, "ALMACENES", "ALMACEN_ID", t["almacen_destino_id"])
    alm = t["almacen_destino_id"]

    dets = _todos(cur, """SELECT d.TRASPASO_IN_DET_ID, d.ARTICULO_ID, d.CLAVE_ARTICULO, d.UNIDADES, a.NOMBRE, a.SEGUIMIENTO
                   FROM TRASPASOS_IN_DET d LEFT JOIN ARTICULOS a ON a.ARTICULO_ID = d.ARTICULO_ID
                   WHERE d.TRASPASO_IN_ID = ? ORDER BY d.POSICION, d.TRASPASO_IN_DET_ID""", (t["traspaso_in_id"],))
    partidas, por_det = {}, {}
    for det_id, art, clave, u, nombre, seg in dets:
        p = partidas.setdefault(art, {"articulo_id": art, "clave": _t(clave), "nombre": _t(nombre), "seguimiento": _t(seg).upper(),
                                      "unidades": 0.0, "discretos": []})
        p["unidades"] += _f(u)
        por_det[det_id] = p
    # series / lotes del traspaso y su existencia hoy en el almacén destino
    for parte in _partes(por_det):
        filas = _todos(cur, f"""SELECT x.TRASPASO_IN_DET_ID, x.ART_DISCRETO_ID, x.UNIDADES, TRIM(a.CLAVE), a.TIPO,
                               (SELECT COALESCE(SUM(e.EXISTENCIA), 0) FROM EXIS_DISCRETOS e
                                 WHERE e.ART_DISCRETO_ID = x.ART_DISCRETO_ID AND e.ALMACEN_ID = ?)
                        FROM DESGLOSE_EN_DISCRETOS_TRAS_IN x JOIN ARTICULOS_DISCRETOS a ON a.ART_DISCRETO_ID = x.ART_DISCRETO_ID
                        WHERE x.TRASPASO_IN_DET_ID IN ({','.join('?' * len(parte))})""", [alm] + parte)
        for det_id, disc, u, clave, tipo, exis in filas:
            por_det[det_id]["discretos"].append({"id": disc, "clave": _t(clave), "tipo": _t(tipo), "unidades": _f(u), "existencia": _f(exis)})
    t["_partidas"] = partidas
    return t


def separar_folios(texto):
    return [f for f in re.split(r"[\s,;]+", _t(texto).upper()) if f]


def _leer(cur, folios, cliente_id=None):
    """Uno o varios traspasos (separados por coma) → una sola factura. Todos deben llegar a la misma sucursal y almacén."""
    lista_f = separar_folios(folios) if isinstance(folios, str) else list(folios)
    if not lista_f:
        raise ErrorMicrosip("Traspaso", "escribe el folio del traspaso (ej. CDS8246)")
    trs, vistos = [], set()
    for f in lista_f:
        x = _leer_uno(cur, f)
        if x["traspaso_in_id"] in vistos:
            continue
        vistos.add(x["traspaso_in_id"])
        trs.append(x)
    t = dict(trs[0])
    otros = [x["folio"] for x in trs if x["almacen_destino_id"] != t["almacen_destino_id"]]
    if otros:
        raise ErrorMicrosip("Traspasos", f"no llegaron al mismo almacén que {t['folio']} ({t['almacen_destino']}): " + ", ".join(otros))
    partidas = {}
    for x in trs:
        for art, p in x["_partidas"].items():
            q = partidas.setdefault(art, {**p, "unidades": 0.0, "discretos": []})
            q["unidades"] += p["unidades"]
            q["discretos"] += p["discretos"]
    t["folio"] = ", ".join(x["folio"] for x in trs)
    t["folios"] = [x["folio"] for x in trs]
    t["traspasos"] = [{k: x[k] for k in ("folio", "fecha", "estatus", "estatus_texto", "sucursal_origen", "descripcion", "cancelado")} for x in trs]
    no_recibidos = [x for x in trs if x["estatus"] != "R" or x["cancelado"]]
    t["estatus"] = "R" if not no_recibidos else no_recibidos[0]["estatus"]
    t["estatus_texto"] = "Recibido" if not no_recibidos else ", ".join(f"{x['folio']}: {x['estatus_texto']}" for x in no_recibidos)
    t["cancelado"] = any(x["cancelado"] for x in trs)
    t["descripcion"] = " | ".join(x["descripcion"] for x in trs if x["descripcion"])
    # ¿qué facturas ya traen esas series/lotes?
    todos = {d["id"]: p for p in partidas.values() for d in p["discretos"]}
    en_facturas = {}
    for parte in _partes(todos):
        filas = _todos(cur, f"""SELECT v.FOLIO, x.ART_DISCRETO_ID FROM DESGLOSE_EN_DISCRETOS_VE x
                        JOIN DOCTOS_VE_DET dd ON dd.DOCTO_VE_DET_ID = x.DOCTO_VE_DET_ID
                        JOIN DOCTOS_VE v ON v.DOCTO_VE_ID = dd.DOCTO_VE_ID
                        WHERE v.TIPO_DOCTO IN ('F', 'R') AND v.ESTATUS <> 'C' AND x.ART_DISCRETO_ID IN ({','.join('?' * len(parte))})""", parte)
        for fol, disc in filas:
            en_facturas.setdefault(todos[disc]["articulo_id"], {}).setdefault(_t(fol), set()).add(disc)

    lista = []
    for p in partidas.values():
        series = [d for d in p["discretos"] if d["tipo"] == "S"]
        lotes = [d for d in p["discretos"] if d["tipo"] != "S"]
        faltan = [d for d in p["discretos"] if d["existencia"] + 1e-9 < d["unidades"]]
        cubierto = sum(d["unidades"] for d in p["discretos"])
        ya = en_facturas.get(p["articulo_id"], {})
        precio_lista = None
        try:
            x = _uno(cur, "SELECT FIRST 1 PRECIO FROM PRECIOS_ARTICULOS WHERE ARTICULO_ID = ?", (p["articulo_id"],))
            precio_lista = round(_f(x[0]), 6) if x and x[0] is not None else None
        except fdb.DatabaseError:
            pass
        lista.append({
            "articulo_id": p["articulo_id"], "clave": p["clave"], "nombre": p["nombre"], "unidades": p["unidades"],
            "seguimiento": p["seguimiento"], "series": len(series), "lotes": [{"lote": d["clave"], "unidades": d["unidades"]} for d in lotes],
            "sin_desglose": round(p["unidades"] - cubierto, 6) if p["discretos"] else (p["unidades"] if p["seguimiento"] in ("S", "L") else 0),
            "no_disponibles": len(faltan), "no_disponibles_ej": [d["clave"] for d in faltan[:15]],
            "ya_en_facturas": [{"folio": k, "cuantas": len(v)} for k, v in sorted(ya.items())],
            "pct_iva": _pct_iva(cur, p["articulo_id"]), "precio_lista": precio_lista,
            "ultimo_precio": _ultimo_precio(cur, cliente_id, p["articulo_id"]) if cliente_id else None,
        })
    t["partidas"] = lista
    t["_partidas"] = partidas
    t["total_series"] = sum(x["series"] for x in lista)
    t["total_unidades"] = sum(x["unidades"] for x in lista)
    # facturas que ya dicen este traspaso en la descripción
    t["facturas_con_folio"] = []
    for fol in t["folios"]:
        for a, b in _todos(cur, """SELECT FOLIO, FECHA FROM DOCTOS_VE WHERE TIPO_DOCTO = 'F' AND ESTATUS <> 'C' AND DESCRIPCION CONTAINING ?""", (fol,)):
            if _t(a) not in [x["folio"] for x in t["facturas_con_folio"]]:
                t["facturas_con_folio"].append({"folio": _t(a), "fecha": _iso(b)})
    return t


def _publico(t):
    return {k: v for k, v in t.items() if not k.startswith("_")}


def leer_traspaso(config, folio, cliente_id=None):
    con = esc._conectar({k: v for k, v in config.items() if k != "_escritura_bloqueada"})
    try:
        return _publico(_leer(con.cursor(), folio, cliente_id))
    finally:
        con.close()


def buscar_clientes(config, texto, limite=20):
    texto = _t(texto)
    if len(texto) < 2:
        return []
    con = esc._conectar({k: v for k, v in config.items() if k != "_escritura_bloqueada"})
    try:
        cur = con.cursor()
        filas = _todos(cur, f"""SELECT FIRST {int(limite)} c.CLIENTE_ID, c.NOMBRE,
                               (SELECT FIRST 1 k.CLAVE_CLIENTE FROM CLAVES_CLIENTES k WHERE k.CLIENTE_ID = c.CLIENTE_ID)
                        FROM CLIENTES c
                        WHERE UPPER(c.NOMBRE) CONTAINING ? OR EXISTS (SELECT 1 FROM CLAVES_CLIENTES k WHERE k.CLIENTE_ID = c.CLIENTE_ID AND k.CLAVE_CLIENTE = ?)
                        ORDER BY c.NOMBRE""", (texto.upper(), texto))
        return [{"cliente_id": a, "nombre": _t(b), "clave": _t(c)} for a, b, c in filas]
    finally:
        con.close()


def _plantilla(esq, sucursal_id, cliente_id):
    for sql, args in (
        ("SELECT FIRST 1 * FROM DOCTOS_VE WHERE TIPO_DOCTO = 'F' AND ESTATUS <> 'C' AND SUCURSAL_ID = ? AND CLIENTE_ID = ? ORDER BY DOCTO_VE_ID DESC", (sucursal_id, cliente_id)),
        ("SELECT FIRST 1 * FROM DOCTOS_VE WHERE TIPO_DOCTO = 'F' AND ESTATUS <> 'C' AND SUCURSAL_ID = ? ORDER BY DOCTO_VE_ID DESC", (sucursal_id,)),
        ("SELECT FIRST 1 * FROM DOCTOS_VE WHERE TIPO_DOCTO = 'F' AND ESTATUS <> 'C' ORDER BY DOCTO_VE_ID DESC", ()),
    ):
        pl = esq.fila(sql, args)
        if pl:
            return dict(pl), pl.get("CLIENTE_ID") == cliente_id
    return None, False


def _ids(esq, n):
    """Reserva n IDs seguidos del generador ID_DOCTOS (una sola vuelta al servidor)."""
    ultimo = _uno(esq.cur, f"SELECT GEN_ID(ID_DOCTOS, {int(n)}) FROM RDB$DATABASE")[0]
    return list(range(ultimo - n + 1, ultimo + 1))


def _insertar_desglose(esq, filas):
    """filas: [(docto_ve_det_id, art_discreto_id, unidades)] en bloques EXECUTE BLOCK (rápido aunque sean miles)."""
    ids = _ids(esq, len(filas))
    for i in range(0, len(filas), _BLOQUE):
        partes = [f"INSERT INTO DESGLOSE_EN_DISCRETOS_VE (DESGLOSE_DISCRETO_VE_ID, DOCTO_VE_DET_ID, ART_DISCRETO_ID, UNIDADES) "
                  f"VALUES ({int(ids[i + j])}, {int(det)}, {int(disc)}, {float(u)!r});"
                  for j, (det, disc, u) in enumerate(filas[i:i + _BLOQUE])]
        c = esq.cur.connection.cursor()
        try:
            c.execute("EXECUTE BLOCK AS BEGIN " + " ".join(partes) + " END")
        finally:
            _cerrar(c)


def _existencia_discretos(cur, discretos, almacen_id):
    total = 0.0
    for parte in _partes(discretos):
        total += _f(_uno(cur, f"""SELECT COALESCE(SUM(EXISTENCIA), 0) FROM EXIS_DISCRETOS WHERE ALMACEN_ID = ?
                        AND ART_DISCRETO_ID IN ({','.join('?' * len(parte))})""", [almacen_id] + parte)[0])
    return total


def crear_factura(config, *, folio_traspaso, cliente_id, precios, probar=True, usuario=None, descripcion=None, forzar=False):
    """precios: {articulo_id: precio unitario SIN IVA}. Regresa folio, totales, salida de inventario y avisos."""
    avisos = []
    precios = {int(k): _f(v) for k, v in (precios or {}).items()}
    con = esc._conectar(config)
    try:
        cur = con.cursor()
        esq = esc._Esquema(cur, usuario)
        t = _leer(cur, folio_traspaso, cliente_id)
        if t["cancelado"] or t["estatus"] == "C":
            raise ErrorMicrosip("Traspaso", f"{t['folio']} está cancelado")
        if t["estatus"] != "R":
            raise ErrorMicrosip("Traspaso", f"no está recibido ({t['estatus_texto']}): las series siguen en tránsito, "
                                            "primero hay que recibirlo en Microsip")
        if t["facturas_con_folio"] and not forzar:
            raise ErrorMicrosip("Traspaso", "ya hay factura con este traspaso en la descripción: " +
                                ", ".join(f["folio"] for f in t["facturas_con_folio"]) + ". Si de verdad es otra, marca «Crear de todos modos».")
        partidas = list(t["_partidas"].values())
        if not partidas:
            raise ErrorMicrosip("Traspaso", "no tiene artículos")
        sin_precio = [p["clave"] or p["nombre"] for p in partidas if precios.get(p["articulo_id"], 0) <= 0]
        if sin_precio:
            raise ErrorMicrosip("Precios", "falta el precio de: " + ", ".join(sin_precio))
        problemas = []
        for p in partidas:
            info = next(x for x in t["partidas"] if x["articulo_id"] == p["articulo_id"])
            if info["no_disponibles"]:
                ya = ", ".join(f"{f['folio']} ({f['cuantas']})" for f in info["ya_en_facturas"]) or "ninguna factura"
                problemas.append(f"{p['clave']}: {info['no_disponibles']} series/lotes ya no están en {t['almacen_destino']} "
                                 f"(ej. {', '.join(info['no_disponibles_ej'][:5])}; ya van en: {ya})")
            if info["sin_desglose"] and abs(info["sin_desglose"]) > 1e-6:
                problemas.append(f"{p['clave']}: el traspaso trae {p['unidades']:g} pzas pero {info['sin_desglose']:g} no tienen serie/lote")
        if problemas:
            raise ErrorMicrosip("Series", "; ".join(problemas))

        cli = esq.fila("SELECT * FROM CLIENTES WHERE CLIENTE_ID = ?", (cliente_id,))
        if not cli:
            raise ErrorMicrosip("Cliente", "no existe en Microsip")
        clave_cli = esc._clave_cliente(esq, cliente_id)
        d = esc._dir_principal(esq, cliente_id)
        dir_id = d["DIR_CLI_ID"] if d else None
        pl, mismo_cliente = _plantilla(esq, t["sucursal_destino_id"], cliente_id)
        if not pl:
            raise ErrorMicrosip("Factura", "no hay ninguna factura en Microsip para tomar de modelo")
        pl["SUCURSAL_ID"] = t["sucursal_destino_id"]
        if not mismo_cliente:
            avisos.append("Este cliente no tiene facturas previas en esa sucursal: condición de pago y vendedor salen del cliente; "
                          "revisa uso de CFDI y método de pago antes de timbrar.")
            for c in ("COND_PAGO_ID", "VENDEDOR_ID", "COBRADOR_ID"):
                if cli.get(c) is not None:
                    pl[c] = cli[c]
        folio = esc._folio(esq, "F", pl)
        ahora = esc._ahora()
        valores = {
            "TIPO_DOCTO": "F", "FOLIO": folio, "FECHA": ahora.date(), "HORA": ahora.time(),
            "CLAVE_CLIENTE": clave_cli, "CLIENTE_ID": cliente_id, "DIR_CLI_ID": dir_id, "DIR_CONSIG_ID": dir_id,
            "ALMACEN_ID": t["almacen_destino_id"], "SUCURSAL_ID": t["sucursal_destino_id"],
            "ESTATUS": "N", "APLICADO": "N", "CANCELADO": "N",
            "DESCRIPCION": esc._txt(descripcion or ("Traspaso " if len(t["folios"]) == 1 else "Traspasos ") + t["folio"], 200),
            "DSCTO_PCTJE": 0, "DSCTO_IMPORTE": 0, "IMPORTE_NETO": 0, "TOTAL_IMPUESTOS": 0, "FLETES": 0, "OTROS_CARGOS": 0,
            "FORMA_EMITIDA": "N", "CONTABILIZADO": "N", "ENVIADO": "N", "CFDI_CERTIFICADO": "N", "SISTEMA_ORIGEN": "VE",
            "USUARIO_CREADOR": esq.usuario, "FECHA_HORA_CREACION": ahora,
            "USUARIO_ULT_MODIF": esq.usuario, "FECHA_HORA_ULT_MODIF": ahora,
        }
        copiar = ("SUBTIPO_DOCTO", "LUGAR_EXPEDICION_ID", "MONEDA_ID", "TIPO_CAMBIO", "COND_PAGO_ID", "TIPO_DSCTO",
                  "IMPUESTO_INCLUIDO", "VENDEDOR_ID", "VIA_EMBARQUE_ID", "ES_CFD", "MODALIDAD_FACTURACION", "CFD_ENVIO_ESPECIAL",
                  "USO_CFDI", "METODO_PAGO_SAT", "FORMA_PAGO_SAT*", "CARGAR_SUN", "ACREDITAR_CXC", "TIENE_CENTRO_COSTO", "COBRADOR_ID")
        try:
            docto_id = esc._insertar(esq, "DOCTOS_VE", valores, pl, copiar, "DOCTO_VE_ID", "ID_DOCTOS")
        except fdb.DatabaseError as e:
            raise ErrorMicrosip("Factura (encabezado)", esc._error_fb(e))

        pl_det = esq.fila("SELECT FIRST 1 * FROM DOCTOS_VE_DET WHERE DOCTO_VE_ID = ?", (pl["DOCTO_VE_ID"],)) or {}
        importe, partidas_ms, desglose = 0.0, [], []
        for i, p in enumerate(partidas, start=1):
            precio = round(precios[p["articulo_id"]], 6)
            pct = next(x["pct_iva"] for x in t["partidas"] if x["articulo_id"] == p["articulo_id"])
            neto = round(p["unidades"] * precio, 2)
            importe += neto
            det = {"DOCTO_VE_ID": docto_id, "CLAVE_ARTICULO": p["clave"], "ARTICULO_ID": p["articulo_id"],
                   "UNIDADES": p["unidades"], "UNIDADES_COMPROM": 0, "UNIDADES_SURT_DEV": 0, "UNIDADES_A_SURTIR": 0,
                   "PRECIO_UNITARIO": precio, "PRECIO_UNITARIO_IMPTO": round(precio * (1 + pct / 100), 6),
                   "PCTJE_DSCTO": 0, "PCTJE_DSCTO_CLI": 0, "DSCTO_ART": 0, "DSCTO_EXTRA": 0, "PCTJE_DSCTO_VOL": 0,
                   "PCTJE_DSCTO_PROMO": 0, "PRECIO_TOTAL_NETO": neto, "PRECIO_MODIFICADO": "N", "PCTJE_COMIS": 0, "POSICION": i}
            try:
                det_id = esc._insertar(esq, "DOCTOS_VE_DET", det, pl_det, ("ROL",), "DOCTO_VE_DET_ID", "ID_DOCTOS")
            except fdb.DatabaseError as e:
                raise ErrorMicrosip(f"Factura (partida {i}: {p['clave']})", esc._error_fb(e))
            desglose += [(det_id, dd["id"], dd["unidades"]) for dd in p["discretos"]]
            partidas_ms.append({"articulo_id": p["articulo_id"], "clave": p["clave"], "nombre": p["nombre"], "cantidad": p["unidades"],
                                "precio": precio, "pct_iva": pct, "importe": neto,
                                "series": sum(1 for dd in p["discretos"] if dd["tipo"] == "S"),
                                "lotes": sum(1 for dd in p["discretos"] if dd["tipo"] != "S")})
        if desglose:
            try:
                _insertar_desglose(esq, desglose)
            except fdb.DatabaseError as e:
                raise ErrorMicrosip("Factura (series y lotes)", esc._error_fb(e))
        totales = esc._calcular_totales(esq, docto_id, partidas_ms, importe, avisos)

        discretos = [x[1] for x in desglose]
        antes = _existencia_discretos(cur, discretos, t["almacen_destino_id"]) if discretos else 0
        try:
            esc._actualizar(esq, "DOCTOS_VE", "DOCTO_VE_ID", docto_id, {"APLICADO": "S"})
        except fdb.DatabaseError as e:
            raise ErrorMicrosip("Factura (aplicar)", esc._error_fb(e))

        # ¿Microsip generó la salida de inventario y el cargo de CxC?
        ligas = {}
        for sis, dest in _todos(cur, "SELECT CLAVE_SIS_DEST, DOCTO_DEST_ID FROM DOCTOS_ENTRE_SIS WHERE CLAVE_SIS_FTE = 'VE' AND DOCTO_FTE_ID = ?", (docto_id,)):
            ligas.setdefault(_t(sis), []).append(dest)
        salida = None
        if ligas.get("IN"):
            in_id = ligas["IN"][0]
            r = _uno(cur, "SELECT FOLIO FROM DOCTOS_IN WHERE DOCTO_IN_ID = ?", (in_id,))
            n, u = _uno(cur, """SELECT COUNT(*), COALESCE(SUM(x.UNIDADES), 0) FROM DESGLOSE_EN_DISCRETOS x
                           JOIN DOCTOS_IN_DET d ON d.DOCTO_IN_DET_ID = x.DOCTO_IN_DET_ID WHERE d.DOCTO_IN_ID = ?""", (in_id,))
            salida = {"docto_in_id": in_id, "folio": _t(r[0]) if r else None, "series_lotes": int(n or 0)}
            if desglose and int(n or 0) != len(desglose):
                raise ErrorMicrosip("Verificación", f"la salida de inventario trae {n} series/lotes y la factura {len(desglose)}; no se guardó nada")
        else:
            raise ErrorMicrosip("Verificación", "Microsip no generó la salida de inventario al aplicar la factura, así que no se guardó nada. "
                                                "Hay que hacerlo de otra forma (avísale a Sistemas).")
        despues = _existencia_discretos(cur, discretos, t["almacen_destino_id"]) if discretos else 0
        esperado = sum(x[2] for x in desglose)
        if discretos and abs((antes - despues) - esperado) > 1e-6:
            raise ErrorMicrosip("Verificación", f"las series/lotes bajaron {antes - despues:g} y debían bajar {esperado:g}; no se guardó nada")
        if not ligas.get("CC"):
            avisos.append("Microsip no generó el cargo en Cuentas por cobrar; revísalo en Microsip.")

        if probar:
            con.rollback()
        else:
            con.commit()
    except fdb.DatabaseError as e:
        con.rollback()
        raise ErrorMicrosip("Microsip", esc._error_fb(e))
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return {
        "probado": probar, "folio": folio, "docto_ve_id": None if probar else docto_id,
        "traspaso": t["folio"], "sucursal": t["sucursal_destino"], "almacen": t["almacen_destino"],
        "cliente_id": cliente_id, "cliente": _t(cli.get("NOMBRE")), "cliente_clave": clave_cli,
        "partidas": partidas_ms, "series_lotes": len(desglose),
        "importe_neto": totales["importe_neto"], "total_impuestos": totales["total_impuestos"],
        "total": round(totales["importe_neto"] + totales["total_impuestos"], 2),
        "salida_inventario": salida, "cargo_cxc": bool(ligas.get("CC")), "timbrada": False,
        "modelo": pl.get("FOLIO"), "avisos": avisos,
    }


# ------------------------------------------------- completar series de una factura ya empezada

def _factura(cur, folio):
    vs = variantes_folio(folio)
    if not vs:
        raise ErrorMicrosip("Factura", "escribe el folio de la factura (ej. FVC961)")
    r = _uno(cur, f"""SELECT DOCTO_VE_ID, FOLIO, FECHA, ESTATUS, APLICADO, CFDI_CERTIFICADO, CLIENTE_ID, ALMACEN_ID, SUCURSAL_ID, USUARIO_ULT_MODIF,
                             FECHA_HORA_ULT_MODIF
                      FROM DOCTOS_VE WHERE TIPO_DOCTO = 'F' AND FOLIO IN ({','.join('?' * len(vs))}) ORDER BY DOCTO_VE_ID DESC""", vs)
    if not r:
        raise ErrorMicrosip("Factura", f"no encontré la factura {_t(folio).upper()} en esta base de Microsip")
    f = {"docto_ve_id": r[0], "folio": _t(r[1]), "fecha": _iso(r[2]), "estatus": _t(r[3]), "aplicado": _t(r[4]) == "S",
         "timbrada": _t(r[5]) == "S", "cliente_id": r[6], "almacen_id": r[7], "sucursal_id": r[8], "ult_modif": _t(r[9]),
         "ult_modif_fecha": r[10].strftime("%Y-%m-%d %H:%M") if hasattr(r[10], "strftime") else None}
    f["cliente"] = _nombre(cur, "CLIENTES", "CLIENTE_ID", f["cliente_id"])
    f["almacen"] = _nombre(cur, "ALMACENES", "ALMACEN_ID", f["almacen_id"])
    return f


def _plan_completar(cur, folio_factura, folios_traspaso):
    f = _factura(cur, folio_factura)
    t = _leer(cur, folios_traspaso)
    if t["almacen_destino_id"] != f["almacen_id"]:
        raise ErrorMicrosip("Traspaso", f"{t['folio']} llegó a {t['almacen_destino']} y la factura sale de {f['almacen']}")
    dets = _todos(cur, """SELECT d.DOCTO_VE_DET_ID, d.ARTICULO_ID, d.CLAVE_ARTICULO, d.UNIDADES, a.NOMBRE
                          FROM DOCTOS_VE_DET d LEFT JOIN ARTICULOS a ON a.ARTICULO_ID = d.ARTICULO_ID
                          WHERE d.DOCTO_VE_ID = ? ORDER BY d.POSICION, d.DOCTO_VE_DET_ID""", (f["docto_ve_id"],))
    ya = {}
    tiene_det = {}
    comodin_det = {}  # renglones "SIN SERIE" que pusieron para poder guardar: se reemplazan por series reales
    for parte in _partes([d[0] for d in dets]):
        for des_id, det, disc, u, cl in _todos(cur, f"""SELECT x.DESGLOSE_DISCRETO_VE_ID, x.DOCTO_VE_DET_ID, x.ART_DISCRETO_ID, x.UNIDADES, TRIM(a.CLAVE)
                                           FROM DESGLOSE_EN_DISCRETOS_VE x JOIN ARTICULOS_DISCRETOS a ON a.ART_DISCRETO_ID = x.ART_DISCRETO_ID
                                           WHERE x.DOCTO_VE_DET_ID IN ({','.join('?' * len(parte))})""", parte):
            if _es_comodin(cl):
                comodin_det.setdefault(det, []).append([des_id, _f(u), _t(cl), disc])
                continue
            ya[disc] = True
            tiene_det[det] = tiene_det.get(det, 0.0) + _f(u)
    usados = set()
    renglones, filas, comodines = [], [], []
    for det_id, art, clave, u, nombre in dets:
        p = t["_partidas"].get(art)
        tiene = tiene_det.get(det_id, 0.0)
        sin_serie = sum(c[1] for c in comodin_det.get(det_id, []))
        falta = round(_f(u) - tiene, 6)
        agregar = []
        no_disp = 0
        if p and falta > 0:
            for d in p["discretos"]:
                if falta <= 1e-9:
                    break
                if d["id"] in ya or d["id"] in usados:
                    continue
                if d["existencia"] <= 1e-9:
                    no_disp += 1
                    continue
                cuanto = min(d["unidades"], d["existencia"], falta)
                agregar.append((det_id, d["id"], cuanto, d["clave"]))
                usados.add(d["id"])
                falta = round(falta - cuanto, 6)
        filas += [(a, b, c) for a, b, c, _ in agregar]
        # lo agregado se descuenta de los renglones SIN SERIE (se borran o se reducen)
        por_quitar = sum(x[2] for x in agregar)
        for des_id, cu, cl, disc in comodin_det.get(det_id, []):
            if por_quitar <= 1e-9:
                break
            q = min(cu, por_quitar)
            comodines.append((des_id, round(cu - q, 6), det_id, disc, q))
            por_quitar = round(por_quitar - q, 6)
        renglones.append({"clave": _t(clave), "nombre": _t(nombre), "unidades": _f(u), "tiene": tiene, "sin_serie": sin_serie,
                          "se_agregan": round(sum(x[2] for x in agregar), 6), "quedan_faltando": max(falta, 0) if p or tiene < _f(u) else 0,
                          "en_traspaso": bool(p), "no_disponibles": no_disp,
                          "ejemplo": [x[3] for x in agregar[:3]] + (["…"] if len(agregar) > 3 else [])})
    en_factura = {d[1] for d in dets}
    info = {x["articulo_id"]: x for x in t["partidas"]}
    nuevos = []
    for art, p in t["_partidas"].items():
        if art in en_factura:
            continue
        i = info.get(art, {})
        ex, costo = _exis_art(cur, art, f["almacen_id"])
        nuevos.append({"articulo_id": art, "clave": p["clave"], "nombre": p["nombre"], "unidades": p["unidades"], "seguimiento": p["seguimiento"],
                       "series": i.get("series", 0), "lotes": len(i.get("lotes") or []), "no_disponibles": i.get("no_disponibles", 0),
                       "sin_desglose": i.get("sin_desglose", 0), "existencia": ex, "costo_unitario": costo, "pct_iva": i.get("pct_iva", 16.0),
                       "ultimo_precio": _ultimo_precio(cur, f["cliente_id"], art), "_discretos": p["discretos"]})
    return f, t, renglones, filas, comodines, nuevos


def _exis_art(cur, articulo_id, almacen_id):
    """(existencia, costo unitario promedio) del artículo en el almacén según SALDOS_IN."""
    r = _uno(cur, """SELECT COALESCE(SUM(ENTRADAS_UNIDADES - SALIDAS_UNIDADES), 0), COALESCE(SUM(ENTRADAS_COSTO - SALIDAS_COSTO), 0)
                     FROM SALDOS_IN WHERE ARTICULO_ID = ? AND ALMACEN_ID = ?""", (articulo_id, almacen_id))
    u, c = (_f(r[0]), _f(r[1])) if r else (0.0, 0.0)
    return round(u, 6), (round(c / u, 6) if u > 0 and c > 0 else 0.0)


def _es_comodin(clave):
    c = re.sub(r"[\s./_-]", "", _t(clave).upper())
    return c in ("", "SINSERIE", "SINLOTE", "SS", "SL", "NA", "SINNUMERO", "SINNUMERODESERIE") or c.startswith("SINSERIE")


def leer_completar(config, folio_factura, folios_traspaso):
    con = esc._conectar({k: v for k, v in config.items() if k != "_escritura_bloqueada"})
    try:
        f, t, renglones, filas, comodines, nuevos = _plan_completar(con.cursor(), folio_factura, folios_traspaso)
        return {"factura": f, "traspaso": t["folio"], "traspasos": t["traspasos"], "renglones": renglones, "agregar": len(filas),
                "sin_serie": round(sum(r["sin_serie"] for r in renglones), 6),
                "nuevos": [{k: v for k, v in n.items() if not k.startswith("_")} for n in nuevos]}
    finally:
        con.close()


def completar_factura(config, *, folio_factura, folios_traspaso, probar=True, usuario=None, precios=None):
    """Agrega a una factura ya empezada (sin timbrar) las series/lotes que le faltan y los artículos del traspaso que no trae
    (precios: {articulo_id: precio sin IVA} para esos artículos nuevos)."""
    precios = {int(k): _f(v) for k, v in (precios or {}).items()}
    avisos = []
    con = esc._conectar(config)
    try:
        cur = con.cursor()
        esq = esc._Esquema(cur, usuario)
        f, t, renglones, filas, comodines, nuevos = _plan_completar(cur, folio_factura, folios_traspaso)
        if f["estatus"] == "C":
            raise ErrorMicrosip("Factura", f"{f['folio']} está cancelada")
        if f["timbrada"]:
            raise ErrorMicrosip("Factura", f"{f['folio']} ya está timbrada; ya no se le pueden agregar series")
        if not filas and not nuevos:
            raise ErrorMicrosip("Series", "no hay nada que agregar: a la factura no le faltan series ni artículos de esos traspasos "
                                          "(o las series que faltan ya no están en el almacén)")
        problemas = []
        for n in nuevos:
            if precios.get(n["articulo_id"], 0) <= 0:
                problemas.append(f"falta el precio de {n['clave']}")
            if n["existencia"] + 1e-9 < n["unidades"]:
                problemas.append(f"{n['clave']}: hay {n['existencia']:g} en {f['almacen']} y se necesitan {n['unidades']:g}")
            if n["no_disponibles"] or n["sin_desglose"]:
                problemas.append(f"{n['clave']}: series/lotes del traspaso que ya no están en el almacén o sin serie")
        if problemas:
            raise ErrorMicrosip("Artículos nuevos", "; ".join(problemas))
        # si ya tiene cobros, no se toca (al re-aplicar Microsip rehace el cargo de CxC)
        cobros = _uno(cur, """SELECT COUNT(*) FROM IMPORTES_DOCTOS_CC i JOIN DOCTOS_ENTRE_SIS s ON s.DOCTO_DEST_ID = i.DOCTO_CC_ACR_ID
                              WHERE s.CLAVE_SIS_FTE = 'VE' AND s.CLAVE_SIS_DEST = 'CC' AND s.DOCTO_FTE_ID = ?
                                AND i.TIPO_IMPTE = 'R' AND i.CANCELADO = 'N'""", (f["docto_ve_id"],))
        if cobros and cobros[0]:
            raise ErrorMicrosip("Factura", f"{f['folio']} ya tiene cobros aplicados; agrega las series en Microsip")
        # Microsip no deja desaplicar una factura (EX_DESAPLICANDO): las series se agregan igual en la factura y en su
        # salida de inventario (DOCTOS_IN ligado), que es lo que hace Microsip al guardar. Los triggers mueven la existencia.
        ligas = {}
        for sis, dest in _todos(cur, "SELECT CLAVE_SIS_DEST, DOCTO_DEST_ID FROM DOCTOS_ENTRE_SIS WHERE CLAVE_SIS_FTE = 'VE' AND DOCTO_FTE_ID = ?",
                                (f["docto_ve_id"],)):
            ligas.setdefault(_t(sis), []).append(dest)
        if not ligas.get("IN"):
            raise ErrorMicrosip("Factura", f"{f['folio']} no tiene salida de inventario ligada; agrega las series en Microsip")
        in_id = ligas["IN"][0]
        art_de_det = {a: b for a, b in _todos(cur, "SELECT DOCTO_VE_DET_ID, ARTICULO_ID FROM DOCTOS_VE_DET WHERE DOCTO_VE_ID = ?", (f["docto_ve_id"],))}
        in_det_de_art = {}
        for a, b in _todos(cur, "SELECT ARTICULO_ID, DOCTO_IN_DET_ID FROM DOCTOS_IN_DET WHERE DOCTO_IN_ID = ? ORDER BY DOCTO_IN_DET_ID", (in_id,)):
            in_det_de_art.setdefault(a, b)
        def _ejecutar(sql, args):
            c = cur.connection.cursor()
            try:
                c.execute(sql, args)
            finally:
                _cerrar(c)

        # ---- artículos del traspaso que la factura no trae: renglón en la factura y en su salida de inventario
        agregados = []
        if nuevos:
            pl_ve = esq.fila("SELECT FIRST 1 * FROM DOCTOS_VE_DET WHERE DOCTO_VE_ID = ? ORDER BY POSICION DESC", (f["docto_ve_id"],)) or {}
            pl_in = esq.fila("SELECT FIRST 1 * FROM DOCTOS_IN_DET WHERE DOCTO_IN_ID = ? ORDER BY DOCTO_IN_DET_ID", (in_id,)) or {}
            if not pl_in:
                raise ErrorMicrosip("Factura", "la salida de inventario no tiene renglones de modelo")
            pos = int(pl_ve.get("POSICION") or len(art_de_det))
            ex_antes = {n["articulo_id"]: _exis_art(cur, n["articulo_id"], f["almacen_id"])[0] for n in nuevos}
            try:
                for n in nuevos:
                    pos += 1
                    precio = round(precios[n["articulo_id"]], 6)
                    neto = round(n["unidades"] * precio, 2)
                    det_ve = esc._insertar(esq, "DOCTOS_VE_DET", {
                        "DOCTO_VE_ID": f["docto_ve_id"], "CLAVE_ARTICULO": n["clave"], "ARTICULO_ID": n["articulo_id"], "UNIDADES": n["unidades"],
                        "UNIDADES_COMPROM": 0, "UNIDADES_SURT_DEV": 0, "UNIDADES_A_SURTIR": 0, "PRECIO_UNITARIO": precio,
                        "PRECIO_UNITARIO_IMPTO": round(precio * (1 + n["pct_iva"] / 100), 6), "PCTJE_DSCTO": 0, "PCTJE_DSCTO_CLI": 0,
                        "DSCTO_ART": 0, "DSCTO_EXTRA": 0, "PCTJE_DSCTO_VOL": 0, "PCTJE_DSCTO_PROMO": 0, "PRECIO_TOTAL_NETO": neto,
                        "PRECIO_MODIFICADO": "N", "PCTJE_COMIS": 0, "POSICION": pos}, pl_ve, ("ROL",), "DOCTO_VE_DET_ID", "ID_DOCTOS")
                    costo = n["costo_unitario"]
                    det_in = esc._insertar(esq, "DOCTOS_IN_DET", {
                        "DOCTO_IN_ID": in_id, "ALMACEN_ID": f["almacen_id"], "CLAVE_ARTICULO": n["clave"], "ARTICULO_ID": n["articulo_id"],
                        "TIPO_MOVTO": "S", "UNIDADES": n["unidades"], "COSTO_UNITARIO": costo, "COSTO_TOTAL": round(costo * n["unidades"], 2),
                        "CANCELADO": "N", "APLICADO": "S", "COSTEO_PEND": "S", "PEDIMENTO_PEND": "N"},
                        pl_in, ("CONCEPTO_IN_ID", "METODO_COSTEO", "ROL", "FECHA"), "DOCTO_IN_DET_ID", "ID_DOCTOS")
                    art_de_det[det_ve] = n["articulo_id"]
                    in_det_de_art[n["articulo_id"]] = det_in
                    filas += [(det_ve, d["id"], d["unidades"]) for d in n["_discretos"]]
                    agregados.append({"clave": n["clave"], "nombre": n["nombre"], "cantidad": n["unidades"], "precio": precio, "importe": neto})
            except fdb.DatabaseError as e:
                raise ErrorMicrosip("Factura (artículos nuevos)", esc._error_fb(e))
            # ¿bajó la existencia? (en un documento aplicado lo hacen los triggers de DOCTOS_IN_DET)
            for n in nuevos:
                ahora_ex = _exis_art(cur, n["articulo_id"], f["almacen_id"])[0]
                if abs((ex_antes[n["articulo_id"]] - ahora_ex) - n["unidades"]) > 1e-6:
                    raise ErrorMicrosip("Verificación", f"la existencia de {n['clave']} bajó {ex_antes[n['articulo_id']] - ahora_ex:g} y debía bajar "
                                                        f"{n['unidades']:g}; no se guardó nada")
            # totales de la factura y su cargo en CxC
            todas = [{"articulo_id": a, "cantidad": _f(u), "precio": _f(p)} for a, u, p in _todos(
                cur, "SELECT ARTICULO_ID, UNIDADES, PRECIO_UNITARIO FROM DOCTOS_VE_DET WHERE DOCTO_VE_ID = ?", (f["docto_ve_id"],))]
            importe = sum(_f(x[0]) for x in _todos(cur, "SELECT PRECIO_TOTAL_NETO FROM DOCTOS_VE_DET WHERE DOCTO_VE_ID = ?", (f["docto_ve_id"],)))
            try:
                tot = esc._calcular_totales(esq, f["docto_ve_id"], todas, importe, avisos)
                if ligas.get("CC"):
                    _ejecutar("""UPDATE IMPORTES_DOCTOS_CC SET IMPORTE = ?, IMPUESTO = ? WHERE DOCTO_CC_ID = ? AND DOCTO_CC_ACR_ID = ? AND TIPO_IMPTE = 'C'""",
                              (tot["importe_neto"], tot["total_impuestos"], ligas["CC"][0], ligas["CC"][0]))
            except fdb.DatabaseError as e:
                raise ErrorMicrosip("Factura (totales)", esc._error_fb(e))
            if abs(tot["importe_neto"] - round(importe, 2)) > 0.05:
                raise ErrorMicrosip("Verificación", f"el subtotal quedó en {tot['importe_neto']:,.2f} y la suma de renglones da {importe:,.2f}; no se guardó nada")
            totales_nuevos = {"importe_neto": tot["importe_neto"], "total_impuestos": tot["total_impuestos"],
                              "total": round(tot["importe_neto"] + tot["total_impuestos"], 2)}

        faltan_in = sorted({art_de_det[d] for d, _, _ in filas if art_de_det.get(d) not in in_det_de_art})
        if faltan_in:
            raise ErrorMicrosip("Factura", "la salida de inventario no trae todos los artículos de la factura; agrega las series en Microsip")

        discretos = [x[1] for x in filas]
        antes = _existencia_discretos(cur, discretos, f["almacen_id"])
        try:
            for des_id, resto, det_id, disc, quitar in comodines:
                if resto <= 1e-9:
                    _ejecutar("DELETE FROM DESGLOSE_EN_DISCRETOS_VE WHERE DESGLOSE_DISCRETO_VE_ID = ?", (des_id,))
                else:
                    _ejecutar("UPDATE DESGLOSE_EN_DISCRETOS_VE SET UNIDADES = ? WHERE DESGLOSE_DISCRETO_VE_ID = ?", (resto, des_id))
                # lo mismo en la salida de inventario
                in_det = in_det_de_art[art_de_det[det_id]]
                r = _uno(cur, """SELECT FIRST 1 DESGLOSE_DISCRETO_ID, UNIDADES FROM DESGLOSE_EN_DISCRETOS
                                 WHERE DOCTO_IN_DET_ID = ? AND ART_DISCRETO_ID = ? ORDER BY UNIDADES DESC""", (in_det, disc))
                if not r or _f(r[1]) + 1e-9 < quitar:
                    raise ErrorMicrosip("Verificación", "la salida de inventario no trae el renglón «SIN SERIE» igual que la factura; no se guardó nada")
                if _f(r[1]) - quitar <= 1e-9:
                    _ejecutar("DELETE FROM DESGLOSE_EN_DISCRETOS WHERE DESGLOSE_DISCRETO_ID = ?", (r[0],))
                else:
                    _ejecutar("UPDATE DESGLOSE_EN_DISCRETOS SET UNIDADES = ? WHERE DESGLOSE_DISCRETO_ID = ?", (round(_f(r[1]) - quitar, 6), r[0]))
            _insertar_desglose(esq, filas)
            filas_in = [(in_det_de_art[art_de_det[d]], disc, u) for d, disc, u in filas]
            ids = _ids(esq, len(filas_in))
            for k in range(0, len(filas_in), _BLOQUE):
                partes = [f"INSERT INTO DESGLOSE_EN_DISCRETOS (DESGLOSE_DISCRETO_ID, DOCTO_IN_DET_ID, ART_DISCRETO_ID, UNIDADES) "
                          f"VALUES ({int(ids[k + m])}, {int(det)}, {int(disc)}, {float(u)!r});"
                          for m, (det, disc, u) in enumerate(filas_in[k:k + _BLOQUE])]
                _ejecutar("EXECUTE BLOCK AS BEGIN " + " ".join(partes) + " END", ())
        except fdb.DatabaseError as e:
            raise ErrorMicrosip("Factura (series)", esc._error_fb(e))
        total_ve = _uno(cur, """SELECT COUNT(*) FROM DESGLOSE_EN_DISCRETOS_VE x JOIN DOCTOS_VE_DET d ON d.DOCTO_VE_DET_ID = x.DOCTO_VE_DET_ID
                                WHERE d.DOCTO_VE_ID = ?""", (f["docto_ve_id"],))[0]
        n_in = _uno(cur, """SELECT COUNT(*) FROM DESGLOSE_EN_DISCRETOS x JOIN DOCTOS_IN_DET d ON d.DOCTO_IN_DET_ID = x.DOCTO_IN_DET_ID
                            WHERE d.DOCTO_IN_ID = ?""", (in_id,))[0]
        if int(n_in or 0) != int(total_ve or 0):
            raise ErrorMicrosip("Verificación", f"la salida de inventario quedó con {n_in} series/lotes y la factura con {total_ve}; no se guardó nada")
        despues = _existencia_discretos(cur, discretos, f["almacen_id"])
        esperado = sum(x[2] for x in filas)
        if abs(antes - despues) <= 1e-9:
            # En un documento ya aplicado los triggers no mueven EXIS_DISCRETOS al agregar desglose: se mueve aquí,
            # igual que lo dejaría Microsip (las series salen del almacén y el «SIN SERIE» regresa).
            try:
                for d, disc, u in filas:
                    _ejecutar("UPDATE EXIS_DISCRETOS SET EXISTENCIA = EXISTENCIA - ? WHERE ART_DISCRETO_ID = ? AND ALMACEN_ID = ?",
                              (u, disc, f["almacen_id"]))
                for des_id, resto, det_id, disc, quitar in comodines:
                    _ejecutar("UPDATE EXIS_DISCRETOS SET EXISTENCIA = EXISTENCIA + ? WHERE ART_DISCRETO_ID = ? AND ALMACEN_ID = ?",
                              (quitar, disc, f["almacen_id"]))
            except fdb.DatabaseError as e:
                raise ErrorMicrosip("Factura (existencia de series)", esc._error_fb(e))
            despues = _existencia_discretos(cur, discretos, f["almacen_id"])
        if abs((antes - despues) - esperado) > 1e-6:
            raise ErrorMicrosip("Verificación", f"las series bajaron {antes - despues:g} y debían bajar {esperado:g}; no se guardó nada")
        if not ligas.get("CC"):
            avisos.append("La factura no tiene cargo en Cuentas por cobrar; revísalo en Microsip.")
        r_in = _uno(cur, "SELECT FOLIO FROM DOCTOS_IN WHERE DOCTO_IN_ID = ?", (in_id,))
        if probar:
            con.rollback()
        else:
            con.commit()
    except fdb.DatabaseError as e:
        con.rollback()
        raise ErrorMicrosip("Microsip", esc._error_fb(e))
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return {"probado": probar, "folio": f["folio"], "cliente": f["cliente"], "traspaso": t["folio"], "renglones": renglones,
            "agregadas": len(filas), "series_total": int(total_ve or 0), "sin_serie_quitadas": len(comodines),
            "articulos_agregados": agregados, "totales": totales_nuevos if agregados else None,
            "salida_inventario": {"folio": _t(r_in[0]) if r_in else None, "series_lotes": int(n_in or 0)},
            "cargo_cxc": bool(ligas.get("CC")), "timbrada": False, "avisos": avisos}
