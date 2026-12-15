# -*- coding: utf-8 -*-
"""Al cerrar sesion / cambiar de usuario se ocultan TODAS las pantallas de modulo (Soporte, Turnos...) para que no se vea duplicada"""
import os, sys

NOMBRE = 'fix_cambio_usuario_pantalla_doble'
CARPETA = 'tickets-ti'
MARCA = 'backend/app.py'

ARCHIVOS = {
 "frontend/index.html": [
  [
   "  document.getElementById('checadorPrecioScreen').style.display = 'none';\n  document.getElementById('menuScreen').style.display = 'none';\n  document.getElementById('dashboardScreen').style.display = 'none';\n  cerrarModal();\n\n  // Limpia todo el estado en memoria de la sesión anterior, para que",
   "  document.getElementById('checadorPrecioScreen').style.display = 'none';\n  document.getElementById('menuScreen').style.display = 'none';\n  document.getElementById('dashboardScreen').style.display = 'none';\n  // Y cualquier otra pantalla de módulo (Soporte, Turnos…): al cambiar de usuario se quedaban\n  // abiertas debajo del menú de la sesión nueva y la pantalla se veía duplicada.\n  document.querySelectorAll('[id$=\"Screen\"]').forEach(el => { if (el.id !== 'loginScreen') el.style.display = 'none'; });\n  cerrarModal();\n\n  // Limpia todo el estado en memoria de la sesión anterior, para que"
  ],
  [
   "  document.getElementById('checadorPrecioScreen').style.display = 'none';\n  document.getElementById('menuScreen').style.display = 'none';\n  document.getElementById('dashboardScreen').style.display = 'none';\n  reiniciarTimerInactividad();\n\n  if (SESION.usuario.rol === 'superadmin') {",
   "  document.getElementById('checadorPrecioScreen').style.display = 'none';\n  document.getElementById('menuScreen').style.display = 'none';\n  document.getElementById('dashboardScreen').style.display = 'none';\n  // Cualquier otra pantalla de módulo que se haya quedado abierta (Soporte, Turnos…).\n  document.querySelectorAll('[id$=\"Screen\"]').forEach(el => { if (el.id !== 'loginScreen') el.style.display = 'none'; });\n  reiniciarTimerInactividad();\n\n  if (SESION.usuario.rol === 'superadmin') {"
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
