"""Duplicar un inventario físico de Microsip (DOCTOS_INVFIS) con la fecha de hoy y SIN aplicar.

Caso (31 dic 2026): ICS000177 (almacén Reparaciones, capturado el 24 jun) quedó mal y ya se canceló. Se quiere el mismo
conteo en un documento nuevo, fechado hoy, para que lo apliquen en Microsip. Microsip calcula las entradas y salidas al
aplicarlo contra la existencia de ese momento, así que aquí NO se aplica: solo se copian encabezado, renglones, lotes/series,
pedimentos y datos particulares. probar=True hace todo y al final ROLLBACK.
"""
import collections
import re

import fdb

import microsip_escritura as esc
import microsip_traspaso_factura as mtf

ErrorMicrosip = esc.ErrorMicrosip


def _siguiente_folio(esq, cur, folio_base, sucursal_id):
    m = re.fullmatch(r"([A-Za-z]*)(\d+)", mtf._t(folio_base))
    if not m:
        raise ErrorMicrosip("Folio", f"no entiendo el folio {folio_base}")
    serie, largo = m.group(1), len(mtf._t(folio_base))
    contador = None
    if esq.existe("FOLIOS_CONCEPTOS"):
        filas = mtf._todos(cur, "SELECT FOLIO_CONCEPTO_ID, CONSECUTIVO, SUCURSAL_ID FROM FOLIOS_CONCEPTOS WHERE TRIM(SERIE) = ?", (serie,))
        filas = [f for f in filas if f[2] == sucursal_id] or filas
        if len(filas) == 1:
            contador = filas[0]
    maximo = 0
    for (f,) in mtf._todos(cur, "SELECT FOLIO FROM DOCTOS_INVFIS WHERE FOLIO STARTING WITH ?", (serie,)):
        mm = re.fullmatch(re.escape(serie) + r"(\d+)", mtf._t(f))
        if mm:
            maximo = max(maximo, int(mm.group(1)))
    n = max(maximo + 1, int(contador[1] or 0) if contador else 0)
    while True:
        folio = serie + str(n).zfill(largo - len(serie))
        if not mtf._uno(cur, "SELECT 1 FROM DOCTOS_INVFIS WHERE FOLIO = ?", (folio,)):
            break
        n += 1
    if contador:
        c = cur.connection.cursor()
        try:
            c.execute("UPDATE FOLIOS_CONCEPTOS SET CONSECUTIVO = ? WHERE FOLIO_CONCEPTO_ID = ?", (n + 1, contador[0]))
        finally:
            mtf._cerrar(c)
    return folio, bool(contador)


