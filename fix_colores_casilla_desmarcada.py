# -*- coding: utf-8 -*-
"""La casilla Mandar tambien los colores de tapiceria viene desmarcada por defecto. Va despues de fix_cotizacion_colores_casilla.py.
Correr en la carpeta del repo tickets-ti: py -3 fix_colores_casilla_desmarcada.py"""
import os, sys

NOMBRE = 'Cotizacion: casilla de colores desmarcada'
CARPETA = 'tickets-ti'
MARCA = 'backend/cotizacion_colores.py'

ARCHIVOS = {
 "frontend/index.html": [
  [
   "    try { cotizacion = { ...cotizacion, lleva_unidad_peymar: !!(await api(`/api/cotizaciones/${cotizacion.id}`)).lleva_unidad_peymar }; } catch (e) { /* sin la casilla */ }\n  }\n  const ofrecerColores = !!(cotizacion.lleva_unidad_peymar && COT_COLORES && COT_COLORES.imagenes.length);\n  const texto = cot_mensajeWhatsApp(cotizacion, ofrecerColores);\n  let archivo;\n  try {\n    const r = await fetch(`/api/cotizaciones/${cotizacion.id}/pdf`, { headers: headers(false) });",
   "    try { cotizacion = { ...cotizacion, lleva_unidad_peymar: !!(await api(`/api/cotizaciones/${cotizacion.id}`)).lleva_unidad_peymar }; } catch (e) { /* sin la casilla */ }\n  }\n  const ofrecerColores = !!(cotizacion.lleva_unidad_peymar && COT_COLORES && COT_COLORES.imagenes.length);\n  const texto = cot_mensajeWhatsApp(cotizacion, false); // la casilla viene desmarcada\n  let archivo;\n  try {\n    const r = await fetch(`/api/cotizaciones/${cotizacion.id}/pdf`, { headers: headers(false) });"
  ],
  [
   "    <h2 style=\"margin-bottom:6px;\">💬 Enviar por WhatsApp</h2>\n    <p style=\"font-size:13px; color:var(--muted); margin-top:0;\">Cotización <b>${escapeHtml(cotizacion.folio)}</b> — ${escapeHtml(cotizacion.cliente_nombre)} · el PDF va como archivo.</p>\n    ${ofrecerColores ? `<label style=\"display:flex; align-items:center; gap:8px; font-size:13px; margin-bottom:8px; cursor:pointer;\">\n      <input type=\"checkbox\" id=\"cotWaColores\" checked style=\"width:auto; margin:0;\" onchange=\"cot_waColores(this.checked)\" />\n      🎨 Mandar también los colores de tapicería (${COT_COLORES.imagenes.length} imágenes)</label>` : ''}\n    <div class=\"cv-caja\" id=\"cotWaTexto\" style=\"font-size:12px; margin-bottom:10px;\">${escapeHtml(texto)}</div>\n    ${compartible ? `",
   "    <h2 style=\"margin-bottom:6px;\">💬 Enviar por WhatsApp</h2>\n    <p style=\"font-size:13px; color:var(--muted); margin-top:0;\">Cotización <b>${escapeHtml(cotizacion.folio)}</b> — ${escapeHtml(cotizacion.cliente_nombre)} · el PDF va como archivo.</p>\n    ${ofrecerColores ? `<label style=\"display:flex; align-items:center; gap:8px; font-size:13px; margin-bottom:8px; cursor:pointer;\">\n      <input type=\"checkbox\" id=\"cotWaColores\" style=\"width:auto; margin:0;\" onchange=\"cot_waColores(this.checked)\" />\n      🎨 Mandar también los colores de tapicería (${COT_COLORES.imagenes.length} imágenes)</label>` : ''}\n    <div class=\"cv-caja\" id=\"cotWaTexto\" style=\"font-size:12px; margin-bottom:10px;\">${escapeHtml(texto)}</div>\n    ${compartible ? `"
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
