"""Inventarios → 📋 Inventarios físicos: arreglar lotes/series (SIN LOTE, SIN SERIE, negativos) contando el producto.

Cómo se hace en Microsip (igual que el inventario físico):
- Se cuenta UN producto en UN almacén: se escanea la clave y luego cada lote/serie con su cantidad,
  o se marca «No hay» (todo queda en 0).
- Conteo completo: lo que se contó queda tal cual; todo lo demás de ese producto en ese almacén
  (SIN LOTE, SIN SERIE, lotes negativos, lotes que no se encontraron) queda en 0.
- Se guardan dos documentos de inventario (como los que hace Microsip):
  · Inventario físico (entrada), concepto 26 (folios IFC, IFM… por sucursal) → lo que sube;
  · Inventario físico (salida), concepto 37 (folios ISC, ISM… por sucursal) → lo que baja.
  Entra al costo promedio del artículo en ese almacén (o al último costo).
- Primero entradas y luego salidas; al final se revisa lote por lote que la existencia quedó como se contó.
  Si no, ROLLBACK y no se guarda nada. probar=True hace todo y deshace (ROLLBACK).
"""
import datetime

import microsip_escritura as esc
import microsip_paquete_piezas as mpp
from microsip_paquete_piezas import _t, _f, _iso

CONCEPTO_ENTRADA = 26   # Inventario físico (entrada)
CONCEPTO_SALIDA = 37    # Inventario físico (salida)
MALOS = ("SIN LOTE", "SIN SERIE")


def _con(config):
    return esc._conectar(dict(config, _escritura_bloqueada=None))


def _en(ids):
    ids = [int(x) for x in ids]
    for i in range(0, len(ids), 400):
        yield ids[i:i + 400]


def _ventas(cur, almacen_id, dias, ids=None):
    """Piezas vendidas por artículo en ese almacén en los últimos `dias` (punto de venta + facturas/remisiones)."""
    desde = esc._ahora().date() - datetime.timedelta(days=int(dias))
    v = {}
    cur.execute("""SELECT d.ARTICULO_ID, SUM(d.UNIDADES - COALESCE(d.UNIDADES_DEV, 0)) FROM DOCTOS_PV_DET d
                   JOIN DOCTOS_PV p ON p.DOCTO_PV_ID = d.DOCTO_PV_ID
                   WHERE p.ALMACEN_ID = ? AND p.FECHA >= ? AND p.TIPO_DOCTO = 'V' AND COALESCE(p.ESTATUS, 'N') <> 'C'
                   GROUP BY d.ARTICULO_ID""", (almacen_id, desde))
    for a, u in cur.fetchall():
        v[a] = v.get(a, 0) + _f(u)
    cur.execute("""SELECT d.ARTICULO_ID, SUM(d.UNIDADES) FROM DOCTOS_VE_DET d
                   JOIN DOCTOS_VE p ON p.DOCTO_VE_ID = d.DOCTO_VE_ID
                   WHERE p.ALMACEN_ID = ? AND p.FECHA >= ? AND COALESCE(p.ESTATUS, 'N') NOT IN ('C', 'F')
                     AND p.TIPO_DOCTO IN ('F', 'R')
                   GROUP BY d.ARTICULO_ID""", (almacen_id, desde))
    for a, u in cur.fetchall():
        v[a] = v.get(a, 0) + _f(u)
    # CEDIS casi no vende: también cuenta lo que sale por traspaso a las sucursales.
    try:
        cur.execute("""SELECT d.ARTICULO_ID, SUM(d.UNIDADES) FROM DOCTOS_IN_DET d
                       JOIN DOCTOS_IN p ON p.DOCTO_IN_ID = d.DOCTO_IN_ID
                       WHERE p.ALMACEN_ID = ? AND p.FECHA >= ? AND p.NATURALEZA_CONCEPTO = 'S' AND p.ALMACEN_DESTINO_ID IS NOT NULL
                         AND COALESCE(p.CANCELADO, 'N') = 'N' GROUP BY d.ARTICULO_ID""", (almacen_id, desde))
        for a, u in cur.fetchall():
            v[a] = v.get(a, 0) + _f(u)
    except Exception:
        pass
    return v


