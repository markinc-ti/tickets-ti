"""Pago en efectivo quincenal, caja de ahorro y préstamos (RH de Mark Inc).

- Cada empleado (por No. de empleado de Microsip) puede tener un efectivo quincenal y un ahorro
  quincenal; el ahorro se descuenta del efectivo.
- Préstamo: uno activo por empleado, con el abono quincenal que acuerda RH; también se descuenta
  del efectivo hasta liquidarlo.
- Quincena: mientras está abierta, RH puede ajustar los montos de un empleado solo para esa quincena.
  Al cerrarla se guarda la foto de todos; con eso cuentan el saldo de ahorro y lo pagado del préstamo.
- Saldo de ahorro = ahorro de quincenas cerradas + movimientos (saldo inicial, ajustes, retiros).
"""
import calendar
import json
from datetime import date
from decimal import Decimal

import db


def _n(v):
    return float(v or 0)


def _r(v):
    return round(float(v or 0) + 1e-9, 2)


def quincena_de(fecha=None):
    f = fecha or db.ahora().date()
    if isinstance(f, str):
        f = date.fromisoformat(f[:10])
    if f.day <= 15:
        return date(f.year, f.month, 1), date(f.year, f.month, 15)
    return date(f.year, f.month, 16), date(f.year, f.month, calendar.monthrange(f.year, f.month)[1])


def _ahora_txt():
    return db.ahora().isoformat(timespec="seconds")


def _con():
    conn = db.get_connection()
    return conn, conn.cursor()


# ---------------- configuración por empleado ----------------

def configuraciones(empresa_id):
    conn, cur = _con()
    try:
        cur.execute("SELECT * FROM efectivo_empleados WHERE empresa_id = %s", (empresa_id,))
        return {r["numero_empleado"]: dict(r) for r in cur.fetchall()}
    finally:
        cur.close(); conn.close()


def guardar_config(empresa_id, numero, nombre, efectivo, ahorro, activo, nota, usuario_id):
    conn, cur = _con()
    try:
        cur.execute("""INSERT INTO efectivo_empleados (empresa_id, numero_empleado, nombre, efectivo_quincenal, ahorro_quincenal,
                                                        activo, nota, actualizado_por_id, actualizado_en)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (empresa_id, numero_empleado) DO UPDATE SET
                         nombre = COALESCE(EXCLUDED.nombre, efectivo_empleados.nombre),
                         efectivo_quincenal = EXCLUDED.efectivo_quincenal, ahorro_quincenal = EXCLUDED.ahorro_quincenal,
                         activo = EXCLUDED.activo, nota = EXCLUDED.nota,
                         actualizado_por_id = EXCLUDED.actualizado_por_id, actualizado_en = EXCLUDED.actualizado_en""",
                    (empresa_id, str(numero), nombre, Decimal(str(efectivo or 0)), Decimal(str(ahorro or 0)),
                     bool(activo), nota, usuario_id, _ahora_txt()))
        conn.commit()
    finally:
        cur.close(); conn.close()


# ---------------- saldos ----------------

def saldos_ahorro(empresa_id, numero=None):
    conn, cur = _con()
    try:
        filtro, params = ("AND p.numero_empleado = %s", (empresa_id, str(numero))) if numero else ("", (empresa_id,))
        cur.execute(f"""SELECT p.numero_empleado, SUM(p.ahorro) AS total FROM efectivo_pagos p
                        JOIN efectivo_quincenas q ON q.id = p.quincena_id
                        WHERE q.empresa_id = %s AND q.cerrada {filtro} GROUP BY p.numero_empleado""", params)
        out = {r["numero_empleado"]: _n(r["total"]) for r in cur.fetchall()}
        filtro2 = "AND numero_empleado = %s" if numero else ""
        cur.execute(f"""SELECT numero_empleado, SUM(monto) AS total FROM efectivo_ahorro_movs
                        WHERE empresa_id = %s {filtro2} GROUP BY numero_empleado""", params)
        for r in cur.fetchall():
            out[r["numero_empleado"]] = out.get(r["numero_empleado"], 0) + _n(r["total"])
        return {k: _r(v) for k, v in out.items()}
    finally:
        cur.close(); conn.close()


