# -*- coding: utf-8 -*-
"""Sugerencia de compras: lo que manda CEDIS no cuenta como traspaso pedido por la sucursal."""
import os, sys

NOMBRE = 'fix_surtido_ajuste4.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_surtido.py'

ARCHIVOS = {
 "backend/microsip_surtido.py": [
  [
   "        if alm in tiendas or alm == cedis:\n            arts.add(art)\n    for t in traspasos:\n        if t[\"destino\"] in tiendas:\n            arts.add(t[\"articulo\"])\n    txt = (texto or \"\").strip().upper()\n    lineas = set(lineas or [])",
   "        if alm in tiendas or alm == cedis:\n            arts.add(art)\n    for t in traspasos:\n        if t[\"destino\"] in tiendas and not (cedis and t[\"origen\"] == cedis):\n            arts.add(t[\"articulo\"])\n    txt = (texto or \"\").strip().upper()\n    lineas = set(lineas or [])"
  ],
  [
   "    arts = {a for a in arts if incluir(a)}\n    rec_por = {}\n    for t in traspasos:\n        if t[\"articulo\"] in arts and t[\"destino\"] in tiendas:\n            x = rec_por.setdefault((t[\"destino\"], t[\"articulo\"]), {\"n\": 0, \"u\": 0.0, \"origenes\": {}, \"folios\": set()})\n            x[\"u\"] += t[\"unidades\"]",
   "    arts = {a for a in arts if incluir(a)}\n    rec_por = {}\n    for t in traspasos:\n        # Lo que manda CEDIS es el resurtido normal, no un traspaso que pidió la sucursal: no cuenta.\n        if cedis and t[\"origen\"] == cedis:\n            continue\n        if t[\"articulo\"] in arts and t[\"destino\"] in tiendas:\n            x = rec_por.setdefault((t[\"destino\"], t[\"articulo\"]), {\"n\": 0, \"u\": 0.0, \"origenes\": {}, \"folios\": set()})\n            x[\"u\"] += t[\"unidades\"]"
  ],
  [
   "            porque = (f\"vende {f['vd']:.1f} al día ({f['vendido']:,.0f} en {dias} días) y tiene {f['existencia']:,.0f}: \"\n                      f\"le alcanza {_fmt_dias(f['cobertura'])}\")\n            if f[\"traspasos\"]:\n                porque += f\"; pidió {f['traspasos']} traspaso(s) ({f['recibido']:,.0f} pzas)\"\n            for o in sorted(sobra, key=lambda x: (filas[x][\"vendido\"] > 0, filas[x][\"vd\"])):\n                if falta <= 0:\n                    break",
   "            porque = (f\"vende {f['vd']:.1f} al día ({f['vendido']:,.0f} en {dias} días) y tiene {f['existencia']:,.0f}: \"\n                      f\"le alcanza {_fmt_dias(f['cobertura'])}\")\n            if f[\"traspasos\"]:\n                porque += f\"; pidió {f['traspasos']} traspaso(s) a otras sucursales ({f['recibido']:,.0f} pzas)\"\n            for o in sorted(sobra, key=lambda x: (filas[x][\"vendido\"] > 0, filas[x][\"vd\"])):\n                if falta <= 0:\n                    break"
  ],
  [
   "            if not r:\n                continue\n            origenes = \", \".join(f\"{nom(o) if o else 'otro almacén'} {u:,.0f}\" for o, u in sorted(r[\"origenes\"].items(), key=lambda kv: -kv[1]))\n            de_sucursal = sum(u for o, u in r[\"origenes\"].items() if o and o != cedis)\n            if r[\"n\"] >= min_traspasos and f[\"vendido\"] >= 0.6 * r[\"u\"]:\n                rec = f\"Dejarle un mínimo de {max(f['objetivo'], 1)} pzas para que no tenga que pedir\"\n                if de_sucursal > 0 and e_cedis > 0:\n                    rec += f\"; se lo están pasando otras sucursales ({de_sucursal:,.0f}) y CEDIS tiene {e_cedis:,.0f}: que lo mande CEDIS\"\n                elif e_cedis <= 0:\n                    rec += \"; CEDIS no tiene: incluirlo en la compra\"",
   "            if not r:\n                continue\n            origenes = \", \".join(f\"{nom(o) if o else 'otro almacén'} {u:,.0f}\" for o, u in sorted(r[\"origenes\"].items(), key=lambda kv: -kv[1]))\n            de_sucursal = r[\"u\"]\n            if r[\"n\"] >= min_traspasos and f[\"vendido\"] >= 0.6 * r[\"u\"]:\n                rec = f\"Dejarle un mínimo de {max(f['objetivo'], 1)} pzas para que no tenga que pedir\"\n                if e_cedis > 0:\n                    rec += f\"; se lo están pasando otras sucursales ({de_sucursal:,.0f}) y CEDIS tiene {e_cedis:,.0f}: que lo mande CEDIS\"\n                elif e_cedis <= 0:\n                    rec += \"; CEDIS no tiene: incluirlo en la compra\""
  ],
  [
   "     [(\"Artículo\", \"articulo\", 0.22), (\"Clave\", \"clave\", 0.08), (\"Venta al día (todas)\", \"vd_red\", 0.075), (\"Hay en total\", \"existencia_red\", 0.07),\n      (\"Para sucursales\", \"para_sucursales\", 0.08), (\"Para CEDIS\", \"para_cedis\", 0.07), (\"Comprar\", \"comprar\", 0.075), (\"Por qué\", \"motivo\", 0.33)]),\n    (\"traspaso_frecuente\", \"4. Piden traspaso seguido y sí lo venden\",\n     \"Conviene dejarles un mínimo fijo para que no tengan que pedir, y que lo mande CEDIS en vez de otra sucursal.\",\n     [(\"Sucursal\", \"sucursal\", 0.09), (\"Artículo\", \"articulo\", 0.25), (\"Traspasos\", \"traspasos\", 0.06), (\"Recibió\", \"recibido\", 0.06),\n      (\"Vendió\", \"vendido\", 0.06), (\"Tiene\", \"existencia\", 0.05), (\"De dónde vino\", \"de_donde\", 0.13), (\"Recomendación\", \"recomendacion\", 0.30)]),\n    (\"traspaso_no_vende\", \"5. Piden traspaso pero NO lo venden\",\n     \"Les llega mercancía por traspaso y casi no la venden: no mandarles más y mover lo que tienen a donde sí se vende.\",\n     [(\"Sucursal\", \"sucursal\", 0.09), (\"Artículo\", \"articulo\", 0.25), (\"Traspasos\", \"traspasos\", 0.06), (\"Recibió\", \"recibido\", 0.06),\n      (\"Vendió\", \"vendido\", 0.06), (\"Tiene\", \"existencia\", 0.05), (\"De dónde vino\", \"de_donde\", 0.13), (\"Recomendación\", \"recomendacion\", 0.30)]),\n    (\"parado\", \"6. Mercancía parada (no se vende en ninguna sucursal)\",",
   "     [(\"Artículo\", \"articulo\", 0.22), (\"Clave\", \"clave\", 0.08), (\"Venta al día (todas)\", \"vd_red\", 0.075), (\"Hay en total\", \"existencia_red\", 0.07),\n      (\"Para sucursales\", \"para_sucursales\", 0.08), (\"Para CEDIS\", \"para_cedis\", 0.07), (\"Comprar\", \"comprar\", 0.075), (\"Por qué\", \"motivo\", 0.33)]),\n    (\"traspaso_frecuente\", \"4. Piden traspaso seguido y sí lo venden\",\n     \"Traspasos entre sucursales (lo que manda CEDIS no cuenta). Conviene dejarles un mínimo fijo y que lo mande CEDIS en vez de otra sucursal.\",\n     [(\"Sucursal\", \"sucursal\", 0.09), (\"Artículo\", \"articulo\", 0.25), (\"Traspasos\", \"traspasos\", 0.06), (\"Recibió\", \"recibido\", 0.06),\n      (\"Vendió\", \"vendido\", 0.06), (\"Tiene\", \"existencia\", 0.05), (\"De dónde vino\", \"de_donde\", 0.13), (\"Recomendación\", \"recomendacion\", 0.30)]),\n    (\"traspaso_no_vende\", \"5. Piden traspaso pero NO lo venden\",\n     \"Les llega mercancía por traspaso de otras sucursales (lo que manda CEDIS no cuenta) y casi no la venden: no pedir más y mover lo que tienen a donde sí se vende.\",\n     [(\"Sucursal\", \"sucursal\", 0.09), (\"Artículo\", \"articulo\", 0.25), (\"Traspasos\", \"traspasos\", 0.06), (\"Recibió\", \"recibido\", 0.06),\n      (\"Vendió\", \"vendido\", 0.06), (\"Tiene\", \"existencia\", 0.05), (\"De dónde vino\", \"de_donde\", 0.13), (\"Recomendación\", \"recomendacion\", 0.30)]),\n    (\"parado\", \"6. Mercancía parada (no se vende en ninguna sucursal)\","
  ]
 ],
 "frontend/index.html": [
  [
   "  ['entre_sucursales', '🔁 Pasar entre sucursales', 'La sucursal que no lo vende (o le sobra mucho) se lo pasa a la que sí lo vende y le falta.'],\n  ['de_cedis', '🏭 Que mande CEDIS', 'Le falta a la sucursal, ninguna otra tiene de sobra y CEDIS sí tiene.'],\n  ['comprar', '🛒 Comprar', 'Ni CEDIS ni otra sucursal lo pueden cubrir (más lo que CEDIS necesita para surtir a todas).'],\n  ['traspaso_frecuente', '🔄 Piden traspaso y sí venden', 'Dejarles un mínimo fijo y que lo mande CEDIS, no otra sucursal.'],\n  ['traspaso_no_vende', '⚠️ Piden traspaso y NO venden', 'No mandarles más y mover lo que tienen a donde sí se vende.'],\n  ['parado', '💤 Parado', 'Tiene existencia y no se vendió en ninguna sucursal en el periodo: no comprar.'],\n];\nasync function abrirSurtido() {",
   "  ['entre_sucursales', '🔁 Pasar entre sucursales', 'La sucursal que no lo vende (o le sobra mucho) se lo pasa a la que sí lo vende y le falta.'],\n  ['de_cedis', '🏭 Que mande CEDIS', 'Le falta a la sucursal, ninguna otra tiene de sobra y CEDIS sí tiene.'],\n  ['comprar', '🛒 Comprar', 'Ni CEDIS ni otra sucursal lo pueden cubrir (más lo que CEDIS necesita para surtir a todas).'],\n  ['traspaso_frecuente', '🔄 Piden traspaso y sí venden', 'Traspasos entre sucursales (lo que manda CEDIS no cuenta). Dejarles un mínimo fijo y que lo mande CEDIS.'],\n  ['traspaso_no_vende', '⚠️ Piden traspaso y NO venden', 'Traspasos de otras sucursales (lo que manda CEDIS no cuenta). No pedir más y mover lo que tienen a donde sí se vende.'],\n  ['parado', '💤 Parado', 'Tiene existencia y no se vendió en ninguna sucursal en el periodo: no comprar.'],\n];\nasync function abrirSurtido() {"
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