def _articulos(cur, ids):
    """{id: {nombre, unidad, seguimiento, clave (principal), claves}}."""
    out = {}
    for parte in _en(ids):
        q = ",".join("?" * len(parte))
        cur.execute(f"SELECT ARTICULO_ID, NOMBRE, UNIDAD_VENTA, SEGUIMIENTO FROM ARTICULOS WHERE ARTICULO_ID IN ({q})", parte)
        for a, n, u, s in cur.fetchall():
            seg = _t(s).upper()
            out[a] = {"articulo_id": a, "nombre": _t(n), "unidad": _t(u), "seguimiento": None if seg in mpp.SIN_SEGUIMIENTO else seg,
                      "clave": "", "claves": []}
        try:
            cur.execute(f"""SELECT c.ARTICULO_ID, c.CLAVE_ARTICULO, CASE WHEN r.ES_PPAL = 'S' THEN 0 ELSE 1 END
                            FROM CLAVES_ARTICULOS c LEFT JOIN ROLES_CLAVES_ARTICULOS r ON r.ROL_CLAVE_ART_ID = c.ROL_CLAVE_ART_ID
                            WHERE c.ARTICULO_ID IN ({q}) ORDER BY c.ARTICULO_ID, 3, c.CLAVE_ARTICULO_ID""", parte)
        except Exception:
            cur.execute(f"SELECT ARTICULO_ID, CLAVE_ARTICULO, 0 FROM CLAVES_ARTICULOS WHERE ARTICULO_ID IN ({q})", parte)
        for a, c, _p in cur.fetchall():
            if a in out and _t(c):
                out[a]["claves"].append(_t(c))
                out[a]["clave"] = out[a]["clave"] or _t(c)
    return out