def prestamos(empresa_id, numero=None, solo_activos=False):
    """Préstamos con lo pagado (abonos de quincenas cerradas) y el saldo."""
    conn, cur = _con()
    try:
        cond = ["pr.empresa_id = %s"]; params = [empresa_id]
        if numero:
            cond.append("pr.numero_empleado = %s"); params.append(str(numero))
        if solo_activos:
            cond.append("pr.estado = 'activo'")
        cur.execute(f"""SELECT pr.*, COALESCE((SELECT SUM(p.abono) FROM efectivo_pagos p
                                               JOIN efectivo_quincenas q ON q.id = p.quincena_id
                                               WHERE p.prestamo_id = pr.id AND q.cerrada), 0) AS pagado
                        FROM efectivo_prestamos pr WHERE {' AND '.join(cond)} ORDER BY pr.id DESC""", params)
        out = []
        for r in cur.fetchall():
            d = dict(r)
            d["monto"], d["abono_quincenal"], d["pagado"] = _n(d["monto"]), _n(d["abono_quincenal"]), _n(d["pagado"])
            d["saldo"] = _r(max(d["monto"] - d["pagado"], 0))
            out.append(d)
        return out
    finally:
        cur.close(); conn.close()


def nuevo_prestamo(empresa_id, numero, monto, abono, fecha, motivo, usuario_id):
    if prestamos(empresa_id, numero, solo_activos=True):
        raise ValueError("Ya tiene un préstamo activo: liquídalo o cancélalo antes de dar otro.")
    if monto <= 0 or abono <= 0:
        raise ValueError("El monto y el abono deben ser mayores a cero.")
    conn, cur = _con()
    try:
        cur.execute("""INSERT INTO efectivo_prestamos (empresa_id, numero_empleado, monto, abono_quincenal, fecha, motivo,
                                                        creado_por_id, creado_en)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                    (empresa_id, str(numero), Decimal(str(monto)), Decimal(str(abono)), fecha, motivo, usuario_id, _ahora_txt()))
        pid = cur.fetchone()["id"]
        conn.commit()
        return pid
    finally:
        cur.close(); conn.close()


def cambiar_prestamo(empresa_id, prestamo_id, estado=None, abono=None):
    conn, cur = _con()
    try:
        if abono is not None:
            if abono <= 0:
                raise ValueError("El abono debe ser mayor a cero.")
            cur.execute("UPDATE efectivo_prestamos SET abono_quincenal = %s WHERE id = %s AND empresa_id = %s AND estado = 'activo'",
                        (Decimal(str(abono)), prestamo_id, empresa_id))
        if estado:
            cur.execute("UPDATE efectivo_prestamos SET estado = %s, cerrado_en = %s WHERE id = %s AND empresa_id = %s",
                        (estado, _ahora_txt(), prestamo_id, empresa_id))
        n = cur.rowcount
        conn.commit()
        return n > 0
    finally:
        cur.close(); conn.close()


def movimiento_ahorro(empresa_id, numero, tipo, monto, fecha, nota, usuario_id):
    if tipo not in ("saldo_inicial", "retiro", "ajuste"):
        raise ValueError("Tipo de movimiento inválido.")
    monto = float(monto)
    if tipo == "retiro":
        monto = -abs(monto)
        saldo = saldos_ahorro(empresa_id, numero).get(str(numero), 0)
        if abs(monto) > saldo + 0.001:
            raise ValueError(f"No puede retirar más de lo que tiene ahorrado (${saldo:,.2f}).")
    elif tipo == "saldo_inicial":
        monto = abs(monto)
    conn, cur = _con()
    try:
        cur.execute("""INSERT INTO efectivo_ahorro_movs (empresa_id, numero_empleado, tipo, monto, fecha, nota, creado_por_id, creado_en)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (empresa_id, str(numero), tipo, Decimal(str(monto)), fecha, nota, usuario_id, _ahora_txt()))
        conn.commit()
    finally:
        cur.close(); conn.close()


# ---------------- quincenas ----------------

def _quincena(cur, empresa_id, inicio, crear=False):
    cur.execute("SELECT * FROM efectivo_quincenas WHERE empresa_id = %s AND inicio = %s", (empresa_id, inicio.isoformat()))
    q = cur.fetchone()
    if q or not crear:
        return dict(q) if q else None
    _, fin = quincena_de(inicio)
    cur.execute("INSERT INTO efectivo_quincenas (empresa_id, inicio, fin) VALUES (%s,%s,%s) RETURNING *",
                (empresa_id, inicio.isoformat(), fin.isoformat()))
    return dict(cur.fetchone())


