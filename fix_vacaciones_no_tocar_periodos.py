# -*- coding: utf-8 -*-
"""Vacaciones Microsip: PERIODOS_VAC.DIAS son los dias OTORGADOS; aprobar/cancelar ya no los modifica y el saldo se calcula como Microsip (otorgados menos VACACIONES)."""
import os, sys

NOMBRE = 'fix_vacaciones_no_tocar_periodos'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_vacaciones.py'

ARCHIVOS = {
 "backend/microsip.py": [
  [
   "\"\"\"\nimport os\nimport re\n\nimport fdb\n",
   "\"\"\"\nimport os\nimport re\nfrom datetime import date\n\nimport fdb\n"
  ],
  [
   "    return resultado\n\n\ndef obtener_periodos_vacacionales_empleado(config: dict, empleado_id):\n    \"\"\"Los periodos vacacionales REALES tal como los calcula Microsip\n    (tabla PERIODOS_VAC) — DIAS_CALC es lo otorgado según antigüedad,\n    DIAS es lo que le queda disponible ahora mismo (ya restando lo que\n    haya consumido); más recientes primero.\"\"\"\n    if not empleado_id:\n        return []\n    con = _conectar(config)",
   "    return resultado\n\n\ndef asignar_consumo_vacaciones(periodos, vacaciones):\n    \"\"\"Cómo cuenta Microsip (confirmado con la base real, 2 dic 2026): PERIODOS_VAC.DIAS son los DÍAS OTORGADOS\n    (DIAS_CALC lo calculado por ley); lo consumido NO se guarda en el periodo, sale de VACACIONES.\n    Cada vacación (por fecha) se toma del periodo más viejo que todavía tenga días y no haya caducado en esa fecha.\n    periodos: [{\"fecha_inicial\", \"otorgados\", \"fecha_caducidad\"}] (fechas date); vacaciones: [(fecha, dias)].\n    Regresa la lista de periodos con \"consumidos\" y \"disponibles\".\"\"\"\n    per = sorted(periodos, key=lambda p: p[\"fecha_inicial\"] or date.min)\n    for p in per:\n        p[\"consumidos\"] = 0.0\n    for f, d in sorted(vacaciones, key=lambda x: x[0] or date.min):\n        falta = float(d or 0)\n        vivos = [p for p in per if not p.get(\"fecha_caducidad\") or not f or p[\"fecha_caducidad\"] >= f]\n        for p in vivos:\n            if falta <= 1e-9:\n                break\n            usar = min(falta, max(p[\"otorgados\"] - p[\"consumidos\"], 0))\n            p[\"consumidos\"] += usar\n            falta -= usar\n        if falta > 1e-9 and per:\n            (vivos or per)[-1][\"consumidos\"] += falta   # pidió más de lo que tenía: queda en negativo\n    for p in per:\n        p[\"disponibles\"] = round(p[\"otorgados\"] - p[\"consumidos\"], 4)\n        p[\"consumidos\"] = round(p[\"consumidos\"], 4)\n    return per\n\n\ndef obtener_periodos_vacacionales_empleado(config: dict, empleado_id):\n    \"\"\"Los periodos vacacionales REALES de Microsip: días otorgados (PERIODOS_VAC.DIAS), consumidos (las vacaciones\n    registradas en VACACIONES, del periodo más viejo al más nuevo) y disponibles; más recientes primero.\n    Ojo: la pantalla de Microsip solo cuenta como consumidas las vacaciones que ya entraron en una nómina calculada;\n    aquí se restan todas las registradas (también las que todavía no llegan).\"\"\"\n    if not empleado_id:\n        return []\n    con = _conectar(config)"
  ],
  [
   "        ORDER BY FECHA_INICIAL DESC\n    \"\"\", (empleado_id,))\n    filas = cur.fetchall()\n    con.close()\n    resultado = []\n    for fecha_inicial, dias_otorgados, dias_disponibles, fecha_caducidad, estatus in filas:\n        dias_otorgados = float(dias_otorgados) if dias_otorgados is not None else 0.0\n        dias_disponibles = float(dias_disponibles) if dias_disponibles is not None else 0.0\n        resultado.append({\n            \"fecha_inicial\": fecha_inicial.isoformat() if fecha_inicial else None,\n            \"dias_otorgados\": dias_otorgados,\n            \"dias_disponibles\": dias_disponibles,\n            \"dias_consumidos\": dias_otorgados - dias_disponibles,\n            \"fecha_caducidad\": fecha_caducidad.isoformat() if fecha_caducidad else None,\n            \"estatus\": (estatus or \"\").strip(),\n        })\n    return resultado\n    \"\"\"Historial de vacaciones registradas en Microsip para ese",
   "        ORDER BY FECHA_INICIAL DESC\n    \"\"\", (empleado_id,))\n    filas = cur.fetchall()\n    cur.execute(\"SELECT FECHA_INICIAL, DIAS FROM VACACIONES WHERE EMPLEADO_ID = ?\", (empleado_id,))\n    vacs = [(f, float(d or 0)) for f, d in cur.fetchall()]\n    con.close()\n    periodos = []\n    for fecha_inicial, dias_calc, dias, fecha_caducidad, estatus in filas:\n        otorgados = float(dias) if dias is not None else (float(dias_calc) if dias_calc is not None else 0.0)\n        periodos.append({\"fecha_inicial\": fecha_inicial, \"otorgados\": otorgados, \"fecha_caducidad\": fecha_caducidad,\n                         \"estatus\": (estatus or \"\").strip(), \"por_ley\": float(dias_calc) if dias_calc is not None else None})\n    asignar_consumo_vacaciones(periodos, vacs)\n    resultado = []\n    for p in sorted(periodos, key=lambda p: p[\"fecha_inicial\"] or date.min, reverse=True):\n        resultado.append({\n            \"fecha_inicial\": p[\"fecha_inicial\"].isoformat() if p[\"fecha_inicial\"] else None,\n            \"dias_otorgados\": p[\"otorgados\"],\n            \"dias_disponibles\": p[\"disponibles\"],\n            \"dias_consumidos\": p[\"consumidos\"],\n            \"fecha_caducidad\": p[\"fecha_caducidad\"].isoformat() if p[\"fecha_caducidad\"] else None,\n            \"estatus\": p[\"estatus\"],\n        })\n    return resultado\n    \"\"\"Historial de vacaciones registradas en Microsip para ese"
  ]
 ],
 "backend/microsip_vacaciones.py": [
  [
   "    return next(iter(p))\n\n\ndef _vigentes(periodos, hoy):\n    \"\"\"Periodos con días y sin caducar, del más viejo al más nuevo.\"\"\"\n    r = []\n    for p in periodos:\n        disp = float(p.get(\"DIAS\") or 0)\n        cad = p.get(\"FECHA_CADUCIDAD\")\n        if disp > 0 and (not cad or _a_fecha(cad) >= hoy):\n            r.append(p)\n    return r\n\n\ndef _estatus_frecuentes(esq):",
   "    return next(iter(p))\n\n\ndef _saldo(esq, empleado_id, al_dia):\n    \"\"\"Días disponibles como los cuenta Microsip: otorgados (PERIODOS_VAC.DIAS) menos las vacaciones de VACACIONES,\n    del periodo más viejo al más nuevo; solo periodos sin caducar en `al_dia`.\"\"\"\n    per = [{\"fecha_inicial\": _a_fecha(p[\"FECHA_INICIAL\"]) if p.get(\"FECHA_INICIAL\") else None,\n            \"otorgados\": float(p.get(\"DIAS\") if p.get(\"DIAS\") is not None else (p.get(\"DIAS_CALC\") or 0)),\n            \"fecha_caducidad\": _a_fecha(p[\"FECHA_CADUCIDAD\"]) if p.get(\"FECHA_CADUCIDAD\") else None}\n           for p in _periodos(esq, empleado_id)]\n    esq.cur.execute(\"SELECT FECHA_INICIAL, DIAS FROM VACACIONES WHERE EMPLEADO_ID = ?\", (empleado_id,))\n    vacs = [(_a_fecha(f) if f else None, float(d or 0)) for f, d in esq.cur.fetchall()]\n    microsip.asignar_consumo_vacaciones(per, vacs)\n    return round(sum(max(p[\"disponibles\"], 0) for p in per\n                     if not p[\"fecha_caducidad\"] or p[\"fecha_caducidad\"] >= al_dia), 4)\n\n\ndef _estatus_frecuentes(esq):"
  ],
  [
   "        raise mse.ErrorMicrosip(\"Vacaciones\", \"no existe la tabla VACACIONES en esta base de Microsip\")\n    inicio = _a_fecha(fecha_inicio)\n    hoy = _hoy()\n    periodos = _periodos(esq, empleado_id)\n    vigentes = _vigentes(periodos, inicio if inicio > hoy else hoy)\n    disponibles = sum(float(p.get(\"DIAS\") or 0) for p in vigentes)\n    if float(dias) > disponibles + 1e-6:\n        raise mse.ErrorMicrosip(\"Vacaciones\", f\"en Microsip solo tiene {disponibles:g} día(s) disponible(s) y se pidieron {float(dias):g}\")\n    antes = {(_id_periodo(p), p[_id_periodo(p)]): float(p.get(\"DIAS\") or 0) for p in periodos}\n\n    plantilla = esq.fila(\"SELECT FIRST 1 * FROM VACACIONES ORDER BY FECHA_INICIAL DESC\") or {}\n    id_col = next((c for c in (\"VACACION_ID\", \"VACACIONES_ID\", \"VAC_ID\") if c in cols), None)",
   "        raise mse.ErrorMicrosip(\"Vacaciones\", \"no existe la tabla VACACIONES en esta base de Microsip\")\n    inicio = _a_fecha(fecha_inicio)\n    hoy = _hoy()\n    disponibles = _saldo(esq, empleado_id, inicio if inicio > hoy else hoy)\n    if float(dias) > disponibles + 1e-6:\n        raise mse.ErrorMicrosip(\"Vacaciones\", f\"en Microsip solo tiene {disponibles:g} día(s) disponible(s) y se pidieron {float(dias):g}\")\n\n    plantilla = esq.fila(\"SELECT FIRST 1 * FROM VACACIONES ORDER BY FECHA_INICIAL DESC\") or {}\n    id_col = next((c for c in (\"VACACION_ID\", \"VACACIONES_ID\", \"VAC_ID\") if c in cols), None)"
  ],
  [
   "    for c in (\"FECHA_REGRESO\", \"FECHA_REINGRESO\"):\n        if c in cols:\n            valores[c] = regreso\n    per_col = next((c for c in (\"PERIODO_VAC_ID\", \"PERIODO_ID\") if c in cols), None)\n    if per_col and vigentes:\n        valores[per_col] = vigentes[0][_id_periodo(vigentes[0])]\n    for c, v in ((\"USUARIO_CREADOR\", esq.usuario), (\"USUARIO_ULT_MODIF\", esq.usuario),\n                 (\"FECHA_HORA_CREACION\", mse._ahora()), (\"FECHA_HORA_ULT_MODIF\", mse._ahora())):\n        if c in cols:",
   "    for c in (\"FECHA_REGRESO\", \"FECHA_REINGRESO\"):\n        if c in cols:\n            valores[c] = regreso\n    # PERIODO_VAC_ID se deja vacío, como lo hace Microsip (él reparte la vacación entre los periodos).\n    for c, v in ((\"USUARIO_CREADOR\", esq.usuario), (\"USUARIO_ULT_MODIF\", esq.usuario),\n                 (\"FECHA_HORA_CREACION\", mse._ahora()), (\"FECHA_HORA_ULT_MODIF\", mse._ahora())):\n        if c in cols:"
  ],
  [
   "    except fdb.DatabaseError as e:\n        raise mse.ErrorMicrosip(\"Vacaciones (alta)\", mse._error_fb(e))\n\n    # ¿Microsip descontó solo (trigger)? Si no, se descuenta aquí, del periodo\n    # vigente más viejo al más nuevo.\n    despues = {(_id_periodo(p), p[_id_periodo(p)]): float(p.get(\"DIAS\") or 0) for p in _periodos(esq, empleado_id)}\n    descontado = sum(antes[k] - despues.get(k, antes[k]) for k in antes)\n    manual = False\n    if descontado < float(dias) - 1e-6:\n        manual = True\n        faltan = float(dias) - max(descontado, 0)\n        for p in vigentes:\n            if faltan <= 0:\n                break\n            k = (_id_periodo(p), p[_id_periodo(p)])\n            disp = despues.get(k, float(p.get(\"DIAS\") or 0))\n            usar = min(disp, faltan)\n            if usar > 0:\n                try:\n                    mse._actualizar(esq, \"PERIODOS_VAC\", k[0], k[1], {\"DIAS\": round(disp - usar, 4)})\n                except fdb.DatabaseError as e:\n                    raise mse.ErrorMicrosip(\"Vacaciones (descontar del periodo)\", mse._error_fb(e))\n                faltan -= usar\n    return {\"vacacion_id\": vac_id, \"fecha_final\": fin.isoformat(), \"descontado_por_microsip\": not manual,\n            \"disponibles_antes\": disponibles, \"disponibles_despues\": round(disponibles - float(dias), 4), \"avisos\": avisos}\n\n",
   "    except fdb.DatabaseError as e:\n        raise mse.ErrorMicrosip(\"Vacaciones (alta)\", mse._error_fb(e))\n\n    # Los periodos (PERIODOS_VAC) NO se tocan: ahí están los días OTORGADOS; Microsip cuenta lo consumido con\n    # VACACIONES (corregido el 2 dic 2026: antes se restaban del periodo y bajaba lo otorgado).\n    return {\"vacacion_id\": vac_id, \"fecha_final\": fin.isoformat(), \"descontado_por_microsip\": True,\n            \"disponibles_antes\": disponibles, \"disponibles_despues\": round(disponibles - float(dias), 4), \"avisos\": avisos}\n\n"
  ],
  [
   "\n\ndef cancelar_vacacion(config, *, numero_empleado, vacacion_id, dias, usuario=None):\n    \"\"\"Borra de Microsip una vacación que se registró desde la app y regresa\n    los días al saldo. Si Microsip los regresa solo (trigger), no se toca\n    nada más; si no, se regresan aquí a los periodos vigentes al revés de como\n    se descontaron (del más nuevo al más viejo), sin pasar lo que cada periodo\n    otorgó (DIAS_CALC).\"\"\"\n    con = mse._conectar(config)\n    try:\n        esq = mse._Esquema(con.cursor(), usuario)",
   "\n\ndef cancelar_vacacion(config, *, numero_empleado, vacacion_id, dias, usuario=None):\n    \"\"\"Borra de Microsip una vacación que se registró desde la app. Los días regresan solos al saldo:\n    Microsip cuenta lo consumido con VACACIONES; los periodos (días otorgados) no se tocan.\"\"\"\n    con = mse._conectar(config)\n    try:\n        esq = mse._Esquema(con.cursor(), usuario)"
  ],
  [
   "        emp = _empleado(esq, numero_empleado) if numero_empleado else None\n        if emp and emp[\"EMPLEADO_ID\"] != empleado_id:\n            raise mse.ErrorMicrosip(\"Vacaciones\", \"esa vacación de Microsip es de otro empleado; no se tocó\")\n        antes = {(_id_periodo(p), p[_id_periodo(p)]): float(p.get(\"DIAS\") or 0) for p in _periodos(esq, empleado_id)}\n        try:\n            esq.cur.execute(f\"DELETE FROM VACACIONES WHERE {id_col} = ?\", (vacacion_id,))\n        except fdb.DatabaseError as e:\n            raise mse.ErrorMicrosip(\"Vacaciones (borrar)\", mse._error_fb(e))\n        periodos = _periodos(esq, empleado_id)\n        despues = {(_id_periodo(p), p[_id_periodo(p)]): float(p.get(\"DIAS\") or 0) for p in periodos}\n        regresado = sum(despues.get(k, v) - v for k, v in antes.items())\n        manual = 0.0\n        faltan = float(dias) - max(regresado, 0)\n        if faltan > 1e-6:\n            hoy = _hoy()\n            vigentes = [p for p in periodos if not p.get(\"FECHA_CADUCIDAD\") or _a_fecha(p[\"FECHA_CADUCIDAD\"]) >= hoy]\n            if not vigentes:\n                vigentes = periodos[-1:]\n            vigentes = list(reversed(vigentes))\n            for i, p in enumerate(vigentes):\n                if faltan <= 1e-6:\n                    break\n                k = (_id_periodo(p), p[_id_periodo(p)])\n                disp = despues.get(k, float(p.get(\"DIAS\") or 0))\n                tope = float(p[\"DIAS_CALC\"]) if p.get(\"DIAS_CALC\") is not None else None\n                cabe = faltan if tope is None or i == len(vigentes) - 1 else max(min(faltan, tope - disp), 0)\n                if cabe > 0:\n                    try:\n                        mse._actualizar(esq, \"PERIODOS_VAC\", k[0], k[1], {\"DIAS\": round(disp + cabe, 4)})\n                    except fdb.DatabaseError as e:\n                        raise mse.ErrorMicrosip(\"Vacaciones (regresar días al periodo)\", mse._error_fb(e))\n                    faltan -= cabe\n                    manual += cabe\n        con.commit()\n        return {\"borrada\": vacacion_id, \"regresados_por_microsip\": round(max(regresado, 0), 4), \"regresados_por_app\": round(manual, 4)}\n    except fdb.DatabaseError as e:\n        con.rollback()\n        raise mse.ErrorMicrosip(\"Microsip\", mse._error_fb(e))",
   "        emp = _empleado(esq, numero_empleado) if numero_empleado else None\n        if emp and emp[\"EMPLEADO_ID\"] != empleado_id:\n            raise mse.ErrorMicrosip(\"Vacaciones\", \"esa vacación de Microsip es de otro empleado; no se tocó\")\n        try:\n            esq.cur.execute(f\"DELETE FROM VACACIONES WHERE {id_col} = ?\", (vacacion_id,))\n        except fdb.DatabaseError as e:\n            raise mse.ErrorMicrosip(\"Vacaciones (borrar)\", mse._error_fb(e))\n        con.commit()\n        return {\"borrada\": vacacion_id, \"regresados_por_microsip\": float(dias or 0), \"regresados_por_app\": 0.0}\n    except fdb.DatabaseError as e:\n        con.rollback()\n        raise mse.ErrorMicrosip(\"Microsip\", mse._error_fb(e))"
  ],
  [
   "        esq.cur.execute(\"\"\"SELECT TRIM(RDB$TRIGGER_NAME), RDB$TRIGGER_TYPE FROM RDB$TRIGGERS\n                           WHERE RDB$RELATION_NAME = 'VACACIONES' AND COALESCE(RDB$TRIGGER_INACTIVE, 0) = 0\"\"\")\n        trig = [f\"{n} ({t})\" for n, t in esq.cur.fetchall()]\n        paso(\"Triggers de VACACIONES\", True, \", \".join(trig) if trig else \"Ninguno (los días del periodo los descontará la app)\")\n        r[\"estatus_usados\"] = [{\"estatus\": e, \"veces\": n} for e, n in _estatus_frecuentes(esq)]\n        paso(\"Estatus que usa Microsip\", True, \", \".join(f\"'{e}' ({n})\" for e, n in _estatus_frecuentes(esq)) or \"sin registros\")\n        esq.cur.execute(\"SELECT FIRST 5 * FROM VACACIONES ORDER BY FECHA_INICIAL DESC\")",
   "        esq.cur.execute(\"\"\"SELECT TRIM(RDB$TRIGGER_NAME), RDB$TRIGGER_TYPE FROM RDB$TRIGGERS\n                           WHERE RDB$RELATION_NAME = 'VACACIONES' AND COALESCE(RDB$TRIGGER_INACTIVE, 0) = 0\"\"\")\n        trig = [f\"{n} ({t})\" for n, t in esq.cur.fetchall()]\n        paso(\"Triggers de VACACIONES\", True, \", \".join(trig) if trig else \"Ninguno (Microsip cuenta lo consumido con VACACIONES; los periodos no se tocan)\")\n        r[\"estatus_usados\"] = [{\"estatus\": e, \"veces\": n} for e, n in _estatus_frecuentes(esq)]\n        paso(\"Estatus que usa Microsip\", True, \", \".join(f\"'{e}' ({n})\" for e, n in _estatus_frecuentes(esq)) or \"sin registros\")\n        esq.cur.execute(\"SELECT FIRST 5 * FROM VACACIONES ORDER BY FECHA_INICIAL DESC\")"
  ],
  [
   "            return r\n        prueba = _registrar(esq, emp[\"EMPLEADO_ID\"], _hoy() + timedelta(days=30), 1, \"PRUEBA TICKETS-TI (se deshace)\", estatus)\n        paso(\"Alta de 1 día (deshecha)\", True,\n             f\"Fin {prueba['fecha_final']} · disponibles {prueba['disponibles_antes']:g} → {prueba['disponibles_despues']:g} · \"\n             + (\"Microsip descontó solo el día\" if prueba[\"descontado_por_microsip\"] else \"la app descontó el día del periodo\"))\n        r[\"ok\"] = True\n    except mse.ErrorMicrosip as e:\n        paso(e.paso, False, e.detalle)",
   "            return r\n        prueba = _registrar(esq, emp[\"EMPLEADO_ID\"], _hoy() + timedelta(days=30), 1, \"PRUEBA TICKETS-TI (se deshace)\", estatus)\n        paso(\"Alta de 1 día (deshecha)\", True,\n             f\"Fin {prueba['fecha_final']} · disponibles {prueba['disponibles_antes']:g} → {prueba['disponibles_despues']:g} (los periodos no se tocan)\")\n        r[\"ok\"] = True\n    except mse.ErrorMicrosip as e:\n        paso(e.paso, False, e.detalle)"
  ]
 ]
}

