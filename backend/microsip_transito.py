"""Inventarios físicos → 🚚 Tránsito: lo que se quedó en «Traspaso sucursal - Mercancía en tránsito» por recepciones
con observación (faltantes) y traspasos enviados que no se han recibido.

Cómo lo hace Microsip (visto en la base real):
- Envío: DOCTO_IN «Traspaso (salida)» del almacén origen al almacén de tránsito (TRASPASOS_IN.DOCTO_IN_ID).
- Recepción con el escáner: DOCTO_IN «Traspaso (salida)» del almacén de tránsito al destino (DOCTO_IN_ID_RECEP).
  Lo que no se escaneó queda en tránsito y la diferencia queda en OBSERVACIONES_VERIF_ART (RESUELTA = false).
- Resolver como merma: DOCTO_IN «Merma por tránsito» (salida del almacén de tránsito, sucursal «Mercancía en tránsito»,
  serie MC) + OBS_RESUELTAS_TRASPASO_IN (+ _DISC por lote) + AJUSTES_TRASPASO_IN tipo «M», y la observación RESUELTA.
Aquí se hace lo mismo. Al final se revisa la existencia de cada lote en tránsito; si no cuadra, ROLLBACK.
"""
import datetime

import microsip_escritura as esc
import microsip_paquete_piezas as mpp
from microsip_paquete_piezas import _t, _f, _iso

MERMA = "MERMA POR TRÁNSITO"


def _resuelta(v):
    return v is True or str(v).strip().upper() in ("S", "1", "T", "TRUE")


def _almacen_transito(cur):
    cur.execute("SELECT ALMACEN_ID, NOMBRE FROM ALMACENES")
    for a, n in cur.fetchall():
        if "TRANSITO" in _t(n).upper().replace("Á", "A") or "TRÁNSITO" in _t(n).upper():
            return a
    return None


def _concepto_merma(cur):
    cur.execute("SELECT CONCEPTO_IN_ID, NOMBRE, NATURALEZA FROM CONCEPTOS_IN")
    for c, n, nat in cur.fetchall():
        nn = _t(n).upper().replace("Á", "A")
        if "MERMA" in nn and "TRANSITO" in nn and _t(nat) == "S":
            return c
    raise esc.ErrorMicrosip("Conceptos", "No existe el concepto «Merma por tránsito» en esta base de Microsip")


def _por_articulo(cur, docto_id):
    """{articulo_id: {"unidades", "costo", "lotes": {art_discreto_id: unidades}}} de un DOCTO_IN."""
    out = {}
    if not docto_id:
        return out
    # Solo el renglón de salida: los traspasos de Microsip traen dos renglones por artículo (salida del almacén de donde
    # sale y entrada al almacén a donde llega); contar los dos duplica las unidades.
    cur.execute("SELECT DOCTO_IN_DET_ID, ARTICULO_ID, UNIDADES, COSTO_UNITARIO FROM DOCTOS_IN_DET WHERE DOCTO_IN_ID = ? AND TIPO_MOVTO = 'S'", (docto_id,))
    dets = cur.fetchall()
    for det, art, uds, costo in dets:
        x = out.setdefault(art, {"unidades": 0.0, "costo": 0.0, "lotes": {}})
        x["unidades"] += _f(uds)
        x["costo"] = x["costo"] or _f(costo)
        cur.execute("SELECT ART_DISCRETO_ID, UNIDADES FROM DESGLOSE_EN_DISCRETOS WHERE DOCTO_IN_DET_ID = ?", (det,))
        for d, u in cur.fetchall():
            x["lotes"][d] = x["lotes"].get(d, 0.0) + _f(u)
    return out


def _sobrantes(cur, tr, transito):
    """Lo que de ese traspaso sigue en tránsito: enviado − recibido − mermas ya hechas, sin pasar de lo que hay en tránsito."""
    env = _por_articulo(cur, tr["envio"])
    rec = _por_articulo(cur, tr["recepcion"])
    cur.execute("SELECT DOCTO_IN_ID FROM AJUSTES_TRASPASO_IN WHERE TRASPASO_IN_ID = ? AND TIPO = 'M'", (tr["id"],))
    mermas = [_por_articulo(cur, d) for (d,) in cur.fetchall()]
    out = []
    for art, e in env.items():
        r = rec.get(art, {"unidades": 0.0, "lotes": {}})
        m_uds = sum(m.get(art, {}).get("unidades", 0.0) for m in mermas)
        falta = round(e["unidades"] - r["unidades"] - m_uds, 6)
        if falta <= 0.0001:
            continue
        lotes = []
        if e["lotes"]:
            for d, u in e["lotes"].items():
                q = u - r["lotes"].get(d, 0.0) - sum(m.get(art, {}).get("lotes", {}).get(d, 0.0) for m in mermas)
                if q > 0.0001:
                    cur.execute("SELECT COALESCE(SUM(EXISTENCIA), 0) FROM EXIS_DISCRETOS WHERE ART_DISCRETO_ID = ? AND ALMACEN_ID = ?", (d, transito))
                    hay = _f(cur.fetchone()[0])
                    q = min(q, hay)
                    if q > 0.0001:
                        cur.execute("SELECT TRIM(CLAVE), FECHA FROM ARTICULOS_DISCRETOS WHERE ART_DISCRETO_ID = ?", (d,))
                        c = cur.fetchone() or ("", None)
                        lotes.append({"art_discreto_id": d, "lote": _t(c[0]), "caducidad": _iso(c[1]), "unidades": q})
            falta = sum(x["unidades"] for x in lotes)
        else:
            hay, _c = mpp.existencia(cur, art, transito)
            falta = min(falta, hay)
        if falta > 0.0001:
            out.append({"articulo_id": art, "unidades": round(falta, 6), "costo": e["costo"], "lotes": lotes})
    return out