def filas_quincena(empresa_id, inicio, empleados_ms=None):
    """Renglones de la quincena (configuración + ajustes, o la foto si ya está cerrada)."""
    inicio, fin = quincena_de(inicio)
    conn, cur = _con()
    try:
        q = _quincena(cur, empresa_id, inicio)
        guardados = {}
        if q:
            cur.execute("SELECT * FROM efectivo_pagos WHERE quincena_id = %s", (q["id"],))
            guardados = {r["numero_empleado"]: dict(r) for r in cur.fetchall()}
    finally:
        cur.close(); conn.close()
    ms = {str(e["numero"]): e for e in (empleados_ms or [])}
    filas = []
    if q and q["cerrada"]:
        for num, g in guardados.items():
            filas.append(_fila(num, g.get("nombre"), g.get("puesto"), g["efectivo"], g["ahorro"], g["abono"],
                               g.get("prestamo_id"), g.get("nota"), True, None, g.get("detalle")))
    else:
        cfg = configuraciones(empresa_id)
        prest = {p["numero_empleado"]: p for p in prestamos(empresa_id, solo_activos=True)}
        numeros = {n for n, c in cfg.items() if c["activo"] and (_n(c["efectivo_quincenal"]) or _n(c["ahorro_quincenal"]))}
        numeros |= set(prest) | set(guardados)
        for num in numeros:
            c, p, g, e = cfg.get(num) or {}, prest.get(num), guardados.get(num), ms.get(num) or {}
            if e and not e.get("activo", True) and not g:
                continue  # baja en Microsip
            abono_def = min(p["abono_quincenal"], p["saldo"]) if p else 0
            if g:
                ef, ah, ab, nota, editado = g["efectivo"], g["ahorro"], g["abono"], g.get("nota"), True
            else:
                ef, ah, ab, nota, editado = c.get("efectivo_quincenal"), c.get("ahorro_quincenal"), abono_def, None, False
            filas.append(_fila(num, e.get("nombre") or c.get("nombre") or (g or {}).get("nombre"), e.get("puesto") or (g or {}).get("puesto"),
                               ef, ah, ab, p["id"] if p else None, nota, editado, p, (g or {}).get("detalle")))
    filas.sort(key=lambda f: (f["nombre"] or "", f["numero"]))
    tot = {k: _r(sum(f[k] for f in filas)) for k in ("efectivo", "ahorro", "abono", "neto")}
    return {"quincena": {"inicio": inicio.isoformat(), "fin": fin.isoformat(), "cerrada": bool(q and q["cerrada"]),
                         "cerrada_en": q.get("cerrada_en") if q else None},
            "filas": filas, "totales": tot}


def _fila(num, nombre, puesto, ef, ah, ab, prestamo_id, nota, editado, prestamo, detalle=None):
    ef, ah, ab = _r(ef), _r(ah), _r(ab)
    return {"detalle": detalle,"numero": num, "nombre": nombre or f"No. {num}", "puesto": puesto or "", "efectivo": ef, "ahorro": ah,
            "abono": ab, "neto": _r(ef - ah - ab), "prestamo_id": prestamo_id, "nota": nota, "editado": editado,
            "prestamo_saldo": prestamo["saldo"] if prestamo else None,
            "prestamo_abono": prestamo["abono_quincenal"] if prestamo else None}


