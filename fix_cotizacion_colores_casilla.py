# -*- coding: utf-8 -*-
"""Al enviar la cotizacion por WhatsApp sale la casilla Mandar tambien los colores de tapiceria, solo si la cotizacion trae una unidad dental Peymar. Requiere fix_cotizacion_colores.py antes.
Correr en la carpeta del repo tickets-ti: py -3 fix_cotizacion_colores_casilla.py"""
import os, sys

NOMBRE = 'Cotizacion: casilla de colores solo unidades Peymar'
CARPETA = 'tickets-ti'
MARCA = 'backend/cotizacion_colores.py'

ARCHIVOS = {
 "backend/db.py": [
  [
   "    return bruto * (1 - descuento_pct / 100)\n\n\ndef _enriquecer_cotizacion(cur, cotizacion):\n    cur.execute(\"\"\"\n        SELECT id, articulo_id, clave, nombre, cantidad, precio_unitario, descuento_pct, nota\n        FROM cotizacion_items WHERE cotizacion_id = %s ORDER BY orden\n    \"\"\", (cotizacion[\"id\"],))\n    cotizacion[\"items\"] = [dict(r) for r in cur.fetchall()]\n    cotizacion[\"total\"] = sum(_subtotal_item(i) for i in cotizacion[\"items\"])\n    cur.execute(\"SELECT 1 FROM cotizacion_imagen_visual WHERE cotizacion_id = %s\", (cotizacion[\"id\"],))\n    cotizacion[\"tiene_imagen_visual\"] = cur.fetchone() is not None\n    cur.execute(\"SELECT numero_guia, paqueteria FROM estafeta_guias WHERE cotizacion_id = %s ORDER BY id DESC LIMIT 1\", (cotizacion[\"id\"],))",
   "    return bruto * (1 - descuento_pct / 100)\n\n\ndef cotizacion_lleva_unidad_peymar(items):\n    \"\"\"¿La cotización trae una unidad dental (sillón) Peymar? Solo a esas se les\n    ofrece mandar la galería de colores de tapicería por WhatsApp.\"\"\"\n    import unicodedata\n    for i in items or []:\n        n = unicodedata.normalize(\"NFD\", str(i.get(\"nombre\") or \"\")).encode(\"ascii\", \"ignore\").decode().upper()\n        if \"PEYMAR\" in n and (\"UNIDAD\" in n or \"SILLON\" in n):\n            return True\n    return False\n\n\ndef _enriquecer_cotizacion(cur, cotizacion):\n    cur.execute(\"\"\"\n        SELECT id, articulo_id, clave, nombre, cantidad, precio_unitario, descuento_pct, nota\n        FROM cotizacion_items WHERE cotizacion_id = %s ORDER BY orden\n    \"\"\", (cotizacion[\"id\"],))\n    cotizacion[\"items\"] = [dict(r) for r in cur.fetchall()]\n    cotizacion[\"total\"] = sum(_subtotal_item(i) for i in cotizacion[\"items\"])\n    cotizacion[\"lleva_unidad_peymar\"] = cotizacion_lleva_unidad_peymar(cotizacion[\"items\"])\n    cur.execute(\"SELECT 1 FROM cotizacion_imagen_visual WHERE cotizacion_id = %s\", (cotizacion[\"id\"],))\n    cotizacion[\"tiene_imagen_visual\"] = cur.fetchone() is not None\n    cur.execute(\"SELECT numero_guia, paqueteria FROM estafeta_guias WHERE cotizacion_id = %s ORDER BY id DESC LIMIT 1\", (cotizacion[\"id\"],))"
  ]
 ],
 "frontend/index.html": [
  [
   "\nlet COT_WA = null;\n\nfunction cot_mensajeWhatsApp(cotizacion) {\n  const colores = COT_COLORES && COT_COLORES.imagenes.length\n    ? ` Conoce las opciones de color para tu equipo (${COT_COLORES.titulo || 'colores'}): ${location.origin}${COT_COLORES.ruta}` : '';\n  return `Hola ${cotizacion.cliente_nombre}, ¡gracias por cotizar con Mark Inc & Peymar! `\n    + `Te compartimos tu cotización ${cotizacion.folio} por un total de $${cot_fmt(cotizacion.total)} (va en el PDF adjunto).`",
   "\nlet COT_WA = null;\n\n// conColores: el vendedor decide (casilla) si va la liga de colores; solo se ofrece\n// cuando la cotización trae una unidad dental Peymar.\nfunction cot_mensajeWhatsApp(cotizacion, conColores = false) {\n  const colores = conColores && COT_COLORES && COT_COLORES.imagenes.length\n    ? ` Conoce las opciones de color para tu equipo (${COT_COLORES.titulo || 'colores'}): ${location.origin}${COT_COLORES.ruta}` : '';\n  return `Hola ${cotizacion.cliente_nombre}, ¡gracias por cotizar con Mark Inc & Peymar! `\n    + `Te compartimos tu cotización ${cotizacion.folio} por un total de $${cot_fmt(cotizacion.total)} (va en el PDF adjunto).`"
  ],
  [
   "\nasync function cot_abrirWhatsApp(cotizacion) {\n  await cot_cargarColores();\n  const texto = cot_mensajeWhatsApp(cotizacion);\n  let archivo;\n  try {\n    const r = await fetch(`/api/cotizaciones/${cotizacion.id}/pdf`, { headers: headers(false) });",
   "\nasync function cot_abrirWhatsApp(cotizacion) {\n  await cot_cargarColores();\n  if (cotizacion.lleva_unidad_peymar === undefined && cotizacion.id) {\n    try { cotizacion = { ...cotizacion, lleva_unidad_peymar: !!(await api(`/api/cotizaciones/${cotizacion.id}`)).lleva_unidad_peymar }; } catch (e) { /* sin la casilla */ }\n  }\n  const ofrecerColores = !!(cotizacion.lleva_unidad_peymar && COT_COLORES && COT_COLORES.imagenes.length);\n  const texto = cot_mensajeWhatsApp(cotizacion, ofrecerColores);\n  let archivo;\n  try {\n    const r = await fetch(`/api/cotizaciones/${cotizacion.id}/pdf`, { headers: headers(false) });"
  ],
  [
   "    return;\n  }\n  const compartible = !!(navigator.canShare && navigator.canShare({ files: [archivo] }));\n  COT_WA = { archivo, texto, numero: cot_numeroWhatsApp(cotizacion.cliente_telefono), folio: cotizacion.folio };\n  document.getElementById('modalContent').innerHTML = `\n    <button class=\"close-btn\" onclick=\"cerrarModal()\">cerrar</button>\n    <h2 style=\"margin-bottom:6px;\">💬 Enviar por WhatsApp</h2>\n    <p style=\"font-size:13px; color:var(--muted); margin-top:0;\">Cotización <b>${escapeHtml(cotizacion.folio)}</b> — ${escapeHtml(cotizacion.cliente_nombre)} · el PDF va como archivo.</p>\n    <div class=\"cv-caja\" style=\"font-size:12px; margin-bottom:10px;\">${escapeHtml(texto)}</div>\n    ${compartible ? `\n      <button class=\"primary\" style=\"width:100%; padding:14px;\" onclick=\"cot_waCompartir()\">📤 Mandar PDF (elige WhatsApp)</button>\n      <p style=\"font-size:11px; color:var(--muted);\">Se abre \"Compartir\": toca WhatsApp y luego el contacto del cliente. El mensaje de agradecimiento también queda copiado: si WhatsApp no lo pone solo, déjalo presionado y pega.</p>` : `\n      <button class=\"primary\" style=\"width:100%; padding:14px;\" onclick=\"cot_waComputadora()\">⬇️ Descargar PDF y abrir el chat</button>\n      <p style=\"font-size:11px; color:var(--muted);\">En la computadora WhatsApp no deja adjuntar solo: se descarga el PDF y se abre el chat${COT_WA.numero ? ' del cliente' : ''}; arrastra el PDF ahí.</p>`}`;\n  abrirModal();\n}\n\nasync function cot_waCompartir() {",
   "    return;\n  }\n  const compartible = !!(navigator.canShare && navigator.canShare({ files: [archivo] }));\n  COT_WA = { archivo, texto, numero: cot_numeroWhatsApp(cotizacion.cliente_telefono), folio: cotizacion.folio, cotizacion };\n  document.getElementById('modalContent').innerHTML = `\n    <button class=\"close-btn\" onclick=\"cerrarModal()\">cerrar</button>\n    <h2 style=\"margin-bottom:6px;\">💬 Enviar por WhatsApp</h2>\n    <p style=\"font-size:13px; color:var(--muted); margin-top:0;\">Cotización <b>${escapeHtml(cotizacion.folio)}</b> — ${escapeHtml(cotizacion.cliente_nombre)} · el PDF va como archivo.</p>\n    ${ofrecerColores ? `<label style=\"display:flex; align-items:center; gap:8px; font-size:13px; margin-bottom:8px; cursor:pointer;\">\n      <input type=\"checkbox\" id=\"cotWaColores\" checked style=\"width:auto; margin:0;\" onchange=\"cot_waColores(this.checked)\" />\n      🎨 Mandar también los colores de tapicería (${COT_COLORES.imagenes.length} imágenes)</label>` : ''}\n    <div class=\"cv-caja\" id=\"cotWaTexto\" style=\"font-size:12px; margin-bottom:10px;\">${escapeHtml(texto)}</div>\n    ${compartible ? `\n      <button class=\"primary\" style=\"width:100%; padding:14px;\" onclick=\"cot_waCompartir()\">📤 Mandar PDF (elige WhatsApp)</button>\n      <p style=\"font-size:11px; color:var(--muted);\">Se abre \"Compartir\": toca WhatsApp y luego el contacto del cliente. El mensaje de agradecimiento también queda copiado: si WhatsApp no lo pone solo, déjalo presionado y pega.</p>` : `\n      <button class=\"primary\" style=\"width:100%; padding:14px;\" onclick=\"cot_waComputadora()\">⬇️ Descargar PDF y abrir el chat</button>\n      <p style=\"font-size:11px; color:var(--muted);\">En la computadora WhatsApp no deja adjuntar solo: se descarga el PDF y se abre el chat${COT_WA.numero ? ' del cliente' : ''}; arrastra el PDF ahí.</p>`}`;\n  abrirModal();\n}\n\nfunction cot_waColores(on) {\n  if (!COT_WA) return;\n  COT_WA.texto = cot_mensajeWhatsApp(COT_WA.cotizacion, on);\n  document.getElementById('cotWaTexto').textContent = COT_WA.texto;\n}\n\nasync function cot_waCompartir() {"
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