def problemas(config, almacen_id, dias=90):
    """Productos con lote/serie por arreglar en ese almacén: SIN LOTE / SIN SERIE con existencia, lotes en negativo
    o existencia total negativa. Primero lo más vendido."""
    con = _con(config)
    try:
        cur = con.cursor()
        cur.execute("""SELECT d.ARTICULO_ID, TRIM(d.CLAVE), d.TIPO, e.EXISTENCIA FROM EXIS_DISCRETOS e
                       JOIN ARTICULOS_DISCRETOS d ON d.ART_DISCRETO_ID = e.ART_DISCRETO_ID
                       WHERE e.ALMACEN_ID = ? AND e.EXISTENCIA <> 0""", (almacen_id,))
        por = {}
        for a, clave, tipo, ex in cur.fetchall():
            ex = _f(ex)
            p = por.setdefault(a, {"sin_lote": 0.0, "negativo": 0.0, "lotes_negativos": 0, "buenos": 0.0, "lotes": 0, "suma": 0.0})
            p["lotes"] += 1
            p["suma"] += ex
            if _t(clave).upper() in MALOS:
                p["sin_lote"] += ex
            elif ex < 0:
                p["negativo"] += ex
                p["lotes_negativos"] += 1
            else:
                p["buenos"] += ex
        malos = {a: p for a, p in por.items() if p["sin_lote"] != 0 or p["negativo"] < 0}
        # existencia total de Microsip (SALDOS_IN) contra la suma de los lotes: negativos y existencia sin ningún lote asignado.
        # El costo sale de las capas; la existencia NO (las capas pueden estar descuadradas: capas 30 con existencia 0).
        cur.execute("""SELECT ARTICULO_ID, SUM(ENTRADAS_UNIDADES - SALIDAS_UNIDADES) FROM SALDOS_IN WHERE ALMACEN_ID = ?
                       GROUP BY ARTICULO_ID""", (almacen_id,))
        exis_ms = {a: round(_f(e), 6) for a, e in cur.fetchall()}
        cur.execute("""SELECT ARTICULO_ID, SUM(EXISTENCIA), SUM(VALOR_TOTAL) FROM CAPAS_COSTOS WHERE ALMACEN_ID = ? AND CAPA_AGOTADA = 'N'
                       GROUP BY ARTICULO_ID""", (almacen_id,))
        capas = {a: (_f(e), _f(v)) for a, e, v in cur.fetchall()}
        totales = {}
        for a in set(exis_ms) | set(capas):
            e = exis_ms.get(a, 0.0)
            ec, vc = capas.get(a, (0.0, 0.0))
            totales[a] = (e, (vc / ec) * e if ec > 0 and vc > 0 and e > 0 else 0.0)
        totales = {a: v for a, v in totales.items() if abs(v[0]) > 0.0001 or a in por}
        vacio = {"sin_lote": 0.0, "negativo": 0.0, "lotes_negativos": 0, "buenos": 0.0, "lotes": 0, "suma": 0.0}
        dudosos = [a for a, (e, _v) in totales.items() if a not in malos and (e < 0 or abs(e - por.get(a, vacio)["suma"]) > 0.001)]
        dudosos += [a for a, p in por.items() if a not in malos and a not in totales and abs(p["suma"]) > 0.001]
        arts = _articulos(cur, list(malos) + dudosos)
        for a in dudosos:
            if a in arts and (arts[a]["seguimiento"] in ("L", "S") or totales.get(a, (0, 0))[0] < 0):
                malos[a] = dict(por.get(a, vacio))
        ventas = _ventas(cur, almacen_id, dias)
        pend_tr = {}
        for x in sin_recibir(cur, almacen_id):
            pend_tr.setdefault(x["articulo_id"], []).append(x["folio"])
        out = []
        for a, p in malos.items():
            art = arts.get(a)
            ex, valor = totales.get(a, (0.0, 0.0))
            if not art or (art["seguimiento"] not in ("L", "S") and ex >= 0):
                continue
            costo = valor / ex if ex > 0 and valor > 0 else 0.0
            sin_asignar = round(ex - p["suma"], 6) if art["seguimiento"] in ("L", "S") else 0.0
            motivos = []
            if p["sin_lote"]:
                motivos.append(f"{'SIN SERIE' if art['seguimiento'] == 'S' else 'SIN LOTE'} {p['sin_lote']:g}")
            if p["negativo"] < 0:
                motivos.append(f"{p['lotes_negativos']} lote(s) en negativo ({p['negativo']:g})")
            if abs(sin_asignar) > 0.001:
                motivos.append(f"{sin_asignar:g} sin ningún {'serie' if art['seguimiento'] == 'S' else 'lote'} asignado")
            if ex < 0:
                motivos.append(f"existencia {ex:g}" + ("" if art["seguimiento"] in ("L", "S") else " (no lleva lote)"))
            if a in pend_tr:
                motivos.append("🚚 traspaso sin recibir: " + ", ".join(pend_tr[a][:3]))
            out.append({**{k: art[k] for k in ("articulo_id", "nombre", "unidad", "seguimiento", "clave", "claves")},
                        "existencia": ex, "sin_lote": p["sin_lote"], "negativo": p["negativo"], "lotes_negativos": p["lotes_negativos"],
                        "buenos": p["buenos"], "sin_asignar": sin_asignar, "ventas": ventas.get(a, 0.0), "traspasos_sin_recibir": pend_tr.get(a, []),
                        "valor_problema": round((abs(p["sin_lote"]) + abs(p["negativo"]) + abs(sin_asignar)) * costo, 2), "motivos": motivos})
        out.sort(key=lambda x: (-x["ventas"], -(abs(x["sin_lote"]) + abs(x["negativo"]) + abs(x["sin_asignar"])), x["nombre"]))
        return out
    finally:
        con.close()


def sin_recibir(cur, almacen_id, articulo_id=None):
    """Traspasos ENVIADOS a ese almacén que todavía no se reciben (estatus E): [{folio, fecha, articulo_id, unidades}].
    Mientras no se reciban, la mercancía está en tránsito: si se cuenta antes, al recibirla queda al doble."""
    sql = """SELECT t.FOLIO, t.FECHA, d.ARTICULO_ID, SUM(d.UNIDADES) FROM TRASPASOS_IN t
             JOIN DOCTOS_IN_DET d ON d.DOCTO_IN_ID = t.DOCTO_IN_ID AND d.TIPO_MOVTO = 'S' AND d.ALMACEN_ID = t.ALMACEN_ORIGEN_ID
             WHERE t.ESTATUS = 'E' AND t.ALMACEN_DESTINO_ID = ?""" + (" AND d.ARTICULO_ID = ?" if articulo_id else "") + \
          " GROUP BY t.FOLIO, t.FECHA, d.ARTICULO_ID"
    try:
        cur.execute(sql, (almacen_id, articulo_id) if articulo_id else (almacen_id,))
        return [{"folio": _t(f), "fecha": _iso(fe), "articulo_id": a, "unidades": _f(u)} for f, fe, a, u in cur.fetchall()]
    except Exception:
        return []