def ajustar_fila(empresa_id, inicio, numero, efectivo, ahorro, abono, nota, usuario_id, nombre=None, puesto=None):
    inicio, _ = quincena_de(inicio)
    conn, cur = _con()
    try:
        q = _quincena(cur, empresa_id, inicio, crear=True)
        if q["cerrada"]:
            raise ValueError("La quincena ya está cerrada.")
        prest = prestamos(empresa_id, numero, solo_activos=True)
        if abono and not prest:
            raise ValueError("No tiene un préstamo activo: no se le puede poner abono.")
        if prest and abono and abono > prest[0]["saldo"] + 0.001:
            raise ValueError(f"El abono no puede ser mayor a lo que debe (${prest[0]['saldo']:,.2f}).")
        cur.execute("""INSERT INTO efectivo_pagos (quincena_id, numero_empleado, nombre, puesto, efectivo, ahorro, abono, prestamo_id,
                                                    nota, editado_por_id, editado_en)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (quincena_id, numero_empleado) DO UPDATE SET efectivo = EXCLUDED.efectivo, ahorro = EXCLUDED.ahorro,
                         abono = EXCLUDED.abono, prestamo_id = EXCLUDED.prestamo_id, nota = EXCLUDED.nota,
                         nombre = COALESCE(EXCLUDED.nombre, efectivo_pagos.nombre), puesto = COALESCE(EXCLUDED.puesto, efectivo_pagos.puesto),
                         editado_por_id = EXCLUDED.editado_por_id, editado_en = EXCLUDED.editado_en""",
                    (q["id"], str(numero), nombre, puesto, Decimal(str(efectivo or 0)), Decimal(str(ahorro or 0)),
                     Decimal(str(abono or 0)), prest[0]["id"] if prest else None, nota, usuario_id, _ahora_txt()))
        conn.commit()
    finally:
        cur.close(); conn.close()


def quitar_ajuste(empresa_id, inicio, numero):
    inicio, _ = quincena_de(inicio)
    conn, cur = _con()
    try:
        q = _quincena(cur, empresa_id, inicio)
        if q and not q["cerrada"]:
            cur.execute("DELETE FROM efectivo_pagos WHERE quincena_id = %s AND numero_empleado = %s", (q["id"], str(numero)))
            conn.commit()
    finally:
        cur.close(); conn.close()


def cerrar_quincena(empresa_id, inicio, usuario_id, empleados_ms=None):
    datos = filas_quincena(empresa_id, inicio, empleados_ms)
    if datos["quincena"]["cerrada"]:
        raise ValueError("La quincena ya estaba cerrada.")
    inicio_d = date.fromisoformat(datos["quincena"]["inicio"])
    conn, cur = _con()
    try:
        q = _quincena(cur, empresa_id, inicio_d, crear=True)
        for f in datos["filas"]:
            cur.execute("""INSERT INTO efectivo_pagos (quincena_id, numero_empleado, nombre, puesto, efectivo, ahorro, abono, prestamo_id, nota,
                                                        editado_por_id, editado_en)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                           ON CONFLICT (quincena_id, numero_empleado) DO UPDATE SET nombre = EXCLUDED.nombre, puesto = EXCLUDED.puesto,
                             efectivo = EXCLUDED.efectivo, ahorro = EXCLUDED.ahorro, abono = EXCLUDED.abono,
                             prestamo_id = EXCLUDED.prestamo_id, nota = EXCLUDED.nota""",
                        (q["id"], f["numero"], f["nombre"], f["puesto"], Decimal(str(f["efectivo"])), Decimal(str(f["ahorro"])),
                         Decimal(str(f["abono"])), f["prestamo_id"], f["nota"], usuario_id, _ahora_txt()))
        cur.execute("UPDATE efectivo_quincenas SET cerrada = TRUE, cerrada_por_id = %s, cerrada_en = %s WHERE id = %s",
                    (usuario_id, _ahora_txt(), q["id"]))
        conn.commit()
    finally:
        cur.close(); conn.close()
    # Préstamos que quedaron en 0 → liquidados
    for p in prestamos(empresa_id, solo_activos=True):
        if p["saldo"] <= 0.001:
            cambiar_prestamo(empresa_id, p["id"], estado="liquidado")
    return filas_quincena(empresa_id, inicio_d, empleados_ms)


def reabrir_quincena(empresa_id, inicio):
    inicio, _ = quincena_de(inicio)
    conn, cur = _con()
    try:
        cur.execute("UPDATE efectivo_quincenas SET cerrada = FALSE, cerrada_por_id = NULL, cerrada_en = NULL "
                    "WHERE empresa_id = %s AND inicio = %s", (empresa_id, inicio.isoformat()))
        conn.commit()
    finally:
        cur.close(); conn.close()
    # Un préstamo liquidado por esta quincena vuelve a activo si le queda saldo
    for p in prestamos(empresa_id):
        if p["estado"] == "liquidado" and p["saldo"] > 0.001:
            cambiar_prestamo(empresa_id, p["id"], estado="activo")


