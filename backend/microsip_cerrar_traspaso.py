"""Cerrar un traspaso «enviado» (E) como recibido SIN mover inventario.

Caso (30 dic 2026): CDS006771 (CEDIS → 13 Sur, 23 oct) se quedó en E porque 13 Sur metió sus 20 artículos en la
recepción de otro traspaso (EMI003820 de CDS006772). La mercancía ya está en 13 Sur; recibirlo la duplicaría y
cancelarlo la regresaría de un tránsito vacío. Aquí solo se cambia el estatus a R (y se anota en la descripción),
y se comprueba que no cambió ninguna existencia (SALDOS_IN ni EXIS_DISCRETOS) en origen, tránsito (645) ni destino.
probar=True hace todo y al final ROLLBACK.
"""
import fdb

import microsip_escritura as esc
import microsip_traspaso_factura as mtf

ErrorMicrosip = esc.ErrorMicrosip


def _foto(cur, arts, discretos, almacenes):
    sal = {}
    for parte in mtf._partes(arts):
        for a, al, u in mtf._todos(cur, f"""SELECT ARTICULO_ID, ALMACEN_ID, SUM(ENTRADAS_UNIDADES - SALIDAS_UNIDADES) FROM SALDOS_IN
                                           WHERE ARTICULO_ID IN ({','.join('?' * len(parte))}) GROUP BY ARTICULO_ID, ALMACEN_ID""", parte):
            sal[(a, al)] = mtf._f(u)
    dis = {}
    for parte in mtf._partes(discretos):
        for d, al, e in mtf._todos(cur, f"""SELECT ART_DISCRETO_ID, ALMACEN_ID, EXISTENCIA FROM EXIS_DISCRETOS
                                           WHERE ART_DISCRETO_ID IN ({','.join('?' * len(parte))})""", parte):
            dis[(d, al)] = mtf._f(e)
    return sal, dis


def cerrar(config, folio, *, nota=None, probar=True, usuario=None):
    con = esc._conectar(config)
    try:
        cur = con.cursor()
        esq = esc._Esquema(cur, usuario)
        vs = mtf.variantes_folio(folio)
        r = mtf._uno(cur, f"""SELECT TRASPASO_IN_ID, FOLIO, ESTATUS, FECHA_HORA_CANCELACION, DESCRIPCION, DOCTO_IN_ID_RECEP,
                                    ALMACEN_ORIGEN_ID, ALMACEN_DESTINO_ID FROM TRASPASOS_IN WHERE FOLIO IN ({','.join('?' * len(vs))})""", vs)
        if not r:
            raise ErrorMicrosip("Traspaso", f"no encontré {folio}")
        tid, fol, est, canc, desc, rec, ori, dest = r
        if mtf._t(est) != "E" or canc:
            raise ErrorMicrosip("Traspaso", f"{mtf._t(fol)} no está enviado (estatus {mtf._t(est)}); solo se cierran traspasos E")
        dets = mtf._todos(cur, "SELECT TRASPASO_IN_DET_ID, ARTICULO_ID, UNIDADES FROM TRASPASOS_IN_DET WHERE TRASPASO_IN_ID = ?", (tid,))
        arts = sorted({d[1] for d in dets})
        discretos = []
        for parte in mtf._partes([d[0] for d in dets]):
            discretos += [x[0] for x in mtf._todos(cur, f"""SELECT ART_DISCRETO_ID FROM DESGLOSE_EN_DISCRETOS_TRAS_IN
                                                          WHERE TRASPASO_IN_DET_ID IN ({','.join('?' * len(parte))})""", parte)]
        antes = _foto(cur, arts, discretos, None)
        texto = (mtf._t(desc) + " " if mtf._t(desc) else "") + (nota or "Cerrado sin mover inventario (tickets-ti)")
        try:
            esc._actualizar(esq, "TRASPASOS_IN", "TRASPASO_IN_ID", tid, {
                "ESTATUS": "R", "DESCRIPCION": texto[:200], "USUARIO_ULT_MODIF": esq.usuario, "FECHA_HORA_ULT_MODIF": esc._ahora()})
        except fdb.DatabaseError as e:
            raise ErrorMicrosip("Traspaso (estatus)", esc._error_fb(e))
        est2 = mtf._uno(cur, "SELECT ESTATUS, DOCTO_IN_ID_RECEP FROM TRASPASOS_IN WHERE TRASPASO_IN_ID = ?", (tid,))
        despues = _foto(cur, arts, discretos, None)
        cambios = [k for k in set(antes[0]) | set(despues[0]) if abs(antes[0].get(k, 0) - despues[0].get(k, 0)) > 1e-9]
        cambios_d = [k for k in set(antes[1]) | set(despues[1]) if abs(antes[1].get(k, 0) - despues[1].get(k, 0)) > 1e-9]
        if cambios or cambios_d:
            raise ErrorMicrosip("Verificación", f"al cambiar el estatus Microsip movió existencias ({len(cambios)} artículos, "
                                                f"{len(cambios_d)} lotes/series); no se guardó nada")
        if mtf._t(est2[0]) != "R":
            raise ErrorMicrosip("Verificación", f"el estatus quedó en {mtf._t(est2[0])}; no se guardó nada")
        nuevo_rec = est2[1]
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
    return {"probado": probar, "folio": mtf._t(fol), "estatus_antes": "E", "estatus_despues": "R", "articulos": len(arts),
            "lotes_series": len(discretos), "existencias_movidas": 0, "descripcion": texto[:200],
            "genero_recepcion": bool(nuevo_rec)}


