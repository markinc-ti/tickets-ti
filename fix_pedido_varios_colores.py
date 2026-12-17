# -*- coding: utf-8 -*-
"""Pedidos de distribuidor: en el link del cliente, varios colores / tapicerias por articulo (17 dic 2026).

- Cada articulo tiene el boton "+ Otro color": ej. 2 en Azul rey y 1 en Gris oxford.
- Cada color queda como su propia partida (y cada unidad con su color en serie/NIP).
- Si hay colores dados de alta, pide el color de cada unidad antes de enviar.
Correr en la carpeta tickets-ti:  py -3 fix_pedido_varios_colores.py
"""
import os, sys

NOMBRE = 'fix_pedido_varios_colores.py'
CARPETA = 'tickets-ti'
MARCA = 'frontend/pedido_cliente.html'

ARCHIVOS = {
 "frontend/pedido_cliente.html": [
  [
   "  .cant { display: flex; align-items: center; gap: 8px; margin-top: 8px; }\n  .cant button { width: 42px; height: 42px; border-radius: 10px; border: 1px solid var(--linea); background: #fff; font-size: 22px; font-weight: 800; color: var(--acento); cursor: pointer; }\n  .cant span { min-width: 34px; text-align: center; font-size: 18px; font-weight: 800; }\n  .tabs { display: flex; gap: 8px; margin-bottom: 12px; }\n  .tabs button { flex: 1; padding: 11px; border-radius: 11px; border: 1px solid var(--linea); background: #fff; font-weight: 800; font-size: 15px; color: var(--gris); cursor: pointer; font-family: inherit; }\n  .tabs button.on { background: var(--acento); color: #fff; border-color: var(--acento); }",
   "  .cant { display: flex; align-items: center; gap: 8px; margin-top: 8px; }\n  .cant button { width: 42px; height: 42px; border-radius: 10px; border: 1px solid var(--linea); background: #fff; font-size: 22px; font-weight: 800; color: var(--acento); cursor: pointer; }\n  .cant span { min-width: 34px; text-align: center; font-size: 18px; font-weight: 800; }\n  .otro { margin-top: 10px; border: 1px dashed var(--acento); background: #fff; color: var(--acento); border-radius: 10px; padding: 9px 12px; font-weight: 700; font-size: 14px; cursor: pointer; font-family: inherit; }\n  .tabs { display: flex; gap: 8px; margin-bottom: 12px; }\n  .tabs button { flex: 1; padding: 11px; border-radius: 11px; border: 1px solid var(--linea); background: #fff; font-weight: 800; font-size: 15px; color: var(--gris); cursor: pointer; font-family: inherit; }\n  .tabs button.on { background: var(--acento); color: #fff; border-color: var(--acento); }"
  ],
  [
   "function htmlNuevo() {\n  if (!D.articulos.length) return '<div class=\"tarjeta muted\">Por ahora no hay artículos disponibles para pedir.</div>';\n  return `<div class=\"tarjeta\"><h2>¿Qué necesitas?</h2>\n    ${D.articulos.map(a => { const c = CARRITO[a.id] || { n: 0, color: '' }; return `<div class=\"art\"><div class=\"nom\">${esc(a.nombre)}</div>${a.descripcion ? `<div class=\"desc\">${esc(a.descripcion)}</div>` : ''}\n      <div class=\"cant\"><button onclick=\"cambiar(${a.id},-1)\">−</button><span>${c.n}</span><button onclick=\"cambiar(${a.id},1)\">+</button>\n      ${D.colores.length && c.n ? `<select style=\"flex:1\" onchange=\"CARRITO[${a.id}].color=this.value\"><option value=\"\">Color / tapicería</option>${D.colores.map(x => `<option ${x === c.color ? 'selected' : ''}>${esc(x)}</option>`).join('')}</select>` : ''}</div></div>`; }).join('')}\n  </div>\n  <div class=\"tarjeta\"><h2>Datos de entrega</h2>\n    <label class=\"c\">Contacto</label><input id=\"pContacto\" value=\"${esc(D.cliente.contacto || '')}\" />",
   "function htmlNuevo() {\n  if (!D.articulos.length) return '<div class=\"tarjeta muted\">Por ahora no hay artículos disponibles para pedir.</div>';\n  return `<div class=\"tarjeta\"><h2>¿Qué necesitas?</h2>\n    ${D.articulos.map(a => { const ls = lineas(a.id); const total = ls.reduce((t, l) => t + l.n, 0); return `<div class=\"art\"><div class=\"nom\">${esc(a.nombre)}</div>${a.descripcion ? `<div class=\"desc\">${esc(a.descripcion)}</div>` : ''}\n      ${ls.map((c, k) => `<div class=\"cant\"><button onclick=\"cambiar(${a.id},${k},-1)\">−</button><span>${c.n}</span><button onclick=\"cambiar(${a.id},${k},1)\">+</button>\n        ${D.colores.length && (c.n || k) ? `<select style=\"flex:1\" onchange=\"CARRITO[${a.id}][${k}].color=this.value\"><option value=\"\">Color / tapicería</option>${D.colores.map(x => `<option ${x === c.color ? 'selected' : ''}>${esc(x)}</option>`).join('')}</select>` : ''}</div>`).join('')}\n      ${D.colores.length && total ? `<button class=\"otro\" onclick=\"otroColor(${a.id})\">+ Otro color</button>` : ''}</div>`; }).join('')}\n  </div>\n  <div class=\"tarjeta\"><h2>Datos de entrega</h2>\n    <label class=\"c\">Contacto</label><input id=\"pContacto\" value=\"${esc(D.cliente.contacto || '')}\" />"
  ],
  [
   "    <label class=\"c\">Notas (opcional)</label><textarea id=\"pNotas\" placeholder=\"Ej. 2 con tapicería azul y 1 gris\"></textarea>\n    <div class=\"error\" id=\"pErr\"></div><button class=\"boton pri\" id=\"btnP\" onclick=\"enviar()\">Enviar pedido</button></div>`;\n}\nfunction cambiar(id, d) { const c = CARRITO[id] || (CARRITO[id] = { n: 0, color: '' }); c.n = Math.max(0, Math.min(99, c.n + d)); pintar(); }\nasync function enviar() {\n  const partidas = Object.entries(CARRITO).filter(([, c]) => c.n > 0).map(([id, c]) => ({ articulo_id: Number(id), cantidad: c.n, color: c.color || null }));\n  if (!partidas.length) { $('pErr').textContent = 'Elige al menos un artículo con + .'; return; }\n  $('btnP').disabled = true;\n  try {\n    const r = await fetch(API, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ partidas, contacto: $('pContacto').value, telefono: $('pTel').value, direccion_entrega: $('pDir').value, notas: $('pNotas').value }) });",
   "    <label class=\"c\">Notas (opcional)</label><textarea id=\"pNotas\" placeholder=\"Ej. 2 con tapicería azul y 1 gris\"></textarea>\n    <div class=\"error\" id=\"pErr\"></div><button class=\"boton pri\" id=\"btnP\" onclick=\"enviar()\">Enviar pedido</button></div>`;\n}\n// Cada artículo puede llevar varias líneas: una por color / tapicería (ej. 2 en Azul rey y 1 en Gris).\nfunction lineas(id) { return CARRITO[id] || (CARRITO[id] = [{ n: 0, color: '' }]); }\nfunction cambiar(id, k, d) {\n  const ls = lineas(id), c = ls[k]; c.n = Math.max(0, Math.min(99, c.n + d));\n  if (c.n === 0 && ls.length > 1) ls.splice(k, 1);\n  pintar();\n}\nfunction otroColor(id) { lineas(id).push({ n: 1, color: '' }); pintar(); }\nasync function enviar() {\n  const partidas = [];\n  Object.entries(CARRITO).forEach(([id, ls]) => ls.filter(c => c.n > 0).forEach(c => partidas.push({ articulo_id: Number(id), cantidad: c.n, color: c.color || null })));\n  if (!partidas.length) { $('pErr').textContent = 'Elige al menos un artículo con + .'; return; }\n  if (D.colores.length && partidas.some(x => !x.color && D.articulos.find(a => a.id === x.articulo_id).es_unidad)) {\n    $('pErr').textContent = 'Elige el color / tapicería de cada unidad.'; return; }\n  $('btnP').disabled = true;\n  try {\n    const r = await fetch(API, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ partidas, contacto: $('pContacto').value, telefono: $('pTel').value, direccion_entrega: $('pDir').value, notas: $('pNotas').value }) });"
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