def _traspasos(cur, almacen_id, solo_id=None):
    sql = """SELECT TRASPASO_IN_ID, FOLIO, FECHA, ESTATUS, ALMACEN_ORIGEN_ID, ALMACEN_DESTINO_ID, DOCTO_IN_ID, DOCTO_IN_ID_RECEP
             FROM TRASPASOS_IN WHERE """ + ("TRASPASO_IN_ID = ?" if solo_id else "ALMACEN_DESTINO_ID = ?")
    cur.execute(sql, (solo_id or almacen_id,))
    return [{"id": i, "folio": _t(f), "fecha": _iso(fe), "estatus": _t(s), "origen_id": o, "destino_id": d, "envio": e, "recepcion": r}
            for i, f, fe, s, o, d, e, r in cur.fetchall()]


def _observaciones(cur, ids):
    out = {}
    for i in range(0, len(ids), 300):
        parte = ids[i:i + 300]
        cur.execute(f"""SELECT OBSERVACION_VERIF_ART_ID, DOCTO_ID, ARTICULO_ID, UNID_ESPERADAS, UNID_ACEPTADAS, DIF_EN_DISCRETOS,
                               RESUELTA, OBSERVACIONES FROM OBSERVACIONES_VERIF_ART
                        WHERE NOM_TABLA = 'TRASPASOS_IN' AND DOCTO_ID IN ({','.join('?' * len(parte))})""", parte)
        for oid, doc, art, esp, ace, dif, res, txt in cur.fetchall():
            out.setdefault(doc, []).append({"id": oid, "articulo_id": art, "esperadas": _f(esp), "aceptadas": _f(ace),
                                            "dif_lotes": _resuelta(dif), "resuelta": _resuelta(res), "comentario": _t(txt).strip()})
    return out


def _nombres(cur, tabla, col_id, ids, col="NOMBRE"):
    out = {}
    ids = list({x for x in ids if x})
    for i in range(0, len(ids), 300):
        parte = ids[i:i + 300]
        cur.execute(f"SELECT {col_id}, {col} FROM {tabla} WHERE {col_id} IN ({','.join('?' * len(parte))})", parte)
        out.update({a: _t(n) for a, n in cur.fetchall()})
    return out


_SQL_OBS = """SELECT o.OBSERVACION_VERIF_ART_ID, o.DOCTO_ID, o.ARTICULO_ID, o.UNID_ESPERADAS, o.UNID_ACEPTADAS, o.DIF_EN_DISCRETOS,
                     o.RESUELTA, o.OBSERVACIONES, t.FOLIO, t.FECHA, t.ALMACEN_ORIGEN_ID
              FROM OBSERVACIONES_VERIF_ART o JOIN TRASPASOS_IN t ON t.TRASPASO_IN_ID = o.DOCTO_ID
              WHERE o.NOM_TABLA = 'TRASPASOS_IN' AND t.ALMACEN_DESTINO_ID = ? AND t.ESTATUS = 'R'"""
_SQL_PEND = """ AND (o.RESUELTA IS DISTINCT FROM TRUE
                    OR (o.UNID_ESPERADAS > o.UNID_ACEPTADAS AND NOT EXISTS (SELECT 1 FROM OBS_RESUELTAS_TRASPASO_IN r
                                                                           WHERE r.OBSERVACION_FALTANTE_ID = o.OBSERVACION_VERIF_ART_ID)))"""


def pendientes(config, almacen_id):
    """Rápido (pocas consultas): traspasos recibidos en ese almacén con observación sin resolver o con faltante que nunca se
    mandó a merma, y los enviados que no se han recibido. Lo que sigue en tránsito de cada traspaso se calcula aparte
    (sobrantes_traspaso), al abrirlo o al resolverlo."""
    con = esc._conectar(dict(config, _escritura_bloqueada=None))
    try:
        cur = con.cursor()
        try:
            cur.execute(_SQL_OBS + _SQL_PEND, (almacen_id,))
            filas = cur.fetchall()
            ya = None
        except Exception:
            # Por si RESUELTA no es BOOLEAN en esta base: se filtra aquí.
            cur.execute(_SQL_OBS, (almacen_id,))
            filas = cur.fetchall()
            ya = set()
            ids_f = [f[0] for f in filas if _f(f[3]) > _f(f[4])]
            for i in range(0, len(ids_f), 300):
                parte = ids_f[i:i + 300]
                cur.execute(f"SELECT OBSERVACION_FALTANTE_ID FROM OBS_RESUELTAS_TRASPASO_IN WHERE OBSERVACION_FALTANTE_ID IN ({','.join('?' * len(parte))})", parte)
                ya.update(r[0] for r in cur.fetchall())
        por = {}
        for oid, doc, art, esp, ace, dif, res, txt, folio, fecha, origen in filas:
            resuelta = _resuelta(res)
            faltante = _f(esp) > _f(ace)
            if ya is not None and resuelta and not (faltante and oid not in ya):
                continue
            t = por.setdefault(doc, {"id": doc, "folio": _t(folio), "fecha": _iso(fecha), "origen_id": origen, "observaciones": [],
                                     "faltante": 0.0, "sobrantes": None, "valor": None})
            t["observaciones"].append({"id": oid, "articulo_id": art, "esperadas": _f(esp), "aceptadas": _f(ace), "dif_lotes": _resuelta(dif),
                                       "resuelta": resuelta, "comentario": _t(txt).strip()})
            if faltante:
                t["faltante"] += _f(esp) - _f(ace)
        lista = sorted(por.values(), key=lambda t: t["fecha"] or "")
        # enviados sin recibir: una sola consulta
        cur.execute("""SELECT t.FOLIO, t.FECHA, t.ALMACEN_ORIGEN_ID, COUNT(d.DOCTO_IN_DET_ID), COALESCE(SUM(d.UNIDADES), 0), COALESCE(SUM(d.COSTO_TOTAL), 0)
                       FROM TRASPASOS_IN t LEFT JOIN DOCTOS_IN_DET d ON d.DOCTO_IN_ID = t.DOCTO_IN_ID
                            AND d.TIPO_MOVTO = 'S' AND d.ALMACEN_ID = t.ALMACEN_ORIGEN_ID
                       WHERE t.ESTATUS = 'E' AND t.ALMACEN_DESTINO_ID = ?
                       GROUP BY t.FOLIO, t.FECHA, t.ALMACEN_ORIGEN_ID""", (almacen_id,))
        hoy = esc._ahora().date()
        sin_recibir = []
        for f, fe, o, n, u, v in cur.fetchall():
            d = fe if isinstance(fe, datetime.date) else (datetime.date.fromisoformat(str(fe)[:10]) if fe else hoy)
            sin_recibir.append({"folio": _t(f), "fecha": _iso(fe), "dias": (hoy - d).days, "origen_id": o,
                                "articulos": int(n or 0), "unidades": _f(u), "valor": round(_f(v), 2)})
        sin_recibir.sort(key=lambda t: -t["dias"])
        arts = _nombres(cur, "ARTICULOS", "ARTICULO_ID", [x["articulo_id"] for t in lista for x in t["observaciones"]])
        alms = _nombres(cur, "ALMACENES", "ALMACEN_ID", [t["origen_id"] for t in lista + sin_recibir])
        for t in lista + sin_recibir:
            t["origen"] = alms.get(t["origen_id"], str(t["origen_id"]))
        for t in lista:
            for x in t["observaciones"]:
                x["nombre"] = arts.get(x["articulo_id"], str(x["articulo_id"]))
        return {"traspasos": lista, "sin_recibir": sin_recibir}
    finally:
        con.close()


