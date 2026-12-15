# -*- coding: utf-8 -*-
"""Usuarios de Microsip: abrir Config.fdb con el usuario de consulta (y si no, con el de escritura)."""
import os, sys

NOMBRE = 'fix_microsip_usuarios_conexion.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_usuarios.py'

ARCHIVOS = {
 "backend/microsip_usuarios.py": [
  [
   "MAX_FILAS = 20000\n\n\ndef _conectar(cfg, ruta):\n    microsip._asegurar_cargado()\n    usuario = cfg.get(\"microsip_escritura_usuario\") or cfg[\"microsip_usuario\"]\n    password = cfg.get(\"microsip_escritura_password\") if cfg.get(\"microsip_escritura_usuario\") else cfg[\"microsip_password\"]\n    host = cfg[\"microsip_host\"]\n    puerto = cfg.get(\"microsip_puerto\") or 3050\n    return fdb.connect(dsn=f\"{host}/{puerto}:{ruta}\", user=usuario, password=password or \"\", charset=\"ISO8859_1\")\n\n\ndef rutas_candidatas(ruta_empresa, ruta_manual=None):",
   "MAX_FILAS = 20000\n\n\ndef _credenciales(cfg):\n    \"\"\"Primero el usuario de consulta (el mismo que ya lee la base de la empresa) y luego el de escritura.\"\"\"\n    salida = []\n    for u, p in ((cfg.get(\"microsip_usuario\"), cfg.get(\"microsip_password\")),\n                 (cfg.get(\"microsip_escritura_usuario\"), cfg.get(\"microsip_escritura_password\"))):\n        if u and (u.upper(), p or \"\") not in [(x.upper(), y) for x, y in salida]:\n            salida.append((u, p or \"\"))\n    return salida\n\n\ndef _conectar(cfg, ruta):\n    microsip._asegurar_cargado()\n    host = cfg[\"microsip_host\"]\n    puerto = cfg.get(\"microsip_puerto\") or 3050\n    ultimo = None\n    for usuario, password in _credenciales(cfg):\n        try:\n            return fdb.connect(dsn=f\"{host}/{puerto}:{ruta}\", user=usuario, password=password, charset=\"ISO8859_1\")\n        except Exception as e:\n            ultimo = e\n            if \"335544344\" in str(e) or \"I/O error\" in str(e):  # el archivo no existe: no tiene caso probar otro usuario\n                break\n    raise ultimo\n\n\ndef rutas_candidatas(ruta_empresa, ruta_manual=None):"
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
