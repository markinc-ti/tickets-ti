# -*- coding: utf-8 -*-
"""Pedidos de distribuidor: en la lista de pedidos solo salen las pestanas de estatus que tienen pedidos (17 dic 2026).
Siempre salen Abiertos y Todos. Requiere fix_pedidos_solo_lista.py.
Correr en la carpeta tickets-ti:  py -3 fix_pedidos_ocultar_estatus_vacios.py
"""
import os, sys

NOMBRE = 'fix_pedidos_ocultar_estatus_vacios.py'
CARPETA = 'tickets-ti'
MARCA = 'frontend/pedidos_dist.html'

ARCHIVOS = {
 "frontend/pedidos_dist.html": [
  [
   "function pintarPedidos() {\n  const c = M.meta.contadores || {};\n  const abiertos = Object.entries(c).filter(([k]) => !['entregado', 'cancelado'].includes(k)).reduce((a, [, n]) => a + n, 0);\n  const chips = [['abiertos', 'Abiertos', abiertos], ...M.meta.estados.map(e => [e.clave, e.nombre, c[e.clave] || 0]), ['cancelado', 'Cancelados', c.cancelado || 0], ['todos', 'Todos', null]];\n  $('main').innerHTML = `\n    <div class=\"tarjeta\">\n      <div class=\"fila\" style=\"margin-bottom:10px;\">",
   "function pintarPedidos() {\n  const c = M.meta.contadores || {};\n  const abiertos = Object.entries(c).filter(([k]) => !['entregado', 'cancelado'].includes(k)).reduce((a, [, n]) => a + n, 0);\n  // Solo se muestran los estatus que tienen pedidos (más Abiertos, Todos y el que esté elegido).\n  const chips = [['abiertos', 'Abiertos', abiertos], ...M.meta.estados.map(e => [e.clave, e.nombre, c[e.clave] || 0]), ['cancelado', 'Cancelados', c.cancelado || 0], ['todos', 'Todos', null]]\n    .filter(([k, , n]) => k === 'abiertos' || k === 'todos' || n > 0 || M.filtro === k);\n  $('main').innerHTML = `\n    <div class=\"tarjeta\">\n      <div class=\"fila\" style=\"margin-bottom:10px;\">"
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