def sobrantes_traspaso(config, traspaso_id, almacen_id):
    """Lo que de ese traspaso sigue en «Mercancía en tránsito», por artículo y lote, con su valor."""
    con = esc._conectar(dict(config, _escritura_bloqueada=None))
    try:
        cur = con.cursor()
        trs = _traspasos(cur, None, traspaso_id)
        if not trs or trs[0]["destino_id"] != almacen_id:
            raise esc.ErrorMicrosip("Traspaso", "Ese traspaso no es para el almacén de tu sucursal")
        transito = _almacen_transito(cur)
        sob = _sobrantes(cur, trs[0], transito) if transito else []
        arts = _nombres(cur, "ARTICULOS", "ARTICULO_ID", [x["articulo_id"] for x in sob])
        for x in sob:
            x["nombre"] = arts.get(x["articulo_id"], str(x["articulo_id"]))
        return {"sobrantes": sob, "valor": round(sum(x["unidades"] * x["costo"] for x in sob), 2)}
    finally:
        con.close()


def resolver(config, *, traspaso_id, almacen_id, usuario=None, probar=False):
    """Lo que falta de ese traspaso sale de tránsito como «Merma por tránsito» y sus observaciones quedan resueltas."""
    con = esc._conectar(config)
    try:
        cur = con.cursor()
        esq = esc._Esquema(cur, usuario)
        trs = _traspasos(cur, None, traspaso_id)
        if not trs:
            raise esc.ErrorMicrosip("Traspaso", "No encontré el traspaso en Microsip")
        t = trs[0]
        if t["destino_id"] != almacen_id:
            raise esc.ErrorMicrosip("Traspaso", "Ese traspaso no es para el almacén de tu sucursal")
        if t["estatus"] != "R":
            raise esc.ErrorMicrosip("Traspaso", "Ese traspaso todavía no se recibe: recíbelo primero en Microsip")
        transito = _almacen_transito(cur)
        if not transito:
            raise esc.ErrorMicrosip("Almacén", "No encontré el almacén de mercancía en tránsito")
        obs = _observaciones(cur, [t["id"]]).get(t["id"], [])
        sob = _sobrantes(cur, t, transito)
        ahora = esc._ahora()
        resultado = {"probar": probar, "base_pruebas": bool(config.get("_pruebas")), "folio_traspaso": t["folio"], "merma": None,
                     "observaciones": len([o for o in obs if not o["resuelta"]]), "sobrantes": sob}
        antes = {}
        if sob:
            conc = _concepto_merma(cur)
            pl, pld = mpp._plantilla(esq, conc, transito)
            folio = mpp._folio(esq, conc, pl)
            texto = f"Ajuste de salida por mermas en tránsito del traspaso entre sucursales: {t['folio']} (tickets-ti)"
            hdr = {"CONCEPTO_IN_ID": conc, "ALMACEN_ID": transito, "FOLIO": folio, "FECHA": ahora.date(), "NATURALEZA_CONCEPTO": "S",
                   "DESCRIPCION": texto, "APLICADO": "N", "CANCELADO": "N", "CONTABILIZADO": "N", "SISTEMA_ORIGEN": "IN",
                   "ALMACEN_DESTINO_ID": None, "FECHA_HORA_CREACION": ahora, "FECHA_HORA_ULT_MODIF": ahora,
                   "USUARIO_CREADOR": esq.usuario, "USUARIO_ULT_MODIF": esq.usuario, "SUCURSAL_ID": pl.get("SUCURSAL_ID")}
            doc = esc._insertar(esq, "DOCTOS_IN", hdr, plantilla=pl, copiar=("FORMA_EMITIDA",), id_col="DOCTO_IN_ID", generador="ID_DOCTOS")
            claves = {}
            total = 0.0
            for s in sob:
                cur.execute("SELECT FIRST 1 CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID = ?", (s["articulo_id"],))
                r = cur.fetchone()
                claves[s["articulo_id"]] = _t(r[0]) if r else ""
                costo = s["costo"]
                if costo <= 0:
                    costo = mpp.existencia(cur, s["articulo_id"], transito)[1] or mpp._costo_ultimo(cur, s["articulo_id"], transito)
                det = esc._insertar(esq, "DOCTOS_IN_DET", {"DOCTO_IN_ID": doc, "ALMACEN_ID": transito, "CONCEPTO_IN_ID": conc, "TIPO_MOVTO": "S",
                                                           "FECHA": ahora.date(), "APLICADO": "N", "CANCELADO": "N", "ARTICULO_ID": s["articulo_id"],
                                                           "CLAVE_ARTICULO": claves[s["articulo_id"]], "UNIDADES": s["unidades"],
                                                           "COSTO_UNITARIO": round(costo, 6), "COSTO_TOTAL": round(costo * s["unidades"], 2)},
                                    plantilla=pld, copiar=("METODO_COSTEO", "COSTEO_PEND", "PEDIMENTO_PEND", "ROL"),
                                    id_col="DOCTO_IN_DET_ID", generador="ID_DOCTOS")
                total += costo * s["unidades"]
                s["det"] = det
                for l in s["lotes"]:
                    esc._insertar(esq, "DESGLOSE_EN_DISCRETOS", {"DOCTO_IN_DET_ID": det, "ART_DISCRETO_ID": l["art_discreto_id"], "UNIDADES": l["unidades"]},
                                  id_col="DESGLOSE_DISCRETO_ID", generador="ID_DOCTOS")
                    antes[l["art_discreto_id"]] = mpp._exis_lote(cur, l["art_discreto_id"], transito)
                if not s["lotes"]:
                    antes[("art", s["articulo_id"])] = mpp.existencia(cur, s["articulo_id"], transito)[0]
            mpp._aplicar(esq, doc)
            # Revisión: ¿salió de tránsito lo que debía?
            problemas = []
            for s in sob:
                for l in s["lotes"]:
                    d = mpp._exis_lote(cur, l["art_discreto_id"], transito)
                    if abs((antes[l["art_discreto_id"]] - d) - l["unidades"]) > 0.001:
                        problemas.append(f"{s['nombre'] if 'nombre' in s else s['articulo_id']} lote {l['lote']}: {antes[l['art_discreto_id']]:g} → {d:g}")
                if not s["lotes"]:
                    d = mpp.existencia(cur, s["articulo_id"], transito)[0]
                    if abs((antes[("art", s["articulo_id"])] - d) - s["unidades"]) > 0.001:
                        problemas.append(f"artículo {s['articulo_id']}: {antes[('art', s['articulo_id'])]:g} → {d:g}")
            if problemas:
                con.rollback()
                resultado.update(guardado=False, error="Microsip no sacó de tránsito lo esperado (" + "; ".join(problemas) + "). No se guardó nada.")
                return resultado
            esc._insertar(esq, "AJUSTES_TRASPASO_IN", {"TRASPASO_IN_ID": t["id"], "TIPO": "M", "DOCTO_IN_ID": doc}, id_col="AJUSTE_TRASPASO_ID")
            for s in sob:
                o = next((x for x in obs if x["articulo_id"] == s["articulo_id"] and x["esperadas"] > x["aceptadas"]), None) or \
                    next((x for x in obs if x["articulo_id"] == s["articulo_id"]), None)
                if not o:
                    continue
                rid = esc._insertar(esq, "OBS_RESUELTAS_TRASPASO_IN",
                                    {"OBSERVACION_FALTANTE_ID": o["id"], "UNIDADES": s["unidades"], "ES_MERMA": True,
                                     "DOCTO_IN_DET_AJUSTE_SAL_ID": s["det"], "USUARIO_RESUELVE": esq.usuario, "FECHA_HORA_RESUELTA": ahora},
                                    id_col="OBS_RESUELTA_TRASPASO_IN_ID")
                for l in s["lotes"]:
                    esc._insertar(esq, "OBS_RESUELTAS_TRASP_IN_DISC", {"OBS_RESUELTA_TRASPASO_IN_ID": rid, "ART_DISCRETO_ID": l["art_discreto_id"],
                                                                       "UNIDADES": l["unidades"]}, id_col="OBS_RESUELTA_TRASP_IN_DISC_ID")
            resultado["merma"] = {"folio": folio, "docto_in_id": doc, "unidades": sum(s["unidades"] for s in sob), "costo_total": round(total, 2)}
        for o in obs:
            if not o["resuelta"]:
                cur.execute("UPDATE OBSERVACIONES_VERIF_ART SET RESUELTA = ?, USUARIO_RESUELVE = ?, FECHA_HORA_RESUELTA = ? "
                            "WHERE OBSERVACION_VERIF_ART_ID = ?", (True, esq.usuario, ahora, o["id"]))
        if not sob and not resultado["observaciones"]:
            con.rollback()
            resultado.update(guardado=False, sin_cambios=True)
            return resultado
        for s in sob:
            s.pop("det", None)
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