# ---------------------------------------------------------------- camino A (30 dic 2026)
# Para poder recibir en Microsip un traspaso E cuya mercancía ya entró con otra recepción, sin que cambie la existencia final:
#   1) entrada de ajuste al almacén de tránsito con lo del traspaso (mismos artículos, lotes y costo del envío);
#   2) la sucursal lo recibe en Microsip (normal);
#   3) salida de ajuste en el almacén destino por lo mismo.
CONCEPTO_ENTRADA = 26   # Inventario físico (entrada)
CONCEPTO_SALIDA = 37    # Inventario físico (salida)


def _contenido(cur, folio):
    vs = mtf.variantes_folio(folio)
    r = mtf._uno(cur, f"""SELECT TRASPASO_IN_ID, FOLIO, ESTATUS, FECHA_HORA_CANCELACION, DOCTO_IN_ID, ALMACEN_DESTINO_ID
                         FROM TRASPASOS_IN WHERE FOLIO IN ({','.join('?' * len(vs))})""", vs)
    if not r:
        raise ErrorMicrosip("Traspaso", f"no encontré {folio}")
    tid, fol, est, canc, envio, dest = r
    if canc or mtf._t(est) == "C":
        raise ErrorMicrosip("Traspaso", f"{mtf._t(fol)} está cancelado")
    # almacén de tránsito y costo: del documento de envío (renglón S del origen, renglón E al tránsito)
    lineas = mtf._todos(cur, "SELECT ARTICULO_ID, CLAVE_ARTICULO, ALMACEN_ID, TIPO_MOVTO, UNIDADES, COSTO_UNITARIO FROM DOCTOS_IN_DET WHERE DOCTO_IN_ID = ?", (envio,))
    transito = next((l[2] for l in lineas if mtf._t(l[3]) == "E"), None)
    costo = {l[0]: mtf._f(l[5]) for l in lineas if mtf._t(l[3]) == "S"}
    if not transito:
        raise ErrorMicrosip("Traspaso", "no encontré el almacén de tránsito en el envío")
    arts = {}
    for det_id, art, clave, u in mtf._todos(cur, "SELECT TRASPASO_IN_DET_ID, ARTICULO_ID, CLAVE_ARTICULO, UNIDADES FROM TRASPASOS_IN_DET WHERE TRASPASO_IN_ID = ?", (tid,)):
        a = arts.setdefault(art, {"articulo_id": art, "clave": mtf._t(clave), "unidades": 0.0, "costo": costo.get(art, 0.0), "lotes": {}})
        a["unidades"] += mtf._f(u)
        for disc, du in mtf._todos(cur, "SELECT ART_DISCRETO_ID, UNIDADES FROM DESGLOSE_EN_DISCRETOS_TRAS_IN WHERE TRASPASO_IN_DET_ID = ?", (det_id,)):
            a["lotes"][disc] = a["lotes"].get(disc, 0.0) + mtf._f(du)
    return {"traspaso_in_id": tid, "folio": mtf._t(fol), "estatus": mtf._t(est), "transito": transito, "destino": dest, "articulos": list(arts.values())}


def _exis(cur, articulos, almacen_id):
    por_art = {a["articulo_id"]: mtf._exis_art(cur, a["articulo_id"], almacen_id)[0] for a in articulos}
    por_lote = {}
    for a in articulos:
        for disc in a["lotes"]:
            r = mtf._uno(cur, "SELECT COALESCE(SUM(EXISTENCIA), 0) FROM EXIS_DISCRETOS WHERE ART_DISCRETO_ID = ? AND ALMACEN_ID = ?", (disc, almacen_id))
            por_lote[disc] = mtf._f(r[0])
    return por_art, por_lote