def comprometido(cur, almacen_id, articulo_id):
    """Unidades comprometidas de ese almacén: pedidos de venta pendientes y traspasos creados que todavía no se envían
    (estatus P: la mercancía sigue físicamente aquí). (total, [folios])."""
    filas = []
    try:
        cur.execute("""SELECT p.FOLIO, SUM(d.UNIDADES_COMPROM) FROM DOCTOS_VE_DET d JOIN DOCTOS_VE p ON p.DOCTO_VE_ID = d.DOCTO_VE_ID
                       WHERE p.TIPO_DOCTO = 'P' AND COALESCE(p.ESTATUS, 'P') NOT IN ('S', 'C') AND p.ALMACEN_ID = ?
                         AND d.ARTICULO_ID = ? AND d.UNIDADES_COMPROM > 0 GROUP BY p.FOLIO""", (almacen_id, articulo_id))
        filas += cur.fetchall()
    except Exception:
        pass
    try:
        cur.execute("""SELECT t.FOLIO, SUM(d.UNIDADES) FROM TRASPASOS_IN_DET d JOIN TRASPASOS_IN t ON t.TRASPASO_IN_ID = d.TRASPASO_IN_ID
                       WHERE t.ESTATUS = 'P' AND t.ALMACEN_ORIGEN_ID = ? AND d.ARTICULO_ID = ? GROUP BY t.FOLIO""", (almacen_id, articulo_id))
        filas += cur.fetchall()
    except Exception:
        pass
    return sum(_f(u) for _x, u in filas), [_t(f) for f, _u in filas]


def _costo(cur, articulo_id, almacen_id, costo_capas=0.0):
    """Costo para el inventario: promedio de capas del almacén → último costo en el almacén → último costo en cualquier almacén."""
    if costo_capas > 0:
        return costo_capas
    c = mpp._costo_ultimo(cur, articulo_id, almacen_id)
    if c > 0:
        return c
    cur.execute("""SELECT FIRST 1 COSTO_UNITARIO FROM DOCTOS_IN_DET WHERE ARTICULO_ID = ? AND COSTO_UNITARIO > 0
                   AND COALESCE(CANCELADO, 'N') = 'N' ORDER BY FECHA DESC, DOCTO_IN_DET_ID DESC""", (articulo_id,))
    r = cur.fetchone()
    return _f(r[0]) if r else 0.0


def _discretos(cur, articulo_id, almacen_id):
    """Todos los lotes/series del artículo con existencia ≠ 0 en ese almacén."""
    cur.execute("""SELECT d.ART_DISCRETO_ID, TRIM(d.CLAVE), d.TIPO, d.FECHA, e.EXISTENCIA FROM EXIS_DISCRETOS e
                   JOIN ARTICULOS_DISCRETOS d ON d.ART_DISCRETO_ID = e.ART_DISCRETO_ID
                   WHERE d.ARTICULO_ID = ? AND e.ALMACEN_ID = ? AND e.EXISTENCIA <> 0""", (articulo_id, almacen_id))
    return [{"art_discreto_id": i, "lote": _t(c), "tipo": _t(t), "caducidad": _iso(f), "existencia": _f(e),
             "malo": _t(c).upper() in MALOS} for i, c, t, f, e in cur.fetchall()]


