# -*- coding: utf-8 -*-
"""Arregla "Cannot access url before initialization" al abrir PDFs de RH (recibos, efectivo, ejemplo, documentos)."""
import os, sys

NOMBRE = 'fix_pdf_cannot_access_url'
CARPETA = 'tickets-ti'
MARCA = 'frontend/index.html'

ARCHIVOS = {
 "frontend/index.html": [
  [
   "  finally { if (btn) { btn.disabled = false; btn.textContent = original; } }\n}\n\nasync function descargarReciboNomina(url, tipo, btn) {\n  const original = btn ? btn.textContent : '';\n  if (btn) { btn.disabled = true; btn.textContent = '…'; }\n  try {\n    const r = await fetch(url, { headers: headers(false) });\n    if (!r.ok) { let m = 'No se pudo obtener el recibo.'; try { m = (await r.json()).detail || m; } catch (_) {} throw new Error(m); }\n    const disp = r.headers.get('Content-Disposition') || '';\n    const nombre = (disp.match(/filename=\"([^\"]+)\"/) || [])[1] || `recibo.${tipo}`;",
   "  finally { if (btn) { btn.disabled = false; btn.textContent = original; } }\n}\n\nasync function descargarReciboNomina(ruta, tipo, btn) {\n  const original = btn ? btn.textContent : '';\n  if (btn) { btn.disabled = true; btn.textContent = '…'; }\n  try {\n    const r = await fetch(ruta, { headers: headers(false) });\n    if (!r.ok) { let m = 'No se pudo obtener el recibo.'; try { m = (await r.json()).detail || m; } catch (_) {} throw new Error(m); }\n    const disp = r.headers.get('Content-Disposition') || '';\n    const nombre = (disp.match(/filename=\"([^\"]+)\"/) || [])[1] || `recibo.${tipo}`;"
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
