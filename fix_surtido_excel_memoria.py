# -*- coding: utf-8 -*-
"""Sugerencia de compras: el Excel ya no tumba el servidor (se escribe fila por fila, usa ~20 MB en vez de ~270 MB)."""
import os, sys

NOMBRE = 'fix_surtido_excel_memoria.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_surtido.py'

ARCHIVOS = {
 "backend/microsip_surtido.py": [
  [
   "\n\ndef excel(r, empresa_nombre=\"\"):\n    from io import BytesIO\n    from openpyxl import Workbook\n    from openpyxl.styles import Alignment, Font, PatternFill\n    wb = Workbook()\n    wb.remove(wb.active)\n    cab = PatternFill(\"solid\", fgColor=\"D8192F\")\n    A = \"Arial\"\n    for clave, titulo, explica, cols in SECCIONES:\n        ws = wb.create_sheet(titulo.split(\". \", 1)[-1][:31])\n        ws[\"A1\"] = titulo; ws[\"A1\"].font = Font(name=A, size=13, bold=True)\n        ws[\"A2\"] = f\"{empresa_nombre} · {_encabezado(r)}\"; ws[\"A2\"].font = Font(name=A, size=9, color=\"595959\")\n        ws[\"A3\"] = explica; ws[\"A3\"].font = Font(name=A, size=9, italic=True)\n        for i, (c, k, ancho) in enumerate(cols, 1):\n            x = ws.cell(row=5, column=i, value=c)\n            x.font = Font(name=A, bold=True, color=\"FFFFFF\"); x.fill = cab; x.alignment = Alignment(horizontal=\"center\", wrap_text=True)\n            ws.column_dimensions[x.column_letter].width = max(9, int(ancho * 170))\n        for j, f in enumerate(r.get(clave) or [], 6):\n            for i, (_, k, _) in enumerate(cols, 1):\n                v = _porque(f) if k == \"_porque\" else f.get(k)\n                if isinstance(v, float):\n                    v = round(v, 2)\n                x = ws.cell(row=j, column=i, value=v)\n                x.font = Font(name=A, size=9)\n                x.alignment = Alignment(wrap_text=True, vertical=\"top\")\n        ws.freeze_panes = \"A6\"\n    # Detalle por artículo y sucursal\n    ws = wb.create_sheet(\"Detalle por sucursal\")\n    ws[\"A1\"] = \"Detalle por artículo y sucursal\"; ws[\"A1\"].font = Font(name=A, size=13, bold=True)\n    ws[\"A2\"] = _encabezado(r); ws[\"A2\"].font = Font(name=A, size=9, color=\"595959\")\n    hdr = [\"Artículo\", \"Clave\", \"Sucursal\", \"Vendió (sin atípicas)\", \"Venta por día hábil\", \"Semanas con venta\", \"Últimos 30 días\", \"Existencia\",\n           \"Le alcanza (días hábiles)\",\n           \"Objetivo\", \"Traspasos recibidos\", \"Pzas recibidas\", \"CEDIS tiene\", \"Vendió (todo)\"]\n    for i, c in enumerate(hdr, 1):\n        x = ws.cell(row=4, column=i, value=c); x.font = Font(name=A, bold=True, color=\"FFFFFF\"); x.fill = cab\n        x.alignment = Alignment(horizontal=\"center\", wrap_text=True)\n        ws.column_dimensions[x.column_letter].width = 40 if i == 1 else 13\n    fila = 5\n    for d in r.get(\"detalle\") or []:\n        for suc, f in d[\"sucursales\"].items():\n            vals = [d[\"articulo\"], d[\"clave\"], suc, f[\"vendido\"], round(f[\"vd\"], 2), f[\"dias_con_venta\"], f[\"reciente\"], f[\"existencia\"],\n                    (None if f[\"cobertura\"] is None else round(min(f[\"cobertura\"], 999), 1)), f[\"objetivo\"], f[\"traspasos\"], f[\"recibido\"], d[\"cedis\"],\n                    f.get(\"vendido_real\")]\n            for i, v in enumerate(vals, 1):\n                ws.cell(row=fila, column=i, value=v).font = Font(name=A, size=9)\n            fila += 1\n    ws.freeze_panes = \"A5\"\n    ws.auto_filter.ref = f\"A4:N{max(fila - 1, 4)}\"\n    out = BytesIO(); wb.save(out)\n    return out.getvalue()\n",
   "\n\ndef excel(r, empresa_nombre=\"\"):\n    \"\"\"Excel en modo 'write_only' (se escribe fila por fila): con un año de ventas el modo normal llegaba a ~270 MB de RAM\n    y tumbaba el servidor; así usa una fracción y es más rápido.\"\"\"\n    from io import BytesIO\n    from openpyxl import Workbook\n    from openpyxl.cell import WriteOnlyCell\n    from openpyxl.styles import Alignment, Font, PatternFill\n    from openpyxl.utils import get_column_letter\n    wb = Workbook(write_only=True)\n    A = \"Arial\"\n    cab = PatternFill(\"solid\", fgColor=\"D8192F\")\n    F_TIT = Font(name=A, size=13, bold=True); F_SUB = Font(name=A, size=9, color=\"595959\"); F_EXP = Font(name=A, size=9, italic=True)\n    F_CAB = Font(name=A, bold=True, color=\"FFFFFF\"); F_N = Font(name=A, size=9)\n    AL_CAB = Alignment(horizontal=\"center\", wrap_text=True); AL_N = Alignment(wrap_text=True, vertical=\"top\")\n\n    def celda(ws, v, font, fill=None, al=None):\n        c = WriteOnlyCell(ws, value=v)\n        c.font = font\n        if fill is not None:\n            c.fill = fill\n        if al is not None:\n            c.alignment = al\n        return c\n\n    for clave, titulo, explica, cols in SECCIONES:\n        ws = wb.create_sheet(titulo.split(\". \", 1)[-1][:31])\n        for i, (_, _, ancho) in enumerate(cols, 1):\n            ws.column_dimensions[get_column_letter(i)].width = max(9, int(ancho * 170))\n        ws.freeze_panes = \"A6\"\n        ws.append([celda(ws, titulo, F_TIT)])\n        ws.append([celda(ws, f\"{empresa_nombre} · {_encabezado(r)}\", F_SUB)])\n        ws.append([celda(ws, explica, F_EXP)])\n        ws.append([])\n        ws.append([celda(ws, c, F_CAB, cab, AL_CAB) for c, _, _ in cols])\n        for f in r.get(clave) or []:\n            fila = []\n            for _, k, _ in cols:\n                v = _porque(f) if k == \"_porque\" else f.get(k)\n                if isinstance(v, float):\n                    v = round(v, 2)\n                fila.append(celda(ws, v, F_N, al=AL_N))\n            ws.append(fila)\n    # Detalle por artículo y sucursal\n    ws = wb.create_sheet(\"Detalle por sucursal\")\n    hdr = [\"Artículo\", \"Clave\", \"Sucursal\", \"Vendió (sin atípicas)\", \"Venta por día hábil\", \"Semanas con venta\", \"Últimos 30 días\", \"Existencia\",\n           \"Le alcanza (días hábiles)\",\n           \"Objetivo\", \"Traspasos recibidos\", \"Pzas recibidas\", \"CEDIS tiene\", \"Vendió (todo)\"]\n    for i in range(1, len(hdr) + 1):\n        ws.column_dimensions[get_column_letter(i)].width = 40 if i == 1 else 13\n    ws.freeze_panes = \"A5\"\n    n = sum(len(d[\"sucursales\"]) for d in r.get(\"detalle\") or [])\n    ws.auto_filter.ref = f\"A4:N{max(4 + n, 4)}\"\n    ws.append([celda(ws, \"Detalle por artículo y sucursal\", F_TIT)])\n    ws.append([celda(ws, _encabezado(r), F_SUB)])\n    ws.append([])\n    ws.append([celda(ws, c, F_CAB, cab, AL_CAB) for c in hdr])\n    for d in r.get(\"detalle\") or []:\n        for suc, f in d[\"sucursales\"].items():\n            ws.append([d[\"articulo\"], d[\"clave\"], suc, f[\"vendido\"], round(f[\"vd\"], 2), f[\"dias_con_venta\"], f[\"reciente\"], f[\"existencia\"],\n                       (None if f[\"cobertura\"] is None else round(min(f[\"cobertura\"], 999), 1)), f[\"objetivo\"], f[\"traspasos\"], f[\"recibido\"],\n                       d[\"cedis\"], f.get(\"vendido_real\")])\n    out = BytesIO(); wb.save(out)\n    return out.getvalue()\n"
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
