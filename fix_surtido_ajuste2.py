# -*- coding: utf-8 -*-
"""Sugerencia de compras: los tickets que vienen de una orden de mostrador sí cuentan como venta."""
import os, sys

NOMBRE = 'fix_surtido_ajuste2.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_surtido.py'

ARCHIVOS = {
 "backend/microsip_surtido.py": [
  [
   "# ---------------------------------------------------------------------------------------------\n# Lectura\n# ---------------------------------------------------------------------------------------------\n# Tipos de documento de Punto de venta que son venta real (los demás: cotizaciones, órdenes, etc.)\nTIPOS_PV_VENTA = (\"V\", \"F\")\n\n",
   "# ---------------------------------------------------------------------------------------------\n# Lectura\n# ---------------------------------------------------------------------------------------------\n# Tipos de documento de Punto de venta que son venta real. Visto en la base real (nov 2026): \"O\" = orden del mostrador\n# que se convierte en ticket \"V\" (liga O->V); \"T\" = pendiente que pasa a \"O\"; las facturas \"F\" salen de tickets (V->F)\n# y no traen almacén. Por eso solo cuentan V (y F que no venga de un ticket); D resta.\nTIPOS_PV_VENTA = (\"V\", \"F\")\n\n"
  ],
  [
   "        # del ticket; solo cuentan las facturas que no salen de un ticket.\n        excluir = \"\"\n        if _cols(cur, \"DOCTOS_PV_LIGAS\") >= {\"DOCTO_PV_FTE_ID\", \"DOCTO_PV_DEST_ID\"}:\n            excluir = \" AND NOT EXISTS (SELECT 1 FROM DOCTOS_PV_LIGAS l WHERE l.DOCTO_PV_DEST_ID = p.DOCTO_PV_ID)\"\n            diag[\"pv_ligas\"] = True\n        tipos = \",\".join(f\"'{x}'\" for x in TIPOS_PV_VENTA + (\"D\",))\n        cur.execute(f\"\"\"SELECT p.ALMACEN_ID, d.ARTICULO_ID, p.FECHA, p.TIPO_DOCTO, SUM(d.UNIDADES)",
   "        # del ticket; solo cuentan las facturas que no salen de un ticket.\n        excluir = \"\"\n        if _cols(cur, \"DOCTOS_PV_LIGAS\") >= {\"DOCTO_PV_FTE_ID\", \"DOCTO_PV_DEST_ID\"}:\n            # Solo la FACTURA que viene de tickets se descarta (los tickets V también son destino de una liga:\n            # vienen de la orden \"O\" del mostrador, y esos sí son la venta).\n            excluir = \" AND NOT (p.TIPO_DOCTO = 'F' AND EXISTS (SELECT 1 FROM DOCTOS_PV_LIGAS l WHERE l.DOCTO_PV_DEST_ID = p.DOCTO_PV_ID))\"\n            diag[\"pv_ligas\"] = True\n        tipos = \",\".join(f\"'{x}'\" for x in TIPOS_PV_VENTA + (\"D\",))\n        cur.execute(f\"\"\"SELECT p.ALMACEN_ID, d.ARTICULO_ID, p.FECHA, p.TIPO_DOCTO, SUM(d.UNIDADES)"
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
