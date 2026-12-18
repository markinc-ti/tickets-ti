# -*- coding: utf-8 -*-
"""Cierre del año v6: la venta capturada por el usuario SHOPIFY sale como su propia sucursal. Requiere v5."""
import os, sys

NOMBRE = 'fix_microsip_cierre_anual_v6.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_cierre.py'

ARCHIVOS = {
 "backend/microsip_cierre.py": [
  [
   "  - Venta del módulo de Ventas: DOCTOS_VE tipo F/R; no se cuenta la factura que viene de una remisión. Sin cancelados.\n  - Importe: PRECIO_TOTAL_NETO del renglón (sin IVA). El artículo ANTICIPO no es venta (es un cobro adelantado que\n    luego se vuelve a vender con el producto): se quita de las ventas y se reporta aparte, igual que en el Dashboard.\n  - Sucursal: DOCTOS_xx.SUCURSAL_ID (catálogo SUCURSALES).\n  - Ventas a clientes del grupo (nombre con PEYMAR): producto de importación que se da al costo. Se quitan de las\n    ventas y se reportan aparte en \"ventas_grupo\".\n  - Compras: DOCTOS_CM 'R' y 'C' (sin la C que viene de una R), devolución 'D' resta.",
   "  - Venta del módulo de Ventas: DOCTOS_VE tipo F/R; no se cuenta la factura que viene de una remisión. Sin cancelados.\n  - Importe: PRECIO_TOTAL_NETO del renglón (sin IVA). El artículo ANTICIPO no es venta (es un cobro adelantado que\n    luego se vuelve a vender con el producto): se quita de las ventas y se reporta aparte, igual que en el Dashboard.\n  - Sucursal: DOCTOS_xx.SUCURSAL_ID (catálogo SUCURSALES). Lo que capturó el usuario SHOPIFY (tienda en línea) cuenta\n    como la sucursal \"SHOPIFY\", aunque el documento esté en otra sucursal.\n  - Ventas a clientes del grupo (nombre con PEYMAR): producto de importación que se da al costo. Se quitan de las\n    ventas y se reportan aparte en \"ventas_grupo\".\n  - Compras: DOCTOS_CM 'R' y 'C' (sin la C que viene de una R), devolución 'D' resta."
  ],
  [
   "import microsip\n\nALMACEN_TRANSITO_ID = 645\nMESES = [\"Ene\", \"Feb\", \"Mar\", \"Abr\", \"May\", \"Jun\", \"Jul\", \"Ago\", \"Sep\", \"Oct\", \"Nov\", \"Dic\"]\n\n",
   "import microsip\n\nALMACEN_TRANSITO_ID = 645\nSHOPIFY_ID = -1     # la venta capturada por el usuario SHOPIFY se reporta como su propia sucursal\n\n\ndef _con_shopify(expr, cols):\n    \"\"\"Sucursal del documento, salvo que lo haya capturado el usuario SHOPIFY (tienda en línea).\"\"\"\n    if \"USUARIO_CREADOR\" not in cols or expr == \"NULL\":\n        return expr\n    return f\"CASE WHEN COALESCE(p.USUARIO_CREADOR, '') CONTAINING 'SHOPIFY' THEN {SHOPIFY_ID} ELSE {expr} END\"\nMESES = [\"Ene\", \"Feb\", \"Mar\", \"Abr\", \"May\", \"Jun\", \"Jul\", \"Ago\", \"Sep\", \"Oct\", \"Nov\", \"Dic\"]\n\n"
  ],
  [
   "    cancelados = defaultdict(int)\n    cols_pv = _cols(cur, \"DOCTOS_PV\")\n    if cols_pv:\n        c_suc = \"p.SUCURSAL_ID\" if \"SUCURSAL_ID\" in cols_pv else \"p.ALMACEN_ID\"\n        cancel = \" AND p.FECHA_HORA_CANCELACION IS NULL\" if \"FECHA_HORA_CANCELACION\" in cols_pv else \"\"\n        if \"ESTATUS\" in cols_pv:\n            cancel += \" AND COALESCE(p.ESTATUS, '') <> 'C'\"",
   "    cancelados = defaultdict(int)\n    cols_pv = _cols(cur, \"DOCTOS_PV\")\n    if cols_pv:\n        c_suc = _con_shopify(\"p.SUCURSAL_ID\" if \"SUCURSAL_ID\" in cols_pv else \"p.ALMACEN_ID\", cols_pv)\n        cancel = \" AND p.FECHA_HORA_CANCELACION IS NULL\" if \"FECHA_HORA_CANCELACION\" in cols_pv else \"\"\n        if \"ESTATUS\" in cols_pv:\n            cancel += \" AND COALESCE(p.ESTATUS, '') <> 'C'\""
  ],
  [
   "                cancelados[s] += int(n or 0)\n    cols_ve = _cols(cur, \"DOCTOS_VE\")\n    if cols_ve:\n        c_suc = \"p.SUCURSAL_ID\" if \"SUCURSAL_ID\" in cols_ve else (\"p.ALMACEN_ID\" if \"ALMACEN_ID\" in cols_ve else \"NULL\")\n        cancel = \" AND p.FECHA_HORA_CANCELACION IS NULL\" if \"FECHA_HORA_CANCELACION\" in cols_ve else \"\"\n        cancel += \" AND COALESCE(p.ESTATUS, '') <> 'C'\"\n        excluir = \"\"",
   "                cancelados[s] += int(n or 0)\n    cols_ve = _cols(cur, \"DOCTOS_VE\")\n    if cols_ve:\n        c_suc = _con_shopify(\"p.SUCURSAL_ID\" if \"SUCURSAL_ID\" in cols_ve else (\"p.ALMACEN_ID\" if \"ALMACEN_ID\" in cols_ve else \"NULL\"), cols_ve)\n        cancel = \" AND p.FECHA_HORA_CANCELACION IS NULL\" if \"FECHA_HORA_CANCELACION\" in cols_ve else \"\"\n        cancel += \" AND COALESCE(p.ESTATUS, '') <> 'C'\"\n        excluir = \"\""
  ],
  [
   "        if not cols:\n            continue\n        idc = \"DOCTO_PV_ID\" if doc == \"DOCTOS_PV\" else \"DOCTO_VE_ID\"\n        c_suc = \"p.SUCURSAL_ID\" if \"SUCURSAL_ID\" in cols else \"NULL\"\n        c_ven = \"p.VENDEDOR_ID\" if \"VENDEDOR_ID\" in cols else \"NULL\"\n        c_usr = \"p.USUARIO_CREADOR\" if \"USUARIO_CREADOR\" in cols else \"NULL\"\n        usados[canal] = [c for c, ok in ((\"VENDEDOR_ID\", \"VENDEDOR_ID\" in cols), (\"USUARIO_CREADOR\", \"USUARIO_CREADOR\" in cols)) if ok]",
   "        if not cols:\n            continue\n        idc = \"DOCTO_PV_ID\" if doc == \"DOCTOS_PV\" else \"DOCTO_VE_ID\"\n        c_suc = _con_shopify(\"p.SUCURSAL_ID\" if \"SUCURSAL_ID\" in cols else \"NULL\", cols)\n        c_ven = \"p.VENDEDOR_ID\" if \"VENDEDOR_ID\" in cols else \"NULL\"\n        c_usr = \"p.USUARIO_CREADOR\" if \"USUARIO_CREADOR\" in cols else \"NULL\"\n        usados[canal] = [c for c, ok in ((\"VENDEDOR_ID\", \"VENDEDOR_ID\" in cols), (\"USUARIO_CREADOR\", \"USUARIO_CREADOR\" in cols)) if ok]"
  ],
  [
   "# ------------------------------------------------------------------------------------------------ pedidos\ndef _pedidos(cur, desde, hasta):\n    cols = _cols(cur, \"DOCTOS_VE\")\n    c_suc = \"p.SUCURSAL_ID\" if \"SUCURSAL_ID\" in cols else \"NULL\"\n    c_usr = \"p.USUARIO_CREADOR\" if \"USUARIO_CREADOR\" in cols else \"NULL\"\n    c_ven = \"p.VENDEDOR_ID\" if \"VENDEDOR_ID\" in cols else \"NULL\"\n    c_imp = \"p.IMPORTE_NETO\" if \"IMPORTE_NETO\" in cols else \"0\"",
   "# ------------------------------------------------------------------------------------------------ pedidos\ndef _pedidos(cur, desde, hasta):\n    cols = _cols(cur, \"DOCTOS_VE\")\n    c_suc = _con_shopify(\"p.SUCURSAL_ID\" if \"SUCURSAL_ID\" in cols else \"NULL\", cols)\n    c_usr = \"p.USUARIO_CREADOR\" if \"USUARIO_CREADOR\" in cols else \"NULL\"\n    c_ven = \"p.VENDEDOR_ID\" if \"VENDEDOR_ID\" in cols else \"NULL\"\n    c_imp = \"p.IMPORTE_NETO\" if \"IMPORTE_NETO\" in cols else \"0\""
  ],
  [
   "    try:\n        cur = con.cursor()\n        sucursales = _catalogo(cur, \"SUCURSALES\", \"SUCURSAL_ID\")\n        almacenes = {k: nombre_almacen(v) for k, v in _catalogo(cur, \"ALMACENES\", \"ALMACEN_ID\").items()}\n        proveedores = _catalogo(cur, \"PROVEEDORES\", \"PROVEEDOR_ID\")\n        vendedores = _catalogo(cur, \"VENDEDORES\", \"VENDEDOR_ID\")",
   "    try:\n        cur = con.cursor()\n        sucursales = _catalogo(cur, \"SUCURSALES\", \"SUCURSAL_ID\")\n        sucursales[SHOPIFY_ID] = \"SHOPIFY\"\n        almacenes = {k: nombre_almacen(v) for k, v in _catalogo(cur, \"ALMACENES\", \"ALMACEN_ID\").items()}\n        proveedores = _catalogo(cur, \"PROVEEDORES\", \"PROVEEDOR_ID\")\n        vendedores = _catalogo(cur, \"VENDEDORES\", \"VENDEDOR_ID\")"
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