def sin_recibir_todos(config):
    """Todos los traspasos ENVIADOS que no se han recibido (estatus E), de todos los almacenes."""
    con = esc._conectar(dict(config, _escritura_bloqueada=None))
    try:
        cur = con.cursor()
        cur.execute("""SELECT t.TRASPASO_IN_ID, t.FOLIO, t.FECHA, t.ALMACEN_ORIGEN_ID, t.ALMACEN_DESTINO_ID,
                              COUNT(d.DOCTO_IN_DET_ID), COALESCE(SUM(d.UNIDADES), 0), COALESCE(SUM(d.COSTO_TOTAL), 0)
                       FROM TRASPASOS_IN t LEFT JOIN DOCTOS_IN_DET d ON d.DOCTO_IN_ID = t.DOCTO_IN_ID
                            AND d.TIPO_MOVTO = 'S' AND d.ALMACEN_ID = t.ALMACEN_ORIGEN_ID
                       WHERE t.ESTATUS = 'E'
                       GROUP BY t.TRASPASO_IN_ID, t.FOLIO, t.FECHA, t.ALMACEN_ORIGEN_ID, t.ALMACEN_DESTINO_ID""")
        filas = cur.fetchall()
        alms = _nombres(cur, "ALMACENES", "ALMACEN_ID", [f[3] for f in filas] + [f[4] for f in filas])
        hoy = esc._ahora().date()
        out = []
        for i, f, fe, o, d, n, u, v in filas:
            fecha = fe if isinstance(fe, datetime.date) else (datetime.date.fromisoformat(str(fe)[:10]) if fe else hoy)
            out.append({"id": i, "folio": _t(f), "fecha": _iso(fe), "dias": (hoy - fecha).days, "origen_id": o, "origen": alms.get(o, str(o)),
                        "destino_id": d, "destino": alms.get(d, str(d)), "articulos": int(n or 0), "unidades": _f(u), "valor": round(_f(v), 2)})
        out.sort(key=lambda x: -x["dias"])
        return out
    finally:
        con.close()


# ---------------------------------------------------------------- limpieza de tránsito (sobrante sin traspaso pendiente)

