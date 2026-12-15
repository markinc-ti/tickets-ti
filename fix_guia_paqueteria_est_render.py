# -*- coding: utf-8 -*-
"""Corrige la ventana 'Guía de paquetería' de Cotizaciones: su función de pintado se llamaba igual que la de Estudiantes y la de Estudiantes la reemplazaba."""
import os, sys

NOMBRE = 'fix_guia_paqueteria_est_render.py'
CARPETA = 'tickets-ti'
MARCA = 'frontend/index.html'

ARCHIVOS = {
 "frontend/index.html": [
  [
   "              servicios: env.servicio_id ? [{ clave_servicio: `${paq}:${env.servicio_id}`, paqueteria: paq, paqueteria_nombre: env.paqueteria_nombre || 'Estafeta',\n                                             servicio_id: env.servicio_id, servicio: env.servicio || env.servicio_id }] : [],\n              contenido: 'Equipo dental', error: '', rastreo: {} };\n    est_render();\n  } catch (e) {\n    document.getElementById('modalContent').innerHTML = `<button class=\"close-btn\" onclick=\"cerrarModal()\">cerrar</button><div class=\"cv-aviso\">⚠️ ${escapeHtml(e.message)}</div>`;\n  }",
   "              servicios: env.servicio_id ? [{ clave_servicio: `${paq}:${env.servicio_id}`, paqueteria: paq, paqueteria_nombre: env.paqueteria_nombre || 'Estafeta',\n                                             servicio_id: env.servicio_id, servicio: env.servicio || env.servicio_id }] : [],\n              contenido: 'Equipo dental', error: '', rastreo: {} };\n    estg_render();\n  } catch (e) {\n    document.getElementById('modalContent').innerHTML = `<button class=\"close-btn\" onclick=\"cerrarModal()\">cerrar</button><div class=\"cv-aviso\">⚠️ ${escapeHtml(e.message)}</div>`;\n  }"
  ],
  [
   "  return (EST_G.servicios || []).find(s => s.clave_servicio === EST_G.clave) || null;\n}\n\nfunction est_render() {\n  const g = EST_G, d = g.d;\n  const sel = est_servicioSel();\n  const simuladas = (d.paqueterias || []).filter(p => p.estado.simulado).map(p => p.nombre);",
   "  return (EST_G.servicios || []).find(s => s.clave_servicio === EST_G.clave) || null;\n}\n\nfunction estg_render() {\n  const g = EST_G, d = g.d;\n  const sel = est_servicioSel();\n  const simuladas = (d.paqueterias || []).filter(p => p.estado.simulado).map(p => p.nombre);"
  ],
  [
   "      if ((r.errores || []).length) g.error = r.errores.map(x => `${x.paqueteria_nombre}: ${x.error}`).join(' · ');\n    } catch (e) { g.error = e.message; }\n  });\n  est_render();\n}\n\nasync function est_generar(btn) {\n  const g = EST_G, s = est_servicioSel();\n  if (!s) { g.error = 'Elige la paquetería y el servicio (botón \"Ver servicios\").'; est_render(); return; }\n  if (!confirm(`¿Generar la guía con ${s.paqueteria_nombre}? La paquetería la cobra a tu cuenta.`)) return;\n  await conBloqueoDeBoton(btn, async () => {\n    g.error = '';",
   "      if ((r.errores || []).length) g.error = r.errores.map(x => `${x.paqueteria_nombre}: ${x.error}`).join(' · ');\n    } catch (e) { g.error = e.message; }\n  });\n  estg_render();\n}\n\nasync function est_generar(btn) {\n  const g = EST_G, s = est_servicioSel();\n  if (!s) { g.error = 'Elige la paquetería y el servicio (botón \"Ver servicios\").'; estg_render(); return; }\n  if (!confirm(`¿Generar la guía con ${s.paqueteria_nombre}? La paquetería la cobra a tu cuenta.`)) return;\n  await conBloqueoDeBoton(btn, async () => {\n    g.error = '';"
  ],
  [
   "      await est_descargarPdf(r.id, r.numero_guia);\n    } catch (e) { g.error = e.message; }\n  });\n  est_render();\n}\n\nasync function est_descargarPdf(guiaId, numero) {",
   "      await est_descargarPdf(r.id, r.numero_guia);\n    } catch (e) { g.error = e.message; }\n  });\n  estg_render();\n}\n\nasync function est_descargarPdf(guiaId, numero) {"
  ],
  [
   "    try { EST_G.rastreo[guiaId] = await api(`/api/paqueteria/guias/${guiaId}/rastreo`); }\n    catch (e) { EST_G.error = e.message; }\n  });\n  est_render();\n}\n\n// ---------- Conceptos libres (envío, paquetería, instalación…) ----------",
   "    try { EST_G.rastreo[guiaId] = await api(`/api/paqueteria/guias/${guiaId}/rastreo`); }\n    catch (e) { EST_G.error = e.message; }\n  });\n  estg_render();\n}\n\n// ---------- Conceptos libres (envío, paquetería, instalación…) ----------"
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
