# -*- coding: utf-8 -*-
"""Rotacion: si ese dia checo en algun checador de su sucursal, se usa su horario (ej. Alexis pasa a Matriz 7:55 y llega a Dentigo)."""
import os, sys

NOMBRE = 'fix_rh_rotacion_su_sucursal'
CARPETA = 'tickets-ti'
MARCA = 'backend/asistencia.py'

ARCHIVOS = {
 "backend/asistencia.py": [
  [
   "            lista = sorted(del_empleado.get(d, []), key=lambda x: x[\"fecha_hora\"])\n            # Rotación: el checador de la primera checada del día decide el horario (si no tiene horario propio).\n            h_dia, rotacion = h, None\n            if lista and not propio and sucursal_por_equipo:\n                destino = sucursal_por_equipo.get(lista[0].get(\"equipo\"))\n                if destino and destino[0] != e.get(\"sucursal_id\") and (horarios_sucursal or {}).get(destino[0]):\n                    hs = horarios_sucursal[destino[0]]",
   "            lista = sorted(del_empleado.get(d, []), key=lambda x: x[\"fecha_hora\"])\n            # Rotación: el checador de la primera checada del día decide el horario (si no tiene horario propio).\n            h_dia, rotacion = h, None\n            # Si ese día checó en algún checador de SU sucursal, no es rotación (ej. pasa a Matriz a las 7:55 y\n            # luego llega a Dentigo): se queda con su horario.\n            en_su_sucursal = any((sucursal_por_equipo or {}).get(c.get(\"equipo\"), (None,))[0] == e.get(\"sucursal_id\") for c in lista)\n            if lista and not propio and sucursal_por_equipo and not en_su_sucursal:\n                destino = sucursal_por_equipo.get(lista[0].get(\"equipo\"))\n                if destino and destino[0] != e.get(\"sucursal_id\") and (horarios_sucursal or {}).get(destino[0]):\n                    hs = horarios_sucursal[destino[0]]"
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
