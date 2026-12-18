# -*- coding: utf-8 -*-
"""Cierre del año v4: top 10 de vendedores por sucursal (sin anticipos ni venta a Peymar). Requiere v3."""
import os, sys

NOMBRE = 'fix_microsip_cierre_anual_v4.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_cierre.py'

ARCHIVOS = {
 "backend/microsip_cierre.py": [
  [
   "    return info\n\n\n# ------------------------------------------------------------------------------------------------ compras / OC\ndef _compras(cur, desde, hasta, diag):\n    cols = _cols(cur, \"DOCTOS_CM\")",
   "    return info\n\n\ndef _vendedores(cur, desde, hasta, diag):\n    \"\"\"[(canal, sucursal_id, quien, importe, documentos, unidades_dentales)] sin ANTICIPO ni clientes del grupo.\n    Quién = VENDEDOR_ID del documento; si el documento no tiene vendedor, el usuario que lo capturó.\"\"\"\n    try:\n        grupo = set(_clientes_grupo(cur))\n    except Exception:\n        grupo = set()\n    cur.execute(\"SELECT ARTICULO_ID FROM ARTICULOS WHERE UPPER(NOMBRE) STARTING WITH 'ANTICIPO'\")\n    anticipo = {r[0] for r in cur.fetchall()}\n    out = []\n    usados = {}\n    for canal, doc, det, tipos, signo_d in ((\"Punto de venta\", \"DOCTOS_PV\", \"DOCTOS_PV_DET\", \"('V', 'D')\", True),\n                                          (\"Ventas (facturas/remisiones)\", \"DOCTOS_VE\", \"DOCTOS_VE_DET\", \"('F', 'R')\", False)):\n        cols = _cols(cur, doc)\n        if not cols:\n            continue\n        idc = \"DOCTO_PV_ID\" if doc == \"DOCTOS_PV\" else \"DOCTO_VE_ID\"\n        c_suc = \"p.SUCURSAL_ID\" if \"SUCURSAL_ID\" in cols else \"NULL\"\n        c_ven = \"p.VENDEDOR_ID\" if \"VENDEDOR_ID\" in cols else \"NULL\"\n        c_usr = \"p.USUARIO_CREADOR\" if \"USUARIO_CREADOR\" in cols else \"NULL\"\n        usados[canal] = [c for c, ok in ((\"VENDEDOR_ID\", \"VENDEDOR_ID\" in cols), (\"USUARIO_CREADOR\", \"USUARIO_CREADOR\" in cols)) if ok]\n        cancel = \" AND p.FECHA_HORA_CANCELACION IS NULL\" if \"FECHA_HORA_CANCELACION\" in cols else \"\"\n        if \"ESTATUS\" in cols:\n            cancel += \" AND COALESCE(p.ESTATUS, '') <> 'C'\"\n        excluir = \"\"\n        if doc == \"DOCTOS_VE\" and _cols(cur, \"DOCTOS_VE_LIGAS\") >= {\"DOCTO_VE_FTE_ID\", \"DOCTO_VE_DEST_ID\"}:\n            excluir = (\" AND NOT (p.TIPO_DOCTO = 'F' AND EXISTS (SELECT 1 FROM DOCTOS_VE_LIGAS l JOIN DOCTOS_VE r\"\n                       \" ON r.DOCTO_VE_ID = l.DOCTO_VE_FTE_ID WHERE l.DOCTO_VE_DEST_ID = p.DOCTO_VE_ID AND r.TIPO_DOCTO = 'R'))\")\n        imp = \"d.PRECIO_TOTAL_NETO\" if \"PRECIO_TOTAL_NETO\" in _cols(cur, det) else \"0\"\n        s_imp = f\"CASE WHEN p.TIPO_DOCTO = 'D' THEN -ABS({imp}) ELSE {imp} END\" if signo_d else imp\n        s_u = \"CASE WHEN p.TIPO_DOCTO = 'D' THEN -ABS(d.UNIDADES) ELSE d.UNIDADES END\" if signo_d else \"d.UNIDADES\"\n        filtro = \"\"\n        if grupo:\n            filtro += f\" AND COALESCE(p.CLIENTE_ID, 0) NOT IN ({','.join(str(int(x)) for x in grupo)})\"\n        if anticipo:\n            filtro += f\" AND d.ARTICULO_ID NOT IN ({','.join(str(int(x)) for x in anticipo)})\"\n        cur.execute(f\"\"\"SELECT {c_suc}, {c_ven}, {c_usr},\n                               CAST(SUM({s_imp}) AS DOUBLE PRECISION), COUNT(DISTINCT p.{idc}),\n                               SUM(CASE WHEN UPPER(a.NOMBRE) STARTING WITH 'UNIDAD DENTAL' THEN {s_u} ELSE 0 END)\n                        FROM {doc} p JOIN {det} d ON d.{idc} = p.{idc} JOIN ARTICULOS a ON a.ARTICULO_ID = d.ARTICULO_ID\n                        WHERE p.TIPO_DOCTO IN {tipos} AND p.FECHA >= ? AND p.FECHA < ?{cancel}{excluir}{filtro}\n                        GROUP BY 1, 2, 3\"\"\", (desde, hasta))\n        for suc, ven, usr, i, n, ud in cur.fetchall():\n            out.append((canal, suc, ven, _t(usr) or \"\", float(i or 0), int(n or 0), float(ud or 0)))\n    diag[\"vendedores_campos\"] = usados\n    return out\n\n\n# ------------------------------------------------------------------------------------------------ compras / OC\ndef _compras(cur, desde, hasta, diag):\n    cols = _cols(cur, \"DOCTOS_CM\")"
  ],
  [
   "        seccion(\"oc\", _ordenes_compra, cur, desde, hasta, hoy, diag)\n        seccion(\"pedidos\", _pedidos, cur, desde, hasta)\n        seccion(\"traspasos\", _traspasos, cur, desde, hasta)\n        ids_art = set()\n        if secciones[\"ventas\"]:\n            ids_art = {f[2] for f in secciones[\"ventas\"][0] if f[2]} | {f[2] for f in secciones[\"ventas\"][5] if f[2]}",
   "        seccion(\"oc\", _ordenes_compra, cur, desde, hasta, hoy, diag)\n        seccion(\"pedidos\", _pedidos, cur, desde, hasta)\n        seccion(\"traspasos\", _traspasos, cur, desde, hasta)\n        seccion(\"vendedores\", _vendedores, cur, desde, hasta, diag)\n        ids_art = set()\n        if secciones[\"ventas\"]:\n            ids_art = {f[2] for f in secciones[\"ventas\"][0] if f[2]} | {f[2] for f in secciones[\"ventas\"][5] if f[2]}"
  ],
  [
   "                                  \"participacion\": round(i / total_i * 100, 1) if total_i else 0}\n                                 for k, (i, u, n) in g.items()], key=lambda z: -z[\"importe\"])[:30]\n        out[\"por_linea\"], out[\"por_proveedor\"], out[\"por_marca\"] = agg[\"linea\"], agg[\"proveedor\"], agg[\"marca\"]\n\n    # ---- Compras\n    c = secciones.get(\"compras\")",
   "                                  \"participacion\": round(i / total_i * 100, 1) if total_i else 0}\n                                 for k, (i, u, n) in g.items()], key=lambda z: -z[\"importe\"])[:30]\n        out[\"por_linea\"], out[\"por_proveedor\"], out[\"por_marca\"] = agg[\"linea\"], agg[\"proveedor\"], agg[\"marca\"]\n\n    # ---- Vendedores: top 10 por sucursal (importe sin IVA, sin anticipos ni venta a Peymar)\n    vd = secciones.get(\"vendedores\")\n    if vd:\n        agg = defaultdict(lambda: {\"importe\": 0.0, \"docs\": 0, \"ud\": 0.0, \"canales\": defaultdict(float)})\n        for canal, suc, ven, usr, i, n, ud in vd:\n            quien = _t(vendedores.get(ven)) if ven else \"\"\n            quien = quien or (f\"{usr} (usuario)\" if usr else \"Sin vendedor\")\n            x = agg[(nsuc(suc), quien)]\n            x[\"importe\"] += i; x[\"docs\"] += n; x[\"ud\"] += ud; x[\"canales\"][canal] += i\n        por_suc = defaultdict(list)\n        for (sucn, quien), x in agg.items():\n            por_suc[sucn].append({\"vendedor\": quien, \"importe\": _r(x[\"importe\"]), \"documentos\": x[\"docs\"],\n                                  \"unidades_dentales\": _r(x[\"ud\"]),\n                                  \"ticket_promedio\": _r(x[\"importe\"] / x[\"docs\"]) if x[\"docs\"] else None,\n                                  \"mostrador\": _r(x[\"canales\"].get(\"Punto de venta\", 0)),\n                                  \"facturas_remisiones\": _r(x[\"canales\"].get(\"Ventas (facturas/remisiones)\", 0))})\n        tot_suc = {k: sum(z[\"importe\"] for z in v) for k, v in por_suc.items()}\n        out[\"vendedores_por_sucursal\"] = [\n            {\"sucursal\": k, \"vendedores\": len([z for z in v if z[\"importe\"] > 0]),\n             \"top\": [{**z, \"lugar\": n, \"participacion\": round(z[\"importe\"] / tot_suc[k] * 100, 1) if tot_suc[k] else 0}\n                     for n, z in enumerate(sorted(v, key=lambda z: -z[\"importe\"])[:10], 1)]}\n            for k, v in sorted(por_suc.items(), key=lambda kv: -tot_suc[kv[0]])]\n        out[\"vendedores_top_empresa\"] = sorted([{\"vendedor\": q, \"sucursal\": s_, \"importe\": _r(x[\"importe\"]),\n                                                  \"unidades_dentales\": _r(x[\"ud\"])} for (s_, q), x in agg.items()],\n                                                key=lambda z: -z[\"importe\"])[:15]\n\n    # ---- Compras\n    c = secciones.get(\"compras\")"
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
