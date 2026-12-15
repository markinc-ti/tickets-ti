# -*- coding: utf-8 -*-
"""RH calendario: columnas iguales para que cada dia quede debajo de su nombre (Dom..Sab). Correr despues de fix_ui_ventanas_menus_mark.py."""
import os, sys

NOMBRE = 'fix_rh_calendario_columnas'
CARPETA = 'tickets-ti'
MARCA = 'frontend/index.html'

ARCHIVOS = {
 "frontend/index.html": [
  [
   "        Amarillo = por aprobar. Las faltas y retardos salen del checador; una falta cubierta por vacaciones o por una incidencia aprobada ya no sale como falta.\n        Dale clic a un día para ver el detalle.\n      </p>\n      <div style=\"display:grid; grid-template-columns:repeat(7, 1fr); gap:4px; text-align:center; font-size:11px; color:var(--muted); text-transform:uppercase; margin-bottom:6px;\">\n        ${['Dom', 'Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb'].map(d => `<div>${d}</div>`).join('')}\n      </div>\n      <div id=\"ausGrid\" style=\"display:grid; grid-template-columns:repeat(7, 1fr); gap:4px;\"></div>\n    `;\n  }\n  _ausPintar();",
   "        Amarillo = por aprobar. Las faltas y retardos salen del checador; una falta cubierta por vacaciones o por una incidencia aprobada ya no sale como falta.\n        Dale clic a un día para ver el detalle.\n      </p>\n      <!-- Mismas columnas iguales arriba y abajo (minmax(0,1fr)): antes un nombre largo ensanchaba su columna\n           y los días ya no quedaban debajo de su nombre (Dom/Lun/…). -->\n      <div style=\"display:grid; grid-template-columns:repeat(7, minmax(0, 1fr)); gap:4px; text-align:center; font-size:11px; font-weight:700; color:var(--text); text-transform:uppercase; margin-bottom:6px;\">\n        ${['Dom', 'Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb'].map(d => `<div style=\"padding:6px 0; border-radius:6px; background:rgba(155,157,159,0.12);\">${d}</div>`).join('')}\n      </div>\n      <div id=\"ausGrid\" style=\"display:grid; grid-template-columns:repeat(7, minmax(0, 1fr)); gap:4px;\"></div>\n    `;\n  }\n  _ausPintar();"
  ],
  [
   "    const esDomingo = new Date(anio, mes - 1, d).getDay() === 0;\n    return `\n      <div onclick=\"abrirDetalleDiaAusenciasRH('${fecha}')\"\n           style=\"min-height:92px; border:1px solid rgba(155,157,159,0.25); border-radius:6px; padding:4px; cursor:pointer; text-align:left;\n                  ${esHoy ? 'background:rgba(216,25,47,0.08); border-color:var(--copper);' : (esDomingo ? 'background:rgba(155,157,159,0.06);' : '')}\">\n        <div style=\"font-size:11px; color:${esHoy ? 'var(--copper)' : 'var(--muted)'}; font-weight:${esHoy ? 'bold' : 'normal'};\">${d}</div>\n        ${visibles.slice(0, 3).map(e => `",
   "    const esDomingo = new Date(anio, mes - 1, d).getDay() === 0;\n    return `\n      <div onclick=\"abrirDetalleDiaAusenciasRH('${fecha}')\"\n           style=\"min-height:92px; min-width:0; overflow:hidden; border:1px solid rgba(155,157,159,0.25); border-radius:6px; padding:4px; cursor:pointer; text-align:left;\n                  ${esHoy ? 'background:rgba(216,25,47,0.08); border-color:var(--copper);' : (esDomingo ? 'background:rgba(155,157,159,0.06);' : '')}\">\n        <div style=\"font-size:11px; color:${esHoy ? 'var(--copper)' : 'var(--muted)'}; font-weight:${esHoy ? 'bold' : 'normal'};\">${d}</div>\n        ${visibles.slice(0, 3).map(e => `"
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