def _pendientes_obs_total(cur):
    """Cuántas observaciones de recepción siguen SIN RESOLVER en Microsip en toda la empresa (traspasos recibidos).
    Las que alguien ya marcó como resueltas en Microsip no cuentan aunque nunca se haya hecho merma: lo que haya quedado de
    ellas en tránsito es justo el sobrante que se limpia aquí."""
    try:
        cur.execute("""SELECT COUNT(*) FROM OBSERVACIONES_VERIF_ART o JOIN TRASPASOS_IN t ON t.TRASPASO_IN_ID = o.DOCTO_ID
                       WHERE o.NOM_TABLA = 'TRASPASOS_IN' AND t.ESTATUS = 'R' AND o.RESUELTA IS DISTINCT FROM TRUE""")
        return int(cur.fetchone()[0] or 0)
    except Exception:
        return -1


def _existencias_almacen(cur, almacen_id):
    """{articulo_id: (existencia, valor)} de un almacén. La existencia es la de Microsip (SALDOS_IN); el valor es
    existencia × costo promedio de las capas. Las capas pueden estar descuadradas (capas con piezas que la existencia
    ya no tiene), así que la existencia nunca se toma de las capas."""
    cur.execute("""SELECT ARTICULO_ID, SUM(ENTRADAS_UNIDADES - SALIDAS_UNIDADES) FROM SALDOS_IN WHERE ALMACEN_ID = ?
                   GROUP BY ARTICULO_ID""", (almacen_id,))
    ex = {a: round(_f(e), 6) for a, e in cur.fetchall()}
    cur.execute("""SELECT ARTICULO_ID, SUM(EXISTENCIA), SUM(VALOR_TOTAL) FROM CAPAS_COSTOS
                   WHERE ALMACEN_ID = ? AND CAPA_AGOTADA = 'N' GROUP BY ARTICULO_ID""", (almacen_id,))
    cap = {a: (_f(e), _f(v)) for a, e, v in cur.fetchall()}
    out = {}
    for a, e in ex.items():
        if abs(e) <= 0.0001:
            continue
        ec, vc = cap.get(a, (0.0, 0.0))
        out[a] = (e, (vc / ec) * e if ec > 0 and vc > 0 and e > 0 else 0.0)
    return out


def _sobrante_transito(cur, transito):
    """Lo que hay en tránsito que NO viene en un traspaso enviado sin recibir (estatus E): por artículo, con sus lotes.
    Es lo que quedó de recepciones viejas o de ajustes (p. ej. Z00396089) y ya no corresponde a ningún envío en camino."""
    capas = _existencias_almacen(cur, transito)
    # lo que viene en camino (envíos E): renglón de salida del almacén origen
    cur.execute("""SELECT d.DOCTO_IN_DET_ID, d.ARTICULO_ID, d.UNIDADES FROM TRASPASOS_IN t
                   JOIN DOCTOS_IN_DET d ON d.DOCTO_IN_ID = t.DOCTO_IN_ID
                   WHERE t.ESTATUS = 'E' AND d.TIPO_MOVTO = 'S' AND d.ALMACEN_ID = t.ALMACEN_ORIGEN_ID AND d.ALMACEN_ID <> ?""", (transito,))
    pend, dets = {}, []
    for det, a, u in cur.fetchall():
        pend[a] = pend.get(a, 0.0) + _f(u)
        dets.append(det)
    pend_lote = {}
    for i in range(0, len(dets), 300):
        parte = dets[i:i + 300]
        cur.execute(f"SELECT ART_DISCRETO_ID, SUM(UNIDADES) FROM DESGLOSE_EN_DISCRETOS WHERE DOCTO_IN_DET_ID IN ({','.join('?' * len(parte))}) GROUP BY ART_DISCRETO_ID", parte)
        for d, u in cur.fetchall():
            pend_lote[d] = pend_lote.get(d, 0.0) + _f(u)
    cur.execute("""SELECT e.ART_DISCRETO_ID, d.ARTICULO_ID, TRIM(d.CLAVE), e.EXISTENCIA FROM EXIS_DISCRETOS e
                   JOIN ARTICULOS_DISCRETOS d ON d.ART_DISCRETO_ID = e.ART_DISCRETO_ID
                   WHERE e.ALMACEN_ID = ? AND e.EXISTENCIA > 0""", (transito,))
    lotes = {}
    for disc, a, clave, ex in cur.fetchall():
        q = _f(ex) - pend_lote.get(disc, 0.0)
        if q > 0.0001:
            lotes.setdefault(a, []).append({"art_discreto_id": disc, "lote": _t(clave), "unidades": q})
    out = []
    for a, (ex, valor) in capas.items():
        sob = round(ex - pend.get(a, 0.0), 6)
        if sob <= 0.0001:
            continue
        costo = valor / ex if ex > 0 and valor > 0 else 0.0
        ls, resto = [], sob
        for l in sorted(lotes.get(a, []), key=lambda x: -x["unidades"]):
            if resto <= 0.0001:
                break
            q = min(l["unidades"], resto)
            ls.append({**l, "unidades": round(q, 6)})
            resto -= q
        out.append({"articulo_id": a, "unidades": sob, "costo": costo, "valor": round(sob * costo, 2), "lotes": ls,
                    "sin_lote": round(max(resto, 0.0), 6), "existencia": ex, "en_camino": pend.get(a, 0.0)})
    return out


def limpieza_preview(config):
    con = esc._conectar(dict(config, _escritura_bloqueada=None))
    try:
        cur = con.cursor()
        transito = _almacen_transito(cur)
        if not transito:
            raise esc.ErrorMicrosip("Almacén", "No encontré el almacén de mercancía en tránsito")
        sob = _sobrante_transito(cur, transito)
        arts = _nombres(cur, "ARTICULOS", "ARTICULO_ID", [x["articulo_id"] for x in sob])
        for x in sob:
            x["nombre"] = arts.get(x["articulo_id"], str(x["articulo_id"]))
        sob.sort(key=lambda x: -x["valor"])
        return {"articulos": sob, "valor": round(sum(x["valor"] for x in sob), 2), "unidades": sum(x["unidades"] for x in sob),
                "observaciones_pendientes": _pendientes_obs_total(cur)}
    finally:
        con.close()