def detalle(config, almacen_id, articulo_id, dias=90):
    con = _con(config)
    try:
        cur = con.cursor()
        art = _articulos(cur, [articulo_id]).get(articulo_id)
        if not art:
            raise esc.ErrorMicrosip("Artículo", "No encontré el artículo en Microsip")
        exis, costo = mpp.existencia(cur, articulo_id, almacen_id)
        costo = _costo(cur, articulo_id, almacen_id, costo)
        ls = sorted(_discretos(cur, articulo_id, almacen_id), key=lambda x: (not x["malo"], x["existencia"] >= 0, x["caducidad"] or "9999", x["lote"])) \
            if art["seguimiento"] in ("L", "S") else []
        return {**art, "existencia": exis, "costo": round(costo, 4), "lotes": ls,
                "sin_asignar": round(exis - sum(x["existencia"] for x in ls), 6) if art["seguimiento"] in ("L", "S") else 0.0,
                "sin_recibir": sin_recibir(cur, almacen_id, articulo_id),
                "comprometido": comprometido(cur, almacen_id, articulo_id)[0],
                "pedidos": comprometido(cur, almacen_id, articulo_id)[1],
                "ventas": _ventas(cur, almacen_id, dias).get(articulo_id, 0.0)}
    finally:
        con.close()


def _serie_en_otros(cur, articulo_id, serie, almacen_id):
    """Almacenes (distintos a este) donde esa serie tiene existencia: [{almacen_id, almacen, existencia}]."""
    cur.execute("""SELECT e.ALMACEN_ID, a.NOMBRE, e.EXISTENCIA FROM ARTICULOS_DISCRETOS d
                   JOIN EXIS_DISCRETOS e ON e.ART_DISCRETO_ID = d.ART_DISCRETO_ID
                   LEFT JOIN ALMACENES a ON a.ALMACEN_ID = e.ALMACEN_ID
                   WHERE d.ARTICULO_ID = ? AND d.TIPO = 'S' AND UPPER(TRIM(d.CLAVE)) = ? AND e.ALMACEN_ID <> ? AND e.EXISTENCIA > 0""",
                (articulo_id, _t(serie).upper(), almacen_id))
    return [{"almacen_id": a, "almacen": _t(n) or str(a), "existencia": _f(e)} for a, n, e in cur.fetchall()]


def buscar_lote(config, articulo_id, lote, almacen_id=None):
    """Si ese lote/serie ya existe para el artículo (en cualquier almacén): su caducidad.
    Si es serie y ya tiene existencia en otro almacén: dónde está (no se puede meter dos veces)."""
    con = _con(config)
    try:
        cur = con.cursor()
        cur.execute("SELECT FIRST 1 ART_DISCRETO_ID, FECHA, TIPO FROM ARTICULOS_DISCRETOS WHERE ARTICULO_ID = ? AND UPPER(TRIM(CLAVE)) = ?",
                    (articulo_id, _t(lote).upper()))
        r = cur.fetchone()
        otros = _serie_en_otros(cur, articulo_id, lote, almacen_id) if r and _t(r[2]) == "S" and almacen_id else []
        return {"existe": bool(r), "caducidad": _iso(r[1]) if r else None, "serie_en_otro": otros}
    finally:
        con.close()


def _discreto(esq, articulo_id, clave, tipo, caducidad):
    esq.cur.execute("SELECT ART_DISCRETO_ID FROM ARTICULOS_DISCRETOS WHERE ARTICULO_ID = ? AND TIPO = ? AND UPPER(TRIM(CLAVE)) = ?",
                    (articulo_id, tipo, _t(clave).upper()))
    r = esq.cur.fetchone()
    if r:
        return r[0], False
    valores = {"ARTICULO_ID": articulo_id, "CLAVE": _t(clave)[:30], "TIPO": tipo}
    if caducidad:
        valores["FECHA"] = datetime.date.fromisoformat(str(caducidad)[:10])
    return esc._insertar(esq, "ARTICULOS_DISCRETOS", valores, id_col="ART_DISCRETO_ID", generador="ID_CATALOGOS"), True