def duplicar(config, folio, *, probar=True, usuario=None, descripcion=None, ceros=False, aplicar=False, solo_completos=False):
    avisos = []
    con = esc._conectar(config)
    try:
        cur = con.cursor()
        esq = esc._Esquema(cur, usuario)
        vs = mtf.variantes_folio(folio)
        orig = esq.fila(f"SELECT * FROM DOCTOS_INVFIS WHERE FOLIO IN ({','.join('?' * len(vs))}) ORDER BY DOCTO_INVFIS_ID DESC", tuple(vs))
        if not orig:
            raise ErrorMicrosip("Inventario físico", f"no encontré {folio}")
        orig = dict(orig)
        if mtf._t(orig.get("CANCELADO")) != "S":
            avisos.append(f"{mtf._t(orig['FOLIO'])} no está cancelado: el nuevo es una copia aparte; revisen que no se aplique dos veces.")
        nuevo_folio, con_contador = _siguiente_folio(esq, cur, orig["FOLIO"], orig.get("SUCURSAL_ID"))
        if not con_contador:
            avisos.append("No encontré el contador de folios de esta serie; tomé el siguiente libre después del último folio.")
        ahora = esc._ahora()
        texto = descripcion or f"Copia de {mtf._t(orig['FOLIO'])} (cancelado) para aplicarse con fecha {ahora.date().isoformat()} (tickets-ti)"
        if mtf._t(orig.get("DESCRIPCION")):
            texto = mtf._t(orig["DESCRIPCION"]) + " | " + texto
        try:
            nuevo_id = esc._insertar(esq, "DOCTOS_INVFIS", {
                "ALMACEN_ID": orig["ALMACEN_ID"], "SUCURSAL_ID": orig.get("SUCURSAL_ID"), "FOLIO": nuevo_folio, "FECHA": ahora.date(),
                "CANCELADO": "N", "APLICADO": "N", "DESCRIPCION": texto[:200], "DOCTO_IN_ID_ENT": None, "DOCTO_IN_ID_SAL": None,
                "USUARIO_CREADOR": esq.usuario, "FECHA_HORA_CREACION": ahora, "USUARIO_ULT_MODIF": esq.usuario, "FECHA_HORA_ULT_MODIF": ahora},
                plantilla=orig, id_col="DOCTO_INVFIS_ID", generador="ID_DOCTOS")
            dets = mtf._todos(cur, "SELECT DOCTO_INVFIS_DET_ID, CLAVE_ARTICULO, ARTICULO_ID, UNIDADES FROM DOCTOS_INVFIS_DET WHERE DOCTO_INVFIS_ID = ?",
                              (orig["DOCTO_INVFIS_ID"],))
            mapa = {}
            excluidos = []
            if solo_completos:
                info = {}
                arts_todos = {d[2] for d in dets} | {a for (a,) in mtf._todos(cur, """SELECT ARTICULO_ID FROM SALDOS_IN WHERE ALMACEN_ID = ?
                                                                             GROUP BY ARTICULO_ID HAVING SUM(ENTRADAS_UNIDADES - SALIDAS_UNIDADES) <> 0""",
                                                                             (orig["ALMACEN_ID"],))}
                for parte in mtf._partes(list(arts_todos)):
                    for a, nom, seg, imp in mtf._todos(cur, f"SELECT ARTICULO_ID, NOMBRE, SEGUIMIENTO, ES_IMPORTADO FROM ARTICULOS WHERE ARTICULO_ID IN ({','.join('?' * len(parte))})", parte):
                        motivo = ", ".join(x for x, ok in (("lleva lote", mtf._t(seg) == "L"), ("lleva serie", mtf._t(seg) == "S"),
                                                            ("importado (pedimento)", mtf._t(imp) == "S")) if ok)
                        info[a] = (mtf._t(nom), motivo)
                conteo_orig = collections.defaultdict(float)
                for d in dets:
                    conteo_orig[d[2]] += mtf._f(d[3])
                for a in sorted(arts_todos, key=lambda x: info.get(x, ("", ""))[0]):
                    if info.get(a, ("", ""))[1]:
                        clave_a = next((mtf._t(d[1]) for d in dets if d[2] == a), None) or mtf._t((mtf._uno(cur, "SELECT FIRST 1 CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID = ?", (a,)) or [""])[0])
                        excluidos.append({"articulo_id": a, "clave": clave_a, "nombre": info[a][0], "motivo": info[a][1],
                                          "conteo": conteo_orig.get(a) if a in conteo_orig else None,
                                          "existencia": mtf._exis_art(cur, a, orig["ALMACEN_ID"])[0]})
                fuera = {x["articulo_id"] for x in excluidos}
                dets = [d for d in dets if d[2] not in fuera]
            else:
                fuera = set()
            for det_id, clave, art, u in dets:
                mapa[det_id] = esc._insertar(esq, "DOCTOS_INVFIS_DET", {"DOCTO_INVFIS_ID": nuevo_id, "CLAVE_ARTICULO": clave, "ARTICULO_ID": art,
                                                                        "UNIDADES": u}, id_col="DOCTO_INVFIS_DET_ID", generador="ID_DOCTOS")
            n_disc = n_ped = 0
            for parte in mtf._partes(list(mapa)):
                ph = ",".join("?" * len(parte))
                for det_id, disc, u in mtf._todos(cur, f"""SELECT DOCTO_INVFIS_DET_ID, ART_DISCRETO_ID, UNIDADES FROM DESGLOSE_EN_DISCRETOS_INVFIS
                                                          WHERE DOCTO_INVFIS_DET_ID IN ({ph})""", parte):
                    esc._insertar(esq, "DESGLOSE_EN_DISCRETOS_INVFIS", {"DOCTO_INVFIS_DET_ID": mapa[det_id], "ART_DISCRETO_ID": disc, "UNIDADES": u},
                                  id_col="DESGL_DISCRETO_INVFIS_ID", generador="ID_DOCTOS")
                    n_disc += 1
                if esq.existe("DESGLOSE_EN_PEDIMENTOS_INVFIS"):
                    for det_id, ped, u, disc in mtf._todos(cur, f"""SELECT DOCTO_INVFIS_DET_ID, PEDIMENTO_ID, UNIDADES, ART_DISCRETO_ID
                                                                   FROM DESGLOSE_EN_PEDIMENTOS_INVFIS WHERE DOCTO_INVFIS_DET_ID IN ({ph})""", parte):
                        esc._insertar(esq, "DESGLOSE_EN_PEDIMENTOS_INVFIS", {"DOCTO_INVFIS_DET_ID": mapa[det_id], "PEDIMENTO_ID": ped,
                                                                              "UNIDADES": u, "ART_DISCRETO_ID": disc},
                                      id_col="DESGL_PEDIMENTO_INVFIS_ID", generador="ID_DOCTOS")
                        n_ped += 1
            libres = esq.fila("SELECT * FROM LIBRES_INVFIS WHERE DOCTO_INVFIS_ID = ?", (orig["DOCTO_INVFIS_ID"],)) if esq.existe("LIBRES_INVFIS") else None
            if libres:
                esc._insertar(esq, "LIBRES_INVFIS", {**{k: v for k, v in dict(libres).items() if k != "DOCTO_INVFIS_ID"}, "DOCTO_INVFIS_ID": nuevo_id})
        except fdb.DatabaseError as e:
            raise ErrorMicrosip("Inventario físico (copia)", esc._error_fb(e))
        # artículos con existencia en el almacén que no vienen en el conteo → renglón en 0
        agregados_cero = []
        if ceros:
            contados = {d[2] for d in dets}
            for art, clave, ex in mtf._todos(cur, """SELECT s.ARTICULO_ID, MAX(TRIM(c.CLAVE_ARTICULO)), SUM(s.ENTRADAS_UNIDADES - s.SALIDAS_UNIDADES)
                                                     FROM SALDOS_IN s LEFT JOIN CLAVES_ARTICULOS c ON c.ARTICULO_ID = s.ARTICULO_ID
                                                     WHERE s.ALMACEN_ID = ? GROUP BY s.ARTICULO_ID
                                                     HAVING SUM(s.ENTRADAS_UNIDADES - s.SALIDAS_UNIDADES) <> 0""", (orig["ALMACEN_ID"],)):
                if art in contados or art in fuera:
                    continue
                try:
                    esc._insertar(esq, "DOCTOS_INVFIS_DET", {"DOCTO_INVFIS_ID": nuevo_id, "CLAVE_ARTICULO": mtf._t(clave), "ARTICULO_ID": art,
                                                             "UNIDADES": 0}, id_col="DOCTO_INVFIS_DET_ID", generador="ID_DOCTOS")
                except fdb.DatabaseError as e:
                    raise ErrorMicrosip("Inventario físico (renglones en 0)", esc._error_fb(e))
                agregados_cero.append({"articulo_id": art, "clave": mtf._t(clave), "existencia": mtf._f(ex)})
        # importados sin pedimento: Microsip no deja aplicar sin él. Se reparte lo contado entre los pedimentos que tiene el
        # artículo en el almacén (capas con existencia) y lo que sobre va al pedimento más reciente del artículo.
        sin_pedimento, con_pedimento = [], 0
        if esq.existe("DESGLOSE_EN_PEDIMENTOS_INVFIS") and not solo_completos:
            for det_id, art, u, clave in mtf._todos(cur, """SELECT d.DOCTO_INVFIS_DET_ID, d.ARTICULO_ID, d.UNIDADES, d.CLAVE_ARTICULO
                                                           FROM DOCTOS_INVFIS_DET d JOIN ARTICULOS a ON a.ARTICULO_ID = d.ARTICULO_ID
                                                           WHERE d.DOCTO_INVFIS_ID = ? AND a.ES_IMPORTADO = 'S'
                                                             AND NOT EXISTS (SELECT 1 FROM DESGLOSE_EN_PEDIMENTOS_INVFIS x
                                                                             WHERE x.DOCTO_INVFIS_DET_ID = d.DOCTO_INVFIS_DET_ID)""", (nuevo_id,)):
                u = mtf._f(u)
                if u <= 0:
                    continue
                capas = mtf._todos(cur, """SELECT PEDIMENTO_ID, SUM(EXISTENCIA) FROM CAPAS_PEDIMENTOS WHERE ARTICULO_ID = ? AND ALMACEN_ID = ?
                                            AND EXISTENCIA > 0 GROUP BY PEDIMENTO_ID ORDER BY 2 DESC""", (art, orig["ALMACEN_ID"]))
                reparto, resto = [], u
                for ped, ex in capas:
                    q = min(resto, mtf._f(ex))
                    if q > 0:
                        reparto.append([ped, q]); resto = round(resto - q, 6)
                if resto > 1e-9:
                    ult = mtf._uno(cur, """SELECT FIRST 1 PEDIMENTO_ID FROM CAPAS_PEDIMENTOS WHERE ARTICULO_ID = ?
                                           ORDER BY FECHA DESC, CAPA_PEDIMENTO_ID DESC""", (art,))
                    if not ult:
                        sin_pedimento.append(mtf._t(clave)); continue
                    hit = next((r for r in reparto if r[0] == ult[0]), None)
                    if hit:
                        hit[1] += resto
                    else:
                        reparto.append([ult[0], resto])
                for ped, q in reparto:
                    try:
                        esc._insertar(esq, "DESGLOSE_EN_PEDIMENTOS_INVFIS", {"DOCTO_INVFIS_DET_ID": det_id, "PEDIMENTO_ID": ped, "UNIDADES": q,
                                                                              "ART_DISCRETO_ID": None}, id_col="DESGL_PEDIMENTO_INVFIS_ID", generador="ID_DOCTOS")
                    except fdb.DatabaseError as e:
                        raise ErrorMicrosip("Inventario físico (pedimentos)", esc._error_fb(e))
                con_pedimento += 1
        if sin_pedimento and aplicar:
            raise ErrorMicrosip("Pedimentos", "estos artículos importados no tienen ningún pedimento en Microsip: " + ", ".join(sin_pedimento[:15]) +
                                "; no se guardó nada")
        if con_pedimento:
            avisos.append(f"A {con_pedimento} artículos importados se les asignó pedimento (el que ya tenían en el almacén o el más reciente del artículo).")
        # verificación: mismos renglones, unidades y desglose; sin aplicar
        n_det2, u2 = mtf._uno(cur, "SELECT COUNT(*), COALESCE(SUM(UNIDADES), 0) FROM DOCTOS_INVFIS_DET WHERE DOCTO_INVFIS_ID = ?", (nuevo_id,))
        u1 = sum(mtf._f(d[3]) for d in dets)
        ap = mtf._uno(cur, "SELECT APLICADO, DOCTO_IN_ID_ENT, DOCTO_IN_ID_SAL FROM DOCTOS_INVFIS WHERE DOCTO_INVFIS_ID = ?", (nuevo_id,))
        if int(n_det2) != len(dets) + len(agregados_cero) or abs(mtf._f(u2) - u1) > 1e-6:
            raise ErrorMicrosip("Verificación", "la copia no quedó con los mismos renglones; no se guardó nada")
        if mtf._t(ap[0]) == "S" or ap[1] or ap[2]:
            raise ErrorMicrosip("Verificación", "Microsip aplicó la copia al crearla; no se guardó nada")
        alm = mtf._nombre(cur, "ALMACENES", "ALMACEN_ID", orig["ALMACEN_ID"])
        aplicado = None
        if aplicar:
            conteo = collections.defaultdict(float)
            for _, art, u in mtf._todos(cur, "SELECT DOCTO_INVFIS_DET_ID, ARTICULO_ID, UNIDADES FROM DOCTOS_INVFIS_DET WHERE DOCTO_INVFIS_ID = ?", (nuevo_id,)):
                conteo[art] += mtf._f(u)
            antes = {a: mtf._exis_art(cur, a, orig["ALMACEN_ID"])[0] for a in conteo}
            # Microsip (el programa, no la base) arma las entradas/salidas al aplicar; aquí se hacen igual: una entrada
            # (Inventario físico, entrada) por lo que sobra y una salida (Inventario físico, salida) por lo que falta,
            # ligadas al inventario, y luego se marca aplicado.
            import microsip_paquete_piezas as mpp
            dets_nuevo = mtf._todos(cur, "SELECT DOCTO_INVFIS_DET_ID, ARTICULO_ID, CLAVE_ARTICULO FROM DOCTOS_INVFIS_DET WHERE DOCTO_INVFIS_ID = ?", (nuevo_id,))
            det_de_art = {a: (d, mtf._t(c)) for d, a, c in dets_nuevo}
            def _costo(a):
                u, c = mtf._exis_art(cur, a, orig["ALMACEN_ID"])
                if c > 0:
                    return c
                r = mtf._uno(cur, """SELECT FIRST 1 COSTO_UNITARIO FROM DOCTOS_IN_DET WHERE ARTICULO_ID = ? AND COSTO_UNITARIO > 0
                                     AND COALESCE(CANCELADO, 'N') = 'N' ORDER BY FECHA DESC, DOCTO_IN_DET_ID DESC""", (a,))
                return mtf._f(r[0]) if r else 0.0
            ligas = {}
            docs = {}
            for nat, conc, campo_doc, campo_det in (("E", 26, "DOCTO_IN_ID_ENT", "DOCTO_IN_DET_ID_ENT"), ("S", 37, "DOCTO_IN_ID_SAL", "DOCTO_IN_DET_ID_SAL")):
                movs = [(a, round(conteo[a] - antes[a], 6)) for a in conteo]
                movs = [(a, d) for a, d in movs if (d > 1e-6 if nat == "E" else d < -1e-6)]
                if not movs:
                    continue
                try:
                    pl, pld = mpp._plantilla(esq, conc, orig["ALMACEN_ID"])
                    pl = dict(pl, SUCURSAL_ID=orig.get("SUCURSAL_ID") or pl.get("SUCURSAL_ID"))
                    fol = mpp._folio(esq, conc, pl, False)
                    texto_doc = f"Inventario físico {nuevo_folio} (tickets-ti)"
                    a0, d0 = movs[0]
                    c0 = _costo(a0)
                    doc, det0 = mpp._documento(esq, conc, nat, orig["ALMACEN_ID"], fol, texto_doc, pl, pld,
                                               {"ARTICULO_ID": a0, "CLAVE_ARTICULO": det_de_art[a0][1], "UNIDADES": abs(d0),
                                                "COSTO_UNITARIO": round(c0, 6), "COSTO_TOTAL": round(c0 * abs(d0), 2)}, [])
                    ligas[(campo_det, a0)] = det0
                    hoy = esc._ahora().date()
                    for a, d in movs[1:]:
                        c = _costo(a)
                        ligas[(campo_det, a)] = esc._insertar(esq, "DOCTOS_IN_DET", {
                            "DOCTO_IN_ID": doc, "ALMACEN_ID": orig["ALMACEN_ID"], "CONCEPTO_IN_ID": conc, "TIPO_MOVTO": nat, "FECHA": hoy,
                            "APLICADO": "N", "CANCELADO": "N", "ARTICULO_ID": a, "CLAVE_ARTICULO": det_de_art[a][1], "UNIDADES": abs(d),
                            "COSTO_UNITARIO": round(c, 6), "COSTO_TOTAL": round(c * abs(d), 2)},
                            plantilla=pld, copiar=("METODO_COSTEO", "COSTEO_PEND", "PEDIMENTO_PEND", "ROL"), id_col="DOCTO_IN_DET_ID", generador="ID_DOCTOS")
                    mpp._aplicar(esq, doc)
                    docs[campo_doc] = (doc, fol, len(movs))
                except fdb.DatabaseError as e:
                    raise ErrorMicrosip(f"Inventario físico ({'entrada' if nat == 'E' else 'salida'})", esc._error_fb(e))
            try:
                for (campo_det, a), did in ligas.items():
                    esc._actualizar(esq, "DOCTOS_INVFIS_DET", "DOCTO_INVFIS_DET_ID", det_de_art[a][0], {campo_det: did})
                vals = {k: v[0] for k, v in docs.items()}
                vals["APLICADO"] = "S"
                esc._actualizar(esq, "DOCTOS_INVFIS", "DOCTO_INVFIS_ID", nuevo_id, vals)
            except fdb.DatabaseError as e:
                raise ErrorMicrosip("Inventario físico (aplicar)", esc._error_fb(e))
            ent = docs.get("DOCTO_IN_ID_ENT", (None,))[0]
            sal = docs.get("DOCTO_IN_ID_SAL", (None,))[0]
            despues = {a: mtf._exis_art(cur, a, orig["ALMACEN_ID"])[0] for a in conteo}
            mal = [a for a in conteo if abs(despues[a] - conteo[a]) > 1e-6]
            folios = {}
            for k, did in (("entrada", ent), ("salida", sal)):
                if did:
                    r = mtf._uno(cur, "SELECT FOLIO FROM DOCTOS_IN WHERE DOCTO_IN_ID = ?", (did,))
                    folios[k] = mtf._t(r[0]) if r else None
            cambian = [a for a in conteo if abs(antes[a] - conteo[a]) > 1e-6]

            if mal:
                claves = {d[2]: mtf._t(d[1]) for d in dets}
                claves.update({x["articulo_id"]: x["clave"] for x in agregados_cero})
                ej = ", ".join(f"{claves.get(a, a)} quedó {despues[a]:g} (conteo {conteo[a]:g})" for a in mal[:8])
                raise ErrorMicrosip("Verificación", f"{len(mal)} artículos no quedaron como el conteo: {ej}; no se guardó nada")
            aplicado = {"entrada": folios.get("entrada"), "salida": folios.get("salida"), "articulos_que_cambian": len(cambian),
                        "sube": round(sum(max(0, conteo[a] - antes[a]) for a in conteo), 4),
                        "baja": round(sum(max(0, antes[a] - conteo[a]) for a in conteo), 4)}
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
    return {"probado": probar, "original": mtf._t(orig["FOLIO"]), "original_fecha": mtf._iso(orig.get("FECHA")),
            "original_cancelado": mtf._t(orig.get("CANCELADO")) == "S", "folio": nuevo_folio, "fecha": esc._ahora().date().isoformat(),
            "almacen": alm, "renglones": len(dets), "unidades": round(u1, 4), "lotes_series": n_disc, "pedimentos": n_ped,
            "aplicado": aplicado, "renglones_en_cero": agregados_cero, "excluidos": excluidos, "avisos": avisos}
