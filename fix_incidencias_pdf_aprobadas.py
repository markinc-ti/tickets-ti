# -*- coding: utf-8 -*-
"""Incidencias: el formato PDF solo cuando ya esta aprobada (o pagada)."""
import os, sys

NOMBRE = 'fix_incidencias_pdf_aprobadas.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/app.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "@app.get(\"/api/rh/incidencias/{incidencia_id}/pdf\")\ndef api_pdf_incidencia_rh(incidencia_id: int, usuario: dict = Depends(requiere_empresa)):\n    i = api_detalle_incidencia_rh(incidencia_id, usuario)  # mismos permisos que ver el detalle\n    eid = usuario[\"empresa_id\"]\n    jefe = db.datos_formato_usuario(eid, i[\"firma_encargado_por_id\"]) if i.get(\"firma_encargado_por_id\") else {}\n    return _pdf_solicitud(eid, \"SOLICITUD DE PERMISO\", f\"PER-{int(i['id']):05d}\", i.get(\"creado_en\"),",
   "@app.get(\"/api/rh/incidencias/{incidencia_id}/pdf\")\ndef api_pdf_incidencia_rh(incidencia_id: int, usuario: dict = Depends(requiere_empresa)):\n    i = api_detalle_incidencia_rh(incidencia_id, usuario)  # mismos permisos que ver el detalle\n    if i.get(\"estado\") not in (\"aprobada\", \"pagada\"):\n        # El formato es para mandarlo por WhatsApp ya autorizado; antes no.\n        raise HTTPException(status_code=400, detail=\"El formato se puede enviar hasta que la incidencia esté aprobada.\")\n    eid = usuario[\"empresa_id\"]\n    jefe = db.datos_formato_usuario(eid, i[\"firma_encargado_por_id\"]) if i.get(\"firma_encargado_por_id\") else {}\n    return _pdf_solicitud(eid, \"SOLICITUD DE PERMISO\", f\"PER-{int(i['id']):05d}\", i.get(\"creado_en\"),"
  ]
 ],
 "frontend/index.html": [
  [
   "            <td style=\"display:flex; gap:6px;\">\n              ${(i.estado === 'propuesta_empleado' && i.usuario_id === SESION.usuario.id) ? `<button class=\"primary\" style=\"padding:5px 10px; font-size:11px;\" onclick=\"abrirResponderPropuestaDiaSinGoce(${i.id}, ${i.horas})\">Responder</button>` : ''}\n              <button class=\"secondary\" style=\"padding:5px 10px; font-size:11px;\" onclick=\"abrirDetalleIncidenciaRH(${i.id})\">Ver</button>\n              <button class=\"secondary\" style=\"padding:5px 10px; font-size:11px;\" title=\"Formato PDF media carta (sin motivo)\" onclick=\"descargarFormatoSolicitud('/api/rh/incidencias/${i.id}/pdf', 'Permiso_PER-${i.id}', this)\">📄</button>\n            </td>\n          </tr>\n        `).join('') || '<tr><td colspan=\"8\" class=\"empty-col\">— sin incidencias —</td></tr>'}",
   "            <td style=\"display:flex; gap:6px;\">\n              ${(i.estado === 'propuesta_empleado' && i.usuario_id === SESION.usuario.id) ? `<button class=\"primary\" style=\"padding:5px 10px; font-size:11px;\" onclick=\"abrirResponderPropuestaDiaSinGoce(${i.id}, ${i.horas})\">Responder</button>` : ''}\n              <button class=\"secondary\" style=\"padding:5px 10px; font-size:11px;\" onclick=\"abrirDetalleIncidenciaRH(${i.id})\">Ver</button>\n              ${['aprobada', 'pagada'].includes(i.estado) ? `<button class=\"secondary\" style=\"padding:5px 10px; font-size:11px;\" title=\"Formato PDF media carta (sin motivo)\" onclick=\"descargarFormatoSolicitud('/api/rh/incidencias/${i.id}/pdf', 'Permiso_PER-${i.id}', this)\">📄</button>` : ''}\n            </td>\n          </tr>\n        `).join('') || '<tr><td colspan=\"8\" class=\"empty-col\">— sin incidencias —</td></tr>'}"
  ],
  [
   "      cerrarModal();\n      await renderIncidenciasRH();\n      mostrarExito('Incidencia registrada exitosamente');\n      if (nueva && nueva.id) avisoFormatoSolicitud(`/api/rh/incidencias/${nueva.id}/pdf`, `Permiso_PER-${nueva.id}`, 'Tu permiso se envió.');\n    } catch (e) {\n      document.getElementById('rhError').textContent = e.message;\n    }",
   "      cerrarModal();\n      await renderIncidenciasRH();\n      mostrarExito('Incidencia registrada exitosamente');\n      // El formato PDF solo cuando ya está aprobada (RH la registra aprobada de inmediato).\n      if (nueva && nueva.id && nueva.aprobada_de_inmediato) avisoFormatoSolicitud(`/api/rh/incidencias/${nueva.id}/pdf`, `Permiso_PER-${nueva.id}`, 'Incidencia registrada y aprobada.');\n    } catch (e) {\n      document.getElementById('rhError').textContent = e.message;\n    }"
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