NUEVOS = {}


def leer(ruta):
    with open(ruta, "rb") as f:
        crudo = f.read().decode("utf-8")
    return crudo.replace("\r\n", "\n"), "\r\n" in crudo


def escribir(ruta, texto, crlf):
    if crlf:
        texto = texto.replace("\n", "\r\n")
    with open(ruta, "wb") as f:
        f.write(texto.encode("utf-8"))


def main():
    if sys.version_info < (3, 0):
        print("Este script necesita Python 3. Correlo con:  py -3 " + NOMBRE)
        sys.exit(1)
    if not os.path.exists(MARCA):
        print("Corre el script dentro de la carpeta " + CARPETA + " (no encontre " + MARCA + ").")
        sys.exit(1)
    cambios, errores = {}, []
    for ruta, pasos in ARCHIVOS.items():
        texto, crlf = leer(ruta)
        original = texto
        for i, (viejo, nuevo) in enumerate(pasos, 1):
            if nuevo in texto:
                continue
            n = texto.count(viejo)
            if n == 1:
                texto = texto.replace(viejo, nuevo)
            else:
                errores.append("{}: cambio #{} -- {}".format(ruta, i, "no encontre el texto donde va" if n == 0 else "el texto aparece varias veces"))
        if texto != original:
            cambios[ruta] = (texto, crlf)
    if errores:
        print("No se cambio nada. Problemas:")
        for e in errores:
            print("  - " + e)
        sys.exit(1)
    nuevos = 0
    for ruta, contenido in NUEVOS.items():
        if os.path.exists(ruta) and leer(ruta)[0] == contenido:
            continue
        os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
        escribir(ruta, contenido, False)
        print("Creado/actualizado:", ruta)
        nuevos += 1
    for ruta, (texto, crlf) in cambios.items():
        escribir(ruta, texto, crlf)
        print("Actualizado:", ruta)
    if not cambios and not nuevos:
        print("Todo ya estaba aplicado, no hubo cambios.")
    else:
        print("Listo. Ahora sube los cambios con git (add, commit, push).")


if __name__ == "__main__":
    main()