def limpieza_aplicar(config, *, articulos, usuario=None, probar=False, forzar=False):
    """Saca de tránsito el sobrante de los artículos elegidos con una «Merma por tránsito» (descripción: Limpieza de tránsito)."""
    con = esc._conectar(config)
    try:
        cur = con.cursor()
        esq = esc._Esquema(cur, usuario)
        transito = _almacen_transito(cur)
        if not transito:
            raise esc.ErrorMicrosip("Almacén", "No encontré el almacén de mercancía en tránsito")
        pend = _pendientes_obs_total(cur)
        if pend > 0 and not forzar:
            raise esc.ErrorMicrosip("Observaciones pendientes", f"Todavía hay {pend} observación(es) de recepción sin resolver. "
                                    "Resuélvelas primero en 🚚 Tránsito (así salen con su traspaso), o marca «continuar de todos modos».")
        elegidos = {int(a) for a in articulos}
        sob = [x for x in _sobrante_transito(cur, transito) if x["articulo_id"] in elegidos]
        resultado = {"probar": probar, "base_pruebas": bool(config.get("_pruebas")), "merma": None, "articulos": len(sob)}
        if not sob:
            con.rollback()
            resultado.update(guardado=False, sin_cambios=True)
            return resultado
        conc = _concepto_merma(cur)
        pl, pld = mpp._plantilla(esq, conc, transito)
        folio = mpp._folio(esq, conc, pl)
        ahora = esc._ahora()
        hdr = {"CONCEPTO_IN_ID": conc, "ALMACEN_ID": transito, "FOLIO": folio, "FECHA": ahora.date(), "NATURALEZA_CONCEPTO": "S",
               "DESCRIPCION": "Limpieza de tránsito: sobrante sin traspaso pendiente (tickets-ti)", "APLICADO": "N", "CANCELADO": "N",
               "CONTABILIZADO": "N", "SISTEMA_ORIGEN": "IN", "ALMACEN_DESTINO_ID": None, "FECHA_HORA_CREACION": ahora,
               "FECHA_HORA_ULT_MODIF": ahora, "USUARIO_CREADOR": esq.usuario, "USUARIO_ULT_MODIF": esq.usuario, "SUCURSAL_ID": pl.get("SUCURSAL_ID")}
        doc = esc._insertar(esq, "DOCTOS_IN", hdr, plantilla=pl, copiar=("FORMA_EMITIDA",), id_col="DOCTO_IN_ID", generador="ID_DOCTOS")
        antes, total = {}, 0.0
        for s in sob:
            cur.execute("SELECT FIRST 1 CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID = ?", (s["articulo_id"],))
            r = cur.fetchone()
            det = esc._insertar(esq, "DOCTOS_IN_DET", {"DOCTO_IN_ID": doc, "ALMACEN_ID": transito, "CONCEPTO_IN_ID": conc, "TIPO_MOVTO": "S",
                                                       "FECHA": ahora.date(), "APLICADO": "N", "CANCELADO": "N", "ARTICULO_ID": s["articulo_id"],
                                                       "CLAVE_ARTICULO": _t(r[0]) if r else "", "UNIDADES": s["unidades"],
                                                       "COSTO_UNITARIO": round(s["costo"], 6), "COSTO_TOTAL": round(s["costo"] * s["unidades"], 2)},
                                plantilla=pld, copiar=("METODO_COSTEO", "COSTEO_PEND", "PEDIMENTO_PEND", "ROL"),
                                id_col="DOCTO_IN_DET_ID", generador="ID_DOCTOS")
            total += s["costo"] * s["unidades"]
            for l in s["lotes"]:
                esc._insertar(esq, "DESGLOSE_EN_DISCRETOS", {"DOCTO_IN_DET_ID": det, "ART_DISCRETO_ID": l["art_discreto_id"], "UNIDADES": l["unidades"]},
                              id_col="DESGLOSE_DISCRETO_ID", generador="ID_DOCTOS")
                antes[l["art_discreto_id"]] = mpp._exis_lote(cur, l["art_discreto_id"], transito)
            antes[("art", s["articulo_id"])] = mpp.existencia(cur, s["articulo_id"], transito)[0]
        mpp._aplicar(esq, doc)
        problemas = []
        for s in sob:
            for l in s["lotes"]:
                d = mpp._exis_lote(cur, l["art_discreto_id"], transito)
                if abs((antes[l["art_discreto_id"]] - d) - l["unidades"]) > 0.001:
                    problemas.append(f"artículo {s['articulo_id']} lote {l['lote']}: {antes[l['art_discreto_id']]:g} → {d:g}")
            d = mpp.existencia(cur, s["articulo_id"], transito)[0]
            if abs((antes[("art", s["articulo_id"])] - d) - s["unidades"]) > 0.001:
                problemas.append(f"artículo {s['articulo_id']}: {antes[('art', s['articulo_id'])]:g} → {d:g}")
        if problemas:
            con.rollback()
            resultado.update(guardado=False, error="Microsip no sacó de tránsito lo esperado (" + "; ".join(problemas[:5]) + "). No se guardó nada.")
            return resultado
        resultado["merma"] = {"folio": folio, "docto_in_id": doc, "unidades": sum(s["unidades"] for s in sob), "costo_total": round(total, 2)}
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


# ---------------------------------------------------------------- 📦 Recepciones (solo consulta, toda la empresa)