def _hacer_ajuste(cur, esq, t, paso):
    """Inserta y aplica el ajuste (sin commit) y verifica la existencia. Regresa el folio y el costo."""
    import microsip_paquete_piezas as mpp
    marca = f"Cierre de {t['folio']}"
    conc, nat = (CONCEPTO_ENTRADA, "E") if paso == "entrada" else (CONCEPTO_SALIDA, "S")
    almacen = t["transito"] if paso == "entrada" else t["destino"]
    ya = mtf._todos(cur, """SELECT FOLIO FROM DOCTOS_IN WHERE CONCEPTO_IN_ID = ? AND ALMACEN_ID = ? AND CANCELADO = 'N' AND DESCRIPCION CONTAINING ?""",
                    (conc, almacen, marca))
    if ya:
        raise ErrorMicrosip("Ajuste", f"ya existe el ajuste de {paso} para {t['folio']}: {', '.join(mtf._t(x[0]) for x in ya)}")
    antes = _exis(cur, t["articulos"], almacen)
    if paso == "salida":
        faltan = [a["clave"] for a in t["articulos"] if antes[0][a["articulo_id"]] + 1e-9 < a["unidades"] or
                  any(antes[1][d] + 1e-9 < u for d, u in a["lotes"].items())]
        if faltan:
            raise ErrorMicrosip("Existencia", "en el destino no alcanza para sacar: " + ", ".join(faltan))
    pl, pld = mpp._plantilla(esq, conc, almacen)
    folio_doc = mpp._folio(esq, conc, pl, False)
    texto = f"{marca}: {'regresa a tránsito lo que ya entró con otra recepción' if paso == 'entrada' else 'quita lo duplicado al recibirlo'} (tickets-ti)"
    primero = t["articulos"][0]
    try:
        doc, _ = mpp._documento(esq, conc, nat, almacen, folio_doc, texto[:200], pl, pld,
                                {"ARTICULO_ID": primero["articulo_id"], "CLAVE_ARTICULO": primero["clave"], "UNIDADES": primero["unidades"],
                                 "COSTO_UNITARIO": round(primero["costo"], 6), "COSTO_TOTAL": round(primero["costo"] * primero["unidades"], 2)},
                                list(primero["lotes"].items()))
        hoy = esc._ahora().date()
        for a in t["articulos"][1:]:
            det = esc._insertar(esq, "DOCTOS_IN_DET", {
                "DOCTO_IN_ID": doc, "ALMACEN_ID": almacen, "CONCEPTO_IN_ID": conc, "TIPO_MOVTO": nat, "FECHA": hoy, "APLICADO": "N",
                "CANCELADO": "N", "ARTICULO_ID": a["articulo_id"], "CLAVE_ARTICULO": a["clave"], "UNIDADES": a["unidades"],
                "COSTO_UNITARIO": round(a["costo"], 6), "COSTO_TOTAL": round(a["costo"] * a["unidades"], 2)},
                plantilla=pld, copiar=("METODO_COSTEO", "COSTEO_PEND", "PEDIMENTO_PEND", "ROL"), id_col="DOCTO_IN_DET_ID", generador="ID_DOCTOS")
            for disc, u in a["lotes"].items():
                esc._insertar(esq, "DESGLOSE_EN_DISCRETOS", {"DOCTO_IN_DET_ID": det, "ART_DISCRETO_ID": disc, "UNIDADES": u},
                              id_col="DESGLOSE_DISCRETO_ID", generador="ID_DOCTOS")
        mpp._aplicar(esq, doc)
    except fdb.DatabaseError as e:
        raise ErrorMicrosip(f"Ajuste de {paso}", esc._error_fb(e))
    despues = _exis(cur, t["articulos"], almacen)
    signo = 1 if paso == "entrada" else -1
    mal = []
    for a in t["articulos"]:
        if abs((despues[0][a["articulo_id"]] - antes[0][a["articulo_id"]]) - signo * a["unidades"]) > 1e-6:
            mal.append(a["clave"])
        for d, u in a["lotes"].items():
            if abs((despues[1][d] - antes[1][d]) - signo * u) > 1e-6:
                mal.append(a["clave"] + " (lote)")
    if mal:
        raise ErrorMicrosip("Verificación", f"después del ajuste de {paso} la existencia no quedó como debía en: " + ", ".join(sorted(set(mal))) + "; no se guardó nada")
    return {"folio": folio_doc, "almacen_id": almacen, "costo_total": round(sum(round(a["costo"] * a["unidades"], 2) for a in t["articulos"]), 2)}


def _terminar(con, probar):
    if probar:
        con.rollback()
    else:
        con.commit()