def quincenas_cerradas(empresa_id, limite=24):
    conn, cur = _con()
    try:
        cur.execute("""SELECT inicio, fin, cerrada_en FROM efectivo_quincenas WHERE empresa_id = %s AND cerrada
                       ORDER BY inicio DESC LIMIT %s""", (empresa_id, limite))
        return [dict(r) for r in cur.fetchall()]
    finally:
        cur.close(); conn.close()


def historial(empresa_id, numero):
    conn, cur = _con()
    try:
        cur.execute("""SELECT q.inicio, q.fin, p.efectivo, p.ahorro, p.abono, p.nota FROM efectivo_pagos p
                       JOIN efectivo_quincenas q ON q.id = p.quincena_id
                       WHERE q.empresa_id = %s AND q.cerrada AND p.numero_empleado = %s ORDER BY q.inicio DESC""",
                    (empresa_id, str(numero)))
        pagos = [{"inicio": r["inicio"], "fin": r["fin"], "efectivo": _n(r["efectivo"]), "ahorro": _n(r["ahorro"]),
                  "abono": _n(r["abono"]), "neto": _r(_n(r["efectivo"]) - _n(r["ahorro"]) - _n(r["abono"])), "nota": r["nota"]}
                 for r in cur.fetchall()]
        cur.execute("""SELECT tipo, monto, fecha, nota FROM efectivo_ahorro_movs WHERE empresa_id = %s AND numero_empleado = %s
                       ORDER BY fecha DESC, id DESC""", (empresa_id, str(numero)))
        movs = [{"tipo": r["tipo"], "monto": _n(r["monto"]), "fecha": r["fecha"], "nota": r["nota"]} for r in cur.fetchall()]
    finally:
        cur.close(); conn.close()
    return {"pagos": pagos, "movimientos": movs, "prestamos": prestamos(empresa_id, numero),
            "saldo_ahorro": saldos_ahorro(empresa_id, numero).get(str(numero), 0)}


def agregar_restante_prestamo(empresa_id, datos):
    """Para el comprobante: lo que le queda por pagar del préstamo después del abono de esa quincena."""
    ids = {f["prestamo_id"] for f in datos["filas"] if f.get("prestamo_id")}
    if not ids:
        return datos
    inicio, cerrada = datos["quincena"]["inicio"], datos["quincena"]["cerrada"]
    conn, cur = _con()
    try:
        cur.execute("""SELECT pr.id, pr.monto,
                              COALESCE((SELECT SUM(p.abono) FROM efectivo_pagos p JOIN efectivo_quincenas q ON q.id = p.quincena_id
                                        WHERE p.prestamo_id = pr.id AND q.cerrada AND q.inicio <= %s), 0) AS pagado
                       FROM efectivo_prestamos pr WHERE pr.empresa_id = %s AND pr.id = ANY(%s)""", (inicio, empresa_id, list(ids)))
        pagado = {r["id"]: (_n(r["monto"]), _n(r["pagado"])) for r in cur.fetchall()}
    finally:
        cur.close(); conn.close()
    for f in datos["filas"]:
        if f.get("prestamo_id") in pagado:
            monto, pag = pagado[f["prestamo_id"]]
            f["prestamo_restante"] = _r(max(monto - pag - (0 if cerrada else f["abono"]), 0))
    return datos


def pagos_cerrados_empleado(empresa_id, numero):
    """{inicio: renglón} de las quincenas YA CERRADAS (pagadas) de un empleado, para su recibo en Mi cuenta."""
    conn, cur = _con()
    try:
        cur.execute("""SELECT q.inicio, q.fin, p.efectivo, p.ahorro, p.abono, p.nota, p.prestamo_id, p.nombre, p.puesto, p.detalle
                       FROM efectivo_pagos p JOIN efectivo_quincenas q ON q.id = p.quincena_id
                       WHERE q.empresa_id = %s AND q.cerrada AND p.numero_empleado = %s""", (empresa_id, str(numero)))
        out = {}
        for r in cur.fetchall():
            ef, ah, ab = _r(r["efectivo"]), _r(r["ahorro"]), _r(r["abono"])
            out[r["inicio"]] = {"inicio": r["inicio"], "fin": r["fin"], "efectivo": ef, "ahorro": ah, "abono": ab,
                                "neto": _r(ef - ah - ab), "nota": r["nota"], "prestamo_id": r["prestamo_id"],
                                "nombre": r["nombre"], "puesto": r["puesto"], "detalle": r["detalle"]}
        return out
    finally:
        cur.close(); conn.close()



