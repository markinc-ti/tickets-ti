"""Paquete a piezas en Microsip (Inventarios): sacar cajas de un almacén y meter las piezas que traen.

Es lo mismo que hoy se captura a mano en CEDIS, pero automático y con el costo correcto:
  1. Salida con el concepto DESENSAMBLE PARA PIEZA (folio DCD…): N cajas, con su lote.
  2. Entrada con el concepto ENSAMBLE PARA PIEZA (folio ENC…): N × piezas por caja, con el lote de la pieza.
     La entrada vale exactamente lo que salió: costo de la pieza = costo de la caja ÷ piezas.

Cómo se escribe sin romper Microsip (igual que microsip_escritura.py):
- Todo en UNA transacción; si algo falla, no queda nada.
- Encabezado y renglones copian las banderas del último documento del mismo concepto.
- IDs con el generador ID_DOCTOS; folio con FOLIOS_CONCEPTOS (serie + consecutivo de esa sucursal).
- Los documentos se insertan sin aplicar y al final se marcan APLICADO = 'S' (lo que hace Microsip al guardar).
- Después se revisa que la existencia de la caja haya bajado y la de la pieza subido (total y por lote). Si
  Microsip no lo aplicó como se esperaba, se deshace todo y se avisa.
- probar=True hace exactamente lo mismo y al final deshace todo (ROLLBACK): así se ve qué haría sin guardar.
"""
import datetime
import re

import microsip_escritura as esc

CONCEPTO_SALIDA = "DESENSAMBLE PARA PIEZA"
CONCEPTO_ENTRADA = "ENSAMBLE PARA PIEZA"
SIN_SEGUIMIENTO = {"", "N", "NINGUNO"}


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
    if isinstance(v, (datetime.date, datetime.datetime)):
        return v.isoformat()[:10]
    return _t(v)[:10] or None


# ---------------------------------------------------------------- lectura

def _articulo(cur, articulo_id):
    cur.execute("SELECT ARTICULO_ID, NOMBRE, UNIDAD_VENTA, SEGUIMIENTO FROM ARTICULOS WHERE ARTICULO_ID = ?", (articulo_id,))
    r = cur.fetchone()
    if not r:
        return None
    try:  # la clave PRINCIPAL (rol ES_PPAL = 'S'); si no hay, la primera
        cur.execute("""SELECT FIRST 1 c.CLAVE_ARTICULO FROM CLAVES_ARTICULOS c
                       LEFT JOIN ROLES_CLAVES_ARTICULOS r ON r.ROL_CLAVE_ART_ID = c.ROL_CLAVE_ART_ID
                       WHERE c.ARTICULO_ID = ? ORDER BY CASE WHEN r.ES_PPAL = 'S' THEN 0 ELSE 1 END, c.CLAVE_ARTICULO_ID""", (articulo_id,))
    except Exception:
        cur.execute("SELECT FIRST 1 CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID = ? ORDER BY CLAVE_ARTICULO_ID", (articulo_id,))
    c = cur.fetchone()
    seg = _t(r[3]).upper()
    return {"articulo_id": r[0], "nombre": _t(r[1]), "unidad": _t(r[2]), "clave": _t(c[0]) if c else "",
            "seguimiento": None if seg in SIN_SEGUIMIENTO else seg}


def articulo_por_clave(cur, clave):
    clave = _t(clave)
    if not clave:
        return None
    cur.execute("SELECT FIRST 1 ARTICULO_ID FROM CLAVES_ARTICULOS WHERE UPPER(TRIM(CLAVE_ARTICULO)) = ?", (clave.upper(),))
    r = cur.fetchone()
    return r[0] if r else None


def existencia(cur, articulo_id, almacen_id):
    """(existencia, costo promedio) del artículo en ese almacén.
    La existencia es la de Microsip (SALDOS_IN: entradas − salidas, lo que muestra Microsip en pantalla).
    El costo es el promedio de las capas de costo. OJO: las capas pueden estar descuadradas contra la existencia
    (p. ej. capas con 30 y existencia 0); por eso la existencia NO se toma de las capas."""
    cur.execute("""SELECT SUM(ENTRADAS_UNIDADES - SALIDAS_UNIDADES) FROM SALDOS_IN
                   WHERE ARTICULO_ID = ? AND ALMACEN_ID = ?""", (articulo_id, almacen_id))
    r = cur.fetchone()
    exis = round(_f(r[0]) if r else 0.0, 6)
    ec, valor = existencia_capas(cur, articulo_id, almacen_id)
    return exis, (valor / ec if ec > 0 and valor > 0 else 0.0)


