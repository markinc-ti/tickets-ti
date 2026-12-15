# -*- coding: utf-8 -*-
"""Sugerencia de compras: lo que no se vende solo se pasa a otra sucursal si ahí sí se vende; si no, a CEDIS."""
import os, sys

NOMBRE = 'fix_surtido_ajuste3.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_surtido.py'

ARCHIVOS = {
 "backend/microsip_surtido.py": [
  [
   "                                   \"recomendacion\": rec + \".\"})\n            elif r[\"u\"] >= 2 and f[\"vendido\"] < 0.3 * r[\"u\"]:\n                mejor = max((x for x in filas if x != t), key=lambda x: filas[x][\"vd\"], default=None)\n                destino_reg = (f\"pasar lo que tiene a {nom(mejor)} (vende {filas[mejor]['vd']:.1f} al día)\"\n                               if mejor and filas[mejor][\"vd\"] > 0 else \"regresarlo a CEDIS\")\n                no_vende.append({\"articulo_id\": a, \"clave\": i[\"clave\"], \"articulo\": i[\"nombre\"], \"sucursal\": nom(t), \"traspasos\": r[\"n\"],\n                                 \"recibido\": r[\"u\"], \"vendido\": f[\"vendido\"], \"existencia\": f[\"existencia\"], \"de_donde\": origenes,\n                                 \"recomendacion\": f\"No mandarle más. Le llegaron {r['u']:,.0f} en {r['n']} traspaso(s) y vendió {f['vendido']:,.0f}\"",
   "                                   \"recomendacion\": rec + \".\"})\n            elif r[\"u\"] >= 2 and f[\"vendido\"] < 0.3 * r[\"u\"]:\n                mejor = max((x for x in filas if x != t), key=lambda x: filas[x][\"vd\"], default=None)\n                # Solo se sugiere pasarlo a otra sucursal si ahí de verdad se vende (al menos 5 en la cobertura).\n                destino_reg = (f\"pasar lo que tiene a {nom(mejor)} (vende {filas[mejor]['vd']:.1f} al día)\"\n                               if mejor and filas[mejor][\"vd\"] * cobertura >= 5 else \"regresarlo a CEDIS\")\n                no_vende.append({\"articulo_id\": a, \"clave\": i[\"clave\"], \"articulo\": i[\"nombre\"], \"sucursal\": nom(t), \"traspasos\": r[\"n\"],\n                                 \"recibido\": r[\"u\"], \"vendido\": f[\"vendido\"], \"existencia\": f[\"existencia\"], \"de_donde\": origenes,\n                                 \"recomendacion\": f\"No mandarle más. Le llegaron {r['u']:,.0f} en {r['n']} traspaso(s) y vendió {f['vendido']:,.0f}\""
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