def recepciones(config):
    """Todo lo que está pendiente de recepciones entre sucursales, de toda la empresa (solo lectura):
    - observaciones: traspasos con observación sin resolver o faltante que nunca se mandó a merma (cualquier estatus);
    - sin_recibir: traspasos enviados que no se han recibido (estatus E);
    - transito: lo que hay en «Mercancía en tránsito» por artículo: cuánto viene en camino (y a qué almacén) y cuánto
      sobra sin ningún traspaso pendiente."""
    con = esc._conectar(dict(config, _escritura_bloqueada=None))
    try:
        cur = con.cursor()
        base = """SELECT o.OBSERVACION_VERIF_ART_ID, o.DOCTO_ID, o.ARTICULO_ID, o.UNID_ESPERADAS, o.UNID_CAPTURADAS, o.UNID_ACEPTADAS,
                         o.DIF_EN_DISCRETOS, o.RESUELTA, o.OBSERVACIONES, t.FOLIO, t.FECHA, t.ESTATUS, t.ALMACEN_ORIGEN_ID, t.ALMACEN_DESTINO_ID
                  FROM OBSERVACIONES_VERIF_ART o JOIN TRASPASOS_IN t ON t.TRASPASO_IN_ID = o.DOCTO_ID
                  WHERE o.NOM_TABLA = 'TRASPASOS_IN'"""
        try:
            cur.execute(base + " AND o.RESUELTA IS DISTINCT FROM TRUE")
            filas = cur.fetchall()
        except Exception:
            cur.execute(base)
            filas = [f for f in cur.fetchall() if not _resuelta(f[7])]
        hoy = esc._ahora().date()

        def dias(fe):
            d = fe if isinstance(fe, datetime.date) else (datetime.date.fromisoformat(str(fe)[:10]) if fe else hoy)
            return (hoy - d).days

        por = {}
        for oid, doc, art, esp, cap, ace, dif, res, txt, folio, fecha, est, o, d in filas:
            resuelta, faltante = _resuelta(res), _f(esp) > _f(ace)
            t = por.setdefault(doc, {"id": doc, "folio": _t(folio), "fecha": _iso(fecha), "dias": dias(fecha), "estatus": _t(est),
                                     "origen_id": o, "destino_id": d, "observaciones": [], "faltante": 0.0, "sobrante": 0.0})
            tipo = "faltante" if faltante else ("sobrante" if _f(ace) > _f(esp) else ("otro lote" if _resuelta(dif) else "diferencia"))
            t["observaciones"].append({"articulo_id": art, "esperadas": _f(esp), "capturadas": _f(cap), "aceptadas": _f(ace),
                                       "tipo": tipo, "resuelta": resuelta, "comentario": _t(txt).strip()})
            if _t(est) == "C":
                continue   # cancelado: no hay nada en tránsito, solo quedó la observación
            if faltante:
                t["faltante"] += _f(esp) - _f(ace)
            elif _f(ace) > _f(esp):
                t["sobrante"] += _f(ace) - _f(esp)
        obs = sorted(por.values(), key=lambda t: -t["dias"])

        # enviados sin recibir, con su detalle por artículo (renglón de salida del almacén origen)
        cur.execute("""SELECT t.TRASPASO_IN_ID, t.FOLIO, t.FECHA, t.ALMACEN_ORIGEN_ID, t.ALMACEN_DESTINO_ID, d.ARTICULO_ID, d.UNIDADES, d.COSTO_TOTAL
                       FROM TRASPASOS_IN t LEFT JOIN DOCTOS_IN_DET d ON d.DOCTO_IN_ID = t.DOCTO_IN_ID
                            AND d.TIPO_MOVTO = 'S' AND d.ALMACEN_ID = t.ALMACEN_ORIGEN_ID
                       WHERE t.ESTATUS = 'E'""")
        sr, camino = {}, {}
        for tid, folio, fecha, o, d, art, u, v in cur.fetchall():
            t = sr.setdefault(tid, {"id": tid, "folio": _t(folio), "fecha": _iso(fecha), "dias": dias(fecha), "origen_id": o, "destino_id": d,
                                    "articulos": [], "unidades": 0.0, "valor": 0.0})
            if art:
                t["articulos"].append({"articulo_id": art, "unidades": _f(u), "valor": round(_f(v), 2)})
                t["unidades"] += _f(u)
                t["valor"] += _f(v)
                camino.setdefault(art, {}).setdefault(d, 0.0)
                camino[art][d] += _f(u)
        sin_recibir = sorted(sr.values(), key=lambda t: -t["dias"])
        for t in sin_recibir:
            t["valor"] = round(t["valor"], 2)

        # lo que hay en tránsito por artículo
        transito_id = _almacen_transito(cur)
        transito = []
        if transito_id:
            for a, (ex, valor) in _existencias_almacen(cur, transito_id).items():
                costo = valor / ex if ex > 0 and valor > 0 else 0.0
                en_camino = camino.get(a, {})
                tot = sum(en_camino.values())
                transito.append({"articulo_id": a, "existencia": ex, "costo": costo, "valor": round(ex * costo, 2),
                                 "en_camino": tot, "destinos": [{"almacen_id": k, "unidades": q} for k, q in en_camino.items()],
                                 "sobrante": round(max(ex - tot, 0.0), 6), "valor_sobrante": round(max(ex - tot, 0.0) * costo, 2)})
            transito.sort(key=lambda x: -x["valor"])

        arts_ids = [x["articulo_id"] for t in obs for x in t["observaciones"]] + [x["articulo_id"] for t in sin_recibir for x in t["articulos"]] + \
                   [x["articulo_id"] for x in transito]
        noms = _nombres(cur, "ARTICULOS", "ARTICULO_ID", arts_ids)
        claves = {}
        ids = list(set(arts_ids))
        for i in range(0, len(ids), 300):
            parte = ids[i:i + 300]
            cur.execute(f"SELECT ARTICULO_ID, CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID IN ({','.join('?' * len(parte))})", parte)
            for a, c in cur.fetchall():
                claves.setdefault(a, _t(c))
        alms = _nombres(cur, "ALMACENES", "ALMACEN_ID", [t["origen_id"] for t in obs + sin_recibir] + [t["destino_id"] for t in obs + sin_recibir] +
                        [d["almacen_id"] for x in transito for d in x["destinos"]])
        for t in obs + sin_recibir:
            t["origen"] = alms.get(t["origen_id"], str(t["origen_id"]))
            t["destino"] = alms.get(t["destino_id"], str(t["destino_id"]))
            for x in t.get("observaciones", []) + t.get("articulos", []):
                x["nombre"] = noms.get(x["articulo_id"], str(x["articulo_id"]))
                x["clave"] = claves.get(x["articulo_id"], "")
        for x in transito:
            x["nombre"] = noms.get(x["articulo_id"], str(x["articulo_id"]))
            x["clave"] = claves.get(x["articulo_id"], "")
            for d in x["destinos"]:
                d["almacen"] = alms.get(d["almacen_id"], str(d["almacen_id"]))
        return {"observaciones": obs, "sin_recibir": sin_recibir, "transito": transito}
    finally:
        con.close()


