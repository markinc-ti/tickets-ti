# -*- coding: utf-8 -*-
"""Soporte: al dar clic en un reporte (SOP-xxxxxx) no abria nada.
Causa: los 'reportes fijos' (fix_soporte_reportes_fijos) agregaron otra funcion con el mismo nombre
abrirReporteSoporte(), que reemplazaba a la que abre el reporte del cliente. Se renombra la de los
reportes fijos a abrirReporteFijoSoporte() y se ajustan sus 2 llamadas. Correr con:  py -3 fix_soporte_abrir_reporte.py"""
import os, sys

CARPETA = 'tickets-ti'
RUTA = 'frontend/index.html'

CAMBIOS = [
    ("onclick=\"abrirReporteSoporte('${r.id}')\"",
     "onclick=\"abrirReporteFijoSoporte('${r.id}')\""),
    ("function abrirReporteSoporte(id) {\n  SREP.actual = _srepTodos()",
     "function abrirReporteFijoSoporte(id) {\n  SREP.actual = _srepTodos()"),
    ("abrirReporteSoporte('${id}')",
     "abrirReporteFijoSoporte('${id}')"),
]


def main():
    if sys.version_info < (3, 0):
        print("Este script necesita Python 3. Correlo con:  py -3 fix_soporte_abrir_reporte.py")
        sys.exit(1)
    if not os.path.exists(RUTA):
        print("Corre el script dentro de la carpeta " + CARPETA + " (no encontre " + RUTA + ").")
        sys.exit(1)
    with open(RUTA, "rb") as f:
        crudo = f.read().decode("utf-8")
    crlf = "\r\n" in crudo
    texto = crudo.replace("\r\n", "\n")
    original, errores = texto, []
    for i, (viejo, nuevo) in enumerate(CAMBIOS, 1):
        if nuevo in texto:
            continue
        n = texto.count(viejo)
        if n == 1:
            texto = texto.replace(viejo, nuevo)
        else:
            errores.append("cambio #{} -- {}".format(i, "no encontre el texto" if n == 0 else "el texto aparece varias veces"))
    if errores:
        print("No se cambio nada. Problemas:")
        for e in errores:
            print("  - " + e)
        sys.exit(1)
    if texto.count("function abrirReporteSoporte(") != 1:
        print("Ojo: sigue habiendo {} funciones abrirReporteSoporte. No se guardo.".format(texto.count("function abrirReporteSoporte(")))
        sys.exit(1)
    if texto == original:
        print("Todo ya estaba aplicado, no hubo cambios.")
        return
    if crlf:
        texto = texto.replace("\n", "\r\n")
    with open(RUTA, "wb") as f:
        f.write(texto.encode("utf-8"))
    print("Actualizado:", RUTA)
    print("Listo. Ahora sube los cambios con git (add, commit, push).")


if __name__ == "__main__":
    main()
