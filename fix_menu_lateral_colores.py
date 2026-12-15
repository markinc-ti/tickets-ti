# -*- coding: utf-8 -*-
"""Web: colores legibles en el menu lateral (modo oscuro y claro)."""
import os, sys

NOMBRE = 'fix_menu_lateral_colores'
CARPETA = 'tickets-ti'
MARCA = 'backend/app.py'

ARCHIVOS = {
 "frontend/index.html": [
  [
   "  body.con-lateral { padding-left: 250px; }\n  .nav-item, .nav-grupo {\n    display: flex; align-items: center; gap: 10px; width: 100%; text-align: left;\n    background: none; border: 0; border-radius: 7px; color: var(--muted); cursor: pointer;\n    padding: 9px 10px; font: 500 13px 'IBM Plex Sans', sans-serif; text-transform: uppercase; letter-spacing: 0.02em;\n  }\n  .nav-item:hover, .nav-grupo:hover { background: var(--panel-2); color: #fff; }\n  .nav-grupo { color: #fff; font-weight: 600; }\n  .nav-grupo .flecha { margin-left: auto; opacity: .7; transition: transform .15s; }\n  .nav-grupo.abierto .flecha { transform: rotate(90deg); }\n  .nav-sub { display: flex; flex-direction: column; margin: 0 0 4px; }\n  .nav-sub .nav-item { padding: 7px 10px 7px 34px; font-size: 12.5px; }\n  .nav-item.activo { background: var(--panel-2); color: #fff; font-weight: 700; box-shadow: inset 3px 0 0 var(--copper); }\n  .nav-ico { width: 20px; flex-shrink: 0; text-align: center; font-size: 15px; }\n  .nav-txt { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }\n  .nav-sep { height: 1px; background: rgba(155,157,159,0.18); margin: 10px 4px; }\n  .nav-modulo { display: flex; align-items: center; gap: 8px; padding: 4px 10px 10px; font-family: 'JetBrains Mono', monospace; font-weight: 700; font-size: 13px; color: #fff; text-transform: uppercase; }\n  .nav-modulo .chip-id { font-size: 10px; padding: 2px 6px; }\n  .nav-titulo { padding: 4px 10px 6px; font-size: 10.5px; letter-spacing: .08em; text-transform: uppercase; color: #A9ABAE; }\n  .nav-arriba { display: flex; gap: 6px; align-items: center; }\n  .nav-arriba .nav-item { flex: 1; }\n  .nav-contraer { width: 34px; height: 34px; flex-shrink: 0; background: none; border: 1px solid rgba(155,157,159,0.3); border-radius: 7px; color: var(--muted); cursor: pointer; }\n  .nav-contraer:hover { color: #fff; border-color: var(--copper); }\n  /* Solo íconos */\n  body.con-lateral.nav-mini { padding-left: 64px; }\n  body.nav-mini #navLateral { width: 64px; padding-left: 6px; padding-right: 6px; }",
   "  body.con-lateral { padding-left: 250px; }\n  .nav-item, .nav-grupo {\n    display: flex; align-items: center; gap: 10px; width: 100%; text-align: left;\n    background: none; border: 0; border-radius: 7px; color: #C9CBCF; cursor: pointer;\n    padding: 9px 10px; font: 500 13px 'IBM Plex Sans', sans-serif; text-transform: uppercase; letter-spacing: 0.02em;\n  }\n  /* Colores fijos (no dependen del modo claro/oscuro): la columna siempre es oscura. */\n  .nav-item:hover, .nav-grupo:hover { background: #2C2E33; color: #FFFFFF; }\n  .nav-grupo { color: #FFFFFF; font-weight: 600; }\n  .nav-grupo .flecha { margin-left: auto; opacity: .7; transition: transform .15s; }\n  .nav-grupo.abierto .flecha { transform: rotate(90deg); }\n  .nav-sub { display: flex; flex-direction: column; margin: 0 0 4px; }\n  .nav-sub { border-left: 1px solid #3A3C42; margin-left: 19px; padding-left: 4px; }\n  .nav-sub .nav-item { padding: 7px 10px 7px 12px; font-size: 12.5px; color: #C9CBCF; }\n  .nav-item.activo, .nav-sub .nav-item.activo { background: #D8192F; color: #FFFFFF; font-weight: 700; box-shadow: none; }\n  .nav-item.activo:hover { background: #E8283E; }\n  .nav-ico { width: 20px; flex-shrink: 0; text-align: center; font-size: 15px; }\n  .nav-txt { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }\n  .nav-sep { height: 1px; background: rgba(155,157,159,0.18); margin: 10px 4px; }\n  .nav-modulo { display: flex; align-items: center; gap: 8px; padding: 4px 10px 10px; font-family: 'JetBrains Mono', monospace; font-weight: 700; font-size: 13px; color: #fff; text-transform: uppercase; }\n  .nav-modulo .chip-id { font-size: 10px; padding: 2px 6px; }\n  .nav-titulo { padding: 4px 10px 6px; font-size: 10.5px; letter-spacing: .08em; text-transform: uppercase; color: #B5B7BB; }\n  .nav-arriba { display: flex; gap: 6px; align-items: center; }\n  .nav-arriba .nav-item { flex: 1; }\n  .nav-contraer { width: 34px; height: 34px; flex-shrink: 0; background: none; border: 1px solid #4A4C52; border-radius: 7px; color: #C9CBCF; cursor: pointer; }\n  .nav-contraer:hover { color: #FFFFFF; border-color: #D8192F; }\n  /* Modo claro: columna blanca con letras oscuras */\n  html[data-tema=\"claro\"] #navLateral { background: #FFFFFF; border-right-color: #D9D9D6; }\n  html[data-tema=\"claro\"] .nav-item, html[data-tema=\"claro\"] .nav-sub .nav-item { color: #3A3C40; }\n  html[data-tema=\"claro\"] .nav-grupo, html[data-tema=\"claro\"] .nav-modulo { color: #0B0C0D; }\n  html[data-tema=\"claro\"] .nav-item:hover, html[data-tema=\"claro\"] .nav-grupo:hover { background: #EFEFED; color: #0B0C0D; }\n  html[data-tema=\"claro\"] .nav-item.activo, html[data-tema=\"claro\"] .nav-sub .nav-item.activo { background: #D8192F; color: #FFFFFF; }\n  html[data-tema=\"claro\"] .nav-sub { border-left-color: #D9D9D6; }\n  html[data-tema=\"claro\"] .nav-sep { background: #E2E2DF; }\n  html[data-tema=\"claro\"] .nav-titulo { color: #4A4C50; }\n  html[data-tema=\"claro\"] .nav-contraer { border-color: #C9C9C5; color: #3A3C40; }\n  /* Solo íconos */\n  body.con-lateral.nav-mini { padding-left: 64px; }\n  body.nav-mini #navLateral { width: 64px; padding-left: 6px; padding-right: 6px; }"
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