def _aplicar_sin_lote(esq, con, cur, config, art, almacen_id, sucursal_id, conteo, sin_existencia, descripcion, probar):
    """Producto que no lleva lote ni serie (p. ej. en negativo): queda con la cantidad contada."""
    articulo_id = art["articulo_id"]
    contado = 0.0 if sin_existencia else sum(_f(x.get("cantidad")) for x in (conteo or []))
    if not sin_existencia and not conteo:
        raise esc.ErrorMicrosip("Conteo", "Pon cuántos hay o marca «No hay»")
    if contado < 0:
        raise esc.ErrorMicrosip("Conteo", "No puede haber cantidades negativas")
    exis_antes, costo = mpp.existencia(cur, articulo_id, almacen_id)
    costo = _costo(cur, articulo_id, almacen_id, costo)
    delta = round(contado - exis_antes, 6)
    resultado = {"probar": probar, "base_pruebas": bool(config.get("_pruebas")), "articulo": art["nombre"], "clave": art["clave"],
                 "existencia_antes": exis_antes, "entrada": None, "salida": None, "sin_asignar": 0.0,
                 "movimientos": [{"disc": None, "lote": "(no lleva lote)", "antes": exis_antes, "despues": contado, "delta": delta, "nuevo": False}]}
    if abs(delta) < 0.001:
        con.rollback()
        resultado.update(guardado=False, sin_cambios=True, movimientos=[])
        return resultado
    if costo <= 0 and delta > 0:
        resultado["avisos"] = ["No encontré costo de este artículo en el almacén: la entrada va a costo 0. Revisa el costo en Microsip después."]
    conc, nat, llave = (CONCEPTO_ENTRADA, "E", "entrada") if delta > 0 else (CONCEPTO_SALIDA, "S", "salida")
    pl, pld = mpp._plantilla(esq, conc, almacen_id)
    if sucursal_id:
        pl = dict(pl, SUCURSAL_ID=sucursal_id)
    folio = mpp._folio(esq, conc, pl, bool(sucursal_id))
    uds = abs(delta)
    doc, det = mpp._documento(esq, conc, nat, almacen_id, folio, f"{_t(descripcion) or 'Inventario físico'} (tickets-ti)", pl, pld,
                              {"ARTICULO_ID": articulo_id, "CLAVE_ARTICULO": art["clave"], "UNIDADES": uds,
                               "COSTO_UNITARIO": round(costo, 6), "COSTO_TOTAL": round(costo * uds, 2)}, [])
    mpp._aplicar(esq, doc)
    cur.execute("SELECT COSTO_TOTAL FROM DOCTOS_IN_DET WHERE DOCTO_IN_DET_ID = ?", (det,))
    r = cur.fetchone()
    resultado[llave] = {"folio": folio, "docto_in_id": doc, "unidades": uds, "costo_total": round(_f(r[0]) if r else costo * uds, 2)}
    exis_despues, _ = mpp.existencia(cur, articulo_id, almacen_id)
    resultado["existencia_despues"] = exis_despues
    if abs(exis_despues - contado) > 0.001:
        con.rollback()
        resultado.update(guardado=False, problemas=[f"quedó en {exis_despues:g}"],
                         error=f"Microsip dejó la existencia en {exis_despues:g} (debía quedar {contado:g}). No se guardó nada.")
        return resultado
    resultado["problemas"] = []
    if probar:
        con.rollback()
        resultado["guardado"] = False
    else:
        con.commit()
        resultado["guardado"] = True
    return resultado


def aplicar(config, **kw):
    """Inventario físico de un producto (ver _aplicar) + aviso si queda menos que lo comprometido en pedidos."""
    r = _aplicar(config, **kw)
    try:
        con = _con(config)
        try:
            cur = con.cursor()
            comp, pedidos = comprometido(cur, kw["almacen_id"], kw["articulo_id"])
            if kw.get("sin_traspasos"):
                r["traspasos_pendientes"] = sorted({x["folio"] for x in sin_recibir(cur, kw["almacen_id"], kw["articulo_id"])})
        finally:
            con.close()
    except Exception:
        comp, pedidos = 0.0, []
    if comp > 0:
        r["comprometido"] = comp
        queda = r.get("existencia_despues")
        if queda is None:
            queda = sum(m["despues"] for m in r.get("movimientos") or []) if not r.get("sin_cambios") else r.get("existencia_antes")
        if queda is not None and queda < comp:
            r.setdefault("avisos", []).append(f"Hay {comp:g} comprometidas en pedidos o traspasos por enviar ({', '.join(pedidos[:4])}) y queda {queda:g}: "
                                              "esos pedidos no se podrán surtir completos. ¿Contaste también lo apartado?")
    return r