# ---------------------------------------------------------------- Auditoría de costos (solo lectura)

def auditoria_costos(config):
    """Artículos con costo raro (más de 1.5× su precio de lista, costo 0 con precio > $50, o costo negativo) y la
    entrada que lo causó: folio, fecha, concepto (compra, saldo inicial, recepción de traspaso, inventario físico…),
    sistema de origen y usuario. Costo = promedio de capas; existencia = SALDOS_IN; precio de lista con IVA."""
    import microsip
    con = esc._conectar(dict(config, _escritura_bloqueada=None))
    try:
        cur = con.cursor()
        transito = _almacen_transito(cur)
        cur.execute("""SELECT ALMACEN_ID, ARTICULO_ID, SUM(EXISTENCIA), SUM(VALOR_TOTAL) FROM CAPAS_COSTOS
                       WHERE CAPA_AGOTADA = 'N' GROUP BY ALMACEN_ID, ARTICULO_ID""")
        capas = {(a, art): (_f(e), _f(v)) for a, art, e, v in cur.fetchall()}
        reales = {(a, art): e for a, art, e, _v in microsip.existencias_reales(cur, con_valor=False) if e > 0 and a != transito}
        ids = sorted({art for _a, art in reales})
        precio, iva = {}, {}
        for i in range(0, len(ids), 400):
            parte = ids[i:i + 400]
            cur.execute(f"SELECT ARTICULO_ID, PRECIO FROM PRECIOS_ARTICULOS WHERE ARTICULO_ID IN ({','.join('?' * len(parte))})", parte)
            for a, p in cur.fetchall():
                if a not in precio and p is not None:
                    precio[a] = _f(p)
            iva.update(microsip.tasas_iva_articulos(cur, parte))
        objetivos = {}
        for (a, art), ex in reales.items():
            ec, vc = capas.get((a, art), (0.0, 0.0))
            cu = vc / ec if ec else None
            pv = round(precio[art] * (1 + iva.get(art, 16.0) / 100), 2) if art in precio else 0.0
            tipo = None
            if pv > 0 and cu is not None and cu > pv * 1.5:
                tipo = "alto"
            elif cu is not None and cu < 0:
                tipo = "negativo"
            elif pv > 50 and (cu is None or cu < pv * 0.02):
                tipo = "cero"
            if tipo:
                objetivos[(a, art)] = {"tipo": tipo, "almacen_id": a, "articulo_id": art, "existencia": ex,
                                       "costo": round(cu, 4) if cu is not None else 0.0, "precio": pv}
        arts = sorted({art for _a, art in objetivos})
        entradas = {}
        for i in range(0, len(arts), 300):
            parte = arts[i:i + 300]
            cur.execute(f"""SELECT d.ALMACEN_ID, d.ARTICULO_ID, d.DOCTO_IN_ID, d.FECHA, d.UNIDADES, d.COSTO_UNITARIO,
                                   i.FOLIO, i.USUARIO_CREADOR, i.SISTEMA_ORIGEN, c.NOMBRE, i.DESCRIPCION
                            FROM DOCTOS_IN_DET d JOIN DOCTOS_IN i ON i.DOCTO_IN_ID = d.DOCTO_IN_ID
                            LEFT JOIN CONCEPTOS_IN c ON c.CONCEPTO_IN_ID = d.CONCEPTO_IN_ID
                            WHERE d.TIPO_MOVTO = 'E' AND COALESCE(d.CANCELADO, 'N') = 'N' AND COALESCE(i.CANCELADO, 'N') = 'N'
                              AND d.ARTICULO_ID IN ({','.join('?' * len(parte))})""", parte)
            for a, art, doc, fe, u, c, folio, usr, sis, conc, desc in cur.fetchall():
                if (a, art) in objetivos:
                    entradas.setdefault((a, art), []).append({"docto_in_id": doc, "fecha": _iso(fe), "unidades": _f(u), "costo": _f(c),
                                                             "folio": _t(folio), "usuario": _t(usr), "sistema": _t(sis),
                                                             "concepto": _t(conc), "descripcion": _t(desc)[:120]})
        noms = _nombres(cur, "ARTICULOS", "ARTICULO_ID", arts)
        alms = _nombres(cur, "ALMACENES", "ALMACEN_ID", [a for a, _art in objetivos])
        claves = {}
        for i in range(0, len(arts), 300):
            parte = arts[i:i + 300]
            cur.execute(f"SELECT ARTICULO_ID, CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID IN ({','.join('?' * len(parte))})", parte)
            for a, c in cur.fetchall():
                claves.setdefault(a, _t(c))
        out = []
        for k, o in objetivos.items():
            m = entradas.get(k, [])
            o.update(almacen=alms.get(o["almacen_id"], str(o["almacen_id"])), nombre=noms.get(o["articulo_id"], ""),
                     clave=claves.get(o["articulo_id"], ""), entradas=len(m), primera_entrada=min((x["fecha"] for x in m), default=None))
            if o["tipo"] == "alto":
                malas = [x for x in m if x["costo"] > o["precio"] * 1.5]
                el = max(m, key=lambda x: x["costo"]) if m else None
            elif o["tipo"] == "cero":
                malas = [x for x in m if x["costo"] <= 0]
                el = max(malas, key=lambda x: (x["unidades"], x["fecha"] or "")) if malas else (max(m, key=lambda x: x["fecha"] or "") if m else None)
            else:
                malas = []
                el = max(m, key=lambda x: x["fecha"] or "") if m else None
            o["entradas_malas"] = len(malas)
            o["documento"] = el
            out.append(o)
        out.sort(key=lambda x: (x["tipo"], x["almacen"], x["clave"]))
        return out
    finally:
        con.close()
