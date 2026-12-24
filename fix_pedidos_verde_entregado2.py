# -*- coding: utf-8 -*-
"""Pedidos entregados en verde (y el verde ya NO se usa para otra cosa): tarjeta verde con "✔ ENTREGADO" en el módulo
📦 Pedidos, en los links de avance y fila verde en el dash. El % pagado al 100% pasa a AZUL, la barra de la silla en
rojo Mark·Inc (verde solo cuando ya se entregó), surtido en azul y las etiquetas de OC/factura en azul.
Incluye fix_pedidos_entregado_verde.py (no hace falta correr ese). Correr con:  py -3 fix_pedidos_verde_entregado2.py"""
import os, sys

NOMBRE = 'fix_pedidos_verde_entregado2.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/pedidos_mk.py'

ARCHIVOS = {
 "frontend/pedidos_mk.html": [
  [
   "  .ped.urgsinoc { border-left: 5px solid var(--acento); }\n",
   "  .ped.urgsinoc { border-left: 5px solid var(--acento); }\n  .entregado { background: #dff3e7 !important; border: 2px solid #1f8a5b !important; }\n  .entregado .folio { color: #1f8a5b !important; }\n  .entregado .listo { display: inline-block; background: #1f8a5b; color: #fff; font-size: 11px; font-weight: 800; border-radius: 7px; padding: 2px 8px; margin-top: 4px; letter-spacing: .03em; }\n"
  ],
  [
   "    <div class=\"tarjeta ped ${x.urgente_sin_oc ? 'urgsinoc' : ''}\" onclick=\"ver(${esc(JSON.stringify(x.folio))})\">",
   "    <div class=\"tarjeta ped ${x.urgente_sin_oc ? 'urgsinoc' : ''} ${x.prioridad === 6 ? 'entregado' : ''}\" onclick=\"ver(${esc(JSON.stringify(x.folio))})\">"
  ],
  [
   "<span class=\"sem s${x.prioridad || 4}\">${esc(x.semaforo || '')}</span></div>",
   "<span class=\"sem s${x.prioridad || 4}\">${esc(x.semaforo || '')}</span>${x.prioridad === 6 ? '<br><span class=\"listo\">✔ ENTREGADO</span>' : ''}</div>"
  ],
  [
   "const colorPct = p => p >= 100 ? 'var(--ok)' : p > 0 ? 'var(--ambar)' : 'var(--rojo)';",
   "const colorPct = p => p >= 100 ? 'var(--pagado)' : p > 0 ? 'var(--ambar)' : 'var(--rojo)';  // verde = solo entregado"
  ],
  [
   "--rojo: #c62828; --ambar: #b26a00; }",
   "--rojo: #c62828; --ambar: #b26a00; --pagado: #1a56c4; }"
  ],
  [
   "  .s4 { background: #eef0f3; color: var(--gris); } .s5, .s6 { background: #e6f5ec; color: var(--ok); }",
   "  .s4 { background: #eef0f3; color: var(--gris); } .s5 { background: #e8f0fe; color: var(--pagado); } .s6 { background: #1f8a5b; color: #fff; }"
  ],
  [
   "  .tag.ok { background: #e6f5ec; color: var(--ok); }",
   "  .tag.ok { background: #e8f0fe; color: var(--pagado); }"
  ]
 ],
 "frontend/pedido_avance.html": [
  [
   "  .ped { cursor: pointer; }\n",
   "  .ped { cursor: pointer; }\n  .entregado { background: #dff3e7 !important; border: 2px solid #1f8a5b !important; }\n  .entregado .folio { color: #1f8a5b !important; }\n  .entregado .listo { display: inline-block; background: #1f8a5b; color: #fff; font-size: 11px; font-weight: 800; border-radius: 7px; padding: 2px 8px; margin-top: 4px; letter-spacing: .03em; }\n"
  ],
  [
   "    ${P.map((p, i) => `<div class=\"tarjeta ped\" onclick=\"ABIERTO = ABIERTO === ${i} ? null : ${i}; pintarLista(LST)\">",
   "    ${P.map((p, i) => `<div class=\"tarjeta ped ${p.etapa_actual === p.etapas.length - 1 ? 'entregado' : ''}\" onclick=\"ABIERTO = ABIERTO === ${i} ? null : ${i}; pintarLista(LST)\">"
  ],
  [
   "<span class=\"folio\" style=\"font-size:17px;\">${esc(p.folio)}</span><span class=\"muted\">${fecha(p.fecha)}</span></div>",
   "<span class=\"folio\" style=\"font-size:17px;\">${esc(p.folio)}${p.etapa_actual === p.etapas.length - 1 ? ' <span class=\"listo\">✔ ENTREGADO</span>' : ''}</span><span class=\"muted\">${fecha(p.fecha)}</span></div>"
  ],
  [
   "    <div class=\"tarjeta\">\n      <div style=\"display:flex; justify-content:space-between; gap:8px; align-items:baseline;\"><span class=\"folio\">${esc(D.folio)}</span><span class=\"muted\">${fecha(D.fecha)}</span></div>",
   "    <div class=\"tarjeta ${fin ? 'entregado' : ''}\">\n      <div style=\"display:flex; justify-content:space-between; gap:8px; align-items:baseline;\"><span class=\"folio\">${esc(D.folio)}${fin ? ' <span class=\"listo\">✔ ENTREGADO</span>' : ''}</span><span class=\"muted\">${fecha(D.fecha)}</span></div>"
  ],
  [
   "--ok: #1f8a5b; --ambar: #b26a00; }",
   "--ok: #1f8a5b; --ambar: #b26a00; --pagado: #1a56c4; }"
  ],
  [
   "  .barra .avance { position: absolute; left: 0; top: 38px; height: 6px; border-radius: 3px; background: var(--ok); width: 0; transition: width 1.4s; }",
   "  .barra .avance { position: absolute; left: 0; top: 38px; height: 6px; border-radius: 3px; background: var(--acento); width: 0; transition: width 1.4s; }"
  ],
  [
   "  .etapa.ok .p { background: var(--ok); }",
   "  .etapa.ok .p { background: var(--acento-osc); }\n  .entregado .barra .avance, .entregado .etapa.ok .p { background: var(--ok) !important; }"
  ],
  [
   "  const colorPct = D.porcentaje >= 100 ? 'var(--ok)' : D.porcentaje > 0 ? 'var(--ambar)' : '#c62828';",
   "  const colorPct = D.porcentaje >= 100 ? 'var(--pagado)' : D.porcentaje > 0 ? 'var(--ambar)' : '#c62828';"
  ],
  [
   "    <div class=\"tarjeta\"><h2>Proceso</h2>",
   "    <div class=\"tarjeta ${fin ? 'entregado' : ''}\"><h2>Proceso</h2>"
  ]
 ],
 "frontend/index.html": [
  [
   "  const fondoSem = (x) => x.urgente_sin_oc ? 'background:rgba(220,38,38,.08);' : '';",
   "  const fondoSem = (x) => x.prioridad === 6 ? 'background:rgba(31,138,91,.16);' : (x.urgente_sin_oc ? 'background:rgba(220,38,38,.08);' : '');"
  ],
  [
   "  const colSem = { 1: '#dc2626', 2: '#d97706', 3: '#16a34a', 4: '#9ca3af', 5: '#6b7280', 6: '#16a34a' };",
   "  const colSem = { 1: '#dc2626', 2: '#d97706', 3: '#16a34a', 4: '#9ca3af', 5: '#1a56c4', 6: '#16a34a' };"
  ],
  [
   "  const color = (p) => p >= 100 ? '#16a34a' : p > 0 ? '#d97706' : '#dc2626';",
   "  const color = (p) => p >= 100 ? '#1a56c4' : p > 0 ? '#d97706' : '#dc2626';  // verde = solo entregado"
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
