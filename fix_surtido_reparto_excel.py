# -*- coding: utf-8 -*-
"""Sugerencia de compras: Excel breve de reparto (cuanto hay en CEDIS, cuanto va a cada sucursal y cuanto se queda)."""
import os, sys

NOMBRE = 'fix_surtido_reparto_excel.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_surtido.py'

ARCHIVOS = {
 "backend/microsip_surtido.py": [
  [
   "    except Exception:\n        pass\n    out = BytesIO(); wb.save(out)\n    return out.getvalue()\n",
   "    except Exception:\n        pass\n    out = BytesIO(); wb.save(out)\n    return out.getvalue()\n\n\n# ---------------------------------------------------------------------------------------------\n# Reparto: cómo se reparte lo que hay (Excel corto)\n# ---------------------------------------------------------------------------------------------\ndef _corto(nombre):\n    n = re.sub(r\"^\\s*ALMAC[EÉ]N\\s+\", \"\", nombre or \"\", flags=re.I).strip()\n    return n or (nombre or \"\")\n\n\ndef reparto_excel(r, empresa_nombre=\"\"):\n    \"\"\"Breve y fácil: por artículo, cuánto hay en CEDIS, cuánto se manda a cada sucursal y cuánto se queda.\n    Ej.: hay 500 guantes en CEDIS → 13 Sur 100, Dentigo 150, 33 Pte 200, se quedan 50.\n    Hojas: 'Reparto de CEDIS' (una fila por artículo), 'Entre sucursales' y 'Por sucursal' (lista para surtir).\"\"\"\n    from io import BytesIO\n    from openpyxl import Workbook\n    from openpyxl.cell import WriteOnlyCell\n    from openpyxl.styles import Alignment, Font, PatternFill\n    from openpyxl.utils import get_column_letter as L\n    wb = Workbook(write_only=True)\n    A = \"Arial\"\n    ROJO = PatternFill(\"solid\", fgColor=\"D8192F\"); VERDE = PatternFill(\"solid\", fgColor=\"E2EFDA\"); GRIS = PatternFill(\"solid\", fgColor=\"F2F2F2\")\n    F_T = Font(name=A, size=13, bold=True); F_S = Font(name=A, size=9, color=\"595959\"); F_C = Font(name=A, bold=True, color=\"FFFFFF\")\n    F_N = Font(name=A, size=10); F_B = Font(name=A, size=10, bold=True)\n    AC = Alignment(horizontal=\"center\", vertical=\"center\", wrap_text=True)\n    ENT = '#,##0;-#,##0;\"\"'\n\n    def c(ws, v, f=F_N, fill=None, al=None, fmt=None):\n        x = WriteOnlyCell(ws, value=v)\n        x.font = f\n        if fill is not None:\n            x.fill = fill\n        if al is not None:\n            x.alignment = al\n        if fmt:\n            x.number_format = fmt\n        return x\n\n    cedis_nom = \"CEDIS\"\n    sub = f\"{empresa_nombre} · {_encabezado(r)}\" if empresa_nombre else _encabezado(r)\n\n    # --- Hoja 1: Reparto de CEDIS\n    arts = {}\n    for x in r.get(\"de_cedis\") or []:\n        a = arts.setdefault(x[\"articulo_id\"], {\"articulo\": x[\"articulo\"], \"clave\": x[\"clave\"], \"cedis\": x.get(\"cedis_tiene\") or 0, \"dest\": {}})\n        a[\"dest\"][_corto(x[\"destino\"])] = a[\"dest\"].get(_corto(x[\"destino\"]), 0) + x[\"cantidad\"]\n    orden = [_corto(t[\"nombre\"]) for t in r.get(\"tiendas\") or []]\n    sucs = [s for s in orden if any(s in a[\"dest\"] for a in arts.values())]\n    sucs += sorted({s for a in arts.values() for s in a[\"dest\"]} - set(sucs))\n    n = len(sucs)\n    ws = wb.create_sheet(\"Reparto de CEDIS\")\n    for i, w in enumerate([46, 16, 12] + [12] * n + [12, 13], 1):\n        ws.column_dimensions[L(i)].width = w\n    ws.freeze_panes = \"D5\"\n    ws.auto_filter.ref = f\"A4:{L(5 + n)}{4 + max(len(arts), 1)}\"\n    ws.append([c(ws, f\"Reparto de lo que hay en {cedis_nom}\", F_T)])\n    ws.append([c(ws, sub, F_S)])\n    ws.append([c(ws, f\"Cuánto hay en {cedis_nom}, cuánto se manda a cada sucursal y cuánto se queda. Según la venta de cada sucursal; \"\n                     f\"{cedis_nom} se guarda lo que necesita para su propia venta.\", F_S)])\n    ws.append([c(ws, h, F_C, ROJO, AC) for h in [\"Artículo\", \"Clave\", f\"Hay en {cedis_nom}\"] + [f\"→ {s}\" for s in sucs] + [\"Total a mandar\", f\"Se queda en {cedis_nom}\"]])\n    fila = 5\n    ct, cq = L(4 + n), L(5 + n)\n    for a in sorted(arts.values(), key=lambda a: a[\"articulo\"]):\n        ws.append([c(ws, a[\"articulo\"]), c(ws, a[\"clave\"]), c(ws, a[\"cedis\"], F_B, fmt=ENT)]\n                  + [c(ws, a[\"dest\"].get(s) or None, fmt=ENT) for s in sucs]\n                  + [c(ws, f\"=SUM(D{fila}:{L(3 + n)}{fila})\" if n else 0, F_B, fill=GRIS, fmt=ENT),\n                     c(ws, f\"=C{fila}-{ct}{fila}\", F_B, fill=VERDE, fmt=ENT)])\n        fila += 1\n    if arts:\n        ws.append([c(ws, \"TOTAL\", F_B), c(ws, \"\"), c(ws, f\"=SUM(C5:C{fila - 1})\", F_B, fmt=ENT)]\n                  + [c(ws, f\"=SUM({L(4 + k)}5:{L(4 + k)}{fila - 1})\", F_B, fmt=ENT) for k in range(n)]\n                  + [c(ws, f\"=SUM({ct}5:{ct}{fila - 1})\", F_B, fill=GRIS, fmt=ENT), c(ws, f\"=SUM({cq}5:{cq}{fila - 1})\", F_B, fill=VERDE, fmt=ENT)])\n    else:\n        ws.append([c(ws, f\"{cedis_nom} no tiene que mandar nada con estos filtros.\")])\n\n    # --- Hoja 2: Entre sucursales\n    ent = sorted(r.get(\"entre_sucursales\") or [], key=lambda x: (x[\"articulo\"], x[\"origen\"]))\n    ws = wb.create_sheet(\"Entre sucursales\")\n    for i, w in enumerate([46, 16, 18, 18, 10], 1):\n        ws.column_dimensions[L(i)].width = w\n    ws.freeze_panes = \"A5\"\n    ws.auto_filter.ref = f\"A4:E{4 + max(len(ent), 1)}\"\n    ws.append([c(ws, \"Lo que se pasan las sucursales entre ellas\", F_T)])\n    ws.append([c(ws, sub, F_S)])\n    ws.append([c(ws, \"La que no lo vende (o le sobra mucho) se lo pasa a la que sí lo vende y le falta.\", F_S)])\n    ws.append([c(ws, h, F_C, ROJO, AC) for h in (\"Artículo\", \"Clave\", \"De\", \"A\", \"Cantidad\")])\n    for x in ent:\n        ws.append([c(ws, x[\"articulo\"]), c(ws, x[\"clave\"]), c(ws, _corto(x[\"origen\"])), c(ws, _corto(x[\"destino\"]), F_B), c(ws, x[\"cantidad\"], F_B, fmt=ENT)])\n    if not ent:\n        ws.append([c(ws, \"No hay traspasos entre sucursales con estos filtros.\")])\n\n    # --- Hoja 3: Por sucursal (lo que va a recibir cada una, para surtir)\n    lst = [(_corto(x[\"destino\"]), x[\"articulo\"], x[\"clave\"], x[\"cantidad\"], cedis_nom) for x in r.get(\"de_cedis\") or []]\n    lst += [(_corto(x[\"destino\"]), x[\"articulo\"], x[\"clave\"], x[\"cantidad\"], _corto(x[\"origen\"])) for x in ent]\n    lst.sort(key=lambda t: (orden.index(t[0]) if t[0] in orden else 99, t[0], t[1]))\n    ws = wb.create_sheet(\"Por sucursal\")\n    for i, w in enumerate([18, 46, 16, 10, 18], 1):\n        ws.column_dimensions[L(i)].width = w\n    ws.freeze_panes = \"A5\"\n    ws.auto_filter.ref = f\"A4:E{4 + max(len(lst), 1)}\"\n    ws.append([c(ws, \"Lo que recibe cada sucursal\", F_T)])\n    ws.append([c(ws, sub, F_S)])\n    ws.append([c(ws, \"Filtra por sucursal para tener su lista: qué le llega, cuánto y de dónde.\", F_S)])\n    ws.append([c(ws, h, F_C, ROJO, AC) for h in (\"Sucursal\", \"Artículo\", \"Clave\", \"Cantidad\", \"Viene de\")])\n    for s, art, cl, q, de in lst:\n        ws.append([c(ws, s, F_B), c(ws, art), c(ws, cl), c(ws, q, F_B, fmt=ENT), c(ws, de)])\n    if not lst:\n        ws.append([c(ws, \"No hay nada que repartir con estos filtros.\")])\n    try:\n        from openpyxl.workbook.properties import CalcProperties\n        wb.calculation = CalcProperties(fullCalcOnLoad=True)\n    except Exception:\n        pass\n    out = BytesIO(); wb.save(out)\n    return out.getvalue()\n"
  ]
 ],
 "backend/app.py": [
  [
   "def api_surtido_archivo(formato: str, dias: int = 365, cobertura: Optional[int] = None, tiendas: Optional[str] = None,\n                        cedis: Optional[str] = None, texto: Optional[str] = None, lineas: Optional[str] = None, atipicas: bool = True,\n                        semanas: Optional[float] = None, marca: Optional[str] = None, usuario: dict = Depends(requiere_surtido)):\n    if formato not in (\"excel\", \"pdf\", \"ordenes-pdf\", \"ordenes-excel\"):\n        raise HTTPException(status_code=404, detail=\"Formato desconocido\")\n    try:\n        return _surtido_archivo(formato, usuario, dias, cobertura, tiendas, cedis, texto, lineas, atipicas, semanas, marca)",
   "def api_surtido_archivo(formato: str, dias: int = 365, cobertura: Optional[int] = None, tiendas: Optional[str] = None,\n                        cedis: Optional[str] = None, texto: Optional[str] = None, lineas: Optional[str] = None, atipicas: bool = True,\n                        semanas: Optional[float] = None, marca: Optional[str] = None, usuario: dict = Depends(requiere_surtido)):\n    if formato not in (\"excel\", \"pdf\", \"ordenes-pdf\", \"ordenes-excel\", \"reparto-excel\"):\n        raise HTTPException(status_code=404, detail=\"Formato desconocido\")\n    try:\n        return _surtido_archivo(formato, usuario, dias, cobertura, tiendas, cedis, texto, lineas, atipicas, semanas, marca)"
  ],
  [
   "        return Response(content=microsip_surtido.ordenes_excel(r, empresa, marca),\n                        media_type=\"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\",\n                        headers={\"Content-Disposition\": f'attachment; filename=\"ordenes_compra_{sufijo}.xlsx\"'})\n    if formato == \"excel\":\n        return Response(content=microsip_surtido.excel(r, empresa),\n                        media_type=\"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\",",
   "        return Response(content=microsip_surtido.ordenes_excel(r, empresa, marca),\n                        media_type=\"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\",\n                        headers={\"Content-Disposition\": f'attachment; filename=\"ordenes_compra_{sufijo}.xlsx\"'})\n    if formato == \"reparto-excel\":\n        return Response(content=microsip_surtido.reparto_excel(r, empresa),\n                        media_type=\"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\",\n                        headers={\"Content-Disposition\": 'attachment; filename=\"reparto_cedis_sucursales.xlsx\"'})\n    if formato == \"excel\":\n        return Response(content=microsip_surtido.excel(r, empresa),\n                        media_type=\"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\","
  ]
 ],
 "frontend/index.html": [
  [
   "      <button class=\"primary\" onclick=\"conBloqueoDeBoton(this, consultarSurtido)\">🔎 Consultar</button>\n      <button class=\"secondary\" onclick=\"descargarSurtido('excel', this)\">⬇️ Excel</button>\n      <button class=\"secondary\" onclick=\"descargarSurtido('pdf', this)\">⬇️ PDF</button>\n    </div>\n    <div style=\"margin-top:8px; font-size:12px;\"><b>Sucursales:</b> <span id=\"sur_tiendas\" style=\"color:var(--muted);\">cargando almacenes de Microsip…</span></div>\n    <div id=\"sur_cuerpo\" style=\"margin-top:14px;\"></div>`;",
   "      <button class=\"primary\" onclick=\"conBloqueoDeBoton(this, consultarSurtido)\">🔎 Consultar</button>\n      <button class=\"secondary\" onclick=\"descargarSurtido('excel', this)\">⬇️ Excel</button>\n      <button class=\"secondary\" onclick=\"descargarSurtido('pdf', this)\">⬇️ PDF</button>\n      <button class=\"secondary\" onclick=\"descargarSurtido('reparto-excel', this)\" title=\"Breve: cuánto hay en CEDIS, cuánto va a cada sucursal y cuánto se queda\">⬇️ Reparto (Excel)</button>\n    </div>\n    <div style=\"margin-top:8px; font-size:12px;\"><b>Sucursales:</b> <span id=\"sur_tiendas\" style=\"color:var(--muted);\">cargando almacenes de Microsip…</span></div>\n    <div id=\"sur_cuerpo\" style=\"margin-top:14px;\"></div>`;"
  ],
  [
   "      const url = URL.createObjectURL(await r.blob());\n      const a = document.createElement('a');\n      const ext = formato.endsWith('excel') ? 'xlsx' : 'pdf';\n      const nom = formato.startsWith('ordenes') ? `ordenes_compra_${(marca || 'por_marca').replace(/[^A-Za-z0-9]+/g, '_')}` : 'sugerencia_compras_traspasos';\n      a.href = url; a.download = `${nom}.${ext}`;\n      document.body.appendChild(a); a.click(); a.remove();\n      setTimeout(() => URL.revokeObjectURL(url), 5000);",
   "      const url = URL.createObjectURL(await r.blob());\n      const a = document.createElement('a');\n      const ext = formato.endsWith('excel') ? 'xlsx' : 'pdf';\n      const nom = formato.startsWith('ordenes') ? `ordenes_compra_${(marca || 'por_marca').replace(/[^A-Za-z0-9]+/g, '_')}` : formato === 'reparto-excel' ? 'reparto_cedis_sucursales' : 'sugerencia_compras_traspasos';\n      a.href = url; a.download = `${nom}.${ext}`;\n      document.body.appendChild(a); a.click(); a.remove();\n      setTimeout(() => URL.revokeObjectURL(url), 5000);"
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
