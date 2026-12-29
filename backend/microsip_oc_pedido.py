"""Folio de la orden de compra → Datos particulares del pedido (Microsip).

Pedido de David (29 dic 2026): "que de los pedidos se pase a datos particulares el folio de orden de compra,
que se genera automáticamente; solo la orden de compra se ponga ahí".

Reglas (decididas con David):
  - La OC de un pedido es la misma liga que ya usa tickets-ti (Pedidos: % pagado / Órdenes de compra): una orden de
    compra (DOCTOS_CM TIPO_DOCTO='O', no cancelada) cuya descripción menciona el folio del pedido (MII47, P370…).
  - Se escribe en el dato particular del pedido «(COMPRAS) FOLIO ORDEN DE COMPRA» (tabla LIBRES_PED_VE).
  - SOLO si está vacío o con el texto de ejemplo «AQUI NUMERO DE FOLIO». Si alguien ya escribió algo, no se toca.
  - Si el pedido tiene varias OC: todas, separadas por coma, de la más antigua a la más nueva (folio sin ceros).
  - Solo pedidos no cancelados de los últimos DIAS días que ya tienen su renglón de datos particulares.
  - Corre cada 15 min (scheduler en app.py) en la base que diga la configuración: "pruebas" (MARK INC SALDOS) o "real".
  - Todo en una transacción; probar=True hace lo mismo y al final ROLLBACK (no deja nada).
"""
from datetime import date, timedelta

import microsip_escritura
from microsip_pedidos_pagos import _clasificar_columna, _cols, _lotes, _t, claves_en_texto, clave_folio, folio_visible

DIAS = 365
PLACEHOLDERS = ("AQUINUMERODEFOLIO", "AQUIELNUMERODEFOLIO", "NUMERODEFOLIO", "FOLIO")


def _vacio(v):
    s = "".join(ch for ch in _t(v).upper() if ch.isalnum())
    return not s or s in PLACEHOLDERS or s.startswith("AQUI")


def _columna_folio_oc(cur):
    """(tabla, columna, largo) del dato particular «FOLIO ORDEN DE COMPRA» del pedido, o error claro."""
    cur.execute("""SELECT TRIM(RDB$RELATION_NAME) FROM RDB$RELATION_FIELDS
                   WHERE RDB$RELATION_NAME STARTING WITH 'LIBRES' AND TRIM(RDB$FIELD_NAME) = 'DOCTO_VE_ID'""")
    tablas = [r[0] for r in cur.fetchall()]
    tabla = next((t for t in tablas if t == "LIBRES_PED_VE"), None) or next((t for t in tablas if "PED" in t), None)
    if not tabla:
        raise microsip_escritura.ErrorMicrosip("Datos particulares", "No encontré la tabla de datos particulares de pedidos (LIBRES_PED_VE).")
    cur.execute("""SELECT TRIM(RF.RDB$FIELD_NAME), RF.RDB$DESCRIPTION, F.RDB$FIELD_TYPE, F.RDB$CHARACTER_LENGTH, F.RDB$FIELD_LENGTH
                   FROM RDB$RELATION_FIELDS RF JOIN RDB$FIELDS F ON F.RDB$FIELD_NAME = RF.RDB$FIELD_SOURCE
                   WHERE RF.RDB$RELATION_NAME = ?""", (tabla,))
    for nombre, desc, tipo, largo_c, largo in cur.fetchall():
        if nombre != "DOCTO_VE_ID" and _clasificar_columna(nombre, _t(desc)) == "folio_oc":
            if tipo not in (14, 37):
                raise microsip_escritura.ErrorMicrosip("Datos particulares", f"La columna {nombre} no es de texto.")
            return tabla, nombre, int(largo_c or largo or 0) or None
    raise microsip_escritura.ErrorMicrosip("Datos particulares", "No encontré el dato particular «(COMPRAS) FOLIO ORDEN DE COMPRA».")


def sincronizar(config: dict, probar: bool = False, dias: int = DIAS) -> dict:
    """Llena el folio de OC en los pedidos que lo tienen vacío. Regresa qué hizo (o qué haría, con probar=True)."""
    desde = date.today() - timedelta(days=dias)
    con = microsip_escritura._conectar(config)
    try:
        cur = con.cursor()
        tabla, columna, largo = _columna_folio_oc(cur)
        # Pedidos vigentes
        cur.execute("""SELECT DOCTO_VE_ID, FOLIO FROM DOCTOS_VE
                       WHERE TIPO_DOCTO = 'P' AND COALESCE(ESTATUS, '') <> 'C' AND FECHA >= ?""", (desde,))
        pedidos = {}
        for pid, folio in cur.fetchall():
            k = clave_folio(_t(folio))
            if k:
                pedidos.setdefault(k, []).append((pid, folio_visible(_t(folio))))
        # OC vigentes que mencionan un pedido (desde un poco antes, por si la OC es anterior al pedido)
        cur.execute("""SELECT FOLIO, FECHA, DESCRIPCION FROM DOCTOS_CM
                       WHERE TIPO_DOCTO = 'O' AND COALESCE(ESTATUS, '') <> 'C' AND FECHA >= ?
                       ORDER BY FECHA, FOLIO""", (desde - timedelta(days=30),))
        ocs = {}
        for folio, fecha, desc in cur.fetchall():
            f = folio_visible(_t(folio))
            for k in claves_en_texto(desc) & pedidos.keys():
                if f not in ocs.setdefault(k, []):
                    ocs[k].append(f)
        objetivo = {pid: (fol, ", ".join(ocs[k])) for k, lst in pedidos.items() if k in ocs for pid, fol in lst}
        # Lo que ya tienen los datos particulares
        actual = {}
        for lote in _lotes(objetivo):
            cur.execute(f'SELECT DOCTO_VE_ID, "{columna}" FROM "{tabla}" WHERE DOCTO_VE_ID IN ({",".join("?" * len(lote))})', tuple(lote))
            actual.update({r[0]: r[1] for r in cur.fetchall()})
        hechos, ya_tenian, sin_renglon, recortados = [], [], [], []
        for pid, (fol, valor) in sorted(objetivo.items(), key=lambda kv: kv[1][0]):
            if pid not in actual:
                sin_renglon.append({"pedido": fol, "oc": valor})
                continue
            if not _vacio(actual[pid]):
                ya_tenian.append({"pedido": fol, "tiene": _t(actual[pid]), "oc": valor})
                continue
            v = microsip_escritura._txt(valor, largo)
            if v != valor:
                recortados.append({"pedido": fol, "oc": valor, "cabe": v})
            cur.execute(f'UPDATE "{tabla}" SET "{columna}" = ? WHERE DOCTO_VE_ID = ?', (v, pid))
            hechos.append({"pedido": fol, "antes": _t(actual[pid]), "oc": v})
        if probar:
            con.rollback()
        else:
            con.commit()
        return {"probar": probar, "base": config.get("microsip_ruta_db"), "pruebas": bool(config.get("_pruebas")),
                "columna": f"{tabla}.{columna}", "pedidos_con_oc": len(objetivo), "llenados": hechos,
                "ya_tenian": ya_tenian, "sin_datos_particulares": sin_renglon, "recortados": recortados}
    except Exception:
        try:
            con.rollback()
        except Exception:
            pass
        raise
    finally:
        con.close()