def existencia_capas(cur, articulo_id, almacen_id):
    """(existencia, valor) según las capas de costo (CAPAS_COSTOS)."""
    cur.execute("""SELECT SUM(EXISTENCIA), SUM(VALOR_TOTAL) FROM CAPAS_COSTOS
                   WHERE ARTICULO_ID = ? AND ALMACEN_ID = ? AND CAPA_AGOTADA = 'N'""", (articulo_id, almacen_id))
    r = cur.fetchone() or (0, 0)
    return _f(r[0]), _f(r[1])


def lotes(cur, articulo_id, almacen_id, solo_con_existencia=True):
    """[{art_discreto_id, lote, caducidad, existencia}] del artículo en ese almacén (EXIS_DISCRETOS)."""
    cur.execute("""SELECT d.ART_DISCRETO_ID, TRIM(d.CLAVE), d.FECHA, COALESCE(e.EXISTENCIA, 0)
                   FROM ARTICULOS_DISCRETOS d
                   LEFT JOIN EXIS_DISCRETOS e ON e.ART_DISCRETO_ID = d.ART_DISCRETO_ID AND e.ALMACEN_ID = ?
                   WHERE d.ARTICULO_ID = ? AND d.TIPO = 'L'""", (almacen_id, articulo_id))
    out = [{"art_discreto_id": i, "lote": _t(c), "caducidad": _iso(f), "existencia": _f(e)} for i, c, f, e in cur.fetchall()]
    if solo_con_existencia:
        out = [x for x in out if x["existencia"] > 0]
    return sorted(out, key=lambda x: (x["caducidad"] or "9999", x["lote"]))


def _costo_ultimo(cur, articulo_id, almacen_id):
    """Costo unitario del último movimiento con costo de ese artículo en ese almacén (respaldo si las capas no dan)."""
    cur.execute("""SELECT FIRST 1 COSTO_UNITARIO FROM DOCTOS_IN_DET WHERE ARTICULO_ID = ? AND ALMACEN_ID = ?
                   AND COSTO_UNITARIO > 0 AND COALESCE(CANCELADO, 'N') = 'N' ORDER BY FECHA DESC, DOCTO_IN_DET_ID DESC""",
                (articulo_id, almacen_id))
    r = cur.fetchone()
    return _f(r[0]) if r else 0.0


def leer_qr(texto):
    """Lo que manda el lector al escanear los QR de lote: "clave TAB 1 ENTER lote 1 ENTER…" o
    "clave ENTER 1 ENTER lote 1 ENTER…". Regresa (clave, lote)."""
    partes = [p.strip() for p in re.split(r"[\t\r\n]+", str(texto or "")) if p.strip()]
    if not partes:
        return None, None
    clave = partes[0]
    resto = partes[1:]
    if resto and re.fullmatch(r"\d{1,3}", resto[0]):
        resto = resto[1:]          # la cantidad (1) que lleva el QR después de la clave
    lote = resto[0] if resto else None
    return clave, lote


def info_caja(config, almacen_id, caja_id, pieza_id, piezas):
    con = esc._conectar(dict(config, _escritura_bloqueada=None))
    try:
        cur = con.cursor()
        caja, pieza = _articulo(cur, caja_id), _articulo(cur, pieza_id)
        if not caja or not pieza:
            raise esc.ErrorMicrosip("Artículos", "No encontré la caja o la pieza en Microsip")
        exis, costo = existencia(cur, caja_id, almacen_id)
        if costo <= 0:
            costo = _costo_ultimo(cur, caja_id, almacen_id)
        exis_p, _ = existencia(cur, pieza_id, almacen_id)
        return {
            "caja": {**caja, "existencia": exis, "costo": round(costo, 4),
                     "lotes": lotes(cur, caja_id, almacen_id) if caja["seguimiento"] == "L" else []},
            "pieza": {**pieza, "existencia": exis_p,
                      "lotes": lotes(cur, pieza_id, almacen_id, False) if pieza["seguimiento"] == "L" else []},
            "piezas_por_caja": piezas,
            "costo_pieza": round(costo / piezas, 4) if piezas else 0,
        }
    finally:
        con.close()


