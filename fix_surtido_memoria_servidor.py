# -*- coding: utf-8 -*-
"""Sugerencia de compras: usa mucha menos memoria (la venta de 1 anio se guarda compacta, la pantalla ya no recibe el detalle y se libera la memoria despues de cada consulta). Evita el error 502."""
import os, sys

NOMBRE = 'fix_surtido_memoria_servidor.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_surtido.py'

ARCHIVOS = {
 "backend/microsip_surtido.py": [
  [
   "lo mande CEDIS) y cuáles piden traspaso pero no lo venden (no mandarles más y regresar lo que tienen).\nNunca escribe nada en Microsip.\n\"\"\"\nimport math\nimport re\nfrom datetime import date, timedelta\n\nimport microsip",
   "lo mande CEDIS) y cuáles piden traspaso pero no lo venden (no mandarles más y regresar lo que tienen).\nNunca escribe nada en Microsip.\n\"\"\"\nimport gc\nimport math\nimport re\nfrom array import array\nfrom datetime import date, timedelta\n\nimport microsip"
  ],
  [
   "LUNES_BASE = date(2000, 1, 3)   # lunes: las semanas se cuentan desde aquí\n\n\ndef _lunes(n):\n    return LUNES_BASE + timedelta(days=int(n) * 7)\n\n\ndef _ventas(cur, desde, hasta, corte_reciente, diag, detalle_pv=False):\n    \"\"\"{(almacen, articulo): {\"u\": unidades, \"dias\": set(semanas), \"u30\": unidades recientes, \"por_dia\": {lunes: u}}}\n    Para que un año completo sea rápido, la venta se trae SUMADA POR SEMANA (lunes a domingo) y no por día.\n    Aparte se leen los días que abrió cada almacén (para los días hábiles).\"\"\"\n    v = {}",
   "LUNES_BASE = date(2000, 1, 3)   # lunes: las semanas se cuentan desde aquí\n\n\n_LUNES = {}\n\n\ndef _lunes(n):\n    n = int(n)\n    f = _LUNES.get(n)\n    if f is None:\n        f = _LUNES[n] = LUNES_BASE + timedelta(days=n * 7)\n    return f\n\n\ndef por_semana(v):\n    \"\"\"[(lunes, unidades)] ordenado, de una venta compacta (ver _compactar).\"\"\"\n    if not v or not v.get(\"sem\"):\n        return []\n    return [(_lunes(i), u) for i, u in zip(v[\"sem\"], v[\"uds\"])]\n\n\ndef _compactar(v):\n    \"\"\"La venta de un año son cientos de miles de semanas: guardarlas en dicts/sets con fechas usaba ~170 MB y tumbaba el\n    servidor (Render, 512 MB). Se guardan en arreglos (array) de semanas y unidades: ~10 bytes por semana.\"\"\"\n    for k, x in list(v.items()):\n        items = sorted(x[\"por_dia\"].items())\n        v[k] = {\"u\": x[\"u\"], \"u30\": x[\"u30\"], \"n_dias\": len(x[\"dias\"]),\n                \"sem\": array(\"i\", [(f - LUNES_BASE).days // 7 for f, _ in items]), \"uds\": array(\"d\", [u for _, u in items])}\n    return v\n\n\ndef liberar_memoria():\n    \"\"\"Después de un reporte grande: recoger basura y devolver al sistema la memoria libre (glibc no la regresa sola).\"\"\"\n    gc.collect()\n    try:\n        import ctypes\n        ctypes.CDLL(\"libc.so.6\").malloc_trim(0)\n    except Exception:\n        pass\n\n\ntry:  # Menos 'arenas' de malloc por hilo: cada petición corre en otro hilo y cada arena se queda con memoria.\n    import ctypes as _ct\n    _ct.CDLL(\"libc.so.6\").mallopt(-8, 2)   # M_ARENA_MAX = 2\nexcept Exception:\n    pass\n\n\ndef _ventas(cur, desde, hasta, corte_reciente, diag, detalle_pv=False):\n    \"\"\"{(almacen, articulo): {\"u\", \"u30\", \"n_dias\", \"sem\": array de semanas, \"uds\": array de unidades}} (ver _compactar).\n    Para que un año completo sea rápido, la venta se trae SUMADA POR SEMANA (lunes a domingo) y no por día.\n    Aparte se leen los días que abrió cada almacén (para los días hábiles).\"\"\"\n    v = {}"
  ],
  [
   "                        WHERE p.TIPO_DOCTO IN ('F', 'R') AND p.FECHA >= ? AND p.FECHA <= ?{cancel} GROUP BY 1, 2\"\"\", (desde, hasta))\n        for alm, f in cur.fetchall():\n            abiertos.setdefault(alm, set()).add(f)\n    return v, abiertos\n\n\ndef _existencias(cur):",
   "                        WHERE p.TIPO_DOCTO IN ('F', 'R') AND p.FECHA >= ? AND p.FECHA <= ?{cancel} GROUP BY 1, 2\"\"\", (desde, hasta))\n        for alm, f in cur.fetchall():\n            abiertos.setdefault(alm, set()).add(f)\n    return _compactar(v), abiertos\n\n\ndef _existencias(cur):"
  ],
  [
   "    total = max(0.0, v[\"u\"])\n    if not ignorar_atipicas or total <= 0:\n        return total, False, []\n    dias_pos = sorted(u for u in v.get(\"por_dia\", {}).values() if u > 0)\n    if len(dias_pos) < MIN_DIAS_VENTA:\n        recortes = [(f, u, TOPE_ESPORADICA, 0) for f, u in sorted(v.get(\"por_dia\", {}).items()) if u > TOPE_ESPORADICA]\n        ajustado = sum(min(u, TOPE_ESPORADICA) for u in dias_pos)\n        return ajustado, bool(recortes), recortes\n    n = len(dias_pos)\n    mediana = dias_pos[n // 2] if n % 2 else (dias_pos[n // 2 - 1] + dias_pos[n // 2]) / 2\n    tope = max(FACTOR_ATIPICO * mediana, mediana + MARGEN_ATIPICO)\n    ajustado, atipicos = 0.0, []\n    for f, u in sorted(v.get(\"por_dia\", {}).items()):\n        if u > tope:\n            atipicos.append((f, u, tope, mediana))\n            ajustado += tope",
   "    total = max(0.0, v[\"u\"])\n    if not ignorar_atipicas or total <= 0:\n        return total, False, []\n    semanas = por_semana(v)\n    dias_pos = sorted(u for _, u in semanas if u > 0)\n    if len(dias_pos) < MIN_DIAS_VENTA:\n        recortes = [(f, u, TOPE_ESPORADICA, 0) for f, u in semanas if u > TOPE_ESPORADICA]\n        ajustado = sum(min(u, TOPE_ESPORADICA) for u in dias_pos)\n        return ajustado, bool(recortes), recortes\n    n = len(dias_pos)\n    mediana = dias_pos[n // 2] if n % 2 else (dias_pos[n // 2 - 1] + dias_pos[n // 2]) / 2\n    tope = max(FACTOR_ATIPICO * mediana, mediana + MARGEN_ATIPICO)\n    ajustado, atipicos = 0.0, []\n    for f, u in semanas:\n        if u > tope:\n            atipicos.append((f, u, tope, mediana))\n            ajustado += tope"
  ],
  [
   "        i = info[a]\n        filas = {}\n        for t in tiendas:\n            v = ventas.get((t, a), {\"u\": 0.0, \"dias\": set(), \"u30\": 0.0, \"por_dia\": {}})\n            u_real = max(0.0, v[\"u\"])\n            u, esporadica, atip = ajustar_venta(v, ignorar_atipicas)\n            for fch, pzs, tope, med in atip:\n                atipicas.append({\"articulo_id\": a, \"clave\": i[\"clave\"], \"articulo\": i[\"nombre\"], \"sucursal\": nom(t),\n                                 \"fecha\": fch.isoformat() if hasattr(fch, \"isoformat\") else str(fch), \"piezas\": pzs,\n                                 \"se_tomaron\": round(tope, 1),\n                                 \"motivo\": (f\"Solo vendió en {len(v['dias'])} semana(s) del periodo (venta esporádica): de esa semana se tomaron {tope:,.0f} pzas.\"\n                                            if esporadica else f\"Esa semana vendió {pzs:,.0f} y en una semana normal vende {med:,.0f}: solo se tomaron {tope:,.0f}.\")})\n            vd = u / habiles[t]                     # venta por día hábil\n            cob_t = semanas * abre[t]                # días hábiles a cubrir en esta sucursal\n            e = max(0.0, existencias.get((t, a), 0.0))\n            obj = _redondo(vd * cob_t) if u > 0 else 0\n            cob = (e / vd) if vd > 0 else (999 if e > 0 else None)\n            filas[t] = {\"cob_t\": cob_t, \"habiles\": habiles[t], \"abre\": abre[t], \"vendido\": u, \"vendido_real\": u_real, \"esporadica\": esporadica, \"vd\": vd, \"dias_con_venta\": len(v[\"dias\"]),\n                        \"reciente\": max(0.0, v[\"u30\"]),\n                        \"existencia\": e, \"objetivo\": obj, \"cobertura\": cob,\n                        \"recibido\": rec_por.get((t, a), {}).get(\"u\", 0.0), \"traspasos\": rec_por.get((t, a), {}).get(\"n\", 0)}",
   "        i = info[a]\n        filas = {}\n        for t in tiendas:\n            v = ventas.get((t, a), {\"u\": 0.0, \"n_dias\": 0, \"u30\": 0.0})\n            u_real = max(0.0, v[\"u\"])\n            u, esporadica, atip = ajustar_venta(v, ignorar_atipicas)\n            for fch, pzs, tope, med in atip:\n                atipicas.append({\"articulo_id\": a, \"clave\": i[\"clave\"], \"articulo\": i[\"nombre\"], \"sucursal\": nom(t),\n                                 \"fecha\": fch.isoformat() if hasattr(fch, \"isoformat\") else str(fch), \"piezas\": pzs,\n                                 \"se_tomaron\": round(tope, 1),\n                                 \"motivo\": (f\"Solo vendió en {v['n_dias']} semana(s) del periodo (venta esporádica): de esa semana se tomaron {tope:,.0f} pzas.\"\n                                            if esporadica else f\"Esa semana vendió {pzs:,.0f} y en una semana normal vende {med:,.0f}: solo se tomaron {tope:,.0f}.\")})\n            vd = u / habiles[t]                     # venta por día hábil\n            cob_t = semanas * abre[t]                # días hábiles a cubrir en esta sucursal\n            e = max(0.0, existencias.get((t, a), 0.0))\n            obj = _redondo(vd * cob_t) if u > 0 else 0\n            cob = (e / vd) if vd > 0 else (999 if e > 0 else None)\n            filas[t] = {\"cob_t\": cob_t, \"habiles\": habiles[t], \"abre\": abre[t], \"vendido\": u, \"vendido_real\": u_real, \"esporadica\": esporadica, \"vd\": vd, \"dias_con_venta\": v[\"n_dias\"],\n                        \"reciente\": max(0.0, v[\"u30\"]),\n                        \"existencia\": e, \"objetivo\": obj, \"cobertura\": cob,\n                        \"recibido\": rec_por.get((t, a), {}).get(\"u\", 0.0), \"traspasos\": rec_por.get((t, a), {}).get(\"n\", 0)}"
  ]
 ],
 "backend/app.py": [
  [
   "                atipicas: bool = True, semanas: Optional[float] = None, usuario: dict = Depends(requiere_dashboard)):\n    \"\"\"Qué comprar y qué traspasar: venta diaria por sucursal (últimos `dias`), existencia de hoy y traspasos recibidos.\n    tiendas = ALMACEN_ID de las sucursales (vacío = las que vendieron); cedis = ALMACEN_ID de CEDIS (vacío = Almacén general).\"\"\"\n    return _surtido(usuario, dias, cobertura, tiendas, cedis, texto, lineas, diagnostico, atipicas, semanas)\n\n\n@app.get(\"/api/microsip/surtido/{formato}\")",
   "                atipicas: bool = True, semanas: Optional[float] = None, usuario: dict = Depends(requiere_dashboard)):\n    \"\"\"Qué comprar y qué traspasar: venta diaria por sucursal (últimos `dias`), existencia de hoy y traspasos recibidos.\n    tiendas = ALMACEN_ID de las sucursales (vacío = las que vendieron); cedis = ALMACEN_ID de CEDIS (vacío = Almacén general).\"\"\"\n    try:\n        r = _surtido(usuario, dias, cobertura, tiendas, cedis, texto, lineas, diagnostico, atipicas, semanas)\n        # La pantalla no usa el detalle por sucursal (viene en el Excel): no se manda, y se arma el JSON directo\n        # (jsonable_encoder copiaba todo el reporte y con un año de ventas tumbaba el servidor por memoria).\n        cuerpo = json.dumps({k: v for k, v in r.items() if k not in (\"detalle\", \"_proveedores\")}, default=str, ensure_ascii=False)\n        del r\n        return Response(content=cuerpo, media_type=\"application/json\")\n    finally:\n        microsip_surtido.liberar_memoria()\n\n\n@app.get(\"/api/microsip/surtido/{formato}\")"
  ],
  [
   "                        semanas: Optional[float] = None, marca: Optional[str] = None, usuario: dict = Depends(requiere_dashboard)):\n    if formato not in (\"excel\", \"pdf\", \"ordenes-pdf\", \"ordenes-excel\"):\n        raise HTTPException(status_code=404, detail=\"Formato desconocido\")\n    r = _surtido(usuario, dias, cobertura, tiendas, cedis, texto, lineas, atipicas=atipicas, semanas=semanas)\n    empresa = (db.obtener_empresa(usuario[\"empresa_id\"]) or {}).get(\"nombre\", \"\")\n    if formato.startswith(\"ordenes-\"):",
   "                        semanas: Optional[float] = None, marca: Optional[str] = None, usuario: dict = Depends(requiere_dashboard)):\n    if formato not in (\"excel\", \"pdf\", \"ordenes-pdf\", \"ordenes-excel\"):\n        raise HTTPException(status_code=404, detail=\"Formato desconocido\")\n    try:\n        return _surtido_archivo(formato, usuario, dias, cobertura, tiendas, cedis, texto, lineas, atipicas, semanas, marca)\n    finally:\n        microsip_surtido.liberar_memoria()\n\n\ndef _surtido_archivo(formato, usuario, dias, cobertura, tiendas, cedis, texto, lineas, atipicas, semanas, marca):\n    r = _surtido(usuario, dias, cobertura, tiendas, cedis, texto, lineas, atipicas=atipicas, semanas=semanas)\n    empresa = (db.obtener_empresa(usuario[\"empresa_id\"]) or {}).get(\"nombre\", \"\")\n    if formato.startswith(\"ordenes-\"):"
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
