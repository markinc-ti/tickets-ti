# -*- coding: utf-8 -*-
"""Sugerencia de compras: la semana atípica es la que vende más de 4 veces lo normal y al menos 10 piezas más."""
import os, sys

NOMBRE = 'fix_surtido_atipicas_semana.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_surtido.py'

ARCHIVOS = {
 "backend/microsip_surtido.py": [
  [
   "\nMIN_DIAS_VENTA = 3      # con menos de 3 SEMANAS con venta en el periodo es venta esporádica\nTOPE_ESPORADICA = 2     # en venta esporádica cada semana cuenta como máximo 2 piezas (venta normal de mostrador)\nFACTOR_ATIPICO = 3      # una semana que vende más de 3 veces lo normal (mediana) se recorta a ese tope\n\n\ndef ajustar_venta(v, ignorar_atipicas=True):\n    \"\"\"Venta del periodo sin las ventas atípicas.\n    - Esporádica: vendió en menos de MIN_DIAS_VENTA días distintos. Cada uno de esos días cuenta como máximo\n      TOPE_ESPORADICA piezas: un producto lento (1 o 2 piezas de vez en cuando) se sigue surtiendo, pero una sola\n      venta grande (ej. 2,500 motores en un depósito) no hace que se compre de más.\n    - Día atípico: un día que vendió mucho más que su día normal se recorta al tope max(3×mediana, mediana+3).\n    Regresa (unidades_ajustadas, esporadica, atipicos=[(fecha, piezas_del_dia, tope, mediana)]).\"\"\"\n    if not v:\n        return 0.0, False, []",
   "\nMIN_DIAS_VENTA = 3      # con menos de 3 SEMANAS con venta en el periodo es venta esporádica\nTOPE_ESPORADICA = 2     # en venta esporádica cada semana cuenta como máximo 2 piezas (venta normal de mostrador)\nFACTOR_ATIPICO = 4      # una semana que vende más de 4 veces lo normal (mediana) y al menos 10 piezas más se recorta\nMARGEN_ATIPICO = 10     # (con 3x/+3 se recortaban 11 mil semanas normales de productos que venden 1-3 por semana)\n\n\ndef ajustar_venta(v, ignorar_atipicas=True):\n    \"\"\"Venta del periodo sin las ventas atípicas.\n    - Esporádica: vendió en menos de MIN_DIAS_VENTA días distintos. Cada uno de esos días cuenta como máximo\n      TOPE_ESPORADICA piezas: un producto lento (1 o 2 piezas de vez en cuando) se sigue surtiendo, pero una sola\n      venta grande (ej. 2,500 motores en un depósito) no hace que se compre de más.\n    - Semana atípica: la que vendió mucho más que su semana normal se recorta al tope max(4×mediana, mediana+10).\n    Regresa (unidades_ajustadas, esporadica, atipicos=[(fecha, piezas_del_dia, tope, mediana)]).\"\"\"\n    if not v:\n        return 0.0, False, []"
  ],
  [
   "        return ajustado, bool(recortes), recortes\n    n = len(dias_pos)\n    mediana = dias_pos[n // 2] if n % 2 else (dias_pos[n // 2 - 1] + dias_pos[n // 2]) / 2\n    tope = max(FACTOR_ATIPICO * mediana, mediana + 3)\n    ajustado, atipicos = 0.0, []\n    for f, u in sorted(v.get(\"por_dia\", {}).items()):\n        if u > tope:",
   "        return ajustado, bool(recortes), recortes\n    n = len(dias_pos)\n    mediana = dias_pos[n // 2] if n % 2 else (dias_pos[n // 2 - 1] + dias_pos[n // 2]) / 2\n    tope = max(FACTOR_ATIPICO * mediana, mediana + MARGEN_ATIPICO)\n    ajustado, atipicos = 0.0, []\n    for f, u in sorted(v.get(\"por_dia\", {}).items()):\n        if u > tope:"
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
