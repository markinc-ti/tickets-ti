# -*- coding: utf-8 -*-
"""RH Efectivo y ahorro: boton Ver ejemplo (lista y comprobantes con empleados inventados, no guarda nada)."""
import os, sys

NOMBRE = 'fix_rh_efectivo_ejemplo'
CARPETA = 'tickets-ti'
MARCA = 'backend/app.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "\n@app.get(\"/api/rh/efectivo/pdf\")\ndef api_rh_efectivo_pdf(inicio: Optional[str] = None, tipo: str = \"lista\", numero: Optional[str] = None,\n                        usuario: dict = Depends(requiere_datos_empleado_rh)):\n    \"\"\"tipo=lista: la lista de la quincena para RH. tipo=comprobantes: un comprobante por empleado (o solo `numero`).\"\"\"\n    import efectivo_pdf\n    eid = _rh_efectivo(usuario)\n    ms, _ = _empleados_ms_seguro(eid)\n    datos = efectivo_rh.filas_quincena(eid, inicio, ms)\n    if numero:",
   "\n@app.get(\"/api/rh/efectivo/pdf\")\ndef api_rh_efectivo_pdf(inicio: Optional[str] = None, tipo: str = \"lista\", numero: Optional[str] = None,\n                        ejemplo: bool = False, usuario: dict = Depends(requiere_datos_empleado_rh)):\n    \"\"\"tipo=lista: la lista de la quincena para RH. tipo=comprobantes: un comprobante por empleado (o solo `numero`).\n    ejemplo=true: los mismos formatos con 4 empleados inventados, para practicar (no lee ni guarda nada).\"\"\"\n    import efectivo_pdf\n    eid = _rh_efectivo(usuario)\n    if ejemplo:\n        ini, fin = efectivo_rh.quincena_de(inicio)\n        def fila(num, nom, pue, ef, ah, ab, nota=None, rest=None):\n            return {\"numero\": num, \"nombre\": nom, \"puesto\": pue, \"efectivo\": ef, \"ahorro\": ah, \"abono\": ab, \"neto\": round(ef - ah - ab, 2),\n                    \"nota\": nota, \"prestamo_restante\": rest, \"prestamo_id\": 1 if ab else None}\n        filas = [fila(\"901\", \"EMPLEADO DE PRUEBA UNO\", \"VENTAS MOSTRADOR\", 2000, 300, 0),\n                 fila(\"902\", \"EMPLEADO DE PRUEBA DOS\", \"ALMACENISTA\", 1500, 200, 250, None, 750),\n                 fila(\"903\", \"EMPLEADO DE PRUEBA TRES\", \"CHOFER A\", 1800, 0, 0, \"2 faltas: se ajustó el efectivo\"),\n                 fila(\"904\", \"EMPLEADO DE PRUEBA CUATRO\", \"AUXILIAR ADMINISTRATIVO\", 1200, 100, 400, None, 0)]\n        datos = {\"quincena\": {\"inicio\": ini.isoformat(), \"fin\": fin.isoformat(), \"cerrada\": False}, \"filas\": filas,\n                 \"totales\": {k: round(sum(f[k] for f in filas), 2) for k in (\"efectivo\", \"ahorro\", \"abono\", \"neto\")}}\n        empresa = ((db.obtener_empresa(eid) or {}).get(\"nombre\", \"\") + \" (EJEMPLO)\").strip()\n        logo = os.path.join(os.path.dirname(os.path.abspath(__file__)), \"assets\", \"logo_mark_inc.png\")\n        pdf = efectivo_pdf.comprobantes(datos, empresa, logo) if tipo == \"comprobantes\" else efectivo_pdf.lista(datos, empresa, logo)\n        return Response(content=pdf, media_type=\"application/pdf\",\n                        headers={\"Content-Disposition\": f'inline; filename=\"EJEMPLO_efectivo_{tipo}.pdf\"'})\n    ms, _ = _empleados_ms_seguro(eid)\n    datos = efectivo_rh.filas_quincena(eid, inicio, ms)\n    if numero:"
  ]
 ],
 "frontend/index.html": [
  [
   "      <button class=\"secondary\" onclick=\"descargarEfectivoPdf('lista', null, this)\">🖨️ Lista PDF</button>\n      <button class=\"secondary\" onclick=\"descargarEfectivoPdf('comprobantes', null, this)\">🧾 Comprobantes</button>\n      <button class=\"secondary\" onclick=\"descargarEfectivoExcel()\">📥 Excel</button>\n      ${cerrada ? `<button class=\"secondary\" onclick=\"reabrirQuincenaEfectivo()\">Reabrir</button>`\n                : `<button class=\"primary\" onclick=\"cerrarQuincenaEfectivo()\">✔ Cerrar quincena (ya se pagó)</button>`}\n    </div>",
   "      <button class=\"secondary\" onclick=\"descargarEfectivoPdf('lista', null, this)\">🖨️ Lista PDF</button>\n      <button class=\"secondary\" onclick=\"descargarEfectivoPdf('comprobantes', null, this)\">🧾 Comprobantes</button>\n      <button class=\"secondary\" onclick=\"descargarEfectivoExcel()\">📥 Excel</button>\n      <button class=\"secondary\" title=\"Los mismos formatos con 4 empleados inventados, para practicar (no guarda nada)\" onclick=\"verEjemploEfectivo(this)\">🧪 Ver ejemplo</button>\n      ${cerrada ? `<button class=\"secondary\" onclick=\"reabrirQuincenaEfectivo()\">Reabrir</button>`\n                : `<button class=\"primary\" onclick=\"cerrarQuincenaEfectivo()\">✔ Cerrar quincena (ya se pagó)</button>`}\n    </div>"
  ],
  [
   "function descargarEfectivoPdf(tipo, numero, btn) {\n  const q = EFE.datos ? EFE.datos.quincena.inicio : EFE.inicio;\n  return descargarReciboNomina(`/api/rh/efectivo/pdf?inicio=${q}&tipo=${tipo}${numero ? '&numero=' + encodeURIComponent(numero) : ''}`, 'pdf', btn);\n}\n\nfunction descargarEfectivoExcel() {",
   "function descargarEfectivoPdf(tipo, numero, btn) {\n  const q = EFE.datos ? EFE.datos.quincena.inicio : EFE.inicio;\n  return descargarReciboNomina(`/api/rh/efectivo/pdf?inicio=${q}&tipo=${tipo}${numero ? '&numero=' + encodeURIComponent(numero) : ''}`, 'pdf', btn);\n}\n\nasync function verEjemploEfectivo(btn) {\n  const q = EFE.datos ? EFE.datos.quincena.inicio : EFE.inicio;\n  await descargarReciboNomina(`/api/rh/efectivo/pdf?inicio=${q}&tipo=lista&ejemplo=true`, 'pdf', btn);\n  await descargarReciboNomina(`/api/rh/efectivo/pdf?inicio=${q}&tipo=comprobantes&ejemplo=true`, 'pdf', btn);\n}\n\nfunction descargarEfectivoExcel() {"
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
