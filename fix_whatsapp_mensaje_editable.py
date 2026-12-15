# -*- coding: utf-8 -*-
"""El mensaje de WhatsApp de la cotizacion se puede editar antes de enviarlo; la casilla de colores mete o quita la liga sin borrar lo editado. Va despues de fix_colores_casilla_desmarcada.py.
Correr en la carpeta del repo tickets-ti: py -3 fix_whatsapp_mensaje_editable.py"""
import os, sys

NOMBRE = 'Cotizacion: mensaje de WhatsApp editable'
CARPETA = 'tickets-ti'
MARCA = 'backend/cotizacion_colores.py'

ARCHIVOS = {
 "frontend/index.html": [
  [
   "\n// conColores: el vendedor decide (casilla) si va la liga de colores; solo se ofrece\n// cuando la cotización trae una unidad dental Peymar.\nfunction cot_mensajeWhatsApp(cotizacion, conColores = false) {\n  const colores = conColores && COT_COLORES && COT_COLORES.imagenes.length\n    ? ` Conoce las opciones de color para tu equipo (${COT_COLORES.titulo || 'colores'}): ${location.origin}${COT_COLORES.ruta}` : '';\n  return `Hola ${cotizacion.cliente_nombre}, ¡gracias por cotizar con Mark Inc & Peymar! `\n    + `Te compartimos tu cotización ${cotizacion.folio} por un total de $${cot_fmt(cotizacion.total)} (va en el PDF adjunto).`\n    + colores + ` Te invitamos a visitar nuestra página: www.markinc.com.mx`;",
   "\n// conColores: el vendedor decide (casilla) si va la liga de colores; solo se ofrece\n// cuando la cotización trae una unidad dental Peymar.\nfunction cot_fraseColores() {\n  return COT_COLORES && COT_COLORES.imagenes.length\n    ? ` Conoce las opciones de color para tu equipo (${COT_COLORES.titulo || 'colores'}): ${location.origin}${COT_COLORES.ruta}` : '';\n}\nfunction cot_mensajeWhatsApp(cotizacion, conColores = false) {\n  const colores = conColores ? cot_fraseColores() : '';\n  return `Hola ${cotizacion.cliente_nombre}, ¡gracias por cotizar con Mark Inc & Peymar! `\n    + `Te compartimos tu cotización ${cotizacion.folio} por un total de $${cot_fmt(cotizacion.total)} (va en el PDF adjunto).`\n    + colores + ` Te invitamos a visitar nuestra página: www.markinc.com.mx`;"
  ],
  [
   "    ${ofrecerColores ? `<label style=\"display:flex; align-items:center; gap:8px; font-size:13px; margin-bottom:8px; cursor:pointer;\">\n      <input type=\"checkbox\" id=\"cotWaColores\" style=\"width:auto; margin:0;\" onchange=\"cot_waColores(this.checked)\" />\n      🎨 Mandar también los colores de tapicería (${COT_COLORES.imagenes.length} imágenes)</label>` : ''}\n    <div class=\"cv-caja\" id=\"cotWaTexto\" style=\"font-size:12px; margin-bottom:10px;\">${escapeHtml(texto)}</div>\n    ${compartible ? `\n      <button class=\"primary\" style=\"width:100%; padding:14px;\" onclick=\"cot_waCompartir()\">📤 Mandar PDF (elige WhatsApp)</button>\n      <p style=\"font-size:11px; color:var(--muted);\">Se abre \"Compartir\": toca WhatsApp y luego el contacto del cliente. El mensaje de agradecimiento también queda copiado: si WhatsApp no lo pone solo, déjalo presionado y pega.</p>` : `",
   "    ${ofrecerColores ? `<label style=\"display:flex; align-items:center; gap:8px; font-size:13px; margin-bottom:8px; cursor:pointer;\">\n      <input type=\"checkbox\" id=\"cotWaColores\" style=\"width:auto; margin:0;\" onchange=\"cot_waColores(this.checked)\" />\n      🎨 Mandar también los colores de tapicería (${COT_COLORES.imagenes.length} imágenes)</label>` : ''}\n    <div class=\"field\" style=\"margin-bottom:10px;\"><label>Mensaje (lo puedes editar antes de enviarlo)</label>\n      <textarea id=\"cotWaTexto\" rows=\"6\" style=\"font-size:13px; text-transform:none;\" oninput=\"if (COT_WA) COT_WA.texto = this.value\">${escapeHtml(texto)}</textarea></div>\n    ${compartible ? `\n      <button class=\"primary\" style=\"width:100%; padding:14px;\" onclick=\"cot_waCompartir()\">📤 Mandar PDF (elige WhatsApp)</button>\n      <p style=\"font-size:11px; color:var(--muted);\">Se abre \"Compartir\": toca WhatsApp y luego el contacto del cliente. El mensaje de agradecimiento también queda copiado: si WhatsApp no lo pone solo, déjalo presionado y pega.</p>` : `"
  ],
  [
   "  abrirModal();\n}\n\nfunction cot_waColores(on) {\n  if (!COT_WA) return;\n  COT_WA.texto = cot_mensajeWhatsApp(COT_WA.cotizacion, on);\n  document.getElementById('cotWaTexto').textContent = COT_WA.texto;\n}\n\nasync function cot_waCompartir() {",
   "  abrirModal();\n}\n\n// Mete o quita la liga de colores sin borrar lo que el vendedor ya escribió.\nfunction cot_waColores(on) {\n  if (!COT_WA) return;\n  const ta = document.getElementById('cotWaTexto'), frase = cot_fraseColores();\n  let t = ta.value;\n  if (on && frase && !t.includes(frase.trim())) {\n    const ancla = ' Te invitamos a visitar';\n    t = t.includes(ancla) ? t.replace(ancla, frase + ancla) : t.trimEnd() + frase;\n  } else if (!on) {\n    t = t.replace(frase, '').replace(frase.trim(), '').replace(/  +/g, ' ');\n  }\n  ta.value = t; COT_WA.texto = t;\n}\n\nasync function cot_waCompartir() {"
  ],
  [
   "// fechas, números, archivos, colores (esos ya quedan fuera por su \"type\"), y\n// además el usuario/username de login y de creación de cuentas — ese debe\n// quedar exactamente como se escribió, porque así se compara al iniciar sesión.\nconst IDS_SIN_MAYUSCULAS_AUTOMATICAS = new Set(['login_user', 'u_username', 'ms_host', 'ms_ruta', 'ms_usuario', 'ms_password']);\ndocument.addEventListener('input', (e) => {\n  const el = e.target;\n  const esInputDeTexto = el.tagName === 'INPUT' && (el.type === 'text' || el.type === '');",
   "// fechas, números, archivos, colores (esos ya quedan fuera por su \"type\"), y\n// además el usuario/username de login y de creación de cuentas — ese debe\n// quedar exactamente como se escribió, porque así se compara al iniciar sesión.\nconst IDS_SIN_MAYUSCULAS_AUTOMATICAS = new Set(['login_user', 'u_username', 'ms_host', 'ms_ruta', 'ms_usuario', 'ms_password', 'cotWaTexto']);\ndocument.addEventListener('input', (e) => {\n  const el = e.target;\n  const esInputDeTexto = el.tagName === 'INPUT' && (el.type === 'text' || el.type === '');"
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
