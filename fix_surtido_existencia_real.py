# -*- coding: utf-8 -*-
"""Sugerencia de compras: la existencia se toma de SALDOS_IN (la real de Microsip) en lugar de CAPAS_COSTOS, que no cuadra."""
import os, sys

NOMBRE = 'fix_surtido_existencia_real.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_surtido.py'

ARCHIVOS = {
 "backend/microsip_surtido.py": [
  [
   "    return date(a, m, min(f.day, monthrange(a, m)[1]))\n\n\ndef _existencias(cur):\n    cur.execute(\"\"\"SELECT ALMACEN_ID, ARTICULO_ID, SUM(EXISTENCIA) FROM CAPAS_COSTOS\n                   WHERE CAPA_AGOTADA = 'N' GROUP BY ALMACEN_ID, ARTICULO_ID\"\"\")\n    return {(a, b): float(e or 0) for a, b, e in cur.fetchall()}",
   "    return date(a, m, min(f.day, monthrange(a, m)[1]))\n\n\ndef _existencias(cur, diag=None):\n    \"\"\"Existencia real por almacén = entradas - salidas de SALDOS_IN (lo mismo que muestra Microsip).\n    No se usa CAPAS_COSTOS: en la base real (30 nov 2026) las capas no cuadran (ej. CARTUCHO DE TURBOCAINA:\n    capas dicen 13 SUR 0 y CEDIS 1,850 con valor negativo; SALDOS_IN dice 13 SUR 32 y CEDIS 0), porque los costos\n    no se han recalculado. Una existencia negativa (se vendió sin tener) cuenta como 0.\"\"\"\n    try:\n        cur.execute(\"\"\"SELECT ALMACEN_ID, ARTICULO_ID, SUM(ENTRADAS_UNIDADES - SALIDAS_UNIDADES) FROM SALDOS_IN\n                       GROUP BY ALMACEN_ID, ARTICULO_ID\"\"\")\n        out = {(a, b): max(0.0, float(e or 0)) for a, b, e in cur.fetchall() if e and float(e) > 0}\n        if diag is not None:\n            diag[\"existencias\"] = \"SALDOS_IN\"\n        return out\n    except Exception as e:\n        if diag is not None:\n            diag[\"existencias\"] = f\"CAPAS_COSTOS (SALDOS_IN falló: {str(e)[-120:]})\"\n    cur.execute(\"\"\"SELECT ALMACEN_ID, ARTICULO_ID, SUM(EXISTENCIA) FROM CAPAS_COSTOS\n                   WHERE CAPA_AGOTADA = 'N' GROUP BY ALMACEN_ID, ARTICULO_ID\"\"\")\n    return {(a, b): float(e or 0) for a, b, e in cur.fetchall()}"
  ],
  [
   "        cur.execute(\"SELECT ALMACEN_ID, NOMBRE FROM ALMACENES\")\n        crudos = {i: (_t(n) or \"\") for i, n in cur.fetchall()}\n        ventas, abiertos_sets = _ventas(cur, desde, hasta, hasta - timedelta(days=29), diag, diagnostico)\n        existencias = _existencias(cur)\n        traspasos = _traspasos(cur, desde, hasta, diag)\n        lotes = _lotes_caducidad(cur, diag)\n        ids = {a for (_, a) in ventas} | {t[\"articulo\"] for t in traspasos} | {a for (_, a) in existencias}",
   "        cur.execute(\"SELECT ALMACEN_ID, NOMBRE FROM ALMACENES\")\n        crudos = {i: (_t(n) or \"\") for i, n in cur.fetchall()}\n        ventas, abiertos_sets = _ventas(cur, desde, hasta, hasta - timedelta(days=29), diag, diagnostico)\n        existencias = _existencias(cur, diag)\n        traspasos = _traspasos(cur, desde, hasta, diag)\n        lotes = _lotes_caducidad(cur, diag)\n        ids = {a for (_, a) in ventas} | {t[\"articulo\"] for t in traspasos} | {a for (_, a) in existencias}"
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
