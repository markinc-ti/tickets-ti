# -*- coding: utf-8 -*-
"""Sugerencia de compras: los productos lentos (1-2 piezas de vez en cuando) se siguen surtiendo; solo se recorta la venta grande de una sola vez."""
import os, sys

NOMBRE = 'fix_surtido_atipicas2.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_surtido.py'

ARCHIVOS = {
 "backend/microsip_surtido.py": [
  [
   "    return f\"{d:.0f} días\" if d >= 1 else \"menos de 1 día\"\n\n\nMIN_DIAS_VENTA = 3      # con menos días con venta en el periodo es venta esporádica: no se surte por ella\nFACTOR_ATIPICO = 3      # un día que vende más de 3 veces lo normal (mediana) se recorta a ese tope\n\n\ndef ajustar_venta(v, ignorar_atipicas=True):\n    \"\"\"Venta del periodo sin las ventas atípicas.\n    - Esporádica: vendió en menos de MIN_DIAS_VENTA días distintos (ej. una sola venta grande en un depósito):\n      no cuenta para la venta diaria (no se le surte ni se compra por ella).\n    - Día atípico: un día que vendió mucho más que su día normal se recorta al tope max(3×mediana, mediana+3).\n    Regresa (unidades_ajustadas, esporadica, atipicos=[(fecha, piezas_del_dia, tope, mediana)]).\"\"\"\n    if not v:",
   "    return f\"{d:.0f} días\" if d >= 1 else \"menos de 1 día\"\n\n\nMIN_DIAS_VENTA = 3      # con menos días con venta en el periodo es venta esporádica\nTOPE_ESPORADICA = 2     # en venta esporádica cada día cuenta como máximo 2 piezas (venta normal de mostrador)\nFACTOR_ATIPICO = 3      # un día que vende más de 3 veces lo normal (mediana) se recorta a ese tope\n\n\ndef ajustar_venta(v, ignorar_atipicas=True):\n    \"\"\"Venta del periodo sin las ventas atípicas.\n    - Esporádica: vendió en menos de MIN_DIAS_VENTA días distintos. Cada uno de esos días cuenta como máximo\n      TOPE_ESPORADICA piezas: un producto lento (1 o 2 piezas de vez en cuando) se sigue surtiendo, pero una sola\n      venta grande (ej. 2,500 motores en un depósito) no hace que se compre de más.\n    - Día atípico: un día que vendió mucho más que su día normal se recorta al tope max(3×mediana, mediana+3).\n    Regresa (unidades_ajustadas, esporadica, atipicos=[(fecha, piezas_del_dia, tope, mediana)]).\"\"\"\n    if not v:"
  ],
  [
   "        return total, False, []\n    dias_pos = sorted(u for u in v.get(\"por_dia\", {}).values() if u > 0)\n    if len(dias_pos) < MIN_DIAS_VENTA:\n        return 0.0, True, [(f, u, 0, 0) for f, u in sorted(v.get(\"por_dia\", {}).items()) if u > 0]\n    n = len(dias_pos)\n    mediana = dias_pos[n // 2] if n % 2 else (dias_pos[n // 2 - 1] + dias_pos[n // 2]) / 2\n    tope = max(FACTOR_ATIPICO * mediana, mediana + 3)",
   "        return total, False, []\n    dias_pos = sorted(u for u in v.get(\"por_dia\", {}).values() if u > 0)\n    if len(dias_pos) < MIN_DIAS_VENTA:\n        recortes = [(f, u, TOPE_ESPORADICA, 0) for f, u in sorted(v.get(\"por_dia\", {}).items()) if u > TOPE_ESPORADICA]\n        ajustado = sum(min(u, TOPE_ESPORADICA) for u in dias_pos)\n        return ajustado, bool(recortes), recortes\n    n = len(dias_pos)\n    mediana = dias_pos[n // 2] if n % 2 else (dias_pos[n // 2 - 1] + dias_pos[n // 2]) / 2\n    tope = max(FACTOR_ATIPICO * mediana, mediana + 3)"
  ],
  [
   "            for fch, pzs, tope, med in atip:\n                atipicas.append({\"articulo_id\": a, \"clave\": i[\"clave\"], \"articulo\": i[\"nombre\"], \"sucursal\": nom(t),\n                                 \"fecha\": fch.isoformat() if hasattr(fch, \"isoformat\") else str(fch), \"piezas\": pzs,\n                                 \"se_tomaron\": 0 if esporadica else round(tope, 1),\n                                 \"motivo\": (f\"Solo vendió en {len(v['dias'])} día(s) de {dias}: venta esporádica, no se surte por ella.\"\n                                            if esporadica else f\"Ese día vendió {pzs:,.0f} y en un día normal vende {med:,.0f}: solo se tomaron {tope:,.0f}.\")})\n            vd = u / dias\n            e = max(0.0, existencias.get((t, a), 0.0))",
   "            for fch, pzs, tope, med in atip:\n                atipicas.append({\"articulo_id\": a, \"clave\": i[\"clave\"], \"articulo\": i[\"nombre\"], \"sucursal\": nom(t),\n                                 \"fecha\": fch.isoformat() if hasattr(fch, \"isoformat\") else str(fch), \"piezas\": pzs,\n                                 \"se_tomaron\": round(tope, 1),\n                                 \"motivo\": (f\"Solo vendió en {len(v['dias'])} día(s) de {dias} (venta esporádica): se tomaron {tope:,.0f} pzas de ese día.\"\n                                            if esporadica else f\"Ese día vendió {pzs:,.0f} y en un día normal vende {med:,.0f}: solo se tomaron {tope:,.0f}.\")})\n            vd = u / dias\n            e = max(0.0, existencias.get((t, a), 0.0))"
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