def _aplicar(config, *, almacen_id, sucursal_id=None, articulo_id, conteo=None, sin_existencia=False,
            usuario=None, descripcion="", probar=False, sin_traspasos=False):
    """conteo = [{"lote": "...", "cantidad": n, "caducidad": "AAAA-MM-DD"|None}] → deja el producto así en ese almacén."""
    con = esc._conectar(config)
    try:
        cur = con.cursor()
        esq = esc._Esquema(cur, usuario)
        art = _articulos(cur, [articulo_id]).get(articulo_id)
        if not art:
            raise esc.ErrorMicrosip("Artículo", "No encontré el artículo en Microsip")
        pend = sin_recibir(cur, almacen_id, articulo_id)
        if pend and not sin_traspasos:
            raise esc.ErrorMicrosip("Traspaso sin recibir", "Este producto viene en " + ", ".join(x["folio"] for x in pend) +
                                    ", que todavía no se recibe. Recíbelo primero en Microsip, o confirma que NO estás contando "
                                    "esa mercancía (si la cuentas, al recibir el traspaso la existencia queda al doble).")
        tipo = art["seguimiento"]
        if tipo not in ("L", "S"):
            return _aplicar_sin_lote(esq, con, cur, config, art, almacen_id, sucursal_id, conteo, sin_existencia, descripcion, probar)
        # Lo contado
        objetivo, cads = {}, {}
        if not sin_existencia:
            for x in conteo or []:
                clave = _t(x.get("lote"))
                cant = _f(x.get("cantidad"))
                if not clave:
                    raise esc.ErrorMicrosip("Conteo", "Hay un renglón sin lote/serie")
                if clave.upper() in MALOS:
                    raise esc.ErrorMicrosip("Conteo", f"«{clave}» no es un lote real: escanea el lote que trae el producto")
                if cant < 0:
                    raise esc.ErrorMicrosip("Conteo", "No puede haber cantidades negativas")
                if tipo == "S" and cant not in (0, 1):
                    raise esc.ErrorMicrosip("Conteo", f"La serie {clave} solo puede ser 1")
                k = clave.upper()
                objetivo[k] = objetivo.get(k, 0) + cant
                if x.get("caducidad"):
                    cads[k] = str(x["caducidad"])[:10]
                cads.setdefault(k + "#", clave)
            if not objetivo:
                raise esc.ErrorMicrosip("Conteo", "No contaste nada: escanea los lotes o marca «No hay»")
        actuales = _discretos(cur, articulo_id, almacen_id)
        if tipo == "S":   # una serie es una sola pieza: si ya está en otro almacén no se puede meter aquí
            ya_aqui = {x["lote"].upper() for x in actuales if x["existencia"] > 0}
            dup = []
            for k, cant in objetivo.items():
                if cant > 0 and k not in ya_aqui:
                    for o in _serie_en_otros(cur, articulo_id, k, almacen_id):
                        dup.append(f"{cads.get(k + '#', k)} está en {o['almacen']}")
            if dup:
                raise esc.ErrorMicrosip("Serie duplicada", "; ".join(dup) + ". Una serie no puede estar en dos almacenes: haz el traspaso "
                                        "desde ese almacén (o su inventario físico) y luego vuelve a contar aquí.")
        exis_antes, costo = mpp.existencia(cur, articulo_id, almacen_id)
        costo = _costo(cur, articulo_id, almacen_id, costo)
        por_clave = {x["lote"].upper(): x for x in actuales}
        movs = []   # (disc_id, clave, antes, despues, delta)
        for k in set(por_clave) | set(objetivo):
            act = por_clave.get(k)
            antes = act["existencia"] if act else 0.0
            despues = objetivo.get(k, 0.0)
            if abs(despues - antes) < 1e-9:
                continue
            if act:
                disc = act["art_discreto_id"]
            else:
                disc, _n = _discreto(esq, articulo_id, cads.get(k + "#", k), tipo, cads.get(k))
            movs.append({"disc": disc, "lote": act["lote"] if act else cads.get(k + "#", k), "antes": antes, "despues": despues,
                         "delta": despues - antes, "nuevo": not act})
        # Existencia que Microsip tiene sin ningún lote (capas ≠ suma de lotes): se ajusta en el renglón, sin desglose.
        total_contado = sum(objetivo.values())
        extra = round((total_contado - exis_antes) - sum(m["delta"] for m in movs), 6)
        resultado = {"probar": probar, "base_pruebas": bool(config.get("_pruebas")), "articulo": art["nombre"], "clave": art["clave"],
                     "existencia_antes": exis_antes, "movimientos": sorted(movs, key=lambda m: m["delta"]), "entrada": None, "salida": None,
                     "sin_asignar": -extra}
        if costo <= 0 and any(m["delta"] > 0 for m in movs):
            resultado["avisos"] = ["No encontré costo de este artículo en el almacén: la entrada va a costo 0. "
                                   "Revisa el costo en Microsip después (o haz primero una compra/traspaso con costo)."]
        if abs(extra) > 0.001:
            movs.append({"disc": None, "lote": f"(sin {'serie' if tipo == 'S' else 'lote'} asignado)", "antes": -extra, "despues": 0.0,
                         "delta": extra, "nuevo": False})
            resultado["movimientos"] = sorted(movs, key=lambda m: m["delta"])
        if not movs:
            resultado.update(guardado=False, sin_cambios=True)
            con.rollback()
            return resultado
        texto = _t(descripcion) or "Inventario físico"
        for conc, nat, signo, llave in ((CONCEPTO_ENTRADA, "E", 1, "entrada"), (CONCEPTO_SALIDA, "S", -1, "salida")):
            parte = [m for m in movs if m["delta"] * signo > 0]
            if not parte:
                continue
            pl, pld = mpp._plantilla(esq, conc, almacen_id)
            if sucursal_id:
                pl = dict(pl, SUCURSAL_ID=sucursal_id)
            folio = mpp._folio(esq, conc, pl, bool(sucursal_id))
            uds = sum(abs(m["delta"]) for m in parte)
            doc, det = mpp._documento(esq, conc, nat, almacen_id, folio, f"{texto} (tickets-ti)", pl, pld,
                                      {"ARTICULO_ID": articulo_id, "CLAVE_ARTICULO": art["clave"], "UNIDADES": uds,
                                       "COSTO_UNITARIO": round(costo, 6), "COSTO_TOTAL": round(costo * uds, 2)},
                                      [(m["disc"], abs(m["delta"])) for m in parte if m["disc"]])
            mpp._aplicar(esq, doc)
            cur.execute("SELECT COSTO_TOTAL FROM DOCTOS_IN_DET WHERE DOCTO_IN_DET_ID = ?", (det,))
            r = cur.fetchone()
            resultado[llave] = {"folio": folio, "docto_in_id": doc, "unidades": uds, "costo_total": round(_f(r[0]) if r else costo * uds, 2)}
        # Revisión lote por lote
        problemas = []
        for m in movs:
            if not m["disc"]:
                continue
            real = mpp._exis_lote(cur, m["disc"], almacen_id)
            if abs(real - m["despues"]) > 0.001:
                problemas.append(f"{m['lote']} quedó en {real:g} (debía quedar {m['despues']:g})")
        exis_despues, _ = mpp.existencia(cur, articulo_id, almacen_id)
        esperado = total_contado
        if abs(exis_despues - esperado) > 0.001:
            problemas.append(f"la existencia quedó en {exis_despues:g} (debía quedar {esperado:g})")
        resultado.update(existencia_despues=exis_despues, problemas=problemas)
        if problemas:
            con.rollback()
            resultado.update(guardado=False, error="Microsip no dejó la existencia como se contó (" + "; ".join(problemas) + "). No se guardó nada.")
            return resultado
        if probar:
            con.rollback()
            resultado["guardado"] = False
        else:
            con.commit()
            resultado["guardado"] = True
        return resultado
    except Exception:
        try:
            con.rollback()
        except Exception:
            pass
        raise
    finally:
        con.close()