# ---------------- Comprobante detallado de pago (dic 2026) ----------------
# RH captura por empleado y quincena: sueldo diario, días, vacaciones, percepciones, deducciones y
# cuánto va por transferencia. Lo demás se entrega en efectivo. Se guarda en efectivo_pagos.detalle
# y sincroniza el renglón de la quincena (efectivo, ahorro, abono) para la lista y el cierre.

_PERCEPCIONES = ("sueldo", "vacaciones", "prima_vacacional", "compensacion", "comisiones", "otra_percepcion")
_DEDUCCIONES = ("ahorro", "prestamo", "otros_descuentos")


def calcular_detalle(d):
    """Normaliza lo capturado y saca totales. Importes en blanco se calculan con el sueldo diario."""
    d = dict(d or {})
    sd = _r(d.get("sueldo_diario"))
    for k in ("dias_nomina", "dias_trabajados", "dias_vacaciones"):
        d[k] = round(_n(d.get(k)), 2)
    auto = {"sueldo": d["dias_trabajados"] * sd, "vacaciones": d["dias_vacaciones"] * sd,
            "prima_vacacional": sd * 0.25 * d["dias_vacaciones"]}
    for k in _PERCEPCIONES + _DEDUCCIONES:
        v = d.get(k)
        d[k] = _r(auto.get(k, 0) if v in (None, "") else v)
        if d[k] < 0:
            raise ValueError("Los importes no pueden ser negativos.")
    d["sueldo_diario"] = sd
    d["total_percepciones"] = _r(sum(d[k] for k in _PERCEPCIONES))
    d["total_deducciones"] = _r(sum(d[k] for k in _DEDUCCIONES))
    d["neto"] = _r(d["total_percepciones"] - d["total_deducciones"])
    d["transferencia"] = _r(d.get("transferencia"))
    if d["transferencia"] > d["neto"] + 0.001:
        raise ValueError("La transferencia no puede ser mayor que el neto a pagar.")
    d["efectivo"] = _r(d["neto"] - d["transferencia"])
    for k in ("ausentismos", "observacion", "otra_percepcion_concepto", "otros_descuentos_concepto", "sucursal", "comisiones_detalle",
              "compensacion_detalle"):
        d[k] = (str(d.get(k) or "").strip())[:400] or None
    return d


def guardar_detalle(empresa_id, inicio, numero, detalle, usuario_id, nombre=None, puesto=None):
    d = calcular_detalle(detalle)
    # El renglón de la quincena: efectivo bruto = lo que se entrega en efectivo + lo que se le descuenta en efectivo.
    ajustar_fila(empresa_id, inicio, numero, _r(d["efectivo"] + d["ahorro"] + d["prestamo"]), d["ahorro"], d["prestamo"],
                 d.get("observacion"), usuario_id, nombre=nombre, puesto=puesto)
    inicio_d, _ = quincena_de(inicio)
    conn, cur = _con()
    try:
        q = _quincena(cur, empresa_id, inicio_d)
        cur.execute("UPDATE efectivo_pagos SET detalle = %s::jsonb WHERE quincena_id = %s AND numero_empleado = %s",
                    (json.dumps(d), q["id"], str(numero)))
        conn.commit()
    finally:
        cur.close(); conn.close()
    return d


def ultimo_detalle(empresa_id, numero):
    """El comprobante más reciente de esa persona (para proponer su sueldo diario)."""
    conn, cur = _con()
    try:
        cur.execute("""SELECT p.detalle FROM efectivo_pagos p JOIN efectivo_quincenas q ON q.id = p.quincena_id
                       WHERE q.empresa_id = %s AND p.numero_empleado = %s AND p.detalle IS NOT NULL
                       ORDER BY q.inicio DESC LIMIT 1""", (empresa_id, str(numero)))
        r = cur.fetchone()
        return r["detalle"] if r else None
    finally:
        cur.close(); conn.close()
