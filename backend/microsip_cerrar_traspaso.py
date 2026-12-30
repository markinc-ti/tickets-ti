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
