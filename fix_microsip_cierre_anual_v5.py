# -*- coding: utf-8 -*-
"""Cierre del año v5: rankings de vendedores separados (venta total, venta de mostrador y unidades dentales), por sucursal y de toda la empresa. Requiere v4."""
import os, sys

NOMBRE = 'fix_microsip_cierre_anual_v5.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_cierre.py'

ARCHIVOS = {
 "backend/microsip_cierre.py": [
  [
   "                                  \"mostrador\": _r(x[\"canales\"].get(\"Punto de venta\", 0)),\n                                  \"facturas_remisiones\": _r(x[\"canales\"].get(\"Ventas (facturas/remisiones)\", 0))})\n        tot_suc = {k: sum(z[\"importe\"] for z in v) for k, v in por_suc.items()}\n        out[\"vendedores_por_sucursal\"] = [\n            {\"sucursal\": k, \"vendedores\": len([z for z in v if z[\"importe\"] > 0]),\n             \"top\": [{**z, \"lugar\": n, \"participacion\": round(z[\"importe\"] / tot_suc[k] * 100, 1) if tot_suc[k] else 0}\n                     for n, z in enumerate(sorted(v, key=lambda z: -z[\"importe\"])[:10], 1)]}\n            for k, v in sorted(por_suc.items(), key=lambda kv: -tot_suc[kv[0]])]\n        out[\"vendedores_top_empresa\"] = sorted([{\"vendedor\": q, \"sucursal\": s_, \"importe\": _r(x[\"importe\"]),\n                                                  \"unidades_dentales\": _r(x[\"ud\"])} for (s_, q), x in agg.items()],\n                                                key=lambda z: -z[\"importe\"])[:15]\n\n    # ---- Compras\n    c = secciones.get(\"compras\")",
   "                                  \"mostrador\": _r(x[\"canales\"].get(\"Punto de venta\", 0)),\n                                  \"facturas_remisiones\": _r(x[\"canales\"].get(\"Ventas (facturas/remisiones)\", 0))})\n        tot_suc = {k: sum(z[\"importe\"] for z in v) for k, v in por_suc.items()}\n        tot_mos = {k: sum(z[\"mostrador\"] for z in v) for k, v in por_suc.items()}\n        tot_ud = {k: sum(z[\"unidades_dentales\"] for z in v) for k, v in por_suc.items()}\n\n        def ranking(v, clave, tot):\n            filas = [z for z in v if z[clave] > 0]\n            return [{**z, \"lugar\": n, \"participacion\": round(z[clave] / tot * 100, 1) if tot else 0}\n                    for n, z in enumerate(sorted(filas, key=lambda z: (-z[clave], -z[\"importe\"]))[:10], 1)]\n        out[\"vendedores_por_sucursal\"] = [\n            {\"sucursal\": k, \"vendedores\": len([z for z in v if z[\"importe\"] > 0]),\n             \"top\": ranking(v, \"importe\", tot_suc[k]),\n             \"top_mostrador\": ranking(v, \"mostrador\", tot_mos[k]),\n             \"top_unidades\": ranking(v, \"unidades_dentales\", tot_ud[k]),\n             \"total_mostrador\": _r(tot_mos[k]), \"total_unidades\": _r(tot_ud[k])}\n            for k, v in sorted(por_suc.items(), key=lambda kv: -tot_suc[kv[0]])]\n        persona = defaultdict(lambda: {\"importe\": 0.0, \"mostrador\": 0.0, \"ud\": 0.0, \"sucursales\": defaultdict(float)})\n        for (s_, q), x in agg.items():\n            pp = persona[q]\n            pp[\"importe\"] += x[\"importe\"]; pp[\"mostrador\"] += x[\"canales\"].get(\"Punto de venta\", 0); pp[\"ud\"] += x[\"ud\"]\n            pp[\"sucursales\"][s_] += x[\"importe\"]\n        lista = [{\"vendedor\": q, \"importe\": _r(x[\"importe\"]), \"mostrador\": _r(x[\"mostrador\"]), \"unidades_dentales\": _r(x[\"ud\"]),\n                  \"sucursales\": [k for k, _ in sorted(x[\"sucursales\"].items(), key=lambda kv: -kv[1]) if _ > 0]}\n                 for q, x in persona.items()]\n        out[\"vendedores_top_empresa\"] = sorted([{\"vendedor\": q, \"sucursal\": s_, \"importe\": _r(x[\"importe\"]),\n                                                  \"unidades_dentales\": _r(x[\"ud\"])} for (s_, q), x in agg.items()],\n                                                key=lambda z: -z[\"importe\"])[:15]\n        out[\"vendedores_empresa\"] = {\n            \"por_importe\": sorted(lista, key=lambda z: -z[\"importe\"])[:15],\n            \"por_mostrador\": sorted([z for z in lista if z[\"mostrador\"] > 0], key=lambda z: -z[\"mostrador\"])[:15],\n            \"por_unidades\": sorted([z for z in lista if z[\"unidades_dentales\"] > 0],\n                                   key=lambda z: (-z[\"unidades_dentales\"], -z[\"importe\"]))[:15]}\n\n    # ---- Compras\n    c = secciones.get(\"compras\")"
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
