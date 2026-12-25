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
    """Cuántas observaciones de recepción quedan pendientes en toda la empresa (sin resolver o faltante sin merma)."""
    try:
        cur.execute("""SELECT COUNT(*) FROM OBSERVACIONES_VERIF_ART o JOIN TRASPASOS_IN t ON t.TRASPASO_IN_ID = o.DOCTO_ID
                       WHERE o.NOM_TABLA = 'TRASPASOS_IN' AND t.ESTATUS = 'R'""" + _SQL_PEND)
        return int(cur.fetchone()[0] or 0)
    except Exception:
        return -1


def _sobrante_transito(cur, transito):
    """Lo que hay en tránsito que NO viene en un traspaso enviado sin recibir (estatus E): por artículo, con sus lotes.
    Es lo que quedó de recepciones viejas o de ajustes (p. ej. Z00396089) y ya no corresponde a ningún envío en camino."""
    cur.execute("""SELECT ARTICULO_ID, SUM(EXISTENCIA), SUM(VALOR_TOTAL) FROM CAPAS_COSTOS
                   WHERE ALMACEN_ID = ? AND CAPA_AGOTADA = 'N' GROUP BY ARTICULO_ID""", (transito,))
    capas = {a: (_f(e), _f(v)) for a, e, v in cur.fetchall() if abs(_f(e)) > 0.0001}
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