# ---------------------------------------------------------------- escritura

def _concepto(cur, nombre, naturaleza):
    cur.execute("SELECT CONCEPTO_IN_ID FROM CONCEPTOS_IN WHERE UPPER(TRIM(NOMBRE)) = ? AND NATURALEZA = ?", (nombre, naturaleza))
    r = cur.fetchone()
    if not r:
        raise esc.ErrorMicrosip("Conceptos", f"No existe el concepto de inventario «{nombre}» en esta base de Microsip")
    return r[0]


def _plantilla(esq, concepto_id, almacen_id):
    hdr = esq.fila("""SELECT FIRST 1 * FROM DOCTOS_IN WHERE CONCEPTO_IN_ID = ? AND ALMACEN_ID = ? AND COALESCE(CANCELADO, 'N') = 'N'
                      ORDER BY DOCTO_IN_ID DESC""", (concepto_id, almacen_id)) or \
        esq.fila("SELECT FIRST 1 * FROM DOCTOS_IN WHERE CONCEPTO_IN_ID = ? ORDER BY DOCTO_IN_ID DESC", (concepto_id,))
    if not hdr:
        raise esc.ErrorMicrosip("Plantilla", "No hay ningún documento de ese concepto para copiar sus datos; captura uno a mano primero")
    det = esq.fila("SELECT FIRST 1 * FROM DOCTOS_IN_DET WHERE DOCTO_IN_ID = ?", (hdr["DOCTO_IN_ID"],)) or {}
    return hdr, det


def listar_almacenes(config):
    """ALMACENES con el acento bien leído (ISO8859_1)."""
    con = esc._conectar(dict(config, _escritura_bloqueada=None))
    try:
        cur = con.cursor()
        cur.execute("SELECT ALMACEN_ID, NOMBRE FROM ALMACENES ORDER BY NOMBRE")
        return [{"almacen_id": a, "nombre": _t(n) or "Sin nombre"} for a, n in cur.fetchall()]
    finally:
        con.close()


def listar_sucursales(config):
    """Sucursales de Microsip (para la serie de folios de cada sucursal)."""
    con = esc._conectar(dict(config, _escritura_bloqueada=None))
    try:
        cur = con.cursor()
        cur.execute("SELECT SUCURSAL_ID, NOMBRE FROM SUCURSALES ORDER BY NOMBRE")
        return [{"sucursal_id": a, "nombre": _t(n)} for a, n in cur.fetchall()]
    finally:
        con.close()


def _folio(esq, concepto_id, plantilla, sucursal_fija=False):
    """Siguiente folio del concepto en la sucursal (FOLIOS_CONCEPTOS); si no hay, sigue al último folio."""
    largo = len(_t(plantilla.get("FOLIO"))) or 9
    suc = plantilla.get("SUCURSAL_ID")
    fila = None
    if esq.existe("FOLIOS_CONCEPTOS"):
        filas = []
        esq.cur.execute("SELECT * FROM FOLIOS_CONCEPTOS WHERE SISTEMA = 'IN' AND CONCEPTO_ID = ?", (concepto_id,))
        nombres = [d[0].strip() for d in esq.cur.description]
        filas = [dict(zip(nombres, r)) for r in esq.cur.fetchall()]
        fila = next((f for f in filas if f.get("SUCURSAL_ID") == suc), None)
        if not fila and sucursal_fija and filas:
            raise esc.ErrorMicrosip("Folio", "Esa sucursal no tiene serie de folios para este concepto en Microsip "
                                             "(Inventarios → Conceptos → folios por sucursal)")
        fila = fila or (filas[0] if len(filas) == 1 else None)
    if fila:
        serie = _t(fila.get("SERIE"))
        serie = "" if serie == "@" else serie
        consecutivo = int(fila.get("CONSECUTIVO") or 1)
    else:
        m = re.match(r"^([A-Za-z]*)(\d+)$", _t(plantilla.get("FOLIO")))
        serie, consecutivo = (m.group(1), int(m.group(2)) + 1) if m else ("", 1)
    for _ in range(500):
        folio = serie + str(consecutivo).zfill(max(1, largo - len(serie)))
        esq.cur.execute("SELECT 1 FROM DOCTOS_IN WHERE CONCEPTO_IN_ID = ? AND FOLIO = ?", (concepto_id, folio))
        if not esq.cur.fetchone():
            break
        consecutivo += 1
    else:
        raise esc.ErrorMicrosip("Folio", "No encontré un folio libre")
    if fila:
        esq.cur.execute("UPDATE FOLIOS_CONCEPTOS SET CONSECUTIVO = ? WHERE FOLIO_CONCEPTO_ID = ?", (consecutivo + 1, fila["FOLIO_CONCEPTO_ID"]))
    return folio