def ajuste_cierre(config, folio, paso, *, probar=True, usuario=None):
    """Un solo paso: 'entrada' (traspaso E) o 'salida' (traspaso R)."""
    if paso not in ("entrada", "salida"):
        raise ErrorMicrosip("Ajuste", "paso inválido")
    con = esc._conectar(config)
    try:
        cur = con.cursor()
        esq = esc._Esquema(cur, usuario)
        t = _contenido(cur, folio)
        if paso == "entrada" and t["estatus"] != "E":
            raise ErrorMicrosip("Traspaso", f"{t['folio']} ya no está enviado (estatus {t['estatus']})")
        if paso == "salida" and t["estatus"] != "R":
            raise ErrorMicrosip("Traspaso", f"{t['folio']} todavía no está recibido (estatus {t['estatus']})")
        r = _hacer_ajuste(cur, esq, t, paso)
        _terminar(con, probar)
    except fdb.DatabaseError as e:
        con.rollback()
        raise ErrorMicrosip("Microsip", esc._error_fb(e))
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return {"probado": probar, "paso": paso, "traspaso": t["folio"], **r}


def cerrar_completo(config, folio, *, probar=True, usuario=None):
    """Todo en UNA transacción: entrada de ajuste al tránsito → recepción del traspaso (Microsip la arma al pasar a R)
    → salida de ajuste en el destino. Verifica que origen, tránsito y destino terminen con la misma existencia que al inicio."""
    con = esc._conectar(config)
    try:
        cur = con.cursor()
        esq = esc._Esquema(cur, usuario)
        t = _contenido(cur, folio)
        if t["estatus"] != "E":
            raise ErrorMicrosip("Traspaso", f"{t['folio']} no está enviado (estatus {t['estatus']})")
        origen = mtf._uno(cur, "SELECT ALMACEN_ORIGEN_ID FROM TRASPASOS_IN WHERE TRASPASO_IN_ID = ?", (t["traspaso_in_id"],))[0]
        fotos = {al: _exis(cur, t["articulos"], al) for al in (origen, t["transito"], t["destino"])}
        entrada = _hacer_ajuste(cur, esq, t, "entrada")
        try:
            esc._actualizar(esq, "TRASPASOS_IN", "TRASPASO_IN_ID", t["traspaso_in_id"], {
                "ESTATUS": "R", "USUARIO_ULT_MODIF": esq.usuario, "FECHA_HORA_ULT_MODIF": esc._ahora()})
        except fdb.DatabaseError as e:
            raise ErrorMicrosip("Recepción", esc._error_fb(e))
        est, rec = mtf._uno(cur, "SELECT ESTATUS, DOCTO_IN_ID_RECEP FROM TRASPASOS_IN WHERE TRASPASO_IN_ID = ?", (t["traspaso_in_id"],))
        if mtf._t(est) != "R":
            raise ErrorMicrosip("Verificación", f"el traspaso quedó en {mtf._t(est)}; no se guardó nada")
        rec_folio = mtf._uno(cur, "SELECT FOLIO FROM DOCTOS_IN WHERE DOCTO_IN_ID = ?", (rec,)) if rec else None
        # la recepción debió llevar todo de tránsito al destino
        medio = _exis(cur, t["articulos"], t["destino"])
        mal = [a["clave"] for a in t["articulos"]
               if abs((medio[0][a["articulo_id"]] - fotos[t["destino"]][0][a["articulo_id"]]) - a["unidades"]) > 1e-6]
        if mal:
            raise ErrorMicrosip("Verificación", "la recepción no metió completo a 13 Sur: " + ", ".join(mal) + "; no se guardó nada")
        salida = _hacer_ajuste(cur, esq, t, "salida")
        # al final, todo igual que al inicio
        for al, (ex0, lot0) in fotos.items():
            ex1, lot1 = _exis(cur, t["articulos"], al)
            dif = [a["clave"] for a in t["articulos"] if abs(ex1[a["articulo_id"]] - ex0[a["articulo_id"]]) > 1e-6 or
                   any(abs(lot1[d] - lot0[d]) > 1e-6 for d in a["lotes"])]
            if dif:
                raise ErrorMicrosip("Verificación", f"el almacén {al} no quedó igual que al inicio: " + ", ".join(dif) + "; no se guardó nada")
        _terminar(con, probar)
    except fdb.DatabaseError as e:
        con.rollback()
        raise ErrorMicrosip("Microsip", esc._error_fb(e))
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return {"probado": probar, "traspaso": t["folio"], "entrada": entrada, "recepcion": mtf._t(rec_folio[0]) if rec_folio else None,
            "salida": salida, "articulos": len(t["articulos"]), "unidades": sum(a["unidades"] for a in t["articulos"]),
            "lotes": sum(len(a["lotes"]) for a in t["articulos"]), "existencia_final_igual": True}
