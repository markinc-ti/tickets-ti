# -*- coding: utf-8 -*-
"""Soporte: evidencias de hasta 50 MB (antes 20). Requiere fix_soporte_tipos_servicio.py"""
import os, sys

NOMBRE = 'fix_soporte_evidencia_50mb'
CARPETA = 'tickets-ti'
MARCA = 'backend/app.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "\nimport soporte_pdf\n\nMAX_EVIDENCIA_SOPORTE = 20 * 1024 * 1024\nCAUSAS_SOPORTE = [\"Mala calidad del material\", \"Baja calidad\", \"Equipo o piezas defectuosas\", \"Métodos de envío\", \"Otro\"]\nTIPOS_PAQUETERIA_SOPORTE = [\"Terrestre\", \"Express / día siguiente\", \"Aérea\", \"Flete / carga\", \"Entrega directa\"]\nPAQUETERIAS_SOPORTE = [\"Estafeta\", \"DHL\", \"FedEx\", \"Paquetexpress\", \"Tres Guerras\", \"Castores\", \"99 Minutos\", \"Redpack\"]",
   "\nimport soporte_pdf\n\nMAX_EVIDENCIA_SOPORTE = 50 * 1024 * 1024   # 15 dic 2026: de 20 a 50 MB (videos más largos); los videos van a Cloudflare R2\nCAUSAS_SOPORTE = [\"Mala calidad del material\", \"Baja calidad\", \"Equipo o piezas defectuosas\", \"Métodos de envío\", \"Otro\"]\nTIPOS_PAQUETERIA_SOPORTE = [\"Terrestre\", \"Express / día siguiente\", \"Aérea\", \"Flete / carga\", \"Entrega directa\"]\nPAQUETERIAS_SOPORTE = [\"Estafeta\", \"DHL\", \"FedEx\", \"Paquetexpress\", \"Tres Guerras\", \"Castores\", \"99 Minutos\", \"Redpack\"]"
  ],
  [
   "    if not datos:\n        raise HTTPException(status_code=400, detail=\"El archivo está vacío.\")\n    if len(datos) > MAX_EVIDENCIA_SOPORTE:\n        raise HTTPException(status_code=400, detail=\"El archivo pesa más de 20 MB. Mándalo más corto o comprimido.\")\n    tipo = archivo.content_type or \"application/octet-stream\"\n    if tipo == \"application/octet-stream\":\n        # Las apps suben sin tipo: se deduce del nombre (foto.jpg → image/jpeg).",
   "    if not datos:\n        raise HTTPException(status_code=400, detail=\"El archivo está vacío.\")\n    if len(datos) > MAX_EVIDENCIA_SOPORTE:\n        raise HTTPException(status_code=400, detail=\"El archivo pesa más de 50 MB. Mándalo más corto o comprimido.\")\n    tipo = archivo.content_type or \"application/octet-stream\"\n    if tipo == \"application/octet-stream\":\n        # Las apps suben sin tipo: se deduce del nombre (foto.jpg → image/jpeg)."
  ]
 ],
 "frontend/index.html": [
  [
   "    i++;\n    if (progreso) progreso.textContent = `Subiendo evidencia ${i} de ${archivos.length}…`;\n    const f = await _comprimirImagen(original);\n    if (f.size > 20 * 1024 * 1024) { alert(`${original.name} pesa más de 20 MB; no se subió.`); continue; }\n    const fd = new FormData();\n    fd.append('archivo', f, f.name || 'archivo'); fd.append('etapa', etapa); fd.append('descripcion', '');\n    const r = await fetch(`${API}/api/soporte/${id}/evidencias`, { method: 'POST', headers: headers(false), body: fd });",
   "    i++;\n    if (progreso) progreso.textContent = `Subiendo evidencia ${i} de ${archivos.length}…`;\n    const f = await _comprimirImagen(original);\n    if (f.size > 50 * 1024 * 1024) { alert(`${original.name} pesa más de 50 MB; no se subió.`); continue; }\n    const fd = new FormData();\n    fd.append('archivo', f, f.name || 'archivo'); fd.append('etapa', etapa); fd.append('descripcion', '');\n    const r = await fetch(`${API}/api/soporte/${id}/evidencias`, { method: 'POST', headers: headers(false), body: fd });"
  ],
  [
   "    </div>\n    <label class=\"secondary\" style=\"display:inline-flex; gap:6px; cursor:pointer; padding:8px 12px; border:1px solid rgba(155,157,159,0.45); border-radius:var(--radius); font-size:13px;\">\n      📷 Tomar / subir foto o video<input type=\"file\" multiple accept=\"image/*,video/*\" style=\"display:none;\" onchange=\"sopSubirEvidenciaInstalado(this)\" /></label>\n    <div style=\"font-size:11px; color:var(--muted); margin-top:4px;\">Máximo 20 MB por archivo (un video corto de 10–20 segundos).</div>\n    <div id=\"si_msg\" class=\"error-msg\">${msg ? escapeHtml(msg) : ''}</div>\n    <button class=\"primary\" style=\"width:100%; padding:12px; margin-top:12px;\" ${listo ? '' : 'disabled'} onclick=\"sopConfirmarInstalado(this)\">✅ Confirmar que ya quedó</button>\n    ${listo ? '' : `<div style=\"font-size:12px; color:var(--muted); text-align:center; margin-top:6px;\">Falta: ${[!SOP_INST.quien && 'elegir quién lo hizo', !ev.length && 'subir la evidencia'].filter(Boolean).join(' y ')}.</div>`}`;",
   "    </div>\n    <label class=\"secondary\" style=\"display:inline-flex; gap:6px; cursor:pointer; padding:8px 12px; border:1px solid rgba(155,157,159,0.45); border-radius:var(--radius); font-size:13px;\">\n      📷 Tomar / subir foto o video<input type=\"file\" multiple accept=\"image/*,video/*\" style=\"display:none;\" onchange=\"sopSubirEvidenciaInstalado(this)\" /></label>\n    <div style=\"font-size:11px; color:var(--muted); margin-top:4px;\">Máximo 50 MB por archivo (un video de hasta ~1 minuto).</div>\n    <div id=\"si_msg\" class=\"error-msg\">${msg ? escapeHtml(msg) : ''}</div>\n    <button class=\"primary\" style=\"width:100%; padding:12px; margin-top:12px;\" ${listo ? '' : 'disabled'} onclick=\"sopConfirmarInstalado(this)\">✅ Confirmar que ya quedó</button>\n    ${listo ? '' : `<div style=\"font-size:12px; color:var(--muted); text-align:center; margin-top:6px;\">Falta: ${[!SOP_INST.quien && 'elegir quién lo hizo', !ev.length && 'subir la evidencia'].filter(Boolean).join(' y ')}.</div>`}`;"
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