def _discreto_pieza(esq, pieza_id, lote, caducidad):
    """ID del lote de la pieza (ARTICULOS_DISCRETOS); si no existe, se da de alta con la caducidad del de la caja."""
    esq.cur.execute("SELECT ART_DISCRETO_ID FROM ARTICULOS_DISCRETOS WHERE ARTICULO_ID = ? AND TIPO = 'L' AND UPPER(TRIM(CLAVE)) = ?",
                    (pieza_id, _t(lote).upper()))
    r = esq.cur.fetchone()
    if r:
        return r[0], False
    valores = {"ARTICULO_ID": pieza_id, "CLAVE": _t(lote)[:30], "TIPO": "L"}
    if caducidad:
        valores["FECHA"] = datetime.date.fromisoformat(caducidad[:10])
    nuevo = esc._insertar(esq, "ARTICULOS_DISCRETOS", valores, id_col="ART_DISCRETO_ID", generador="ID_CATALOGOS")
    return nuevo, True


def _documento(esq, concepto_id, naturaleza, almacen_id, folio, descripcion, plantilla_hdr, plantilla_det, renglon, desglose):
    """Inserta encabezado + renglón + desglose de lotes (sin aplicar). Regresa (docto_in_id, docto_in_det_id)."""
    ahora = esc._ahora()
    hoy = ahora.date()
    hdr = {"CONCEPTO_IN_ID": concepto_id, "ALMACEN_ID": almacen_id, "FOLIO": folio, "FECHA": hoy, "NATURALEZA_CONCEPTO": naturaleza,
           "DESCRIPCION": descripcion, "APLICADO": "N", "CANCELADO": "N", "CONTABILIZADO": "N", "SISTEMA_ORIGEN": "IN",
           "ALMACEN_DESTINO_ID": None, "FECHA_HORA_CREACION": ahora, "FECHA_HORA_ULT_MODIF": ahora,
           "USUARIO_CREADOR": esq.usuario, "USUARIO_ULT_MODIF": esq.usuario,
           "SUCURSAL_ID": plantilla_hdr.get("SUCURSAL_ID")}
    docto_id = esc._insertar(esq, "DOCTOS_IN", hdr, plantilla=plantilla_hdr, copiar=("FORMA_EMITIDA",),
                             id_col="DOCTO_IN_ID", generador="ID_DOCTOS")
    det = {"DOCTO_IN_ID": docto_id, "ALMACEN_ID": almacen_id, "CONCEPTO_IN_ID": concepto_id, "TIPO_MOVTO": naturaleza,
           "FECHA": hoy, "APLICADO": "N", "CANCELADO": "N", **renglon}
    det_id = esc._insertar(esq, "DOCTOS_IN_DET", det, plantilla=plantilla_det, copiar=("METODO_COSTEO", "COSTEO_PEND", "PEDIMENTO_PEND", "ROL"),
                           id_col="DOCTO_IN_DET_ID", generador="ID_DOCTOS")
    for disc_id, unidades in desglose:
        esc._insertar(esq, "DESGLOSE_EN_DISCRETOS", {"DOCTO_IN_DET_ID": det_id, "ART_DISCRETO_ID": disc_id, "UNIDADES": unidades},
                      id_col="DESGLOSE_DISCRETO_ID", generador="ID_DOCTOS")
    return docto_id, det_id


def _aplicar(esq, docto_id):
    esq.cur.execute("UPDATE DOCTOS_IN_DET SET APLICADO = 'S' WHERE DOCTO_IN_ID = ?", (docto_id,))
    esq.cur.execute("UPDATE DOCTOS_IN SET APLICADO = 'S' WHERE DOCTO_IN_ID = ?", (docto_id,))


def _exis_lote(cur, disc_id, almacen_id):
    cur.execute("SELECT COALESCE(SUM(EXISTENCIA), 0) FROM EXIS_DISCRETOS WHERE ART_DISCRETO_ID = ? AND ALMACEN_ID = ?", (disc_id, almacen_id))
    return _f(cur.fetchone()[0])


