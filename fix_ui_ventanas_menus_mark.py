# -*- coding: utf-8 -*-
"""Mark Inc: ventanas (modales) y menus de boton con el estilo nuevo de Mi cuenta / menu del usuario. Peymar sin cambios."""
import os, sys

NOMBRE = 'fix_ui_ventanas_menus_mark'
CARPETA = 'tickets-ti'
MARCA = 'frontend/index.html'

ARCHIVOS = {
 "frontend/index.html": [
  [
   "    body.nav-mini #navLateral .nav-txt, body.nav-mini #navLateral .flecha, body.nav-mini #navLateral .nav-titulo, body.nav-mini #navLateral .nav-sub { display: revert; }\n    .nav-contraer { display: none; }\n  }\n\n  /* Soporte: lista desplegable con buscador (+ agregar, − quitar) */\n  .sop-cb-chips { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 6px; }",
   "    body.nav-mini #navLateral .nav-txt, body.nav-mini #navLateral .flecha, body.nav-mini #navLateral .nav-titulo, body.nav-mini #navLateral .nav-sub { display: revert; }\n    .nav-contraer { display: none; }\n  }\n\n  /* ===== Mark Inc (dic 2026): ventanas y menús de botón con el estilo nuevo (Mi cuenta / menú del usuario).\n     Solo aplica con body.ui-mark (empresas que no son Peymar). ===== */\n  body.ui-mark .modal { border-radius: 18px; padding: 28px 30px; border: 1px solid rgba(216,25,47,.55); }\n  body.ui-mark .modal h2 { font-size: 20px; letter-spacing: .04em; margin-bottom: 6px; }\n  body.ui-mark .modal .close-btn { border-radius: 10px; padding: 8px 16px; }\n  /* Títulos de campo y de sección: monoespaciados, en mayúsculas y discretos, como \"MIS DATOS\". */\n  body.ui-mark .modal .field label, body.ui-mark .modal h3, body.ui-mark .modal h4 {\n    font-family: 'JetBrains Mono', monospace; font-size: 11px; font-weight: 600; text-transform: uppercase;\n    letter-spacing: .07em; color: var(--ui-etiqueta); margin: 0 0 7px;\n  }\n  body.ui-mark .modal h3, body.ui-mark .modal h4 { margin: 20px 0 8px; }\n  body.ui-mark .modal .field { margin: 16px 0; }\n  /* Campos: cajas redondeadas y claras como el selector de año de Mi cuenta. */\n  body.ui-mark .modal input:not([type=checkbox]):not([type=radio]):not([type=file]):not([type=color]),\n  body.ui-mark .modal select, body.ui-mark .modal textarea {\n    background: var(--ui-caja); border: 1px solid var(--ui-borde); border-radius: 10px; padding: 11px 12px;\n    font-size: 14px; box-shadow: none;\n  }\n  body.ui-mark .modal input[type=checkbox], body.ui-mark .modal input[type=radio] { width: auto; accent-color: #D8192F; }\n  body.ui-mark .modal input[type=file] { border: 1px dashed var(--ui-borde); border-radius: 10px; padding: 10px; background: var(--ui-caja); }\n  /* Tablas dentro de ventanas: en un cuadro redondeado con renglones separados. */\n  body.ui-mark .modal table { border-collapse: separate; border-spacing: 0; width: 100%; border: 1px solid var(--ui-borde); border-radius: 10px; overflow: hidden; }\n  body.ui-mark .modal table th { font-family: 'JetBrains Mono', monospace; font-size: 10.5px; text-transform: uppercase; letter-spacing: .06em;\n    color: var(--ui-etiqueta); background: var(--ui-caja); padding: 9px 10px; border-bottom: 1px solid var(--ui-borde); text-align: left; }\n  body.ui-mark .modal table td { padding: 9px 10px; border-bottom: 1px solid var(--ui-borde); }\n  body.ui-mark .modal table tr:last-child td { border-bottom: 0; }\n  body.ui-mark .modal details > summary { cursor: pointer; padding: 10px 12px; border: 1px solid var(--ui-borde); border-radius: 10px; background: var(--ui-caja); }\n  body.ui-mark .modal details[open] > summary { margin-bottom: 8px; }\n  body.ui-mark .modal button.primary { border-radius: 10px; }\n  body.ui-mark .modal button.secondary { border-radius: 10px; }\n  /* Menús de botón: el de notificaciones queda igual que \"Más ⌄\" y el del usuario. */\n  body.ui-mark .nav-pop { border-radius: 14px; padding: 8px; min-width: 240px; }\n  body.ui-mark .nav-pop > button, body.ui-mark .nav-pop > a { border-radius: 8px; font-size: 13px; padding: 11px 14px !important; }\n  body.ui-mark .nav-pop .whoami { padding: 10px 14px 12px; }\n  body.ui-mark #panelNotificaciones { border-radius: 14px !important; padding: 8px; box-shadow: var(--shadow-lg) !important; top: 52px !important; width: 340px !important; }\n  body.ui-mark #panelNotificaciones > * { border-radius: 8px; }\n  body.ui-mark #panelNotificaciones > div + div { border-top-color: var(--ui-borde) !important; }\n  body.ui-mark details.menu-desplegable .menu-opciones { padding: 8px; border: 1px solid var(--ui-borde); border-radius: 14px; background: var(--panel); box-shadow: var(--shadow-lg); }\n  /* Colores tomados del tema activo (claro u oscuro). */\n  body.ui-mark { --ui-caja: var(--panel-2); --ui-borde: rgba(155,157,159,.30); --ui-etiqueta: var(--muted); }\n\n  /* Soporte: lista desplegable con buscador (+ agregar, − quitar) */\n  .sop-cb-chips { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 6px; }"
  ],
  [
   "    document.getElementById('menuEmpresaChip').style.display = 'none';\n  }\n  document.getElementById('empresaNombre').textContent = META.empresa_nombre || 'Tickets TI';\n  document.getElementById('menuEmpresaNombre').textContent = META.empresa_nombre || 'Tickets TI';\n\n  document.getElementById('whoami').innerHTML = `<b>${escapeHtml(SESION.usuario.nombre)}</b><br>${NOMBRES_ROL[SESION.usuario.rol]}`;",
   "    document.getElementById('menuEmpresaChip').style.display = 'none';\n  }\n  document.getElementById('empresaNombre').textContent = META.empresa_nombre || 'Tickets TI';\n  // Estilo nuevo de ventanas y menús de botón: solo Mark Inc (Peymar se queda como está).\n  document.body.classList.toggle('ui-mark', !/peymar/i.test(META.empresa_nombre || ''));\n  document.getElementById('menuEmpresaNombre').textContent = META.empresa_nombre || 'Tickets TI';\n\n  document.getElementById('whoami').innerHTML = `<b>${escapeHtml(SESION.usuario.nombre)}</b><br>${NOMBRES_ROL[SESION.usuario.rol]}`;"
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
