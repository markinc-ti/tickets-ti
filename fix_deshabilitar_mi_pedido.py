# -*- coding: utf-8 -*-
"""Deshabilita "📦 Mi pedido (Excel)" para todos: desaparece el botón (web y app) y el Excel ya no se descarga.
Para volver a activarlo: MI_PEDIDO_ACTIVO = True en backend/app.py. Correr con:  py -3 fix_deshabilitar_mi_pedido.py"""
import os, sys

NOMBRE = 'fix_deshabilitar_mi_pedido.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/pedidos_mk.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "        \"mi_pedido\": usuario[\"rol\"] == \"encargado_sucursal\" and bool(usuario.get(\"empresa_id\")),",
   "        \"mi_pedido\": MI_PEDIDO_ACTIVO and usuario[\"rol\"] == \"encargado_sucursal\" and bool(usuario.get(\"empresa_id\")),"
  ],
  [
   "def requiere_encargado_sucursal(usuario: dict = Depends(requiere_empresa)) -> dict:\n    if usuario[\"rol\"] not in (\"encargado_sucursal\", \"admin\"):",
   "# \"📦 Mi pedido (Excel)\" del encargado de sucursal: deshabilitado para todos (22 dic 2026, David: \"aún no lo tenemos\n# bien controlado\"). Con False desaparece el botón en la web y en la app, y el Excel ya no se descarga.\n# El ligado de almacenes (Compras → Sugerencia de compras) sigue funcionando. Para volver a activarlo: True.\nMI_PEDIDO_ACTIVO = False\n\n\ndef requiere_encargado_sucursal(usuario: dict = Depends(requiere_empresa)) -> dict:\n    if not MI_PEDIDO_ACTIVO:\n        raise HTTPException(status_code=403, detail=\"Mi pedido (Excel) está deshabilitado por ahora.\")\n    if usuario[\"rol\"] not in (\"encargado_sucursal\", \"admin\"):"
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