def convertir(config, *, almacen_id, caja_id, pieza_id, piezas_por_caja, cajas, lotes_caja=None, lote_pieza=None,
              descripcion="", usuario=None, probar=False, sucursal_id=None):
    """Saca `cajas` cajas (de los lotes indicados) y mete cajas × piezas_por_caja piezas.
    lotes_caja = [{"lote": "...", "cajas": n}] (obligatorio si la caja lleva lote).
    lote_pieza = lote para las piezas (si la pieza lleva lote); por defecto el mismo de la caja."""
    cajas = int(cajas)
    piezas_por_caja = int(piezas_por_caja)
    if cajas <= 0 or piezas_por_caja <= 1:
        raise esc.ErrorMicrosip("Datos", "Indica cuántas cajas y cuántas piezas trae cada una")
    con = esc._conectar(config)
    try:
        cur = con.cursor()
        esq = esc._Esquema(cur, usuario)
        caja, pieza = _articulo(cur, caja_id), _articulo(cur, pieza_id)
        if not caja or not pieza:
            raise esc.ErrorMicrosip("Artículos", "No encontré la caja o la pieza en Microsip")
        if "S" in (caja["seguimiento"], pieza["seguimiento"]):
            raise esc.ErrorMicrosip("Serie", "Artículos con número de serie no se pueden convertir aquí")
        exis_caja, costo = existencia(cur, caja_id, almacen_id)
        if exis_caja < cajas:
            raise esc.ErrorMicrosip("Existencia", f"En este almacén solo hay {exis_caja:g} caja(s) de {caja['nombre']}")
        if costo <= 0:
            costo = _costo_ultimo(cur, caja_id, almacen_id)
        exis_pieza, _ = existencia(cur, pieza_id, almacen_id)

        # Lotes de la caja
        desglose_caja, lotes_usados = [], []
        if caja["seguimiento"] == "L":
            disponibles = {x["lote"].upper(): x for x in lotes(cur, caja_id, almacen_id)}
            pedidos = [x for x in (lotes_caja or []) if int(x.get("cajas") or 0) > 0]
            if sum(int(x["cajas"]) for x in pedidos) != cajas:
                raise esc.ErrorMicrosip("Lote", f"Elige de qué lote salen las {cajas} caja(s)")
            for x in pedidos:
                d = disponibles.get(_t(x.get("lote")).upper())
                if not d:
                    raise esc.ErrorMicrosip("Lote", f"El lote «{x.get('lote')}» no tiene existencia de la caja en este almacén")
                if d["existencia"] < int(x["cajas"]):
                    raise esc.ErrorMicrosip("Lote", f"El lote {d['lote']} solo tiene {d['existencia']:g} caja(s)")
                desglose_caja.append((d["art_discreto_id"], int(x["cajas"])))
                lotes_usados.append({**d, "cajas": int(x["cajas"])})
        total_piezas = cajas * piezas_por_caja
        costo_total = round(costo * cajas, 2)

        # Lote de la pieza
        desglose_pieza, lote_nuevo = [], False
        if pieza["seguimiento"] == "L":
            if lote_pieza:
                cad = next((x["caducidad"] for x in lotes_usados if x["lote"].upper() == _t(lote_pieza).upper()), None) or \
                    (lotes_usados[0]["caducidad"] if lotes_usados else None)
                disc, lote_nuevo = _discreto_pieza(esq, pieza_id, lote_pieza, cad)
                desglose_pieza = [(disc, total_piezas)]
            elif lotes_usados:
                for x in lotes_usados:   # mismo lote que la caja, con sus piezas
                    disc, nuevo = _discreto_pieza(esq, pieza_id, x["lote"], x["caducidad"])
                    lote_nuevo = lote_nuevo or nuevo
                    desglose_pieza.append((disc, x["cajas"] * piezas_por_caja))
            else:
                raise esc.ErrorMicrosip("Lote", "La pieza lleva lote: escanea o escribe el lote de las piezas")

        # Salida (cajas)
        c_sal = _concepto(cur, CONCEPTO_SALIDA, "S")
        c_ent = _concepto(cur, CONCEPTO_ENTRADA, "E")
        pl_s, pld_s = _plantilla(esq, c_sal, almacen_id)
        pl_e, pld_e = _plantilla(esq, c_ent, almacen_id)
        if sucursal_id:   # la sucursal de Microsip de esta sucursal del módulo (su serie de folios)
            pl_s, pl_e = dict(pl_s, SUCURSAL_ID=sucursal_id), dict(pl_e, SUCURSAL_ID=sucursal_id)
        texto = _t(descripcion) or "Paquete a piezas"
        folio_s = _folio(esq, c_sal, pl_s, bool(sucursal_id))
        sal_id, sal_det = _documento(esq, c_sal, "S", almacen_id, folio_s, f"{texto} (tickets-ti)", pl_s, pld_s,
                                     {"ARTICULO_ID": caja_id, "CLAVE_ARTICULO": caja["clave"], "UNIDADES": cajas,
                                      "COSTO_UNITARIO": round(costo, 4), "COSTO_TOTAL": costo_total}, desglose_caja)
        _aplicar(esq, sal_id)
        # Lo que Microsip dejó como costo de la salida (si lo recalculó al aplicar) es lo que vale la entrada.
        cur.execute("SELECT COSTO_TOTAL FROM DOCTOS_IN_DET WHERE DOCTO_IN_DET_ID = ?", (sal_det,))
        r = cur.fetchone()
        if r and _f(r[0]) > 0:
            costo_total = round(_f(r[0]), 2)
        costo_pieza = round(costo_total / total_piezas, 6)

        # Entrada (piezas)
        folio_e = _folio(esq, c_ent, pl_e, bool(sucursal_id))
        ent_id, _ = _documento(esq, c_ent, "E", almacen_id, folio_e, f"{texto} · sale de {folio_s} (tickets-ti)", pl_e, pld_e,
                               {"ARTICULO_ID": pieza_id, "CLAVE_ARTICULO": pieza["clave"], "UNIDADES": total_piezas,
                                "COSTO_UNITARIO": costo_pieza, "COSTO_TOTAL": costo_total}, desglose_pieza)
        _aplicar(esq, ent_id)

        # Revisión: ¿Microsip movió la existencia como debía?
        exis_caja2, _ = existencia(cur, caja_id, almacen_id)
        exis_pieza2, _ = existencia(cur, pieza_id, almacen_id)
        problemas = []
        if abs((exis_caja - exis_caja2) - cajas) > 0.001:
            problemas.append(f"la caja pasó de {exis_caja:g} a {exis_caja2:g} (debía bajar {cajas})")
        if abs((exis_pieza2 - exis_pieza) - total_piezas) > 0.001:
            problemas.append(f"la pieza pasó de {exis_pieza:g} a {exis_pieza2:g} (debía subir {total_piezas})")
        for disc, uds in desglose_caja:
            antes = next(x["existencia"] for x in lotes_usados if x["art_discreto_id"] == disc)
            despues = _exis_lote(cur, disc, almacen_id)
            if abs((antes - despues) - uds) > 0.001:
                problemas.append(f"el lote de la caja pasó de {antes:g} a {despues:g}")
        resultado = {
            "probar": probar, "base_pruebas": bool(config.get("_pruebas")),
            "salida": {"folio": folio_s, "docto_in_id": sal_id, "articulo": caja["nombre"], "clave": caja["clave"], "unidades": cajas,
                       "costo_unitario": round(costo_total / cajas, 4), "costo_total": costo_total,
                       "lotes": [{"lote": x["lote"], "cajas": x["cajas"], "caducidad": x["caducidad"]} for x in lotes_usados]},
            "entrada": {"folio": folio_e, "docto_in_id": ent_id, "articulo": pieza["nombre"], "clave": pieza["clave"],
                        "unidades": total_piezas, "costo_unitario": costo_pieza, "costo_total": costo_total,
                        "lote": _t(lote_pieza) or ", ".join(x["lote"] for x in lotes_usados), "lote_nuevo": lote_nuevo},
            "existencias": {"caja_antes": exis_caja, "caja_despues": exis_caja2, "pieza_antes": exis_pieza, "pieza_despues": exis_pieza2},
            "problemas": problemas,
        }
        if problemas:
            con.rollback()
            resultado["guardado"] = False
            resultado["error"] = ("Microsip no movió la existencia como se esperaba (" + "; ".join(problemas) +
                                  "). No se guardó nada.")
            return resultado
        if probar:
            con.rollback()
            resultado["guardado"] = False
        else:
            con.commit()
            resultado["guardado"] = True
        return resultado
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
